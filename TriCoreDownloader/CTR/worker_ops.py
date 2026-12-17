import csv
import os
import re
import socket
import struct
import time
import stat
import threading
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed, wait
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection
from urllib.parse import urlparse
from pathlib import Path
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
from .core_3ds import (
    build_cia,
    get_sig_len,
    get_title_key,
    hash_content_file,
    signatures_valid,
    validate_tmd_and_tik,
    verify_built_cia,
)
from ..config import SAFE_TCP_RCVBUF, format_title_label
from ..app_downloader import load_title_csv
from ..app_utils_dialogs import add_transfer_bytes, STREAM_READ_SIZE, SlowWatch, SocketAborter, counted_transfer, wait_before_retry
CDNS = [
    "http://nus.cdn.c.shop.nintendowifi.net/ccs/download",
    "https://nus.cdn.c.shop.nintendowifi.net/ccs/download",
    "http://ccs.cdn.c.shop.nintendowifi.net/ccs/download",
    "https://nus.cdn.t.shop.nintendowifi.net/ccs/download",
    "https://nus.c.shop.nintendowifi.net/ccs/download",
    "https://nus.cdn.shop.wii.com/ccs/download",
]
_LEGACY_CDN_HOSTS = (".nintendowifi.net", ".shop.wii.com", ".shop.nintendo.net")
_cdn_lock = threading.Lock()
_active_cdn_idx = 0
def _calc_sub_dl_workers():
    c = os.cpu_count() or 4
    if c <= 2:
        return 8
    elif c <= 4:
        return 16
    elif c <= 8:
        return 32
    else:
        return min(64, max(32, c * 4))
MAX_CONCURRENT_SUB_DL = _calc_sub_dl_workers()
CHUNK_SIZE = 4 * 1024 * 1024
IN_MEMORY_MAX_SIZE = 4 * 1024 * 1024
_CPU_COUNT = os.cpu_count() or 4
CTR_RANGE_MIN_SIZE = 8 * 1024 * 1024
CTR_RANGE_PARTS = 2 if _CPU_COUNT <= 2 else (4 if _CPU_COUNT <= 4 else 6)
_CTR_RANGE_SLOTS = threading.BoundedSemaphore(8 if _CPU_COUNT <= 2 else (16 if _CPU_COUNT <= 4 else 24))
_CTR_RANGE_UNSUPPORTED = set()
_CTR_RANGE_LOCK = threading.Lock()
_SUB_DL_POOL = None
_SUB_DL_POOL_LOCK = threading.Lock()
def _get_sub_dl_pool():
    global _SUB_DL_POOL
    with _SUB_DL_POOL_LOCK:
        if _SUB_DL_POOL is None:
            _SUB_DL_POOL = ThreadPoolExecutor(max_workers=MAX_CONCURRENT_SUB_DL)
        return _SUB_DL_POOL
def shutdown_sub_dl_pool():
    global _SUB_DL_POOL
    with _SUB_DL_POOL_LOCK:
        pool = _SUB_DL_POOL
        _SUB_DL_POOL = None
    if pool is not None:
        try:
            pool.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
def _verify_tls_for_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return not any(host.endswith(suffix) for suffix in _LEGACY_CDN_HOSTS)
def _cancel_and_wait(futures):
    wait([f for f in futures if not f.cancel()])
class _FastTCPAdapter(HTTPAdapter):
    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        sock_opts = list(HTTPConnection.default_socket_options) + [
            (socket.IPPROTO_TCP, socket.TCP_NODELAY, 1),
            (socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1),
        ]
        if SAFE_TCP_RCVBUF > 0:
            sock_opts.append((socket.SOL_SOCKET, socket.SO_RCVBUF, SAFE_TCP_RCVBUF))
        pool_kwargs["socket_options"] = sock_opts
        super().init_poolmanager(connections, maxsize, block=block, **pool_kwargs)
