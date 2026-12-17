import os
import sys
import re
import datetime
import subprocess
import json
import shlex
import shutil
import logging
import urllib.request
from PyQt6 .QtWidgets import (
QMessageBox ,QDialog ,
QVBoxLayout ,QHBoxLayout ,QPushButton ,QLabel ,QApplication ,QCheckBox ,QWidget
)
from PyQt6.QtCore import Qt, QTimer, QByteArray, QUrl, QPoint, QRect, QSize
from PyQt6.QtGui import QIcon, QPixmap, QDesktopServices

from .config import EULA_FILE, CONFIG_FILE, APPDATA_DIR, APP_VERSION, TESTED_PYTHON, save_config
from .custom_widgets import EulaDialog
from .app_utils_dialogs import crossfade, urlopen as urlopen_safe
from .logos import (
    NX_LOGO_SVG, CTR_LOGO_WHITE_SVG, CTR_LOGO_BLACK_SVG, CTR_LOGO_CLEAN_SVG,
    CAFE_LOGO_SVG, VOL_MUTE_SVG, VOL_LOW_SVG, VOL_HIGH_SVG,
    RESTART_SVG, TCD_MAIN_LOGO
)

_SVG_CACHE = {}
_VOL_CACHE = {}

if sys.platform.startswith("linux") and os.environ.get("APPIMAGE") and not os.environ.get("ORIGINAL_APPIMAGE"):
    os.environ["ORIGINAL_APPIMAGE"] = os.path.abspath(os.environ["APPIMAGE"])

def check_path_permissions (target_path ,check_writable =True ):
    try :
        p =os .path .abspath (target_path )
        while not os .path .exists (p ):
            parent =os .path .dirname (p )
            if parent ==p :
                break
            p =parent

        mode =os .R_OK |(os .W_OK if check_writable else 0 )
        return os .access (p ,mode )
    except Exception :
        return False

