import hashlib
import os
import posixpath
import sys
import re
import shutil
import subprocess
import tempfile
import threading
import time
import traceback
import json
import platform
import urllib .request
import urllib .error
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Optional, Tuple
from urllib.parse import urlsplit
import requests
from PyQt6 .QtWidgets import (
QMessageBox ,QDialog ,QVBoxLayout ,QLabel ,
QCheckBox ,QHBoxLayout ,QPushButton ,QSizePolicy
)
from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal
from PyQt6 .QtGui import QTextCursor

from .config import save_config ,APPDATA_DIR
from . import app_utils_dialogs as net_security
from .app_utils_dialogs import OtpInputDialog, paths_exist, scroll_to_top
from .logos import CHECK_SVG ,CROSS_SVG ,TILDE_SVG

RE_VER =re .compile (r"(\d+(?:\.\d+)+)")
RE_BUILD_VER =re .compile (r"\((\d+\.\d+\.\d+\.\d+)\)")
RE_R_ALREADY =re .compile (r"\bR(\d+)\b")
RE_RB =re .compile (r"[\[\(]?\b(?:rebootless(?:\s+update)?|r\.+te(?:\s*update)?)\s*(\d+)?[\]\)]?",re .IGNORECASE )
RE_TAG_R =re .compile (r"(?:[._-]r|(?:\d+\.\d+\.\d+)r)(\d*)\b",re .IGNORECASE )
RE_CHN =re .compile (r"\bchina\??\b|\[china\??\]|\(china\??\)",re .IGNORECASE )
RE_BETA =re .compile (r"\[pre-release\]|\bpre-release\b|\bprerelease\b|\bbeta\b",re .IGNORECASE )
RE_HEX32 =re .compile (r"^[A-Fa-f0-9]{32}$")
RE_NX_VER =re .compile (r"^\d+\.\d+\.\d+(?:\.\d+)?$")
RE_CAFE_VER =re .compile (r"^(?:PRE0_|PRE_)?\d+\.\d+\.\d+[EUJ]$")
RE_CTR_VER =re .compile (r"^(\d+\.\d+\.\d+-\d+)([EUJKCTA])?$",re .IGNORECASE )
CTR_NEW_MIN_FW =(9 ,0 ,0 ,20 )

def format_fw_display_title (raw_title ,tag_name ="",body ="",is_prerelease =False ):
    if not raw_title :
        return ""
    m_ver =RE_VER .search (raw_title )
    if not m_ver and tag_name :
        m_ver =RE_VER .search (tag_name )
    if not m_ver :
        return raw_title
    ver_str =m_ver .group (1 )
    base =f"Firmware {ver_str }"

    combined =f"{raw_title } {tag_name } {body [:300 ]}"
    tags =[]

    m_r_already =RE_R_ALREADY .search (raw_title )
    if m_r_already :
        tags .append (f"R{m_r_already .group (1 )}")
    else :
        m_rb =RE_RB .search (combined )
        if m_rb and m_rb .group (0 ).strip ().lower ()not in ["","r"]:
            num =m_rb .group (1 )
            tags .append (f"R{num }"if num else "R1")
        else :
            m_tag =RE_TAG_R .search (tag_name )
            if m_tag :
                num =m_tag .group (1 )
                tags .append (f"R{num }"if num else "R1")

    if "[CHN]"in raw_title :
        tags .append ("[CHN]")
    elif RE_CHN .search (combined )or "chn"in tag_name .lower ():
        tags .append ("[CHN]")

    if "Beta"in raw_title .split ():
        tags .append ("Beta")
    elif is_prerelease or RE_BETA .search (combined ):
        tags .append ("Beta")

    if tags :
        return f"{base } {' '.join (tags )}"
    return base

class NxFirmwareListThread (QThread ):
    firmwares_loaded_signal =pyqtSignal (list )

    def __init__ (self ,cache_file ):
        super ().__init__ ()
        self .cache_file =cache_file

    def run (self ):
        etag =""
        cached_firmwares =[]
        if os .path .exists (self .cache_file ):
            try :
                with open (self .cache_file ,"r",encoding ="utf-8")as f :
                    cache_data =json .load (f )
                    if cache_data .get ("cache_version")==5 :
                        etag =cache_data .get ("etag","")
                    cached_firmwares =cache_data .get ("firmwares",[])
            except Exception :
                pass

        headers ={
        "User-Agent":"TriCoreDownloader",
        "Accept":"application/vnd.github.v3+json"
        }
        if etag :
            headers ["If-None-Match"]=etag

        url ="https://api.github.com/repos/JeremKOYTB/NX_Firmware/releases?per_page=100"
        req =urllib .request .Request (url ,headers =headers )
        try :
            with net_security .urlopen (req ,timeout =10 )as response :
                new_etag =response .headers .get ("ETag","")
                raw_data =response .read (16 *1024 *1024 ).decode ("utf-8")
                releases =json .loads (raw_data )

            firmwares =[]
            for rel in releases :
                title =rel .get ("name")or rel .get ("tag_name","")
                tag =rel .get ("tag_name","").strip ()
                body =rel .get ("body")or ""
                title_lower =title .lower ()
                is_pre =bool (
                rel .get ("prerelease",False )
                or "[pre-release]"in title_lower
                or "pre-release"in title_lower
                or "prerelease"in title_lower
                )

                if "cartridge"in title_lower or "cartridge"in tag .lower ():
                    continue

                m_ver =RE_VER .search (title )or RE_VER .search (tag )
                if m_ver and m_ver .group (1 )in ["1.0.0","8.1.1"]:
                    continue

                build_match =RE_BUILD_VER .findall (body )
                build_ver =build_match [-1 ]if build_match else ""

                if not build_ver :
                    tag_clean =tag .lstrip ("v")
                    tag_parts =tag_clean .split (".")
                    if len (tag_parts )==3 :
                        build_ver =f"{tag_clean }.0"
                    elif len (tag_parts )==4 :
                        build_ver =tag_clean

                if build_ver =="8.1.1.0030":
                    continue

                if build_ver :
                    clean_display =format_fw_display_title (title ,tag ,body ,is_pre )
                    firmwares .append ({
                    "title":clean_display ,
                    "raw_title":title .strip (),
                    "build_version":build_ver ,
                    "tag_name":tag ,
                    "is_prerelease":is_pre
                    })

            if firmwares :
                try :
                    os .makedirs (os .path .dirname (self .cache_file ),exist_ok =True )
                    with open (self .cache_file ,"w",encoding ="utf-8")as f :
                        json .dump ({"cache_version":5 ,"etag":new_etag ,"firmwares":firmwares },f ,indent =2 )
                except Exception :
                    pass
                self .firmwares_loaded_signal .emit (firmwares )

        except Exception :
            if cached_firmwares :
                self .firmwares_loaded_signal .emit (cached_firmwares )