SHARED_SESSION = requests.Session()
_pool_size = max(128, MAX_CONCURRENT_SUB_DL * 4)
_adapter = _FastTCPAdapter(
    pool_connections=_pool_size, pool_maxsize=_pool_size, max_retries=0, pool_block=False
)
SHARED_SESSION.mount("http://", _adapter)
SHARED_SESSION.mount("https://", _adapter)
_ABORTER = SocketAborter()
_ABORTER.track(SHARED_SESSION)
abort_downloads = _ABORTER.abort
reset_downloads = _ABORTER.reset
SHARED_SESSION.verify = True
SHARED_SESSION.headers.update({
    "User-Agent": "Nintendo 3DS (CTR-001)",
    "Connection": "keep-alive",
    "Accept-Encoding": "identity",
})
RE_FW =re .compile (r"(\d+)\.(\d+)\.(\d+)-(\d+)")
STRUCT_BE_I =struct .Struct (">I")
STRUCT_BE_H =struct .Struct (">H")
STRUCT_BE_Q =struct .Struct (">Q")
def _get_ordered_cdns ()->list :
    with _cdn_lock :
        idx =_active_cdn_idx
    return CDNS [idx :]+CDNS [:idx ]
def _set_preferred_cdn (cdn_url :str ):
    global _active_cdn_idx
    if cdn_url in CDNS :
        with _cdn_lock :
            _active_cdn_idx =CDNS .index (cdn_url )
def parse_fw_string (fw_str :str )->tuple :
    match =RE_FW .search (fw_str )
    if match :
        return tuple (int (x )for x in match .groups ())
    return (0 ,0 ,0 ,0 )
def _safe_unlink (path :Path ):
    try :
        path .unlink ()
    except FileNotFoundError :
        return
    except PermissionError :
        try :
            path .chmod (stat .S_IWRITE |stat .S_IREAD )
            path .unlink ()
        except Exception :
            pass
    except OSError :
        pass
def _write_bytes_fast (dst_path :Path ,data ):
    mv =data if isinstance (data ,memoryview )else memoryview (data )
    total =len (mv )
    raw_p =str (dst_path )
    try :
        with open (raw_p ,"wb",buffering =0 )as f :
            written =0
            while written <total :
                n =f .write (mv [written :])
                if not n :
                    break
                written +=n
    except PermissionError :
        _safe_unlink (dst_path )
        with open (raw_p ,"wb",buffering =0 )as f :
            written =0
            while written <total :
                n =f .write (mv [written :])
                if not n :
                    break
                written +=n
    if written !=total :
        raise IOError (dst_path .name )
def download_in_memory (
url :str ,
is_stopped_cb =None ,
retries =3 ,
log_callback =None ,
T_cb =None ,
adv_logs =False ,
)->tuple :
    for attempt in range (retries ):
        if is_stopped_cb and is_stopped_cb ():
            return None ,"STOPPED"
        if adv_logs and log_callback and T_cb :
            log_callback (T_cb ("log_ctr_http_get").format (url ,attempt +1 ,retries ))
        try :
            t0 = time.monotonic()
            r = SHARED_SESSION.get(url, timeout=(5, 12), verify=_verify_tls_for_url(url))
            latency_ms = int((time.monotonic() - t0) * 1000)
            status = r.status_code
            if status == 200:
                content = r.content
                content_len = int(r.headers.get("Content-Length", len(content)))
                if content_len > 0 and len(content) != content_len:
                    if attempt == retries - 1:
                        return None, "SIZE_MISMATCH"
                    wait_before_retry(attempt, is_stopped_cb)
                    continue
                if adv_logs and log_callback and T_cb:
                    log_callback(T_cb("log_http_res").format(status, len(content), latency_ms))
                return content, status
            else :
                if adv_logs and log_callback and T_cb :
                    log_callback (T_cb ("log_ctr_http_err").format (status ,url ))
                if status ==404 or attempt ==retries -1 :
                    return None ,status
        except Exception as e :
            if is_stopped_cb and is_stopped_cb ():
                return None ,"STOPPED"
            if adv_logs and log_callback and T_cb :
                log_callback (T_cb ("log_ctr_http_err").format (str (e ),url ))
            if attempt ==retries -1 :
                return None ,str (e )
        wait_before_retry (attempt ,is_stopped_cb )
    return None ,"TIMEOUT"
