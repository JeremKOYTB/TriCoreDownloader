import os
import sys
import json
import shutil
import time
import re
import threading
import traceback
import concurrent .futures
from datetime import datetime
from pathlib import Path
from PyQt6 .QtCore import QThread ,pyqtSignal
from ..Languages .locales import get_locale_dict
from ..config import safe_rmtree
from ..app_utils_dialogs import SocketAborter
from ..app_downloader import create_downloader
from .wiiu_core import (
    DEFAULT_ESPRESSO_KEY,
    DEFAULT_WII_COMMON_KEY,
    get_common_key,
    is_authentic_cafe_build,
    is_known_cafe_build_any_region,
    parse_cafe_target_fw,
    parse_fw_tuple,
    parse_key_input,
    resolve_authentic_build_versions,
)
from .worker_ops import (
    verify_common_key_online,
    get_default_cert,
    download_title_files,
    verify_title_integrity,
    process_title,
    get_yls8_versions,
    load_wup_csv_texts,
    create_optimized_session,
    process_title_dolphin,
    vwii_tid_to_nand_tid,
    finalize_dolphin_nand,
    DolphinSharedState,
    pack_title_wad,
    clear_manifest_cache,
    fetch_tmd_bytes,
)
from ..app_utils_dialogs import reset_transfer_stats, begin_extract_phase, add_extract_bytes, set_transfer_phase
from ..disk_space import estimate_total_size, required_bytes, ensure_free_space
PRIORITY_HEAVY_TIDS ={
"0005001010040000","0005001010040100","0005001010040200",
"000500301001200a","000500301001210a","000500301001220a",
"000500301001400a","000500301001410a","000500301001420a",
"000500301001600a","000500301001610a","000500301001620a",
"000500101004a000","000500101004a100","000500101004a200",
"0005001010047000","0005001010047100","0005001010047200",
"000500101005a000","000500101005a100","000500101005a200",
"0005001010062000","0005001010062100","0005001010062200",
"0005001010044000","0005001010044100","0005001010044200",
"0005001010048000","0005001010048100","0005001010048200",
"0005001010049000","0005001010049100","0005001010049200",
"000500101004b000","000500101004b100","000500101004b200",
"000500101004c000","000500101004c100","000500101004c200",
"000500101004d000","000500101004d100","000500101004d200",
"000500301001300a","000500301001310a","000500301001320a",
"000500301001500a","000500301001510a","000500301001520a",
"000500101004e000","000500101004e100","000500101004e200",
}
def _fast_rmtree(target_dir: Path):
    if not target_dir.exists():
        return
    for _ in range(3):
        try:
            safe_rmtree(target_dir)
            if not target_dir.exists():
                return
        except Exception:
            pass
        time.sleep(0.05)