class DownloadManagerMixin :
    def init_nx_firmware_list (self ):
        try :
            appdata_dir =str (APPDATA_DIR )
        except Exception :
            appdata_dir =os .path .expanduser (
            "~/.config/TriCoreDownloader"if sys .platform !="win32"else "~\\AppData\\Roaming\\TriCoreDownloader"
            )

        os .makedirs (appdata_dir ,exist_ok =True )
        self .nx_fw_cache_file =os .path .join (appdata_dir ,"nx_firmwares_cache.json")

        if os .path .exists (self .nx_fw_cache_file ):
            try :
                with open (self .nx_fw_cache_file ,"r",encoding ="utf-8")as f :
                    cache_data =json .load (f )
                    fws =cache_data .get ("firmwares",[])
                    if fws :
                        self .populate_nx_firmware_list (fws )
            except Exception :
                pass

        self .nx_fw_thread =NxFirmwareListThread (self .nx_fw_cache_file )
        self .nx_fw_thread .firmwares_loaded_signal .connect (self .populate_nx_firmware_list )
        self .nx_fw_thread .start ()

    def populate_cafe_firmware_list (self ):
        if not hasattr (self ,"combo_cafe_fw"):
            return
        current_data =self .combo_cafe_fw .currentData ()
        self .combo_cafe_fw .blockSignals (True )
        self .combo_cafe_fw .clear ()
        reg ="EUR"
        if hasattr (self ,"radio_usa")and self .radio_usa .isChecked ():
            reg ="USA"
        elif hasattr (self ,"radio_jpn")and self .radio_jpn .isChecked ():
            reg ="JPN"
        from .CAFE .wiiu_core import AUTHENTIC_BUILDS_BY_REGION
        builds =AUTHENTIC_BUILDS_BY_REGION .get (reg ,[])
        reg_char ="E"if reg =="EUR"else ("U"if reg =="USA"else "J")
        show_pre =bool (self .config .get ("cafe_show_pre",False ))
        for fw_ver ,pre_prefix ,_ in reversed (builds ):
            if pre_prefix and not show_pre :
                continue
            full_val =f"{pre_prefix }{fw_ver }{reg_char }"
            disp_label =f"{fw_ver } ({reg })"
            if pre_prefix :
                disp_label =f"{pre_prefix }{fw_ver } ({reg })"
            self .combo_cafe_fw .addItem (disp_label ,user_data =full_val )
        if current_data :
            idx =self .combo_cafe_fw .findData (current_data )
            if idx >=0 :
                self .combo_cafe_fw .setCurrentIndex (idx )
        self .combo_cafe_fw .blockSignals (False )

    def populate_nx_firmware_list (self ,firmwares ):
        if not isinstance (firmwares ,list ):
            return
        firmwares =[
        fw for fw in firmwares
        if isinstance (fw ,dict )and fw .get ("build_version")
        and all (isinstance (fw .get (k ,""),str )for k in ("build_version","raw_title","title","tag_name"))
        ]
        if not hasattr (self ,"combo_nx_fw")or not firmwares :
            return
        current_data =self .combo_nx_fw .currentData ()
        self .combo_nx_fw .blockSignals (True )
        self .combo_nx_fw .clear ()

        for fw in firmwares :
            raw_title =fw .get ("raw_title")or fw .get ("title","")
            tag_name =fw .get ("tag_name","")
            is_pre =fw .get ("is_prerelease",False )

            if "cartridge"in raw_title .lower ()or "cartridge"in tag_name .lower ():
                continue
            m_ver =RE_VER .search (raw_title )or RE_VER .search (tag_name )
            if m_ver and m_ver .group (1 )in ["1.0.0","8.1.1"]:
                continue
            if fw .get ("build_version")=="8.1.1.0030":
                continue

            display_title =format_fw_display_title (raw_title ,tag_name ,is_prerelease =is_pre )
            self .combo_nx_fw .addItem (display_title ,user_data =fw ["build_version"])

        if current_data :
            idx =self .combo_nx_fw .findData (current_data )
            if idx >=0 :
                self .combo_nx_fw .setCurrentIndex (idx )
        self .combo_nx_fw .blockSignals (False )

    def _ensure_log_flush_timer(self):
        timer = getattr(self, "_log_flush_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._flush_pending_logs)
            self._log_flush_timer = timer
        return timer

    def _schedule_log_flush(self):
        timer = self._ensure_log_flush_timer()
        if not timer.isActive():
            from .app_utils_dialogs import frame_interval
            timer.start(frame_interval(normal=33, low=50))

    def _clear_pending_logs(self):
        timer = getattr(self, "_log_flush_timer", None)
        if timer is not None and timer.isActive():
            timer.stop()
        pending = getattr(self, "_pending_log_ops", None)
        if pending is not None:
            pending.clear()

    def _flush_pending_logs(self):
        timer = getattr(self, "_log_flush_timer", None)
        if timer is not None and timer.isActive():
            timer.stop()
        ops = getattr(self, "_pending_log_ops", None)
        if not ops:
            return
        batch = list(ops)
        ops.clear()
        console = getattr(self, "console", None)
        if console is None:
            return
        console.setUpdatesEnabled(False)
        try:
            append_buf = []
            for op, text in batch:
                if op == "append":
                    append_buf.append(text)
                else:
                    if append_buf:
                        console.appendPlainText("\n".join(append_buf))
                        append_buf.clear()
                    cursor = console.textCursor()
                    cursor.beginEditBlock()
                    cursor.movePosition(QTextCursor.MoveOperation.End)
                    cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                    cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
                    cursor.insertText(text)
                    cursor.endEditBlock()
                    console.setTextCursor(cursor)
            if append_buf:
                console.appendPlainText("\n".join(append_buf))
            sb = console.verticalScrollBar()
            if sb:
                sb.setValue(sb.maximum())
        finally:
            console.setUpdatesEnabled(True)

    def append_log (self ,text ):
        if hasattr (self ,"console"):
            ops =getattr (self ,"_pending_log_ops",None )
            if ops is None :
                ops =[]
                self ._pending_log_ops =ops
            ops .append (("append",str (text )))
            if len (ops )>=64 :
                self ._flush_pending_logs ()
            else :
                self ._schedule_log_flush ()
        if self .config .get ("advanced_logs",False )and sys .__stderr__ is not None :
            try :
                print (text ,file =sys .__stderr__ )
            except Exception :
                pass

    def replace_last_log (self ,text ):
        if not hasattr (self ,"console"):
            return
        ops =getattr (self ,"_pending_log_ops",None )
        if ops is None :
            ops =[]
            self ._pending_log_ops =ops
        if ops and ops [-1 ][0 ]=="replace":
            ops [-1 ]=("replace",str (text ))
        else :
            ops .append (("replace",str (text )))
        self ._schedule_log_flush ()

    def update_progress (self ,current ,total ):
        if hasattr (self ,"progress_bar"):
            from .app_utils_dialogs import run_tween ,cancel_tween ,_ease_out_cubic
            pb =self .progress_bar
            scale =10000
            if pb .maximum ()!=scale :
                pb .setMaximum (scale )
            target =int (max (0.0 ,min (1.0 ,current /total ))*scale )if total >0 else 0
            if target ==0 or target <pb .value ():
                cancel_tween (pb ,"progress")
                self ._progress_target =target
                if pb .value ()!=target :
                    pb .setValue (target )
            elif target !=getattr (self ,"_progress_target",pb .value ()):
                self ._progress_target =target
                start_val =pb .value ()
                delta =target -start_val
                dur =120 if target >=scale else 180
                run_tween (
                pb ,
                "progress",
                dur ,
                _ease_out_cubic ,
                lambda v ,s =start_val ,d =delta :pb .setValue (int (round (s +d *v ))),
                widget =pb ,
                )

        if hasattr (self ,"lbl_progress_pct"):
            pct =int ((current /total )*100 )if total >0 else 0
            if getattr (self ,"_last_rendered_pct",None )!=pct :
                self ._last_rendered_pct =pct
                self .lbl_progress_pct .setText (f"{pct }%")

    def _set_download_button_waiting(self, waiting):
        btn = getattr(self, "btn_action", None)
        if btn is None:
            return
        depth = getattr(self, "_btn_waiting_depth", 0)
        if waiting:
            self._btn_waiting_depth = depth + 1
            if depth > 0:
                return
            spinner = getattr(self, "spinner_timer", None)
            spinner_was_active = bool(spinner is not None and spinner.isActive())
            if spinner_was_active:
                spinner.stop()
            self._btn_waiting_saved = (
                btn.objectName(),
                btn.text(),
                btn.isEnabled(),
                bool(getattr(btn, "_busy_motion", False)),
                spinner_was_active,
            )
            if hasattr(btn, "set_waiting_state"):
                btn.set_waiting_state(True, self.T("btn_waiting"))
            else:
                btn.setText(self.T("btn_waiting"))
            if btn.styleSheet():
                btn.setStyleSheet("")
            btn.setObjectName("btnWaiting")
            btn.setEnabled(False)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            btn.update()
        else:
            if depth <= 0:
                return
            depth -= 1
            self._btn_waiting_depth = depth
            if depth > 0:
                return
            saved = getattr(self, "_btn_waiting_saved", None)
            self._btn_waiting_saved = None
            if saved is not None:
                prev_obj, prev_text, prev_enabled, prev_busy, prev_spinner = saved
                btn.setObjectName(prev_obj)
                btn.setText(prev_text)
                btn.setEnabled(prev_enabled)
                btn.style().unpolish(btn)
                btn.style().polish(btn)
                if hasattr(btn, "set_waiting_state"):
                    btn.set_waiting_state(False)
                worker_running = bool(getattr(self, "worker", None) is not None and self.worker.isRunning())
                if prev_obj == "btnStop" and worker_running and not getattr(self, "_declined_prompt", False):
                    if prev_busy and hasattr(btn, "set_busy_motion"):
                        btn.set_busy_motion(True)
                    spinner = getattr(self, "spinner_timer", None)
                    if prev_spinner and spinner is not None and not spinner.isActive():
                        spinner.start(100)
                elif prev_obj == "btnDownload" and self.config.get("rainbow_mode", False) and hasattr(self, "tick_rainbow"):
                    self.tick_rainbow(force=True)
                btn.update()
            elif hasattr(btn, "set_waiting_state"):
                btn.set_waiting_state(False)

    def _maybe_suggest_cafe_102(self, target_fw, region):
        from .CAFE.wiiu_core import is_authentic_cafe_build, parse_cafe_target_fw
        fw_base, pre_prefix, reg_char = parse_cafe_target_fw(target_fw)
        if not RE_CAFE_VER.match(target_fw) or not fw_base.startswith("1.") or (fw_base == "1.0.2" and not pre_prefix):
            return target_fw
        if not is_authentic_cafe_build(region, "1.0.2", ""):
            return target_fw
        suggested = f"1.0.2{reg_char}"
        box = QMessageBox(self)
        box.setProperty("tcdNoErrorShake", True)
        box.setWindowTitle(self.T("cafe_fw1x_title"))
        box.setText(self.T("cafe_fw1x_msg").format(target_fw, suggested))
        box.setIcon(QMessageBox.Icon.Question)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.Yes)
        btn_yes = box.button(QMessageBox.StandardButton.Yes)
        btn_no = box.button(QMessageBox.StandardButton.No)
        if btn_yes:
            btn_yes.setText(self.T("btn_yes"))
        if btn_no:
            btn_no.setText(self.T("btn_no"))
        self._set_download_button_waiting(True)
        try:
            if box.exec() == QMessageBox.StandardButton.Yes:
                return suggested
            return target_fw
        finally:
            self._set_download_button_waiting(False)

    def show_centered_msg (self ,title ,text ):
        dialog =QDialog (self )
        dialog .setWindowTitle (title )

        layout =QVBoxLayout (dialog )
        layout .setContentsMargins (35 ,20 ,35 ,25 )
        layout .setSpacing (16 )

        lbl =QLabel (text )
        lbl .setAlignment (Qt .AlignmentFlag .AlignCenter )
        lbl .setWordWrap (True )
        lbl .setFixedWidth (380 )
        lbl .setStyleSheet ("line-height: 22px; font-size: 10.5pt;")
        layout .addWidget (lbl )

        btn_layout =QHBoxLayout ()
        btn =QPushButton (self .T ("btn_ok"))
        btn .setMinimumWidth (140 )
        btn .setMinimumHeight (36 )
        btn .setCursor (Qt .CursorShape .PointingHandCursor )
        btn .clicked .connect (dialog .accept )

        btn_layout .addStretch ()
        btn_layout .addWidget (btn )
        btn_layout .addStretch ()
        layout .addLayout (btn_layout )

        dialog .setSizePolicy (QSizePolicy .Policy .Preferred ,QSizePolicy .Policy .Preferred )
        dialog .adjustSize ()
        dialog .exec ()

    def handle_overwrite_prompt(self, version):
        if hasattr(self, "audio"):
            self.audio.stop_all()
        dialog = QDialog(self)
        dialog.setProperty("tcdNoErrorShake", True)
        dialog.setWindowTitle(self.T("overwrite_title"))
        dialog.setMinimumWidth(420)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(30, 14, 30, 22)
        layout.setSpacing(18)

        lbl = QLabel(self.T("overwrite_msg").format(version))
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("line-height: 22px; font-size: 10.5pt;")
        layout.addWidget(lbl)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(16)
        btn_layout.addStretch()

        btn_yes = QPushButton(self.T("btn_yes"))
        btn_yes.setMinimumWidth(100)
        btn_yes.setMinimumHeight(34)
        btn_yes.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_yes.clicked.connect(dialog.accept)

        btn_no = QPushButton(self.T("btn_no"))
        btn_no.setMinimumWidth(100)
        btn_no.setMinimumHeight(34)
        btn_no.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_no.clicked.connect(dialog.reject)

        btn_layout.addWidget(btn_yes)
        btn_layout.addWidget(btn_no)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)

        self._set_download_button_waiting(True)
        try:
            choice = dialog.exec() == QDialog.DialogCode.Accepted
            if not choice:
                self._declined_prompt = True
        finally:
            self._set_download_button_waiting(False)

        if hasattr(self, "audio"):
            if choice:
                self.audio.play_loading_loop(self.current_console)
            else:
                self.audio.stop_all()

        if getattr(self, "worker", None) is not None and hasattr(self.worker, "receive_overwrite_choice"):
            self.worker.receive_overwrite_choice(choice)

    def handle_skip_prompt(self, title_id):
        if getattr(self, "_always_skip_404", False):
            if getattr(self, "worker", None) is not None and hasattr(self.worker, "receive_skip_choice"):
                try:
                    self.worker.receive_skip_choice(True, True)
                except TypeError:
                    self.worker.receive_skip_choice(True)
            return

        if hasattr(self, "audio"):
            self.audio.stop_all()
        dialog = QDialog(self)
        dialog.setProperty("tcdNoErrorShake", True)
        dialog.setWindowTitle(self.T("skip_404_title"))
        dialog.setMinimumWidth(440)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(30, 14, 30, 22)
        layout.setSpacing(18)

        lbl = QLabel(self.T("skip_404_msg").format(title_id))
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("line-height: 22px; font-size: 10.5pt;")
        layout.addWidget(lbl)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(12)
        btn_layout.addStretch()

        btn_yes = QPushButton(self.T("btn_yes"))
        btn_yes.setMinimumHeight(34)
        btn_yes.setCursor(Qt.CursorShape.PointingHandCursor)

        btn_always_yes = QPushButton(self.T("btn_always_yes"))
        btn_always_yes.setMinimumHeight(34)
        btn_always_yes.setCursor(Qt.CursorShape.PointingHandCursor)

        btn_no = QPushButton(self.T("btn_no"))
        btn_no.setMinimumHeight(34)
        btn_no.setCursor(Qt.CursorShape.PointingHandCursor)

        choice_res = [False, False]

        def on_yes():
            choice_res[0] = True
            choice_res[1] = False
            dialog.accept()

        def on_always():
            choice_res[0] = True
            choice_res[1] = True
            self._always_skip_404 = True
            dialog.accept()

        def on_no():
            choice_res[0] = False
            choice_res[1] = False
            dialog.reject()

        btn_yes.clicked.connect(on_yes)
        btn_always_yes.clicked.connect(on_always)
        btn_no.clicked.connect(on_no)

        btn_layout.addWidget(btn_yes)
        btn_layout.addWidget(btn_always_yes)
        btn_layout.addWidget(btn_no)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)

        self._set_download_button_waiting(True)
        try:
            dialog.exec()
            if not choice_res[0]:
                self._declined_prompt = True
        finally:
            self._set_download_button_waiting(False)

        if hasattr(self, "audio"):
            if choice_res[0]:
                self.audio.play_loading_loop(self.current_console)
            else:
                self.audio.stop_all()

        if getattr(self, "worker", None) is not None and hasattr(self.worker, "receive_skip_choice"):
            try:
                self.worker.receive_skip_choice(choice_res[0], choice_res[1])
            except TypeError:
                self.worker.receive_skip_choice(choice_res[0])

    def perform_security_cleanup (self ):
        root =os .path .dirname (os .path .abspath (sys .argv [0 ]))
        files_to_purge =["switch_client.crt","switch_client.key"]
        dirs_to_purge =["temp_dl"]

        for f in files_to_purge :
            p =os .path .join (root ,f )
            if os .path .exists (p ):
                try :
                    os .remove (p )
                except Exception :
                    pass

        for d in dirs_to_purge :
            p =os .path .join (root ,d )
            if os .path .exists (p ):
                try :
                    shutil .rmtree (p ,ignore_errors =True )
                except Exception :
                    pass

        if hasattr (self ,"keys_dir")and os .path .exists (self .keys_dir ):
            try :
                shutil .rmtree (self .keys_dir ,ignore_errors =True )
            except Exception :
                pass

        try :
            appdata_dir =str (APPDATA_DIR )
            temp_updater_path =os .path .join (appdata_dir ,"TempUpdater.py")
            if os .path .exists (temp_updater_path ):
                os .remove (temp_updater_path )
        except Exception :
            pass

    def _cleanup_previous_worker (self ):
        if getattr (self ,"worker",None )is not None :
            try :
                if self .worker .isRunning ():
                    self .worker .stop ()
                    self .worker .wait (1000 )
                self .worker .deleteLater ()
            except Exception :
                pass
            self .worker =None

    def _log_advanced_environment_header (self ):
        if not self .config .get ("advanced_logs",False ):
            return
        if self .config .get ("console_mode","NX")=="NX":
            return
        if hasattr (self ,"get_runtime_env_summary"):
            try :
                os_name ,arch_name ,build_edition ,py_edition =self .get_runtime_env_summary ()
                self .append_log ("==================================================")
                self .append_log (self .T ("log_adv_banner_pre"))
                self .append_log ("==================================================")
                self .append_log (self .T ("log_env_hw"))
                self .append_log (self .T ("log_env_os").format (os_name ))
                self .append_log (self .T ("log_env_plat").format (platform .platform ()))
                self .append_log (self .T ("log_env_arch").format (f"{arch_name } ({platform .architecture ()[0 ]})"))
                self .append_log (self .T ("log_env_mode").format (f"{build_edition } ({py_edition })"))
                self .append_log (self .T ("log_env_py").format (f"{platform .python_version ()} ({py_edition })"))
                self.append_log(self.T("log_env_outdir").format(self.config.get("output_dir") or self.T("lbl_not_set")))
                self .append_log ("==================================================\n")
            except Exception :
                pass

    def _safe_ui_step(self, label, func):
        try:
            func()
        except Exception:
            try:
                traceback.print_exc()
                if hasattr(self, "console"):
                    self.console.appendPlainText("\n" + self.T("log_ui_error").format(label) + "\n" + traceback.format_exc())
            except Exception:
                pass

    def setup_ui_for_download(self):
        from .app_utils_dialogs import cancel_tween
        self._btn_waiting_depth = 0
        self._btn_waiting_saved = None
        self._safe_ui_step("pending_logs", self._clear_pending_logs)
        self._safe_ui_step("lock", lambda: self.set_ui_locked(True))
        self._safe_ui_step("console_clear", self.console.clear)

        def _reset_progress():
            cancel_tween(self.progress_bar, "progress")
            self._progress_target = 0
            self.progress_bar.setValue(0)
            self.lbl_progress_pct.setText("0%")
            self._last_rendered_pct = 0
        self._safe_ui_step("progress", _reset_progress)

        def _prepare_button():
            if hasattr(self.btn_action, "set_waiting_state"):
                self.btn_action.set_waiting_state(False)
            if self.btn_action.styleSheet():
                self.btn_action.setStyleSheet("")
        self._safe_ui_step("button_state", _prepare_button)

        self.btn_action.setEnabled(True)
        self.btn_action.setText(self.T("btn_stop"))
        self.btn_action.setObjectName("btnStop")
        self.btn_action.style().unpolish(self.btn_action)
        self.btn_action.style().polish(self.btn_action)

        def _start_spinner():
            if hasattr(self, "symbol_reset_timer"):
                self.symbol_reset_timer.stop()
            self.spinner_idx = 0
            from .app_utils_dialogs import reset_transfer_stats
            reset_transfer_stats()
            self._stats_samples = []
            self.spinner_timer.start(100)
            if hasattr(self.btn_action, "set_busy_motion"):
                self.btn_action.set_busy_motion(True)
        self._safe_ui_step("spinner", _start_spinner)

        self._always_skip_404 = False
        self._declined_prompt = False
        self._safe_ui_step("env_header", self._log_advanced_environment_header)

    def connect_worker_and_start (self ):
        if not getattr (self ,"worker",None ):
            return

        try :
            self .worker .log_signal .connect (self .append_log )
            self .worker .log_replace_signal .connect (self .replace_last_log )
            self .worker .progress_signal .connect (self .update_progress )

            if hasattr (self .worker ,"ask_overwrite_signal"):
                self .worker .ask_overwrite_signal .connect (self .handle_overwrite_prompt )
            if hasattr (self .worker ,"ask_skip_signal"):
                self .worker .ask_skip_signal .connect (self .handle_skip_prompt )

            self .worker .finished_signal .connect (self .on_download_finished )
            self .worker .start ()

        except Exception :
            err_txt =self .T ("err_worker_init")
            error_msg =f"\n[!] {err_txt }\n{traceback .format_exc ()}"
            if hasattr (self ,"console"):
                self .console .appendPlainText (error_msg )
            self .on_download_finished (False ,err_txt )

    def open_config_top (self ):
        self .switch_tab_animated (1 )
        if hasattr (self ,"settings_scroll"):
            scroll_to_top (self .settings_scroll ,260 )

    def warn_if_boot9_unusable (self ,option_key ):
        path =self .input_boot9 .text ()if hasattr (self ,"input_boot9")else self .config .get ("boot9_path","")
        from .CTR .core_3ds import check_boot9
        status =check_boot9 (path )
        if status =="ok":
            return False
        self .show_centered_msg (self .T ("boot9_required_title"),self .T (f"boot9_{status }_msg").format (self .T (option_key )))
        return True

    def toggle_download (self ):
        if getattr (self ,"_is_toggling",False ):
            return

        self ._is_toggling =True
        QTimer .singleShot (500 ,lambda :setattr (self ,"_is_toggling",False ))

        mode =self .config .get ("console_mode","NX")

        if getattr (self ,"worker",None )is not None and self .worker .isRunning ():
            self .append_log (f"\n[!] {self .T ('btn_stop')} ...")
            self .worker .stop ()
            self .btn_action .setEnabled (False )

            self .audio .play_stop (self .current_console )

            self .spinner_timer .stop ()
            if hasattr (self ,"btn_action")and hasattr (self .btn_action ,"set_busy_motion"):
                self .btn_action .set_busy_motion (False )
            if hasattr (self ,"lbl_dl_mode"):
                self .lbl_dl_mode .setPixmap (self .get_svg_pixmap (CROSS_SVG ,18 ,18 ))
                if hasattr (self ,"animate_widget_fade"):
                    self .animate_widget_fade (self .lbl_dl_mode ,160 )
                self .symbol_reset_timer .start (10000 )
            return

        self .audio .play_console_click (self .current_console)
        out_dir =self .input_output .text ().strip ()if hasattr (self ,"input_output")else self .config .get ("output_dir","")
        if out_dir and not paths_exist ([out_dir ])[0 ]:
            if not self .verify_and_create_export_folder (out_dir ):
                self .audio .play_result (self .current_console ,False)
                self .open_config_top ()
                return

        if hasattr (self ,"input_output"):
            self .config ["output_dir"]=out_dir
            self .config [f"output_dir_{mode .lower ()}"]=out_dir

        if mode =="NX":
            if hasattr (self ,"input_hactool"):
                self .config ["hactool"]=self .input_hactool .text ().strip ()
            if hasattr (self ,"input_keys"):
                self .config ["prod_keys"]=self .input_keys .text ().strip ()
            if hasattr (self ,"input_prodinfo"):
                self .config ["prodinfo"]=self .input_prodinfo .text ().strip ()
        elif mode =="CTR":
            if hasattr (self ,"input_boot9"):
                self .config ["boot9_path"]=self .input_boot9 .text ().strip ()
            if hasattr (self ,"chk_ctr_decrypt"):
                self .config ["decrypt_cia"]=self .chk_ctr_decrypt .isChecked ()
            if hasattr (self ,"chk_ctr_extract"):
                self .config ["extract_ctr"]=self .chk_ctr_extract .isChecked ()
        elif mode =="CAFE":
            if hasattr (self ,"input_otp"):
                self .config ["otp_path"]=self .input_otp .text ().strip ()

        if mode =="NX":
            version =""
            if hasattr (self ,"radio_group"):
                if hasattr (self ,"radio_manual")and self .radio_manual .isChecked ():
                    version =self .input_manual .text ().strip ()
                    if not RE_NX_VER .match (version ):
                        self .audio .play_result (self .current_console ,False)
                        self .show_centered_msg (self .T ("err_format_title"),self .T ("err_format_msg"))
                        return
                elif hasattr (self ,"radio_list")and self .radio_list .isChecked ():
                    if hasattr (self ,"combo_nx_fw"):
                        version =self .combo_nx_fw .currentData ()or ""
                    if not version or not RE_NX_VER .match (version ):
                        self .audio .play_result (self .current_console ,False)
                        self .show_centered_msg (self .T ("msg_error_title"),self .T ("err_no_fw_selected"))
                        return

            req =["hactool","prod_keys","prodinfo","output_dir"]
            label_map ={"hactool":"lbl_hactool","prod_keys":"lbl_keys","prodinfo":"lbl_prodinfo","output_dir":"lbl_out"}
            found =paths_exist ([self .config .get (k ,"").strip ()for k in req ])
            errs =[
            f"  {self .T (label_map [k ])}"
            for k ,ok in zip (req ,found )
            if not ok
            ]

            if errs :
                self .audio .play_result (self .current_console ,False)
                err_text =self .T ("msg_err_cfg")+"\n"+"\n".join (errs )
                self .show_centered_msg (self .T ("msg_error_title"),err_text )
                self .open_config_top ()
                return

            if self .config .get ("nx_extract",False ):
                msg_em =QMessageBox (self )
                if hasattr (self ,"get_app_icon"):
                    msg_em .setWindowIcon (self .get_app_icon ())
                msg_em .setIcon (QMessageBox .Icon .Question )
                msg_em .setWindowTitle (self .T ("title_nx_extract_errmsg"))
                msg_em .setText (self .T ("msg_nx_extract_errmsg"))
                btn_skip_em =msg_em .addButton (self .T ("btn_skip_errmsg"),QMessageBox .ButtonRole .AcceptRole )
                btn_ext_em =msg_em .addButton (self .T ("btn_extract_errmsg"),QMessageBox .ButtonRole .YesRole )
                btn_cancel_em =msg_em .addButton (self .T ("btn_cancel"),QMessageBox .ButtonRole .RejectRole )
                msg_em .setDefaultButton (btn_skip_em )
                msg_em .setEscapeButton (btn_cancel_em )
                msg_em .exec ()
                clicked_em =msg_em .clickedButton ()
                if clicked_em is None or clicked_em ==btn_cancel_em :
                    return
                self .config ["nx_extract_error_message"]=(clicked_em ==btn_ext_em )
            else :
                self .config ["nx_extract_error_message"]=False

            nx_will_prompt = False
            if out_dir and os.path.isdir(out_dir):
                if version and version != "LATEST":
                    base_nx =os .path .join (out_dir ,f"Firmware {version }")
                    nx_candidates =[base_nx ,f"{base_nx }.zip"]
                    if self .config .get ("build_nsp",False ):
                        nx_candidates .append (f"{base_nx }.nsp")
                    if self .config .get ("nx_extract",False ):
                        nx_candidates .append (os .path .join (out_dir ,f"Extracted_Firmware {version }"))
                    if any (os .path .exists (p )for p in nx_candidates ):
                        nx_will_prompt =True
                else :
                    try :
                        for entry in os .scandir (out_dir ):
                            if entry .name .startswith ("Firmware ")or (
                            self .config .get ("nx_extract",False )and entry .name .startswith ("Extracted_Firmware ")
                            ):
                                nx_will_prompt =True
                                break
                    except Exception :
                        pass

            self .setup_ui_for_download ()
            if not nx_will_prompt :
                self .audio .play_start_sequence (self .current_console )
            self ._cleanup_previous_worker ()

            try :
                from .NX .worker import DownloaderWorker
                self .worker =DownloaderWorker (version ,self .config .copy ())
                self .connect_worker_and_start ()
            except Exception :
                err_txt =self .T ("err_worker_nx")
                error_msg =f"\n[!] {err_txt }\n{traceback .format_exc ()}"
                if hasattr (self ,"console"):
                    self .console .appendPlainText (error_msg )
                self .on_download_finished (False ,err_txt )

        elif mode =="CAFE":
            if not out_dir or not paths_exist ([out_dir ])[0 ]:
                self .audio .play_result (self .current_console ,False)
                errs =[f"  {self .T ('lbl_out')}"]
                err_text =self .T ("msg_err_cfg")+"\n"+"\n".join (errs )
                self .show_centered_msg (self .T ("msg_error_title"),err_text )
                self .open_config_top ()
                return

            target_fw =""
            region ="EUR"

            if hasattr (self ,"radio_group")and self .radio_group .checkedButton ()!=getattr (self ,"radio_latest",None ):
                if hasattr (self ,"radio_list")and self .radio_list .isChecked ():
                    if hasattr (self ,"combo_cafe_fw"):
                        target_fw =self .combo_cafe_fw .currentData ()or ""
                    if not target_fw :
                        self .audio .play_result (self .current_console ,False)
                        self .show_centered_msg (self .T ("msg_error_title"),self .T ("err_no_fw_selected"))
                        return
                else :
                    target_fw =self .input_manual .text ().strip ().upper ()
                    if not RE_CAFE_VER .match (target_fw ):
                        self .audio .play_result (self .current_console ,False)
                        self .show_centered_msg (self .T ("err_format_title"),self .T ("err_format_msg_cafe"))
                        return
                region_char =target_fw [-1 ]
                if region_char =="E":
                    region ="EUR"
                elif region_char =="U":
                    region ="USA"
                elif region_char =="J":
                    region ="JPN"
            else :
                if self .radio_usa .isChecked ():
                    region ="USA"
                elif self .radio_jpn .isChecked ():
                    region ="JPN"
                else :
                    region ="EUR"

            if target_fw :
                from .CAFE .wiiu_core import (
                is_authentic_cafe_build ,
                is_known_cafe_build_any_region ,
                parse_cafe_target_fw ,
                parse_fw_tuple ,
                )
                fw_base ,pre_prefix ,_ =parse_cafe_target_fw (target_fw )
                fw_tuple =parse_fw_tuple (fw_base )
                if not is_authentic_cafe_build (region ,fw_base ,pre_prefix )and (
                fw_tuple [0 ]<2
                or bool (pre_prefix )
                or is_known_cafe_build_any_region (fw_base ,pre_prefix )
                ):
                    self .audio .play_result (self .current_console ,False)
                    self .show_centered_msg (
                    self .T ("msg_error_title"),
                    self .T ("err_cafe_fw_region_unavailable").format (target_fw ,region ),
                    )
                    return
                target_fw =self ._maybe_suggest_cafe_102 (target_fw ,region )

            otp_path =self .config .get ("otp_path","").strip ()
            if not os .path .isfile (otp_path )and os .path .isfile ("otp.bin"):
                otp_path =os .path .abspath ("otp.bin")

            otp_key =self .config .get ("otp_key","").strip ()
            force_prompt =getattr (self ,"_force_key_prompt",False )
            self ._force_key_prompt =False
            ignore_file =getattr (self ,"_ignore_otp_file_once",False )
            self ._ignore_otp_file_once =False

            if not ignore_file :
                self ._fallback_key_used =False

            is_file =os .path .isfile (otp_path )if not (force_prompt or ignore_file )else False
            is_key_valid =(RE_HEX32 .match (otp_key )is not None )if not force_prompt else False

            if is_file :
                try :
                    if os .path .getsize (otp_path )==0 :
                        is_file =False
                except Exception :
                    is_file =False

            if is_file :
                otp_input =otp_path
                is_key =False
            elif is_key_valid :
                otp_input =otp_key
                is_key =True
            else:
                title = self.T("title_input_otp")
                msg = self.T("msg_input_otp")
                chk_txt = self.T("chk_remember_key")
                btn_ok_txt = self.T("btn_ok")
                btn_cancel_txt = self.T("btn_cancel")

                self._set_download_button_waiting(True)
                key_cancelled = False
                try:
                    while True:
                        dialog = OtpInputDialog(self, title, msg, chk_txt, btn_ok_txt, btn_cancel_txt, otp_key)
                        if dialog.exec() == QDialog.DialogCode.Accepted:
                            key, remember = dialog.get_data()
                            if RE_HEX32.match(key):
                                otp_input = key
                                is_key = True
                                if remember:
                                    self.config["otp_key"] = key
                                    save_config(self.config)
                                else:
                                    if "otp_key" in self.config:
                                        self.config["otp_key"] = ""
                                        save_config(self.config)
                                break
                            else:
                                self .audio .play_result (self.current_console, False)
                                self.show_centered_msg(self.T("msg_error_title"), self.T("err_invalid_key"))
                        else:
                            self .audio .play_result (self.current_console, False)
                            key_cancelled = True
                            break
                finally:
                    self._set_download_button_waiting(False)
                if key_cancelled:
                    self._clear_pending_logs()
                    self.console.clear()
                    self.append_log(self.T("log_cafe_key_cancelled"))
                    if hasattr(self.btn_action, "play_error_shake"):
                        self.btn_action.play_error_shake(self.T("btn_error_oh"), self.T("btn_start"))
                    return

            if self .radio_mlc .isChecked ():
                partitions =["MLC"]
            elif self .radio_slc .isChecked ():
                partitions =["SLC"]
            elif hasattr (self ,"radio_vwii")and self .radio_vwii .isChecked ():
                partitions =["vWii"]
            else :
                partitions =["MLC","SLC","vWii"]

            cafe_will_prompt =False
            if out_dir :
                cafe_target_path =Path (out_dir )/region
                if cafe_target_path .exists ()and any (cafe_target_path .iterdir ()):
                    cafe_will_prompt =True

            self .config ["cafe_partitions"]=partitions
            self .config ["cafe_region"]=region
            self .setup_ui_for_download ()
            if not cafe_will_prompt :
                self .audio .play_start_sequence (self .current_console )

            if self .config .get ("advanced_logs",False ):
                self .append_log (self .T ("log_mode_cafe"))
                self .append_log (self .T ("log_target_region").format (region ))
                self .append_log (self .T ("log_target_parts").format (" + ".join (partitions )))
                if is_key :
                    self .append_log (self .T ("log_manual_key").format (otp_input [:6 ],otp_input [-4 :]))
                else :
                    self .append_log (self .T ("log_otp_detected").format (otp_input ))
            else :
                if target_fw :
                    self .append_log (self .T ("log_dl_fw").format (target_fw ))
                else :
                    self .append_log (self .T ("log_latest_dl"))

            worker_config =self .config .copy ()
            if is_key :
                worker_config ["otp_path"]=otp_input
            if target_fw :
                worker_config ["target_firmware"]=target_fw

            self ._cleanup_previous_worker ()

            try :
                from .CAFE .worker import CafeDownloaderWorker
                self .worker =CafeDownloaderWorker (region ,worker_config )
                self .connect_worker_and_start ()
            except Exception :
                err_txt =self .T ("err_worker_cafe")
                error_msg =f"\n[!] {err_txt }\n{traceback .format_exc ()}"
                if hasattr (self ,"console"):
                    self .console .appendPlainText (error_msg )
                self .on_download_finished (False ,err_txt )

        elif mode =="CTR":
            if not out_dir or not paths_exist ([out_dir ])[0 ]:
                self .audio .play_result (self .current_console ,False)
                errs =[f"  {self .T ('lbl_out')}"]
                err_text =self .T ("msg_err_cfg")+"\n"+"\n".join (errs )
                self .show_centered_msg (self .T ("msg_error_title"),err_text )
                self .open_config_top ()
                return

            for config_key ,option_key in (("decrypt_cia","chk_ctr_decrypt"),("extract_ctr","chk_ctr_extract")):
                if self .config .get (config_key )and self .warn_if_boot9_unusable (option_key ):
                    self .audio .play_result (self .current_console ,False)
                    self .open_config_top ()
                    return

            is_new_3ds =bool (hasattr (self ,"radio_new_3ds")and self .radio_new_3ds .isChecked ())
            self .config ["ctr_model"]="NEW"if is_new_3ds else "OLD"

            if hasattr (self ,"radio_ctr_usa")and self .radio_ctr_usa .isChecked ():
                self .config ["ctr_region"]="USA"
            elif hasattr (self ,"radio_ctr_jpn")and self .radio_ctr_jpn .isChecked ():
                self .config ["ctr_region"]="JPN"
            elif hasattr (self ,"radio_ctr_aus")and self .radio_ctr_aus .isChecked ():
                self .config ["ctr_region"]="AUS"
            elif hasattr (self ,"radio_ctr_kor")and self .radio_ctr_kor .isChecked ():
                self .config ["ctr_region"]="KOR"
            elif hasattr (self ,"radio_ctr_chn")and self .radio_ctr_chn .isChecked ():
                self .config ["ctr_region"]="CHN"
            elif hasattr (self ,"radio_ctr_twn")and self .radio_ctr_twn .isChecked ():
                self .config ["ctr_region"]="TWN"
            else :
                self .config ["ctr_region"]="EUR"

            target_fw ="LATEST"
            if hasattr (self ,"radio_group")and self .radio_group .checkedButton ()!=getattr (self ,"radio_latest",None ):
                raw_manual_fw =self .input_manual .text ().strip ().upper ()
                m_ctr =RE_CTR_VER .match (raw_manual_fw )
                if not m_ctr :
                    self .audio .play_result (self .current_console ,False)
                    self .show_centered_msg (self .T ("err_format_title"),self .T ("err_format_msg_ctr"))
                    return
                target_fw =m_ctr .group (1 )
                if is_new_3ds and tuple (int (x )for x in re .findall (r"\d+",target_fw ))<CTR_NEW_MIN_FW :
                    self .audio .play_result (self .current_console ,False)
                    self .show_centered_msg (self .T ("err_ctr_new_min_title"),self .T ("err_ctr_new_min_msg").format (target_fw ))
                    return
                suffix_letter =m_ctr .group (2 )
                if suffix_letter :
                    letter_map ={"U":"USA","J":"JPN","K":"KOR","C":"CHN","T":"TWN","A":"AUS","E":"EUR"}
                    if suffix_letter in letter_map and not (suffix_letter =="E"and self .config ["ctr_region"]=="AUS"):
                        self .config ["ctr_region"]=letter_map [suffix_letter ]

            ctr_will_prompt =False
            if out_dir and os .path .isdir (out_dir ):
                display_reg =self .config .get ("ctr_region","EUR")
                model_lbl ="NEW"if is_new_3ds else "OLD"
                if target_fw !="LATEST":
                    ctr_target_path =Path (out_dir )/f"{target_fw .replace ('.','_').replace ('-','_')}_{display_reg }_{model_lbl }"
                    if ctr_target_path .exists ()and any (ctr_target_path .iterdir ()):
                        ctr_will_prompt =True
                else :
                    suffix =f"_{display_reg }_{model_lbl }"
                    try :
                        for entry in os .scandir (out_dir ):
                            if entry .is_dir ()and entry .name .endswith (suffix )and any (os .scandir (entry .path )):
                                ctr_will_prompt =True
                                break
                    except Exception :
                        pass

            self .setup_ui_for_download ()
            if not ctr_will_prompt :
                self .audio .play_start_sequence (self .current_console )

            if self.config.get("advanced_logs", False):
                self.append_log(self.T("log_mode_ctr"))
                model_str = self.T("ctr_model_new") if is_new_3ds else self.T("ctr_model_old")
                self .append_log (self .T ("log_target_model").format (model_str ))
                self .append_log (self .T ("log_target_fw").format (target_fw ))
            else :
                if target_fw and target_fw !="LATEST":
                    self .append_log (self .T ("log_dl_fw").format (target_fw ))
                else :
                    self .append_log (self .T ("log_latest_dl"))

            self ._cleanup_previous_worker ()

            worker_config =self .config .copy ()
            try :
                from .CTR .worker import CtrDownloaderWorker
                self .worker =CtrDownloaderWorker (target_fw ,is_new_3ds ,worker_config )
                self .connect_worker_and_start ()
            except Exception :
                err_txt =self .T ("err_worker_ctr")
                error_msg =f"\n[!] {err_txt }\n{traceback .format_exc ()}"
                if hasattr (self ,"console"):
                    self .console .appendPlainText (error_msg )
                self .on_download_finished (False ,err_txt )

    def open_export_folder (self ,folder_path ):
        if folder_path and os .path .exists (folder_path ):
            try :
                if sys .platform =="win32":
                    os .startfile (folder_path )
                elif sys .platform =="darwin":
                    subprocess .Popen (["open",folder_path ])
                else :
                    from .config import build_clean_subprocess_env
                    try :
                        subprocess .Popen (["xdg-open",folder_path ],env =build_clean_subprocess_env (),start_new_session =True )
                    except OSError :
                        from PyQt6 .QtCore import QUrl
                        from PyQt6 .QtGui import QDesktopServices
                        QDesktopServices .openUrl (QUrl .fromLocalFile (folder_path ))
            except Exception as e :
                if sys .__stderr__ is not None :
                    print (self .T ("log_open_folder_failed").format (e ),file =sys .__stderr__ )

    def on_download_finished (self ,success ,message ):
        self ._flush_pending_logs ()
        is_crypto_failure =False
        if not success and self .current_console =="CAFE"and message :
            msg_upper =str (message ).upper ()
            translated_err =self .T ("err_common_key_invalid").upper ()

            if "ERR_COMMON_KEY_INVALID"in msg_upper or "ERR_COMMON_KEY_FORMAT"in msg_upper :
                is_crypto_failure =True
            elif translated_err in msg_upper :
                is_crypto_failure =True
            elif "DECRYPTION CHALLENGE"in msg_upper or "HEURISTIC"in msg_upper :
                is_crypto_failure =True

        self._btn_waiting_depth = 0
        self._btn_waiting_saved = None
        if hasattr(self, "btn_action") and hasattr(self.btn_action, "set_waiting_state"):
            self.btn_action.set_waiting_state(False)
        if is_crypto_failure :
            self .set_ui_locked (False )
            self .btn_action .setEnabled (True )
            self .btn_action .setText (self .T ("btn_start"))
            self .btn_action .setObjectName ("btnDownload")
            self .btn_action .style ().unpolish (self .btn_action )
            self .btn_action .style ().polish (self .btn_action )
            self .perform_security_cleanup ()
            self .spinner_timer .stop ()
            if hasattr (self ,"btn_action")and hasattr (self .btn_action ,"set_busy_motion"):
                self .btn_action .set_busy_motion (False )

            if hasattr (self ,"lbl_dl_mode"):
                self .lbl_dl_mode .setPixmap (self .get_svg_pixmap (CROSS_SVG ,18 ,18 ))
                if hasattr (self ,"animate_widget_fade"):
                    self .animate_widget_fade (self .lbl_dl_mode ,160 )
                self .symbol_reset_timer .start (10000 )

            if hasattr (self ,"progress_bar"):
                from .app_utils_dialogs import cancel_tween
                cancel_tween (self .progress_bar ,"progress")
                self ._progress_target =0
                self .progress_bar .setValue (0 )
            if hasattr (self ,"lbl_progress_pct"):
                self .lbl_progress_pct .setText ("0%")
            self ._last_rendered_pct =0

            self .config ["otp_key"]=""
            self .config ["otp_path"]=""
            save_config (self .config )

            if hasattr (self ,"input_otp"):
                self .input_otp .clear ()

            self .audio .play_result (self .current_console ,False )
            if hasattr (self ,"btn_action")and hasattr (self .btn_action ,"play_error_shake"):
                self .btn_action .play_error_shake (self .T ("btn_error_oh"),self .T ("btn_start"))
            self .show_centered_msg (self .T ("msg_error_title"),self .T ("err_common_key_invalid"))
            QTimer .singleShot (100 ,self .toggle_download )
            return

        self .set_ui_locked (False )
        self .btn_action .setEnabled (True )
        self .btn_action .setText (self .T ("btn_start"))
        self .btn_action .setObjectName ("btnDownload")
        self .btn_action .style ().unpolish (self .btn_action )
        self .btn_action .style ().polish (self .btn_action )
        self .perform_security_cleanup ()

        self .spinner_timer .stop ()
        if hasattr (self ,"btn_action")and hasattr (self .btn_action ,"set_busy_motion"):
            self .btn_action .set_busy_motion (False )
        if success :
            ext_warn =getattr (getattr (self ,"worker",None ),"extraction_warning",None )
            self .audio .play_result (self .current_console ,True ,bool (ext_warn ))
            if hasattr (self ,"btn_action")and hasattr (self .btn_action ,"play_success_hop"):
                self .btn_action .play_success_hop (self .T ("btn_success"),self .T ("btn_start"))

            if hasattr (self ,"lbl_dl_mode"):
                self .lbl_dl_mode .setPixmap (self .get_svg_pixmap (TILDE_SVG if ext_warn else CHECK_SVG ,18 ,18 ))
                if hasattr (self ,"animate_widget_fade"):
                    self .animate_widget_fade (self .lbl_dl_mode ,160 )
                self .symbol_reset_timer .start (10000 )

            if ext_warn :
                box_ext =QMessageBox (self )
                box_ext .setProperty ("tcdNoErrorShake",True )
                if hasattr (self ,"get_app_icon"):
                    box_ext .setWindowIcon (self .get_app_icon ())
                box_ext .setIcon (QMessageBox .Icon .Warning )
                box_ext .setWindowTitle (self .T ("title_extract_warning"))
                box_ext .setText (str (ext_warn ))
                box_ext .exec ()

            mode_lower =self .current_console .lower ()
            ask_key =f"ask_open_folder_{mode_lower }"
            auto_key =f"auto_open_folder_{mode_lower }"
            msg_desc_key =f"msg_open_folder_desc_{self .current_console }"
            target_open_dir =self .config .get ("output_dir")or (message if message and os .path .isdir (str (message ))else "")

            if self.config.get(ask_key, True):
                dialog = QDialog(self)
                dialog.setProperty("tcdNoErrorShake", True)
                dialog.setWindowTitle(self.T("msg_open_folder_title"))
                dialog .setMinimumWidth (450 )
                layout =QVBoxLayout (dialog )
                layout .setContentsMargins (25 ,25 ,25 ,20 )
                layout .setSpacing (15 )

                lbl_desc =QLabel (self .T (msg_desc_key ))
                lbl_desc .setWordWrap (True )
                lbl_desc .setAlignment (Qt .AlignmentFlag .AlignCenter )
                layout .addWidget (lbl_desc )

                cb_never =QCheckBox (self .T ("chk_never_ask"))
                layout .addWidget (cb_never ,0 ,Qt .AlignmentFlag .AlignCenter )
                layout .addSpacing (10 )

                btn_yes ,btn_no =QPushButton (self .T ("btn_yes")),QPushButton (self .T ("btn_no"))
                btn_yes .clicked .connect (dialog .accept )
                btn_no .clicked .connect (dialog .reject )

                btn_layout =QHBoxLayout ()
                btn_layout .addStretch ()
                btn_layout .addWidget (btn_yes )
                btn_layout .addWidget (btn_no )
                btn_layout .addStretch ()
                layout .addLayout (btn_layout )

                is_yes =(dialog .exec ()==QDialog .DialogCode .Accepted )

                if cb_never .isChecked ():
                    self .config [ask_key ]=False
                    self .config [auto_key ]=is_yes
                    save_config (self .config )

                if is_yes :
                    self .open_export_folder (target_open_dir )
            else :
                if self .config .get (auto_key ,False ):
                    self .open_export_folder (target_open_dir )
        else :
            was_declined =getattr (self ,"_declined_prompt",False )
            self ._declined_prompt =False
            is_cancelled =message in ("CANCELLED","OPERATION_CANCELLED","STOPPED",self .T ("log_action_cancelled"),self .T ("msg_aborted"))
            if hasattr (self ,"btn_action")and hasattr (self .btn_action ,"play_error_shake")and (was_declined or not is_cancelled ):
                self .btn_action .play_error_shake (self .T ("btn_error_oh"),self .T ("btn_start"))
            if hasattr (self ,"lbl_dl_mode"):
                if not is_cancelled :
                    self .lbl_dl_mode .setPixmap (self .get_svg_pixmap (CROSS_SVG ,18 ,18 ))
                    if hasattr (self ,"animate_widget_fade"):
                        self .animate_widget_fade (self .lbl_dl_mode ,160 )
                    self .symbol_reset_timer .start (10000 )
                else :
                    self .update_dl_mode_label ()

            if hasattr (self ,"progress_bar"):
                from .app_utils_dialogs import cancel_tween
                cancel_tween (self .progress_bar ,"progress")
                self ._progress_target =0
                self .progress_bar .setValue (0 )
            if hasattr (self ,"lbl_progress_pct"):
                self .lbl_progress_pct .setText ("0%")
            self ._last_rendered_pct =0

            if is_cancelled :
                return

            msg_incomplete =self .T ("err_incomplete_msg")

            if message =="INCOMPLETE_FIRMWARE"or message ==msg_incomplete :
                self .audio .play_result (self .current_console ,False )
                self .show_centered_msg (self .T ("err_incomplete_title"),msg_incomplete )

            elif message not in ("STOPPED","CANCELLED","OPERATION_CANCELLED",self .T ("msg_aborted"),self .T ("log_action_cancelled"),""):
                self .audio .play_result (self .current_console ,False )

                if self .current_console =="CAFE"and "OTP"in str (message ).upper ():
                    otp_key =self .config .get ("otp_key","").strip ()
                    if not getattr (self ,"_fallback_key_used",False )and RE_HEX32 .match (otp_key ):
                        self ._ignore_otp_file_once =True
                        self ._fallback_key_used =True
                        QTimer .singleShot (100 ,self .toggle_download )
                        return

                    self ._fallback_key_used =False
                    msg_box =QMessageBox (self )
                    msg_box .setWindowTitle (self .T ("msg_fail_title"))
                    msg_box .setText (self .T ("msg_aborted")+f"\n\n{self .T ('msg_tech_err')} {message }")
                    msg_box .addButton (self .T ("btn_ok"),QMessageBox .ButtonRole .AcceptRole )
                    btn_file =msg_box .addButton (self .T ("btn_cfg_otp_file"),QMessageBox .ButtonRole .ActionRole )
                    btn_key =msg_box .addButton (self .T ("btn_enter_new_key"),QMessageBox .ButtonRole .ActionRole )
                    msg_box .exec ()

                    if msg_box .clickedButton ()==btn_file :
                        self .open_config_top ()
                    elif msg_box .clickedButton ()==btn_key :
                        self ._force_key_prompt =True
                        QTimer .singleShot (100 ,self .toggle_download )
                else :
                    raw_msg =self .T ("msg_aborted")+f"\n\n{self .T ('msg_tech_err')} {message }"
                    self .show_centered_msg (self .T ("msg_fail_title"),raw_msg )