def fetch_tmd_bytes (title_id ,version ,is_stopped_cb =None ):
    suffix =f"/tmd.{version }"if version is not None else "/tmd"
    for cdn in _get_ordered_cdns ():
        data ,status =download_in_memory (f"{cdn }/{title_id }{suffix }",is_stopped_cb ,2 )
        if status ==200 and data :
            return data
        if is_stopped_cb and is_stopped_cb ():
            break
    return None
CVER_TITLE_IDS = {
    "EUR": "000400DB00017102",
    "JPN": "000400DB00017202",
    "USA": "000400DB00017302",
    "CHN": "000400DB00017402",
    "KOR": "000400DB00017502",
    "TWN": "000400DB00017602",
}
def _bundled_fw_name(region: str, cver_id: str, title_version: int):
    from ..app_downloader import TITLE_DBS, iter_local_csv
    for _path, text in iter_local_csv(TITLE_DBS["ctr"]):
        reader = csv.reader(text.splitlines())
        next(reader, None)
        for row in reader:
            if len(row) < 4 or row[0].strip().upper() != cver_id or row[1].strip().upper() != region:
                continue
            for tv_str, fv_str in zip(row[2].split(), row[3].split()):
                if tv_str.lstrip("v") == str(title_version):
                    fw = parse_fw_string(fv_str)
                    if fw != (0, 0, 0, 0):
                        return fw
    return None
def resolve_latest_system_version(region: str, is_stopped_cb=None):
    cver_id = CVER_TITLE_IDS.get(region)
    if not cver_id:
        return None
    for cdn in _get_ordered_cdns():
        if is_stopped_cb and is_stopped_cb():
            return None
        data, _status = download_in_memory(f"{cdn}/{cver_id}/tmd", is_stopped_cb, 2)
        if not data or len(data) < 8:
            continue
        sig_len = get_sig_len(struct.unpack_from(">I", data, 0)[0])
        if not sig_len or len(data) < sig_len + 0x9E:
            continue
        title_version = struct.unpack_from(">H", data, sig_len + 0x9C)[0]
        known = _bundled_fw_name(region, cver_id, title_version)
        if known:
            return known
        return (title_version >> 10, (title_version >> 4) & 0x3F, title_version & 0xF, None)
    return None
def get_yls_db(sys_type: str, is_stopped_cb=None, log_cb=None, T_cb=None) -> dict:
    def _fetch(url):
        data, _ = download_in_memory(url, is_stopped_cb, retries=2)
        return data

    loaded = load_title_csv(sys_type.lower(), fetcher=_fetch, log_cb=log_cb, T_cb=T_cb)
    if not loaded:
        return {}
    _origin, csv_text = loaded
    db = {}
    reader = csv.reader(csv_text.splitlines())
    next(reader, None)
    for row in reader:
        if len(row) < 4:
            continue
        t_id, region = row[0].strip().upper(), row[1].strip().upper()
        if not re.fullmatch(r"[0-9A-F]{16}", t_id):
            continue
        t_vers, f_vers = row[2].strip().split(), row[3].strip().split()
        entries = []
        for tv_str, fv_str in zip(t_vers, f_vers):
            try:
                tv_clean = int(tv_str[1:]) if tv_str.startswith("v") else int(tv_str)
            except ValueError:
                continue
            entries.append((parse_fw_string(fv_str), tv_clean))
        db.setdefault(region, {}).setdefault(t_id, []).extend(entries)
    return db
