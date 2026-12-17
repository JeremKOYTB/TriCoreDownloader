import sys
import os
import re
import stat
import shutil
import time
import threading
import traceback
from datetime import datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from PyQt6.QtCore import QThread, pyqtSignal

from .system_titles import get_system_title_ids
from .core_3ds import extract_cia
from .worker_ops import (
    get_yls_db,
    resolve_latest_system_version,
    download_raw_files,
    verify_integrity,
    pack_cia,
    clear_meta_cache,
    abort_downloads,
    reset_downloads,
    fetch_tmd_bytes,
)
from ..app_utils_dialogs import reset_transfer_stats, begin_extract_phase, add_extract_bytes, set_transfer_phase
from ..disk_space import estimate_total_size, required_bytes, ensure_free_space
from ..Languages.locales import get_locale_dict
from ..config import format_title_label
from ..app_downloader import create_downloader
from .core_3ds import check_boot9

RE_CTR_FW = re.compile(r"^(\d+)\.(\d+)\.(\d+)-(\d+)$")
VALID_PREFIXES = (
    "00040010",
    "0004001B",
    "00040030",
    "00040130",
    "00040138",
    "0004009B",
    "000400DB",
    "0004800",
)
PRIORITY_HEAVY_CTR_PREFIXES = (
    "0004009B",
    "000400DB",
    "00040030",
    "00040010",
    "00048005",
    "00048004",
    "00040138",
)
REGION_TO_LETTER = {
    "EUR": "E",
    "USA": "U",
    "JPN": "J",
    "KOR": "K",
    "CHN": "C",
    "TWN": "T",
    "AUS": "E",
}


def _rmtree_onerror(func, path, *args):
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        func(path)
    except Exception:
        pass


def _dir_total_size(path: Path) -> int:
    total = 0
    try:
        with os.scandir(path) as it:
            for entry in it:
                if entry.is_file(follow_symlinks=False):
                    total += entry.stat(follow_symlinks=False).st_size
    except OSError:
        pass
    return total