SUBPROCESS_FLAGS = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
EXE_NAME = "aria2c.exe" if sys.platform == "win32" else "aria2c"
MANAGED_DIR = os.path.join(str(APPDATA_DIR), "aria2")

RELEASES_PAGE = "https://github.com/aria2/aria2/releases/latest"
LATEST_API = "https://api.github.com/repos/aria2/aria2/releases/latest"
DOWNLOAD_PREFIX = "https://github.com/aria2/aria2/releases/download/"
TRUSTED_HOSTS = ("github.com", "githubusercontent.com")
KNOWN_ASSETS = {
    "win-64bit": ("1.37.0", "aria2-1.37.0-win-64bit-build1.zip", 2475379,
                  "67d015301eef0b612191212d564c5bb0a14b5b9c4796b76454276a4d28d9b288"),
    "win-32bit": ("1.37.0", "aria2-1.37.0-win-32bit-build1.zip", 2558495,
                  "35f6514cc5dd7e98a87b3c4c2d25a0754b9b063dbe59bc0f22d483464f61e5b6"),
}
MAX_ARCHIVE_SIZE = 64 * 1024 * 1024
MAX_BINARY_SIZE = 128 * 1024 * 1024
LINUX_PACKAGE_MANAGERS = (
    ("apt-get", "sudo apt-get install aria2"),
    ("dnf", "sudo dnf install aria2"),
    ("pacman", "sudo pacman -S aria2"),
    ("zypper", "sudo zypper install aria2"),
    ("apk", "sudo apk add aria2"),
)