def _stream_resumable(req_url: str, tmp_path: Path, expected_size: int, is_stopped_cb=None):
    host = (urlparse(req_url).hostname or "").lower()
    watch = SlowWatch()
    while True:
        try:
            have = tmp_path.stat().st_size
        except OSError:
            have = 0
        if have > expected_size:
            _safe_unlink(tmp_path)
            have = 0
        headers = {"Range": f"bytes={have}-"} if have > 0 else {}
        with SHARED_SESSION.get(
            req_url, headers=headers, stream=True, timeout=(8, 25), verify=_verify_tls_for_url(req_url)
        ) as r:
            if r.status_code not in (200, 206):
                return r.status_code, have
            resumed = r.status_code == 206
            if not resumed:
                if have > 0:
                    with _CTR_RANGE_LOCK:
                        _CTR_RANGE_UNSUPPORTED.add(host)
                have = 0
            written = have
            slow = False
            watch.start()
            with open(tmp_path, "ab" if resumed else "wb", buffering=CHUNK_SIZE) as f:
                for chunk in r.iter_content(chunk_size=STREAM_READ_SIZE):
                    if is_stopped_cb and is_stopped_cb():
                        return "STOPPED", written
                    if chunk:
                        f.write(chunk)
                        written += len(chunk)
                        add_transfer_bytes(len(chunk))
                        if host not in _CTR_RANGE_UNSUPPORTED and watch.should_restart(
                            len(chunk), expected_size - written
                        ):
                            slow = True
                            break
        if not slow:
            return 200, written