class UiInteractionsMixin :
    def _is_dark_theme (self ):
        theme_pref =self .config .get ("theme","auto")
        return theme_pref in ("dark","oled")or (theme_pref =="auto"and getattr (self ,"get_effective_is_dark",lambda :False )())

    def verify_application_version (self ):
        if getattr (self ,"_eula_active",False ):
            QTimer .singleShot (300 ,self .verify_application_version )
            return

        status =self .config .get ("_version_status")
        saved_version =self .config .get ("_old_version","0.0.0")

        if not status :
            if not getattr (sys ,"frozen",False ):
                QTimer .singleShot (600 ,self .check_python_environment )
            return

        if status =="downgrade":
            dialog =QDialog (self )
            dialog .setWindowModality (Qt .WindowModality .ApplicationModal )
            dialog .setWindowFlags (Qt .WindowType .Dialog |Qt .WindowType .CustomizeWindowHint |Qt .WindowType .WindowTitleHint )
            dialog .setWindowTitle (self .T ("msg_downgrade_title"))

            try :
                if hasattr (self ,"get_app_icon"):
                    dialog .setWindowIcon (self .get_app_icon ())
            except Exception :
                pass

            layout =QVBoxLayout (dialog )
            layout .setContentsMargins (32 ,28 ,32 ,24 )
            layout .setSpacing (24 )

            lbl =QLabel (self .T ("msg_downgrade_desc").format (app_version =APP_VERSION ,saved_version =saved_version ))
            lbl .setTextFormat (Qt .TextFormat .PlainText )
            lbl .setStyleSheet ("font-size: 10.5pt; line-height: 1.4;")
            lbl .setAlignment (Qt .AlignmentFlag .AlignCenter )
            layout .addWidget (lbl )

            btn_layout =QHBoxLayout ()
            btn_layout .addStretch ()
            btn_force =QPushButton (self .T ("btn_force_launch"))
            btn_reset =QPushButton (self .T ("btn_reset_config"))
            btn_exit =QPushButton (self .T ("btn_exit"))

            for b in (btn_force ,btn_reset ,btn_exit ):
                b .setCursor (Qt .CursorShape .PointingHandCursor )
                b .setStyleSheet ("padding: 6px 16px; font-weight: bold;")
                btn_layout .addWidget (b )
            btn_layout .addStretch ()
            layout .addLayout (btn_layout )
            layout .setSizeConstraint (QVBoxLayout .SizeConstraint .SetFixedSize )

            choice ={"action":"exit"}
            btn_force .clicked .connect (lambda :(choice .update ({"action":"launch"}),dialog .accept ()))
            btn_reset .clicked .connect (lambda :(choice .update ({"action":"reset"}),dialog .accept ()))
            btn_exit .clicked .connect (lambda :(choice .update ({"action":"exit"}),dialog .reject ()))

            dialog .exec ()

            if choice ["action"]=="exit":
                sys .exit (0 )
            elif choice ["action"]=="reset":
                try :
                    if os .path .exists (CONFIG_FILE )and os .access (CONFIG_FILE ,os .W_OK ):
                        os .remove (CONFIG_FILE )
                    if os .path .exists (EULA_FILE )and os .access (EULA_FILE ,os .W_OK ):
                        os .remove (EULA_FILE )
                except Exception :
                    pass
                self .execute_restart ()
            else :
                self .config .pop ("_version_status",None )
                self .config .pop ("_old_version",None )

        elif status =="upgrade":
            dialog =QDialog (self )
            dialog .setWindowModality (Qt .WindowModality .ApplicationModal )
            dialog .setWindowFlags (Qt .WindowType .Dialog |Qt .WindowType .CustomizeWindowHint |Qt .WindowType .WindowTitleHint )
            dialog .setWindowTitle (self .T ("msg_upgrade_title"))

            try :
                if hasattr (self ,"get_app_icon"):
                    dialog .setWindowIcon (self .get_app_icon ())
            except Exception :
                pass

            layout =QVBoxLayout (dialog )
            layout .setContentsMargins (32 ,28 ,32 ,24 )
            layout .setSpacing (24 )

            lbl =QLabel (self .T ("msg_upgrade_desc").format (app_version =APP_VERSION ,saved_version =saved_version ))
            lbl .setTextFormat (Qt .TextFormat .PlainText )
            lbl .setStyleSheet ("font-size: 10.5pt; line-height: 1.4;")
            lbl .setAlignment (Qt .AlignmentFlag .AlignCenter )
            layout .addWidget (lbl )

            btn_layout =QHBoxLayout ()
            btn_layout .addStretch ()
            btn_ok =QPushButton (self .T ("btn_great"))
            btn_ok .setCursor (Qt .CursorShape .PointingHandCursor )
            btn_ok .setStyleSheet ("padding: 6px 24px; font-weight: bold;")
            btn_ok .clicked .connect (dialog .accept )
            btn_layout .addWidget (btn_ok )
            btn_layout .addStretch ()
            layout .addLayout (btn_layout )
            layout .setSizeConstraint (QVBoxLayout .SizeConstraint .SetFixedSize )

            dialog .exec ()

            self .config .pop ("_version_status",None )
            self .config .pop ("_old_version",None )

        if not getattr (sys ,"frozen",False ):
            QTimer .singleShot (600 ,self .check_python_environment )

    def check_python_environment (self ):
        if getattr (sys ,"frozen",False )or getattr (self ,"_python_checked",False ):
            return
        self ._python_checked =True
        self ._python_dialog_open =True
        try :
            self ._check_python_environment_impl ()
        finally :
            self ._python_dialog_open =False

    def _check_python_environment_impl (self ):

        cur_ver =sys .version_info
        v_str =f"{cur_ver .major }.{cur_ver .minor }.{cur_ver .micro }"

        if cur_ver [:2 ]>TESTED_PYTHON :
            box =QMessageBox (self )
            if hasattr (self ,"get_app_icon"):
                box .setWindowIcon (self .get_app_icon ())
            box .setIcon (QMessageBox .Icon .Warning )
            box .setWindowTitle (self .T ("msg_py_version_title"))
            box .setText (self .T ("msg_py_untested").format (current_version =v_str ,tested_version ="%d.%d"%TESTED_PYTHON ))
            box .addButton (self .T ("btn_ok"),QMessageBox .ButtonRole .AcceptRole )
            box .exec ()
            return

        if cur_ver [:2 ]==TESTED_PYTHON :
            return
        if self .config .get ("ignore_python_upgrade_notice",False ):
            return

        dialog =QDialog (self )
        dialog .setWindowModality (Qt .WindowModality .ApplicationModal )
        dialog .setWindowFlags (Qt .WindowType .Dialog |Qt .WindowType .CustomizeWindowHint |Qt .WindowType .WindowTitleHint )
        dialog .setWindowTitle (self .T ("msg_py_version_title"))

        try :
            if hasattr (self ,"get_app_icon"):
                dialog .setWindowIcon (self .get_app_icon ())
        except Exception :
            pass

        layout =QVBoxLayout (dialog )
        layout .setContentsMargins (32 ,28 ,32 ,24 )
        layout .setSpacing (20 )

        lbl =QLabel (self .T ("msg_py_version_notice").format (current_version =v_str ))
        lbl .setTextFormat (Qt .TextFormat .PlainText )
        lbl .setWordWrap (True )
        lbl .setStyleSheet ("font-size: 10pt; line-height: 1.4;")
        layout .addWidget (lbl )

        chk_keep_old =QCheckBox (self .T ("chk_py_keep_old").format (version ="%d.%d"%cur_ver [:2 ]))
        chk_keep_old .setChecked (True )
        chk_keep_old .setCursor (Qt .CursorShape .PointingHandCursor )
        layout .addWidget (chk_keep_old )

        chk_dont_ask =QCheckBox (self .T ("chk_py_dont_ask"))
        chk_dont_ask .setCursor (Qt .CursorShape .PointingHandCursor )
        layout .addWidget (chk_dont_ask )

        lbl_uac =QLabel (self .T ("lbl_py_uac_notice"if sys .platform =="win32"else "lbl_py_admin_notice"))
        lbl_uac .setTextFormat (Qt .TextFormat .PlainText )
        lbl_uac .setWordWrap (True )
        lbl_uac .setStyleSheet ("font-size: 8.5pt; color: #888888; font-style: italic;")
        layout .addWidget (lbl_uac )

        btn_layout =QHBoxLayout ()
        btn_layout .addStretch ()

        btn_auto =QPushButton (self .T ("btn_py_update_auto"))
        btn_manual =QPushButton (self .T ("btn_py_update_manual"))
        btn_continue =QPushButton (self .T ("btn_py_continue"))

        for b in (btn_continue ,btn_manual ,btn_auto ):
            b .setCursor (Qt .CursorShape .PointingHandCursor )
            b .setStyleSheet ("padding: 6px 16px; font-weight: bold;")
            btn_layout .addWidget (b )

        btn_layout .addStretch ()
        layout .addLayout (btn_layout )
        layout .setSizeConstraint (QVBoxLayout .SizeConstraint .SetFixedSize )

        def _on_continue ():
            if chk_dont_ask .isChecked ():
                self .config ["ignore_python_upgrade_notice"]=True
                save_config (self .config )
            dialog .accept ()

        def _on_manual ():
            if chk_dont_ask .isChecked ():
                self .config ["ignore_python_upgrade_notice"]=True
                save_config (self .config )
            dialog .accept ()
            QDesktopServices .openUrl (QUrl (self ._resolve_latest_python_315_url ()))

        def _on_auto ():
            if chk_dont_ask .isChecked ():
                self .config ["ignore_python_upgrade_notice"]=True
                save_config (self .config )
            keep_old_version =chk_keep_old .isChecked ()
            dialog .accept ()
            self ._launch_auto_python_install (keep_old =keep_old_version )

        btn_continue .clicked .connect (_on_continue )
        btn_manual .clicked .connect (_on_manual )
        btn_auto .clicked .connect (_on_auto )

        def _bring_to_front ():
            dialog .raise_ ()
            dialog .activateWindow ()

        QTimer .singleShot (0 ,_bring_to_front )
        dialog .exec ()

    def _resolve_latest_python_315_url (self ):
        fallback ="https://www.python.org/downloads/"
        base ="https://www.python.org/ftp/python/"
        try :
            with urlopen_safe (base ,timeout =4 ,user_initiated =True )as resp :
                html =resp .read (262144 ).decode ("utf-8","ignore")
            versions =sorted (
            set (re .findall (r'href=["\']?(3\.15\.\d+)/',html )),
            key =lambda s :tuple (int (p )for p in s .split (".")),
            reverse =True ,
            )
            for v in versions :
                if sys .platform =="win32":
                    probe =f"{base }{v }/python-{v }-amd64.exe"
                elif sys .platform =="darwin":
                    probe =f"{base }{v }/python-{v }-macos11.pkg"
                else :
                    probe =f"{base }{v }/Python-{v }.tar.xz"
                try :
                    req =urllib .request .Request (probe ,method ="HEAD")
                    with urlopen_safe (req ,timeout =4 ,user_initiated =True )as head_resp :
                        if getattr (head_resp ,"status",200 )<400 :
                            return f"https://www.python.org/downloads/release/python-{v .replace ('.','')}/"
                except Exception :
                    continue
        except Exception :
            pass
        return fallback

    def _launch_auto_python_install (self ,keep_old =True ):
        try :
            base_dir =os .path .dirname (os .path .dirname (os .path .abspath (__file__ )))

            if not check_path_permissions (base_dir ,check_writable =True ):
                err_box =QMessageBox (self )
                if hasattr (self ,"get_app_icon"):
                    err_box .setWindowIcon (self .get_app_icon ())
                err_box .setIcon (QMessageBox .Icon .Critical )
                err_box .setWindowTitle (self .T ("msg_error_title"))
                err_box .setText (self .T ("err_permission_denied").format (base_dir ))
                err_box .addButton (self .T ("btn_ok"),QMessageBox .ButtonRole .AcceptRole )
                err_box .exec ()
                return

            save_config (self .config )

            script_args =[
            "--updatepython",str (os .getpid ()),base_dir ,
            "keep"if keep_old else "uninstall",
            "%d.%d"%sys .version_info [:2 ],
            ]
            if not self ._start_upgrade_script (base_dir ,script_args ):
                QDesktopServices .openUrl (QUrl (self ._resolve_latest_python_315_url ()))
                return

            self ._is_restarting =True
            if hasattr (self ,"audio"):
                self .audio .cleanup ()
            if hasattr (self ,"perform_security_cleanup"):
                self .perform_security_cleanup ()
            if hasattr (self ,"app_lock")and self .app_lock .isLocked ():
                self .app_lock .unlock ()

            self .hide ()
            QApplication .processEvents ()
            os ._exit (0 )
        except Exception :
            logging .getLogger ("TriCoreBoot").error ("Python upgrade could not be started",exc_info =True )
            QDesktopServices .openUrl (QUrl (self ._resolve_latest_python_315_url ()))

    def _start_upgrade_script (self ,base_dir ,script_args ):
        name ={"win32":"start.bat","darwin":"start.command"}.get (sys .platform ,"start.sh")
        script =os .path .join (base_dir ,name )
        if not os .path .exists (script ):
            return False

        if sys .platform =="win32":
            subprocess .Popen (
            ["cmd.exe","/c","start","",script ,*script_args ],
            cwd =base_dir ,
            creationflags =0x00000008 |0x00000200
            )
            return True

        os .chmod (script ,0o755 )

        if sys .platform =="darwin":
            command =shlex .join ([script ,*script_args ])
            quoted =command .replace ("\\","\\\\").replace ('"','\\"')
            result =subprocess .run (
            ["osascript",
            "-e",f'tell application "Terminal" to do script "{quoted }"',
            "-e",'tell application "Terminal" to activate'],
            stdout =subprocess .DEVNULL ,stderr =subprocess .DEVNULL ,timeout =120
            )
            return result .returncode ==0

        for term ,flag in (
        ("x-terminal-emulator","-e"),
        ("gnome-terminal","--"),
        ("konsole","-e"),
        ("xfce4-terminal","-x"),
        ("xterm","-e"),
        ):
            if shutil .which (term ):
                subprocess .Popen ([term ,flag ,script ,*script_args ],cwd =base_dir ,start_new_session =True )
                return True
        subprocess .Popen ([script ,*script_args ],cwd =base_dir ,start_new_session =True )
        return True

    def update_update_spinner (self ):
        if hasattr (self ,"lbl_update_spinner")and getattr (self ,"spinner_frames",None ):
            self .spinner_idx =(self .spinner_idx +1 )%len (self .spinner_frames )
            self .lbl_update_spinner .setText (self .spinner_frames [self .spinner_idx ])

    def on_unlimited_console_toggled (self ,checked ):
        if getattr (self ,"_is_loading_ui",False ):
            return
        self .config ["unlimited_console"]=bool (checked )
        if hasattr (self ,"console"):
            self .console .setMaximumBlockCount (0 if checked else 1000 )
        self .trigger_auto_save ()

    def get_svg_icon (self ,svg_bytes ):
        if not svg_bytes :
            svg_bytes =TCD_MAIN_LOGO

        is_dark =self ._is_dark_theme ()
        dpr_key =round (self ._current_dpr (),2 )if hasattr (self ,"_current_dpr")else 1.0
        cache_key =(svg_bytes ,is_dark ,dpr_key )
        if cache_key in _SVG_CACHE :
            return _SVG_CACHE [cache_key ]

        if hasattr (self ,"_get_cached_icon"):
            _ ,pm =self ._get_cached_icon (svg_bytes ,is_dark )
            if not pm .isNull ():
                _SVG_CACHE [cache_key ]=pm
                return pm

        color =b"#FFFFFF"if is_dark else b"#333333"
        colored_svg =svg_bytes .replace (b"currentColor",color )
        pixmap =QPixmap ()
        pixmap .loadFromData (QByteArray (colored_svg ),"SVG")
        _SVG_CACHE [cache_key ]=pixmap
        return pixmap

    def get_svg_pixmap (self ,svg_bytes ,w ,h =None ):
        if not svg_bytes :
            svg_bytes =TCD_MAIN_LOGO
        if h is None :
            h =w
        is_dark =self ._is_dark_theme ()
        dpr =self ._current_dpr ()if hasattr (self ,"_current_dpr")else 1.0
        cache_key =(svg_bytes ,is_dark ,int (w ),int (h ),round (dpr ,2 ))
        if cache_key in _VOL_CACHE :
            return _VOL_CACHE [cache_key ]
        color =b"#FFFFFF"if is_dark else b"#333333"
        colored_svg =svg_bytes .replace (b"currentColor",color )
        if hasattr (self ,"_render_svg_pixmap"):
            pm ,ok =self ._render_svg_pixmap (colored_svg ,int (w ),int (h ),exact_size =True )
            if ok and not pm .isNull ():
                _VOL_CACHE [cache_key ]=pm
                return pm
        pm =self .get_svg_icon (svg_bytes )
        pw =max (1 ,int (round (w *dpr )))
        ph =max (1 ,int (round (h *dpr )))
        scaled =pm .scaled (pw ,ph ,Qt .AspectRatioMode .KeepAspectRatio ,Qt .TransformationMode .SmoothTransformation )
        scaled .setDevicePixelRatio (dpr )
        _VOL_CACHE [cache_key ]=scaled
        return scaled

    def refresh_dynamic_icons (self ):
        if getattr (self ,"_light_console_switch",False ):
            return
        self ._update_combo_box_icons ()

        is_dark =self ._is_dark_theme ()

        if hasattr (self ,"get_app_icon"):
            self .setWindowIcon (self .get_app_icon ())

        if hasattr (self ,"volume_slider")and hasattr (self ,"lbl_vol_icon"):
            self ._update_vol_icon (self .volume_slider .value ())

        if hasattr (self ,"slider_welcome_vol")and hasattr (self ,"lbl_welcome_vol_icon"):
            val =self .slider_welcome_vol .value ()
            svg =VOL_MUTE_SVG if val ==0 else (VOL_LOW_SVG if val <50 else VOL_HIGH_SVG )
            self .lbl_welcome_vol_icon .setPixmap (self .get_svg_pixmap (svg ,20 ,20 ))

        if hasattr (self ,"btn_tab_restart"):
            self .btn_tab_restart .setIcon (QIcon (self .get_svg_icon (RESTART_SVG )))

        if hasattr (self ,"btn_welcome_ctr"):
            ctr_svg =CTR_LOGO_WHITE_SVG if is_dark else CTR_LOGO_BLACK_SVG
            self .btn_welcome_ctr .setIcon (QIcon (self .get_svg_icon (ctr_svg )))

    def _update_combo_box_icons (self ):
        if hasattr (self ,"console_selector"):
            is_dark =self ._is_dark_theme ()
            ctr_svg =CTR_LOGO_WHITE_SVG if is_dark else CTR_LOGO_CLEAN_SVG
            self .console_selector .blockSignals (True )
            if hasattr (self ,"_set_selector_item_icon"):
                self ._set_selector_item_icon (0 ,QIcon (self .get_svg_icon (NX_LOGO_SVG )))
                self ._set_selector_item_icon (1 ,QIcon (self .get_svg_icon (ctr_svg )))
                self ._set_selector_item_icon (2 ,QIcon (self .get_svg_icon (CAFE_LOGO_SVG )))
            elif hasattr (self .console_selector ,"setItemIcon"):
                self .console_selector .setItemIcon (0 ,QIcon (self .get_svg_icon (NX_LOGO_SVG )))
                self .console_selector .setItemIcon (1 ,QIcon (self .get_svg_icon (ctr_svg )))
                self .console_selector .setItemIcon (2 ,QIcon (self .get_svg_icon (CAFE_LOGO_SVG )))
            self .console_selector .blockSignals (False )

    def _update_vol_icon (self ,value =None ):
        if not hasattr (self ,"lbl_vol_icon"):
            return
        if value is None :
            value =self .volume_slider .value ()if hasattr (self ,"volume_slider")else int (self .config .get ("volume",50 ))
        svg =VOL_MUTE_SVG if value ==0 else (VOL_LOW_SVG if value <50 else VOL_HIGH_SVG )
        self .lbl_vol_icon .setPixmap (self .get_svg_pixmap (svg ,20 ,20 ))

    def on_volume_changed (self ,value ):
        if hasattr (self ,"audio"):
            self .audio .set_global_volume (value )
        self ._update_vol_icon (value )
        self .config ["volume"]=value

        if getattr (self ,"_is_loading_ui",False ):
            return

        if not hasattr (self ,"_vol_save_timer"):
            self ._vol_save_timer =QTimer (self )
            self ._vol_save_timer .setSingleShot (True )
            self ._vol_save_timer .timeout .connect (lambda :save_config (self .config ))

        self ._vol_save_timer .start (1500 )

    def _play_volume_test_sound (self ):
        if hasattr (self ,"audio")and hasattr (self .audio ,"play_test_sound"):
            if hasattr (self ,"volume_slider")and self .volume_slider .value ()>0 :
                self .audio .play_test_sound ()

    def finish_welcome_setup (self ,console_index ):
        if getattr (self ,"_is_finishing_welcome",False ):
            return
        self ._is_finishing_welcome =True

        console_names =("NX","CTR","CAFE")
        if not (0 <=console_index <len (console_names )):
            self ._is_finishing_welcome =False
            return
        chosen_console =console_names [console_index ]

        if hasattr (self ,"audio"):
            self .audio .stop_all ()
            self .audio .play_console_click (chosen_console )

        adv =self .chk_welcome_adv .isChecked ()if hasattr (self ,"chk_welcome_adv")else False
        logs =self .chk_welcome_logs .isChecked ()if hasattr (self ,"chk_welcome_logs")else False

        self .config ["advanced_mode"]=adv
        self .config ["advanced_logs"]=logs
        self .config ["first_launch"]=False
        self .config ["console_mode"]=chosen_console

        if hasattr (self ,"chk_adv_mode"):
            self .chk_adv_mode .blockSignals (True )
            self .chk_adv_mode .setChecked (adv )
            self .chk_adv_mode .blockSignals (False )
        if hasattr (self ,"chk_adv_logs"):
            self .chk_adv_logs .blockSignals (True )
            self .chk_adv_logs .setChecked (logs )
            self .chk_adv_logs .blockSignals (False )

        welcome_buttons =(
        getattr (self ,"btn_welcome_nx",None ),
        getattr (self ,"btn_welcome_ctr",None ),
        getattr (self ,"btn_welcome_cafe",None )
        )
        for btn in welcome_buttons :
            if btn is not None and hasattr (btn ,"_clear_hover_overlay"):
                btn ._clear_hover_overlay ()
        clicked_btn =welcome_buttons [console_index ]if 0 <=console_index <len (welcome_buttons )else None
        hero_card =None
        hero_start =None
        if clicked_btn is not None and clicked_btn .isVisible ():
            hero_start =clicked_btn .mapTo (self ,QPoint (0 ,0 ))
            hero_btn_sz =clicked_btn .size ()
            sel_ref =getattr (self ,"console_selector",None )
            init_w =sel_ref .width ()if (sel_ref is not None and sel_ref .width ()>0 )else max (200 ,hero_btn_sz .width ())
            init_h =sel_ref .height ()if (sel_ref is not None and sel_ref .height ()>0 )else 42
            hx =hero_start .x ()+(hero_btn_sz .width ()-init_w )//2
            hy =hero_start .y ()+(hero_btn_sz .height ()-init_h )//2
            hero_start =QPoint (hx ,hy )
            hero_card =QPushButton (self )
            hero_card .setAttribute (Qt .WidgetAttribute .WA_TransparentForMouseEvents )
            hero_card .setFocusPolicy (Qt .FocusPolicy .NoFocus )
            hero_card .setObjectName ("ConsoleSelector")
            if sel_ref is not None :
                hero_card .setFont (sel_ref .font ())
                hero_card .setIconSize (sel_ref .iconSize ())
            hero_card .setStyleSheet (
            "QPushButton#ConsoleSelector { background-color: transparent; border: none; }"
            )
            hero_card .setText (" "+self .T (f"console_{chosen_console .lower ()}"))
            hero_icon =clicked_btn .icon ()
            if hero_icon and not hero_icon .isNull ():
                hero_card .setIcon (hero_icon )
            hero_card .setGeometry (hx ,hy ,init_w ,init_h )
            hero_card .show ()
            hero_card .raise_ ()

        for btn in welcome_buttons :
            if btn :
                btn .setEnabled (False )

        theme_pref =self .config .get ("theme","auto")
        bg_color ="#F8F9FA"
        if theme_pref =="oled":
            bg_color ="#000000"
        elif theme_pref =="dark"or (theme_pref =="auto"and getattr (self ,"get_effective_is_dark",lambda :False )()):
            bg_color ="#3C3C44"

        central =self .centralWidget ()if hasattr (self ,"centralWidget")and self .centralWidget ()else self
        from .app_utils_dialogs import SolidFadeOverlay
        overlay =SolidFadeOverlay (central ,bg_color )
        overlay .setGeometry (central .rect ())
        overlay .raise_ ()
        overlay_opacity =overlay
        overlay_opacity .setOpacity (0.0 )
        overlay .show ()
        if hero_card is not None :
            hero_card .raise_ ()

        from .app_utils_dialogs import run_tween ,_ease_in_out_quad ,_ease_out_cubic

        def on_fade_in_complete ():
            self .current_console =chosen_console

            if hasattr (self ,"header_widget"):
                self .header_widget .setVisible (True )
            if hasattr (self ,"nav_wrapper"):
                self .nav_wrapper .setVisible (True )
            if hasattr (self ,"bottom_widget"):
                self .bottom_widget .setVisible (True )

            if hasattr (self ,"console_selector"):
                self .console_selector .blockSignals (True )
                self .console_selector .setCurrentIndex (console_index )
                self .console_selector .blockSignals (False )

            if hasattr (self ,"sync_nav_buttons"):
                self .sync_nav_buttons (0 )

            if hasattr (self ,"input_output"):
                self .input_output .blockSignals (True )
                new_out =self .config .get (f"output_dir_{chosen_console .lower ()}","")
                self .input_output .setText (new_out )
                self .config ["output_dir"]=new_out
                self .input_output .blockSignals (False )

            save_config (self .config )

            self .tabs .setCurrentIndex (0 )
            if hasattr (self ,"clear_console_output"):
                self .clear_console_output ()

            if hasattr (self ,"apply_visual_settings"):
                self .apply_visual_settings ()
            if hasattr (self ,"apply_console_theme_colors"):
                self .apply_console_theme_colors ()
            if hasattr (self ,"refresh_dynamic_icons"):
                self .refresh_dynamic_icons ()
            if hasattr (self ,"retranslate_ui"):
                self .retranslate_ui ()
            if hasattr (self ,"update_dynamic_ui"):
                self .update_dynamic_ui ()
            if hasattr (self ,"update_manual_input_context"):
                self .update_manual_input_context ()
            if hasattr (self ,"_update_settings_ui"):
                self ._update_settings_ui ()
            if hasattr (self ,"_update_cafe_adv_ui"):
                self ._update_cafe_adv_ui ()

            if hasattr (self ,"audio"):
                self .audio .play_boot (chosen_console )

            if hero_card is not None and hasattr (self ,"console_selector"):
                if self .layout ()is not None :
                    self .layout ().activate ()
                if hasattr (self ,"header_widget")and self .header_widget .layout ()is not None :
                    self .header_widget .layout ().activate ()
                sel =self .console_selector
                final_sel_text =sel .text ()
                final_sel_icon =sel .icon ()
                sel .setText ("")
                sel .setIcon (QIcon ())
                end_pt =sel .mapTo (self ,QPoint (0 ,0 ))
                end_sz =sel .size ()
                hero_card .setFont (sel .font ())
                hero_card .setIconSize (sel .iconSize ())
                hero_card .setStyleSheet (
                f"{sel .styleSheet ()}\nQPushButton#ConsoleSelector {{ background-color: transparent; border-color: transparent; }}"
                )
                if final_sel_icon and not final_sel_icon .isNull ():
                    hero_card .setIcon (final_sel_icon )
                hero_card .setText (final_sel_text )
                hero_card .setFixedSize (end_sz )
                sx ,sy =hero_card .x (),hero_card .y ()
                dx ,dy =end_pt .x ()-sx ,end_pt .y ()-sy
                from PyQt6 .QtGui import QRegion
                from .custom_widgets import _FlightOverlay
                hero_card .ensurePolished ()
                dpr =hero_card .devicePixelRatioF ()
                pix =QPixmap (int (round (end_sz .width ()*dpr )),int (round (end_sz .height ()*dpr )))
                pix .setDevicePixelRatio (dpr )
                pix .fill (Qt .GlobalColor .transparent )
                hero_card .render (pix ,QPoint (),QRegion (),QWidget .RenderFlag .DrawChildren )
                flight =_FlightOverlay (self ,pix ,QPoint (sx ,sy ),end_pt ,end_sz )
                flight .show ()
                flight .raise_ ()
                hero_card .hide ()
                hero_card .deleteLater ()

                def _step_hero (v ):
                    flight .set_position (QPoint (int (round (sx +dx *v )),int (round (sy +dy *v ))))

                def _done_hero ():
                    sel .setText (final_sel_text )
                    sel .setIcon (final_sel_icon )
                    flight .hide ()
                    flight .deleteLater ()

                run_tween (
                self ,
                "welcome_hero",
                320 ,
                _ease_out_cubic ,
                _step_hero ,
                on_done =_done_hero ,
                widget =self ,
                respect_low_cap =False ,
                )
            elif hero_card is not None :
                hero_card .hide ()
                hero_card .deleteLater ()

            def on_fade_out_complete ():
                overlay .deleteLater ()
                self ._is_finishing_welcome =False

                for btn in welcome_buttons :
                    if btn :
                        btn .setEnabled (True )

                if hasattr (self ,"console_selector"):
                    self .console_selector .setEnabled (True )
                if hasattr (self ,"btn_tab_dl"):
                    self .btn_tab_dl .setEnabled (True )
                if hasattr (self ,"btn_tab_cfg"):
                    self .btn_tab_cfg .setEnabled (True )
                if hasattr (self ,"btn_tab_credits"):
                    self .btn_tab_credits .setEnabled (True )
                if not getattr (sys ,"frozen",False ):
                    QTimer .singleShot (600 ,self .check_python_environment )
                from .app_utils_dialogs import refresh_cursor_at_mouse
                QTimer .singleShot (0 ,refresh_cursor_at_mouse )

            run_tween (
            overlay ,
            "welcome_out",
            220 ,
            _ease_out_cubic ,
            lambda v :overlay_opacity .setOpacity (max (0.0 ,1.0 -v )),
            on_done =on_fade_out_complete ,
            widget =central ,
            )

        run_tween (
        overlay ,
        "welcome_in",
        190 ,
        _ease_in_out_quad ,
        lambda v :overlay_opacity .setOpacity (max (0.0 ,min (1.0 ,v ))),
        on_done =on_fade_in_complete ,
        widget =central ,
        )

    def _format_transfer_size (self ,count ):
        for key ,step in (("unit_gb",1024 **3 ),("unit_mb",1024 **2 ),("unit_kb",1024 )):
            if count >=step :
                value =count /step
                break
        else :
            key ,value ="unit_b",float (count )
        text =f"{value :.0f}"if value >=100 or key =="unit_b"else f"{value :.1f}"
        return text .replace (".",self .T ("dec_sep"))+" "+self .T (key )

    def _format_transfer_eta (self ,seconds ):
        seconds =max (1 ,int (seconds +0.5 ))
        if seconds <60 :
            return self .T ("eta_s").format (seconds )
        minutes =-(-seconds //60 )
        if minutes <60 :
            return self .T ("eta_min").format (minutes )
        return self .T ("eta_h").format (minutes //60 ,minutes %60 )

    def _show_extract_stats (self ,label ,snapshot ,now ):
        done ,total ,started =snapshot
        if total <=0 :
            self ._set_stats_shown (False )
            return
        done =min (done ,total )
        sizes =(self ._format_transfer_size (done ),self ._format_transfer_size (total ))
        elapsed =now -started if started else 0.0
        if done >0 and elapsed >=1.0 :
            text =self .T ("stat_extract").format (*sizes ,self ._format_transfer_eta ((total -done )*elapsed /done ))
        else :
            text =self .T ("stat_extract_no_eta").format (*sizes )
        if label .text ()!=text :
            label .setText (text )
        self ._set_stats_shown (True )

    def _set_stats_shown (self ,shown ):
        swap =getattr (self ,"stats_swap",None )
        if swap is not None :
            swap .set_stats_shown (shown )

    def _refresh_transfer_stats (self ):
        label =getattr (self ,"lbl_transfer_stats",None )
        if label is None :
            return
        spinner =getattr (self ,"spinner_timer",None )
        if spinner is None or not spinner .isActive ():
            self ._set_stats_shown (False )
            self ._stats_samples =[]
            return
        from .app_utils_dialogs import transfer_snapshot ,extract_snapshot ,transfer_phase
        import time as _time
        now =_time .monotonic ()
        phase =transfer_phase ()
        if phase =="extract":
            self ._show_extract_stats (label ,extract_snapshot (),now )
            return
        if phase in ("verify","busy"):
            text =self .T ("stat_verify"if phase =="verify"else "stat_busy")
            if label .text ()!=text :
                label .setText (text )
            self ._set_stats_shown (True )
            self ._stats_samples =[]
            return
        if phase !="download":
            self ._set_stats_shown (False )
            self ._stats_samples =[]
            return
        done ,total =transfer_snapshot ()
        samples =self ._stats_samples
        if samples and done <samples [-1 ][1 ]:
            samples .clear ()
        samples .append ((now ,done ))
        while len (samples )>2 and now -samples [0 ][0 ]>6.0 :
            samples .pop (0 )
        span =samples [-1 ][0 ]-samples [0 ][0 ]
        speed =(samples [-1 ][1 ]-samples [0 ][1 ])/span if span >0 else 0.0
        shown_done =done
        speed_txt =self ._format_transfer_size (int (speed ))
        if total >0 and done <total :
            sizes =(speed_txt ,self ._format_transfer_size (shown_done ),self ._format_transfer_size (total ))
            if speed <1024 :
                text =self .T ("stat_line_no_eta").format (*sizes )
            else :
                text =self .T ("stat_line").format (*sizes ,self ._format_transfer_eta ((total -shown_done )/speed ))
        else :
            text =self .T ("stat_line_no_total").format (speed_txt ,self ._format_transfer_size (shown_done ))
        if label .text ()!=text :
            label .setText (text )
        self ._set_stats_shown (True )

    def _step_spinner (self ):
        if hasattr (self ,"lbl_dl_mode")and getattr (self ,"spinner_frames",None ):
            frame =self .spinner_frames [self .spinner_idx %len (self .spinner_frames )]
            self .lbl_dl_mode .setText (f" {frame } ")
            self .spinner_idx +=1

    def on_cafe_options_changed (self ):
        if getattr (self ,"_is_loading_ui",False ):
            return
        if hasattr (self ,"radio_mlc"):
            if self .radio_mlc .isChecked ():
                parts =["MLC"]
            elif self .radio_slc .isChecked ():
                parts =["SLC"]
            elif hasattr (self ,"radio_vwii")and self .radio_vwii .isChecked ():
                parts =["vWii"]
            else :
                parts =["MLC","SLC","vWii"]

            if hasattr (self ,"radio_usa")and self .radio_usa .isChecked ():
                reg ="USA"
            elif hasattr (self ,"radio_jpn")and self .radio_jpn .isChecked ():
                reg ="JPN"
            else :
                reg ="EUR"

            self .config ["cafe_partitions"]=parts
            self .config ["cafe_region"]=reg
            self .trigger_auto_save ()

    def on_ctr_options_changed (self ):
        if getattr (self ,"_is_loading_ui",False ):
            return
        if hasattr (self ,"radio_ctr_usa")and self .radio_ctr_usa .isChecked ():
            reg ="USA"
        elif hasattr (self ,"radio_ctr_jpn")and self .radio_ctr_jpn .isChecked ():
            reg ="JPN"
        elif hasattr (self ,"radio_ctr_aus")and self .radio_ctr_aus .isChecked ():
            reg ="AUS"
        elif hasattr (self ,"radio_ctr_kor")and self .radio_ctr_kor .isChecked ():
            reg ="KOR"
        elif hasattr (self ,"radio_ctr_chn")and self .radio_ctr_chn .isChecked ():
            reg ="CHN"
        elif hasattr (self ,"radio_ctr_twn")and self .radio_ctr_twn .isChecked ():
            reg ="TWN"
        else :
            reg ="EUR"

        model ="NEW"if (hasattr (self ,"radio_new_3ds")and self .radio_new_3ds .isChecked ())else "OLD"

        self .config ["ctr_region"]=reg
        self .config ["ctr_model"]=model
        self .trigger_auto_save ()

    def _handle_nsp_toggle (self ,checked ):
        if checked :
            title =self .T ("nsp_warning_title")
            msg =self .T ("nsp_warning_msg")

            msg_box =QMessageBox (self )
            msg_box .setWindowTitle (title )
            msg_box .setText (msg )
            msg_box .setIcon (QMessageBox .Icon .Warning )

            msg_box .addButton (self .T ("btn_yes"),QMessageBox .ButtonRole .YesRole )
            btn_no =msg_box .addButton (self .T ("btn_no"),QMessageBox .ButtonRole .NoRole )
            msg_box .setDefaultButton (btn_no )

            if hasattr (self ,"get_app_icon"):
                msg_box .setWindowIcon (self .get_app_icon ())

            msg_box .exec ()

            if msg_box .clickedButton ()==btn_no :
                if hasattr (self ,"chk_build_nsp"):
                    self .chk_build_nsp .blockSignals (True )
                    self .chk_build_nsp .setChecked (False )
                    self .chk_build_nsp .blockSignals (False )
                if hasattr (self ,"config"):
                    self .config ["build_nsp"]=False
                return

        if hasattr (self ,"config"):
            self .config ["build_nsp"]=bool (checked )
        self .trigger_auto_save ()

    def update_dynamic_ui (self ,*args ):
        mode =getattr (self ,"current_console","NX")
        is_nx =(mode =="NX")
        is_ctr =(mode =="CTR")
        is_cafe =(mode =="CAFE")
        is_welcome =(mode =="WELCOME")
        is_adv =self .chk_adv_mode .isChecked ()if hasattr (self ,"chk_adv_mode")else bool (self .config .get ("advanced_mode",False ))

        if hasattr (self ,"header_widget"):
            self .header_widget .setVisible (not is_welcome )
        if hasattr (self ,"nav_wrapper"):
            self .nav_wrapper .setVisible (not is_welcome )
        if hasattr (self ,"btn_tab_credits"):
            self .btn_tab_credits .setVisible (not is_welcome )
        if hasattr (self ,"volume_slider")and self .volume_slider .parentWidget ():
            self .volume_slider .parentWidget ().setVisible (not is_welcome )

        if hasattr (self ,"chk_unlimited_console"):
            self .chk_unlimited_console .setVisible (is_adv and not is_welcome )

        if hasattr (self ,"radio_latest")and hasattr (self ,"radio_manual"):
            if is_cafe or is_ctr or is_nx :
                self .radio_latest .setVisible (True )
                self .radio_manual .setVisible (is_adv )
                if not is_adv and self .radio_manual .isChecked ():
                    self .radio_latest .setChecked (True )
            else :
                self .radio_latest .setVisible (False )
                self .radio_manual .setVisible (False )

            is_manual =self .radio_manual .isChecked ()and is_adv

            if hasattr (self ,"manual_input_container"):
                self .manual_input_container .setVisible ((is_nx or is_cafe or is_ctr )and is_manual )
            if hasattr (self ,"input_manual"):
                self .input_manual .setVisible ((is_nx or is_cafe or is_ctr )and is_manual )
            if hasattr (self ,"lbl_manual_hint"):
                self .lbl_manual_hint .setVisible ((is_nx or is_cafe or is_ctr )and is_manual )
            if hasattr (self ,"lbl_datfile_link"):
                self .lbl_datfile_link .setVisible ((is_nx or is_cafe or is_ctr )and is_manual )

        if hasattr (self ,"radio_list"):
            show_list =bool ((is_nx or is_cafe )and is_adv )
            self .radio_list .setVisible (show_list )
            if not show_list :
                if hasattr (self ,"list_input_container"):
                    self .list_input_container .setVisible (False )
                if self .radio_list .isChecked ():
                    self .radio_latest .setChecked (True )
            else :
                if hasattr (self ,"list_input_container"):
                    self .list_input_container .setVisible (self .radio_list .isChecked ())
            if hasattr (self ,"combo_nx_fw"):
                self .combo_nx_fw .setVisible (is_nx )
            if hasattr (self ,"combo_cafe_fw"):
                self .combo_cafe_fw .setVisible (is_cafe )
                if is_cafe and hasattr (self ,"populate_cafe_firmware_list"):
                    self .populate_cafe_firmware_list ()

        if hasattr (self ,"page_target_cafe"):
            self .page_target_cafe .setVisible (is_cafe )
            is_cafe_manual =(is_cafe and hasattr (self ,"radio_manual")and self .radio_manual .isChecked ()and is_adv )

            if hasattr (self ,"lbl_manual_hint_cafe"):
                self .lbl_manual_hint_cafe .setVisible (False )
            is_cafe_list =(is_cafe and hasattr (self ,"radio_list")and self .radio_list .isChecked ()and is_adv )
            show_cafe_warn =is_cafe_manual or is_cafe_list
            if hasattr (self ,"frame_warn_cafe"):
                was_warn_vis =self .frame_warn_cafe .isVisible ()
                self .frame_warn_cafe .setVisible (show_cafe_warn )
                if show_cafe_warn and not was_warn_vis and hasattr (self ,"animate_widget_fade"):
                    self .animate_widget_fade (self .frame_warn_cafe )

            show_reg =is_cafe and not is_cafe_manual
            if hasattr (self ,"cafe_reg_container"):
                was_reg_vis =self .cafe_reg_container .isVisible ()
                self .cafe_reg_container .setVisible (show_reg )
                if show_reg and not was_reg_vis and hasattr (self ,"animate_widget_fade"):
                    self .animate_widget_fade (self .cafe_reg_container )

        if hasattr (self ,"page_target_ctr"):
            self .page_target_ctr .setVisible (is_ctr )
            if hasattr (self ,"ctr_reg_container"):
                self .ctr_reg_container .setVisible (is_ctr )
            show_other_ctr =bool (
            is_adv and (
            self .chk_ctr_other_regions .isChecked ()
            if hasattr (self ,"chk_ctr_other_regions")
            else self .config .get ("ctr_show_other_regions",False )
            )
            )
            extra_ctr_radios =[
            getattr (self ,attr ,None )
            for attr in ("radio_ctr_aus","radio_ctr_kor","radio_ctr_chn","radio_ctr_twn")
            ]
            for r_btn in extra_ctr_radios :
                if r_btn is not None :
                    r_btn .setVisible (show_other_ctr )
            if not show_other_ctr and any (r_btn is not None and r_btn .isChecked ()for r_btn in extra_ctr_radios ):
                if hasattr (self ,"radio_ctr_eur"):
                    self .radio_ctr_eur .setChecked (True )

        for setting in ("hactool","keys","prodinfo"):
            if hasattr (self ,"labels_config")and setting in self .labels_config :
                self .labels_config [setting ].setVisible (is_nx )
            if hasattr (self ,f"input_{setting }"):
                getattr (self ,f"input_{setting }").setVisible (is_nx )
            if hasattr (self ,f"btn_browse_{setting }"):
                getattr (self ,f"btn_browse_{setting }").setVisible (is_nx )

        if hasattr (self ,"btn_auto_hactool"):
            self .btn_auto_hactool .setVisible (is_nx )

        if hasattr (self ,"lbl_otp"):
            self .lbl_otp .setVisible (is_cafe )
        if hasattr (self ,"input_otp"):
            self .input_otp .setVisible (is_cafe )
        if hasattr (self ,"btn_browse_otp"):
            self .btn_browse_otp .setVisible (is_cafe )

        if hasattr (self ,"lbl_boot9"):
            self .lbl_boot9 .setVisible (is_ctr )
        if hasattr (self ,"input_boot9"):
            self .input_boot9 .setVisible (is_ctr )
        if hasattr (self ,"btn_browse_boot9"):
            self .btn_browse_boot9 .setVisible (is_ctr )

        if hasattr (self ,"btn_update"):
            self .btn_update .setText (self .T ("btn_update"))

        self .refresh_dynamic_icons ()

        if hasattr (self ,"chk_build_nsp"):
            show_nsp =bool (is_adv and is_nx )
            was_nsp =self .chk_build_nsp .isVisible ()
            self .chk_build_nsp .setVisible (show_nsp )
            if show_nsp and not was_nsp and hasattr (self ,"animate_widget_fade"):
                self .animate_widget_fade (self .chk_build_nsp ,150 )

            if not is_adv :
                self .chk_build_nsp .blockSignals (True )
                self .chk_build_nsp .setChecked (False )
                self .chk_build_nsp .blockSignals (False )
                if hasattr (self ,"config"):
                    self .config ["build_nsp"]=False

        if hasattr (self ,"cont_nx_extract")and hasattr (self ,"chk_nx_extract"):
            show_nx_ext =bool (is_adv and is_nx )
            was_nx_ext =self .cont_nx_extract .isVisible ()
            self .cont_nx_extract .setVisible (show_nx_ext )
            if show_nx_ext and not was_nx_ext and hasattr (self ,"animate_widget_fade"):
                self .animate_widget_fade (self .cont_nx_extract ,150 )

            if not is_adv :
                self .chk_nx_extract .blockSignals (True )
                self .chk_nx_extract .setChecked (False )
                self .chk_nx_extract .blockSignals (False )
                if hasattr (self ,"config"):
                    self .config ["nx_extract"]=False

        if hasattr (self ,"cont_ctr_decrypt")and hasattr (self ,"chk_ctr_decrypt"):
            show_ctr_dec =bool (is_adv and is_ctr )
            was_ctr_dec =self .cont_ctr_decrypt .isVisible ()
            self .cont_ctr_decrypt .setVisible (show_ctr_dec )
            if show_ctr_dec and not was_ctr_dec and hasattr (self ,"animate_widget_fade"):
                self .animate_widget_fade (self .cont_ctr_decrypt ,150 )
            if not is_adv :
                self .chk_ctr_decrypt .blockSignals (True )
                self .chk_ctr_decrypt .setChecked (False )
                self .chk_ctr_decrypt .blockSignals (False )
                if hasattr (self ,"config"):
                    self .config ["decrypt_cia"]=False

        if hasattr (self ,"cont_ctr_extract")and hasattr (self ,"chk_ctr_extract"):
            show_ctr_ext =bool (is_adv and is_ctr )
            was_ctr_ext =self .cont_ctr_extract .isVisible ()
            self .cont_ctr_extract .setVisible (show_ctr_ext )
            if show_ctr_ext and not was_ctr_ext and hasattr (self ,"animate_widget_fade"):
                self .animate_widget_fade (self .cont_ctr_extract ,150 )
            if not is_adv :
                self .chk_ctr_extract .blockSignals (True )
                self .chk_ctr_extract .setChecked (False )
                self .chk_ctr_extract .blockSignals (False )
                if hasattr (self ,"config"):
                    self .config ["extract_ctr"]=False

    def set_ui_locked (self ,locked ):
        self .btn_tab_cfg .setEnabled (not locked )
        self .btn_tab_credits .setEnabled (not locked )
        self .btn_tab_restart .setEnabled (not locked )
        self .console_selector .setEnabled (not locked )

        for attr in (
        "radio_latest","radio_list","radio_manual","input_manual",
        "combo_nx_fw","combo_cafe_fw","chk_build_nsp","cont_nx_extract","chk_nx_extract","page_target_cafe","page_target_ctr",
        "btn_clear_console","chk_unlimited_console","btn_update"
        ):
            if hasattr (self ,attr ):
                getattr (self ,attr ).setEnabled (not locked )
        from .app_utils_dialogs import refresh_cursor_at_mouse
        QTimer .singleShot (0 ,refresh_cursor_at_mouse )

    def clear_console_output (self ,*args ):
        if getattr (self ,"worker",None )is not None and self .worker .isRunning ():
            return

        if hasattr (self ,"_clear_pending_logs"):
            self ._clear_pending_logs ()
        if hasattr (self ,"console"):
            self .console .clear ()
        if hasattr (self ,"progress_bar"):
            from .app_utils_dialogs import cancel_tween
            cancel_tween (self .progress_bar ,"progress")
            self ._progress_target =0
            self .progress_bar .setValue (0 )
        if hasattr (self ,"lbl_progress_pct"):
            self .lbl_progress_pct .setText ("0%")
        if hasattr (self ,"_last_rendered_pct"):
            self ._last_rendered_pct =0
        if hasattr (self ,"spinner_timer"):
            self .spinner_timer .stop ()
        if hasattr (self ,"symbol_reset_timer"):
            self .symbol_reset_timer .stop ()
        if hasattr (self ,"update_dl_mode_label"):
            self .update_dl_mode_label ()

    def switch_tab_animated (self ,index ):
        if self .tabs .currentIndex ()==index :
            return

        if getattr (self ,"_settings_dirty",False ):
            if hasattr (self ,"trigger_auto_save"):
                self .trigger_auto_save ()
            else :
                save_config (self .config )
            self ._settings_dirty =False

        def show_tab():
            if index == 1:
                if hasattr(self, "_update_settings_ui"):
                    self._update_settings_ui()
                if hasattr(self, "_update_cafe_adv_ui"):
                    self._update_cafe_adv_ui()
            self.tabs.setCurrentIndex(index)
            if self.config.get("rainbow_mode", False) and hasattr(self, "tick_rainbow"):
                self.tick_rainbow(force=True)
            if index == 0:
                if hasattr(self, "update_dl_mode_label"):
                    self.update_dl_mode_label()
                if hasattr(self, "check_aria2c_missing"):
                    QTimer.singleShot(250, self.check_aria2c_missing)

        self .sync_nav_buttons (index )
        crossfade (self .tabs ,show_tab )

    def sync_nav_buttons (self ,index ):
        buttons =(self .btn_tab_dl ,self .btn_tab_cfg ,self .btn_tab_credits )
        if 0 <=index <len (buttons )and hasattr (self ,"btn_tab_dl"):
            buttons [index ].setChecked (True )
        if hasattr (self ,"_animate_nav_indicator"):
            self ._animate_nav_indicator (index )

    def prompt_restart (self ,*args ):
        if getattr (self ,"worker",None )is not None and self .worker .isRunning ():
            msg_box =QMessageBox (self )
            msg_box .setWindowTitle (self .T ("restart_blocked_title"))
            msg_box .setText (self .T ("restart_blocked_msg"))
            msg_box .exec ()
            return

        msg_box =QMessageBox (self )
        msg_box .setWindowTitle (self .T ("restart_title"))
        msg_box .setText (self .T ("restart_msg"))

        btn_yes =msg_box .addButton (self .T ("btn_yes"),QMessageBox .ButtonRole .YesRole )
        btn_no =msg_box .addButton (self .T ("btn_no"),QMessageBox .ButtonRole .NoRole )
        msg_box .setDefaultButton (btn_no )
        msg_box .exec ()

        if msg_box .clickedButton ()==btn_yes :
            self .execute_restart ()

    def execute_restart (self ,*args ):
        self ._spawn_new_instance_and_quit (save_before_exit =True )

    def show_corruption_warning (self ,*args ):
        msg_box =QMessageBox (self )
        msg_box .setWindowTitle (self .T ("msg_corrupted_title"))
        msg_box .setText (self .T ("msg_corrupted_desc"))
        msg_box .addButton (self .T ("btn_ok"),QMessageBox .ButtonRole .AcceptRole )
        msg_box .exec ()

    def show_easter_egg (self ,*args ):
        msg_box =QMessageBox (self )
        msg_box .setWindowTitle (self .T ("msg_easter_egg_title"))
        msg_box .setText (self .T ("msg_easter_egg_desc"))
        msg_box .addButton (self .T ("btn_ok"),QMessageBox .ButtonRole .AcceptRole )
        msg_box .exec ()

    def show_eula_if_needed (self ,*args ):
        show_full_eula ,dont_show_again =True ,False
        if os .path .exists (EULA_FILE ):
            try :
                with open (EULA_FILE ,"r",encoding ="utf-8")as f :
                    data =json .load (f )
                    if data .get ("accepted")is True :
                        show_full_eula =False
                    if data .get ("dont_show_again")is True :
                        dont_show_again =True
            except Exception :
                pass

        if dont_show_again :
            if self .current_console !="WELCOME":
                QTimer .singleShot (200 ,lambda :self .start_update_check (auto =True ))
            return

        self ._eula_active =True
        try :
            dialog =EulaDialog (self ,show_full_eula ,getattr (self ,"T",lambda x :x ))
            if dialog .exec ()==QDialog .DialogCode .Accepted :
                try :
                    os .makedirs (str (APPDATA_DIR ),exist_ok =True )
                    with open (EULA_FILE ,"w",encoding ="utf-8")as f :
                        json .dump ({
                        "accepted":True ,
                        "dont_show_again":dialog .dont_show_again ,
                        "date":datetime .datetime .now ().isoformat ()
                        },f ,indent =4 )
                except OSError :
                    logging .getLogger ("TriCoreBoot").warning (self .T ("log_eula_write_failed").format (APPDATA_DIR ),exc_info =True )
            else :
                sys .exit (0 )
        finally :
            self ._eula_active =False

        if self .current_console !="WELCOME":
            QTimer .singleShot (200 ,lambda :self .start_update_check (auto =True ))

    def switch_console_mode (self ,index ):
        if index ==3 :
            return

        modes =("NX","CTR","CAFE","WELCOME")
        if not (0 <=index <len (modes )):
            return
        if getattr (self ,"_is_switching_console",False ):
            self ._pending_console_index =index
            return
        self ._pending_console_index =None
        new_mode =modes [index ]
        if new_mode ==getattr (self ,"current_console",None ):
            return

        self ._is_switching_console =True
        self .current_console =new_mode
        self .config ["console_mode"]=new_mode

        if hasattr (self ,"audio"):
            self .audio .fade_out_fast (duration =50 )
        zones =[z for z in (getattr (self ,"lbl_title",None ),getattr (self ,"scroll_area",None ))if z is not None ]
        holes =[getattr (self ,"console_selector",None )]
        indicator =getattr (self ,"nav_indicator",None )
        if indicator is not None and self .tabs .currentIndex ()!=0 and self .nav_wrapper .isVisible ():
            top_left =self .nav_wrapper .mapTo (self .centralWidget (),QPoint (0 ,indicator .y ()))
            holes .append (QRect (top_left ,QSize (self .nav_wrapper .width (),indicator .height ())))

        def change ():
            self ._apply_console_mode (new_mode )
            if hasattr (self ,"btn_tab_dl"):
                self .btn_tab_dl .setChecked (True )

        crossfade (
        self .centralWidget (),
        change ,
        480 ,
        zones =zones ,
        hole =holes ,
        )
        self .sync_nav_buttons (0 )

    def _apply_console_mode (self ,new_mode ):
        self .setUpdatesEnabled (False )
        self ._light_console_switch =True
        try :
            if hasattr (self ,"input_output"):
                self .input_output .blockSignals (True )

            self .clear_console_output ()
            if hasattr (self ,"audio"):
                QTimer .singleShot (0 ,lambda m =new_mode :self .audio .play_boot (m )if self .current_console ==m else None )

            if hasattr (self ,"input_output"):
                new_out =self .config .get (f"output_dir_{new_mode .lower ()}","")
                self .input_output .setText (new_out )
                self .config ["output_dir"]=new_out
                self .input_output .blockSignals (False )

            self .apply_console_theme_colors ()

            if hasattr (self ,"retranslate_ui"):
                self .retranslate_ui ()

            if hasattr (self ,"btn_update"):
                self .btn_update .setText (self .T ("btn_update"))

            self .update_dynamic_ui ()

            if hasattr (self ,"update_manual_input_context"):
                self .update_manual_input_context ()

            if hasattr (self ,"_update_settings_ui"):
                self ._update_settings_ui ()

            self .tabs .setCurrentIndex (0 )
        finally :
            self ._light_console_switch =False
            self .setUpdatesEnabled (True )
            self ._is_switching_console =False
            if not (getattr (self ,"worker",None )is not None and self .worker .isRunning ()):
                self .console_selector .setEnabled (True )
                self .btn_tab_dl .setEnabled (True )
                self .btn_tab_cfg .setEnabled (True )
                self .btn_tab_credits .setEnabled (True )

            self ._settings_dirty =False
            if hasattr (self ,"trigger_auto_save"):
                self .trigger_auto_save ()
            else :
                save_config (self .config )

            pending =getattr (self ,"_pending_console_index",None )
            self ._pending_console_index =None
            if pending is not None and 0 <=pending <3 and ("NX","CTR","CAFE")[pending ]!=self .current_console :
                if hasattr (self ,"console_selector"):
                    self .console_selector .blockSignals (True )
                    self .console_selector .setCurrentIndex (pending )
                    self .console_selector .blockSignals (False )
                QTimer .singleShot (0 ,lambda :self .switch_console_mode (pending ))