_CPU_COUNT = os.cpu_count() or 4
MIN_FILE_SIZE = 4 * 1024 * 1024
MAX_PROCESSES = 4 if _CPU_COUNT <= 2 else (6 if _CPU_COUNT <= 4 else 8)
CONNECTIONS_PER_FILE = 4 if _CPU_COUNT <= 2 else (6 if _CPU_COUNT <= 4 else 8)
ARIA_DISK_CACHE = "8M" if _CPU_COUNT <= 2 else "16M"
MAX_FAILURES_IN_A_ROW = 3


class InstallError(Exception):
    def __init__(self, key, detail=""):
        super().__init__(key)
        self.key = key
        self.detail = detail


class InstallCancelled(Exception):
    pass


def find_aria2c(configured=""):
    if configured and os.path.isfile(configured):
        return configured
    managed = os.path.join(MANAGED_DIR, EXE_NAME)
    if os.path.isfile(managed):
        return managed
    found = shutil.which(EXE_NAME)
    if found:
        return os.path.abspath(found)
    candidates = [
        os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), EXE_NAME),
        os.path.join(str(APPDATA_DIR), EXE_NAME),
    ]
    if sys.platform == "win32":
        candidates += [
            r"C:\Program Files\aria2\aria2c.exe",
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links", EXE_NAME),
            os.path.join(os.environ.get("USERPROFILE", ""), "scoop", "shims", EXE_NAME),
            r"C:\ProgramData\chocolatey\bin\aria2c.exe",
        ]
    elif sys.platform == "darwin":
        candidates += ["/opt/homebrew/bin/aria2c", "/usr/local/bin/aria2c"]
    else:
        candidates += ["/usr/bin/aria2c", "/usr/local/bin/aria2c"]
    return next((path for path in candidates if os.path.isfile(path)), "")