def _download_ctr_multi_stream(req_url: str, content_path: Path, tmp_path: Path, expected_size: int, is_stopped_cb=None):
    host = (urlparse(req_url).hostname or "").lower()
    with _CTR_RANGE_LOCK:
        if host and host in _CTR_RANGE_UNSUPPORTED:
            return None
    verify = _verify_tls_for_url(req_url)
    parts = max(2, min(CTR_RANGE_PARTS, expected_size // (2 * 1024 * 1024)))
    step = -(-expected_size // parts)
    spans = [(start, min(expected_size, start + step) - 1) for start in range(0, expected_size, step)]
    failed = threading.Event()

    def fetch_span(span):
        start, end = span
        written = 0
        with _CTR_RANGE_SLOTS:
            watch = SlowWatch()
            slow = True
            while slow:
                slow = False
                if (is_stopped_cb and is_stopped_cb()) or failed.is_set():
                    raise RuntimeError("STOPPED")
                with SHARED_SESSION.get(
                    req_url,
                    headers={"Range": f"bytes={start + written}-{end}"},
                    stream=True,
                    timeout=(8, 25),
                    verify=verify,
                ) as r:
                    if r.status_code == 200:
                        if host:
                            with _CTR_RANGE_LOCK:
                                _CTR_RANGE_UNSUPPORTED.add(host)
                        failed.set()
                        raise ValueError("NO_RANGE")
                    if r.status_code != 206:
                        failed.set()
                        raise ValueError(f"HTTP {r.status_code}")
                    watch.start()
                    with open(tmp_path, "r+b", buffering=1024 * 1024) as f:
                        f.seek(start + written)
                        for chunk in r.iter_content(chunk_size=STREAM_READ_SIZE):
                            if (is_stopped_cb and is_stopped_cb()) or failed.is_set():
                                raise RuntimeError("STOPPED")
                            if chunk:
                                f.write(chunk)
                                written += len(chunk)
                                add_transfer_bytes(len(chunk))
                                if watch.should_restart(len(chunk), end - start + 1 - written):
                                    slow = True
                                    break
        if written != end - start + 1:
            failed.set()
            raise ValueError("SIZE_MISMATCH")

    try:
        with open(tmp_path, "wb") as f:
            f.truncate(expected_size)
        with ThreadPoolExecutor(max_workers=len(spans)) as ex:
            futs = [ex.submit(fetch_span, sp) for sp in spans]
            for fut in futs:
                fut.result()
        if is_stopped_cb and is_stopped_cb():
            _safe_unlink(tmp_path)
            return "STOPPED"
        if tmp_path.stat().st_size != expected_size:
            _safe_unlink(tmp_path)
            return None
        os.replace(tmp_path, content_path)
        return True
    except Exception:
        failed.set()
        _safe_unlink(tmp_path)
        if is_stopped_cb and is_stopped_cb():
            return "STOPPED"
        return None


def _download_single_fragment(*args):
    with counted_transfer():
        return _fetch_fragment(*args)


def _fetch_fragment (
cid :str ,
expected_size :int ,
output_dir :Path ,
servers_to_try :list ,
T_cb ,
is_stopped_cb =None ,
log_callback =None ,
advanced_logs =False ,
aria2 =None ,
)->tuple [bool ,object ]:
    content_path =output_dir /cid
    tmp_path =output_dir /f"{cid }.tmp"
    last_error ="UNKNOWN"
    if aria2 is not None and servers_to_try and aria2 .wants (expected_size ):
        result =aria2 .fetch (
        f"{servers_to_try [0 ]}/{cid }",
        content_path ,
        tmp_path ,
        lambda :not (is_stopped_cb and is_stopped_cb ()),
        SHARED_SESSION .headers ["User-Agent"],
        size =expected_size ,
        )
        if result is None :
            return False ,"STOPPED"
        if result:
            if advanced_logs and log_callback:
                log_callback(T_cb("log_frag_saved").format(cid, expected_size))
            return True, 200
    for base_url in servers_to_try:
        for attempt in range(4):
            if is_stopped_cb and is_stopped_cb():
                return False, "STOPPED"
            req_url = f"{base_url}/{cid}"
            try:
                if advanced_logs and log_callback:
                    log_callback(T_cb("log_req_fragment").format(cid, req_url))
                if expected_size <= IN_MEMORY_MAX_SIZE:
                    r = SHARED_SESSION.get(req_url, timeout=(5, 15), verify=_verify_tls_for_url(req_url))
                    if r.status_code != 200:
                        last_error = r.status_code
                        if r.status_code == 404:
                            break
                        wait_before_retry(attempt, is_stopped_cb)
                        continue
                    data = r.content
                    written = len(data)
                    add_transfer_bytes(written)
                    if expected_size > 0 and written != expected_size:
                        last_error = "SIZE_MISMATCH"
                        wait_before_retry(attempt, is_stopped_cb)
                        continue
                    _write_bytes_fast(content_path, data)
                else:
                    if (
                        expected_size >= CTR_RANGE_MIN_SIZE
                        and attempt == 0
                        and not (tmp_path.exists() and tmp_path.stat().st_size > 0)
                    ):
                        multi_res = _download_ctr_multi_stream(
                            req_url, content_path, tmp_path, expected_size, is_stopped_cb
                        )
                        if multi_res == "STOPPED":
                            return False, "STOPPED"
                        if multi_res is True:
                            if advanced_logs and log_callback:
                                log_callback(T_cb("log_frag_saved").format(cid, expected_size))
                            return True, 200
                    status, written = _stream_resumable(req_url, tmp_path, expected_size, is_stopped_cb)
                    if status == "STOPPED":
                        return False, "STOPPED"
                    if status == 416:
                        _safe_unlink(tmp_path)
                        continue
                    if status != 200:
                        last_error = status
                        if status == 404:
                            break
                        wait_before_retry(attempt, is_stopped_cb)
                        continue
                    if expected_size > 0 and written != expected_size:
                        _safe_unlink(tmp_path)
                        last_error = "SIZE_MISMATCH"
                        wait_before_retry(attempt, is_stopped_cb)
                        continue
                    os.replace(tmp_path, content_path)
                if advanced_logs and log_callback:
                    log_callback(T_cb("log_frag_saved").format(cid, written))
                return True, 200
            except Exception as e :
                last_error =str (e )
                _safe_unlink (content_path )
                if is_stopped_cb and is_stopped_cb ():
                    return False ,"STOPPED"
                wait_before_retry (attempt ,is_stopped_cb )
    return False ,last_error
def download_raw_files (
title_id :str ,
output_dir :Path ,
version :int ,
T_cb ,
is_stopped_cb =None ,
log_callback =None ,
advanced_logs =False ,
aria2 =None ,
)->tuple :
    tmd_data ,cetk_data =None ,None
    successful_base_url =""
    last_error ="UNKNOWN"
    title_label =format_title_label ("CTR",title_id  )
    if advanced_logs and log_callback :
        ver_str =f"v{version }"if version is not None else "LATEST"
        log_callback (T_cb ("log_dl_start").format (title_label ,ver_str ))
    ordered_cdns =_get_ordered_cdns ()
    for idx_cdn ,cdn in enumerate (ordered_cdns ):
        if is_stopped_cb and is_stopped_cb ():
            return False ,"STOPPED"
        if idx_cdn >0 and advanced_logs and log_callback :
            log_callback (T_cb ("log_ctr_cdn_switch").format (cdn ))
        base_url =f"{cdn }/{title_id }"
        tmd_url =f"{base_url }/tmd.{version }"if version is not None else f"{base_url }/tmd"
        tik_url =f"{base_url }/cetk"
        if not tmd_data and not cetk_data :
            fut_tik =_get_sub_dl_pool ().submit (
            download_in_memory ,
            tik_url ,
            is_stopped_cb ,
            4 ,
            log_callback ,
            T_cb ,
            advanced_logs ,
            )
            tmd_data ,st_tmd =download_in_memory (
            tmd_url ,
            is_stopped_cb ,
            4 ,
            log_callback =log_callback ,
            T_cb =T_cb ,
            adv_logs =advanced_logs ,
            )
            cetk_data ,st_tik =fut_tik .result ()
            if st_tmd !=200 :
                tmd_data =None
                last_error =st_tmd
                continue
            if st_tik !=200 :
                cetk_data =None
                last_error =st_tik
                continue
        else :
            if not tmd_data :
                tmd_data ,st_tmd =download_in_memory (
                tmd_url ,
                is_stopped_cb ,
                4 ,
                log_callback =log_callback ,
                T_cb =T_cb ,
                adv_logs =advanced_logs ,
                )
                if st_tmd !=200 :
                    tmd_data =None
                    last_error =st_tmd
                    continue
            if not cetk_data :
                cetk_data ,st_tik =download_in_memory (
                tik_url ,
                is_stopped_cb ,
                4 ,
                log_callback =log_callback ,
                T_cb =T_cb ,
                adv_logs =advanced_logs ,
                )
                if st_tik !=200 :
                    cetk_data =None
                    last_error =st_tik
                    continue
        if tmd_data and cetk_data :
            successful_base_url =base_url
            _set_preferred_cdn (cdn )
            break
    if not tmd_data or not cetk_data :
        if advanced_logs and log_callback :
            log_callback (T_cb ("err_dl_fail_adv").format (title_label ,last_error ))
        return False ,last_error
    try :
        tmd_obj ,_ ,_ =validate_tmd_and_tik (title_id ,tmd_data ,cetk_data ,T_cb )
    except Exception as e :
        return False ,str (e )
    if version is not None and tmd_obj.title_version != version:
        return False, T_cb("err_ctr_tmd_ver_mismatch").format(tmd_obj.title_version, version)
    _write_bytes_fast(output_dir / "tmd.bin", tmd_data)
    _write_bytes_fast(output_dir / "tik.bin", cetk_data)
    with _META_CACHE_LOCK:
        _META_CACHE.pop(str(output_dir.resolve()), None)
    tmd_sig_type = STRUCT_BE_I.unpack_from(tmd_data, 0)[0]
    tmd_sig_len = get_sig_len(tmd_sig_type)
    tmd_sys_ver = STRUCT_BE_Q.unpack_from(tmd_data, tmd_sig_len + 0x44)[0]
    if advanced_logs and log_callback:
        log_callback(
            T_cb("log_ctr_tmd_details").format(
                title_label, tmd_obj.title_version, tmd_obj.content_count, f"{tmd_sys_ver:016X}"
            )
        )
        log_callback(
            T_cb("log_tmd_parsed").format(
                tmd_sig_type, tmd_sig_len, tmd_obj.title_version, tmd_obj.content_count
            )
        )
    existing_sizes ={}
    try :
        with os .scandir (output_dir )as it :
            for entry in it :
                if entry .is_file (follow_symlinks =False ):
                    if entry .name .endswith (".tmp"):
                        _safe_unlink (Path (entry .path ))
                    else :
                        existing_sizes [entry .name ]=entry .stat (follow_symlinks =False ).st_size
    except OSError :
        pass
    pending_specs =[]
    for c in tmd_obj.contents:
        if advanced_logs and log_callback:
            log_callback(T_cb("log_tmd_cid").format(c.index, c.id_hex, c.type, c.size))
        if existing_sizes .get (c .id_hex ,-1 )!=c .size :
            pending_specs .append (c )
    pending_specs .sort (key =lambda item :item .size ,reverse =True )
    servers_to_try =[successful_base_url ]if successful_base_url else []
    for cdn in ordered_cdns :
        url_candidate =f"{cdn }/{title_id }"
        if url_candidate not in servers_to_try :
            servers_to_try .append (url_candidate )
    if len (pending_specs )==1 :
        c =pending_specs [0 ]
        ok ,err =_download_single_fragment (
        c .id_hex ,
        c .size ,
        output_dir ,
        servers_to_try ,
        T_cb ,
        is_stopped_cb ,
        log_callback ,
        advanced_logs ,
        aria2 ,
        )
        if not ok :
            return False ,err
    elif len(pending_specs) > 1:
        sub_pool = _get_sub_dl_pool()
        sub_futures = [
            sub_pool.submit(
                _download_single_fragment,
                c.id_hex,
                c.size,
                output_dir,
                servers_to_try,
                T_cb,
                is_stopped_cb,
                log_callback,
                advanced_logs,
                aria2,
            )
            for c in pending_specs[1:]
        ]
        c0 =pending_specs [0 ]
        ok0 ,err0 =_download_single_fragment (
        c0 .id_hex ,
        c0 .size ,
        output_dir ,
        servers_to_try ,
        T_cb ,
        is_stopped_cb ,
        log_callback ,
        advanced_logs ,
        aria2 ,
        )
        if not ok0 :
            _cancel_and_wait (sub_futures )
            return False ,err0
        for f in as_completed (sub_futures ):
            ok_sub ,err_sub =f .result ()
            if not ok_sub :
                _cancel_and_wait (sub_futures )
                return False ,err_sub
    return True ,200
_META_CACHE ={}
_META_CACHE_LOCK =threading .Lock ()
def clear_meta_cache():
    with _META_CACHE_LOCK:
        _META_CACHE.clear()
    shutdown_sub_dl_pool()
def _read_meta_from_disk (output_dir :Path ):
    cache_key =str (output_dir .resolve ())
    with _META_CACHE_LOCK :
        if cache_key in _META_CACHE :
            return _META_CACHE [cache_key ]
    tmd_path =output_dir /"tmd.bin"
    tik_path =output_dir /"tik.bin"
    if not tmd_path .is_file ()or not tik_path .is_file ():
        return None ,None
    res =(tmd_path .read_bytes (),tik_path .read_bytes ())
    with _META_CACHE_LOCK :
        _META_CACHE [cache_key ]=res
    return res
def verify_integrity (
title_id :str ,
output_dir :Path ,
T_cb ,
is_stopped_cb =None ,
log_callback =None ,
advanced_logs =False ,
boot9_path =None ,
check_hashes =False ,
)->bool :
    tmd_data ,cetk_data =_read_meta_from_disk (output_dir )
    if not tmd_data or not cetk_data :
        return False
    title_label =format_title_label ("CTR",title_id  )
    try :
        tmd_obj ,_ ,_ =validate_tmd_and_tik (title_id ,tmd_data ,cetk_data ,T_cb )
    except Exception as e :
        if log_callback :
            log_callback (str (e ))
        return False
    if not signatures_valid (tmd_data ,cetk_data ):
        if log_callback :
            log_callback (f"{title_label }: "+T_cb ("err_3ds_signature"))
        return False
    if advanced_logs and log_callback :
        log_callback (T_cb ("log_ctr_signature_ok").format (title_label ))
    title_key =None
    if check_hashes :
        try :
            title_key =get_title_key (cetk_data ,boot9_path ,T_cb )
        except Exception as e :
            if log_callback :
                log_callback (T_cb ("log_3ds_err_pyctr").format (e ))
            return False
        if title_key is None :
            if log_callback :
                log_callback (T_cb ("err_boot9_missing_fatal"))
            return False
    existing_sizes ={}
    try :
        with os .scandir (output_dir )as it :
            for entry in it :
                if entry .is_file (follow_symlinks =False ):
                    if entry .name .endswith (".tmp"):
                        return False
                    existing_sizes [entry .name ]=entry .stat (follow_symlinks =False ).st_size
    except OSError :
        return False
    total_verified_bytes =0
    for c in tmd_obj .contents :
        if is_stopped_cb and is_stopped_cb ():
            return False
        actual_sz =existing_sizes .get (c .id_hex ,-1 )
        if actual_sz !=c .size :
            if advanced_logs and log_callback :
                log_callback (T_cb ("err_size_invalid"))
            return False
        if title_key is not None :
            digest =hash_content_file (output_dir /c .id_hex ,title_key ,c .index ,c .is_encrypted ,is_stopped_cb )
            if digest is None :
                return False
            if digest !=c .sha256 :
                if log_callback :
                    log_callback (f"{title_label }: "+T_cb ("err_3ds_content_hash").format (c .id_hex ))
                _safe_unlink (output_dir /c .id_hex )
                return False
        if advanced_logs and log_callback :
            try :
                key ="log_ctr_content_sha_ok"if title_key is not None else "log_ctr_content_size_ok"
                log_callback (T_cb (key ).format (c .index ,c .id_hex ))
            except Exception :
                pass
        total_verified_bytes +=actual_sz
    if advanced_logs and log_callback:
        log_callback(T_cb("log_ctr_tik_details").format(title_label))
        log_callback(
            T_cb("log_ctr_verify_ok").format(
                title_label,
                tmd_obj.title_version,
                len(tmd_data),
                len(cetk_data),
                tmd_obj.content_count,
                total_verified_bytes,
            )
        )
    return True
def pack_cia (
title_id :str ,
tmp_title_dir :Path ,
final_out_dir :Path ,
T_cb ,
boot9_path =None ,
is_stopped_cb =None ,
log_callback =None ,
decrypt =False ,
advanced_logs =False ,
)->bool :
    tmd_data ,cetk_data =_read_meta_from_disk (tmp_title_dir )
    if not tmd_data or not cetk_data :
        return False
    tmd_sig_type =STRUCT_BE_I .unpack_from (tmd_data ,0 )[0 ]
    tmd_sig_len =get_sig_len (tmd_sig_type )
    actual_version =STRUCT_BE_H .unpack_from (tmd_data ,tmd_sig_len +0x9C )[0 ]
    cia_path =final_out_dir /f"{title_id }_v{actual_version }.cia"
    success =build_cia (
    title_id =title_id ,
    tmd_data =tmd_data ,
    cetk_data =cetk_data ,
    app_folder =tmp_title_dir ,
    out_cia_path =cia_path ,
    T_cb =T_cb ,
    decrypt =decrypt ,
    boot9_path =boot9_path ,
    is_stopped_cb =is_stopped_cb ,
    log_cb =log_callback ,
    advanced_logs =advanced_logs ,
    )
    if not success :
        return False
    is_valid ,msg =verify_built_cia (
    cia_path ,T_cb ,log_cb =log_callback ,advanced_logs =advanced_logs
    )
    if not is_valid :
        if log_callback :
            log_callback (T_cb ("err_pack_cia")+f" : {msg }")
        _safe_unlink (cia_path )
        return False
    elif advanced_logs and log_callback:
        cia_sz = cia_path.stat().st_size if cia_path.exists() else 0
        if decrypt:
            log_callback(T_cb("log_ctr_cia_decrypted").format(cia_path.name, f"{cia_sz / (1024 * 1024):.2f}"))
        else:
            log_callback(T_cb("log_ctr_cia_built").format(cia_path.name, cia_sz))
        log_callback(T_cb("log_pack_success").format(cia_path.name, cia_sz))
    return True
