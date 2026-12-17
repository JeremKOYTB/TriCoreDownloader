import os
import shutil
import struct
import stat
import socket
import hashlib
import binascii
import requests
import time
import re
import threading
import concurrent .futures
from requests .adapters import HTTPAdapter
from urllib3 .connection import HTTPConnection
from cryptography .hazmat .primitives .ciphers import Cipher ,algorithms ,modes
from cryptography .hazmat .backends import default_backend
import urllib3
urllib3 .disable_warnings (urllib3 .exceptions .InsecureRequestWarning )
from .wiiu_core import (
    parse_tmd,
    aes_cbc_decrypt,
    WIIU_COMMON_KEY_SHA1,
    DEFAULT_WIIU_COMMON_KEY,
    DEFAULT_ESPRESSO_KEY,
    DEFAULT_WII_COMMON_KEY,
    get_sig_len,
    verify_tmd_tik_signatures,
)
from ..config import SAFE_TCP_RCVBUF
from ..app_downloader import iter_title_csv ,load_title_csv
from ..app_utils_dialogs import add_transfer_bytes, STREAM_READ_SIZE, SlowWatch, counted_transfer, wait_before_retry
CDN_HOSTS =[
"ccs.cdn.c.shop.nintendowifi.net",
"ccs.cdn.wup.shop.nintendo.net",
"nus.cdn.c.shop.nintendowifi.net",
"nus.cdn.wup.shop.nintendo.net",
]
cdn_lock =threading .Lock ()
cert_lock =threading .Lock ()
active_cdn_idx =0
CDN_PATH ="/ccs/download"
DEFAULT_CERT_FALLBACK_TIDS =(
"000500101000400a",
"0005001010004009",
"0005001010004001",
"0005001010040200",
"0005001010040100",
"0005001010040000",
)
MAX_RETRIES =7
DEFAULT_CERT_DATA =b""
CHUNK_SIZE =1024 *1024
IN_MEMORY_MAX_SIZE =4 *1024 *1024
FAST_REQ_TIMEOUT =(3.05 ,8.0 )
_CPU_COUNT =os .cpu_count ()or 4
MULTI_STREAM_MIN_SIZE =8 *1024 *1024
MULTI_STREAM_MIN_PART =2 *1024 *1024
MULTI_STREAM_COUNT =2 if _CPU_COUNT <=2 else (4 if _CPU_COUNT <=4 else 6 )
MULTI_STREAM_SLOTS =threading .BoundedSemaphore (8 if _CPU_COUNT <=2 else (16 if _CPU_COUNT <=4 else 24 ))
_SUB_DL_MAX_WORKERS =8 if _CPU_COUNT <=2 else (16 if _CPU_COUNT <=4 else min (32 ,_CPU_COUNT *3 ))
_SUB_DL_POOL =None
_SUB_DL_POOL_LOCK =threading .Lock ()
_RANGE_UNSUPPORTED_HOSTS =set ()
_RANGE_LOCK =threading .Lock ()


def _get_cafe_sub_dl_pool ():
    global _SUB_DL_POOL
    with _SUB_DL_POOL_LOCK :
        if _SUB_DL_POOL is None :
            _SUB_DL_POOL =concurrent .futures .ThreadPoolExecutor (max_workers =_SUB_DL_MAX_WORKERS )
        return _SUB_DL_POOL


DL_HEADERS ={"User-Agent":"WiiUDownloader/1.0","Accept-Encoding":"identity"}
_BACKEND =default_backend ()
RE_FW_TUPLE =re .compile (r"(\d+)\.(\d+)\.?(\d+)?")
STRUCT_Q =struct .Struct (">Q")
STRUCT_H =struct .Struct (">H")
STRUCT_I =struct .Struct (">I")
STRUCT_II =struct .Struct (">II")
STRUCT_HH =struct .Struct (">HH")
class _FastTCPAdapter (HTTPAdapter ):
    def init_poolmanager (self ,connections ,maxsize ,block =False ,**pool_kwargs ):
        sock_opts =list (HTTPConnection .default_socket_options )+[
        (socket .IPPROTO_TCP ,socket .TCP_NODELAY ,1 ),
        (socket .SOL_SOCKET ,socket .SO_KEEPALIVE ,1 ),
        ]
        if SAFE_TCP_RCVBUF >0 :
            sock_opts .append ((socket .SOL_SOCKET ,socket .SO_RCVBUF ,SAFE_TCP_RCVBUF ))
        pool_kwargs ["socket_options"]=sock_opts
        super ().init_poolmanager (connections ,maxsize ,block =block ,**pool_kwargs )
def _read_exact (f ,buf_or_mv ):
    mv =memoryview (buf_or_mv )
    total =0
    target =len (mv )
    while total <target :
        n =f .readinto (mv [total :])
        if not n :
            break
        total +=n
    return total
def _get_expected_app_disk_size (c )->int :
    if c .type &0x02 :
        return max (c .size ,0 )
    return (c .size +15 )&~15