def aria2c_version(path):
    if not path or not os.path.isfile(path):
        return ""
    try:
        if sys.platform != "win32" and not os.access(path, os.X_OK):
            os.chmod(path, os.stat(path).st_mode | 0o111)
        result = subprocess.run(
            [path, "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            errors="replace",
            timeout=15,
            **SUBPROCESS_FLAGS,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    match = re.match(r"aria2 version (\S+)", result.stdout or "")
    return match.group(1) if result.returncode == 0 and match else ""


def can_download():
    return sys.platform == "win32"


def install_command():
    if sys.platform == "darwin":
        return "brew install aria2"
    for program, command in LINUX_PACKAGE_MANAGERS:
        if shutil.which(program):
            return command
    return LINUX_PACKAGE_MANAGERS[0][1]


def windows_flavor():
    machine = (os.environ.get("PROCESSOR_ARCHITEW6432") or platform.machine() or "").upper()
    if machine in ("AMD64", "ARM64", "X86_64") or sys.maxsize > 2**32:
        return "win-64bit"
    return "win-32bit"


def _known_release(flavor):
    version, name, size, digest = KNOWN_ASSETS[flavor]
    return {
        "version": version,
        "name": name,
        "size": size,
        "sha256": digest,
        "url": f"{DOWNLOAD_PREFIX}release-{version}/{name}",
    }


def select_release():
    flavor = windows_flavor()
    try:
        response = requests.get(
            LATEST_API,
            headers={"User-Agent": "TriCoreDownloader", "Accept": "application/vnd.github+json"},
            timeout=(8, 15),
        )
        response.raise_for_status()
        assets = response.json()["assets"]
        pattern = re.compile(rf"aria2-(\d+(?:\.\d+)+)-{flavor}-build\d+\.zip")
        asset, match = next(
            (item, found)
            for item in assets
            if (found := pattern.fullmatch(str(item.get("name", ""))))
        )
        name = asset["name"]
        url = str(asset["browser_download_url"])
        size = int(asset["size"])
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError, StopIteration):
        return _known_release(flavor)

    digest = str(asset.get("digest") or "").lower()
    published = digest[7:] if re.fullmatch(r"sha256:[0-9a-f]{64}", digest) else ""
    known = _known_release(flavor)
    pinned = known["sha256"] if known["name"] == name else ""
    if pinned and published and pinned != published:
        raise InstallError("err_aria_hash")
    if not (pinned or published):
        raise InstallError("err_aria_no_hash", name)
    if not url.startswith(DOWNLOAD_PREFIX):
        raise InstallError("err_aria_download")
    return {"version": match.group(1), "name": name, "size": size, "sha256": pinned or published, "url": url}


def _trusted(url):
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == item or host.endswith("." + item) for item in TRUSTED_HOSTS)


