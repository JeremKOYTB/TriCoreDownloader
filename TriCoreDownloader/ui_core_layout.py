import random
import sys
from PyQt6 .QtWidgets import (
QMainWindow ,QWidget ,QVBoxLayout ,QHBoxLayout ,
QGridLayout ,QLabel ,QPushButton ,QStackedWidget ,QMessageBox ,
QFrame ,QButtonGroup ,QCheckBox ,QRadioButton ,
QApplication ,QSizePolicy ,QScrollArea ,QSlider ,QDialog ,QGraphicsOpacityEffect
)
from PyQt6 .QtCore import Qt ,QTimer ,QPropertyAnimation ,QEasingCurve ,QSize ,QUrl
from PyQt6 .QtGui import QCursor ,QDesktopServices

from .config import save_config
from .custom_widgets import CustomConsoleSelector ,JoyConButton ,WelcomeConsoleButton
from .ui_tabs import UiTabsMixin ,SCROLLBAR_CSS
from .ui_tabs_settings import UiTabsSettingsMixin
from .rainbow_mode import RainbowModeMixin
from .settings_logic import SettingsMixin
from .logos import (
VOL_HIGH_SVG ,VOL_LOW_SVG ,VOL_MUTE_SVG
)
from .ui_theme_locale import UiThemeLocaleMixin ,TITLE_FONT_STACK
from .app_utils_dialogs import crossfade

class _BottomBarWidget (QWidget ):
    def __init__ (self ,parent =None ):
        super ().__init__ (parent )
        self .center_label =None
        self .setFixedHeight (36 )

    def resizeEvent (self ,event ):
        super ().resizeEvent (event )
        if self .center_label is not None :
            self .center_label .setGeometry (0 ,-3 ,self .width (),self .height ())