class CafeDownloaderWorker (QThread ):
    log_signal =pyqtSignal (str )
    log_replace_signal =pyqtSignal (str )
    progress_signal =pyqtSignal (int ,int )
    ask_overwrite_signal =pyqtSignal (str )
    ask_skip_signal =pyqtSignal (str )
    finished_signal =pyqtSignal (bool ,str )
    def __init__ (self ,version ,config ):
        super ().__init__ ()
        self .version =str (version ).strip ()
        self .config =config
        self ._is_running =True
        self ._skip_choice =None
        self ._always_choice =False
        self ._skip_event =threading .Event ()
        self ._always_skip_404 =False
        self ._overwrite_choice =None
        self ._overwrite_event =threading .Event ()
        self ._prompt_lock =threading .Lock ()
        self ._step_lock =threading .Lock ()
        self ._data_lock =threading .Lock ()
        self .lang =str (self .config .get ("lang","EN")).upper ()
        self ._lang_dict =get_locale_dict (self .lang )
        reg_upper =self .version .upper ()
        self .region =reg_upper if reg_upper in ["EUR","USA","JPN"]else "EUR"
        self .titles_json_path =self .resolve_titles_json_path ()
        self .region_dir =None
        self ._last_replace_str =""
        self ._last_replace_ts =0.0
        self ._active_session =None
        self ._aborter =SocketAborter ()
        self .extraction_warning =None
    @staticmethod
    def _verify_extracted_tree (extract_dir ):
        if not extract_dir or not os .path .isdir (extract_dir ):
            return 0 ,0
        valid_dirs =0
        total_files =0
        try :
            top_entries =list (os .scandir (extract_dir ))
        except OSError :
            return 0 ,0
        for top in top_entries :
            if top .is_file (follow_symlinks =False ):
                try :
                    top .stat (follow_symlinks =False )
                    total_files +=1
                    valid_dirs =max (valid_dirs ,1 )
                except OSError :
                    pass
                continue
            if not top .is_dir (follow_symlinks =False ):
                continue
            dir_files =0
            stack =[top .path ]
            while stack :
                cur =stack .pop ()
                try :
                    with os .scandir (cur )as it :
                        for entry in it :
                            if entry .is_dir (follow_symlinks =False ):
                                stack .append (entry .path )
                            elif entry .is_file (follow_symlinks =False ):
                                try :
                                    entry .stat (follow_symlinks =False )
                                    dir_files +=1
                                except OSError :
                                    pass
                except OSError :
                    pass
            if dir_files ==0 :
                shutil .rmtree (top .path ,ignore_errors =True )
            else :
                valid_dirs +=1
                total_files +=dir_files
        return valid_dirs ,total_files
    def resolve_titles_json_path (self )->Path :
        filename ="titles_cafe.json"
        candidates =[]
        curr =Path (__file__ ).resolve ()
        candidates .append (curr .parent /filename )
        candidates .append (curr .parent .parent /filename )
        if hasattr (sys ,"_MEIPASS"):
            mei =Path (sys ._MEIPASS )
            candidates .append (mei /"TriCoreDownloader"/"CAFE"/filename )
            candidates .append (mei /"CAFE"/filename )
            candidates .append (mei /"TriCoreDownloader"/filename )
            candidates .append (mei /filename )
        if getattr (sys ,"frozen",False ):
            exe_dir =Path (sys .executable ).resolve ().parent
            candidates .append (exe_dir /"TriCoreDownloader"/"CAFE"/filename )
            candidates .append (exe_dir /"CAFE"/filename )
            candidates .append (exe_dir /"TriCoreDownloader"/filename )
            candidates .append (exe_dir /filename )
            candidates .append (exe_dir /"_internal"/"TriCoreDownloader"/"CAFE"/filename )
            candidates .append (exe_dir /"_internal"/"CAFE"/filename )
            candidates .append (exe_dir /"_internal"/"TriCoreDownloader"/filename )
            candidates .append (exe_dir /"_internal"/filename )
            candidates .append (exe_dir .parent /"Resources"/"TriCoreDownloader"/"CAFE"/filename )
            candidates .append (exe_dir .parent /"Resources"/"CAFE"/filename )
            candidates .append (exe_dir .parent /"Resources"/"TriCoreDownloader"/filename )
            candidates .append (exe_dir .parent /"Resources"/filename )
        candidates .append (Path .cwd ()/"TriCoreDownloader"/"CAFE"/filename )
        candidates .append (Path .cwd ()/"CAFE"/filename )
        candidates .append (Path .cwd ()/"TriCoreDownloader"/filename )
        candidates .append (Path .cwd ()/filename )
        for sp in sys .path :
            if sp :
                candidates .append (Path (sp )/"TriCoreDownloader"/"CAFE"/filename )
                candidates .append (Path (sp )/"CAFE"/filename )
                candidates .append (Path (sp )/"TriCoreDownloader"/filename )
                candidates .append (Path (sp )/filename )
        for p in candidates :
            if p .is_file ():
                return p
        return curr .parent /filename
    def receive_skip_choice (self ,choice ,always =False ):
        self ._skip_choice =bool (choice )
        self ._always_choice =bool (always )
        self ._skip_event .set ()
    def receive_overwrite_choice (self ,choice ):
        self ._overwrite_choice =bool (choice )
        self ._overwrite_event .set ()
    def prompt_overwrite (self ,version_label ):
        if not self ._is_running :
            return False
        self ._overwrite_choice =None
        self ._overwrite_event .clear ()
        self .ask_overwrite_signal .emit (str (version_label ))
        self ._overwrite_event .wait ()
        return bool (self ._overwrite_choice )and self ._is_running
    def T (self ,key ,default =None ):
        return self ._lang_dict .get (key ,default if default is not None else key )
    def debug_log (self ,msg ,raw =False ):
        if self .config .get ("advanced_logs",False ):
            text =str (msg )
            if raw :
                self .log_signal .emit (text )
            else :
                now =datetime .now ().strftime ("%H:%M:%S.%f")[:-3 ]
                self .log_signal .emit (f"[{now }] {text }")
    def is_running (self ):
        return self ._is_running
    def stop (self ):
        self ._is_running =False
        self ._skip_event .set ()
        self ._overwrite_event .set ()
        self ._aborter .abort ()
        if self ._active_session :
            try :
                self ._active_session .close ()
            except Exception :
                pass
    def _generate_bar (self ,current ,total ,length =20 ):
        percent =current /total if total >0 else 1.0
        filled =int (length *percent )
        empty_char =" "if sys .platform =="win32"or os .name =="nt"else "░"
        bar ="█"*filled +empty_char *(length -filled )
        return f"[{bar }] {int (percent *100 ):>3}%"
    def _emit_replace_throttled (self ,text :str ,force :bool =False ):
        now =time .monotonic ()
        if force or (text !=self ._last_replace_str and (now -self ._last_replace_ts )>=0.03 ):
            self ._last_replace_str =text
            self ._last_replace_ts =now
            self .log_replace_signal .emit (text )
    def _cleanup_partial_files (self ):
        clear_manifest_cache ()
        if not self .region_dir :
            return
        target_dir =Path (self .region_dir )
        if not target_dir .exists ():
            return
        _fast_rmtree (target_dir )
        if not target_dir .exists ():
            msg_purge =self .T ("log_purge_interrupt").format (self .region )
            self .log_signal .emit (msg_purge )
    def run (self ):
        try :
            clear_manifest_cache ()
            adv_logs =bool (self .config .get ("advanced_logs",False ))
            log_cb =self .debug_log if adv_logs else None
            start_time =time .monotonic ()
            if adv_logs :
                self .debug_log ("==================================================",raw =True )
                self .debug_log (self .T ("log_cafe_banner_init"),raw =True )
                self .debug_log ("==================================================",raw =True )
            out_base_str =self .config .get ("output_dir","").strip ()
            if not out_base_str :
                raise ValueError (self .T ("err_no_out_dir"))
            out_base =Path (out_base_str )
            self .region_dir =out_base /self .region
            if self .region_dir .exists ()and any (self .region_dir .iterdir ()):
                asked_at = time.monotonic()
                overwrite = self.prompt_overwrite(self.region)
                start_time += time.monotonic() - asked_at
                if not overwrite:
                    self .log_signal .emit (f"\n[!] {self .T ('log_action_cancelled')}")
                    self .finished_signal .emit (False ,"CANCELLED")
                    return
                try :
                    _fast_rmtree (self .region_dir )
                    msg_pre_purge =self .T ("log_pre_purge").format (self .region )
                    if adv_logs :
                        self .debug_log (msg_pre_purge )
                    else :
                        self .log_signal .emit (msg_pre_purge )
                except Exception as e :
                    raise RuntimeError (
                    self .T ("err_pre_purge").format (self .region ,e )
                    )
            if not self .titles_json_path or not self .titles_json_path .exists ():
                self .titles_json_path =self .resolve_titles_json_path ()
            if not self .titles_json_path or not self .titles_json_path .exists ():
                raise FileNotFoundError (self .T ("err_titles_json_missing"))
            try :
                with open (self .titles_json_path ,"r",encoding ="utf-8")as f :
                    titles_data =json .load (f )
            except json .JSONDecodeError as e :
                raise RuntimeError (self .T ("err_json_corrupted").format (str (e )))
            if adv_logs :
                mlc_map =titles_data .get ("MLC",{})
                slc_map =titles_data .get ("SLC",{})
                mlc_cnt =len (mlc_map .get (self .region ,[]))+len (mlc_map .get ("All",[]))
                slc_cnt =len (slc_map .get (self .region ,[]))+len (slc_map .get ("All",[]))
                self .debug_log (
                self .T ("log_cafe_json_loaded").format (
                self .titles_json_path ,mlc_cnt ,slc_cnt
                )
                )
            otp_input =self .config .get ("otp_path","").strip ()
            common_key =get_common_key (otp_input ,self .T ,log_cb )
            verify_common_key_online (common_key ,self .T ,log_cb )
            keys_dict ={
            0 :common_key ,
            "common_key":common_key ,
            "wiiu_common_key":common_key ,
            "espresso_key":DEFAULT_ESPRESSO_KEY ,
            "vwii_key":DEFAULT_ESPRESSO_KEY ,
            "wii_common_key":DEFAULT_WII_COMMON_KEY ,
            "wii_key":DEFAULT_WII_COMMON_KEY ,
            2 :DEFAULT_ESPRESSO_KEY ,
            }
            for k_name in ("wii_common_key","wii_key","espresso_key","vwii_key","key_1","key_2","dev_key"):
                val =self .config .get (k_name )
                if val :
                    parsed =parse_key_input (val )
                    if parsed :
                        keys_dict [k_name ]=parsed
            if isinstance (self .config .get ("keys"),dict ):
                for k ,v in self .config ["keys"].items ():
                    parsed =parse_key_input (v )
                    if parsed :
                        keys_dict [k ]=parsed
            raw_partitions =self .config .get ("cafe_partitions",["MLC","SLC","vWii"])
            title_types_list =(
            [raw_partitions ]
            if isinstance (raw_partitions ,str )
            else list (raw_partitions or ["MLC","SLC","vWii"])
            )
            can_do_dangerous =any (p in ("MLC","SLC")for p in title_types_list )
            if can_do_dangerous and self .config .get ("cafe_dangerous",False )and "NEW"not in title_types_list :
                title_types_list .append ("NEW")
            will_extract =bool (self .config .get ("cafe_extract",False ))
            cemu_layout =bool (self .config .get ("cafe_cemu_layout",False ))
            dolphin_layout =bool (self .config .get ("cafe_dolphin_layout",False ))
            wad_layout =bool (self .config .get ("cafe_wad_layout",False ))
            if adv_logs:
                self.debug_log(
                    self.T("log_worker_config_ok").format(
                        self.region,
                        "ON" if will_extract else "OFF",
                        "ON" if cemu_layout else "OFF",
                    )
                )
            target_fw =self .config .get ("target_firmware","").strip ()
            title_versions ={}
            is_legacy_fw =False
            aria2 =create_downloader (self .config ,self .T ,self .log_signal .emit ,log_cb )
            shared_session =create_optimized_session ()
            self ._aborter .track (shared_session )
            self ._active_session =shared_session
            prefetch_cancel = threading.Event()
            prefetch_pool = None
            prefetched = {}
            try :
                get_default_cert (self .T ,log_cb ,session =shared_session )
                if target_fw :
                    fw_base ,pre_prefix ,_ =parse_cafe_target_fw (target_fw )
                    try :
                        fw_tuple =parse_fw_tuple (fw_base ,self .T )
                    except ValueError as ve :
                        raise RuntimeError (self .T ("err_yls8_fail").format (str (ve )))
                    is_auth =is_authentic_cafe_build (self .region ,fw_base ,pre_prefix )
                    if not is_auth and (
                    fw_tuple [0 ]<2
                    or bool (pre_prefix )
                    or is_known_cafe_build_any_region (fw_base ,pre_prefix )
                    ):
                        raise RuntimeError (
                        self .T ("err_cafe_fw_region_unavailable").format (target_fw ,self .region )
                        )
                    if fw_tuple [0 ]<2 :
                        is_legacy_fw =True
                        msg_legacy =self .T ("log_legacy_fw").format (target_fw )
                        if adv_logs :
                            self .debug_log (msg_legacy )
                        else :
                            self .log_signal .emit (f"[*] {msg_legacy }")
                        title_versions =resolve_authentic_build_versions (
                        self .region ,fw_base ,pre_prefix =pre_prefix
                        )
                    elif is_auth or pre_prefix or (self .region =="JPN"and fw_tuple <(2 ,1 ,0 )):
                        msg_fetch =self .T ("log_yls8_fetch").format (target_fw )
                        if adv_logs :
                            self .debug_log (msg_fetch )
                        else :
                            self .log_signal .emit (f"[*] {msg_fetch }")
                        try :
                            wup_csv ,wupv_csv =load_wup_csv_texts (
                            session =shared_session ,
                            T_cb =self .T ,
                            log_cb =lambda msg :self .log_signal .emit (f"[*] {msg }"),
                            )
                            if not wup_csv :
                                raise RuntimeError (self .T ("err_db_unreachable"))
                            title_versions =resolve_authentic_build_versions (
                            self .region ,
                            fw_base ,
                            pre_prefix =pre_prefix ,
                            yls8_csv_text =wup_csv ,
                            vwii_csv_text =wupv_csv ,
                            )
                            if adv_logs :
                                self .debug_log (
                                self .T ("log_cafe_yls8_resolved").format (
                                target_fw ,self .region ,len (title_versions )
                                )
                                )
                        except Exception as e :
                            raise RuntimeError (self .T ("err_yls8_fail").format (str (e )))
                    else :
                        msg_fetch =self .T ("log_yls8_fetch").format (target_fw )
                        if adv_logs :
                            self .debug_log (msg_fetch )
                        else :
                            self .log_signal .emit (f"[*] {msg_fetch }")
                        try :
                            title_versions =get_yls8_versions (
                            self .region ,
                            fw_base ,
                            session =shared_session ,
                            T_cb =self .T ,
                            log_cb =lambda msg :self .log_signal .emit (f"[*] {msg }"),
                            )
                            if adv_logs :
                                self .debug_log (
                                self .T ("log_cafe_yls8_resolved").format (
                                target_fw ,self .region ,len (title_versions )
                                )
                                )
                        except ValueError as ve :
                            if str (ve )=="not_found":
                                err_nf =self .T ("err_yls8_not_found").format (
                                target_fw ,self .region
                                )
                                raise RuntimeError (self .T ("err_yls8_fail").format (err_nf ))
                            raise RuntimeError (self .T ("err_yls8_fail").format (str (ve )))
                        except Exception as e :
                            raise RuntimeError (self .T ("err_yls8_fail").format (str (e )))
                tasks_per_partition ={}
                w_dl =70 if will_extract else 85
                w_vr =10 if will_extract else 15
                w_ex =20 if will_extract else 0
                phase_weight_sum =w_dl +w_vr +w_ex
                global_total_steps =0
                total_processed_tids =0
                for title_type in title_types_list :
                    titles_map =titles_data .get (title_type ,{})
                    selected_region_titles =titles_map .get (self .region ,[])
                    all_region_titles =titles_map .get ("All",[])
                    seen_in_partition =set ()
                    all_tids =[]
                    for tid in (selected_region_titles +all_region_titles ):
                        if tid =="dummy":
                            continue
                        norm_t =str (tid ).lower ().replace ("-","").strip ()
                        if re .fullmatch (r"[0-9a-f]{16}",norm_t )and norm_t not in seen_in_partition :
                            seen_in_partition .add (norm_t )
                            all_tids .append (tid )
                    valid_tids =[]
                    for tid in all_tids :
                        tid_low =tid .lower ()
                        if target_fw :
                            if tid_low in title_versions :
                                valid_tids .append (tid )
                            elif adv_logs :
                                self .debug_log (self .T ("log_title_skipped").format (str (tid ).strip ()))
                        else :
                            valid_tids .append (tid )
                    valid_tids .sort (
                    key =lambda t :(0 if t .lower ().replace ("-","")in PRIORITY_HEAVY_TIDS else 1 )
                    )
                    tasks_per_partition [title_type ]=valid_tids
                    global_total_steps +=len (valid_tids )*phase_weight_sum
                    total_processed_tids +=len (valid_tids )
                if can_do_dangerous and self .config .get ("cafe_dangerous",False )and "NEW"in tasks_per_partition :
                    try :
                        srv_dict =title_versions
                        if not srv_dict and not is_legacy_fw :
                            srv_dict =get_yls8_versions (
                            self .region ,
                            "latest",
                            session =shared_session ,
                            T_cb =self .T ,
                            log_cb =lambda msg :self .log_signal .emit (f"[*] {msg }"),
                            )
                        if srv_dict :
                            all_known =set ()
                            for part_data in titles_data .values ():
                                if isinstance (part_data ,dict ):
                                    for reg_data in part_data .values ():
                                        if isinstance (reg_data ,list ):
                                            for t in reg_data :
                                                if t and t !="dummy":
                                                    all_known .add (str (t ).lower ().replace ("-","").strip ())
                            discovered =[]
                            for srv_t ,srv_v in sorted (srv_dict .items ()):
                                norm_s =srv_t .lower ().replace ("-","").strip ()
                                if norm_s not in all_known and norm_s .startswith ("000500"):
                                    discovered .append (norm_s )
                                    if norm_s not in title_versions :
                                        title_versions [norm_s ]=srv_v
                            if discovered :
                                tasks_per_partition ["NEW"].extend (discovered )
                                global_total_steps +=len (discovered )*phase_weight_sum
                                total_processed_tids +=len (discovered )
                                msg_disc =self .T ("log_cafe_discovered_dangerous")
                                try :
                                    formatted_disc =msg_disc .format (len (discovered ),", ".join (discovered [:4 ]))
                                except Exception :
                                    formatted_disc =msg_disc
                                if adv_logs :
                                    self .debug_log (formatted_disc )
                                else :
                                    self .log_signal .emit (formatted_disc )
                    except Exception as e_disc :
                        if adv_logs :
                            self .debug_log (self .T ("log_cafe_discovery_err").format (e_disc ))
                if global_total_steps ==0 :
                    self .log_signal .emit (self .T ("log_no_titles_found"))
                    self .finished_signal .emit (True ,"")
                    return
                global_current_step =0
                cpu_count =os .cpu_count ()or 4
                if cpu_count <=2 :
                    dl_workers =4
                    vr_workers =2
                    ex_workers =1
                elif cpu_count <=4 :
                    dl_workers =8
                    vr_workers =4
                    ex_workers =2
                elif cpu_count <=8 :
                    dl_workers =12
                    vr_workers =6
                    ex_workers =4
                else :
                    dl_workers =min (32 ,max (16 ,cpu_count *2 ))
                    vr_workers =min (16 ,max (6 ,cpu_count -2 ))
                    ex_workers =min (8 ,max (4 ,cpu_count //2 ))
                if adv_logs :
                    self .debug_log (
                    self .T ("log_cafe_pool_config").format (
                    dl_workers ,vr_workers ,ex_workers
                    )
                    )
                size_items =[
                (tid ,title_versions .get (str (tid ).lower ()))
                for kind in title_types_list for tid in tasks_per_partition [kind ]
                ]
                size_stats ={}
                total_bytes ,unknown_sizes =estimate_total_size (
                size_items ,
                lambda item :fetch_tmd_bytes (shared_session ,item [0 ],item [1 ],self .is_running ),
                dl_workers ,
                lambda :not self ._is_running ,
                size_stats ,
                )
                if not self ._is_running :
                    raise RuntimeError ("STOPPED")
                reset_transfer_stats (total_bytes ,size_stats .get ("content",0 )if will_extract else 0 )
                content_by_tid ={
                str (item [0 ]):pair [1 ]for item ,pair in zip (size_items ,size_stats .get ("items",[]))
                }
                if total_bytes >0 :
                    needed =required_bytes (total_bytes ,1 if will_extract else 0 )
                    if adv_logs :
                        self .debug_log (
                        self .T ("log_disk_estimate").format (
                        f"{total_bytes /1024 **3:.2f}",f"{needed /1024 **3:.2f}",unknown_sizes
                        )
                        )
                    ensure_free_space (self .region_dir ,needed ,self .T )
                dolphin_shared_state =None
                if will_extract and dolphin_layout :
                    wii_dest =self .region_dir /"Extracted"/"slccmpt01"
                    dolphin_shared_state =DolphinSharedState (str (wii_dest ),self .region )
                phases =("log_phase1_norm","log_phase2_norm")+(("log_phase3_norm",)if will_extract else ())
                label_width =max (
                (
                len ((self .T (f"{phase }_dangerous")if kind =="NEW"else self .T (phase ).format (kind )).strip ())
                for kind in title_types_list if tasks_per_partition [kind ]
                for phase in phases
                ),
                default =0 ,
                )
                def _partition_dir(kind):
                    if kind == "NEW":
                        base_dir = self.region_dir / "Dangerous_Titles"
                        return base_dir / "NUS" if will_extract else base_dir
                    return self.region_dir / "NUS" / kind if will_extract else self.region_dir / kind

                def _prefetch_allowed():
                    return self._is_running and not prefetch_cancel.is_set()

                def _prefetch(folder, tid):
                    try:
                        download_title_files(
                            tid,
                            str(folder / tid),
                            self.T,
                            _prefetch_allowed,
                            log_cb,
                            title_versions.get(tid.lower()),
                            shared_session=shared_session,
                            aria2=aria2,
                        )
                    except Exception:
                        pass

                later_partitions = [kind for kind in title_types_list if tasks_per_partition[kind]][1:]
                if later_partitions:
                    prefetch_pool = concurrent.futures.ThreadPoolExecutor(max_workers=max(2, dl_workers // 4))
                    for kind in later_partitions:
                        for tid in tasks_per_partition[kind]:
                            prefetched[(kind, tid)] = prefetch_pool.submit(_prefetch, _partition_dir(kind), tid)
                skipped_by_kind ={}
                set_transfer_phase ("download")
                for title_type in title_types_list :
                    if not self ._is_running :
                        break
                    all_tids =tasks_per_partition [title_type ]
                    if not all_tids :
                        continue
                    raw_dir =_partition_dir (title_type )
                    total_tids =len (all_tids )
                    display_cat =self .T ("lbl_folder_dangerous")if title_type =="NEW"else title_type
                    if title_type =="NEW":
                        msg_found =self .T ("log_found_ready_dangerous").format (total_tids )
                    elif title_type in ("vWii","VWII"):
                        msg_found =self .T ("log_found_ready_vwii").format (total_tids )
                    else :
                        msg_found =self .T ("log_found_ready").format (total_tids ,title_type )
                    if adv_logs :
                        self .debug_log (msg_found .strip ())
                    else :
                        self .log_signal .emit (f"\n{msg_found }")
                    skipped_tids =skipped_by_kind .setdefault (title_type ,set ())
                    if title_type =="NEW":
                        msg_dl_adv =self .T ("log_phase1_adv_dangerous").strip ()
                        msg_dl_norm =self .T ("log_phase1_norm_dangerous").strip ().ljust (label_width )
                    else :
                        msg_dl_adv =self .T ("log_phase1_adv").format (display_cat ).strip ()
                        msg_dl_norm =self .T ("log_phase1_norm").format (display_cat ).strip ().ljust (label_width )
                    if adv_logs :
                        self .debug_log ("\n==================================================",raw =True )
                        self .debug_log (msg_dl_adv ,raw =True )
                        self .debug_log ("==================================================",raw =True )
                    else :
                        self .log_signal .emit ("")
                        init_dl_str =f" {msg_dl_norm } {self ._generate_bar (0 ,total_tids )}"
                        self ._last_replace_str =init_dl_str
                        self .log_signal .emit (init_dl_str )
                    completed_dl =0
                    def _download_task (tid ):
                        nonlocal completed_dl ,global_current_step
                        if not self ._is_running :
                            raise RuntimeError ("STOPPED")
                        work_dir =raw_dir /tid
                        t_label =str (tid ).strip ()
                        early = prefetched.get((title_type, tid))
                        if early is not None and not early.cancel():
                            concurrent.futures.wait([early])
                            if not self._is_running:
                                raise RuntimeError("STOPPED")
                        if adv_logs :
                            self .debug_log (
                            self .T ("log_worker_dl_id_adv").format (t_label )
                            )
                        target_ver =title_versions .get (tid .lower ())
                        try :
                            if not download_title_files (
                            tid ,
                            str (work_dir ),
                            self .T ,
                            self .is_running ,
                            log_cb ,
                            target_ver ,
                            shared_session =shared_session ,
                            aria2 =aria2 ,
                            ):
                                if self ._is_running :
                                    raise RuntimeError (self .T ("err_dl_id").format (t_label ))
                        except RuntimeError as e :
                            if "404"in str (e ):
                                with self ._prompt_lock :
                                    if not self ._is_running :
                                        raise RuntimeError ("STOPPED")
                                    if self ._always_skip_404 :
                                        self .log_signal .emit (self .T ("log_skip_404").format (t_label ))
                                        with self ._data_lock :
                                            skipped_tids .add (tid )
                                    else :
                                        self ._skip_choice =None
                                        self ._always_choice =False
                                        self ._skip_event .clear ()
                                        self .ask_skip_signal .emit (t_label )
                                        while self ._is_running and not self ._skip_event .is_set ():
                                            self ._skip_event .wait (timeout =0.05 )
                                        if not self ._is_running :
                                            raise RuntimeError ("STOPPED")
                                        if self ._always_choice :
                                            self ._always_skip_404 =True
                                        if self ._skip_choice :
                                            self .log_signal .emit (self .T ("log_skip_404").format (t_label ))
                                            with self ._data_lock :
                                                skipped_tids .add (tid )
                                        else :
                                            self .log_signal .emit (self .T ("log_abort_404"))
                                            raise RuntimeError (
                                            self .T ("err_abort_404").format (t_label )
                                            )
                            else :
                                raise
                        with self ._step_lock :
                            completed_dl +=1
                            global_current_step +=w_dl
                            if not adv_logs and self ._is_running :
                                self ._emit_replace_throttled (
                                f" {msg_dl_norm } {self ._generate_bar (completed_dl ,total_tids )}",
                                force =(completed_dl ==total_tids ),
                                )
                            self .progress_signal .emit (
                            global_current_step ,global_total_steps
                            )
                    with concurrent .futures .ThreadPoolExecutor (max_workers =dl_workers )as executor :
                        futures =[executor .submit (_download_task ,tid )for tid in all_tids ]
                        try :
                            for fut in concurrent .futures .as_completed (futures ):
                                if not self ._is_running :
                                    try :
                                        executor .shutdown (wait =False ,cancel_futures =True )
                                    except TypeError :
                                        executor .shutdown (wait =False )
                                    raise RuntimeError ("STOPPED")
                                fut .result ()
                        except Exception :
                            try :
                                executor .shutdown (wait =False ,cancel_futures =True )
                            except TypeError :
                                executor .shutdown (wait =False )
                            raise
                    if not adv_logs and self ._is_running :
                        self ._emit_replace_throttled (
                        f" {msg_dl_norm } {self ._generate_bar (total_tids ,total_tids )}",
                        force =True ,
                        )
                    if not self ._is_running :
                        break
                set_transfer_phase ("verify")
                for title_type in title_types_list :
                    if not self ._is_running :
                        break
                    all_tids =tasks_per_partition [title_type ]
                    if not all_tids :
                        continue
                    raw_dir =_partition_dir (title_type )
                    total_tids =len (all_tids )
                    display_cat =self .T ("lbl_folder_dangerous")if title_type =="NEW"else title_type
                    skipped_tids =skipped_by_kind .setdefault (title_type ,set ())
                    if title_type =="NEW":
                        msg_vr_adv =self .T ("log_phase2_adv_dangerous").strip ()
                        msg_vr_norm =self .T ("log_phase2_norm_dangerous").strip ().ljust (label_width )
                    else :
                        msg_vr_adv =self .T ("log_phase2_adv").format (display_cat ).strip ()
                        msg_vr_norm =self .T ("log_phase2_norm").format (display_cat ).strip ().ljust (label_width )
                    if adv_logs :
                        self .debug_log ("\n==================================================",raw =True )
                        self .debug_log (msg_vr_adv ,raw =True )
                        self .debug_log ("==================================================",raw =True )
                    else :
                        self .log_signal .emit ("")
                        init_vr_str =f" {msg_vr_norm } {self ._generate_bar (0 ,total_tids )}"
                        self ._last_replace_str =init_vr_str
                        self .log_signal .emit (init_vr_str )
                    completed_vr =0
                    def _verify_task (tid ):
                        nonlocal completed_vr ,global_current_step
                        if not self ._is_running :
                            raise RuntimeError ("STOPPED")
                        if tid in skipped_tids :
                            with self ._step_lock :
                                completed_vr +=1
                                global_current_step +=w_vr
                                self .progress_signal .emit (
                                global_current_step ,global_total_steps
                                )
                            return
                        work_dir =raw_dir /tid
                        t_label =str (tid ).strip ()
                        if adv_logs :
                            self .debug_log (
                            self .T ("log_worker_verify_id_adv").format (t_label )
                            )
                        if not verify_title_integrity (
                        tid ,
                        str (work_dir ),
                        common_key ,
                        self .T ,
                        self .is_running ,
                        log_cb ,
                        keys_dict =keys_dict ,
                        ):
                            if self ._is_running :
                                raise RuntimeError (self .T ("err_integ_id").format (t_label ))
                        with self ._step_lock :
                            completed_vr +=1
                            global_current_step +=w_vr
                            if not adv_logs and self ._is_running :
                                self ._emit_replace_throttled (
                                f" {msg_vr_norm } {self ._generate_bar (completed_vr ,total_tids )}",
                                force =(completed_vr ==total_tids ),
                                )
                            self .progress_signal .emit (
                            global_current_step ,global_total_steps
                            )
                    with concurrent .futures .ThreadPoolExecutor (max_workers =vr_workers )as executor :
                        futures =[executor .submit (_verify_task ,tid )for tid in all_tids ]
                        try :
                            for fut in concurrent .futures .as_completed (futures ):
                                if not self ._is_running :
                                    try :
                                        executor .shutdown (wait =False ,cancel_futures =True )
                                    except TypeError :
                                        executor .shutdown (wait =False )
                                    raise RuntimeError ("STOPPED")
                                fut .result ()
                        except Exception :
                            try :
                                executor .shutdown (wait =False ,cancel_futures =True )
                            except TypeError :
                                executor .shutdown (wait =False )
                            raise
                    if not adv_logs and self ._is_running :
                        self ._emit_replace_throttled (
                        f" {msg_vr_norm } {self ._generate_bar (total_tids ,total_tids )}",
                        force =True ,
                        )
                    if not self ._is_running :
                        break
                set_transfer_phase ("extract"if will_extract else "busy")
                for title_type in title_types_list :
                    if not self ._is_running :
                        break
                    all_tids =tasks_per_partition [title_type ]
                    if not all_tids :
                        continue
                    raw_dir =_partition_dir (title_type )
                    total_tids =len (all_tids )
                    display_cat =self .T ("lbl_folder_dangerous")if title_type =="NEW"else title_type
                    skipped_tids =skipped_by_kind .setdefault (title_type ,set ())
                    if not will_extract :
                        if adv_logs :
                            if title_type =="NEW":
                                msg_skip =self .T ("log_ext_skip_dangerous")
                            elif title_type in ("vWii","VWII"):
                                msg_skip =self .T ("log_ext_skip_vwii")
                            else :
                                msg_skip =self .T ("log_ext_skip").format (title_type )
                            self .debug_log (msg_skip .strip ())
                    else :
                        if title_type =="NEW":
                            msg_ex_adv =self .T ("log_phase3_adv_dangerous").strip ()
                            msg_ex_norm =self .T ("log_phase3_norm_dangerous").strip ().ljust (label_width )
                        else :
                            msg_ex_adv =self .T ("log_phase3_adv").format (display_cat ).strip ()
                            msg_ex_norm =self .T ("log_phase3_norm").format (display_cat ).strip ().ljust (label_width )
                        if adv_logs :
                            self .debug_log ("\n==================================================",raw =True )
                            self .debug_log (msg_ex_adv ,raw =True )
                            self .debug_log ("==================================================",raw =True )
                        else :
                            self .log_signal .emit ("")
                            init_ex_str =f" {msg_ex_norm } {self ._generate_bar (0 ,total_tids )}"
                            self ._last_replace_str =init_ex_str
                            self .log_signal .emit (init_ex_str )
                        completed_ex =0
                        def _count_extracted (tid ):
                            total =content_by_tid .get (str (tid ),0 )
                            if total <=0 :
                                try :
                                    for entry in os .scandir (raw_dir /tid ):
                                        if entry .name .lower ().endswith (".app"):
                                            total +=entry .stat ().st_size
                                except OSError :
                                    pass
                            add_extract_bytes (total )
                        def _extract_task (tid ):
                            nonlocal completed_ex ,global_current_step
                            if not self ._is_running :
                                raise RuntimeError ("STOPPED")
                            begin_extract_phase ()
                            if tid in skipped_tids :
                                _count_extracted (tid )
                                with self ._step_lock :
                                    completed_ex +=1
                                    global_current_step +=w_ex
                                    self .progress_signal .emit (
                                    global_current_step ,global_total_steps
                                    )
                                return
                            work_dir =raw_dir /tid
                            t_label =str (tid ).strip ()
                            if adv_logs :
                                self .debug_log (
                                self .T ("log_worker_extract_id_adv").format (t_label )
                                )
                            clean_tid =(
                            tid .replace ("-","")
                            .replace ("/","")
                            .replace ("\\","")
                            .strip ()
                            )
                            if title_type in ("vWii","VWII"):
                                if wad_layout :
                                    wad_dest_dir =self .region_dir /"Extracted"/"WAD"
                                    pack_title_wad (
                                    tid ,
                                    str (work_dir ),
                                    str (wad_dest_dir ),
                                    self .region ,
                                    common_key ,
                                    self .T ,
                                    self .is_running ,
                                    log_cb ,
                                    keys_dict =keys_dict ,
                                    )
                                if dolphin_layout and dolphin_shared_state is not None :
                                    process_title_dolphin (
                                    tid ,
                                    str (work_dir ),
                                    dolphin_shared_state ,
                                    common_key ,
                                    self .T ,
                                    self .is_running ,
                                    log_cb ,
                                    keys_dict =keys_dict ,
                                    )
                                elif not wad_layout :
                                    if cemu_layout :
                                        if len (clean_tid )==16 :
                                            nand_tid =vwii_tid_to_nand_tid (clean_tid )
                                            tid_high =nand_tid [:8 ].lower ()
                                            tid_low =nand_tid [8 :].lower ()
                                            title_dest =(
                                            self .region_dir
                                            /"Extracted"
                                            /"slccmpt01"
                                            /"title"
                                            /tid_high
                                            /tid_low
                                            )
                                        else :
                                            title_dest =(
                                            self .region_dir
                                            /"Extracted"
                                            /"slccmpt01"
                                            /"title"
                                            /clean_tid .lower ()
                                            )
                                    else :
                                        title_dest =self .region_dir /"Extracted"/title_type /clean_tid
                                    title_dest .mkdir (parents =True ,exist_ok =True )
                                    process_title (
                                    tid ,
                                    str (work_dir ),
                                    str (title_dest ),
                                    common_key ,
                                    self .T ,
                                    self .is_running ,
                                    log_cb ,
                                    keys_dict =keys_dict ,
                                    )
                            elif title_type =="NEW":
                                title_dest =self .region_dir /"Dangerous_Titles"/"Extracted"/clean_tid
                                title_dest .mkdir (parents =True ,exist_ok =True )
                                process_title (
                                tid ,
                                str (work_dir ),
                                str (title_dest ),
                                common_key ,
                                self .T ,
                                self .is_running ,
                                log_cb ,
                                keys_dict =keys_dict ,
                                )
                            else :
                                if cemu_layout :
                                    if len (clean_tid )==16 :
                                        tid_high =clean_tid [:8 ].lower ()
                                        tid_low =clean_tid [8 :].lower ()
                                        if title_type =="SLC":
                                            sub_part ="slc01/sys"
                                        else :
                                            if tid_high in ("00050000","0005000e","0005000c","00050002"):
                                                sub_part ="mlc01/usr"
                                            else :
                                                sub_part ="mlc01/sys"
                                        title_dest =(
                                        self .region_dir
                                        /"Extracted"
                                        /sub_part
                                        /"title"
                                        /tid_high
                                        /tid_low
                                        )
                                    else :
                                        title_dest =(
                                        self .region_dir
                                        /"Extracted"
                                        /"mlc01"
                                        /"sys"
                                        /"title"
                                        /clean_tid .lower ()
                                        )
                                else :
                                    title_dest =self .region_dir /"Extracted"/title_type /clean_tid
                                title_dest .mkdir (parents =True ,exist_ok =True )
                                process_title (
                                tid ,
                                str (work_dir ),
                                str (title_dest ),
                                common_key ,
                                self .T ,
                                self .is_running ,
                                log_cb ,
                                keys_dict =keys_dict ,
                                )
                            _count_extracted (tid )
                            with self ._step_lock :
                                completed_ex +=1
                                global_current_step +=w_ex
                                if not adv_logs and self ._is_running :
                                    self ._emit_replace_throttled (
                                    f" {msg_ex_norm } {self ._generate_bar (completed_ex ,total_tids )}",
                                    force =(completed_ex ==total_tids ),
                                    )
                                self .progress_signal .emit (
                                global_current_step ,global_total_steps
                                )
                        if title_type =="NEW":
                            part_ext_roots =[self .region_dir /"Dangerous_Titles"/"Extracted"]
                        elif title_type in ("vWii","VWII"):
                            part_ext_roots =[]
                            if wad_layout :
                                part_ext_roots .append (self .region_dir /"Extracted"/"WAD")
                            if dolphin_layout :
                                part_ext_roots .append (self .region_dir /"Extracted"/"slccmpt01")
                            if not wad_layout and not dolphin_layout :
                                part_ext_roots .append (
                                self .region_dir /"Extracted"/("slccmpt01"if cemu_layout else title_type )
                                )
                        elif title_type =="SLC":
                            part_ext_roots =[self .region_dir /"Extracted"/("slc01"if cemu_layout else "SLC")]
                        else :
                            part_ext_roots =[self .region_dir /"Extracted"/("mlc01"if cemu_layout else title_type )]
                        try :
                            with concurrent .futures .ThreadPoolExecutor (max_workers =ex_workers )as executor :
                                futures =[executor .submit (_extract_task ,tid )for tid in all_tids ]
                                try :
                                    for fut in concurrent .futures .as_completed (futures ):
                                        if not self ._is_running :
                                            try :
                                                executor .shutdown (wait =False ,cancel_futures =True )
                                            except TypeError :
                                                executor .shutdown (wait =False )
                                            raise RuntimeError ("STOPPED")
                                        fut .result ()
                                except Exception :
                                    try :
                                        executor .shutdown (wait =False ,cancel_futures =True )
                                    except TypeError :
                                        executor .shutdown (wait =False )
                                    raise
                            if dolphin_layout and title_type in ("vWii","VWII")and dolphin_shared_state is not None and self ._is_running :
                                finalize_dolphin_nand (dolphin_shared_state ,self .T ,log_cb )
                            if not adv_logs and self ._is_running :
                                self ._emit_replace_throttled (
                                f" {msg_ex_norm } {self ._generate_bar (total_tids ,total_tids )}",
                                force =True ,
                                )
                            if self ._is_running :
                                valid_dirs =0
                                verified_files =0
                                for ext_root in part_ext_roots :
                                    if ext_root .is_dir ():
                                        vd ,vf =self ._verify_extracted_tree (ext_root )
                                        if vd ==0 and vf ==0 :
                                            direct_files =sum (1 for entry in os .scandir (ext_root )if entry .is_file (follow_symlinks =False ))
                                            if direct_files >0 :
                                                vd =1
                                                vf =direct_files
                                        valid_dirs +=vd
                                        verified_files +=vf
                                if valid_dirs ==0 or verified_files ==0 :
                                    for ext_root in part_ext_roots :
                                        _fast_rmtree (ext_root )
                                    self .extraction_warning =self .T ("msg_extract_verify_failed")
                                    self .log_signal .emit (f"\n[!] {self .extraction_warning }")
                                elif adv_logs :
                                    self .debug_log (
                                    self .T ("log_extract_verified").format (valid_dirs ,verified_files )
                                    )
                        except Exception as ext_err :
                            if str (ext_err )=="STOPPED"or not self ._is_running :
                                raise
                            for ext_root in part_ext_roots :
                                _fast_rmtree (ext_root )
                            self .extraction_warning =self .T ("msg_extract_failed_generic").format (ext_err )
                            self .log_signal .emit (f"\n[!] {self .extraction_warning }")
            finally :
                self ._active_session =None
                prefetch_cancel.set()
                if prefetch_pool is not None:
                    prefetch_pool.shutdown(wait=True, cancel_futures=True)
                try :
                    shared_session .close ()
                except Exception :
                    pass
            if not self ._is_running :
                self ._cleanup_partial_files ()
                self .finished_signal .emit (False ,"STOPPED")
                return
            if self .extraction_warning :
                _fast_rmtree (self .region_dir /"Extracted")
                _fast_rmtree (self .region_dir /"Dangerous_Titles"/"Extracted")
            final_dir_str =str (self .region_dir )
            self .region_dir =None
            elapsed_time =time .monotonic ()-start_time
            self .log_signal .emit ("\n==================================================")
            self .log_signal .emit (self .T ("log_success_final").format (final_dir_str ))
            self .log_signal .emit ("")
            self .log_signal .emit (self .T ("log_time_elapsed").format (f"{elapsed_time :.2f}"))
            self .log_signal .emit (self .T ("log_titles_proc").format (total_processed_tids ))
            self .log_signal .emit ("")
            self .log_signal .emit (self .T ("log_all_verified"))
            if will_extract and not self .extraction_warning :
                if wad_layout and any (t in ("vWii","VWII")for t in title_types_list ):
                    self .log_signal .emit (self .T ("log_ext_wad"))
                    self .log_signal .emit (self .T ("log_wad_warning"))
                if dolphin_layout and any (t in ("vWii","VWII")for t in title_types_list ):
                    self .log_signal .emit (self .T ("log_ext_dolphin"))
                if cemu_layout and any (t in ("MLC","SLC")for t in title_types_list ):
                    self .log_signal .emit (self .T ("log_ext_cemu"))
                elif not dolphin_layout and not wad_layout and any (t in ("MLC","SLC")for t in title_types_list ):
                    self .log_signal .emit (self .T ("log_ext_offline"))
            else :
                self .log_signal .emit (self .T ("log_ext_isfshax"))
            if "NEW"in title_types_list and tasks_per_partition .get ("NEW"):
                self .log_signal .emit (self .T ("log_dangerous_done"))
                self .log_signal .emit (self .T ("log_dangerous_warning"))
            self .log_signal .emit ("==================================================")
            self .progress_signal .emit (global_total_steps ,global_total_steps )
            self .finished_signal .emit (True ,final_dir_str )
        except Exception as e :
            self ._cleanup_partial_files ()
            if self ._is_running and str (e )!="STOPPED":
                self .log_signal .emit ("\n[!] "+self .T ("err_critical_abort"))
                self .log_signal .emit (" ▸ "+str (e ))
                if self .config .get ("advanced_logs",False ):
                    self .log_signal .emit (self .T ("log_tech_trace"))
                    for line in traceback .format_exc ().strip ().split ("\n"):
                        self .log_signal .emit (f"   {line }")
                self .finished_signal .emit (False ,str (e ))
            else :
                self .finished_signal .emit (False ,"STOPPED")
