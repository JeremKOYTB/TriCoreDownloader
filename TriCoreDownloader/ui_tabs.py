from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QFrame,
    QRadioButton, QScrollArea, QButtonGroup,
    QSizePolicy, QPlainTextEdit, QCheckBox, QGraphicsOpacityEffect
)
from PyQt6.QtCore import Qt
from PyQt6 .QtGui import QTextOption
from .custom_widgets import CustomConsoleSelector ,RoundedProgressBar ,BouncePushButton ,StatusSwap

SCROLLBAR_CSS ="""
QScrollArea {
    border: none;
    background: transparent;
}
QScrollBar:vertical {
    border: none;
    background: transparent;
    width: 6px;
    margin: 0px;
}
QScrollBar::handle:vertical {
    background: #80888888;
    min-height: 30px;
    border-radius: 3px;
}
QScrollBar::handle:vertical:hover {
    background: #CC888888;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    height: 0px;
    background: transparent;
}
"""

class UiTabsMixin :
    def animate_widget_fade (self ,widget ,duration =160 ):
        if widget is None or getattr (self ,"_is_loading_ui",False )or getattr (self ,"_light_console_switch",False )or not widget .isVisible ():
            return
        try :
            from .app_utils_dialogs import run_tween ,cancel_tween ,_ease_out_cubic
            cancel_tween (widget ,"widget_fade")
            effect =QGraphicsOpacityEffect (widget )
            effect .setOpacity (0.0 )
            widget .setGraphicsEffect (effect )

            def _cleanup ():
                try :
                    widget .setGraphicsEffect (None )
                except Exception :
                    pass

            run_tween (
            widget ,
            "widget_fade",
            duration ,
            _ease_out_cubic ,
            lambda v :effect .setOpacity (max (0.0 ,min (1.0 ,v ))),
            on_done =_cleanup ,
            widget =widget ,
            )
        except Exception :
            try :
                widget .setGraphicsEffect (None )
            except Exception :
                pass

    def create_wrapped_checkbox (self ,chk_obj ,text ,indent =0 ):
        chk_obj .setText ("")
        chk_obj .setFixedSize (22 ,22 )
        chk_obj .setProperty ("wrappedBox",True )
        lbl =QLabel (text )
        lbl .setWordWrap (True )

        def on_label_click (e ):
            if e .button ()==Qt .MouseButton .LeftButton :
                chk_obj .click ()
                e .accept ()

        lbl .mousePressEvent =on_label_click
        lbl .setSizePolicy (QSizePolicy .Policy .Expanding ,QSizePolicy .Policy .Minimum )
        lbl .setContentsMargins (0 ,0 ,0 ,2 )
        lbl .setMinimumHeight (max (24 ,lbl .fontMetrics ().height ()+4 ))

        chk_obj ._wrapped_label =lbl
        chk_obj .toggled .connect (self ._on_wrapped_checkbox_toggled )
        chk_obj .setText =lbl .setText
        chk_obj .text =lbl .text

        cont =QWidget ()
        cont .setSizePolicy (QSizePolicy .Policy .Expanding ,QSizePolicy .Policy .Minimum )

        lay =QHBoxLayout (cont )
        lay .setContentsMargins (indent ,0 ,0 ,0 )
        lay .setSpacing (6 )

        lbl .setAttribute (Qt .WidgetAttribute .WA_LayoutUsesWidgetRect ,True )

        lay .addWidget (chk_obj ,0 ,Qt .AlignmentFlag .AlignVCenter )
        lay .addWidget (lbl ,1 ,Qt .AlignmentFlag .AlignVCenter )

        return cont ,lbl

    def _on_wrapped_checkbox_toggled (self ,_checked =False ):
        if self .config .get ("rainbow_mode",False )and hasattr (self ,"tick_rainbow"):
            self .tick_rainbow (force =True )

    def create_card (self ,title_text ):
        card =QFrame ()
        card .setObjectName ("Card")
        layout =QVBoxLayout (card )
        layout .setContentsMargins (20 ,20 ,20 ,20 )
        layout .setSpacing (12 )

        lbl_title =QLabel (title_text )
        lbl_title .setObjectName ("CardTitle")
        layout .addWidget (lbl_title )

        return card ,layout ,lbl_title

    def update_manual_input_context (self ):
        if not hasattr (self ,"input_manual")or not hasattr (self ,"lbl_datfile_link"):
            return

        mode =getattr (self ,"current_console","NX")
        if mode =="NX":
            self .input_manual .setPlaceholderText (self .T ("ph_manual_version_nx"))
            self .lbl_datfile_link .setText (self .T ("manual_link_nx"))
        elif mode =="CAFE":
            self .input_manual .setPlaceholderText (self .T ("ph_manual_version_cafe"))
            self .lbl_datfile_link .setText (self .T ("manual_link_cafe"))
        elif mode =="CTR":
            self .input_manual .setPlaceholderText (self .T ("ph_manual_version_ctr"))
            self .lbl_datfile_link .setText (self .T ("manual_link_ctr"))

    def setup_main_tab (self ):
        layout =QHBoxLayout (self .tab_main )
        layout .setContentsMargins (16 ,16 ,16 ,16 )
        layout .setSpacing (20 )

        self .grp_target ,left_layout ,self .lbl_grp_target =self .create_card (self .T ("grp_target"))
        left_layout .setContentsMargins (20 ,14 ,7 ,22 )
        left_layout .setSpacing (10 )
        self .lbl_grp_target .setFixedHeight (30 )
        self .scroll_area =QScrollArea ()
        self .scroll_area .setWidgetResizable (True )
        self .scroll_area .setHorizontalScrollBarPolicy (Qt .ScrollBarPolicy .ScrollBarAlwaysOff )
        self .scroll_area .setStyleSheet (SCROLLBAR_CSS +"QScrollBar::handle:vertical:disabled { background: transparent; }")
        self .scroll_area .setVerticalScrollBarPolicy (Qt .ScrollBarPolicy .ScrollBarAlwaysOn )
        left_bar =self .scroll_area .verticalScrollBar ()
        left_bar .setEnabled (False )
        left_bar .rangeChanged .connect (lambda low ,high :left_bar .setEnabled (high >low ))

        self .scroll_content =QWidget ()
        self .scroll_layout =QVBoxLayout (self .scroll_content )
        self .scroll_content .setStyleSheet ("background: transparent;")

        self .scroll_layout .setContentsMargins (0 ,0 ,7 ,0 )
        self .scroll_layout .setSpacing (8 )

        self .radio_group =QButtonGroup (self )
        self .radio_latest =QRadioButton (self .T ("opt_latest"))
        self .radio_latest .setChecked (True )
        self .radio_list =QRadioButton (self .T ("opt_list"))
        self .radio_manual =QRadioButton (self .T ("opt_manual"))

        self .list_input_container =QWidget ()
        list_layout =QVBoxLayout (self .list_input_container )
        list_layout .setContentsMargins (0 ,0 ,0 ,0 )
        list_layout .setSpacing (4 )

        self .combo_nx_fw =CustomConsoleSelector ()
        self .combo_nx_fw .setCentered (True )
        self .combo_nx_fw .setMinimumHeight (36 )
        self .combo_nx_fw .setSizePolicy (QSizePolicy .Policy .Expanding ,QSizePolicy .Policy .Fixed )
        self .combo_nx_fw .addItem (self .T ("lbl_loading_firmwares"),user_data ="")

        self .lbl_list_hint =QLabel (self .T ("lbl_list_hint"))
        self .lbl_list_hint .setObjectName ("HintText")
        self .lbl_list_hint .setWordWrap (True )
        self .lbl_list_hint .setSizePolicy (QSizePolicy .Policy .Preferred ,QSizePolicy .Policy .Maximum )
        self .lbl_list_hint .setStyleSheet ("padding-left: 2px; margin-top: 4px; margin-bottom: 4px; line-height: 1.4;")

        self .combo_cafe_fw =CustomConsoleSelector ()
        self .combo_cafe_fw .setCentered (True )
        self .combo_cafe_fw .setMinimumHeight (36 )
        self .combo_cafe_fw .setSizePolicy (QSizePolicy .Policy .Expanding ,QSizePolicy .Policy .Fixed )
        self .combo_cafe_fw .setVisible (False )

        list_layout .addWidget (self .combo_nx_fw )
        list_layout .addWidget (self .combo_cafe_fw )
        list_layout .addWidget (self .lbl_list_hint )
        self .list_input_container .setVisible (False )

        self .manual_input_container =QWidget ()
        manual_layout =QVBoxLayout (self .manual_input_container )
        manual_layout .setContentsMargins (0 ,0 ,0 ,0 )
        manual_layout .setSpacing (4 )

        self .input_manual =QLineEdit ()
        self .input_manual .setMinimumHeight (36 )

        self .lbl_manual_hint =QLabel (self .T ("lbl_manual_hint"))
        self .lbl_manual_hint .setObjectName ("HintText")
        self .lbl_manual_hint .setOpenExternalLinks (True )
        self .lbl_manual_hint .setWordWrap (True )
        self .lbl_manual_hint .setSizePolicy (QSizePolicy .Policy .Preferred ,QSizePolicy .Policy .Maximum )
        self .lbl_manual_hint .setStyleSheet ("padding-left: 2px; margin-top: 4px; margin-bottom: 2px; line-height: 1.4;")

        self .lbl_datfile_link =QLabel ("")
        self .lbl_datfile_link .setObjectName ("HintText")
        self .lbl_datfile_link .setOpenExternalLinks (True )
        self .lbl_datfile_link .setWordWrap (True )
        self .lbl_datfile_link .setSizePolicy (QSizePolicy .Policy .Preferred ,QSizePolicy .Policy .Maximum )
        self .lbl_datfile_link .setStyleSheet ("padding-left: 2px; margin-bottom: 8px; line-height: 1.4;")

        manual_layout .addWidget (self .input_manual )
        manual_layout .addWidget (self .lbl_manual_hint )
        manual_layout .addWidget (self .lbl_datfile_link )

        self .manual_input_container .setVisible (False )

        def update_target_containers ():
            is_manual =self .radio_manual .isChecked ()
            is_list =self .radio_list .isChecked ()
            if hasattr (self ,"manual_input_container"):
                was_manual_vis =self .manual_input_container .isVisible ()
                self .manual_input_container .setVisible (is_manual )
                if is_manual and not was_manual_vis :
                    self .animate_widget_fade (self .manual_input_container )
            if hasattr (self ,"list_input_container"):
                was_list_vis =self .list_input_container .isVisible ()
                self .list_input_container .setVisible (is_list )
                if is_list and not was_list_vis :
                    self .animate_widget_fade (self .list_input_container )
            if is_manual :
                self .update_manual_input_context ()

        self .radio_latest .toggled .connect (lambda c :update_target_containers ()if c else None )
        self .radio_list .toggled .connect (lambda c :update_target_containers ()if c else None )
        self .radio_manual .toggled .connect (lambda c :update_target_containers ()if c else None )

        self .radio_group .addButton (self .radio_latest )
        self .radio_group .addButton (self .radio_list )
        self .radio_group .addButton (self .radio_manual )

        self .scroll_layout .addWidget (self .radio_latest )
        self .scroll_layout .addWidget (self .radio_list )
        self .scroll_layout .addWidget (self .list_input_container )
        self .scroll_layout .addWidget (self .radio_manual )
        self .scroll_layout .addWidget (self .manual_input_container )

        self .chk_build_nsp =QCheckBox (self .T ("build_nsp_checkbox"))
        self .chk_build_nsp .setToolTip (self .T ("tt_build_nsp"))
        self .chk_build_nsp .setVisible (False )
        if hasattr (self ,"config"):
            self .chk_build_nsp .setChecked (bool (self .config .get ("build_nsp",False )))

        def on_build_nsp_toggled (checked ):
            if getattr (self ,"_is_loading_ui",False ):
                return
            if hasattr (self ,"config"):
                self .config ["build_nsp"]=bool (checked )
            if hasattr (self ,"trigger_auto_save"):
                self .trigger_auto_save ()

        self .chk_build_nsp .toggled .connect (on_build_nsp_toggled )

        self .scroll_layout .addWidget (self .chk_build_nsp ,0 ,Qt .AlignmentFlag .AlignLeft )

        self .chk_nx_extract =QCheckBox ()
        self .cont_nx_extract ,self .lbl_nx_extract =self .create_wrapped_checkbox (self .chk_nx_extract ,self .T ("chk_nx_extract"))
        self .chk_nx_extract .setToolTip (self .T ("tt_nx_extract"))
        self .lbl_nx_extract .setToolTip (self .T ("tt_nx_extract"))
        self .cont_nx_extract .setToolTip (self .T ("tt_nx_extract"))
        self .cont_nx_extract .setVisible (False )
        if hasattr (self ,"config"):
            self .chk_nx_extract .setChecked (bool (self .config .get ("nx_extract",False )))

        def on_nx_extract_toggled (checked ):
            if getattr (self ,"_is_loading_ui",False ):
                return
            if hasattr (self ,"config"):
                self .config ["nx_extract"]=bool (checked )
            if hasattr (self ,"trigger_auto_save"):
                self .trigger_auto_save ()

        self .chk_nx_extract .toggled .connect (on_nx_extract_toggled )

        self .scroll_layout .addWidget (self .cont_nx_extract )
        self .scroll_layout .setAlignment (Qt .AlignmentFlag .AlignTop )

        self .scroll_area .setWidget (self .scroll_content )
        left_layout .addWidget (self .scroll_area )

        self .btn_action =BouncePushButton (self .T ("btn_start"))
        self .btn_action .setObjectName ("btnDownload")
        self .btn_action .setCursor (Qt .CursorShape .PointingHandCursor )
        if hasattr (self ,"toggle_download"):
            self .btn_action .clicked .connect (self .toggle_download )
        action_row =QHBoxLayout ()
        action_row .setContentsMargins (0 ,0 ,13 ,0 )
        action_row .addWidget (self .btn_action )
        left_layout .addLayout (action_row )

        self .grp_live ,right_layout ,self .lbl_grp_live =self .create_card (self .T ("grp_live"))
        right_layout .removeWidget (self .lbl_grp_live )
        right_layout .setContentsMargins (20 ,14 ,20 ,20 )
        right_layout .setSpacing (10 )
        self .lbl_grp_live .setFixedHeight (30 )

        live_header =QHBoxLayout ()

        left_container =QWidget ()
        left_lay =QHBoxLayout (left_container )
        left_lay .setContentsMargins (0 ,0 ,0 ,0 )
        left_lay .addWidget (self .lbl_grp_live )
        left_lay .addStretch (1 )

        self .lbl_dl_mode =QLabel ()
        self .lbl_dl_mode .setObjectName ("HintText")
        self .lbl_dl_mode .setStyleSheet ("font-weight: 600;")
        self .lbl_transfer_stats =QLabel ()
        self .lbl_transfer_stats .setObjectName ("HintText")
        center_container =StatusSwap (self .lbl_dl_mode ,self .lbl_transfer_stats )
        self .stats_swap =center_container

        self .right_container =QWidget ()
        self .right_lay =QHBoxLayout (self .right_container )
        self .right_lay .setContentsMargins (0 ,0 ,0 ,0 )
        self .right_lay .addStretch (1 )

        self .btn_clear_console =QPushButton (self .T ("btn_clear_console"))
        self .btn_clear_console .setCursor (Qt .CursorShape .PointingHandCursor )
        self .btn_clear_console .setStyleSheet ("QPushButton { padding: 3px 14px 5px 14px; min-height: 20px; }")
        self .right_lay .addWidget (self .btn_clear_console )

        live_header .addWidget (left_container ,1 )
        live_header .addWidget (center_container ,1 ,Qt .AlignmentFlag .AlignCenter )
        live_header .addWidget (self .right_container ,1 )

        right_layout .insertLayout (0 ,live_header )

        progress_layout =QHBoxLayout ()
        progress_layout .setContentsMargins (0 ,0 ,0 ,0 )
        progress_layout .setSpacing (8 )

        self .lbl_progress_pct =QLabel ("0%")
        self .lbl_progress_pct .setMinimumWidth (38 )
        self .lbl_progress_pct .setAlignment (Qt .AlignmentFlag .AlignCenter )
        self .lbl_progress_pct .setStyleSheet ("font-weight: bold;")

        self .progress_bar =RoundedProgressBar ()
        self .progress_bar .setValue (0 )
        self .progress_bar .setTextVisible (False )
        self .progress_bar .setFixedHeight (8 )

        progress_layout .addWidget (self .lbl_progress_pct ,0 ,Qt .AlignmentFlag .AlignVCenter )
        progress_layout .addWidget (self .progress_bar ,1 ,Qt .AlignmentFlag .AlignVCenter )
        right_layout .addLayout (progress_layout )

        self .console =QPlainTextEdit ()
        self .console .setReadOnly (True )
        self .console .setUndoRedoEnabled (False )
        self .console .setLineWrapMode (QPlainTextEdit .LineWrapMode .WidgetWidth )
        self .console .setWordWrapMode (QTextOption .WrapMode .WrapAtWordBoundaryOrAnywhere )
        self .console .document ().setMaximumBlockCount (1000 )
        right_layout .addWidget (self .console )

        self .btn_clear_console .clicked .connect (self .console .clear )

        layout .addWidget (self .grp_target ,1 )
        layout .addWidget (self .grp_live ,2 )

        self .update_dl_mode_label ()
        self .update_manual_input_context ()

    def setup_credits_tab (self ):
        layout =QVBoxLayout (self .tab_credits )
        layout .setContentsMargins (16 ,16 ,16 ,16 )

        self .grp_credits ,credits_layout ,self .lbl_credits_title =self .create_card (self .T ("credits_header"))

        scroll =QScrollArea ()
        scroll .setWidgetResizable (True )
        scroll .setFrameShape (QFrame .Shape .NoFrame )
        scroll .setHorizontalScrollBarPolicy (Qt .ScrollBarPolicy .ScrollBarAlwaysOff )
        scroll .setStyleSheet (SCROLLBAR_CSS )

        scroll_content =QWidget ()
        scroll_content .setStyleSheet ("background: transparent;")

        scroll_layout =QVBoxLayout (scroll_content )
        scroll_layout .setContentsMargins (0 ,0 ,8 ,0 )

        self .lbl_credits_text =QLabel (self .T ("credits_text"))
        self .lbl_credits_text .setWordWrap (True )
        self .lbl_credits_text .setOpenExternalLinks (True )
        self .lbl_credits_text .setObjectName ("DialogText")
        self .lbl_credits_text .setTextFormat (Qt .TextFormat .RichText )

        scroll_layout .addWidget (self .lbl_credits_text )
        scroll_layout .addStretch ()

        scroll .setWidget (scroll_content )
        credits_layout .addWidget (scroll )
        layout .addWidget (self .grp_credits )