def _download_archive(release, target, progress, cancelled):
    digest = hashlib.sha256()
    received = 0
    try:
        with requests.get(
            release["url"],
            headers={"User-Agent": "TriCoreDownloader", "Accept-Encoding": "identity"},
            stream=True,
            timeout=(8, 20),
        ) as response:
            response.raise_for_status()
            if not _trusted(response.url):
                raise InstallError("err_aria_download")
            with open(target, "wb") as handle:
                for chunk in response.iter_content(64 * 1024):
                    if cancelled():
                        raise InstallCancelled()
                    received += len(chunk)
                    if received > MAX_ARCHIVE_SIZE:
                        raise InstallError("err_aria_hash")
                    digest.update(chunk)
                    handle.write(chunk)
                    progress(received, release["size"])
    except requests.RequestException as error:
        raise InstallError("err_aria_download") from error
    if received != release["size"]:
        raise InstallError("err_aria_download")
    if digest.hexdigest() != release["sha256"]:
        raise InstallError("err_aria_hash")


def _extract_binary(archive, target):
    try:
        with zipfile.ZipFile(archive) as package:
            members = [item for item in package.infolist() if posixpath.basename(item.filename).lower() == "aria2c.exe"]
            if len(members) != 1 or members[0].file_size > MAX_BINARY_SIZE:
                raise InstallError("err_aria_invalid")
            with package.open(members[0]) as source, open(target, "wb") as handle:
                shutil.copyfileobj(source, handle)
    except zipfile.BadZipFile as error:
        raise InstallError("err_aria_invalid") from error