class FirmwareAppUI (QMainWindow ,UiTabsMixin ,UiTabsSettingsMixin ,RainbowModeMixin ,SettingsMixin ,UiThemeLocaleMixin ):
    def __init__ (self ,config_data ):
        super ().__init__ ()

        self ._is_loading_ui =True
        self .config =config_data

        try :
            from .Languages .locales import STRINGS
        except Exception :
            STRINGS =None

        if not STRINGS :
            msg =QDialog ()
            msg .setWindowTitle ("TriCoreDownloader: Error")

            window_container =QVBoxLayout (msg )
            window_container .setContentsMargins (32 ,28 ,32 ,24 )
            window_container .setSpacing (24 )

            try :
                if hasattr (self ,"get_app_icon"):
                    msg .setWindowIcon (self .get_app_icon ())
            except Exception :
                pass

            lbl_text =QLabel (
            "No language files could be detected in 'TriCoreDownloader/Languages'.\n\n"
            "• Verify all folders and files have been extracted correctly.\n"
            "• If the files exist, please open an issue report on GitHub.\n\n"
            "Do you want to force start anyway?"
            )
            lbl_text .setTextFormat (Qt .TextFormat .PlainText )
            lbl_text .setStyleSheet ("font-size: 10.5pt; line-height: 1.4;")
            lbl_text .setAlignment (Qt .AlignmentFlag .AlignCenter )
            window_container .addWidget (lbl_text )

            btn_layout =QHBoxLayout ()
            btn_layout .setSpacing (12 )
            btn_layout .addStretch ()

            btn_yes =QPushButton ("Force Start")
            btn_no =QPushButton ("Exit")
            btn_issue =QPushButton ("Report Issue")

            for btn in [btn_yes ,btn_no ,btn_issue ]:
                btn .setCursor (Qt .CursorShape .PointingHandCursor )
                btn .setStyleSheet ("padding: 6px 16px; font-weight: bold;")
                btn_layout .addWidget (btn )

            btn_layout .addStretch ()
            window_container .addLayout (btn_layout )
            window_container .setSizeConstraint (QVBoxLayout .SizeConstraint .SetFixedSize )

            user_choice ={"action":"exit"}

            def accept_force ():
                user_choice ["action"]="launch"
                msg .accept ()

            def reject_exit ():
                user_choice ["action"]="exit"
                msg .reject ()

            def open_github_issues ():
                QDesktopServices .openUrl (QUrl ("https://github.com/JeremKOYTB/TriCoreDownloader/issues"))

            btn_yes .clicked .connect (accept_force )
            btn_no .clicked .connect (reject_exit )
            btn_issue .clicked .connect (open_github_issues )

            msg .exec ()

            if user_choice ["action"]=="exit":
                sys .exit (0 )

        if sys .platform =="win32":
            QTimer .singleShot (100 ,self ._bring_to_front )

        if "output_dir"in self .config and "output_dir_nx"not in self .config :
            self .config ["output_dir_nx"]=self .config ["output_dir"]

        for m in ["nx","cafe","ctr"]:
            if f"output_dir_{m }"not in self .config :
                self .config [f"output_dir_{m }"]=""
            if f"ask_open_folder_{m }"not in self .config :
                self .config [f"ask_open_folder_{m }"]=self .config .get ("ask_open_folder",True )
            if f"auto_open_folder_{m }"not in self .config :
                self .config [f"auto_open_folder_{m }"]=self .config .get ("auto_open_folder",False )

        self .init_language ()

        from .app_utils_dialogs import frame_interval
        self .rainbow_hue =float (random .randint (0 ,359 ))
        self .rainbow_interval =max (33 ,frame_interval (normal =33 ,low =80 ))
        self .rainbow_timer =QTimer (self )
        self .rainbow_timer .setTimerType (Qt .TimerType .CoarseTimer )
        self .rainbow_timer .timeout .connect (self .tick_rainbow )
        if self .config .get ("rainbow_mode",False ):
            self .rainbow_timer .start (self .rainbow_interval )

        if self .config .get ("first_launch",True ):
            self .current_console ="WELCOME"
        else :
            self .current_console =self .config .get ("console_mode","NX")
            if self .current_console not in ["NX","CTR","CAFE"]:
                self .current_console ="NX"

        raw_color =str (self .config .get ("accent_color","")).strip ().lower ()
        default_tokens =["#c6a1fa","#bc181a","#ff5c5f","#4ebcff","#7e57c2","#c4a1ff","#e60012","#009ac7","auto",""]
        self .pending_color =""if (not raw_color or raw_color in default_tokens )else self .config .get ("accent_color","")

        if sys .platform .startswith ("linux"):
            self .startup_anim =None
        else :
            self .setWindowOpacity (0.0 )
            self .startup_anim =QPropertyAnimation (self ,b"windowOpacity")
            self .startup_anim .setDuration (260 )
            self .startup_anim .setStartValue (0.0 )
            self .startup_anim .setEndValue (1.0 )
            self .startup_anim .setEasingCurve (QEasingCurve .Type .OutCubic )

        central_widget =QWidget ()
        central_widget .setObjectName ("CentralWidget")
        central_widget .setCursor (Qt .CursorShape .ArrowCursor )
        self .setCentralWidget (central_widget )

        main_layout =QVBoxLayout (central_widget )
        main_layout .setContentsMargins (24 ,24 ,24 ,20 )
        main_layout .setSpacing (12 )

        self .header_widget =QWidget ()
        header_grid =QGridLayout (self .header_widget )
        header_grid .setContentsMargins (0 ,0 ,0 ,0 )
        header_grid .setVerticalSpacing (0 )
        header_grid .setColumnMinimumWidth (0 ,200 )
        header_grid .setColumnMinimumWidth (2 ,200 )
        header_grid .setColumnStretch (0 ,1 )
        header_grid .setColumnStretch (1 ,0 )
        header_grid .setColumnStretch (2 ,1 )

        self .console_selector =CustomConsoleSelector ()
        self .console_selector .commit_early =True 
        self .console_selector .setMinimumHeight (42 )
        self .console_selector .setMinimumWidth (200 )
        self .console_selector .setMaximumWidth (210 )

        self .refresh_all_icons ()

        self .console_selector .addItem (self .icon_nx ,self .T ("console_nx"))
        self .console_selector .addItem (self .icon_ctr_selector ,self .T ("console_ctr"))
        self .console_selector .addItem (self .icon_cafe ,self .T ("console_cafe"))

        mode_idx ={"NX":0 ,"CTR":1 ,"CAFE":2 }.get (self .current_console ,0 )
        self .console_selector .blockSignals (True )
        self .console_selector .setCurrentIndex (mode_idx )
        self .console_selector .blockSignals (False )
        self .console_selector .currentIndexChanged .connect (self .switch_console_mode )

        console_slot =QWidget ()
        console_slot_layout =QHBoxLayout (console_slot )
        console_slot_layout .setContentsMargins (0 ,0 ,0 ,0 )
        console_slot_layout .addWidget (self .console_selector ,0 ,Qt .AlignmentFlag .AlignVCenter )
        console_slot_layout .addStretch (1 )
        header_grid .addWidget (console_slot ,0 ,0 )

        self .lbl_title =QLabel ()
        self .lbl_title .setAlignment (Qt .AlignmentFlag .AlignCenter )
        self .lbl_title .setMinimumWidth (520 )
        self .lbl_title .setFixedHeight (48 )
        self .lbl_title .setStyleSheet (f"font-size: 35px; font-weight: bold; font-family: {TITLE_FONT_STACK };")
        self .refresh_title_color ()
        header_grid .addWidget (self .lbl_title ,0 ,1 ,Qt .AlignmentFlag .AlignCenter )

        self .lbl_sub =QLabel (self .T ("subtitle"))
        self .lbl_sub .setObjectName ("HintText")
        self .lbl_sub .setAlignment (Qt .AlignmentFlag .AlignCenter )
        header_grid .addWidget (self .lbl_sub ,1 ,1 ,Qt .AlignmentFlag .AlignCenter )
        main_layout .addWidget (self .header_widget )

        self .nav_wrapper =QWidget ()
        self .nav_wrapper_layout =QVBoxLayout (self .nav_wrapper )
        self .nav_wrapper_layout .setContentsMargins (0 ,0 ,0 ,0 )
        self .nav_wrapper_layout .setSpacing (0 )

        self .nav_container =QWidget ()
        self .nav_layout =QHBoxLayout (self .nav_container )
        self .nav_layout .setContentsMargins (0 ,0 ,0 ,0 )

        self .btn_tab_dl =QPushButton (self .T ("tab_dl"))
        self .btn_tab_dl .setObjectName ("NavTab")
        self .btn_tab_dl .setCheckable (True )
        self .btn_tab_dl .setChecked (True )
        self .btn_tab_dl .setCursor (Qt .CursorShape .PointingHandCursor )

        self .btn_tab_restart =QPushButton (self .T ("btn_restart_app"))
        self .btn_tab_restart .setObjectName ("btnReset")
        self .btn_tab_restart .setStyleSheet ("padding: 6px 16px;")
        self .btn_tab_restart .setCursor (Qt .CursorShape .PointingHandCursor )
        self .btn_tab_restart .clicked .connect (self .prompt_restart )

        self .btn_tab_cfg =QPushButton (self .T ("tab_cfg"))
        self .btn_tab_cfg .setObjectName ("NavTab")
        self .btn_tab_cfg .setCheckable (True )
        self .btn_tab_cfg .setCursor (Qt .CursorShape .PointingHandCursor )

        self .nav_layout .addWidget (self .btn_tab_dl )
        self .nav_layout .addStretch ()
        self .nav_layout .addWidget (self .btn_tab_restart )
        self .nav_layout .addStretch ()
        self .nav_layout .addWidget (self .btn_tab_cfg )

        self .nav_line =QFrame ()
        self .nav_line .setObjectName ("NavLine")
        self .nav_line .setFrameShape (QFrame .Shape .HLine )

        self .nav_wrapper_layout .addWidget (self .nav_container )
        self .nav_wrapper_layout .addWidget (self .nav_line )
        self .nav_indicator =QFrame (self .nav_wrapper )
        self .nav_indicator .setFixedHeight (3 )
        self .nav_indicator .setAttribute (Qt .WidgetAttribute .WA_TransparentForMouseEvents )
        self .nav_indicator .raise_ ()
        main_layout .addWidget (self .nav_wrapper )
        QTimer .singleShot (0 ,lambda :self ._animate_nav_indicator (0 ,instant =True ))

        self .tabs =QStackedWidget ()
        self .tab_main =QWidget ()
        self .tab_settings =QWidget ()
        self .tab_credits =QWidget ()
        self .tab_welcome =QWidget ()

        self .tabs .addWidget (self .tab_main )
        self .tabs .addWidget (self .tab_settings )
        self .tabs .addWidget (self .tab_credits )
        self .tabs .addWidget (self .tab_welcome )

        main_layout .addWidget (self .tabs )

        self .bottom_widget =_BottomBarWidget ()
        bottom_layout =QHBoxLayout (self .bottom_widget )
        bottom_layout .setContentsMargins (0 ,0 ,0 ,0 )

        self .lbl_sys_info =QLabel (self .bottom_widget )
        self .lbl_sys_info .setObjectName ("HintText")
        self .lbl_sys_info .setStyleSheet ("font-size: 8pt; color: #6C757D; background: transparent;")
        self .lbl_sys_info .setAlignment (Qt .AlignmentFlag .AlignCenter )
        self .lbl_sys_info .setAttribute (Qt .WidgetAttribute .WA_TransparentForMouseEvents ,True )
        self .bottom_widget .center_label =self .lbl_sys_info

        self .update_sys_info_label ()
        self .lbl_sys_info .setVisible (
        bool (self .config .get ("advanced_logs",False ))and self .current_console !="WELCOME"
        )

        bottom_layout .addStretch (1 )

        self .btn_tab_credits =QPushButton (self .T ("tab_credits"))
        self .btn_tab_credits .setObjectName ("BtnCredits")
        self .btn_tab_credits .setCheckable (True )
        self .btn_tab_credits .setCursor (Qt .CursorShape .PointingHandCursor )

        bottom_layout .addWidget (self .btn_tab_credits ,0 ,Qt .AlignmentFlag .AlignVCenter )
        self .lbl_sys_info .raise_ ()
        main_layout .addWidget (self .bottom_widget )

        if self .current_console =="WELCOME":
            self .header_widget .setVisible (False )
            self .nav_wrapper .setVisible (False )
            self .btn_tab_credits .setVisible (False )
            self .tabs .setCurrentIndex (3 )

        self .nav_group =QButtonGroup (self )
        self .nav_group .setExclusive (True )
        self .nav_group .addButton (self .btn_tab_dl ,0 )
        self .nav_group .addButton (self .btn_tab_cfg ,1 )
        self .nav_group .addButton (self .btn_tab_credits ,2 )
        self .nav_group .idClicked .connect (self .switch_tab_animated )

        self .worker =None
        self .setup_main_tab ()

        if hasattr (self ,"init_nx_firmware_list"):
            self .init_nx_firmware_list ()

        self .page_target_cafe =QWidget ()
        layout_cafe =QVBoxLayout (self .page_target_cafe )
        layout_cafe .setContentsMargins (0 ,0 ,0 ,0 )
        layout_cafe .setSpacing (6 )

        self .lbl_manual_hint_cafe =QLabel ()
        self .lbl_manual_hint_cafe .setObjectName ("HintText")
        self .lbl_manual_hint_cafe .setWordWrap (True )
        self .lbl_manual_hint_cafe .setVisible (False )
        layout_cafe .addWidget (self .lbl_manual_hint_cafe )

        self .frame_warn_cafe =QFrame ()
        self .frame_warn_cafe .setStyleSheet ("border: 1px solid #FF4444; border-radius: 5px; background-color: rgba(255, 68, 68, 0.1);")
        self .frame_warn_cafe .setSizePolicy (QSizePolicy .Policy .Expanding ,QSizePolicy .Policy .Preferred )

        warn_layout =QVBoxLayout (self .frame_warn_cafe )
        warn_layout .setContentsMargins (12 ,12 ,12 ,12 )
        warn_layout .setSizeConstraint (QVBoxLayout .SizeConstraint .SetMinimumSize )

        self .lbl_warn_cafe_downgrade =QLabel ()
        self .lbl_warn_cafe_downgrade .setWordWrap (True )
        f_warn =self .lbl_warn_cafe_downgrade .font ()
        f_warn .setBold (True )
        self .lbl_warn_cafe_downgrade .setFont (f_warn )
        self .lbl_warn_cafe_downgrade .setAlignment (Qt .AlignmentFlag .AlignTop |Qt .AlignmentFlag .AlignLeft )
        self .lbl_warn_cafe_downgrade .setStyleSheet ("color: #FF4444; border: none; background-color: transparent;")

        warn_layout .addWidget (self .lbl_warn_cafe_downgrade )
        self .frame_warn_cafe .setVisible (False )
        layout_cafe .addWidget (self .frame_warn_cafe )

        self .lbl_cafe_part =QLabel (self .T ("cafe_lbl_part"))
        self .lbl_cafe_part .setStyleSheet ("font-weight: bold;")
        layout_cafe .addWidget (self .lbl_cafe_part )

        self .radio_mlc =QRadioButton (self .T ("cafe_part_mlc"))
        self .radio_slc =QRadioButton (self .T ("cafe_part_slc"))
        self .radio_vwii =QRadioButton (self .T ("cafe_part_vwii"))
        self .radio_both =QRadioButton (self .T ("cafe_part_both"))

        saved_parts =self .config .get ("cafe_partitions",["MLC","SLC","vWii"])
        if saved_parts ==["MLC"]:
            self .radio_mlc .setChecked (True )
        elif saved_parts ==["SLC"]:
            self .radio_slc .setChecked (True )
        elif saved_parts ==["vWii"]or saved_parts ==["VWII"]:
            self .radio_vwii .setChecked (True )
        else :
            self .radio_both .setChecked (True )

        self .grp_cafe_part =QButtonGroup (self )
        self .grp_cafe_part .addButton (self .radio_mlc )
        self .grp_cafe_part .addButton (self .radio_slc )
        self .grp_cafe_part .addButton (self .radio_vwii )
        self .grp_cafe_part .addButton (self .radio_both )
        layout_cafe .addWidget (self .radio_mlc )
        layout_cafe .addWidget (self .radio_slc )
        layout_cafe .addWidget (self .radio_vwii )
        layout_cafe .addWidget (self .radio_both )
        layout_cafe .addSpacing (6 )

        self .radio_mlc .toggled .connect (self ._on_cafe_part_changed )
        self .radio_slc .toggled .connect (self ._on_cafe_part_changed )
        self .radio_vwii .toggled .connect (self ._on_cafe_part_changed )
        self .radio_both .toggled .connect (self ._on_cafe_part_changed )

        self .cafe_reg_container =QWidget ()
        cafe_reg_layout =QVBoxLayout (self .cafe_reg_container )
        cafe_reg_layout .setContentsMargins (0 ,0 ,0 ,0 )
        cafe_reg_layout .setSpacing (6 )

        self .lbl_cafe_reg =QLabel (self .T ("cafe_lbl_reg"))
        self .lbl_cafe_reg .setStyleSheet ("font-weight: bold;")
        cafe_reg_layout .addWidget (self .lbl_cafe_reg )

        self .radio_eur =QRadioButton (self .T ("cafe_reg_eur"))
        self .radio_usa =QRadioButton (self .T ("cafe_reg_usa"))
        self .radio_jpn =QRadioButton (self .T ("cafe_reg_jpn"))

        saved_region =self .config .get ("cafe_region","EUR")
        if saved_region =="USA":
            self .radio_usa .setChecked (True )
        elif saved_region =="JPN":
            self .radio_jpn .setChecked (True )
        else :
            self .radio_eur .setChecked (True )

        self .grp_cafe_reg =QButtonGroup (self )
        self .grp_cafe_reg .addButton (self .radio_eur )
        self .grp_cafe_reg .addButton (self .radio_usa )
        self .grp_cafe_reg .addButton (self .radio_jpn )

        cafe_reg_layout .addWidget (self .radio_eur )
        cafe_reg_layout .addWidget (self .radio_usa )
        cafe_reg_layout .addWidget (self .radio_jpn )
        layout_cafe .addWidget (self .cafe_reg_container )

        self .radio_eur .toggled .connect (self ._on_cafe_reg_changed )
        self .radio_usa .toggled .connect (self ._on_cafe_reg_changed )
        self .radio_jpn .toggled .connect (self ._on_cafe_reg_changed )

        self .chk_cafe_extract =QCheckBox ()
        self .cont_cafe_extract ,self .lbl_cafe_extract =self .create_wrapped_checkbox (self .chk_cafe_extract ,self .T ("chk_cafe_extract"))
        self .chk_cafe_extract .setChecked (bool (self .config .get ("cafe_extract",False )))

        layout_cafe .addSpacing (10 )
        layout_cafe .addWidget (self .cont_cafe_extract )

        self .cont_cafe_layout_options =QWidget ()
        layout_cafe_opts =QVBoxLayout (self .cont_cafe_layout_options )
        layout_cafe_opts .setContentsMargins (0 ,0 ,0 ,0 )
        layout_cafe_opts .setSpacing (6 )

        self .chk_cemu_layout =QCheckBox ()
        self .cont_cemu_layout ,self .lbl_cemu_layout =self .create_wrapped_checkbox (self .chk_cemu_layout ,self .T ("chk_cemu_layout"))
        self .chk_cemu_layout .setChecked (bool (self .config .get ("cafe_cemu_layout",False )))
        layout_cafe_opts .addWidget (self .cont_cemu_layout )

        self .chk_dolphin_layout =QCheckBox ()
        self .cont_dolphin_layout ,self .lbl_dolphin_layout =self .create_wrapped_checkbox (self .chk_dolphin_layout ,self .T ("chk_dolphin_layout"))
        self .chk_dolphin_layout .setChecked (bool (self .config .get ("cafe_dolphin_layout",False )))
        layout_cafe_opts .addWidget (self .cont_dolphin_layout )

        self .chk_wad_layout =QCheckBox ()
        self .cont_wad_layout ,self .lbl_wad_layout =self .create_wrapped_checkbox (self .chk_wad_layout ,self .T ("chk_wad_layout"))
        self .chk_wad_layout .setChecked (bool (self .config .get ("cafe_wad_layout",False )))
        self .chk_wad_layout .setToolTip (self .T ("tt_chk_wad_layout"))
        self .lbl_wad_layout .setToolTip (self .T ("tt_chk_wad_layout"))
        layout_cafe_opts .addWidget (self .cont_wad_layout )

        layout_cafe .addWidget (self .cont_cafe_layout_options )

        self .chk_cafe_dangerous =QCheckBox ()
        self .cont_cafe_dangerous ,self .lbl_cafe_dangerous =self .create_wrapped_checkbox (self .chk_cafe_dangerous ,self .T ("chk_cafe_dangerous"))
        self .chk_cafe_dangerous .setChecked (bool (self .config .get ("cafe_dangerous",False )))

        layout_cafe .addWidget (self .cont_cafe_dangerous )

        def on_cafe_extract_toggled (checked ):
            if not checked :
                self .chk_cemu_layout .setChecked (False )
                self .chk_dolphin_layout .setChecked (False )
                self .chk_wad_layout .setChecked (False )
            self ._update_cafe_adv_ui ()
            if checked and hasattr (self ,"animate_widget_fade"):
                if hasattr (self ,"cont_cafe_layout_options")and self .cont_cafe_layout_options .isVisible ():
                    self .animate_widget_fade (self .cont_cafe_layout_options )

        self .chk_cafe_extract .toggled .connect (on_cafe_extract_toggled )

        def save_cafe_extract_options ():
            if getattr (self ,"_is_loading_ui",False ):
                return
            self .config ["cafe_extract"]=self .chk_cafe_extract .isChecked ()
            self .config ["cafe_cemu_layout"]=self .chk_cemu_layout .isChecked ()
            self .config ["cafe_dolphin_layout"]=self .chk_dolphin_layout .isChecked ()
            self .config ["cafe_wad_layout"]=self .chk_wad_layout .isChecked ()
            self .config ["cafe_dangerous"]=self .chk_cafe_dangerous .isChecked ()
            if hasattr (self ,"trigger_auto_save"):
                self .trigger_auto_save ()

        def on_wad_layout_toggled (checked ):
            if not getattr (self ,"_is_loading_ui",False ):
                if checked :
                    box =QMessageBox (self )
                    box .setWindowTitle (self .T ("warn_wad_title"))
                    box .setText (self .T ("warn_wad_msg"))
                    box .setIcon (QMessageBox .Icon .Warning )
                    box .setStandardButtons (QMessageBox .StandardButton .Yes |QMessageBox .StandardButton .No )
                    box .setDefaultButton (QMessageBox .StandardButton .No )
                    btn_yes =box .button (QMessageBox .StandardButton .Yes )
                    btn_no =box .button (QMessageBox .StandardButton .No )
                    if btn_yes :
                        btn_yes .setText (self .T ("btn_yes"))
                    if btn_no :
                        btn_no .setText (self .T ("btn_no"))
                    try :
                        if hasattr (self ,"get_app_icon"):
                            box .setWindowIcon (self .get_app_icon ())
                    except Exception :
                        pass
                    if box .exec ()!=QMessageBox .StandardButton .Yes :
                        self .chk_wad_layout .blockSignals (True )
                        self .chk_wad_layout .setChecked (False )
                        self .chk_wad_layout .blockSignals (False )
            save_cafe_extract_options ()

        def on_cafe_dangerous_toggled (checked ):
            if not getattr (self ,"_is_loading_ui",False ):
                if checked :
                    box =QMessageBox (self )
                    box .setWindowTitle (self .T ("warn_cafe_dangerous_title"))
                    box .setText (self .T ("warn_cafe_dangerous_msg"))
                    box .setIcon (QMessageBox .Icon .Warning )
                    box .setStandardButtons (QMessageBox .StandardButton .Yes |QMessageBox .StandardButton .No )
                    box .setDefaultButton (QMessageBox .StandardButton .No )
                    btn_yes =box .button (QMessageBox .StandardButton .Yes )
                    btn_no =box .button (QMessageBox .StandardButton .No )
                    if btn_yes :
                        btn_yes .setText (self .T ("btn_yes"))
                    if btn_no :
                        btn_no .setText (self .T ("btn_no"))
                    try :
                        if hasattr (self ,"get_app_icon"):
                            box .setWindowIcon (self .get_app_icon ())
                    except Exception :
                        pass
                    if box .exec ()!=QMessageBox .StandardButton .Yes :
                        self .chk_cafe_dangerous .blockSignals (True )
                        self .chk_cafe_dangerous .setChecked (False )
                        self .chk_cafe_dangerous .blockSignals (False )
            save_cafe_extract_options ()

        self .chk_cafe_extract .toggled .connect (save_cafe_extract_options )
        self .chk_cemu_layout .toggled .connect (save_cafe_extract_options )
        self .chk_dolphin_layout .toggled .connect (save_cafe_extract_options )
        self .chk_wad_layout .toggled .connect (on_wad_layout_toggled )
        self .chk_cafe_dangerous .toggled .connect (on_cafe_dangerous_toggled )

        layout_cafe .addStretch ()

        if hasattr (self ,"scroll_layout"):
            self .scroll_layout .addWidget (self .page_target_cafe )
        self .page_target_cafe .setVisible (self .current_console =="CAFE")
        if hasattr (self ,"populate_cafe_firmware_list"):
            self .populate_cafe_firmware_list ()

        self .page_target_ctr =QWidget ()
        layout_ctr =QVBoxLayout (self .page_target_ctr )
        layout_ctr .setContentsMargins (0 ,0 ,0 ,0 )
        layout_ctr .setSpacing (6 )

        self .lbl_ctr_model =QLabel (self .T ("ctr_lbl_model"))
        self .lbl_ctr_model .setStyleSheet ("font-weight: bold;")
        layout_ctr .addWidget (self .lbl_ctr_model )

        self .radio_old_3ds =QRadioButton (self .T ("ctr_model_old"))
        self .radio_new_3ds =QRadioButton (self .T ("ctr_model_new"))

        saved_ctr_model =self .config .get ("ctr_model","OLD")
        if saved_ctr_model =="NEW":
            self .radio_new_3ds .setChecked (True )
        else :
            self .radio_old_3ds .setChecked (True )

        self .grp_ctr_model =QButtonGroup (self )
        self .grp_ctr_model .addButton (self .radio_old_3ds )
        self .grp_ctr_model .addButton (self .radio_new_3ds )
        layout_ctr .addWidget (self .radio_old_3ds )
        layout_ctr .addWidget (self .radio_new_3ds )
        layout_ctr .addSpacing (6 )

        self .radio_old_3ds .toggled .connect (self ._on_ctr_model_changed )
        self .radio_new_3ds .toggled .connect (self ._on_ctr_model_changed )

        self .ctr_reg_container =QWidget ()
        ctr_reg_layout =QVBoxLayout (self .ctr_reg_container )
        ctr_reg_layout .setContentsMargins (0 ,0 ,0 ,0 )
        ctr_reg_layout .setSpacing (6 )

        self .lbl_ctr_reg =QLabel (self .T ("ctr_lbl_reg"))
        self .lbl_ctr_reg .setStyleSheet ("font-weight: bold;")
        ctr_reg_layout .addWidget (self .lbl_ctr_reg )

        self .radio_ctr_eur =QRadioButton (self .T ("ctr_reg_eur"))
        self .radio_ctr_usa =QRadioButton (self .T ("ctr_reg_usa"))
        self .radio_ctr_jpn =QRadioButton (self .T ("ctr_reg_jpn"))
        self .radio_ctr_aus =QRadioButton (self .T ("ctr_reg_aus"))
        self .radio_ctr_kor =QRadioButton (self .T ("ctr_reg_kor"))
        self .radio_ctr_chn =QRadioButton (self .T ("ctr_reg_chn"))
        self .radio_ctr_twn =QRadioButton (self .T ("ctr_reg_twn"))

        saved_ctr_region =self .config .get ("ctr_region","EUR")
        reg_radios ={
        "USA":self .radio_ctr_usa ,
        "JPN":self .radio_ctr_jpn ,
        "AUS":self .radio_ctr_aus ,
        "KOR":self .radio_ctr_kor ,
        "CHN":self .radio_ctr_chn ,
        "TWN":self .radio_ctr_twn ,
        }
        reg_radios .get (saved_ctr_region ,self .radio_ctr_eur ).setChecked (True )

        self .grp_ctr_reg =QButtonGroup (self )
        for r_btn in [
        self .radio_ctr_eur ,self .radio_ctr_usa ,self .radio_ctr_jpn ,
        self .radio_ctr_aus ,self .radio_ctr_kor ,self .radio_ctr_chn ,self .radio_ctr_twn
        ]:
            self .grp_ctr_reg .addButton (r_btn )
            ctr_reg_layout .addWidget (r_btn )
            r_btn .toggled .connect (self ._on_ctr_reg_changed )

        layout_ctr .addWidget (self .ctr_reg_container )

        self .chk_ctr_decrypt =QCheckBox ()
        self .cont_ctr_decrypt ,self .lbl_ctr_decrypt =self .create_wrapped_checkbox (self .chk_ctr_decrypt ,self .T ("chk_ctr_decrypt"))
        self .cont_ctr_decrypt .setVisible (False )
        self .chk_ctr_decrypt .setChecked (bool (self .config .get ("decrypt_cia",False )))
        self .chk_ctr_extract =QCheckBox ()
        self .cont_ctr_extract ,self .lbl_ctr_extract =self .create_wrapped_checkbox (self .chk_ctr_extract ,self .T ("chk_ctr_extract"))
        self .cont_ctr_extract .setVisible (False )
        self .chk_ctr_extract .setChecked (bool (self .config .get ("extract_ctr",False )))

        def save_ctr_options ():
            if getattr (self ,"_is_loading_ui",False ):
                return
            self .config ["decrypt_cia"]=self .chk_ctr_decrypt .isChecked ()
            self .config ["extract_ctr"]=self .chk_ctr_extract .isChecked ()
            if hasattr (self ,"trigger_auto_save"):
                self .trigger_auto_save ()

        self .chk_ctr_decrypt .toggled .connect (save_ctr_options )
        self .chk_ctr_extract .toggled .connect (save_ctr_options )
        self .chk_ctr_decrypt .clicked .connect (lambda checked :checked and self .warn_if_boot9_unusable ("chk_ctr_decrypt"))
        self .chk_ctr_extract .clicked .connect (lambda checked :checked and self .warn_if_boot9_unusable ("chk_ctr_extract"))

        layout_ctr .addSpacing (10 )
        layout_ctr .addWidget (self .cont_ctr_decrypt )
        layout_ctr .addWidget (self .cont_ctr_extract )
        layout_ctr .addStretch ()

        if hasattr (self ,"scroll_layout"):
            self .scroll_layout .addWidget (self .page_target_ctr )
        self .page_target_ctr .setVisible (self .current_console =="CTR")

        self .setup_credits_tab ()
        self .setup_settings_tab ()
        self .setup_welcome_tab ()
        self .refresh_all_icons ()

        for button_type in (QRadioButton ,QCheckBox ):
            for button in self .findChildren (button_type ):
                button .setAttribute (Qt .WidgetAttribute .WA_LayoutUsesWidgetRect ,True )

        if hasattr (self ,"chk_adv_mode"):
            self .chk_adv_mode .toggled .connect (self ._update_cafe_adv_ui )

        self ._is_loading_ui =False
        self ._update_cafe_adv_ui ()
        self .apply_window_constraints ()
        self .center_on_screen ()
        self .retranslate_ui ()
        QTimer .singleShot (1200 ,lambda :hasattr (self ,"check_aria2c_missing")and self .check_aria2c_missing ())

        app =QApplication .instance ()
        if app :
            style_hints =app .styleHints ()
            if hasattr (style_hints ,"colorSchemeChanged"):
                style_hints .colorSchemeChanged .connect (self ._on_os_theme_changed )

    def _bring_to_front (self ):
        try :
            if self .isVisible ():
                self .raise_ ()
                self .activateWindow ()
        except Exception :
            pass

    def _on_cafe_part_changed (self ):
        if getattr (self ,"_is_loading_ui",False ):
            return
        if self .radio_mlc .isChecked ():
            parts =["MLC"]
        elif self .radio_slc .isChecked ():
            parts =["SLC"]
        elif hasattr (self ,"radio_vwii")and self .radio_vwii .isChecked ():
            parts =["vWii"]
        else :
            parts =["MLC","SLC","vWii"]
        self .config ["cafe_partitions"]=parts
        if hasattr (self ,"_update_cafe_adv_ui"):
            self ._update_cafe_adv_ui ()
        if hasattr (self ,"trigger_auto_save"):
            self .trigger_auto_save ()

    def _on_cafe_reg_changed (self ):
        if getattr (self ,"_is_loading_ui",False ):
            return
        if self .radio_usa .isChecked ():
            reg ="USA"
        elif self .radio_jpn .isChecked ():
            reg ="JPN"
        else :
            reg ="EUR"
        self .config ["cafe_region"]=reg
        if hasattr (self ,"populate_cafe_firmware_list"):
            self .populate_cafe_firmware_list ()
        if hasattr (self ,"trigger_auto_save"):
            self .trigger_auto_save ()

    def _on_ctr_model_changed (self ):
        if getattr (self ,"_is_loading_ui",False ):
            return
        self .config ["ctr_model"]="NEW"if self .radio_new_3ds .isChecked ()else "OLD"
        if hasattr (self ,"trigger_auto_save"):
            self .trigger_auto_save ()

    def _on_ctr_reg_changed (self ):
        if getattr (self ,"_is_loading_ui",False ):
            return
        reg_map ={
        self .radio_ctr_eur :"EUR",
        self .radio_ctr_usa :"USA",
        self .radio_ctr_jpn :"JPN",
        self .radio_ctr_aus :"AUS",
        self .radio_ctr_kor :"KOR",
        self .radio_ctr_chn :"CHN",
        self .radio_ctr_twn :"TWN",
        }
        for radio ,code in reg_map .items ():
            if radio .isChecked ():
                self .config ["ctr_region"]=code
                break
        if hasattr (self ,"trigger_auto_save"):
            self .trigger_auto_save ()

    def _update_cafe_adv_ui (self ,*args ):
        adv_on =getattr (self ,"chk_adv_mode",None )
        adv_checked =adv_on .isChecked ()if adv_on else bool (self .config .get ("advanced_mode",False ))
        saved_adv =bool (self .config .get ("advanced_mode",False ))

        is_auto_save =bool (self .config .get ("auto_save",False ))

        effective_adv =adv_checked if (is_auto_save or adv_on is not None )else saved_adv
        current_mode =getattr (self ,"current_console","NX")

        if hasattr (self ,"radio_manual")and hasattr (self ,"radio_latest"):
            if current_mode in ("NX","CAFE"):
                if hasattr (self ,"radio_list"):
                    self .radio_list .setVisible (effective_adv )
                    if hasattr (self ,"list_input_container"):
                        self .list_input_container .setVisible (effective_adv and self .radio_list .isChecked ())
                    if not effective_adv and self .radio_list .isChecked ():
                        self .radio_latest .setChecked (True )
                if current_mode =="CAFE"and effective_adv and hasattr (self ,"populate_cafe_firmware_list"):
                    self .populate_cafe_firmware_list ()
                if hasattr (self ,"combo_nx_fw"):
                    self .combo_nx_fw .setVisible (current_mode =="NX")
                if hasattr (self ,"combo_cafe_fw"):
                    self .combo_cafe_fw .setVisible (current_mode =="CAFE")
                self .radio_manual .setVisible (effective_adv )
                if not effective_adv and self .radio_manual .isChecked ():
                    self .radio_latest .setChecked (True )
                    if hasattr (self ,"input_manual"):
                        self .input_manual .setVisible (False )
            else :
                if hasattr (self ,"radio_list"):
                    self .radio_list .setVisible (False )
                    if hasattr (self ,"list_input_container"):
                        self .list_input_container .setVisible (False )
                    if self .radio_list .isChecked ():
                        self .radio_latest .setChecked (True )
                if hasattr (self ,"radio_manual"):
                    self .radio_manual .setVisible (effective_adv )
                    if not effective_adv and self .radio_manual .isChecked ():
                        self .radio_latest .setChecked (True )

        if hasattr (self ,"chk_build_nsp"):
            self .chk_build_nsp .setVisible (effective_adv and current_mode =="NX")

        if hasattr (self ,"cont_nx_extract"):
            self .cont_nx_extract .setVisible (effective_adv and current_mode =="NX")
        elif hasattr (self ,"chk_nx_extract"):
            self .chk_nx_extract .setVisible (effective_adv and current_mode =="NX")

        if hasattr (self ,"cont_cafe_extract"):
            self .cont_cafe_extract .setVisible (effective_adv )

        extract_checked =getattr (self ,"chk_cafe_extract",None )
        is_extract =extract_checked .isChecked ()if extract_checked else False

        is_vwii =getattr (self ,"radio_vwii",None )and self .radio_vwii .isChecked ()
        is_both =getattr (self ,"radio_both",None )and self .radio_both .isChecked ()
        is_mlc_or_slc =(getattr (self ,"radio_mlc",None )and self .radio_mlc .isChecked ())or (getattr (self ,"radio_slc",None )and self .radio_slc .isChecked ())

        show_cemu =bool (effective_adv and is_extract and (is_mlc_or_slc or is_both ))
        show_dolphin =bool (effective_adv and is_extract and (is_vwii or is_both ))
        show_wad =bool (effective_adv and is_extract and (is_vwii or is_both ))
        show_dangerous =bool (effective_adv and (is_mlc_or_slc or is_both ))

        if hasattr (self ,"cont_cemu_layout"):
            if not show_cemu and hasattr (self ,"chk_cemu_layout")and self .chk_cemu_layout .isChecked ():
                self .chk_cemu_layout .blockSignals (True )
                self .chk_cemu_layout .setChecked (False )
                self .config ["cafe_cemu_layout"]=False
                self .chk_cemu_layout .blockSignals (False )
            self .cont_cemu_layout .setVisible (show_cemu )

        if hasattr (self ,"cont_dolphin_layout"):
            if not show_dolphin and hasattr (self ,"chk_dolphin_layout")and self .chk_dolphin_layout .isChecked ():
                self .chk_dolphin_layout .blockSignals (True )
                self .chk_dolphin_layout .setChecked (False )
                self .config ["cafe_dolphin_layout"]=False
                self .chk_dolphin_layout .blockSignals (False )
            self .cont_dolphin_layout .setVisible (show_dolphin )

        if hasattr (self ,"cont_wad_layout"):
            if not show_wad and hasattr (self ,"chk_wad_layout")and self .chk_wad_layout .isChecked ():
                self .chk_wad_layout .blockSignals (True )
                self .chk_wad_layout .setChecked (False )
                self .config ["cafe_wad_layout"]=False
                self .chk_wad_layout .blockSignals (False )
            self .cont_wad_layout .setVisible (show_wad )

        if hasattr (self ,"cont_cafe_layout_options"):
            self .cont_cafe_layout_options .setVisible (show_cemu or show_dolphin or show_wad )

        if hasattr (self ,"cont_cafe_dangerous"):
            if not show_dangerous and hasattr (self ,"chk_cafe_dangerous")and self .chk_cafe_dangerous .isChecked ():
                self .chk_cafe_dangerous .blockSignals (True )
                self .chk_cafe_dangerous .setChecked (False )
                self .config ["cafe_dangerous"]=False
                self .chk_cafe_dangerous .blockSignals (False )
            self .cont_cafe_dangerous .setVisible (show_dangerous )

        if hasattr (self ,"cont_ctr_decrypt"):
            if not effective_adv and hasattr (self ,"chk_ctr_decrypt")and self .chk_ctr_decrypt .isChecked ():
                self .chk_ctr_decrypt .blockSignals (True )
                self .chk_ctr_decrypt .setChecked (False )
                self .config ["decrypt_cia"]=False
                self .chk_ctr_decrypt .blockSignals (False )
            self .cont_ctr_decrypt .setVisible (effective_adv )

        if hasattr (self ,"cont_ctr_extract"):
            if not effective_adv and hasattr (self ,"chk_ctr_extract")and self .chk_ctr_extract .isChecked ():
                self .chk_ctr_extract .blockSignals (True )
                self .chk_ctr_extract .setChecked (False )
                self .config ["extract_ctr"]=False
                self .chk_ctr_extract .blockSignals (False )
            self .cont_ctr_extract .setVisible (effective_adv )

        if not effective_adv :
            for attr ,cfg_key in (
                ("chk_cafe_extract","cafe_extract"),
                ("chk_cemu_layout","cafe_cemu_layout"),
                ("chk_dolphin_layout","cafe_dolphin_layout"),
                ("chk_wad_layout","cafe_wad_layout"),
                ("chk_cafe_dangerous","cafe_dangerous"),
            ):
                if hasattr (self ,attr ):
                    cb =getattr (self ,attr )
                    cb .blockSignals (True )
                    cb .setChecked (False )
                    cb .blockSignals (False )
                self .config [cfg_key ]=False

    def _on_lang_changed (self ,index ):
        if getattr (self ,"_is_loading_ui",False ):
            return
        new_lang =None
        if hasattr (self ,"combo_lang"):
            new_lang =self .combo_lang .itemData (index )
        if not new_lang and hasattr (self ,"lang_codes")and 0 <=index <len (self .lang_codes ):
            new_lang =self .lang_codes [index ]

        if new_lang :
            self .config ["lang"]=str (new_lang ).strip ().upper ()
            save_config (self .config )

            if hasattr (self ,"reload_locales"):
                self .reload_locales ()

            if hasattr (self ,"trigger_auto_save"):
                self .trigger_auto_save ()

            if hasattr (self ,"retranslate_ui"):
                QTimer .singleShot (50 ,self ._smooth_retranslate )

    def _update_nav_indicator_color (self ):
        ind =getattr (self ,"nav_indicator",None )
        if ind is None :
            return
        accent =self .get_current_accent_color ()if hasattr (self ,"get_current_accent_color")else "#C4A1FF"
        ind .setStyleSheet (f"background-color: {accent }; border-radius: 1.5px; border: none;")

    def _animate_nav_indicator (self ,index ,instant =False ):
        ind =getattr (self ,"nav_indicator",None )
        if ind is None or not hasattr (self ,"nav_wrapper"):
            return
        self ._update_nav_indicator_color ()
        btn =self .btn_tab_dl if index ==0 else (self .btn_tab_cfg if index ==1 else None )
        from .app_utils_dialogs import run_tween ,cancel_tween ,_ease_out_cubic ,_ease_in_out_quad
        if btn is None or not self .nav_wrapper .isVisible ():
            if btn is None and not instant and ind .isVisible ()and self .nav_wrapper .isVisible ()and ind .width ()>0 :
                w0 =ind .width ()
                cx =ind .x ()+w0 /2.0
                y0 =ind .y ()

                def _collapse (v ):
                    w =max (0 ,int (round (w0 *(1.0 -v ))))
                    ind .setGeometry (int (round (cx -w /2.0 )),y0 ,w ,3 )

                def _collapse_done ():
                    ind .setVisible (False )

                run_tween (ind ,"nav_slide",240 ,_ease_in_out_quad ,_collapse ,on_done =_collapse_done ,widget =self .nav_wrapper )
            else :
                cancel_tween (ind ,"nav_slide")
                ind .setVisible (False )
            return
        pos =btn .mapTo (self .nav_wrapper ,btn .rect ().bottomLeft ())
        tx =pos .x ()
        tw =max (24 ,btn .width ())
        if hasattr (self ,"nav_line")and self .nav_line is not None :
            line_center =self .nav_line .mapTo (self .nav_wrapper ,self .nav_line .rect ().center ())
            ty =max (0 ,min (max (0 ,self .nav_wrapper .height ()-3 ),line_center .y ()-2 ))
        else :
            ty =max (0 ,pos .y ()-2 )
        if instant :
            cancel_tween (ind ,"nav_slide")
            ind .setGeometry (tx ,ty ,tw ,3 )
            ind .setVisible (True )
            ind .raise_ ()
            return
        if not ind .isVisible ():
            cx =tx +tw /2.0
            ind .setGeometry (int (round (cx )),ty ,0 ,3 )
            ind .setVisible (True )
            ind .raise_ ()

            def _expand (v ):
                if v >=1.0 :
                    ind .setGeometry (tx ,ty ,tw ,3 )
                    return
                w =max (0 ,int (round (tw *v )))
                ind .setGeometry (int (round (cx -w /2.0 )),ty ,w ,3 )

            run_tween (ind ,"nav_slide",240 ,_ease_out_cubic ,_expand ,widget =self .nav_wrapper )
            return
        sx ,sw =ind .x (),ind .width ()
        dx ,dw =tx -sx ,tw -sw
        ind .setVisible (True )
        ind .raise_ ()
        run_tween (
        ind ,
        "nav_slide",
        180 ,
        _ease_out_cubic ,
        lambda v :ind .setGeometry (int (round (sx +dx *v )),ty ,max (12 ,int (round (sw +dw *v ))),3 ),
        widget =self .nav_wrapper ,
        )

    def resizeEvent (self ,event ):
        super ().resizeEvent (event )
        if hasattr (self ,"tabs")and hasattr (self ,"_animate_nav_indicator"):
            self ._animate_nav_indicator (self .tabs .currentIndex (),instant =True )

    def _play_welcome_entrance (self ):
        if getattr (self ,"_welcome_entrance_played",False ):
            return
        self ._welcome_entrance_played =True
        from .app_utils_dialogs import run_tween ,_ease_out_cubic ,_motion_state
        if _motion_state .get ("low")or _motion_state .get ("instant")or QApplication .activeModalWidget ()is not None :
            return
        targets =[
        (getattr (self ,"lbl_welcome_title",None ),0 ),
        (getattr (self ,"lbl_welcome_intro",None ),35 ),
        (getattr (self ,"btn_welcome_cafe",None ),70 ),
        (getattr (self ,"btn_welcome_nx",None ),105 ),
        (getattr (self ,"btn_welcome_ctr",None ),140 ),
        (getattr (self ,"welcome_info_box",None ),175 ),
        ]
        for w ,delay in targets :
            if w is None or not w .isVisible ():
                continue
            eff =QGraphicsOpacityEffect (w )
            eff .setOpacity (0.4 )
            w .setGraphicsEffect (eff )

            def _launch (widget =w ,effect =eff ):
                try :
                    run_tween (
                    widget ,
                    "welcome_cascade",
                    220 ,
                    _ease_out_cubic ,
                    lambda v ,e =effect :e .setOpacity (max (0.4 ,min (1.0 ,0.4 +0.6 *v ))),
                    on_done =lambda w_obj =widget :w_obj .setGraphicsEffect (None ),
                    widget =widget ,
                    )
                except RuntimeError :
                    pass

            if delay <=0 :
                _launch ()
            else :
                QTimer .singleShot (delay ,_launch )

    def select_welcome_console (self ,console_mode ):
        self .config ["first_launch"]=False
        self .config ["console_mode"]=console_mode
        self .current_console =console_mode

        if hasattr (self ,"chk_welcome_adv")and self .chk_welcome_adv .isChecked ():
            self .config ["advanced_mode"]=True
            if hasattr (self ,"chk_adv_mode"):
                self .chk_adv_mode .setChecked (True )

        if hasattr (self ,"chk_welcome_logs")and self .chk_welcome_logs .isChecked ():
            self .config ["advanced_logs"]=True
            if hasattr (self ,"chk_adv_logs"):
                self .chk_adv_logs .setChecked (True )

        self .header_widget .setVisible (True )
        self .nav_wrapper .setVisible (True )
        self .btn_tab_credits .setVisible (True )
        if hasattr (self ,"lbl_sys_info"):
            self .lbl_sys_info .setVisible (bool (self .config .get ("advanced_logs",False )))
            self .lbl_sys_info .raise_ ()

        if hasattr (self ,"page_target_ctr"):
            self .page_target_ctr .setVisible (console_mode =="CTR")
        if hasattr (self ,"page_target_cafe"):
            self .page_target_cafe .setVisible (console_mode =="CAFE")

        mode_idx ={"NX":0 ,"CTR":1 ,"CAFE":2 }.get (console_mode ,0 )
        if hasattr (self ,"console_selector"):
            self .console_selector .blockSignals (True )
            self .console_selector .setCurrentIndex (mode_idx )
            self .console_selector .blockSignals (False )

        if hasattr (self ,"audio"):
            self .audio .play_boot (console_mode )

        self .tabs .setCurrentIndex (0 )
        self .apply_console_theme_colors ()
        self .retranslate_ui ()
        if hasattr (self ,"_update_settings_ui"):
            self ._update_settings_ui ()
        if hasattr (self ,"_update_cafe_adv_ui"):
            self ._update_cafe_adv_ui ()
        save_config (self .config )

    def setup_welcome_tab (self ):
        layout =QVBoxLayout (self .tab_welcome )
        layout .setContentsMargins (0 ,0 ,0 ,0 )

        scroll_area =QScrollArea ()
        scroll_area .setFrameShape (QFrame .Shape .NoFrame )
        scroll_area .setWidgetResizable (True )
        scroll_area .setStyleSheet ("background-color: transparent;\n"+SCROLLBAR_CSS )
        scroll_area .setVerticalScrollBarPolicy (Qt .ScrollBarPolicy .ScrollBarAsNeeded )
        scroll_area .setHorizontalScrollBarPolicy (Qt .ScrollBarPolicy .ScrollBarAlwaysOff )

        scroll_widget =QWidget ()
        scroll_widget .setStyleSheet ("background-color: transparent;")
        container_layout =QVBoxLayout (scroll_widget )
        container_layout .setContentsMargins (40 ,14 ,40 ,20 )
        container_layout .setSpacing (10 )

        top_bar_layout =QHBoxLayout ()
        top_bar_layout .setContentsMargins (0 ,0 ,0 ,0 )
        top_bar_layout .addStretch ()
        self .lbl_welcome_lang =QLabel (self .T ("lbl_lang"))
        self .lbl_welcome_lang .setStyleSheet ("font-size: 13px; font-weight: bold;")
        self .combo_welcome_lang =CustomConsoleSelector ()
        self .combo_welcome_lang .setMinimumWidth (150 )
        try :
            from .Languages .locales import available_languages ,config_code
            for lang_code ,display_name in available_languages ():
                self .combo_welcome_lang .addItem (display_name ,lang_code )
            cur_lang =config_code (self .config .get ("lang"))
            idx_w =self .combo_welcome_lang .findData (cur_lang )
            if idx_w >=0 :
                self .combo_welcome_lang .setCurrentIndex (idx_w )
        except Exception :
            pass
        self .combo_welcome_lang .currentIndexChanged .connect (self ._on_welcome_lang_changed )
        top_bar_layout .addWidget (self .lbl_welcome_lang )
        top_bar_layout .addWidget (self .combo_welcome_lang )
        container_layout .addLayout (top_bar_layout )

        self .lbl_welcome_title =QLabel (self .T ("welcome_title"))
        self .lbl_welcome_title .setStyleSheet ("font-size: 36px; font-weight: bold;")
        self .lbl_welcome_title .setAlignment (Qt .AlignmentFlag .AlignCenter )
        container_layout .addWidget (self .lbl_welcome_title )

        self .lbl_welcome_intro =QLabel (self .T ("welcome_subtitle"))
        self .lbl_welcome_intro .setAlignment (Qt .AlignmentFlag .AlignCenter )
        self .lbl_welcome_intro .setStyleSheet ("font-size: 16px; margin-bottom: 8px; color: #888888;")
        self .lbl_welcome_intro .setObjectName ("HintText")
        container_layout .addWidget (self .lbl_welcome_intro )

        btn_layout =QHBoxLayout ()
        btn_layout .setSpacing (20 )

        self .btn_welcome_cafe =WelcomeConsoleButton ("  "+self .T ("console_cafe"))
        self .btn_welcome_cafe .setObjectName ("BtnWelcomeCAFE")
        if hasattr (self ,"icon_cafe")and self .icon_cafe :
            self .btn_welcome_cafe .setIcon (self .icon_cafe )
            self .btn_welcome_cafe .setIconSize (QSize (48 ,48 ))
        self .btn_welcome_cafe .clicked .connect (lambda :self .select_welcome_console ("CAFE"))

        self .btn_welcome_nx =JoyConButton ("  "+self .T ("console_nx"))
        self .btn_welcome_nx .setObjectName ("BtnWelcomeNX")
        if hasattr (self ,"icon_nx")and self .icon_nx :
            self .btn_welcome_nx .setIcon (self .icon_nx )
            self .btn_welcome_nx .setIconSize (QSize (48 ,48 ))
        self .btn_welcome_nx .clicked .connect (lambda :self .select_welcome_console ("NX"))

        self .btn_welcome_ctr =WelcomeConsoleButton ("  "+self .T ("console_ctr"))
        self .btn_welcome_ctr .setObjectName ("BtnWelcomeCTR")
        if hasattr (self ,"icon_ctr")and self .icon_ctr :
            self .btn_welcome_ctr .setIcon (self .icon_ctr )
            self .btn_welcome_ctr .setIconSize (QSize (48 ,48 ))
        self .btn_welcome_ctr .clicked .connect (lambda :self .select_welcome_console ("CTR"))

        for btn in [self .btn_welcome_cafe ,self .btn_welcome_nx ,self .btn_welcome_ctr ]:
            btn .setCursor (QCursor (Qt .CursorShape .PointingHandCursor ))
            btn .setFixedHeight (76 )
            btn .setSizePolicy (QSizePolicy .Policy .Expanding ,QSizePolicy .Policy .Fixed )
            btn_layout .addWidget (btn )

        container_layout .addLayout (btn_layout )
        container_layout .addSpacing (10 )

        frame_info =QFrame ()
        frame_info .setObjectName ("WelcomeInfoBox")
        self .welcome_info_box =frame_info

        info_layout =QVBoxLayout (frame_info )
        info_layout .setContentsMargins (18 ,14 ,18 ,14 )
        info_layout .setSpacing (10 )

        self .lbl_welcome_info_title =QLabel (self .T ("welcome_info_title"))
        self .lbl_welcome_info_title .setObjectName ("WelcomeInfoTitle")
        self .lbl_welcome_info_title .setAlignment (Qt .AlignmentFlag .AlignLeft )

        self .lbl_welcome_info_desc =QLabel (self .T ("welcome_info_desc"))
        self .lbl_welcome_info_desc .setObjectName ("WelcomeInfoDesc")
        self .lbl_welcome_info_desc .setWordWrap (True )

        self .lbl_welcome_info_risk =QLabel (self .T ("welcome_info_risk"))
        self .lbl_welcome_info_risk .setObjectName ("WelcomeInfoRisk")
        self .lbl_welcome_info_risk .setWordWrap (True )

        info_layout .addWidget (self .lbl_welcome_info_title )
        info_layout .addWidget (self .lbl_welcome_info_desc )
        info_layout .addWidget (self .lbl_welcome_info_risk )

        container_layout .addWidget (frame_info )
        container_layout .addSpacing (10 )

        bottom_layout =QHBoxLayout ()
        bottom_layout .setSpacing (20 )

        adv_layout =QHBoxLayout ()
        self .chk_welcome_adv =QCheckBox (self .T ("chk_welcome_adv"))
        self .chk_welcome_adv .setStyleSheet ("font-size: 14px; font-weight: bold;")

        self .btn_welcome_help =QPushButton ("?")
        self .btn_welcome_help .setObjectName ("BtnWelcomeHelp")
        self .btn_welcome_help .setFixedSize (24 ,24 )
        self .btn_welcome_help .setCursor (QCursor (Qt .CursorShape .PointingHandCursor ))
        self .btn_welcome_help .setToolTip (self .T ("tooltip_welcome_adv"))

        def show_adv_warning ():
            msg_box =QMessageBox (self )
            msg_box .setWindowTitle (self .T ("msg_adv_warning_title"))
            msg_box .setText (self .T ("msg_adv_warning_desc"))
            msg_box .setIcon (QMessageBox .Icon .Warning )
            msg_box .addButton (self .T ("btn_ok"),QMessageBox .ButtonRole .AcceptRole )
            msg_box .exec ()

        self .btn_welcome_help .clicked .connect (show_adv_warning )

        adv_layout .addWidget (self .chk_welcome_adv )
        adv_layout .addWidget (self .btn_welcome_help )

        self .chk_welcome_logs =QCheckBox (self .T ("chk_welcome_logs"))

        sp =self .chk_welcome_logs .sizePolicy ()
        sp .setRetainSizeWhenHidden (True )
        self .chk_welcome_logs .setSizePolicy (sp )
        self .chk_welcome_logs .setVisible (False )

        def on_welcome_adv_toggled (checked ):
            self .chk_welcome_logs .setVisible (checked )
            if checked and hasattr (self ,"animate_widget_fade"):
                self .animate_widget_fade (self .chk_welcome_logs )
            if not checked :
                self .chk_welcome_logs .setChecked (False )

        self .chk_welcome_adv .toggled .connect (on_welcome_adv_toggled )
        adv_layout .addWidget (self .chk_welcome_logs )

        vol_layout =QHBoxLayout ()
        self .lbl_welcome_vol_icon =QLabel ()

        self .slider_welcome_vol =QSlider (Qt .Orientation .Horizontal )
        self .slider_welcome_vol .setRange (0 ,100 )
        current_vol =int (self .config .get ("volume",50 ))
        self .slider_welcome_vol .setValue (current_vol )
        self .slider_welcome_vol .setFixedWidth (150 )
        self .slider_welcome_vol .setToolTip (self .T ("lbl_volume"))

        self .lbl_welcome_vol_val =QLabel (f"{current_vol }%")
        self .lbl_welcome_vol_val .setStyleSheet ("font-size: 14px; font-weight: bold;")
        self .lbl_welcome_vol_val .setMinimumWidth (48 )
        self .lbl_welcome_vol_val .setAlignment (Qt .AlignmentFlag .AlignRight | Qt .AlignmentFlag .AlignVCenter )

        def _update_vol_icon (val =None ):
            if val is None :
                val =self .slider_welcome_vol .value ()
            theme_pref =self .config .get ("theme","auto")
            is_dark =theme_pref in ["dark","oled"]or (theme_pref =="auto"and getattr (self ,"get_effective_is_dark",lambda :False )())
            text_color ="#FFFFFF"if is_dark else "#333333"

            if val ==0 :
                svg_data =VOL_MUTE_SVG
            elif val <50 :
                svg_data =VOL_LOW_SVG
            else :
                svg_data =VOL_HIGH_SVG

            pm_vol =self .get_svg_pixmap (svg_data ,20 ,20 )if hasattr (self ,"get_svg_pixmap")else self ._get_cached_icon (svg_data ,is_dark ,text_color )[1 ]
            if not pm_vol .isNull ():
                self .lbl_welcome_vol_icon .setPixmap (pm_vol )

        self .update_welcome_vol_icon =_update_vol_icon
        self .update_welcome_vol_icon (current_vol )

        self ._pre_mute_welcome_vol =current_vol if current_vol >0 else 50

        def toggle_welcome_mute (event ):
            if event .button ()==Qt .MouseButton .LeftButton :
                if self .slider_welcome_vol .value ()>0 :
                    self ._pre_mute_welcome_vol =self .slider_welcome_vol .value ()
                    self .slider_welcome_vol .setValue (0 )
                else :
                    restored_vol =self ._pre_mute_welcome_vol if self ._pre_mute_welcome_vol >0 else 50
                    self .slider_welcome_vol .setValue (restored_vol )
                event .accept ()

        self .lbl_welcome_vol_icon .mousePressEvent =toggle_welcome_mute

        def on_vol_changed (val ):
            self .lbl_welcome_vol_val .setText (f"{val }%")
            self .config ["volume"]=val
            self .update_welcome_vol_icon (val )
            if hasattr (self ,"audio"):
                self .audio .set_global_volume (val )
            if not getattr (self ,"_is_loading_ui",False )and hasattr (self ,"trigger_auto_save"):
                self .trigger_auto_save ()

        self .slider_welcome_vol .valueChanged .connect (on_vol_changed )
        self .slider_welcome_vol .sliderReleased .connect (
        lambda :self .audio .play_test_sound ()if hasattr (self ,"audio")and hasattr (self .audio ,"play_test_sound")and self .slider_welcome_vol .value ()>0 else None
        )

        vol_layout .addWidget (self .lbl_welcome_vol_icon )
        vol_layout .addWidget (self .slider_welcome_vol )
        vol_layout .addWidget (self .lbl_welcome_vol_val )

        bottom_layout .addLayout (adv_layout )
        bottom_layout .addStretch ()
        bottom_layout .addLayout (vol_layout )

        container_layout .addLayout (bottom_layout )
        scroll_area .setWidget (scroll_widget )
        layout .addWidget (scroll_area )

    def _on_welcome_lang_changed (self ,idx ):
        if hasattr (self ,"combo_welcome_lang"):
            selected_lang =self .combo_welcome_lang .currentData ()
            if selected_lang :
                self .config ["lang"]=selected_lang
                if hasattr (self ,"combo_lang"):
                    idx_main =self .combo_lang .findData (selected_lang )
                    if idx_main >=0 :
                        self .combo_lang .blockSignals (True )
                        self .combo_lang .setCurrentIndex (idx_main )
                        self .combo_lang .blockSignals (False )
                if hasattr (self ,"trigger_auto_save"):
                    self .trigger_auto_save ()
                if hasattr (self ,"retranslate_ui"):
                    self ._smooth_retranslate ()

    def _smooth_retranslate (self ):
        if not self .isVisible ()or self .width ()<2 or self .height ()<2 :
            self .retranslate_ui ()
            return
        crossfade (self ,self .retranslate_ui ,duration =220 )

    def retranslate_ui (self ):
        try :
            mode_titles ={"NX":self .T ("title_nx"),"CTR":self .T ("title_ctr"),"CAFE":self .T ("title_cafe")}
            self .setWindowTitle (mode_titles .get (self .current_console ,self .T ("title")))
        except Exception :
            pass

        try:
            if hasattr(self, "lbl_welcome_lang"):
                self.lbl_welcome_lang.setText(self.T("lbl_lang"))
            if hasattr(self, "lbl_welcome_title"):
                self.lbl_welcome_title.setText(self.T("welcome_title"))
            if hasattr(self, "lbl_welcome_intro"):
                self.lbl_welcome_intro.setText(self.T("welcome_subtitle"))
            if hasattr(self, "btn_welcome_cafe"):
                self.btn_welcome_cafe.setText("  " + self.T("console_cafe"))
            if hasattr(self, "btn_welcome_nx"):
                self.btn_welcome_nx.setText("  " + self.T("console_nx"))
            if hasattr(self, "btn_welcome_ctr"):
                self.btn_welcome_ctr.setText("  " + self.T("console_ctr"))
            if hasattr(self, "lbl_welcome_info_title"):
                self.lbl_welcome_info_title.setText(self.T("welcome_info_title"))
            if hasattr(self, "lbl_welcome_info_desc"):
                self.lbl_welcome_info_desc.setText(self.T("welcome_info_desc"))
            if hasattr(self, "lbl_welcome_info_risk"):
                self.lbl_welcome_info_risk.setText(self.T("welcome_info_risk"))
            if hasattr(self, "chk_welcome_adv"):
                self.chk_welcome_adv.setText(self.T("chk_welcome_adv"))
            if hasattr(self, "chk_welcome_logs"):
                self.chk_welcome_logs.setText(self.T("chk_welcome_logs"))
            if hasattr(self, "btn_welcome_help"):
                self.btn_welcome_help.setToolTip(self.T("tooltip_welcome_adv"))
            if hasattr(self, "slider_welcome_vol"):
                self.slider_welcome_vol.setToolTip(self.T("lbl_volume"))
            if hasattr(self, "volume_slider"):
                self.volume_slider.setToolTip(self.T("lbl_volume"))
        except Exception:
            pass

        try :
            if hasattr (self ,"lbl_title"):
                self .refresh_title_color ()
            if hasattr (self ,"lbl_sub"):
                self .lbl_sub .setText (self .T ("subtitle"))
        except Exception :
            pass

        try :
            if hasattr (self ,"btn_tab_dl"):
                self .btn_tab_dl .setText (self .T ("tab_dl"))
            if hasattr (self ,"btn_tab_cfg"):
                self .btn_tab_cfg .setText (self .T ("tab_cfg"))
            if hasattr (self ,"btn_tab_credits"):
                self .btn_tab_credits .setText (self .T ("tab_credits"))
            if hasattr (self ,"btn_tab_restart"):
                self .btn_tab_restart .setText (" "+self .T ("btn_restart_app"))
        except Exception :
            pass

        try :
            self .update_sys_info_label ()
        except Exception :
            pass

        try :
            if hasattr (self ,"lbl_grp_target"):
                self .lbl_grp_target .setText (self .T ("grp_target"))
            if hasattr (self ,"radio_latest"):
                self .radio_latest .setText (self .T ("opt_latest"))
            if hasattr (self ,"radio_list"):
                self .radio_list .setText (self .T ("opt_list"))
            if hasattr (self ,"radio_manual"):
                self .radio_manual .setText (self .T ("opt_manual"))
            if hasattr (self ,"combo_nx_fw")and self .combo_nx_fw .count ()==1 and self .combo_nx_fw .itemData (0 )=="":
                self .combo_nx_fw .setItemText (0 ,self .T ("lbl_loading_firmwares"))
            if hasattr (self ,"lbl_list_hint"):
                self .lbl_list_hint .setText (self .T ("lbl_list_hint"))
            if hasattr (self ,"lbl_manual_hint"):
                self .lbl_manual_hint .setText (self .T ("lbl_manual_hint"))
            if hasattr (self ,"lbl_manual_hint_cafe"):
                self .lbl_manual_hint_cafe .setText (self .T ("lbl_manual_hint_cafe"))
            if hasattr (self ,"lbl_warn_cafe_downgrade"):
                self .lbl_warn_cafe_downgrade .setText (self .T ("warn_cafe_downgrade"))
            if hasattr (self ,"lbl_grp_live"):
                self .lbl_grp_live .setText (self .T ("grp_live"))
            if hasattr (self ,"btn_clear_console"):
                self .btn_clear_console .setText (self .T ("btn_clear_console"))
            if hasattr (self ,"chk_unlimited_console")and self .chk_unlimited_console is not None :
                self .chk_unlimited_console .setText (self .T ("chk_unlimited_console"))
                self .chk_unlimited_console .setToolTip (self .T ("tt_unlimited"))
        except Exception :
            pass

        try :
            if hasattr (self ,"chk_build_nsp"):
                self .chk_build_nsp .setText (self .T ("build_nsp_checkbox"))
                self .chk_build_nsp .setToolTip (self .T ("tt_build_nsp"))
            if hasattr (self ,"lbl_nx_extract"):
                self .lbl_nx_extract .setText (self .T ("chk_nx_extract"))
                self .lbl_nx_extract .setToolTip (self .T ("tt_nx_extract"))
            if hasattr (self ,"cont_nx_extract"):
                self .cont_nx_extract .setToolTip (self .T ("tt_nx_extract"))
            if hasattr (self ,"chk_nx_extract"):
                self .chk_nx_extract .setToolTip (self .T ("tt_nx_extract"))

            if hasattr(self, "btn_action"):
                if self.btn_action.objectName() == "btnWaiting" or getattr(self.btn_action, "_waiting_state", False):
                    self.btn_action.setText(self.T("btn_waiting"))
                elif getattr(self, "worker", None) and self.worker.isRunning():
                    self.btn_action.setText(self.T("btn_stop"))
                else:
                    self.btn_action.setText(self.T("btn_start"))
        except Exception :
            pass

        try :
            if hasattr (self ,"retranslate_settings_tab"):
                self .retranslate_settings_tab ()
        except Exception :
            pass

        try :
            if hasattr (self ,"lbl_cafe_part"):
                self .lbl_cafe_part .setText (self .T ("cafe_lbl_part"))
            if hasattr (self ,"radio_mlc"):
                self .radio_mlc .setText (self .T ("cafe_part_mlc"))
            if hasattr (self ,"radio_slc"):
                self .radio_slc .setText (self .T ("cafe_part_slc"))
            if hasattr (self ,"radio_both"):
                self .radio_both .setText (self .T ("cafe_part_both"))
            if hasattr (self ,"radio_vwii"):
                self .radio_vwii .setText (self .T ("cafe_part_vwii"))
            if hasattr (self ,"lbl_cafe_reg"):
                self .lbl_cafe_reg .setText (self .T ("cafe_lbl_reg"))
            if hasattr (self ,"radio_eur"):
                self .radio_eur .setText (self .T ("cafe_reg_eur"))
            if hasattr (self ,"radio_usa"):
                self .radio_usa .setText (self .T ("cafe_reg_usa"))
            if hasattr (self ,"radio_jpn"):
                self .radio_jpn .setText (self .T ("cafe_reg_jpn"))
            if hasattr (self ,"lbl_cafe_extract"):
                self .lbl_cafe_extract .setText (self .T ("chk_cafe_extract"))
            elif hasattr (self ,"chk_cafe_extract"):
                self .chk_cafe_extract .setText (self .T ("chk_cafe_extract"))
            if hasattr (self ,"lbl_cemu_layout"):
                self .lbl_cemu_layout .setText (self .T ("chk_cemu_layout"))
            elif hasattr (self ,"chk_cemu_layout"):
                self .chk_cemu_layout .setText (self .T ("chk_cemu_layout"))
            if hasattr (self ,"lbl_dolphin_layout"):
                self .lbl_dolphin_layout .setText (self .T ("chk_dolphin_layout"))
            elif hasattr (self ,"chk_dolphin_layout"):
                self .chk_dolphin_layout .setText (self .T ("chk_dolphin_layout"))
            if hasattr (self ,"lbl_wad_layout"):
                self .lbl_wad_layout .setText (self .T ("chk_wad_layout"))
                self .lbl_wad_layout .setToolTip (self .T ("tt_chk_wad_layout"))
            elif hasattr (self ,"chk_wad_layout"):
                self .chk_wad_layout .setText (self .T ("chk_wad_layout"))
            if hasattr (self ,"chk_wad_layout"):
                self .chk_wad_layout .setToolTip (self .T ("tt_chk_wad_layout"))
            if hasattr (self ,"lbl_cafe_dangerous"):
                self .lbl_cafe_dangerous .setText (self .T ("chk_cafe_dangerous"))
            elif hasattr (self ,"chk_cafe_dangerous"):
                self .chk_cafe_dangerous .setText (self .T ("chk_cafe_dangerous"))

            if hasattr (self ,"lbl_ctr_model"):
                self .lbl_ctr_model .setText (self .T ("ctr_lbl_model"))
            if hasattr (self ,"radio_old_3ds"):
                self .radio_old_3ds .setText (self .T ("ctr_model_old"))
            if hasattr (self ,"radio_new_3ds"):
                self .radio_new_3ds .setText (self .T ("ctr_model_new"))
            if hasattr (self ,"lbl_ctr_reg"):
                self .lbl_ctr_reg .setText (self .T ("ctr_lbl_reg"))
            if hasattr (self ,"radio_ctr_eur"):
                self .radio_ctr_eur .setText (self .T ("ctr_reg_eur"))
            if hasattr (self ,"radio_ctr_usa"):
                self .radio_ctr_usa .setText (self .T ("ctr_reg_usa"))
            if hasattr (self ,"radio_ctr_jpn"):
                self .radio_ctr_jpn .setText (self .T ("ctr_reg_jpn"))
            if hasattr (self ,"radio_ctr_aus"):
                self .radio_ctr_aus .setText (self .T ("ctr_reg_aus"))
            if hasattr (self ,"radio_ctr_kor"):
                self .radio_ctr_kor .setText (self .T ("ctr_reg_kor"))
            if hasattr (self ,"radio_ctr_chn"):
                self .radio_ctr_chn .setText (self .T ("ctr_reg_chn"))
            if hasattr (self ,"radio_ctr_twn"):
                self .radio_ctr_twn .setText (self .T ("ctr_reg_twn"))
            if hasattr (self ,"lbl_ctr_decrypt"):
                self .lbl_ctr_decrypt .setText (self .T ("chk_ctr_decrypt"))
            elif hasattr (self ,"chk_ctr_decrypt"):
                self .chk_ctr_decrypt .setText (self .T ("chk_ctr_decrypt"))
            if hasattr (self ,"lbl_ctr_extract"):
                self .lbl_ctr_extract .setText (self .T ("chk_ctr_extract"))
        except Exception :
            pass

        try :
            if hasattr (self ,"lbl_credits_title"):
                self .lbl_credits_title .setText (self .T ("credits_header"))
            if hasattr (self ,"lbl_credits_text"):
                self .lbl_credits_text .setText (self .T ("credits_text"))
        except Exception :
            pass

        try :
            if hasattr (self ,"console_selector"):
                self ._set_selector_item_text (0 ,self .T ("console_nx"))
                self ._set_selector_item_text (1 ,self .T ("console_ctr"))
                self ._set_selector_item_text (2 ,self .T ("console_cafe"))

            if hasattr (self ,"btn_update"):
                self .btn_update .setText (self .T ("btn_update"))
        except Exception :
            pass

        try :
            self .refresh_all_icons ()
            self .update_dl_mode_label ()
            if hasattr (self ,"update_manual_input_context"):
                self .update_manual_input_context ()
        except Exception :
            pass

        self .update ()