class CtrDownloaderWorker(QThread):
    log_signal = pyqtSignal(str)
    log_replace_signal = pyqtSignal(str)
    progress_signal = pyqtSignal(int, int)
    finished_signal = pyqtSignal(bool, str)

    ask_overwrite_signal = pyqtSignal(str)

    def __init__(self, target_fw: str, is_new_3ds: bool, config: dict):
        super().__init__()
        self.target_fw = str(target_fw).strip()
        self.is_new_3ds = bool(is_new_3ds)
        self.config = config
        self._is_stopped = False
        self._step_lock = threading.Lock()
        self._overwrite_choice = None
        self._overwrite_event = threading.Event()

        cpu_count = os.cpu_count() or 4
        if cpu_count <= 2:
            self.max_workers_dl = 4
            self.max_workers_cpu = 2
            self.max_workers_build = 1
        elif cpu_count <= 4:
            self.max_workers_dl = 8
            self.max_workers_cpu = 4
            self.max_workers_build = 2
        elif cpu_count <= 8:
            self.max_workers_dl = 12
            self.max_workers_cpu = 6
            self.max_workers_build = 4
        else:
            self.max_workers_dl = min(32, max(16, cpu_count * 2))
            self.max_workers_cpu = min(16, max(6, cpu_count - 2))
            self.max_workers_build = min(8, max(4, cpu_count // 2))

        self.lang = str(self.config.get("lang", "EN")).upper()
        self._lang_dict = get_locale_dict(self.lang)

        self._current_out_dir = None
        self._current_extract_dir = None
        self._current_tmp_dir = None
        self._owns_out_dir = False
        self._owns_extract_dir = False
        self._active_executor = None
        self._last_replace_text = ""
        self._last_replace_ts = 0.0
        self.extraction_warning = None

    def receive_overwrite_choice(self, choice):
        self._overwrite_choice = bool(choice)
        self._overwrite_event.set()

    def prompt_overwrite(self, version_label):
        if self._is_stopped:
            return False
        self._overwrite_choice = None
        self._overwrite_event.clear()
        self.ask_overwrite_signal.emit(str(version_label))
        self._overwrite_event.wait()
        return bool(self._overwrite_choice) and not self._is_stopped

    def T(self, key, default=None):
        return self._lang_dict.get(key, default if default is not None else key)

    def debug_log(self, msg, raw=False):
        if self.config.get("advanced_logs", False):
            text = str(msg)
            if raw:
                self.log_signal.emit(text)
            else:
                now = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                self.log_signal.emit(f"[{now}] {text}")

    def stop(self):
        self._is_stopped = True
        self._overwrite_event.set()
        abort_downloads()
        if self._active_executor:
            try:
                self._active_executor.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass

    def _is_stopped_cb(self):
        return self._is_stopped

    def _emit_replace_throttled(self, text: str, force: bool = False):
        now = time.monotonic()
        if force or (text != self._last_replace_text and (now - self._last_replace_ts) >= 0.03):
            self._last_replace_text = text
            self._last_replace_ts = now
            self.log_replace_signal.emit(text)

    @staticmethod
    def _verify_extracted_tree(extract_dir):
        if not extract_dir or not os.path.isdir(extract_dir):
            return 0, 0
        valid_dirs = 0
        total_files = 0
        try:
            top_entries = list(os.scandir(extract_dir))
        except OSError:
            return 0, 0
        for top in top_entries:
            if not top.is_dir(follow_symlinks=False):
                continue
            dir_files = 0
            stack = [top.path]
            while stack:
                cur = stack.pop()
                try:
                    with os.scandir(cur) as it:
                        for entry in it:
                            if entry.is_dir(follow_symlinks=False):
                                stack.append(entry.path)
                            elif entry.is_file(follow_symlinks=False):
                                try:
                                    entry.stat(follow_symlinks=False)
                                    dir_files += 1
                                except OSError:
                                    pass
                except OSError:
                    pass
            if dir_files == 0:
                shutil.rmtree(top.path, ignore_errors=True)
            else:
                valid_dirs += 1
                total_files += dir_files
        return valid_dirs, total_files

    def _robust_rmtree(self, path: Path):
        if not path or not isinstance(path, Path) or not path.exists():
            return
        from ..config import safe_rmtree
        for _ in range(3):
            try:
                safe_rmtree(path, on_error=_rmtree_onerror)
                if not path.exists():
                    return
            except Exception:
                pass
            time.sleep(0.05)
        shutil.rmtree(path, ignore_errors=True)

    def _emergency_cleanup(self):
        if self._active_executor:
            self._active_executor.shutdown(wait=True, cancel_futures=True)
            self._active_executor = None
        clear_meta_cache()
        if self._owns_out_dir:
            self._robust_rmtree(self._current_out_dir)
            if self._owns_extract_dir and self._current_extract_dir:
                self._robust_rmtree(self._current_extract_dir)
            if not self._current_out_dir.exists():
                self.log_signal.emit(self.T("log_ctr_all_removed"))

    def _text_bar(self, prefix: str, percent: int, width: int = 20) -> str:
        percent = max(0, min(100, percent))
        filled = (percent * width) // 100 if width > 0 else 0
        empty_char = " " if sys.platform == "win32" or os.name == "nt" else "░"
        bar = "█" * filled + empty_char * (width - filled)
        steps = ("step_dl", "step_verify", "step_build", "step_decrypt", "step_ctr_extract")
        label_width = max(len(self.T(step)) for step in steps)
        return f" {prefix:<{label_width}} [{bar}] {int(percent):>3}%"

    def _verify_title(
        self, t_id, t_dir, version, log_callback, verbose_logs, boot9_path, check_hashes
    ):
        def check():
            return verify_integrity(
                t_id,
                t_dir,
                self.T,
                self._is_stopped_cb,
                log_callback,
                verbose_logs,
                boot9_path,
                check_hashes,
            )

        if check():
            return True
        if self._is_stopped:
            return False
        log_callback(
            self.T("log_ctr_retry_title").format(format_title_label("CTR", t_id))
        )
        success, _ = download_raw_files(
            t_id,
            t_dir,
            version,
            self.T,
            self._is_stopped_cb,
            log_callback,
            verbose_logs,
            self._aria2,
        )
        return success and check()

    def _extract_title(self, t_id, boot9_path, log_callback, verbose_logs):
        cia_files = sorted(self._current_out_dir.glob(f"{t_id}_v*.cia"))
        if not cia_files:
            return False
        cia_path = cia_files[-1]
        extract_dir = self._current_extract_dir or (
            self._current_out_dir.parent / f"Extracted_{self._current_out_dir.name}"
        )
        return extract_cia(
            cia_path,
            extract_dir,
            self.T,
            boot9_path=boot9_path,
            is_stopped_cb=self._is_stopped_cb,
            log_cb=log_callback,
            advanced_logs=verbose_logs,
        )

    def run(self):
        try:
            clear_meta_cache()
            reset_downloads()
            start_time = time.monotonic()
            is_latest_mode = self.target_fw in ("LATEST", "AUTO")
            verbose_logs = bool(self.config.get("advanced_logs", False))
            will_decrypt = bool(self.config.get("decrypt_cia", False))
            will_extract = bool(self.config.get("extract_ctr", False))
            boot9_path = self.config.get("boot9_path") or self.config.get("boot9", None)
            boot9_ready = False

            def log_callback(msg):
                if verbose_logs:
                    self.debug_log(msg)
                else:
                    self.log_signal.emit(str(msg))

            if verbose_logs:
                self.debug_log("==================================================", raw=True)
                self.debug_log(self.T("log_ctr_banner_init"), raw=True)
                self.debug_log("==================================================", raw=True)
                self.debug_log(
                    self.T("log_ctr_pool_config").format(
                        self.max_workers_dl, self.max_workers_cpu, self.max_workers_build
                    )
                )

            needs_boot9 = will_decrypt or will_extract
            boot9_file = str(boot9_path).strip("\"'") if boot9_path else ""
            has_boot9_file = bool(boot9_file) and Path(boot9_file).is_file()

            if needs_boot9 and not has_boot9_file:
                self.log_signal.emit("\n[!] " + self.T("err_boot9_missing_fatal"))
                self.finished_signal.emit(False, "BOOT9_MISSING")
                return

            boot9_valid = has_boot9_file and check_boot9(boot9_file) == "ok"
            if needs_boot9 and not boot9_valid:
                self.log_signal.emit(
                    "\n[!] " + self.T("err_boot9_corrupt").format(Path(boot9_file).name)
                )
                self.finished_signal.emit(False, "BOOT9_CORRUPT")
                return

            if boot9_valid:
                if verbose_logs:
                    self.debug_log(self.T("log_boot9_precheck"))
                try:
                    from pyctr.crypto import CryptoEngine
                    resolved_b9 = str(Path(boot9_file).resolve())
                    _ = CryptoEngine(boot9=resolved_b9)
                    boot9_ready = True
                    if verbose_logs:
                        try:
                            self.debug_log(self.T("log_boot9_ok").format(resolved_b9))
                        except IndexError:
                            self.debug_log(self.T("log_boot9_ok"))
                except Exception as e:
                    if needs_boot9:
                        self.log_signal.emit(
                            "\n[!] " + self.T("err_boot9_corrupt").format(e)
                        )
                        self.finished_signal.emit(False, "BOOT9_CORRUPT")
                        return

            if not boot9_ready:
                self.log_signal.emit(self.T("log_ctr_no_boot9_hash"))

            display_region = self.config.get("ctr_region", "EUR")
            region_key = "EUR" if display_region == "AUS" else display_region
            target_sys_ver = None

            if verbose_logs:
                self.debug_log(self.T("log_region_forced").format(f"{display_region} (NUS: {region_key})"))

            if not is_latest_mode:
                match = RE_CTR_FW.match(self.target_fw)
                if match:
                    target_sys_ver = tuple(int(x) for x in match.groups()[:4])
                else:
                    self.log_signal.emit("\n[!] " + self.T("err_invalid_fw_format"))
                    self.finished_signal.emit(False, "INVALID_FW_FORMAT")
                    return

            model_tag = "NEW" if self.is_new_3ds else "OLD"
            target_ids = list(get_system_title_ids(region_key, self.is_new_3ds))

            if not target_ids:
                self.log_signal.emit(
                    "\n[!] " + self.T("err_no_title_id").format(region_key)
                )
                self.finished_signal.emit(False, "NO_TITLE_ID_DB")
                return

            titles_to_download = []
            if is_latest_mode:
                db_pool = {}
            else:
                if verbose_logs:
                    sys_label = "ctr + ktr" if self.is_new_3ds else "ctr"
                    try:
                        self.debug_log(self.T("log_query_servers").format(sys_label))
                    except IndexError:
                        self.debug_log(self.T("log_query_servers"))

                def db_log_cb(msg):
                    self.log_signal.emit(f"[*] {msg}")

                if self.is_new_3ds:
                    with ThreadPoolExecutor(max_workers=2) as db_exec:
                        f_ctr = db_exec.submit(get_yls_db, "ctr", self._is_stopped_cb, db_log_cb, self.T)
                        f_ktr = db_exec.submit(get_yls_db, "ktr", self._is_stopped_cb, db_log_cb, self.T)
                        db_pool = f_ctr.result()
                        db_ktr = f_ktr.result()
                    if self._is_stopped:
                        return self._handle_stop()
                    if region_key in db_ktr:
                        if region_key not in db_pool:
                            db_pool[region_key] = {}
                        for t_id, versions in db_ktr[region_key].items():
                            db_pool[region_key][t_id] = versions
                else:
                    db_pool = get_yls_db("ctr", self._is_stopped_cb, db_log_cb, self.T)

            if self._is_stopped:
                return self._handle_stop()

            region_db = db_pool.get(region_key, {})
            if verbose_logs and not is_latest_mode:
                self.debug_log(
                    self.T("log_ctr_yls8_resolved").format(
                        region_key, len(region_db)
                    )
                )

            if is_latest_mode:
                highest_fw_tuple = (0, 0, 0, 0)
                for versions in region_db.values():
                    for fw_tuple, _ in versions:
                        if fw_tuple > highest_fw_tuple:
                            highest_fw_tuple = fw_tuple

                if highest_fw_tuple != (0, 0, 0, 0):
                    fw_letter = REGION_TO_LETTER.get(region_key, "E")
                    self.target_fw = f"{highest_fw_tuple[0]}.{highest_fw_tuple[1]}.{highest_fw_tuple[2]}-{highest_fw_tuple[3]}{fw_letter}"

            if is_latest_mode and self.target_fw in ("LATEST", "AUTO"):
                try:
                    resolved = resolve_latest_system_version(region_key, self._is_stopped_cb)
                except Exception:
                    resolved = None
                if self._is_stopped:
                    return self._handle_stop()
                if resolved:
                    fw_letter = REGION_TO_LETTER.get(region_key, "E")
                    major, minor, micro, nup = resolved
                    nup_part = f"-{nup}" if nup is not None else ""
                    self.target_fw = f"{major}.{minor}.{micro}{nup_part}{fw_letter}"

            self.log_signal.emit(self.T("log_dl_fw_target").format(self.target_fw))

            server_titles = set(region_db.keys())
            local_titles = set(target_ids)
            if self.is_new_3ds:
                local_titles.update(get_system_title_ids(region_key, False))

            missing_titles = server_titles - local_titles
            if missing_titles:
                filtered_new_titles = sorted(
                    t for t in missing_titles if t.startswith(VALID_PREFIXES)
                )
                if filtered_new_titles:
                    target_ids.extend(filtered_new_titles)
                    if verbose_logs:
                        self.debug_log(
                            self.T("log_mapped_modules").format(
                                len(filtered_new_titles), ", ".join(filtered_new_titles[:6])
                            )
                        )

            seen_tids = set()
            for t_id in target_ids:
                t_up = t_id.strip().upper()
                if not t_up or t_up in seen_tids:
                    continue
                seen_tids.add(t_up)

                versions = region_db.get(t_up, [])
                if not versions:
                    if is_latest_mode:
                        titles_to_download.append((t_up, None))
                    continue

                if is_latest_mode:
                    optimal_tv = max(versions, key=lambda x: x[1])[1]
                    titles_to_download.append((t_up, optimal_tv))
                else:
                    optimal_tv, optimal_sv = None, None
                    for sv, tv in versions:
                        if sv <= target_sys_ver:
                            if optimal_sv is None or sv > optimal_sv or (sv == optimal_sv and tv > optimal_tv):
                                optimal_sv = sv
                                optimal_tv = tv
                    if optimal_tv is not None:
                        titles_to_download.append((t_up, optimal_tv))

            def _dl_priority_key(item):
                tid_str = item[0]
                for idx_p, pref in enumerate(PRIORITY_HEAVY_CTR_PREFIXES):
                    if tid_str.startswith(pref):
                        return (idx_p, tid_str)
                return (len(PRIORITY_HEAVY_CTR_PREFIXES), tid_str)

            titles_to_download.sort(key=_dl_priority_key)

            total_titles = len(titles_to_download)
            if total_titles == 0:
                self.log_signal.emit("\n[!] " + self.T("err_no_valid_titles"))
                self.finished_signal.emit(False, "NO_VALID_TITLES")
                return

            if verbose_logs:
                try:
                    self.debug_log(
                        self.T("log_resolve_versions").format(
                            total_titles, self.target_fw, model_tag
                        )
                    )
                except IndexError:
                    self.debug_log(self.T("log_resolve_versions"))

            base_out_dir = Path(self.config.get("output_dir", "output"))
            fw_folder_name = f"{self.target_fw.replace('.', '_').replace('-', '_')}_{display_region}_{model_tag}"

            self._current_out_dir = base_out_dir / fw_folder_name
            self._current_extract_dir = base_out_dir / f"Extracted_{fw_folder_name}"
            self._current_tmp_dir = self._current_out_dir / "tmp"

            total_bytes, unknown_sizes = estimate_total_size(
                titles_to_download,
                lambda item: fetch_tmd_bytes(item[0], item[1], self._is_stopped_cb),
                self.max_workers_dl,
                self._is_stopped_cb,
            )
            if self._is_stopped:
                return self._handle_stop()
            reset_transfer_stats(total_bytes)
            if total_bytes > 0:
                needed = required_bytes(total_bytes, 1 + int(will_decrypt) + int(will_extract))
                if verbose_logs:
                    self.debug_log(
                        self.T("log_disk_estimate").format(
                            f"{total_bytes / 1024 ** 3:.2f}", f"{needed / 1024 ** 3:.2f}", unknown_sizes
                        )
                    )
                ensure_free_space(base_out_dir, needed, self.T)

            if (self._current_out_dir.exists() and any(self._current_out_dir.iterdir())) or (
                will_extract
                and self._current_extract_dir.exists()
                and any(self._current_extract_dir.iterdir())
            ):
                asked_at = time.monotonic()
                overwrite = self.prompt_overwrite(fw_folder_name)
                start_time += time.monotonic() - asked_at
                if not overwrite:
                    self.log_signal.emit(f"\n[!] {self.T('log_action_cancelled')}")
                    self.finished_signal.emit(False, "CANCELLED")
                    return
                if verbose_logs:
                    self.debug_log(self.T("log_folder_cleared"))
                self._robust_rmtree(self._current_out_dir)
                if will_extract and self._current_extract_dir.exists():
                    self._robust_rmtree(self._current_extract_dir)

            self._current_out_dir.mkdir(parents=True, exist_ok=True)
            self._owns_out_dir = True
            self._owns_extract_dir = will_extract
            self._current_tmp_dir.mkdir(parents=True, exist_ok=True)

            w_dl = 65
            w_vr = 10
            w_bld = 15
            w_dec = 10 if will_decrypt else 0
            w_ext = 10 if will_extract else 0
            global_total_steps = total_titles * (w_dl + w_vr + w_bld + w_dec + w_ext)
            title_versions = dict(titles_to_download)
            global_current_step = 0

            if not verbose_logs:
                self.log_signal.emit(self.T("log_titles_found").format(total_titles))

            self._aria2 = create_downloader(
                self.config, self.T, self.log_signal.emit, self.debug_log if verbose_logs else None
            )

            successful_downloads = []
            failed_downloads = []
            completed_downloads = 0
            set_transfer_phase("download")

            if verbose_logs:
                self.debug_log("\n==================================================", raw=True)
                self.debug_log(self.T("log_phase1_start").format(total_titles).strip(), raw=True)
                self.debug_log("==================================================", raw=True)
            else:
                init_bar = self._text_bar(self.T("step_dl"), 0)
                self._last_replace_text = init_bar
                self.log_signal.emit(init_bar)

            self._active_executor = ThreadPoolExecutor(max_workers=self.max_workers_dl)
            with self._active_executor as executor:
                future_to_tid = {}
                for t_id, ver in titles_to_download:
                    if self._is_stopped:
                        break
                    tmp_title_dir = self._current_tmp_dir / t_id
                    tmp_title_dir.mkdir(parents=True, exist_ok=True)
                    try:
                        future = executor.submit(
                            download_raw_files,
                            t_id,
                            tmp_title_dir,
                            ver,
                            self.T,
                            self._is_stopped_cb,
                            log_callback,
                            verbose_logs,
                            self._aria2,
                        )
                        future_to_tid[future] = (t_id, tmp_title_dir)
                    except RuntimeError:
                        break

                for future in as_completed(future_to_tid):
                    if self._is_stopped:
                        break
                    t_id, tmp_title_dir = future_to_tid[future]
                    completed_downloads += 1
                    global_current_step += w_dl

                    try:
                        success, err_code = future.result()
                        percent = (completed_downloads * 100) // total_titles
                        self.progress_signal.emit(
                            global_current_step, global_total_steps
                        )

                        if success:
                            successful_downloads.append((t_id, tmp_title_dir))
                        else:
                            failed_downloads.append((t_id, err_code))

                        if not verbose_logs:
                            self._emit_replace_throttled(
                                self._text_bar(self.T("step_dl"), percent),
                                force=(completed_downloads == total_titles),
                            )
                    except Exception as e:
                        failed_downloads.append((t_id, str(e)))

            set_transfer_phase("verify")
            self._active_executor = None
            if self._is_stopped:
                return self._handle_stop()
            if not successful_downloads:
                raise RuntimeError(self.T("err_phase1_fail"))

            blocking_failures = [
                (tid, err)
                for tid, err in failed_downloads
                if err != 404 or title_versions.get(tid) is not None
            ]
            if blocking_failures:
                self.log_signal.emit("\n\n[!] " + self.T("warn_dl_failures"))
                for tid, err in blocking_failures:
                    t_lbl = format_title_label("CTR", tid)
                    self.log_signal.emit(
                        f"    • {t_lbl} " + self.T("err_network_code").format(err)
                    )
                raise RuntimeError(self.T("err_ctr_incomplete").format(len(blocking_failures)))

            total_verify = len(successful_downloads)
            verified_titles = []
            completed_verifications = 0

            if verbose_logs:
                self.debug_log("\n==================================================", raw=True)
                self.debug_log(self.T("log_phase2_start").format(total_verify).strip(), raw=True)
                self.debug_log("==================================================", raw=True)
            else:
                self.log_signal.emit("")
                init_bar = self._text_bar(self.T("step_verify"), 0)
                self._last_replace_text = init_bar
                self.log_signal.emit(init_bar)

            self._active_executor = ThreadPoolExecutor(max_workers=self.max_workers_cpu)
            with self._active_executor as executor:
                future_to_tid = {}
                for t_id, t_dir in successful_downloads:
                    if self._is_stopped:
                        break
                    try:
                        future = executor.submit(
                            self._verify_title,
                            t_id,
                            t_dir,
                            title_versions.get(t_id),
                            log_callback,
                            verbose_logs,
                            boot9_path,
                            boot9_ready,
                        )
                        future_to_tid[future] = (t_id, t_dir)
                    except RuntimeError:
                        break

                for future in as_completed(future_to_tid):
                    if self._is_stopped:
                        break
                    t_id, t_dir = future_to_tid[future]
                    completed_verifications += 1
                    global_current_step += w_vr

                    try:
                        is_valid = future.result()
                        if not is_valid:
                            if self._is_stopped:
                                return self._handle_stop()
                            raise RuntimeError(
                                self.T("err_ctr_verify_title").format(
                                    format_title_label("CTR", t_id)
                                )
                            )

                        percent = (completed_verifications * 100) // total_verify
                        self.progress_signal.emit(
                            global_current_step, global_total_steps
                        )
                        verified_titles.append((t_id, t_dir, _dir_total_size(t_dir)))

                        if not verbose_logs:
                            self._emit_replace_throttled(
                                self._text_bar(self.T("step_verify"), percent),
                                force=(completed_verifications == total_verify),
                            )
                    except Exception as e:
                        if self._is_stopped:
                            return self._handle_stop()
                        raise RuntimeError(self.T("err_verify_fail").format(e))

            self._active_executor = None
            if self._is_stopped:
                return self._handle_stop()

            total_build = len(verified_titles)
            verified_titles.sort(key=lambda x: (-x[2], x[0]))
            built_titles = []
            completed_builds = 0
            set_transfer_phase("busy")

            if verbose_logs:
                self.debug_log("\n==================================================", raw=True)
                self.debug_log(self.T("log_phase3_start").format(total_build).strip(), raw=True)
                self.debug_log("==================================================", raw=True)
            else:
                self.log_signal.emit("")
                init_bar = self._text_bar(self.T("step_build"), 0)
                self._last_replace_text = init_bar
                self.log_signal.emit(init_bar)

            self._active_executor = ThreadPoolExecutor(max_workers=self.max_workers_build)
            with self._active_executor as executor:
                future_to_build = {}
                for t_id, t_dir, t_sz in verified_titles:
                    if self._is_stopped:
                        break
                    fut = executor.submit(
                        pack_cia,
                        t_id,
                        t_dir,
                        self._current_out_dir,
                        self.T,
                        boot9_path=boot9_path,
                        is_stopped_cb=self._is_stopped_cb,
                        log_callback=log_callback,
                        decrypt=False,
                        advanced_logs=verbose_logs,
                    )
                    future_to_build[fut] = (t_id, t_dir, t_sz)

                for fut in as_completed(future_to_build):
                    if self._is_stopped:
                        break
                    t_id, t_dir, t_sz = future_to_build[fut]
                    try:
                        success = fut.result()
                        if not success:
                            if self._is_stopped:
                                return self._handle_stop()
                            raise RuntimeError(
                                self.T("err_build_failed").format(
                                    format_title_label("CTR", t_id)
                                )
                            )

                        with self._step_lock:
                            completed_builds += 1
                            global_current_step += w_bld
                            built_titles.append((t_id, t_dir, t_sz))
                            percent = (completed_builds * 100) // total_build
                            self.progress_signal.emit(global_current_step, global_total_steps)
                            if not verbose_logs:
                                self._emit_replace_throttled(
                                    self._text_bar(self.T("step_build"), percent),
                                    force=(completed_builds == total_build),
                                )
                    except Exception as e:
                        if self._is_stopped:
                            return self._handle_stop()
                        raise RuntimeError(self.T("err_assemble_fail").format(e))

            self._active_executor = None
            if self._is_stopped:
                return self._handle_stop()

            failed_decrypts = []
            failed_extractions = []

            if will_decrypt and built_titles:
                built_titles.sort(key=lambda x: (-x[2], x[0]))
                total_decrypt = len(built_titles)
                completed_decrypts = 0

                if verbose_logs:
                    self.debug_log("\n==================================================", raw=True)
                    try:
                        self.debug_log(self.T("log_phase4_start").format(total_decrypt).strip(), raw=True)
                    except IndexError:
                        self.debug_log(self.T("log_phase4_start").strip(), raw=True)
                    self.debug_log("==================================================", raw=True)
                    self.debug_log(self.T("log_3ds_start_decrypt"))
                else:
                    self.log_signal.emit("")
                    init_bar = self._text_bar(self.T("step_decrypt"), 0)
                    self._last_replace_text = init_bar
                    self.log_signal.emit(init_bar)

                self._active_executor = ThreadPoolExecutor(max_workers=self.max_workers_build)
                with self._active_executor as executor:
                    future_to_dec = {}
                    for t_id, t_dir, _ in built_titles:
                        if self._is_stopped:
                            break
                        fut = executor.submit(
                            pack_cia,
                            t_id,
                            t_dir,
                            self._current_out_dir,
                            self.T,
                            boot9_path=boot9_path,
                            is_stopped_cb=self._is_stopped_cb,
                            log_callback=log_callback,
                            decrypt=True,
                            advanced_logs=verbose_logs,
                        )
                        future_to_dec[fut] = (t_id, t_dir)

                    for fut in as_completed(future_to_dec):
                        if self._is_stopped:
                            break
                        t_id, t_dir = future_to_dec[fut]
                        try:
                            success = fut.result()
                        except Exception as e:
                            success = False
                            log_callback(str(e))
                        if self._is_stopped:
                            return self._handle_stop()
                        if not success:
                            failed_decrypts.append(t_id)
                            self.log_signal.emit(
                                "\n[!] " + self.T("err_decrypt_fail").format(
                                    format_title_label("CTR", t_id)
                                )
                            )

                        with self._step_lock:
                            completed_decrypts += 1
                            global_current_step += w_dec
                            percent = (completed_decrypts * 100) // total_decrypt
                            self.progress_signal.emit(
                                global_current_step, global_total_steps
                            )
                            if not verbose_logs:
                                self._emit_replace_throttled(
                                    self._text_bar(self.T("step_decrypt"), percent),
                                    force=(completed_decrypts == total_decrypt),
                                )

                self._active_executor = None
                if self._is_stopped:
                    return self._handle_stop()

            self.extraction_warning = None
            if will_extract and built_titles:
                total_extract = len(built_titles)
                completed_extractions = 0
                cia_sizes = {}
                for t_id, _, _ in built_titles:
                    found = sorted(self._current_out_dir.glob(f"{t_id}_v*.cia"))
                    cia_sizes[t_id] = found[-1].stat().st_size if found else 0
                begin_extract_phase(sum(cia_sizes.values()))

                if verbose_logs:
                    self.debug_log("\n==================================================", raw=True)
                    self.debug_log(self.T("log_ctr_phase_extract").format(total_extract), raw=True)
                    self.debug_log("==================================================", raw=True)
                else:
                    self.log_signal.emit("")
                    init_bar = self._text_bar(self.T("step_ctr_extract"), 0)
                    self._last_replace_text = init_bar
                    self.log_signal.emit(init_bar)

                try:
                    self._active_executor = ThreadPoolExecutor(max_workers=self.max_workers_build)
                    with self._active_executor as executor:
                        future_to_ext = {}
                        for t_id, _, _ in built_titles:
                            if self._is_stopped:
                                break
                            fut = executor.submit(
                                self._extract_title,
                                t_id,
                                boot9_path,
                                log_callback,
                                verbose_logs,
                            )
                            future_to_ext[fut] = t_id

                        for fut in as_completed(future_to_ext):
                            if self._is_stopped:
                                break
                            t_id = future_to_ext[fut]
                            try:
                                success = fut.result()
                            except Exception as e:
                                success = False
                                log_callback(str(e))
                            if not success and not self._is_stopped:
                                failed_extractions.append(t_id)

                            add_extract_bytes(cia_sizes.get(t_id, 0))
                            completed_extractions += 1
                            global_current_step += w_ext
                            percent = (completed_extractions * 100) // total_extract
                            self.progress_signal.emit(global_current_step, global_total_steps)
                            if not verbose_logs:
                                self._emit_replace_throttled(
                                    self._text_bar(self.T("step_ctr_extract"), percent),
                                    force=(completed_extractions == total_extract),
                                )

                    self._active_executor = None
                    if self._is_stopped:
                        return self._handle_stop()

                    set_transfer_phase("busy")
                    valid_dirs, verified_files = self._verify_extracted_tree(self._current_extract_dir)
                    if failed_extractions or valid_dirs == 0 or verified_files == 0:
                        self._robust_rmtree(self._current_extract_dir)
                        self.extraction_warning = self.T("msg_extract_verify_failed")
                        self.log_signal.emit(f"\n[!] {self.extraction_warning}")
                    elif verbose_logs:
                        self.debug_log(
                            self.T("log_extract_verified").format(valid_dirs, verified_files)
                        )
                except Exception as ext_err:
                    self._active_executor = None
                    if self._is_stopped:
                        return self._handle_stop()
                    self._robust_rmtree(self._current_extract_dir)
                    self.extraction_warning = self.T("msg_extract_failed_generic").format(ext_err)
                    self.log_signal.emit(f"\n[!] {self.extraction_warning}")

            self._robust_rmtree(self._current_tmp_dir)
            self._current_tmp_dir = None
            self._owns_out_dir = False
            self._owns_extract_dir = False

            elapsed_time = time.monotonic() - start_time

            if failed_downloads:
                self.log_signal.emit("\n\n[!] " + self.T("warn_dl_failures"))
                for tid, err in failed_downloads:
                    t_lbl = format_title_label("CTR", tid)
                    self.log_signal.emit(
                        f"    • {t_lbl} " + self.T("err_network_code").format(err)
                    )

            for failures, warning_key in (
                (failed_decrypts, "warn_ctr_decrypt_failures"),
                (failed_extractions, "warn_ctr_extract_failures"),
            ):
                if failures:
                    self.log_signal.emit("\n\n[!] " + self.T(warning_key))
                    for tid in sorted(failures):
                        self.log_signal.emit(
                            f"    • {format_title_label('CTR', tid)}"
                        )

            self.log_signal.emit("\n==================================================")
            self.log_signal.emit(
                self.T("log_success_final").format(self._current_out_dir)
            )

            try:
                stats_msg = self.T("log_stats_full").format(
                    elapsed_time, len(built_titles), total_titles
                )
            except Exception:
                stats_msg = self.T("log_stats_full").format(
                    f"{elapsed_time:.2f}", len(built_titles), total_titles
                )
            self.log_signal.emit(stats_msg)

            self.log_signal.emit("==================================================")

            self.progress_signal.emit(global_total_steps, global_total_steps)
            self.finished_signal.emit(True, str(self._current_out_dir))

        except Exception as e:
            if self._is_stopped:
                return self._handle_stop()

            if verbose_logs:
                self.log_signal.emit("\n==================================================")
                self.log_signal.emit(traceback.format_exc())

            self.log_signal.emit("\n[!] " + self.T("err_critical_abort"))
            self.log_signal.emit(" ▸ " + str(e))
            self.log_signal.emit(self.T("log_emergency_cleanup"))
            self._emergency_cleanup()
            self.finished_signal.emit(False, str(e))

        finally:
            if self._active_executor:
                self._active_executor.shutdown(wait=False, cancel_futures=True)

    def _handle_stop(self):
        self.log_signal.emit("\n\n[!] " + self.T("log_cancelled"))
        self._emergency_cleanup()
        self.finished_signal.emit(False, "STOPPED")