def _app_size_ok (c ,size :int )->bool :
    if c .type &0x02 :
        if c .size <=0 :
            return size ==0
        if size ==c .size :
            return size %0x10000 ==0
        return size ==((c .size +0xFBFF )//0xFC00 )*0x10000
    return c .size <=size <=((c .size +15 )&~15 )
def _tmd_cmd_groups_valid(raw_tmd: bytes) -> bool:
    if len(raw_tmd) < 0x200:
        return False
    sig_len = get_sig_len(STRUCT_I.unpack_from(raw_tmd, 0)[0])
    if not sig_len or len(raw_tmd) < sig_len + 0xA4:
        return False
    if raw_tmd[sig_len + 0x40] != 1:
        return True
    info_start = sig_len + 0xC4
    chunk_start = sig_len + 0x9C4
    if len(raw_tmd) < chunk_start:
        return False
    count = STRUCT_H.unpack_from(raw_tmd, sig_len + 0x9E)[0]
    records = raw_tmd[chunk_start : chunk_start + 0x30 * count]
    if len(records) != 0x30 * count:
        return False
    if hashlib.sha256(raw_tmd[info_start : info_start + 0x900]).digest() != raw_tmd[sig_len + 0xA4 : sig_len + 0xC4]:
        return False
    covered = 0
    for i in range(64):
        base = info_start + 36 * i
        first, group_count = STRUCT_HH.unpack_from(raw_tmd, base)
        if group_count == 0:
            continue
        if first + group_count > count:
            return False
        chunk = records[first * 0x30 : (first + group_count) * 0x30]
        if len(chunk) != group_count * 0x30 or hashlib.sha256(chunk).digest() != raw_tmd[base + 4 : base + 36]:
            return False
        covered += group_count
    return covered == count
def _normalize_tid (title_id :str )->str :
    return title_id .replace ("-","").replace ("/","").replace ("\\","").strip ().lower ()
def _validate_manifest_pair_for_tid (clean_tid :str ,raw_tmd :bytes ,raw_tik :bytes )->bool :
    if not raw_tmd or not raw_tik :
        return False
    if len (raw_tmd )<0x200 or len (raw_tik )<0x1D0 :
        return False
    try :
        expected_tid_int =int (clean_tid ,16 )
    except ValueError :
        return False
    tmd_tid_int =STRUCT_Q .unpack_from (raw_tmd ,0x18C )[0 ]
    if len (raw_tik )>=0x1E4 :
        tik_tid_int =STRUCT_Q .unpack_from (raw_tik ,0x1DC )[0 ]
        if tik_tid_int !=tmd_tid_int :
            clean_tmd_tid =f"{tmd_tid_int :016x}"
            clean_tik_tid =f"{tik_tid_int :016x}"
            if clean_tmd_tid .startswith ("00000007")and clean_tik_tid =="00000001"+clean_tmd_tid [8 :]:
                pass
            elif clean_tmd_tid .startswith ("0007")and clean_tik_tid =="0001"+clean_tmd_tid [4 :]:
                pass
            elif clean_tik_tid .startswith ("00000007")and clean_tmd_tid =="00000001"+clean_tik_tid [8 :]:
                pass
            elif clean_tik_tid .startswith ("0007")and clean_tmd_tid =="0001"+clean_tik_tid [4 :]:
                pass
            else :
                return False
    if tmd_tid_int ==expected_tid_int :
        return True
    if clean_tid .startswith ("00000007"):
        return tmd_tid_int ==int ("00000001"+clean_tid [8 :],16 )
    if clean_tid .startswith ("0007"):
        return tmd_tid_int ==int ("0001"+clean_tid [4 :],16 )
    return False
def _write_bytes_fast (dst_path :str ,data ,T_cb =None ):
    mv =data if isinstance (data ,memoryview )else memoryview (data )
    total =len (mv )
    try :
        with open (dst_path ,"wb",buffering =0 )as f :
            written =0
            while written <total :
                n =f .write (mv [written :])
                if not n :
                    break
                written +=n
    except PermissionError :
        if os .path .exists (dst_path ):
            try :
                os .chmod (dst_path ,stat .S_IWRITE |stat .S_IREAD )
                os .remove (dst_path )
            except Exception :
                pass
        with open (dst_path ,"wb",buffering =0 )as f :
            written =0
            while written <total :
                n =f .write (mv [written :])
                if not n :
                    break
                written +=n
    if written !=total :
        if T_cb is not None :
            raise IOError (
            T_cb ("err_io_write_incomplete").format (
            os .path .basename (dst_path ),written ,total
            )
            )
        raise IOError (os .path .basename (dst_path ))
def _verify_expected_files_fast (expected_files :dict ,directories ,T_cb ):
    scanned_sizes ={}
    for d in directories :
        if not os .path .isdir (d ):
            raise RuntimeError (T_cb ("err_ext_dir_miss").format (d ))
        try :
            with os .scandir (d )as it :
                for entry in it :
                    if entry .is_file (follow_symlinks =False ):
                        scanned_sizes [entry .path ]=entry .stat (follow_symlinks =False ).st_size
        except OSError :
            pass
    for f_path ,expected_len in expected_files .items ():
        actual_len =scanned_sizes .get (f_path )
        if actual_len is None :
            if not os .path .exists (f_path ):
                raise RuntimeError (T_cb ("err_ext_miss").format (f_path ))
            actual_len =os .path .getsize (f_path )
        if actual_len !=expected_len :
            raise RuntimeError (T_cb ("err_ext_alt").format (f_path ))
_MANIFEST_CACHE ={}
_MANIFEST_CACHE_LOCK =threading .Lock ()
def clear_manifest_cache ():
    with _MANIFEST_CACHE_LOCK :
        _MANIFEST_CACHE .clear ()
def _read_tmd_and_title_key (
tmd_path ,tik_path ,common_key ,T_cb ,log_cb =None ,expected_tid =None ,keys_dict =None
):
    norm_expected =_normalize_tid (expected_tid )if expected_tid else None
    cache_key =(os .path .abspath (tmd_path ),os .path .abspath (tik_path ),norm_expected )
    try :
        current_mtime =(os .path .getmtime (tmd_path ),os .path .getmtime (tik_path ))
    except OSError :
        current_mtime =None
    if current_mtime is not None :
        with _MANIFEST_CACHE_LOCK :
            if cache_key in _MANIFEST_CACHE :
                cached_mtime ,cached_val =_MANIFEST_CACHE [cache_key ]
                if cached_mtime ==current_mtime :
                    if log_cb :
                        log_cb (
                        T_cb ("log_debug_title_key").format (
                        _mask_key (cached_val [1 ])
                        )
                        )
                    return cached_val [0 ],cached_val [1 ],cached_val [2 ],cached_val [3 ]
    with open (tmd_path ,"rb")as f :
        raw_tmd =f .read ()
    tmd =parse_tmd (raw_tmd ,T_cb ,log_cb )
    tmd_tid_hex =f"{tmd .title_id :016x}"
    if norm_expected :
        valid_hexes ={norm_expected }
        if norm_expected .startswith ("00000007"):
            valid_hexes .add ("00000001"+norm_expected [8 :])
        elif norm_expected .startswith ("0007"):
            valid_hexes .add ("0001"+norm_expected [4 :])
        if tmd_tid_hex not in valid_hexes :
            raise ValueError (T_cb ("err_tmd_invalid"))
    with open (tik_path ,"rb")as f :
        raw_tik =f .read ()
    if len (raw_tik )>=0x1E4 :
        tik_tid =STRUCT_Q .unpack_from (raw_tik ,0x1DC )[0 ]
        if tik_tid !=tmd .title_id :
            clean_tmd_tid =f"{tmd .title_id :016x}"
            clean_tik_tid =f"{tik_tid :016x}"
            is_valid_pair =False
            if clean_tmd_tid .startswith ("00000007")and clean_tik_tid =="00000001"+clean_tmd_tid [8 :]:
                is_valid_pair =True
            elif clean_tmd_tid .startswith ("0007")and clean_tik_tid =="0001"+clean_tmd_tid [4 :]:
                is_valid_pair =True
            elif clean_tik_tid .startswith ("00000007")and clean_tmd_tid =="00000001"+clean_tik_tid [8 :]:
                is_valid_pair =True
            elif clean_tik_tid .startswith ("0007")and clean_tmd_tid =="0001"+clean_tik_tid [4 :]:
                is_valid_pair =True
            if not is_valid_pair :
                raise ValueError (
                T_cb ("err_manifest_mismatch").format (expected_tid or f"{tmd .title_id :016X}")
                )
    if keys_dict is None :
        keys_dict ={}
    work_dir =os .path .dirname (tmd_path )
    candidate_master_keys =[]
    if len (raw_tik )>0x1F1 :
        key_idx =raw_tik [0x1F1 ]
        if key_idx ==2 :
            k2 =(
            keys_dict .get ("espresso_key")
            or keys_dict .get (2 )
            or keys_dict .get ("key_2")
            or keys_dict .get ("vwii_key")
            or DEFAULT_ESPRESSO_KEY
            )
            if k2 :candidate_master_keys .append (k2 )
        elif key_idx ==0 :
            k0_wii =keys_dict .get ("wii_common_key")or keys_dict .get ("wii_key")or DEFAULT_WII_COMMON_KEY
            k0_wiiu =keys_dict .get ("wiiu_common_key")or keys_dict .get ("common_key")or common_key or DEFAULT_WIIU_COMMON_KEY
            if (tmd .version !=1 )or ((tmd .title_id >>40 )!=0x000500 ):
                candidate_master_keys .extend ([k0_wii ,k0_wiiu ])
            else :
                candidate_master_keys .extend ([k0_wiiu ,k0_wii ])
    for k in (
    keys_dict .get ("espresso_key"),
    DEFAULT_ESPRESSO_KEY ,
    keys_dict .get ("wii_common_key"),
    DEFAULT_WII_COMMON_KEY ,
    common_key ,
    DEFAULT_WIIU_COMMON_KEY ,
    ):
        if k and k not in candidate_master_keys :
            candidate_master_keys .append (k )
    candidate_tids =[]
    if norm_expected :
        try :
            candidate_tids .append (binascii .unhexlify (norm_expected ))
        except Exception :
            pass
    if len (raw_tik )>=0x1E4 :
        candidate_tids .append (raw_tik [0x1DC :0x1E4 ])
    if tmd and tmd .title_id_bin :
        candidate_tids .append (tmd .title_id_bin )
    for tid_b in list (candidate_tids ):
        hex_t =binascii .hexlify (tid_b ).decode ("ascii")
        alt =None
        if hex_t .startswith ("00000007"):alt ="00000001"+hex_t [8 :]
        elif hex_t .startswith ("0007"):alt ="0001"+hex_t [4 :]
        elif hex_t .startswith ("00000001"):alt ="00000007"+hex_t [8 :]
        elif hex_t .startswith ("0001"):alt ="0007"+hex_t [4 :]
        if alt :
            try :
                b_alt =binascii .unhexlify (alt )
                if b_alt not in candidate_tids :
                    candidate_tids .append (b_alt )
            except Exception :
                pass
    c0 =next ((c for c in tmd .contents if c .index ==0 ),None )if tmd .contents else None
    app_0_path =os .path .join (work_dir ,f"{c0 .id :08X}.app")if c0 else None
    if not (app_0_path and os .path .exists (app_0_path )):
        if c0 :
            app_0_path =os .path .join (work_dir ,f"{c0 .id :08x}.app")
    matched_title_key =None
    raw_app_0_digest =None
    if c0 and app_0_path and os .path .exists (app_0_path )and os .path .getsize (app_0_path )>=min (16 ,c0 .size ):
        iv_c0 =STRUCT_H .pack (c0 .index )+b"\x00"*14
        is_h3 =bool (c0 .type &0x02 )
        for m_key in candidate_master_keys :
            if matched_title_key :
                break
            for tid_b in candidate_tids :
                iv_tkey =tid_b +b"\x00"*8
                try :
                    test_tkey =aes_cbc_decrypt (m_key ,iv_tkey ,raw_tik [0x1BF :0x1CF ])
                    if is_h3 :
                        h3_p =os .path .join (work_dir ,f"{c0 .id :08X}.h3")
                        if not os .path .exists (h3_p ):
                            h3_p =os .path .join (work_dir ,f"{c0 .id :08x}.h3")
                        if os .path .exists (h3_p ):
                            with open (app_0_path ,"rb")as f_app :
                                hdr_enc =f_app .read (0x400 )
                            if len (hdr_enc )==0x400 :
                                hdr_dec =Cipher (algorithms .AES (test_tkey ),modes .CBC (iv_c0 ),backend =_BACKEND ).decryptor ()
                                hashes =hdr_dec .update (hdr_enc )+hdr_dec .finalize ()
                                if hashlib .sha1 (hashes [0x000 :0x140 ]).digest ()==hashes [0x140 :0x154 ]:
                                    matched_title_key =test_tkey
                                    break
                    else :
                        sha1_calc =hashlib .sha1 ()
                        dec_test =Cipher (algorithms .AES (test_tkey ),modes .CBC (iv_c0 ),backend =_BACKEND ).decryptor ()
                        processed =0
                        aligned_c0 =(c0 .size +15 )&~15
                        buf_sz =min (1048576 ,max (65536 ,aligned_c0 ))
                        with open (app_0_path ,"rb",buffering =buf_sz )as f_app :
                            while processed <c0 .size :
                                to_read =min (buf_sz ,aligned_c0 -processed )
                                chunk =f_app .read (to_read )
                                if not chunk :
                                    break
                                rem =len (chunk )&0xF
                                if rem !=0 :
                                    chunk +=b"\x00"*(16 -rem )
                                dec =dec_test .update (chunk )
                                needed =min (len (dec ),c0 .size -processed )
                                sha1_calc .update (dec [:needed ])
                                processed +=needed
                        if sha1_calc .digest ()==c0 .hash :
                            matched_title_key =test_tkey
                            break
                        if raw_app_0_digest is None :
                            with open (app_0_path ,"rb")as f_full :
                                raw_app_0_digest =hashlib .file_digest (f_full ,"sha1").digest ()
                        if raw_app_0_digest ==c0 .hash :
                            matched_title_key =test_tkey
                            break
                except Exception :
                    pass
    if matched_title_key :
        title_key =matched_title_key
    else :
        is_wii =(tmd .version !=1 )or ((tmd .title_id >>40 )!=0x000500 )
        key_to_use =common_key or DEFAULT_WIIU_COMMON_KEY
        if len (raw_tik )>0x1F1 :
            key_idx =raw_tik [0x1F1 ]
            if key_idx ==2 :
                key_to_use =(
                keys_dict .get ("espresso_key")
                or keys_dict .get (2 )
                or keys_dict .get ("key_2")
                or keys_dict .get ("vwii_key")
                or DEFAULT_ESPRESSO_KEY
                )
            elif key_idx ==1 :
                key_to_use =keys_dict .get ("key_1")or keys_dict .get (1 )or keys_dict .get ("dev_key")or common_key or DEFAULT_WIIU_COMMON_KEY
            elif key_idx ==0 and is_wii :
                key_to_use =keys_dict .get ("wii_common_key")or keys_dict .get ("wii_key")or DEFAULT_WII_COMMON_KEY
            elif key_idx ==0 :
                key_to_use =keys_dict .get ("wiiu_common_key")or keys_dict .get ("common_key")or common_key or DEFAULT_WIIU_COMMON_KEY
        elif is_wii :
            key_to_use =keys_dict .get ("wii_common_key")or keys_dict .get ("wii_key")or DEFAULT_WII_COMMON_KEY
        tik_tid_bin =raw_tik [0x1DC :0x1E4 ]if len (raw_tik )>=0x1E4 else tmd .title_id_bin
        iv_tkey =tik_tid_bin +b"\x00"*8
        title_key =aes_cbc_decrypt (key_to_use ,iv_tkey ,raw_tik [0x1BF :0x1CF ])
    if log_cb :
        log_cb (
        T_cb ("log_debug_title_key").format (_mask_key (title_key ))
        )
    if current_mtime is not None :
        with _MANIFEST_CACHE_LOCK :
            _MANIFEST_CACHE [cache_key ]=(
            current_mtime ,
            (tmd ,title_key ,raw_tmd ,raw_tik ),
            )
    return tmd ,title_key ,raw_tmd ,raw_tik
def apply_sticky_cdn (url ):
    global active_cdn_idx
    if url .startswith ("/"):
        with cdn_lock :
            current_host =CDN_HOSTS [active_cdn_idx ]
        return f"http://{current_host }{url }"
    for host in CDN_HOSTS :
        if host in url :
            with cdn_lock :
                current_host =CDN_HOSTS [active_cdn_idx ]
            return url .replace (host ,current_host )
    return url
def _switch_cdn_host_on_error (sticky_url ,T_cb ,log_cb =None ):
    global active_cdn_idx
    with cdn_lock :
        current =CDN_HOSTS [active_cdn_idx ]
        if current in sticky_url :
            active_cdn_idx =(active_cdn_idx +1 )%len (CDN_HOSTS )
            new_host =CDN_HOSTS [active_cdn_idx ]
            if log_cb :
                log_cb (T_cb ("log_cafe_cdn_switch").format (new_host ))
def force_remove (path ,T_cb =lambda x :x ,log_cb =None ):
    try :
        os .remove (path )
    except FileNotFoundError :
        return
    except PermissionError :
        try :
            os .chmod (path ,stat .S_IWRITE |stat .S_IREAD )
            os .remove (path )
        except Exception as e :
            if log_cb :
                log_cb (T_cb ("err_file_delete_fail").format (path ,str (e )))
    except OSError :
        pass
def force_replace (src ,dst ):
    try :
        os .replace (src ,dst )
        return
    except PermissionError :
        if os .path .exists (dst ):
            try :
                os .chmod (dst ,stat .S_IWRITE |stat .S_IREAD )
                os .remove (dst )
            except Exception :
                pass
        os .replace (src ,dst )
def create_optimized_session ():
    session =requests .Session ()
    adapter =_FastTCPAdapter (
    pool_connections =128 ,
    pool_maxsize =128 ,
    max_retries =0 ,
    pool_block =False ,
    )
    session .mount ("http://",adapter )
    session .mount ("https://",adapter )
    session .headers .update ({
    "Connection":"keep-alive",
    "User-Agent":"WiiUDownloader/1.0",
    "Accept-Encoding":"identity",
    })
    return session
def verify_common_key_online (common_key ,T_cb ,log_cb =None ):
    if log_cb :
        log_cb (T_cb ("log_ops_online_auth_start"))
    try :
        key_signature =hashlib .sha1 (common_key ).hexdigest ()
        if len (common_key )==16 and key_signature ==WIIU_COMMON_KEY_SHA1 :
            if log_cb :
                log_cb (T_cb ("log_ops_online_auth_ok"))
                log_cb (T_cb ("log_debug_key_ok"))
            return True
        else :
            raise ValueError (T_cb ("err_ops_heuristic_filter"))
    except Exception as e :
        if log_cb :
            log_cb (T_cb ("log_ops_online_auth_failed").format (str (e )))
        raise RuntimeError (T_cb ("err_common_key_invalid"))
def _mask_key (key :bytes )->str :
    return key [:2 ].hex ()+"*"*28
def _parse_wup_titlelist(csv_text, region_upper, target_tuple):
    title_versions = {}
    seen_firmwares = set()
    lines = csv_text.strip().replace("\r", "").split("\n")
    for line in lines[1:]:
        parts = line.split(",")
        if len(parts) < 4:
            continue
        tid = parts[0].strip().lower()
        csv_region = parts[1].strip().upper()
        if csv_region != region_upper and csv_region not in ("ALL", ""):
            continue
        t_vers = parts[2].strip().split(" ")
        u_vers = parts[3].strip().split(" ")
        best_ver = None
        for tv, uv in zip(t_vers, u_vers):
            uv_match = RE_FW_TUPLE.search(uv)
            if uv_match:
                uv_tuple = (
                    int(uv_match.group(1)),
                    int(uv_match.group(2)),
                    int(uv_match.group(3)) if uv_match.group(3) else 0,
                )
            else:
                uv_tuple = (4, 0, 1) if "10-07-13" in uv else (0, 0, 0)
            seen_firmwares.add(uv_tuple)
            if uv_tuple <= target_tuple:
                best_ver = tv.replace("v", "")
            else:
                break
        if best_ver and best_ver.isdigit():
            title_versions[tid] = int(best_ver)
    return title_versions, seen_firmwares


def get_yls8_versions(region, fw_version, session=None, T_cb=None, log_cb=None):
    is_latest = not fw_version or str(fw_version).strip().lower() == "latest"
    if is_latest:
        target_tuple = (999, 999, 999)
    else:
        match = RE_FW_TUPLE.search(fw_version)
        if not match:
            if T_cb is not None:
                raise ValueError(T_cb("err_fw_format_invalid").format(fw_version))
            raise ValueError(fw_version)
        target_tuple = (
            int(match.group(1)),
            int(match.group(2)),
            int(match.group(3)) if match.group(3) else 0,
        )
    region_upper = region.upper()
    headers = {"User-Agent": "WiiUDownloader/1.0"}
    req_obj = session if session is not None else requests

    def _fetch(url):
        r = req_obj.get(url, headers=headers, timeout=(4, 10))
        r.raise_for_status()
        return r.content

    title_versions = None
    any_source = False
    for origin, csv_text in iter_title_csv("wup", fetcher=_fetch, log_cb=log_cb, T_cb=T_cb):
        any_source = True
        parsed, seen_firmwares = _parse_wup_titlelist(csv_text, region_upper, target_tuple)
        if is_latest or target_tuple in seen_firmwares:
            title_versions = parsed
            break
        if origin == "live":
            break
    if not any_source:
        raise RuntimeError(T_cb("err_db_unreachable") if T_cb else "err_db_unreachable")
    if title_versions is None:
        raise ValueError("not_found")
    vwii_csv_text = None
    loaded_vwii = load_title_csv("wupv", fetcher=_fetch, log_cb=log_cb, T_cb=T_cb)
    if loaded_vwii:
        vwii_csv_text = loaded_vwii[1]
    from .wiiu_core import resolve_vwii_versions
    base_vwii =resolve_vwii_versions (region_upper ,target_tuple if target_tuple >=(2 ,0 ,0 )else (2 ,0 ,0 ),include_vwii_in_1x =True )
    if vwii_csv_text :
        for vline in vwii_csv_text .strip ().replace ("\r","").split ("\n")[1 :]:
            vparts =vline .split (",")
            if len (vparts )>=4 :
                vtid =vparts [0 ].strip ().lower ()
                vcsv_reg =vparts [1 ].strip ().upper ()
                if vcsv_reg in (region_upper ,"ALL",""):
                    vt_vers =vparts [2 ].strip ().split (" ")
                    vu_vers =vparts [3 ].strip ().split (" ")
                    vbest =None
                    for vtv ,vuv in zip (vt_vers ,vu_vers ):
                        vm =RE_FW_TUPLE .search (vuv )
                        if vm :
                            vtup =(int (vm .group (1 )),int (vm .group (2 )),int (vm .group (3 ))if vm .group (3 )else 0 )
                        else :
                            vtup =(2 ,0 ,0 )
                        if vtup <=target_tuple :
                            vbest =vtv .replace ("v","")
                        else :
                            break
                    if vbest and vbest .isdigit ():
                        base_vwii [vtid ]=int (vbest )
    for vtid ,vver in base_vwii .items ():
        if vtid not in title_versions :
            title_versions [vtid ]=vver
    return title_versions
def load_wup_csv_texts (session =None ,T_cb =None ,log_cb =None ):
    headers ={"User-Agent":"WiiUDownloader/1.0"}
    req_obj =session if session is not None else requests

    def _fetch (url ):
        r =req_obj .get (url ,headers =headers ,timeout =(4 ,10 ))
        r .raise_for_status ()
        return r .content

    wup_loaded =load_title_csv ("wup",fetcher =_fetch ,log_cb =log_cb ,T_cb =T_cb )
    wupv_loaded =load_title_csv ("wupv",fetcher =_fetch ,log_cb =log_cb ,T_cb =T_cb )
    return (wup_loaded [1 ]if wup_loaded else ""),(wupv_loaded [1 ]if wupv_loaded else "")


def _extract_xs_cert_from_cetk (data :bytes )->bytes :
    if not data or len (data )<0x2A4 +0x300 :
        return b""
    sig_len =get_sig_len (STRUCT_I .unpack_from (data ,0 )[0 ])
    candidates =[]
    if sig_len :
        if len (data )>=sig_len +0x16C and data [sig_len +0x7C ]==1 :
            v1_sz =STRUCT_I .unpack_from (data ,sig_len +0x168 )[0 ]
            if v1_sz >=0x14 :
                dyn_v1 =sig_len +0x164 +v1_sz
                if dyn_v1 not in candidates :
                    candidates .append (dyn_v1 )
            dyn =sig_len +0x210
            if dyn not in candidates :
                candidates .append (dyn )
        else :
            dyn =sig_len +0x164
            if dyn not in candidates :
                candidates .append (dyn )
    for fixed in (0x350 ,0x2B8 ,0x2A4 ):
        if fixed not in candidates :
            candidates .append (fixed )
    for off in candidates :
        if len (data )>=off +0x300 :
            chunk =data [off :off +0x300 ]
            c_sig =get_sig_len (STRUCT_I .unpack_from (chunk ,0 )[0 ])
            if c_sig ==0x140 and b"XS"in chunk [c_sig +0x44 :c_sig +0x84 ]:
                return chunk
    for off in candidates :
        if len (data )>=off +0x300 :
            chunk =data [off :off +0x300 ]
            if get_sig_len (STRUCT_I .unpack_from (chunk ,0 )[0 ])==0x140 :
                return chunk
    return b""


def get_default_cert (T_cb ,log_cb =None ,session =None ):
    global DEFAULT_CERT_DATA
    with cert_lock :
        if DEFAULT_CERT_DATA :
            return DEFAULT_CERT_DATA
    if log_cb :
        log_cb (T_cb ("log_debug_cert"))
    req_obj =session if session else requests
    for attempt in range (MAX_RETRIES ):
        tid =DEFAULT_CERT_FALLBACK_TIDS [attempt %len (DEFAULT_CERT_FALLBACK_TIDS )]
        url_path =f"{CDN_PATH }/{tid }/cetk"
        sticky_url =apply_sticky_cdn (url_path )
        try :
            if log_cb :
                log_cb (T_cb ("log_debug_req").format (sticky_url ))
            r =req_obj .get (sticky_url ,timeout =FAST_REQ_TIMEOUT )
            r .raise_for_status ()
            xs_cert =_extract_xs_cert_from_cetk (r .content )
            if xs_cert :
                with cert_lock :
                    DEFAULT_CERT_DATA =xs_cert
                if log_cb :
                    log_cb (T_cb ("log_ops_cert_cached").format (len (DEFAULT_CERT_DATA )))
                return DEFAULT_CERT_DATA
        except Exception as e :
            if log_cb :
                log_cb (T_cb ("err_ops_cert_fail").format (attempt +1 ,str (e )))
            _switch_cdn_host_on_error (sticky_url ,T_cb ,log_cb )
            if attempt <MAX_RETRIES -1 :
                wait_before_retry (attempt )
    raise RuntimeError (T_cb ("err_cert_dl_fail"))
def _download_small_in_memory (
session ,
url ,
dst_path ,
is_running_cb ,
T_cb ,
log_cb =None ,
tmd_size =None ,
expected_sha1 =None ,
return_bytes =False ,
):
    last_error_msg =""
    for attempt in range (MAX_RETRIES ):
        if not is_running_cb ():
            return (False ,b"")if return_bytes else False
        sticky_url =apply_sticky_cdn (url )
        try :
            t0 =time .monotonic ()
            r =session .get (sticky_url ,timeout =FAST_REQ_TIMEOUT )
            r .raise_for_status ()
            latency_ms =int ((time .monotonic ()-t0 )*1000 )
            data =r .content
            actual_len =len (data )
            if not os .path .basename (dst_path ).startswith ("title."):
                add_transfer_bytes (actual_len )
            content_length =int (r .headers .get ("Content-Length",actual_len ))
            if log_cb:
                log_cb(T_cb("log_debug_headers").format(r.status_code, content_length, latency_ms))
            if content_length >0 and actual_len !=content_length :
                raise RuntimeError (T_cb ("err_dl_cut").format (actual_len ,content_length ))
            if expected_sha1 is not None :
                if hashlib .sha1 (data ).digest ()!=expected_sha1 :
                    raise RuntimeError (
                    T_cb ("err_h3_dl_corrupt").format (os .path .basename (dst_path ))
                    )
            _write_bytes_fast (dst_path ,data ,T_cb =T_cb )
            if log_cb :
                log_cb (
                T_cb ("log_cafe_dl_file_ok").format (
                os .path .basename (dst_path ),actual_len
                )
                )
            return (True ,data )if return_bytes else True
        except Exception as e :
            last_error_msg =str (e )
            if (
            isinstance (e ,requests .exceptions .HTTPError )
            and e .response is not None
            and e .response .status_code ==404
            ):
                if log_cb :
                    log_cb (T_cb ("err_ops_http_404").format (sticky_url ))
                raise RuntimeError (f"404: {sticky_url }")
            _switch_cdn_host_on_error (sticky_url ,T_cb ,log_cb )
            if attempt <MAX_RETRIES -1 and is_running_cb ():
                wait_before_retry (attempt ,lambda :not is_running_cb ())
    raise RuntimeError (T_cb ("err_dl_crit").format (last_error_msg ))
def _probe_range_total (session ,sticky_url ):
    headers =dict (DL_HEADERS )
    headers ["Range"]="bytes=0-0"
    r =session .get (sticky_url ,headers =headers ,stream =True ,timeout =FAST_REQ_TIMEOUT )
    try :
        if r .status_code ==404 :
            raise RuntimeError (f"404: {sticky_url }")
        if r .status_code !=206 :
            return 0
        content_range =r .headers .get ("Content-Range","").strip ()
        tail =content_range .rsplit ("/",1 )[-1 ]
        if content_range .startswith ("bytes 0-0/")and tail .isdigit ():
            return int (tail )
        return 0
    finally :
        r .close ()
def _download_segment (session ,url ,file_path ,start ,end ,is_running_cb ,T_cb ,log_cb =None ):
    pos =start
    last_error =""
    watch = SlowWatch()
    for attempt in range (MAX_RETRIES ):
        if not is_running_cb ():
            return False
        sticky_url =apply_sticky_cdn (url )
        try :
            headers =dict (DL_HEADERS )
            headers ["Range"]=f"bytes={pos }-{end }"
            with MULTI_STREAM_SLOTS :
                slow = True
                while slow:
                    slow = False
                    headers["Range"] = f"bytes={pos}-{end}"
                    r =session .get (sticky_url ,headers =headers ,stream =True ,timeout =FAST_REQ_TIMEOUT )
                    try :
                        if r .status_code !=206 :
                            raise RuntimeError (f"HTTP {r .status_code }")
                        watch.start()
                        with open (file_path ,"r+b",buffering =1024 *1024 )as f :
                            f .seek (pos )
                            for chunk in r .iter_content (chunk_size =STREAM_READ_SIZE ):
                                if not is_running_cb ():
                                    return False
                                if chunk :
                                    f .write (chunk )
                                    pos +=len (chunk )
                                    add_transfer_bytes (len (chunk ))
                                    if watch.should_restart(len(chunk), end + 1 - pos):
                                        slow = True
                                        break
                    finally :
                        r .close ()
            if pos ==end +1 :
                return True
            last_error =T_cb ("err_dl_cut").format (pos -start ,end +1 -start )
            if pos >end +1 :
                pos =start
        except Exception as e :
            last_error =str (e )
        _switch_cdn_host_on_error (sticky_url ,T_cb ,log_cb )
        if attempt <MAX_RETRIES -1 and is_running_cb ():
            wait_before_retry (attempt ,lambda :not is_running_cb ())
    raise RuntimeError (T_cb ("err_dl_crit").format (last_error ))
def _download_multi_stream (session ,url ,dst_path ,tmp_path ,is_running_cb ,T_cb ,log_cb =None ):
    sticky =apply_sticky_cdn (url )
    host_key =sticky .split ("/",3 )[2 ]if "://"in sticky else ""
    with _RANGE_LOCK :
        if host_key and host_key in _RANGE_UNSUPPORTED_HOSTS :
            return None
    try :
        total =_probe_range_total (session ,sticky )
    except RuntimeError :
        raise
    except Exception :
        return None
    if total ==0 :
        if host_key :
            with _RANGE_LOCK :
                _RANGE_UNSUPPORTED_HOSTS .add (host_key )
        return None
    if total <MULTI_STREAM_MIN_SIZE :
        return None
    streams =max (2 ,min (MULTI_STREAM_COUNT ,total //MULTI_STREAM_MIN_PART ))
    step =-(-total //streams )
    ranges =[(i *step ,min (total ,(i +1 )*step )-1 )for i in range (streams )if i *step <total ]
    failed =threading .Event ()
    def guard ():
        return is_running_cb ()and not failed .is_set ()
    def run_segment (a ,b ):
        try :
            return _download_segment (session ,url ,tmp_path ,a ,b ,guard ,T_cb ,log_cb )
        except Exception :
            failed .set ()
            raise
    try :
        with open (tmp_path ,"wb")as f :
            f .truncate (total )
        with concurrent .futures .ThreadPoolExecutor (max_workers =len (ranges ))as ex :
            futures =[ex .submit (run_segment ,a ,b )for a ,b in ranges ]
            results =[fut .result ()for fut in futures ]
    except Exception :
        force_remove (tmp_path ,T_cb ,log_cb )
        return None
    if not all (results )or not is_running_cb ():
        force_remove (tmp_path ,T_cb ,log_cb )
        return False
    if os .path .getsize (tmp_path )!=total :
        force_remove (tmp_path ,T_cb ,log_cb )
        return None
    force_replace (tmp_path ,dst_path )
    if log_cb :
        log_cb (
        T_cb ("log_cafe_dl_file_ok").format (os .path .basename (dst_path ),total )
        )
    return True
def download_file(*args, **kwargs):
    with counted_transfer():
        return _fetch_file(*args, **kwargs)


def _fetch_file (
session ,
url ,
dst_path ,
is_running_cb ,
T_cb ,
log_cb =None ,
tmd_size =None ,
expected_sha1 =None ,
aria2 =None ,
):
    if aria2 is not None and expected_sha1 is None and aria2 .wants (tmd_size ):
        result =aria2 .fetch (
        apply_sticky_cdn (url ),dst_path ,dst_path +".tmp",is_running_cb ,DL_HEADERS ["User-Agent"]
        )
        if result is None :
            return False
        if result :
            if log_cb :
                log_cb (
                T_cb ("log_cafe_dl_file_ok").format (
                os .path .basename (dst_path ),os .path .getsize (dst_path )
                )
                )
            return True
    if tmd_size is None or tmd_size <=IN_MEMORY_MAX_SIZE :
        return _download_small_in_memory (
        session ,
        url ,
        dst_path ,
        is_running_cb ,
        T_cb ,
        log_cb ,
        tmd_size =tmd_size ,
        expected_sha1 =expected_sha1 ,
        return_bytes =False ,
        )
    tmp_path =dst_path +".tmp"
    if tmd_size >=MULTI_STREAM_MIN_SIZE and not (os .path .exists (tmp_path )and os .path .getsize (tmp_path )>0 ):
        multi_result =_download_multi_stream (session ,url ,dst_path ,tmp_path ,is_running_cb ,T_cb ,log_cb )
        if multi_result is not None :
            return multi_result
    last_error_msg =""
    total_downloaded =0
    target_size =0
    watch = SlowWatch()
    for attempt in range (MAX_RETRIES ):
        if not is_running_cb ():
            return False
        sticky_url =apply_sticky_cdn (url )
        try :
            while True:
                try :
                    total_downloaded =os .path .getsize (tmp_path )
                except OSError :
                    total_downloaded =0
                headers ={
                "User-Agent":"WiiUDownloader/1.0",
                "Accept-Encoding":"identity",
                }
                if total_downloaded >0 :
                    headers ["Range"]=f"bytes={total_downloaded }-"
                slow = False
                r =session .get (sticky_url ,headers =headers ,stream =True ,timeout =FAST_REQ_TIMEOUT )
                if r .status_code ==416 :
                    r .close ()
                    force_remove (tmp_path ,T_cb ,log_cb )
                    total_downloaded =0
                    headers .pop ("Range",None )
                    r =session .get (sticky_url ,headers =headers ,stream =True ,timeout =FAST_REQ_TIMEOUT )
                try :
                    r .raise_for_status ()
                    content_length =int (r .headers .get ("Content-Length",0 ))
                    mode ="ab"if r .status_code ==206 else "wb"
                    if mode =="wb":
                        if "Range" in headers:
                            watch.disable()
                        total_downloaded =0
                    target_size =(
                    total_downloaded +content_length
                    if mode =="ab"
                    else content_length
                    )
                    if target_size >0 and total_downloaded ==target_size :
                        force_replace (tmp_path ,dst_path )
                        return True
                    watch.start()
                    with open (tmp_path ,mode ,buffering =CHUNK_SIZE )as f :
                        for chunk in r .iter_content (chunk_size =STREAM_READ_SIZE ):
                            if not is_running_cb ():
                                r .close ()
                                return False
                            if chunk :
                                f .write (chunk )
                                total_downloaded +=len (chunk )
                                add_transfer_bytes (len (chunk ))
                                if watch.should_restart(len(chunk), target_size - total_downloaded):
                                    slow = True
                                    break
                finally :
                    r .close ()
                if not slow:
                    break
            if target_size >0 :
                if total_downloaded <target_size :
                    raise RuntimeError (
                    T_cb ("err_dl_cut").format (total_downloaded ,target_size )
                    )
                if total_downloaded >target_size :
                    force_remove (tmp_path ,T_cb ,log_cb )
                    raise RuntimeError (
                    T_cb ("err_dl_over").format (total_downloaded )
                    )
            force_replace (tmp_path ,dst_path )
            if log_cb :
                log_cb (
                T_cb ("log_cafe_dl_file_ok").format (
                os .path .basename (dst_path ),total_downloaded
                )
                )
            return True
        except Exception as e :
            last_error_msg =str (e )
            if (
            isinstance (e ,requests .exceptions .HTTPError )
            and e .response is not None
            and e .response .status_code ==404
            ):
                if log_cb :
                    log_cb (T_cb ("err_ops_http_404").format (sticky_url ))
                raise RuntimeError (f"404: {sticky_url }")
            _switch_cdn_host_on_error (sticky_url ,T_cb ,log_cb )
            if attempt <MAX_RETRIES -1 and is_running_cb ():
                wait_before_retry (attempt ,lambda :not is_running_cb ())
    raise RuntimeError (T_cb ("err_dl_crit").format (last_error_msg ))
def _verify_all_downloaded_files_present (work_dir :str ,parsed_tmd )->bool :
    existing_sizes ={}
    try :
        with os .scandir (work_dir )as it :
            for entry in it :
                if entry .is_file (follow_symlinks =False ):
                    if entry .name .endswith (".tmp"):
                        return False
                    existing_sizes [entry .name ]=entry .stat (follow_symlinks =False ).st_size
    except OSError :
        return False
    if existing_sizes .get ("title.tmd",0 )<0x200 :
        return False
    if existing_sizes .get ("title.tik",0 )<0x1D0 :
        return False
    for c in parsed_tmd .contents :
        cid_str =f"{c .id :08X}"
        app_name =f"{cid_str }.app"
        if app_name not in existing_sizes :
            return False
        if not _app_size_ok (c ,existing_sizes [app_name ]):
            return False
        if c .type &0x02 :
            h3_name =f"{cid_str }.h3"
            h3_sz =existing_sizes .get (h3_name ,0 )
            if h3_sz ==0 :
                return False
            try :
                with open (os .path .join (work_dir ,h3_name ),"rb")as fh3 :
                    h3_mem =fh3 .read ()
            except OSError :
                return False
            if hashlib .sha1 (h3_mem ).digest ()!=c .hash :
                return False
    return True
def fetch_tmd_bytes (session ,title_id ,target_version ,is_running_cb ):
    base =f"{CDN_PATH }/{_normalize_tid (title_id )}"
    candidates =[f"{base }/tmd.{target_version }"]if target_version is not None else []
    candidates .append (f"{base }/tmd")
    for rel in candidates :
        for _ in range (2 ):
            if not is_running_cb ():
                return None
            try :
                r =session .get (apply_sticky_cdn (rel ),timeout =FAST_REQ_TIMEOUT )
                if r .status_code ==200 and r .content :
                    return r .content
                if r .status_code ==404 :
                    break
            except Exception :
                _switch_cdn_host_on_error (apply_sticky_cdn (rel ),lambda k :k ,None )
    return None
def download_title_files (
title_id ,
work_dir ,
T_cb ,
is_running_cb ,
log_cb =None ,
target_version =None ,
shared_session =None ,
aria2 =None ,
):
    os .makedirs (work_dir ,exist_ok =True )
    session =shared_session if shared_session else create_optimized_session ()
    clean_tid =_normalize_tid (title_id )
    title_url_path =f"{CDN_PATH }/{clean_tid }"
    title_label =str (title_id ).strip ()
    if log_cb:
        ver_label = f"v{target_version}" if target_version is not None else "LATEST"
        log_cb(T_cb("log_ops_dl_init").format(title_label, ver_label))
    tmd_path =os .path .join (work_dir ,"title.tmd")
    tik_path =os .path .join (work_dir ,"title.tik")
    tmd_rel_url =(
    f"{title_url_path }/tmd.{target_version }"
    if target_version is not None
    else f"{title_url_path }/tmd"
    )
    tik_rel_url =f"{title_url_path }/cetk"
    used_latest_tmd =False
    sub_pool =_get_cafe_sub_dl_pool ()
    fut_tik =sub_pool .submit (
    _download_small_in_memory ,
    session ,
    tik_rel_url ,
    tik_path ,
    is_running_cb ,
    T_cb ,
    log_cb ,
    None ,
    None ,
    True ,
    )
    try :
        ok_t ,raw_tmd =_download_small_in_memory (
        session ,
        tmd_rel_url ,
        tmd_path ,
        is_running_cb ,
        T_cb ,
        log_cb ,
        return_bytes =True ,
        )
    except Exception as e_tmd :
        if target_version is not None and "404"in str (e_tmd ):
            fallback_tmd_url =f"{title_url_path }/tmd"
            used_latest_tmd =True
            try :
                ok_t ,raw_tmd =_download_small_in_memory (
                session ,
                fallback_tmd_url ,
                tmd_path ,
                is_running_cb ,
                T_cb ,
                log_cb ,
                return_bytes =True ,
                )
            except Exception :
                fut_tik .cancel ()
                if not shared_session :
                    session .close ()
                raise
        else :
            fut_tik .cancel ()
            if not shared_session :
                session .close ()
            raise
    try :
        ok_k ,raw_tik =fut_tik .result ()
    except Exception :
        if not shared_session :
            session .close ()
        raise
    if not ok_t or not ok_k or not is_running_cb ():
        if not shared_session :
            session .close ()
        return False
    if not _validate_manifest_pair_for_tid (clean_tid ,raw_tmd ,raw_tik ):
        if not shared_session :
            session .close ()
        raise RuntimeError (T_cb ("err_manifest_mismatch").format (title_label ))
    tmd = parse_tmd(raw_tmd, T_cb, log_cb)
    if not _tmd_cmd_groups_valid(raw_tmd):
        if not shared_session:
            session.close()
        raise RuntimeError(T_cb("err_tmd_cmd_hash").format(title_label))
    is_wii_sig = (tmd.version != 1) or ((tmd.title_id >> 40) != 0x000500) or (len(raw_tmd) < 0xB04)
    xs_fallback = b""
    if not is_wii_sig:
        try:
            xs_fallback = get_default_cert(T_cb, log_cb, session=session)
        except Exception:
            xs_fallback = DEFAULT_CERT_DATA
    if not verify_tmd_tik_signatures(raw_tmd, raw_tik, default_xs_cert=xs_fallback):
        if not shared_session:
            session.close()
        raise RuntimeError(T_cb("err_cafe_signature"))
    if log_cb:
        log_cb(T_cb("log_cafe_signature_ok").format(title_label))
    if target_version is not None and getattr(tmd, "title_version", None) != target_version:
        if not shared_session:
            session.close()
        if used_latest_tmd:
            raise RuntimeError(T_cb("err_ops_http_404").format(f"{title_url_path}/tmd.{target_version}"))
        raise RuntimeError(T_cb("err_manifest_mismatch").format(title_label))
    if log_cb:
        log_cb(
            T_cb("log_cafe_tmd_details").format(
                title_label,
                getattr(tmd, "title_version", 0),
                len(tmd.contents),
                f"{getattr(tmd, 'system_version', 0):016X}",
            )
        )
    if is_running_cb ()and _verify_all_downloaded_files_present (work_dir ,tmd ):
        cert_path =os .path .join (work_dir ,"title.cert")
        if not os .path .exists (cert_path )or os .path .getsize (cert_path )==0 :
            try :
                is_wii =(tmd .version !=1 )or ((tmd .title_id >>40 )!=0x000500 )or (len (raw_tmd )<0xB04 )
                cert_offset =0x1E4 if is_wii else 0xB04
                cert_offset +=(0x24 if is_wii else 0x30 )*tmd .content_count
                if is_wii and len (raw_tik )>=0x2A4 +0x700 and len (raw_tmd )>=cert_offset +0x300 :
                    ca_cert =raw_tik [0x2A4 +0x300 :0x2A4 +0x700 ]
                    cp_cert =raw_tmd [cert_offset :cert_offset +0x300 ]
                    xs_cert =raw_tik [0x2A4 :0x2A4 +0x300 ]
                    full_cert =ca_cert +cp_cert +xs_cert
                else :
                    cert_1_2 =raw_tmd [cert_offset :cert_offset +0x700 ]
                    default_cert =get_default_cert (T_cb ,log_cb ,session =session )
                    full_cert =cert_1_2 +default_cert
                _write_bytes_fast (cert_path ,full_cert ,T_cb =T_cb )
            except Exception :
                pass
        if not shared_session :
            session .close ()
        return True
    existing_sizes ={}
    try :
        with os .scandir (work_dir )as it :
            for entry in it :
                if entry .is_file (follow_symlinks =False ):
                    if entry .name .endswith (".tmp"):
                        force_remove (entry .path ,T_cb ,log_cb )
                    else :
                        existing_sizes [entry .name ]=entry .stat (follow_symlinks =False ).st_size
    except OSError :
        pass
    pending_downloads =[]
    for c in tmd .contents :
        if not is_running_cb ():
            break
        cid_str =f"{c .id :08X}"
        app_name =f"{cid_str }.app"
        app_p =os .path .join (work_dir ,app_name )
        expected_disk_size =_get_expected_app_disk_size (c )
        actual_size =existing_sizes .get (app_name ,-1 )
        if actual_size <0 or not _app_size_ok (c ,actual_size ):
            if actual_size >=0 :
                force_remove (app_p ,T_cb ,log_cb )
            pending_downloads .append ((
            f"{title_url_path }/{cid_str }",
            app_p ,
            expected_disk_size ,
            None ,
            ))
        if c .type &0x02 :
            h3_name =f"{cid_str }.h3"
            h3_p =os .path .join (work_dir ,h3_name )
            h3_valid =False
            h3_disk_sz =existing_sizes .get (h3_name ,0 )
            if h3_disk_sz >0 :
                try :
                    with open (h3_p ,"rb")as fh3 :
                        if hashlib .sha1 (fh3 .read ()).digest ()==c .hash :
                            h3_valid =True
                except OSError :
                    h3_valid =False
            if not h3_valid :
                if h3_disk_sz >0 :
                    force_remove (h3_p ,T_cb ,log_cb )
                pending_downloads .append ((
                f"{title_url_path }/{cid_str }.h3",
                h3_p ,
                None ,
                c .hash ,
                ))
    pending_downloads .sort (key =lambda item :item [2 ]or 0 ,reverse =True )
    def _run_pending_downloads (dl_list ):
        if not dl_list :
            return True
        if len (dl_list )==1 :
            dl_url ,dst_p ,exp_sz ,exp_sha1 =dl_list [0 ]
            return download_file (
            session ,
            dl_url ,
            dst_p ,
            is_running_cb ,
            T_cb ,
            log_cb ,
            tmd_size =exp_sz ,
            expected_sha1 =exp_sha1 ,
            aria2 =aria2 ,
            )
        pool =_get_cafe_sub_dl_pool ()
        futures =[
        pool .submit (
        download_file ,
        session ,
        dl_url ,
        dst_p ,
        is_running_cb ,
        T_cb ,
        log_cb ,
        exp_sz ,
        exp_sha1 ,
        aria2 ,
        )
        for dl_url ,dst_p ,exp_sz ,exp_sha1 in dl_list [1 :]
        ]
        dl_url0 ,dst_p0 ,exp_sz0 ,exp_sha10 =dl_list [0 ]
        ok0 =download_file (
        session ,
        dl_url0 ,
        dst_p0 ,
        is_running_cb ,
        T_cb ,
        log_cb ,
        tmd_size =exp_sz0 ,
        expected_sha1 =exp_sha10 ,
        aria2 =aria2 ,
        )
        if not ok0 :
            for fut in futures :
                fut .cancel ()
            return False
        for fut in concurrent .futures .as_completed (futures ):
            if not is_running_cb ():
                for f_rem in futures :
                    f_rem .cancel ()
                return False
            if not fut .result ():
                for f_rem in futures :
                    f_rem .cancel ()
                return False
        return True
    try :
        if not _run_pending_downloads (pending_downloads ):
            if not shared_session :
                session .close ()
            return False
        if is_running_cb ()and not _verify_all_downloaded_files_present (work_dir ,tmd ):
            raise RuntimeError (T_cb ("err_dl_verify_fail").format (title_label ))
    except Exception :
        if not shared_session :
            session .close ()
        raise
    if is_running_cb ():
        cert_path =os .path .join (work_dir ,"title.cert")
        if not os .path .exists (cert_path )or os .path .getsize (cert_path )==0 :
            try :
                is_wii =(tmd .version !=1 )or ((tmd .title_id >>40 )!=0x000500 )or (len (raw_tmd )<0xB04 )
                cert_offset =0x1E4 if is_wii else 0xB04
                cert_offset +=(0x24 if is_wii else 0x30 )*tmd .content_count
                if is_wii and len (raw_tik )>=0x2A4 +0x700 and len (raw_tmd )>=cert_offset +0x300 :
                    ca_cert =raw_tik [0x2A4 +0x300 :0x2A4 +0x700 ]
                    cp_cert =raw_tmd [cert_offset :cert_offset +0x300 ]
                    xs_cert =raw_tik [0x2A4 :0x2A4 +0x300 ]
                    full_cert =ca_cert +cp_cert +xs_cert
                else :
                    cert_1_2 =raw_tmd [cert_offset :cert_offset +0x700 ]
                    default_cert =get_default_cert (T_cb ,log_cb ,session =session )
                    full_cert =cert_1_2 +default_cert
                _write_bytes_fast (cert_path ,full_cert ,T_cb =T_cb )
                if log_cb :
                    log_cb (
                    T_cb ("log_cafe_cert_built").format (title_label ,len (full_cert ))
                    )
            except Exception as e :
                if log_cb :
                    log_cb (T_cb ("err_ops_synthetic_cert").format (str (e )))
    if not shared_session :
        session .close ()
    return True
def verify_title_integrity (
title_id ,
work_dir ,
common_key ,
T_cb ,
is_running_cb ,
log_cb =None ,
keys_dict =None ,
):
    tmd_p =os .path .join (work_dir ,"title.tmd")
    tik_p =os .path .join (work_dir ,"title.tik")
    clean_tid =_normalize_tid (title_id )
    title_label =str (title_id ).strip ()
    if not os .path .exists (tmd_p )or not os .path .exists (tik_p ):
        raise RuntimeError (T_cb ("err_tmd_tik_miss").format (title_label ))
    tmd, title_key, raw_tmd, raw_tik = _read_tmd_and_title_key(
        tmd_p, tik_p, common_key, T_cb, log_cb, expected_tid=clean_tid, keys_dict=keys_dict
    )
    if len(tmd.contents) <= 0:
        raise RuntimeError(T_cb("err_tmd_invalid"))
    if not _tmd_cmd_groups_valid(raw_tmd):
        raise RuntimeError(T_cb("err_tmd_cmd_hash").format(title_label))
    xs_fallback = DEFAULT_CERT_DATA
    if not xs_fallback:
        cert_p = os.path.join(work_dir, "title.cert")
        if os.path.isfile(cert_p):
            try:
                with open(cert_p, "rb") as fc:
                    c_raw = fc.read()
                if len(c_raw) >= 0xA00:
                    xs_fallback = c_raw[0x700:0xA00]
            except OSError:
                pass
    if not verify_tmd_tik_signatures(raw_tmd, raw_tik, default_xs_cert=xs_fallback):
        raise RuntimeError(T_cb("err_cafe_signature"))
    if log_cb:
        log_cb(T_cb("log_ops_crypto_verify").format(title_label, len(tmd.contents)))
    aes_algo = algorithms.AES(title_key)
    def _verify_single_content(c):
        if not is_running_cb():
            return False
        app_name = f"{c.id:08X}.app"
        app_p = os.path.join(work_dir, app_name)
        if not os.path.exists(app_p):
            alt_app = os.path.join(work_dir, f"{c.id:08x}.app")
            if os.path.exists(alt_app):
                app_p = alt_app
        if not os.path.exists(app_p):
            raise RuntimeError(T_cb("err_app_miss").format(app_name))
        iv = STRUCT_H.pack(c.index) + b"\x00" * 14
        if c.type & 0x02:
            h3_name = f"{c.id:08X}.h3"
            h3_p = os.path.join(work_dir, h3_name)
            if not os.path.exists(h3_p):
                alt_h3 = os.path.join(work_dir, f"{c.id:08x}.h3")
                if os.path.exists(alt_h3):
                    h3_p = alt_h3
            if not os.path.exists(h3_p):
                raise RuntimeError(T_cb("err_h3_miss").format(h3_name))
            with open(h3_p, "rb") as f:
                h3_raw = f.read()
            if hashlib.sha1(h3_raw).digest() != c.hash:
                raise RuntimeError(T_cb("err_h3_mismatch").format(h3_name))
            TOTAL_BLOCK = 0x10000
            BATCH_SIZE = TOTAL_BLOCK * 16
            h_iv = b"\x00" * 16
            chunk_idx = 0
            buf = bytearray(BATCH_SIZE)
            mv = memoryview(buf)
            with open(app_p, "rb", buffering=BATCH_SIZE) as f_app:
                while True:
                    if not is_running_cb():
                        return False
                    n_read = _read_exact(f_app, mv)
                    if not n_read:
                        break
                    pos = 0
                    while pos < n_read:
                        if not is_running_cb():
                            return False
                        block_end = min(n_read, pos + TOTAL_BLOCK)
                        block_len = block_end - pos
                        if block_len <= 0x400:
                            raise RuntimeError(T_cb("err_app_short").format(app_name))
                        hdr_dec = Cipher(aes_algo, modes.CBC(h_iv), backend=_BACKEND).decryptor()
                        hashes = hdr_dec.update(mv[pos : pos + 0x400]) + hdr_dec.finalize()
                        h0_hashes = hashes[0x000:0x140]
                        h1_hashes = hashes[0x140:0x280]
                        h2_hashes = hashes[0x280:0x3C0]
                        h0_idx = chunk_idx & 0xF
                        h1_idx = (chunk_idx >> 4) & 0xF
                        h2_idx = (chunk_idx >> 8) & 0xF
                        h3_idx = chunk_idx >> 12
                        h3_off = h3_idx * 20
                        if h3_off + 20 > len(h3_raw):
                            raise RuntimeError(T_cb("err_cafe_h_tree_fail").format("H3", app_name, chunk_idx))
                        expected_h3 = h3_raw[h3_off : h3_off + 20]
                        expected_h2 = h2_hashes[h2_idx * 20 : (h2_idx + 1) * 20]
                        expected_h1 = h1_hashes[h1_idx * 20 : (h1_idx + 1) * 20]
                        expected_h0 = h0_hashes[h0_idx * 20 : (h0_idx + 1) * 20]
                        if hashlib.sha1(h2_hashes).digest() != expected_h3:
                            raise RuntimeError(T_cb("err_cafe_h_tree_fail").format("H2->H3", app_name, chunk_idx))
                        if hashlib.sha1(h1_hashes).digest() != expected_h2:
                            raise RuntimeError(T_cb("err_cafe_h_tree_fail").format("H1->H2", app_name, chunk_idx))
                        if hashlib.sha1(h0_hashes).digest() != expected_h1:
                            raise RuntimeError(T_cb("err_cafe_h_tree_fail").format("H0->H1", app_name, chunk_idx))
                        payload_len = block_len - 0x400
                        enc_slice = mv[pos + 0x400 : block_end]
                        rem = payload_len & 0xF
                        body_dec = Cipher(aes_algo, modes.CBC(expected_h0[:16]), backend=_BACKEND).decryptor()
                        if rem != 0:
                            enc_bytes = bytes(enc_slice) + b"\x00" * (16 - rem)
                            dec_content = (body_dec.update(enc_bytes) + body_dec.finalize())[:payload_len]
                        else:
                            dec_content = body_dec.update(enc_slice) + body_dec.finalize()
                        if hashlib.sha1(dec_content).digest() != expected_h0:
                            raise RuntimeError(T_cb("err_app_hash_fail").format(app_name, chunk_idx))
                        chunk_idx += 1
                        pos += TOTAL_BLOCK
            if log_cb:
                log_cb(T_cb("log_cafe_h3_ok").format(app_name, chunk_idx))
        else :
            aligned_size =(c .size +15 )&~15
            actual_size =os .path .getsize (app_p )
            if actual_size !=c .size and actual_size !=aligned_size :
                raise RuntimeError (T_cb ("err_app_size").format (app_name ))
            decryptor =Cipher (aes_algo ,modes .CBC (iv ),backend =_BACKEND ).decryptor ()
            h_raw =hashlib .sha1 ()
            sha1_exact =hashlib .sha1 ()
            sha1_aligned =hashlib .sha1 ()
            sha1_full =hashlib .sha1 ()
            processed_size =0
            sizes_aligned =aligned_size ==c .size
            buf_size =min (1048576 ,max (65536 ,aligned_size ))
            buf =bytearray (buf_size )
            mv =memoryview (buf )
            out_buf =bytearray (buf_size +16 )
            out_view =memoryview (out_buf )
            with open (app_p ,"rb",buffering =buf_size )as f :
                while True :
                    if not is_running_cb ():
                        return False
                    to_read =min (buf_size ,aligned_size -processed_size )
                    n_read =_read_exact (f ,mv [:to_read ])
                    if not n_read :
                        if processed_size >=c .size :
                            break
                        raise RuntimeError (T_cb ("err_app_size").format (app_name ))
                    raw_view =mv [:n_read ]
                    h_raw .update (raw_view )
                    rem =n_read &0xF
                    if rem !=0 :
                        padded =bytes (raw_view )+b"\x00"*(16 -rem )
                        dec_chunk =decryptor .update (padded )
                        chunk_len =len (padded )
                    else :
                        written =decryptor .update_into (raw_view ,out_buf )
                        dec_chunk =out_view [:written ]
                        chunk_len =n_read
                    if processed_size <c .size :
                        sha1_exact .update (dec_chunk [:min (len (dec_chunk ),c .size -processed_size )])
                    if not sizes_aligned :
                        sha1_full .update (dec_chunk )
                        if processed_size <aligned_size :
                            sha1_aligned .update (dec_chunk [:min (len (dec_chunk ),aligned_size -processed_size )])
                    processed_size +=chunk_len
                    if processed_size >=aligned_size :
                        break
            raw_digest =h_raw .digest ()
            if raw_digest ==c .hash :
                computed_digest =raw_digest
            elif sha1_exact .digest ()==c .hash :
                computed_digest =sha1_exact .digest ()
            elif not sizes_aligned and sha1_aligned .digest ()==c .hash :
                computed_digest =sha1_aligned .digest ()
            elif not sizes_aligned and sha1_full .digest ()==c .hash :
                computed_digest =sha1_full .digest ()
            else :
                raise RuntimeError (T_cb ("err_app_sha1_fail").format (app_name ))
            if log_cb :
                log_cb (
                T_cb ("log_cafe_linear_ok").format (
                app_name ,c .size ,binascii .hexlify (computed_digest [:8 ]).decode ("ascii")
                )
                )
        return True
    t0_perf =time .monotonic ()
    total_vr_bytes =sum (c .size for c in tmd .contents )
    for c in tmd .contents :
        if not is_running_cb ():
            return False
        if _verify_single_content (c )is False :
            return False
    if log_cb:
        elapsed_perf = max(0.001, time.monotonic() - t0_perf)
        mb_perf = total_vr_bytes / (1024 * 1024)
        speed_perf = mb_perf / elapsed_perf
        log_cb(T_cb("log_cafe_title_perf").format(title_label, elapsed_perf, speed_perf))
    return True
def _extract_standard_from_handle (
f_in ,
dst_path ,
aes_algo ,
content_idx ,
offset ,
length ,
is_running_cb ,
T_cb ,
io_mv =None ,
):
    force_remove (dst_path ,T_cb )
    if length ==0 :
        _write_bytes_fast (dst_path ,b"",T_cb =T_cb )
        return
    base_iv =STRUCT_H .pack (content_idx )+b"\x00"*14
    aligned_offset =offset &~0xF
    skip_bytes =offset -aligned_offset
    if aligned_offset >0 :
        f_in .seek (aligned_offset -16 )
        iv =f_in .read (16 )
    else :
        iv =base_iv
    decryptor =Cipher (aes_algo ,modes .CBC (iv ),backend =_BACKEND ).decryptor ()
    f_in .seek (aligned_offset )
    remaining =length
    chunk_size =CHUNK_SIZE
    first_chunk =True
    if io_mv is None :
        local_buf =bytearray (chunk_size )
        io_mv =memoryview (local_buf )
    buf_mode =0 if length <=262144 else min (chunk_size ,max (65536 ,length ))
    with open (dst_path ,"wb",buffering =buf_mode )as f_out :
        while remaining >0 :
            if not is_running_cb ():
                return
            to_read =min (chunk_size ,((remaining +skip_bytes +15 )&~0xF ))
            actual_read =_read_exact (f_in ,io_mv [:to_read ])
            if not actual_read :
                raise RuntimeError (
                T_cb ("err_ext_size_fail").format (os .path .basename (dst_path ))
                )
            rem =actual_read &0xF
            if rem !=0 :
                enc_slice =bytes (io_mv [:actual_read ])+b"\x00"*(16 -rem )
                dec_data =decryptor .update (enc_slice )
            else :
                dec_data =decryptor .update (io_mv [:actual_read ])
            if first_chunk :
                dec_data =dec_data [skip_bytes :]
                actual_read =max (0 ,actual_read -skip_bytes )
                first_chunk =False
            write_len =min (remaining ,actual_read )
            f_out .write (dec_data [:write_len ])
            remaining -=write_len
            if actual_read <to_read and remaining >0 :
                raise RuntimeError (
                T_cb ("err_ext_size_fail").format (os .path .basename (dst_path ))
                )
    if is_running_cb ()and os .path .getsize (dst_path )!=length :
        raise RuntimeError (
        T_cb ("err_ext_size_fail").format (os .path .basename (dst_path ))
        )
def _extract_hashed_from_handle (
f_in ,
dst_path ,
aes_algo ,
content_idx ,
offset ,
length ,
is_running_cb ,
T_cb ,
stream_state =None ,
block_mv =None ,
):
    force_remove (dst_path ,T_cb )
    if length ==0 :
        _write_bytes_fast (dst_path ,b"",T_cb =T_cb )
        return
    DATA_BLOCK, TOTAL_BLOCK = 0xFC00, 0x10000
    start_chunk_idx = offset // DATA_BLOCK
    soffset = offset % DATA_BLOCK
    h_iv = b"\x00" * 16
    remaining = length
    current_chunk_idx = start_chunk_idx
    if block_mv is None:
        local_blk = bytearray(TOTAL_BLOCK)
        block_mv = memoryview(local_blk)
    buf_mode = 0 if length <= 262144 else min(CHUNK_SIZE, max(65536, length))
    with open(dst_path, "wb", buffering=buf_mode) as f_out:
        while remaining > 0:
            if not is_running_cb():
                return
            if stream_state is not None and stream_state[0] == current_chunk_idx:
                dec_content = stream_state[1]
            else:
                target_pos = current_chunk_idx * TOTAL_BLOCK
                if f_in.tell() != target_pos:
                    f_in.seek(target_pos)
                n_read = _read_exact(f_in, block_mv)
                if not n_read or n_read <= 0x400:
                    raise RuntimeError(T_cb("err_ext_size_fail").format(os.path.basename(dst_path)))
                hdr_dec = Cipher(aes_algo, modes.CBC(h_iv), backend=_BACKEND).decryptor()
                hashes = hdr_dec.update(block_mv[:0x400]) + hdr_dec.finalize()
                block_num = current_chunk_idx & 0xF
                h0_off = block_num * 20
                expected_h0 = hashes[h0_off : h0_off + 20]
                payload_len = n_read - 0x400
                rem = payload_len & 0xF
                body_dec = Cipher(aes_algo, modes.CBC(expected_h0[:16]), backend=_BACKEND).decryptor()
                if rem != 0:
                    enc_data = bytes(block_mv[0x400:n_read]) + b"\x00" * (16 - rem)
                    dec_content = (body_dec.update(enc_data) + body_dec.finalize())[:payload_len]
                else:
                    dec_content = body_dec.update(block_mv[0x400:n_read]) + body_dec.finalize()
                if hashlib.sha1(dec_content).digest() != expected_h0:
                    raise RuntimeError(T_cb("err_app_hash_fail").format(os.path.basename(dst_path), current_chunk_idx))
                if stream_state is not None:
                    stream_state[0] = current_chunk_idx
                    stream_state[1] = dec_content
            available_in_block =DATA_BLOCK -soffset
            write_len =min (remaining ,available_in_block )
            to_write =dec_content [soffset :soffset +write_len ]
            if len (to_write )<write_len :
                to_write +=b"\x00"*(write_len -len (to_write ))
            f_out .write (to_write )
            remaining -=write_len
            soffset =0
            current_chunk_idx +=1
    if is_running_cb ()and os .path .getsize (dst_path )!=length :
        raise RuntimeError (
        T_cb ("err_ext_size_fail").format (os .path .basename (dst_path ))
        )
def process_title (
tid ,
work_dir ,
target_dir ,
common_key ,
T_cb ,
is_running_cb ,
log_cb =None ,
keys_dict =None ,
):
    tmd_p =os .path .join (work_dir ,"title.tmd")
    tik_p =os .path .join (work_dir ,"title.tik")
    cert_p =os .path .join (work_dir ,"title.cert")
    clean_tid =_normalize_tid (tid )
    title_label =str (tid ).strip ()
    tmd ,title_key ,raw_tmd ,raw_tik =_read_tmd_and_title_key (
    tmd_p ,tik_p ,common_key ,T_cb ,log_cb ,expected_tid =clean_tid ,keys_dict =keys_dict
    )
    aes_algo =algorithms .AES (title_key )
    c0 = next((c for c in tmd.contents if c.index == 0), None)
    if c0 is None:
        raise RuntimeError(T_cb("err_tmd_invalid"))
    if log_cb:
        log_cb(T_cb("log_ops_unpack_init").format(f"{c0.id:08X}", title_label))
    fst_path =os .path .join (work_dir ,f"{c0 .id :08X}.app")
    if not os .path .exists (fst_path ):
        alt_fst =os .path .join (work_dir ,f"{c0 .id :08x}.app")
        if os .path .exists (alt_fst ):
            fst_path =alt_fst
    with open (fst_path ,"rb")as f :
        fst_enc =f .read ()
    iv_c0 =STRUCT_H .pack (c0 .index )+b"\x00"*14
    fst_dec =aes_cbc_decrypt (title_key ,iv_c0 ,fst_enc ,aes_algo =aes_algo )
    code_dir =os .path .join (target_dir ,"code")
    os .makedirs (code_dir ,exist_ok =True )
    expected_files ={}
    created_dirs ={target_dir ,code_dir }
    dst_tmd_p =os .path .join (code_dir ,"title.tmd")
    _write_bytes_fast (dst_tmd_p ,raw_tmd ,T_cb =T_cb )
    expected_files [dst_tmd_p ]=len (raw_tmd )
    dst_tik_p =os .path .join (code_dir ,"title.tik")
    _write_bytes_fast (dst_tik_p ,raw_tik ,T_cb =T_cb )
    expected_files [dst_tik_p ]=len (raw_tik )
    dst_cert_p =os .path .join (code_dir ,"title.cert")
    if os .path .exists (cert_p ):
        shutil .copy2 (cert_p ,dst_cert_p )
        expected_files [dst_cert_p ]=os .path .getsize (cert_p )
    is_fst =False
    info_count =0
    entries_ptr =0
    total_entries =0
    name_table_off =0
    try:
        if len(fst_dec) >= 0x20 and fst_dec[:4] == b"FST\x00":
            info_count = STRUCT_I.unpack_from(fst_dec, 0x08)[0]
            entries_ptr = 0x20 + (info_count * 0x20)
            if entries_ptr + 16 <= len(fst_dec):
                total_entries = STRUCT_I.unpack_from(fst_dec, entries_ptr + 8)[0]
                name_table_off = entries_ptr + (total_entries * 0x10)
                if name_table_off <= len(fst_dec) and 0 < total_entries < 100000:
                    is_fst = True
    except Exception:
        pass
    abs_target_dir = os.path.abspath(target_dir)
    if is_fst :
        fst_factor =STRUCT_I .unpack_from (fst_dec ,0x04 )[0 ]or 0x20
        fst_out_path =os .path .join (code_dir ,"title.fst")
        _write_bytes_fast (fst_out_path ,fst_dec ,T_cb =T_cb )
        expected_files [fst_out_path ]=len (fst_dec )
        path_stack ,end_stack =[target_dir ],[total_entries ]
        content_map ={c .index :c for c in tmd .contents }
        tasks_by_cid ={}
        unpack_ii =STRUCT_II .unpack_from
        unpack_hh =STRUCT_HH .unpack_from
        for i in range (1 ,total_entries ):
            if not is_running_cb ():
                return
            while i >=end_stack [-1 ]:
                path_stack .pop ()
                end_stack .pop ()
            off =entries_ptr +(i *0x10 )
            e_type =fst_dec [off ]
            e_name_off =(fst_dec [off +1 ]<<16 )|(fst_dec [off +2 ]<<8 )|fst_dec [off +3 ]
            e_off ,e_len =unpack_ii (fst_dec ,off +4 )
            e_flags ,e_cid =unpack_hh (fst_dec ,off +12 )
            name_start =name_table_off +e_name_off
            name_end =fst_dec .find (b"\x00",name_start )
            if name_end ==-1 :
                continue
            name =fst_dec [name_start :name_end ].decode ("utf-8",errors ="ignore")
            name =os .path .basename (name .replace ("\\","/"))
            if name in ("",".",".."):
                continue
            current_path = os.path.abspath(os.path.join(path_stack[-1], name))
            if os.path.commonpath([abs_target_dir, current_path]) != abs_target_dir:
                continue
            if e_type &0x01 :
                if current_path not in created_dirs :
                    os .makedirs (current_path ,exist_ok =True )
                    created_dirs .add (current_path )
                path_stack .append (current_path )
                end_stack .append (e_len )
            else :
                if not (e_type &0x80 )and e_cid in content_map :
                    c =content_map [e_cid ]
                    src_app =os .path .join (work_dir ,f"{c .id :08X}.app")
                    if not os .path .exists (src_app ):
                        alt_src =os .path .join (work_dir ,f"{c .id :08x}.app")
                        if os .path .exists (alt_src ):
                            src_app =alt_src
                    real_offset =(
                    e_off *fst_factor if (e_flags &0x04 )==0 else e_off
                    )
                    parent_dir =os .path .dirname (current_path )
                    if parent_dir not in created_dirs :
                        os .makedirs (parent_dir ,exist_ok =True )
                        created_dirs .add (parent_dir )
                    tasks_by_cid .setdefault (e_cid ,[]).append ((
                    real_offset ,
                    c ,
                    src_app ,
                    current_path ,
                    e_cid ,
                    e_len ,
                    name ,
                    ))
                    expected_files [current_path ]=e_len
        std_buf ,std_mv =None ,None
        hsh_buf ,hsh_mv =None ,None
        for e_cid ,cid_tasks in tasks_by_cid .items ():
            if not is_running_cb ():
                return
            cid_tasks .sort (key =lambda item :item [0 ])
            first_c =cid_tasks [0 ][1 ]
            src_app_path =cid_tasks [0 ][2 ]
            is_hashed =bool (first_c .type &0x02 )
            if is_hashed and hsh_mv is None :
                hsh_buf =bytearray (0x10000 )
                hsh_mv =memoryview (hsh_buf )
            elif not is_hashed and std_mv is None :
                std_buf =bytearray (CHUNK_SIZE )
                std_mv =memoryview (std_buf )
            stream_state =[-1 ,b""]if is_hashed else None
            with open (src_app_path ,"rb",buffering =CHUNK_SIZE )as f_in :
                for real_offset ,c ,_ ,current_path ,cid_val ,e_len ,name in cid_tasks :
                    if not is_running_cb ():
                        return
                    try :
                        if is_hashed :
                            _extract_hashed_from_handle (
                            f_in ,
                            current_path ,
                            aes_algo ,
                            cid_val ,
                            real_offset ,
                            e_len ,
                            is_running_cb ,
                            T_cb ,
                            stream_state =stream_state ,
                            block_mv =hsh_mv ,
                            )
                        else :
                            _extract_standard_from_handle (
                            f_in ,
                            current_path ,
                            aes_algo ,
                            cid_val ,
                            real_offset ,
                            e_len ,
                            is_running_cb ,
                            T_cb ,
                            io_mv =std_mv ,
                            )
                    except Exception as e :
                        raise RuntimeError (
                        T_cb ("err_ext_fatal").format (name ,str (e ))
                        )
        if is_running_cb ():
            _verify_expected_files_fast (expected_files ,created_dirs ,T_cb )
    else :
        content_dir =os .path .join (target_dir ,"content")
        os .makedirs (content_dir ,exist_ok =True )
        created_dirs .add (content_dir )
        buf_size =1048576
        buf =bytearray (buf_size )
        mv =memoryview (buf )
        for c in tmd .contents :
            if not is_running_cb ():
                return
            src_app =os .path .join (work_dir ,f"{c .id :08X}.app")
            if not os .path .exists (src_app ):
                alt_src =os .path .join (work_dir ,f"{c .id :08x}.app")
                if os .path .exists (alt_src ):
                    src_app =alt_src
            dst_path =os .path .join (content_dir ,f"{c .id :08X}.app")
            if not os .path .exists (src_app ):
                raise RuntimeError (T_cb ("err_app_miss").format (f"{c .id :08X}.app"))
            iv =STRUCT_H .pack (c .index )+b"\x00"*14
            c_buf_mode =min (buf_size ,max (65536 ,(c .size +15 )&~15 ))
            with open (src_app ,"rb",buffering =c_buf_mode )as f_in ,open (
            dst_path ,"wb",buffering =c_buf_mode
            )as f_out :
                decryptor =Cipher (aes_algo ,modes .CBC (iv ),backend =_BACKEND ).decryptor ()
                remaining =c .size
                while remaining >0 :
                    if not is_running_cb ():
                        return
                    n_read =_read_exact (f_in ,mv [:min (len (mv ),c_buf_mode )])
                    if not n_read :
                        break
                    rem =n_read &0xF
                    if rem !=0 :
                        padded =bytes (mv [:n_read ])+b"\x00"*(16 -rem )
                        dec =decryptor .update (padded )
                    else :
                        dec =decryptor .update (mv [:n_read ])
                    write_len = min(remaining, len(dec))
                    f_out.write(dec[:write_len])
                    remaining -= write_len
                tail = decryptor.finalize()
                if tail and remaining > 0:
                    f_out.write(tail[:remaining])
            expected_files [dst_path ]=c .size
        if is_running_cb ():
            _verify_expected_files_fast (expected_files ,created_dirs ,T_cb )
    return True
def vwii_tid_to_nand_tid (tid :str )->str :
    clean =_normalize_tid (tid )
    if clean .startswith ("00000007"):
        return "00000001"+clean [8 :]
    elif clean .startswith ("0007"):
        return "0001"+clean [4 :]
    return clean
def generate_setting_txt (region :str )->bytes :
    reg =region .upper ()if region else "EUR"
    if reg =="USA":
        area ="USA"
        video ="NTSC"
        game ="US"
        code ="LU"
    elif reg =="JPN":
        area ="JPN"
        video ="NTSC"
        game ="JP"
        code ="LJF"
    else :
        area ="EUR"
        video ="PAL"
        game ="EU"
        code ="LEH"
    content =(
    f"AREA={area }\r\n"
    f"MODEL=RVL-001({area })\r\n"
    f"DVD=0\r\n"
    f"MPCH=0x7FFE\r\n"
    f"CODE={code }\r\n"
    f"SERNO=110920809\r\n"
    f"VIDEO={video }\r\n"
    f"GAME={game }\r\n"
    ).encode ("ascii")
    enc =bytearray (256 )
    key =0x73B5DBFA
    for i ,b in enumerate (content .ljust (256 ,bytes (1 ))):
        enc [i ]=b ^(key &0xFF )
        key =((key <<1 )|(key >>31 ))&0xFFFFFFFF
    return bytes (enc )
def _decrypt_content_file (src_app ,dst_path ,aes_algo ,c_index ,c_size ,is_running_cb ):
    os .makedirs (os .path .dirname (dst_path ),exist_ok =True )
    iv =STRUCT_H .pack (c_index )+b"\x00"*14
    buf_size =min (1048576 ,max (65536 ,(c_size +15 )&~15 ))
    buf =bytearray (buf_size )
    mv =memoryview (buf )
    with open (src_app ,"rb",buffering =buf_size )as f_in ,open (
    dst_path ,"wb",buffering =buf_size
    )as f_out :
        decryptor =Cipher (aes_algo ,modes .CBC (iv ),backend =_BACKEND ).decryptor ()
        remaining =c_size
        while remaining >0 :
            if not is_running_cb ():
                return
            to_read =min (buf_size ,max (16 ,(remaining +15 )&~15 ))
            n_read =_read_exact (f_in ,mv [:to_read ])
            if not n_read :
                break
            rem =n_read &0xF
            if rem !=0 :
                padded =bytes (mv [:n_read ])+b"\x00"*(16 -rem )
                dec =decryptor .update (padded )
            else :
                dec =decryptor .update (mv [:n_read ])
            write_len =min (remaining ,len (dec ))
            f_out .write (dec [:write_len ])
            remaining -=write_len
        tail =decryptor .finalize ()
        if tail and remaining >0 :
            f_out .write (tail [:remaining ])
class DolphinSharedState :
    def __init__ (self ,wii_root :str ,region :str ):
        self .wii_root =wii_root
        self .region =region
        self .shared1_dir =os .path .join (wii_root ,"shared1")
        self .content_map_path =os .path .join (self .shared1_dir ,"content.map")
        self .lock =threading .Lock ()
        self .hash_to_name ={}
        self .in_progress =set ()
        self .next_idx =0
        self ._load_existing_map ()
    def _load_existing_map (self ):
        os .makedirs (self .shared1_dir ,exist_ok =True )
        if os .path .exists (self .content_map_path ):
            try :
                with open (self .content_map_path ,"rb")as f :
                    data =f .read ()
                num_entries =len (data )//28
                max_idx =-1
                for i in range (num_entries ):
                    chunk =data [i *28 :(i +1 )*28 ]
                    fname =chunk [:8 ].decode ("ascii",errors ="replace").lower ()
                    hsh =chunk [8 :28 ]
                    self .hash_to_name [hsh ]=fname
                    try :
                        val =int (fname ,16 )
                        if val >max_idx :
                            max_idx =val
                    except ValueError :
                        pass
                self .next_idx =max_idx +1
            except Exception :
                pass
    def process_shared_content (
    self ,
    c_hash :bytes ,
    src_app :str ,
    aes_algo ,
    c_index :int ,
    c_size :int ,
    is_running_cb ,
    ):
        with self .lock :
            if c_hash in self .hash_to_name :
                shared_name =self .hash_to_name [c_hash ]
                dst_path =os .path .join (self .shared1_dir ,f"{shared_name }.app")
                if (os .path .exists (dst_path )and os .path .getsize (dst_path )==c_size )or (c_hash in self .in_progress ):
                    return
                need_write =False
            else :
                shared_name =f"{self .next_idx :08x}"
                self .next_idx +=1
                self .hash_to_name [c_hash ]=shared_name
                entry =shared_name .encode ("ascii")+c_hash
                with open (self .content_map_path ,"ab")as f :
                    f .write (entry )
                dst_path =os .path .join (self .shared1_dir ,f"{shared_name }.app")
                need_write =True
            self .in_progress .add (c_hash )
        try :
            if need_write or not (os .path .exists (dst_path )and os .path .getsize (dst_path )==c_size ):
                _decrypt_content_file (
                src_app ,dst_path ,aes_algo ,c_index ,c_size ,is_running_cb
                )
        finally :
            with self .lock :
                self .in_progress .discard (c_hash )
def process_title_dolphin (
tid :str ,
work_dir :str ,
shared_state :DolphinSharedState ,
common_key :bytes ,
T_cb ,
is_running_cb ,
log_cb =None ,
keys_dict =None ,
):
    clean_tid =_normalize_tid (tid )
    nand_tid =vwii_tid_to_nand_tid (clean_tid )
    tid_high =nand_tid [:8 ]
    tid_low =nand_tid [8 :]
    tmd_p =os .path .join (work_dir ,"title.tmd")
    tik_p =os .path .join (work_dir ,"title.tik")
    cert_p =os .path .join (work_dir ,"title.cert")
    tmd ,title_key ,raw_tmd ,raw_tik =_read_tmd_and_title_key (
    tmd_p ,tik_p ,common_key ,T_cb ,log_cb ,expected_tid =clean_tid ,keys_dict =keys_dict
    )
    aes_algo =algorithms .AES (title_key )
    wii_root =shared_state .wii_root
    title_content_dir =os .path .join (wii_root ,"title",tid_high ,tid_low ,"content")
    title_data_dir =os .path .join (wii_root ,"title",tid_high ,tid_low ,"data")
    ticket_dir =os .path .join (wii_root ,"ticket",tid_high )
    os .makedirs (title_content_dir ,exist_ok =True )
    os .makedirs (title_data_dir ,exist_ok =True )
    os .makedirs (ticket_dir ,exist_ok =True )
    tmd_exact_len =0x1E4 +(len (tmd .contents )*36 )
    clean_tmd =raw_tmd [:tmd_exact_len ]if len (raw_tmd )>=tmd_exact_len else raw_tmd
    clean_tik =raw_tik [:0x2A4 ]if len (raw_tik )>=0x2A4 else raw_tik
    _write_bytes_fast (
    os .path .join (title_content_dir ,"title.tmd"),clean_tmd ,T_cb =T_cb
    )
    _write_bytes_fast (
    os .path .join (ticket_dir ,f"{tid_low }.tik"),clean_tik ,T_cb =T_cb
    )
    if os .path .exists (cert_p )and os .path .getsize (cert_p )>0 :
        cert_sys_p =os .path .join (wii_root ,"sys","cert.sys")
        with shared_state .lock :
            if not os .path .exists (cert_sys_p ):
                os .makedirs (os .path .dirname (cert_sys_p ),exist_ok =True )
                shutil .copy2 (cert_p ,cert_sys_p )
    if nand_tid =="0000000100000002":
        setting_txt_p =os .path .join (title_data_dir ,"setting.txt")
        if not os .path .exists (setting_txt_p ):
            setting_bytes =generate_setting_txt (shared_state .region )
            _write_bytes_fast (setting_txt_p ,setting_bytes ,T_cb =T_cb )
            if log_cb :
                log_cb (
                T_cb ("log_dolphin_setting_ok").format (
                shared_state .region .upper ()
                )
                )
    for c in tmd .contents :
        if not is_running_cb ():
            return
        src_app =os .path .join (work_dir ,f"{c .id :08X}.app")
        if not os .path .exists (src_app ):
            src_app =os .path .join (work_dir ,f"{c .id :08x}.app")
        if not os .path .exists (src_app ):
            raise RuntimeError (T_cb ("err_app_miss").format (f"{c .id :08X}.app"))
        if bool (c .type &0x8000 ):
            shared_state .process_shared_content (
            c .hash ,
            src_app ,
            aes_algo ,
            c .index ,
            c .size ,
            is_running_cb ,
            )
        else :
            dst_app =os .path .join (title_content_dir ,f"{c .id :08x}.app")
            _decrypt_content_file (
            src_app ,
            dst_app ,
            aes_algo ,
            c .index ,
            c .size ,
            is_running_cb ,
            )
    return True
def finalize_dolphin_nand (shared_state :DolphinSharedState ,T_cb ,log_cb =None ):
    wii_root =shared_state .wii_root
    for folder in ("import","meta","shared1","shared2",os .path .join ("shared2","sys"),"sys","tmp","wfs"):
        os .makedirs (os .path .join (wii_root ,folder ),exist_ok =True )
    if not os .path .exists (shared_state .content_map_path ):
        with open (shared_state .content_map_path ,"wb"):
            pass
    sm_data_dir =os .path .join (wii_root ,"title","00000001","00000002","data")
    os .makedirs (sm_data_dir ,exist_ok =True )
    setting_txt_p =os .path .join (sm_data_dir ,"setting.txt")
    if not os .path .exists (setting_txt_p ):
        setting_bytes =generate_setting_txt (shared_state .region )
        _write_bytes_fast (setting_txt_p ,setting_bytes ,T_cb =T_cb )
        if log_cb :
            log_cb (
            T_cb ("log_dolphin_setting_ok").format (
            shared_state .region .upper ()
            )
            )
VWII_WAD_NAMES ={
"0000000700000002":"System Menu",
"0000000100000002":"System Menu",
"0000000700000200":"BC-NAND",
"0000000100000200":"BC-NAND",
"0000000700000201":"BC-WFS",
"0000000100000201":"BC-WFS",
"0007000248414341":"Mii Channel",
"0001000248414341":"Mii Channel",
"0007000248414241":"Wii Shop Channel",
"0001000248414241":"Wii Shop Channel",
"0007000248435641":"Return to Wii U Menu",
"0001000248435641":"Return to Wii U Menu",
"0007000248435550":"Wii Menu Manual (EUR)",
"0001000248435550":"Wii Menu Manual (EUR)",
"0007000248435545":"Wii Menu Manual (USA)",
"0001000248435545":"Wii Menu Manual (USA)",
"000700024843554A":"Wii Menu Manual (JPN)",
"000100024843554A":"Wii Menu Manual (JPN)",
"0007000848435A50":"vWii System Channel (EUR)",
"0001000848435A50":"vWii System Channel (EUR)",
"0007000848435A45":"vWii System Channel (USA)",
"0001000848435A45":"vWii System Channel (USA)",
"0007000848435A4A":"vWii System Channel (JPN)",
"0001000848435A4A":"vWii System Channel (JPN)",
"0007000848414C50":"Region Select (EUR)",
"0001000848414C50":"Region Select (EUR)",
"0007000848414C45":"Region Select (USA)",
"0001000848414C45":"Region Select (USA)",
"0007000848414C4A":"Region Select (JPN)",
"0001000848414C4A":"Region Select (JPN)",
}
def get_vwii_wad_filename (tid :str ,ver :int ,region :str ="",ios_id :int =0 )->str :
    clean =_normalize_tid (tid ).upper ()
    nand_tid =clean
    if nand_tid .startswith ("00000007"):
        nand_tid ="00000001"+nand_tid [8 :]
    elif nand_tid .startswith ("0007"):
        nand_tid ="0001"+nand_tid [4 :]
    tid_formatted =f"({nand_tid [:8 ]}-{nand_tid [8 :]})"
    base_name =""
    if clean .startswith ("00000007000000")or clean .startswith ("00000001000000"):
        ios_hex =clean [-2 :]
        try :
            ios_num =int (ios_hex ,16 )
            if ios_num !=2 :
                base_name =f"IOS{ios_num }-64"
        except ValueError :
            pass
    if not base_name :
        if clean in ("0000000700000002","0000000100000002")and region :
            base_name =f"System Menu ({region .upper ()})"
        else :
            base_name =VWII_WAD_NAMES .get (clean ,"")
    if not base_name :
        for k ,v in VWII_WAD_NAMES .items ():
            if k .upper ()==clean :
                base_name =v
                break
    if not base_name :
        base_name =clean
    id4 =""
    try :
        low_bytes =bytes .fromhex (nand_tid [8 :])
        if len (low_bytes )==4 and all (0x20 <=b <=0x7E for b in low_bytes ):
            id4 ="["+low_bytes .decode ("ascii")+"]"
    except Exception :
        pass
    ios_tag =""
    if ios_id >0 :
        ios_hi =(ios_id >>32 )&0xFFFFFFFF
        ios_lo =ios_id &0xFFFFFFFF
        if ios_hi ==1 and ios_lo >0 :
            ios_tag =f"[IOS{ios_lo }]"
    parts =[f"{base_name }-v{ver }"]
    if id4 :
        parts .append (id4 )
    if ios_tag :
        parts .append (ios_tag )
    parts .append (tid_formatted )
    return " ".join (parts )+".wad"
def pack_title_wad (
tid :str ,
work_dir :str ,
wad_dest_dir :str ,
region :str ,
common_key :bytes ,
T_cb ,
is_running_cb ,
log_cb =None ,
keys_dict =None ,
)->bool :
    clean_tid =_normalize_tid (tid )
    tmd_p =os .path .join (work_dir ,"title.tmd")
    tik_p =os .path .join (work_dir ,"title.tik")
    cert_p =os .path .join (work_dir ,"title.cert")
    if not os .path .exists (tmd_p )or not os .path .exists (tik_p ):
        return False
    tmd ,title_key ,raw_tmd ,raw_tik =_read_tmd_and_title_key (
    tmd_p ,tik_p ,common_key ,T_cb ,log_cb ,expected_tid =clean_tid ,keys_dict =keys_dict
    )
    num_contents =len (tmd .contents )
    tmd_exact_len =0x1E4 +num_contents *36
    clean_tmd =raw_tmd [:tmd_exact_len ]if len (raw_tmd )>=tmd_exact_len else raw_tmd
    clean_tik =bytearray (raw_tik [:0x2A4 ]if len (raw_tik )>=0x2A4 else raw_tik )
    if len (clean_tik )<0x2A4 :
        clean_tik .extend (b"\x00"*(0x2A4 -len (clean_tik )))
    cert_data =b""
    if len (raw_tik )>=0x2A4 +0x700 and len (raw_tmd )>=tmd_exact_len +0x300 :
        ca_cert =raw_tik [0x2A4 +0x300 :0x2A4 +0x700 ]
        cp_cert =raw_tmd [tmd_exact_len :tmd_exact_len +0x300 ]
        xs_cert =raw_tik [0x2A4 :0x2A4 +0x300 ]
        cert_data =ca_cert +cp_cert +xs_cert
    elif os.path.exists(cert_p) and os.path.getsize(cert_p) == 0xA00:
        with open(cert_p, "rb") as fc:
            cert_data = fc.read()
    else:
        raise RuntimeError(T_cb("err_cafe_wad_cert").format(clean_tid.upper()))
    if clean_tik [0x1F1 ]!=0 :
        wii_common_key =None
        if keys_dict :
            wii_common_key =keys_dict .get ("wii_common_key")or keys_dict .get ("wii_key")
        if not wii_common_key :
            wii_common_key =DEFAULT_WII_COMMON_KEY
        tik_tid_bin =bytes (clean_tik [0x1DC :0x1E4 ])if len (clean_tik )>=0x1E4 else tmd .title_id_bin
        iv_tkey =tik_tid_bin +b"\x00"*8
        cipher =Cipher (algorithms .AES (wii_common_key ),modes .CBC (iv_tkey ),backend =default_backend ())
        enc =cipher .encryptor ()
        clean_tik [0x1BF :0x1CF ]=enc .update (title_key )+enc .finalize ()
        clean_tik [0x1F1 ]=0
        clean_tik [4 :0x104 ]=b"\x00"*256
        for val in range (65536 ):
            clean_tik [0x1F2 :0x1F4 ]=struct .pack (">H",val )
            if hashlib .sha1 (clean_tik [0x140 :]).digest ()[0 ]==0 :
                break
    clean_tik =bytes (clean_tik )
    content_entries =[]
    data_size =0
    for c in tmd .contents :
        if not is_running_cb ():
            return False
        app_p =os .path .join (work_dir ,f"{c .id :08X}.app")
        if not os .path .exists (app_p ):
            app_p =os .path .join (work_dir ,f"{c .id :08x}.app")
        if not os .path .exists (app_p ):
            raise RuntimeError (T_cb ("err_app_miss").format (f"{c .id :08X}.app"))
        file_sz =os .path .getsize (app_p )
        aligned_sz =(file_sz +0x3F )&~0x3F
        content_entries .append ((app_p ,file_sz ,aligned_sz ))
        data_size +=aligned_sz
    os .makedirs (wad_dest_dir ,exist_ok =True )
    wad_name =get_vwii_wad_filename (clean_tid ,tmd .title_version ,region ,tmd .system_version )
    wad_path =os .path .join (wad_dest_dir ,wad_name )
    cert_pad =((len (cert_data )+0x3F )&~0x3F )-len (cert_data )
    tik_pad =((len (clean_tik )+0x3F )&~0x3F )-len (clean_tik )
    tmd_pad =((len (clean_tmd )+0x3F )&~0x3F )-len (clean_tmd )
    header =struct .pack (
    ">I2sHIIIIII",
    0x20 ,
    b"Is",
    0 ,
    len (cert_data ),
    0 ,
    len (clean_tik ),
    len (clean_tmd ),
    data_size ,
    0 ,
    )+b"\x00"*0x20
    with open (wad_path ,"wb",buffering =1048576 )as f_out :
        f_out .write (header )
        f_out .write (cert_data )
        if cert_pad >0 :
            f_out .write (b"\x00"*cert_pad )
        f_out .write (clean_tik )
        if tik_pad >0 :
            f_out .write (b"\x00"*tik_pad )
        f_out .write (clean_tmd )
        if tmd_pad >0 :
            f_out .write (b"\x00"*tmd_pad )
        for app_p ,file_sz ,aligned_sz in content_entries :
            if not is_running_cb ():
                return False
            with open (app_p ,"rb",buffering =1048576 )as f_in :
                while True :
                    chunk =f_in .read (1048576 )
                    if not chunk :
                        break
                    f_out .write (chunk )
            pad_len = aligned_sz - file_sz
            if pad_len > 0:
                f_out.write(b"\x00" * pad_len)
    expected_wad_size = 0x40 + len(cert_data) + cert_pad + len(clean_tik) + tik_pad + len(clean_tmd) + tmd_pad + data_size
    actual_wad_size = os.path.getsize(wad_path)
    if actual_wad_size != expected_wad_size:
        force_remove(wad_path, T_cb, log_cb)
        raise RuntimeError(T_cb("err_io_write_incomplete").format(wad_name, actual_wad_size, expected_wad_size))
    if log_cb:
        sz_mb = round(actual_wad_size / (1024 * 1024), 2)
        log_cb(T_cb("log_wad_pack_ok").format(wad_name, sz_mb))
    return True