def install_aria2c(progress=lambda done, total: None, cancelled=lambda: False):
    release = select_release()
    try:
        os.makedirs(MANAGED_DIR, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=MANAGED_DIR, ignore_cleanup_errors=True) as work:
            archive = os.path.join(work, "aria2.zip")
            binary = os.path.join(work, "aria2c.exe")
            _download_archive(release, archive, progress, cancelled)
            _extract_binary(archive, binary)
            version = aria2c_version(binary)
            if not version:
                raise InstallError("err_aria_invalid")
            if cancelled():
                raise InstallCancelled()
            final = os.path.join(MANAGED_DIR, EXE_NAME)
            os.replace(binary, final)
    except OSError as error:
        raise InstallError("err_aria_invalid", str(error)) from error
    return final, version


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


class Aria2Downloader:
    def __init__(self, path, translate, log=None):
        self.path = path
        self._translate = translate
        self._log = log
        self._slots = threading.BoundedSemaphore(MAX_PROCESSES)
        self._lock = threading.Lock()
        self._failures = 0
        self.disabled = False

    def wants(self, size):
        return not self.disabled and bool(size) and size > MIN_FILE_SIZE

    def _command(self, url, partial, user_agent):
        return [
            self.path,
            "--no-conf",
            "--console-log-level=error",
            "--summary-interval=0",
            "--download-result=hide",
            "--file-allocation=none",
            f"--disk-cache={ARIA_DISK_CACHE}",
            "--reuse-uri=true",
            "--auto-file-renaming=false",
            "--allow-overwrite=true",
            "--check-certificate=false",
            "--max-tries=2",
            "--retry-wait=1",
            "--connect-timeout=8",
            "--timeout=20",
            "--min-split-size=1M",
            f"--split={CONNECTIONS_PER_FILE}",
            f"--max-connection-per-server={CONNECTIONS_PER_FILE}",
            f"--stop-with-process={os.getpid()}",
            f"--user-agent={user_agent}",
            f"--dir={os.path.dirname(os.path.abspath(partial))}",
            f"--out={os.path.basename(partial)}",
            url,
        ]

    def fetch(self, url, destination, partial, is_running, user_agent, size=None):
        destination, partial = str(destination), str(partial)
        control = partial + ".aria2"
        while not self._slots.acquire(timeout=0.1):
            if not is_running():
                return None
        process = None
        growth = None
        code = -1
        done = False
        try:
            if self.disabled:
                return False
            _remove(partial)
            _remove(control)
            if not is_running():
                return None
            process = subprocess.Popen(
                self._command(url, partial, user_agent),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **SUBPROCESS_FLAGS,
            )
            growth = net_security.GrowthCounter(lambda: os.path.getsize(partial))
            while process.poll() is None:
                if not is_running():
                    return None
                growth.poll()
                time.sleep(0.05)
            code = process.returncode
            if not is_running():
                return None
            if code == 0:
                actual = os.path.getsize(partial)
                if actual > 0 and (size is None or actual == size):
                    growth.settle(actual)
                    os.replace(partial, destination)
                    done = True
        except OSError as error:
            code = error.errno or -1
        finally:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait()
            if not done:
                if growth is not None:
                    growth.rollback()
                _remove(partial)
            _remove(control)
            self._slots.release()
        self._record(done, os.path.basename(destination), code)
        return done

    def _record(self, success, name, code):
        with self._lock:
            if success:
                self._failures = 0
                return
            self._failures += 1
            just_disabled = self._failures >= MAX_FAILURES_IN_A_ROW and not self.disabled
            if just_disabled:
                self.disabled = True
        if self._log:
            self._log(self._translate("log_aria_file_fail").format(name, code))
            if just_disabled:
                self._log(self._translate("log_aria_disabled"))


def create_downloader(config, translate, log, advanced_log=None):
    if not config.get("use_aria2c", False):
        return None
    path = find_aria2c(config.get("aria2c_path", ""))
    if not path:
        log(translate("log_aria_missing"))
        return None
    version = aria2c_version(path)
    if not version:
        log(translate("log_aria_unusable").format(path))
        return None
    if advanced_log:
        advanced_log(translate("log_aria_active").format(version, path))
    return Aria2Downloader(path, translate, advanced_log)



YLS8_URL = "https://yls8.mtheall.com/ninupdates/titlelist.php?sys={sys}&csv=1"
GITHUB_RAW_URL = (
    "https://raw.githubusercontent.com/JeremKOYTB/TriCoreDownloader/main/"
    "TriCoreDownloader/{folder}/{filename}"
)
USER_DB_DIRNAME = "title_db"
_EXPECTED_HEADER = "titleid,region"
_DEFAULT_TIMEOUT = 10
_RAM_TTL_SECONDS = 600

_io_lock = threading.Lock()
_ram_lock = threading.Lock()
_ram_cache: Dict[str, Tuple[float, str]] = {}

Fetcher = Callable[[str], object]


@dataclass(frozen=True)
class TitleDb:
    key: str
    folder: str
    filename: str
    aliases: Tuple[str, ...] = ()


TITLE_DBS: Dict[str, TitleDb] = {
    "wup": TitleDb("wup", "CAFE", "titlelist_wup_wiiu.csv", aliases=("titlelist.csv",)),
    "wupv": TitleDb("wupv", "CAFE", "titlelist_wupv_vwii.csv"),
    "ctr": TitleDb("ctr", "CTR", "titlelist_ctr.csv"),
    "ktr": TitleDb("ktr", "CTR", "titlelist_ktr.csv"),
}


def is_compiled() -> bool:
    return bool(getattr(sys, "frozen", False))


def _package_dir() -> Path:
    return Path(__file__).resolve().parent


def _unique(paths: List[Path]) -> List[Path]:
    seen, out = set(), []
    for p in paths:
        key = os.path.normcase(str(p))
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def _user_dir() -> Path:
    return Path(APPDATA_DIR) / USER_DB_DIRNAME


def local_search_dirs(db: TitleDb) -> List[Path]:
    dirs = [_package_dir() / db.folder]
    if is_compiled():
        mei = getattr(sys, "_MEIPASS", None)
        if mei:
            dirs.append(Path(mei) / "TriCoreDownloader" / db.folder)
        try:
            exe_dir = Path(sys.executable).resolve().parent
            dirs.append(exe_dir / "TriCoreDownloader" / db.folder)
            dirs.append(exe_dir / "_internal" / "TriCoreDownloader" / db.folder)
            dirs.append(exe_dir.parent / "Resources" / "TriCoreDownloader" / db.folder)
        except Exception:
            pass
    dirs.append(_user_dir())
    return _unique(dirs)


def persist_dirs(db: TitleDb) -> List[Path]:
    if is_compiled():
        return []
    return _unique([_package_dir() / db.folder, _user_dir()])


def _to_text(data) -> Optional[str]:
    if data is None:
        return None
    if isinstance(data, (bytes, bytearray, memoryview)):
        raw = bytes(data)
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return raw.decode("utf-8-sig", errors="replace")
    text = str(data)
    return text[1:] if text.startswith("\ufeff") else text


def is_valid_titlelist(text: Optional[str]) -> bool:
    if not text or not isinstance(text, str):
        return False
    lines = text.lstrip("\ufeff").splitlines()
    if len(lines) < 2:
        return False
    if not lines[0].replace(" ", "").lower().startswith(_EXPECTED_HEADER):
        return False
    return any(len(line.split(",")) >= 4 for line in lines[1:6])


def _normalize(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.replace("\r", "").strip().split("\n"))


def same_content(a: Optional[str], b: Optional[str]) -> bool:
    return bool(a) and bool(b) and _normalize(a) == _normalize(b)


def _default_fetch(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": "TriCoreDownloader"})
    with net_security.urlopen(request, timeout=_DEFAULT_TIMEOUT) as resp:
        return resp.read(16 * 1024 * 1024)


def _safe_fetch(fetcher: Optional[Fetcher], url: str) -> Optional[str]:
    try:
        return _to_text((fetcher or _default_fetch)(url))
    except Exception:
        return None


def _read_text_file(path: Path) -> Optional[str]:
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            return f.read()
    except Exception:
        return None


def _atomic_write(path: Path, text: str) -> bool:
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(tmp, path)
        return True
    except Exception:
        try:
            tmp.unlink()
        except Exception:
            pass
        return False


def _persist(db: TitleDb, text: str) -> Optional[Path]:
    with _io_lock:
        for directory in persist_dirs(db):
            target = directory / db.filename
            if _atomic_write(target, text):
                return target
    return None


def _ram_get(key: str) -> Optional[str]:
    with _ram_lock:
        item = _ram_cache.get(key)
    if item and (time.monotonic() - item[0]) < _RAM_TTL_SECONDS:
        return item[1]
    return None


def _ram_put(key: str, text: str) -> None:
    with _ram_lock:
        _ram_cache[key] = (time.monotonic(), text)


def _emit(log_cb, T_cb, key: str, *args) -> None:
    if not log_cb:
        return
    template = key
    if T_cb is not None:
        try:
            translated = T_cb(key)
            if translated:
                template = translated
        except Exception:
            pass
    try:
        log_cb(template.format(*args))
    except Exception:
        pass


def iter_local_csv(db: TitleDb) -> Iterator[Tuple[Path, str]]:
    seen_content: List[str] = []
    for directory in local_search_dirs(db):
        for name in (db.filename, *db.aliases):
            candidate = directory / name
            if not candidate.is_file():
                continue
            text = _read_text_file(candidate)
            if is_valid_titlelist(text) and not any(same_content(text, s) for s in seen_content):
                seen_content.append(text)
                yield candidate, text


def _fetch_github(db: TitleDb, fetcher: Optional[Fetcher]) -> Optional[str]:
    cached = _ram_get(db.key)
    if cached is not None:
        return cached
    for name in (db.filename, *db.aliases):
        url = GITHUB_RAW_URL.format(folder=db.folder, filename=name)
        text = _safe_fetch(fetcher, url)
        if is_valid_titlelist(text):
            _ram_put(db.key, text)
            return text
    return None


def iter_title_csv(
    key: str,
    fetcher: Optional[Fetcher] = None,
    log_cb: Optional[Callable[[str], None]] = None,
    T_cb: Optional[Callable[[str], str]] = None,
) -> Iterator[Tuple[str, str]]:
    db = TITLE_DBS[key.lower()]

    live = _safe_fetch(fetcher, YLS8_URL.format(sys=db.key))
    if is_valid_titlelist(live):
        yield "live", live
        return

    _emit(log_cb, T_cb, "log_db_server_down", db.key)

    locals_found = list(iter_local_csv(db))
    for path, text in locals_found:
        _emit(log_cb, T_cb, "log_db_using_local", path)
        yield "local", text

    gh_text = _fetch_github(db, fetcher)
    if gh_text is None or any(same_content(gh_text, t) for _, t in locals_found):
        return

    saved = _persist(db, gh_text)
    if not locals_found:
        _emit(log_cb, T_cb, "log_db_restored", db.filename)
    elif saved is not None:
        _emit(log_cb, T_cb, "log_db_github_saved", db.key, saved)
    else:
        _emit(log_cb, T_cb, "log_db_github_ram", db.key)
    yield "github", gh_text


def load_title_csv(
    key: str,
    fetcher: Optional[Fetcher] = None,
    log_cb: Optional[Callable[[str], None]] = None,
    T_cb: Optional[Callable[[str], str]] = None,
) -> Optional[Tuple[str, str]]:
    for item in iter_title_csv(key, fetcher=fetcher, log_cb=log_cb, T_cb=T_cb):
        return item
    return None


def ensure_local_csvs(
    fetcher: Optional[Fetcher] = None,
    log_cb: Optional[Callable[[str], None]] = None,
    T_cb: Optional[Callable[[str], str]] = None,
) -> Dict[str, str]:
    status: Dict[str, str] = {}
    for key, db in TITLE_DBS.items():
        if next(iter_local_csv(db), None) is not None:
            status[key] = "present"
            continue
        text = _fetch_github(db, fetcher)
        if text is None:
            status[key] = "missing"
            continue
        saved = _persist(db, text)
        if saved is not None:
            status[key] = "restored"
            _emit(log_cb, T_cb, "log_db_restored", saved)
        else:
            status[key] = "ram"
    return status
