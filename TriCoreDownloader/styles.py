import re
import sys
from PyQt6.QtGui import QPalette, QColor
from PyQt6.QtCore import Qt
if sys.platform == "darwin":
    BASE_FONT = "\".AppleSystemUIFont\", \"Helvetica Neue\", sans-serif"
    MONO_FONT = "Menlo, monospace"
    FS_HINT = "10.5pt"
    FS_BASE = "12pt"
    FS_BTN = "13pt"
    FS_TITLE = "14pt"
    FS_MONO = "11.5pt"
    FW_SEMI = "600"
    FS_W_TITLE = "18px"
    FS_W_DESC = "14px"
    FS_W_RISK = "13px"
    FS_W_BTN = "20px"
elif sys.platform == "win32":
    BASE_FONT = "\"Segoe UI\", \"Roboto\", sans-serif"
    MONO_FONT = "Consolas, monospace"
    FS_HINT = "9pt"
    FS_BASE = "10pt"
    FS_BTN = "11pt"
    FS_TITLE = "12pt"
    FS_MONO = "9pt"
    FW_SEMI = "600"
    FS_W_TITLE = "18px"
    FS_W_DESC = "14px"
    FS_W_RISK = "13px"
    FS_W_BTN = "20px"
else:
    BASE_FONT = "\"Noto Sans\", \"Ubuntu\", \"DejaVu Sans\", sans-serif"
    MONO_FONT = "Monospace, monospace"
    FS_HINT = "8pt"
    FS_BASE = "9pt"
    FS_BTN = "10pt"
    FS_TITLE = "11pt"
    FS_MONO = "9pt"
    FW_SEMI = "500"
    FS_W_TITLE = "16px"
    FS_W_DESC = "13px"
    FS_W_RISK = "12px"
    FS_W_BTN = "18px"

_PALETTE_LIGHT = {
    "text": "#212529",
    "menu_bg": "#FFFFFF",
    "border": "#CED4DA",
    "sel": "#E9ECEF",
    "dis_fg": "#ADB5BD",
    "dis_bg": "#E9ECEF",
    "dis_border": "#DEE2E6",
    "sb": "#CED4DA",
    "sbh": "#ADB5BD",
}
_PALETTE_DARK = {
    "text": "#E8E8E8",
    "menu_bg": "#4A4A54",
    "border": "#555560",
    "sel": "#5A5A66",
    "dis_fg": "#8A8A95",
    "dis_bg": "#42424C",
    "dis_border": "#555560",
    "sb": "#5A5A66",
    "sbh": "#70707D",
}
_PALETTE_OLED = {
    "text": "#E0E0E0",
    "menu_bg": "#000000",
    "border": "#333333",
    "sel": "#111111",
    "dis_fg": "#424242",
    "dis_bg": "#0A0A0A",
    "dis_border": "#212121",
    "sb": "#333333",
    "sbh": "#424242",
}


def _common_rules(p):
    return f"""
QPushButton:disabled {{ background-color: {p["dis_bg"]}; color: {p["dis_fg"]}; border: 1px solid {p["dis_border"]}; }}
QLineEdit:disabled, QComboBox:disabled {{ background-color: {p["dis_bg"]}; color: {p["dis_fg"]}; border: 1px solid {p["dis_border"]}; }}
QCheckBox:disabled, QRadioButton:disabled, QLabel:disabled {{ color: {p["dis_fg"]}; }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ border: 2px solid {p["dis_fg"]}; }}
QScrollBar:horizontal {{ background-color: transparent; height: 10px; margin: 0px; }}
QScrollBar::handle:horizontal {{ background-color: {p["sb"]}; border-radius: 5px; min-width: 24px; }}
QScrollBar::handle:horizontal:hover {{ background-color: {p["sbh"]}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0px; height: 0px; background: transparent; border: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QMenu {{ background-color: {p["menu_bg"]}; color: {p["text"]}; border: 1px solid {p["border"]}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 8px; }}
QMenu::icon {{ left: 8px; }}
QMenu::item:selected {{ background-color: {p["sel"]}; color: {p["text"]}; }}
QMenu::item:disabled {{ color: {p["dis_fg"]}; }}
QMenu::separator {{ height: 1px; background: {p["border"]}; margin: 4px 8px; }}
"""

STYLESHEET_LIGHT = f"""
QMainWindow, QDialog {{ background-color: #F8F9FA; }}
QWidget {{ color: #212529; font-family: {BASE_FONT}; font-size: {FS_BASE}; }}
QLabel {{ color: #212529; }}
QFrame#NavLine {{ border: none; border-top: 1px solid #DEE2E6; margin: 0px; padding: 0px; }}
QPushButton#NavTab {{ background-color: transparent; color: #6C757D; padding: 8px 24px; font-weight: {FW_SEMI}; font-size: {FS_BASE}; border: none; border-bottom: 3px solid transparent; border-radius: 0px; outline: none; }}
QPushButton#NavTab:checked {{ color: #7E57C2; border-bottom: 3px solid transparent; }}
QPushButton#NavTab:hover:!checked {{ color: #495057; }}
QPushButton#BtnCredits {{ background-color: transparent; color: #6C757D; padding: 4px 8px; font-weight: {FW_SEMI}; font-size: {FS_HINT}; border: none; outline: none; }}
QPushButton#BtnCredits:checked {{ color: #7E57C2; }}
QPushButton#BtnCredits:hover:!checked {{ color: #495057; }}
QFrame#Card {{ background-color: #FFFFFF; border-radius: 8px; border: 1px solid #DEE2E6; }}
QLabel#CardTitle {{ color: #212529; font-size: {FS_TITLE}; font-weight: 700; padding-bottom: 4px; }}
QLabel#DialogText {{ font-size: {FS_BASE}; color: #212529; line-height: 1.5; }}
QLabel#HintText {{ font-size: {FS_HINT}; color: #6C757D; }}
QFrame#SeparatorLine {{ border: none; border-top: 1px solid #CED4DA; margin: 4px 0px; }}
QRadioButton, QCheckBox {{ font-size: {FS_BASE}; color: #212529; spacing: 8px; padding: 3px 2px 3px 2px; }}
QCheckBox[wrappedBox="true"] {{ padding: 1px 2px 3px 2px; }}
QCheckBox[wrappedBox="true"]::indicator {{ margin-top: 1px; }}
QRadioButton:checked {{ color: #7E57C2; font-weight: {FW_SEMI}; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 2px solid #ADB5BD; background-color: transparent; margin-top: 2px; }}
QRadioButton::indicator:unchecked:hover {{ border: 2px solid #7E57C2; }}
QRadioButton::indicator::checked {{ border: 2px solid #ADB5BD; background-color: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 #7E57C2, stop:0.55 #7E57C2, stop:0.65 transparent); }}
QCheckBox::indicator {{ width: 14px; height: 14px; border-radius: 4px; border: 2px solid #ADB5BD; background-color: transparent; margin-top: 2px; }}
QCheckBox::indicator:unchecked:hover {{ border: 2px solid #7E57C2; }}
QCheckBox::indicator:checked {{ background-color: #7E57C2; border: 2px solid #7E57C2; image: url("data:image/svg+xml;charset=utf-8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23FFFFFF' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpolyline points='20 6 9 17 4 12'/%3E%3C/svg%3E"); }}
QLineEdit, QComboBox {{ background-color: #F8F9FA; border: 1px solid #CED4DA; border-radius: 8px; padding: 7px 12px 9px 12px; color: #212529; font-size: {FS_BASE}; min-height: 20px; }}
QComboBox {{ combobox-popup: 0; }}
QLineEdit:focus, QComboBox:focus {{ border: 1px solid #7E57C2; background-color: #FFFFFF; }}
QLineEdit:read-only {{ background-color: #E9ECEF; color: #495057; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background-color: #FFFFFF; color: #212529; selection-background-color: #E9ECEF; selection-color: #212529; border: 1px solid #CED4DA; border-radius: 8px; outline: none; }}
QComboBox QAbstractItemView::item {{ padding: 6px 10px; min-height: 24px; }}
QPushButton {{ background-color: #E9ECEF; color: #212529; border-radius: 8px; padding: 7px 16px 9px 16px; font-weight: {FW_SEMI}; border: 1px solid #CED4DA; min-height: 20px; }}
QPushButton:hover {{ background-color: #DEE2E6; }}
QPushButton:pressed {{ background-color: #7E57C2; color: #FFFFFF; border: 1px solid #7E57C2; }}

QPushButton#ConsoleSelector, QPushButton#btnHeader,
QPushButton#BtnUpdateApp, QPushButton#btnUpdateApp,
QPushButton#BtnCheckUpdate, QPushButton#btnCheckUpdate,
QPushButton#BtnUpdate, QPushButton#btnUpdate,
QPushButton#BtnAppUpdate, QPushButton#btnAppUpdate {{
    background-color: #FFFFFF;
    border: 1px solid #CED4DA;
    border-radius: 8px;
    padding: 8px 16px;
    color: #212529;
    text-align: left;
    font-weight: {FW_SEMI};
    font-size: {FS_BTN};
    min-height: 34px;
}}
QPushButton#ConsoleSelector:hover, QPushButton#btnHeader:hover,
QPushButton#BtnUpdateApp:hover, QPushButton#btnUpdateApp:hover,
QPushButton#BtnCheckUpdate:hover, QPushButton#btnCheckUpdate:hover,
QPushButton#BtnUpdate:hover, QPushButton#btnUpdate:hover,
QPushButton#BtnAppUpdate:hover, QPushButton#btnAppUpdate:hover {{
    background-color: #F8F9FA;
    border: 1px solid #7E57C2;
}}

QMenu#ConsoleCustomMenu {{
    background-color: #FFFFFF;
    border: 1px solid #CED4DA;
    border-radius: 8px;
    padding: 4px;
    icon-size: 24px;
}}
QMenu#ConsoleCustomMenu::item {{
    padding: 10px 16px 10px 18px;
    color: #212529;
    border-radius: 8px;
    font-size: {FS_BTN};
    font-weight: 500;
    min-height: 28px;
}}
QMenu#ConsoleCustomMenu::item:selected {{
    background-color: #E9ECEF;
    color: #212529;
}}
QMenu#ConsoleCustomMenu::icon {{
    left: 12px;
}}

#btnDownload, #btnHeader {{ background-color: #7E57C2; color: #FFFFFF; font-size: {FS_BTN}; font-weight: {FW_SEMI}; padding: 8px 16px; min-height: 34px; border-radius: 8px; border: none; }}
#btnDownload:hover, #btnHeader:hover {{ background-color: #512DA8; }}
#btnDownload:disabled, #btnHeader:disabled {{ background-color: #E9ECEF; color: #ADB5BD; border: none; }}
#btnEulaOk {{ background-color: #7E57C2; color: #FFFFFF; font-size: {FS_BASE}; font-weight: {FW_SEMI}; padding: 8px 24px; min-height: 20px; border-radius: 8px; border: none; }}
#btnEulaOk:hover {{ background-color: #512DA8; }}
#btnEulaCancel {{ background-color: transparent; color: #DC3545; border: 1px solid #DC3545; border-radius: 8px; padding: 8px 20px; font-size: {FS_BASE}; font-weight: {FW_SEMI}; min-height: 20px; outline: none; }}
#btnEulaCancel:hover {{ background-color: #F8D7DA; }}
#btnStop {{ background-color: #DC3545; color: #FFFFFF; font-size: {FS_BTN}; font-weight: {FW_SEMI}; padding: 8px 16px; min-height: 34px; border-radius: 8px; border: none; }}
#btnStop:hover {{ background-color: #C82333; }}
#btnWaiting {{ background-color: #E0A800; color: #212529; font-size: {FS_BTN}; font-weight: {FW_SEMI}; padding: 8px 16px; min-height: 34px; border-radius: 8px; border: none; }}
#btnWaiting:disabled {{ background-color: #E0A800; color: #212529; border: none; }}
#btnReset {{ background-color: transparent; color: #DC3545; border: 1px solid #DC3545; border-radius: 8px; padding: 8px 16px; font-size: {FS_BTN}; font-weight: {FW_SEMI}; min-height: 34px; outline: none; }}
#btnReset:hover {{ background-color: #F8D7DA; }}
#btnReset:disabled {{ color: #ADB5BD; border-color: #ADB5BD; background-color: transparent; }}
#btnActionDialog {{ background-color: #7E57C2; color: #FFFFFF; border-radius: 8px; font-weight: {FW_SEMI}; font-size: {FS_BTN}; padding: 8px 16px; min-height: 34px; border: none; }}

QTextEdit, QTextEdit:focus, QTextEdit:read-only, QTextEdit:disabled,
QPlainTextEdit, QPlainTextEdit:focus, QPlainTextEdit:read-only, QPlainTextEdit:disabled {{ background-color: #FFFFFF; border: 1px solid #CED4DA; color: #495057; font-family: {MONO_FONT}; font-size: {FS_MONO}; border-radius: 8px; padding: 8px; }}
QScrollBar:vertical {{ background-color: transparent; width: 10px; margin: 0px; }}
QScrollBar::handle:vertical {{ background-color: #CED4DA; border-radius: 5px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background-color: #ADB5BD; }}
QScrollArea {{ border: none; background-color: transparent; }}
QScrollArea > QWidget > QWidget {{ background-color: transparent; }}
QProgressBar {{ background-color: #E9ECEF; border: none; border-radius: 4px; text-align: center; max-height: 8px; }}
QProgressBar::chunk {{ background-color: #7E57C2; border-radius: 4px; }}
QToolTip {{ color: #ffffff; background-color: #2a2a2a; border: 1px solid #555555; border-radius: 4px; padding: 4px; }}
QFrame#WelcomeInfoBox {{ background-color: #E9ECEF; border: 1px solid #CED4DA; border-radius: 12px; }}
QLabel#WelcomeInfoTitle {{ font-size: {FS_W_TITLE}; font-weight: bold; color: #212529; border: none; background-color: transparent; }}
QLabel#WelcomeInfoDesc {{ font-size: {FS_W_DESC}; color: #212529; border: none; background-color: transparent; }}
QLabel#WelcomeInfoRisk {{ font-size: {FS_W_RISK}; color: #D32F2F; font-weight: bold; border: none; background-color: transparent; }}
QPushButton#BtnWelcomeHelp {{ border-radius: 12px; background-color: #E9ECEF; color: #212529; padding: 0px; font-weight: bold; border: 1px solid #CED4DA; }}
QPushButton#BtnWelcomeHelp:hover {{ background-color: #DEE2E6; }}
QPushButton#BtnWelcomeNX, QPushButton#BtnWelcomeCTR, QPushButton#BtnWelcomeCAFE {{ font-size: {FS_W_BTN}; font-weight: bold; border-radius: 12px; background-color: #FFFFFF; color: #212529; border: 1px solid #CED4DA; padding: 8px 16px; }}
QPushButton#BtnWelcomeNX:hover {{ background-color: #F8F9FA; border: 2px solid transparent; padding: 7px 15px; }}
QPushButton#BtnWelcomeCTR:hover {{ background-color: #F8F9FA; border: 2px solid #CE181E; padding: 7px 15px; }}
QPushButton#BtnWelcomeCAFE:hover {{ background-color: #F8F9FA; border: 2px solid #009AC7; padding: 7px 15px; }}
QSlider::groove:horizontal {{ border: 1px solid #CED4DA; height: 6px; background: #E9ECEF; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: #7E57C2; border: none; width: 14px; height: 14px; margin: -4px 0; border-radius: 7px; }}
QSlider::handle:horizontal:hover {{ background: #512DA8; }}
QSlider::sub-page:horizontal {{ background: #7E57C2; border-radius: 3px; }}
QSlider::add-page:horizontal {{ background: #E9ECEF; border-radius: 3px; }}
"""

STYLESHEET_DARK = f"""
QMainWindow, QDialog {{ background-color: #3C3C44; }}
QWidget {{ color: #E8E8E8; font-family: {BASE_FONT}; font-size: {FS_BASE}; }}
QLabel {{ color: #E8E8E8; }}
QFrame#NavLine {{ border: none; border-top: 1px solid #555560; margin: 0px; padding: 0px; }}
QPushButton#NavTab {{ background-color: transparent; color: #B0B0B8; padding: 8px 24px; font-weight: {FW_SEMI}; font-size: {FS_BASE}; border: none; border-bottom: 3px solid transparent; border-radius: 0px; outline: none; }}
QPushButton#NavTab:checked {{ color: #C4A1FF; border-bottom: 3px solid transparent; }}
QPushButton#NavTab:hover:!checked {{ color: #FFFFFF; }}
QPushButton#BtnCredits {{ background-color: transparent; color: #B0B0B8; padding: 4px 8px; font-weight: {FW_SEMI}; font-size: {FS_HINT}; border: none; outline: none; }}
QPushButton#BtnCredits:checked {{ color: #C4A1FF; }}
QPushButton#BtnCredits:hover:!checked {{ color: #FFFFFF; }}
QFrame#Card {{ background-color: #4A4A54; border-radius: 8px; border: 1px solid #555560; }}
QLabel#CardTitle {{ color: #FFFFFF; font-size: {FS_TITLE}; font-weight: 700; padding-bottom: 4px; }}
QLabel#DialogText {{ font-size: {FS_BASE}; color: #E8E8E8; line-height: 1.5; }}
QLabel#HintText {{ font-size: {FS_HINT}; color: #C0C0C8; }}
QFrame#SeparatorLine {{ border: none; border-top: 1px solid #555560; margin: 4px 0px; }}
QRadioButton, QCheckBox {{ font-size: {FS_BASE}; color: #E8E8E8; spacing: 8px; padding: 3px 2px 3px 2px; }}
QCheckBox[wrappedBox="true"] {{ padding: 1px 2px 3px 2px; }}
QCheckBox[wrappedBox="true"]::indicator {{ margin-top: 1px; }}
QRadioButton:checked {{ color: #C4A1FF; font-weight: {FW_SEMI}; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 2px solid #8A8A95; background-color: transparent; margin-top: 2px; }}
QRadioButton::indicator:unchecked:hover {{ border: 2px solid #C4A1FF; }}
QRadioButton::indicator::checked {{ border: 2px solid #8A8A95; background-color: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 #C4A1FF, stop:0.55 #C4A1FF, stop:0.65 transparent); }}
QCheckBox::indicator {{ width: 14px; height: 14px; border-radius: 4px; border: 2px solid #8A8A95; background-color: transparent; margin-top: 2px; }}
QCheckBox::indicator:unchecked:hover {{ border: 2px solid #C4A1FF; }}
QCheckBox::indicator:checked {{ background-color: #C4A1FF; border: 2px solid #C4A1FF; image: url("data:image/svg+xml;charset=utf-8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%232B2B30' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpolyline points='20 6 9 17 4 12'/%3E%3C/svg%3E"); }}
QLineEdit, QComboBox {{ background-color: #32323A; border: 1px solid #555560; border-radius: 8px; padding: 7px 12px 9px 12px; color: #E8E8E8; font-size: {FS_BASE}; min-height: 20px; }}
QComboBox {{ combobox-popup: 0; }}
QLineEdit:focus, QComboBox:focus {{ border: 1px solid #C4A1FF; background-color: #3C3C44; }}
QLineEdit:read-only {{ background-color: #42424C; color: #C0C0C8; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background-color: #4A4A54; color: #E8E8E8; selection-background-color: #5A5A66; selection-color: #FFFFFF; border: 1px solid #555560; border-radius: 8px; outline: none; }}
QComboBox QAbstractItemView::item {{ padding: 6px 10px; min-height: 24px; }}
QPushButton {{ background-color: #555560; color: #E8E8E8; border-radius: 8px; padding: 7px 16px 9px 16px; font-weight: {FW_SEMI}; border: 1px solid #626270; min-height: 20px; }}
QPushButton:hover {{ background-color: #626270; }}
QPushButton:pressed {{ background-color: #C4A1FF; color: #2B2B30; border: 1px solid #C4A1FF; }}

QPushButton#ConsoleSelector, QPushButton#btnHeader,
QPushButton#BtnUpdateApp, QPushButton#btnUpdateApp,
QPushButton#BtnCheckUpdate, QPushButton#btnCheckUpdate,
QPushButton#BtnUpdate, QPushButton#btnUpdate,
QPushButton#BtnAppUpdate, QPushButton#btnAppUpdate {{
    background-color: #32323A;
    border: 1px solid #555560;
    border-radius: 8px;
    padding: 8px 16px;
    color: #E8E8E8;
    text-align: left;
    font-weight: {FW_SEMI};
    font-size: {FS_BTN};
    min-height: 34px;
}}
QPushButton#ConsoleSelector:hover, QPushButton#btnHeader:hover,
QPushButton#BtnUpdateApp:hover, QPushButton#btnUpdateApp:hover,
QPushButton#BtnCheckUpdate:hover, QPushButton#btnCheckUpdate:hover,
QPushButton#BtnUpdate:hover, QPushButton#btnUpdate:hover,
QPushButton#BtnAppUpdate:hover, QPushButton#btnAppUpdate:hover {{
    background-color: #3C3C44;
    border: 1px solid #C4A1FF;
}}

QMenu#ConsoleCustomMenu {{
    background-color: #32323A;
    border: 1px solid #555560;
    border-radius: 8px;
    padding: 4px;
    icon-size: 24px;
}}
QMenu#ConsoleCustomMenu::item {{
    padding: 10px 16px 10px 18px;
    color: #E8E8E8;
    border-radius: 8px;
    font-size: {FS_BTN};
    font-weight: 500;
    min-height: 28px;
}}
QMenu#ConsoleCustomMenu::item:selected {{
    background-color: #4A4A54;
    color: #FFFFFF;
}}
QMenu#ConsoleCustomMenu::icon {{
    left: 12px;
}}

#btnDownload, #btnHeader {{ background-color: #C4A1FF; color: #2B2B30; font-size: {FS_BTN}; font-weight: {FW_SEMI}; padding: 8px 16px; min-height: 34px; border-radius: 8px; border: none; }}
#btnDownload:hover, #btnHeader:hover {{ background-color: #8C54FF; }}
#btnDownload:disabled, #btnHeader:disabled {{ background-color: #555560; color: #8A8A95; border: none; }}
#btnEulaOk {{ background-color: #C4A1FF; color: #2B2B30; font-size: {FS_BASE}; font-weight: {FW_SEMI}; padding: 8px 24px; min-height: 20px; border-radius: 8px; border: none; }}
#btnEulaOk:hover {{ background-color: #8C54FF; }}
#btnEulaCancel {{ background-color: transparent; color: #EF5350; border: 1px solid #EF5350; border-radius: 8px; padding: 8px 20px; font-size: {FS_BASE}; font-weight: {FW_SEMI}; min-height: 20px; outline: none; }}
#btnEulaCancel:hover {{ background-color: #4A1C1C; }}
#btnStop {{ background-color: #EF5350; color: #FFFFFF; font-size: {FS_BTN}; font-weight: {FW_SEMI}; padding: 8px 16px; min-height: 34px; border-radius: 8px; border: none; }}
#btnStop:hover {{ background-color: #E53935; }}
#btnWaiting {{ background-color: #FFB74D; color: #2B2B30; font-size: {FS_BTN}; font-weight: {FW_SEMI}; padding: 8px 16px; min-height: 34px; border-radius: 8px; border: none; }}
#btnWaiting:disabled {{ background-color: #FFB74D; color: #2B2B30; border: none; }}
#btnReset {{ background-color: transparent; color: #EF5350; border: 1px solid #EF5350; border-radius: 8px; padding: 8px 16px; font-size: {FS_BTN}; font-weight: {FW_SEMI}; min-height: 34px; outline: none; }}
#btnReset:hover {{ background-color: #4A1C1C; }}
#btnReset:disabled {{ color: #8A8A95; border-color: #8A8A95; background-color: transparent; }}
#btnActionDialog {{ background-color: #C4A1FF; color: #2B2B30; border-radius: 8px; font-weight: {FW_SEMI}; font-size: {FS_BTN}; padding: 8px 16px; min-height: 34px; border: none; }}

QTextEdit, QTextEdit:focus, QTextEdit:read-only, QTextEdit:disabled,
QPlainTextEdit, QPlainTextEdit:focus, QPlainTextEdit:read-only, QPlainTextEdit:disabled {{ background-color: #32323A; border: 1px solid #555560; color: #D0D0D5; font-family: {MONO_FONT}; font-size: {FS_MONO}; border-radius: 8px; padding: 8px; }}
QScrollBar:vertical {{ background-color: transparent; width: 10px; margin: 0px; }}
QScrollBar::handle:vertical {{ background-color: #5A5A66; border-radius: 5px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background-color: #70707D; }}
QScrollArea {{ border: none; background-color: transparent; }}
QScrollArea > QWidget > QWidget {{ background-color: transparent; }}
QProgressBar {{ background-color: #32323A; border: none; border-radius: 4px; text-align: center; max-height: 8px; }}
QProgressBar::chunk {{ background-color: #C4A1FF; border-radius: 4px; }}
QToolTip {{ color: #ffffff; background-color: #2a2a2a; border: 1px solid #555555; border-radius: 4px; padding: 4px; }}
QFrame#WelcomeInfoBox {{ background-color: #4A4A54; border: 1px solid #555560; border-radius: 12px; }}
QLabel#WelcomeInfoTitle {{ font-size: {FS_W_TITLE}; font-weight: bold; color: #FFFFFF; border: none; background-color: transparent; }}
QLabel#WelcomeInfoDesc {{ font-size: {FS_W_DESC}; color: #E8E8E8; border: none; background-color: transparent; }}
QLabel#WelcomeInfoRisk {{ font-size: {FS_W_RISK}; color: #FF6B6B; font-weight: bold; border: none; background-color: transparent; }}
QPushButton#BtnWelcomeHelp {{ border-radius: 12px; background-color: #555560; color: #E8E8E8; padding: 0px; font-weight: bold; border: 1px solid #626270; }}
QPushButton#BtnWelcomeHelp:hover {{ background-color: #626270; }}
QPushButton#BtnWelcomeNX, QPushButton#BtnWelcomeCTR, QPushButton#BtnWelcomeCAFE {{ font-size: {FS_W_BTN}; font-weight: bold; border-radius: 12px; background-color: #32323A; color: #FFFFFF; border: 1px solid #555560; padding: 8px 16px; }}
QPushButton#BtnWelcomeNX:hover {{ background-color: #3C3C44; border: 2px solid transparent; padding: 7px 15px; }}
QPushButton#BtnWelcomeCTR:hover {{ background-color: #3C3C44; border: 2px solid #CE181E; padding: 7px 15px; }}
QPushButton#BtnWelcomeCAFE:hover {{ background-color: #3C3C44; border: 2px solid #009AC7; padding: 7px 15px; }}
QSlider::groove:horizontal {{ border: 1px solid #555560; height: 6px; background: #32323A; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: #C4A1FF; border: none; width: 14px; height: 14px; margin: -4px 0; border-radius: 7px; }}
QSlider::handle:horizontal:hover {{ background: #8C54FF; }}
QSlider::sub-page:horizontal {{ background: #C4A1FF; border-radius: 3px; }}
QSlider::add-page:horizontal {{ background: #32323A; border-radius: 3px; }}
"""

STYLESHEET_OLED = f"""
QMainWindow, QDialog {{ background-color: #000000; }}
QWidget {{ color: #E0E0E0; font-family: {BASE_FONT}; font-size: {FS_BASE}; }}
QLabel {{ color: #E0E0E0; }}
QFrame#NavLine {{ border: none; border-top: 1px solid #212121; margin: 0px; padding: 0px; }}
QPushButton#NavTab {{ background-color: transparent; color: #757575; padding: 8px 24px; font-weight: {FW_SEMI}; font-size: {FS_BASE}; border: none; border-bottom: 3px solid transparent; border-radius: 0px; outline: none; }}
QPushButton#NavTab:checked {{ color: #C4A1FF; border-bottom: 3px solid transparent; }}
QPushButton#NavTab:hover:!checked {{ color: #E0E0E0; }}
QPushButton#BtnCredits {{ background-color: transparent; color: #757575; padding: 4px 8px; font-weight: {FW_SEMI}; font-size: {FS_HINT}; border: none; outline: none; }}
QPushButton#BtnCredits:checked {{ color: #C4A1FF; }}
QPushButton#BtnCredits:hover:!checked {{ color: #E0E0E0; }}
QFrame#Card {{ background-color: #0A0A0A; border-radius: 8px; border: 1px solid #212121; }}
QLabel#CardTitle {{ color: #FFFFFF; font-size: {FS_TITLE}; font-weight: 700; padding-bottom: 4px; }}
QLabel#DialogText {{ font-size: {FS_BASE}; color: #E0E0E0; line-height: 1.5; }}
QLabel#HintText {{ font-size: {FS_HINT}; color: #757575; }}
QFrame#SeparatorLine {{ border: none; border-top: 1px solid #333333; margin: 4px 0px; }}
QRadioButton, QCheckBox {{ font-size: {FS_BASE}; color: #E0E0E0; spacing: 8px; padding: 3px 2px 3px 2px; }}
QCheckBox[wrappedBox="true"] {{ padding: 1px 2px 3px 2px; }}
QCheckBox[wrappedBox="true"]::indicator {{ margin-top: 1px; }}
QRadioButton:checked {{ color: #C4A1FF; font-weight: {FW_SEMI}; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 2px solid #616161; background-color: transparent; margin-top: 2px; }}
QRadioButton::indicator:unchecked:hover {{ border: 2px solid #C4A1FF; }}
QRadioButton::indicator::checked {{ border: 2px solid #616161; background-color: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 #C4A1FF, stop:0.55 #C4A1FF, stop:0.65 transparent); }}
QCheckBox::indicator {{ width: 14px; height: 14px; border-radius: 4px; border: 2px solid #616161; background-color: transparent; margin-top: 2px; }}
QCheckBox::indicator:unchecked:hover {{ border: 2px solid #C4A1FF; }}
QCheckBox::indicator:checked {{ background-color: #C4A1FF; border: 2px solid #616161; image: url("data:image/svg+xml;charset=utf-8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000000' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpolyline points='20 6 9 17 4 12'/%3E%3C/svg%3E"); }}
QLineEdit, QComboBox {{ background-color: #000000; border: 1px solid #333333; border-radius: 8px; padding: 7px 12px 9px 12px; color: #E0E0E0; font-size: {FS_BASE}; min-height: 20px; }}
QComboBox {{ combobox-popup: 0; }}
QLineEdit:focus, QComboBox:focus {{ border: 1px solid #C4A1FF; background-color: #111111; }}
QComboBox:hover {{ background-color: #111111; border: 1px solid #555555; }}
QLineEdit:read-only {{ background-color: #111111; color: #757575; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background-color: #000000; color: #E0E0E0; selection-background-color: #111111; selection-color: #FFFFFF; border: 1px solid #333333; border-radius: 8px; outline: none; }}
QComboBox QAbstractItemView::item {{ padding: 6px 10px; min-height: 24px; }}
QPushButton {{ background-color: #111111; color: #E0E0E0; border-radius: 8px; padding: 7px 16px 9px 16px; font-weight: {FW_SEMI}; border: 1px solid #333333; min-height: 20px; }}
QPushButton:hover {{ background-color: #212121; }}
QPushButton:pressed {{ background-color: #C4A1FF; color: #000000; border: 1px solid #C4A1FF; }}

QPushButton#ConsoleSelector, QPushButton#btnHeader,
QPushButton#BtnUpdateApp, QPushButton#btnUpdateApp,
QPushButton#BtnCheckUpdate, QPushButton#btnCheckUpdate,
QPushButton#BtnUpdate, QPushButton#btnUpdate,
QPushButton#BtnAppUpdate, QPushButton#btnAppUpdate {{
    background-color: #000000;
    border: 1px solid #333333;
    border-radius: 8px;
    padding: 8px 16px;
    color: #E0E0E0;
    text-align: left;
    font-weight: {FW_SEMI};
    font-size: {FS_BTN};
    min-height: 34px;
}}
QPushButton#ConsoleSelector:hover, QPushButton#btnHeader:hover,
QPushButton#BtnUpdateApp:hover, QPushButton#btnUpdateApp:hover,
QPushButton#BtnCheckUpdate:hover, QPushButton#btnCheckUpdate:hover,
QPushButton#BtnUpdate:hover, QPushButton#btnUpdate:hover,
QPushButton#BtnAppUpdate:hover, QPushButton#btnAppUpdate:hover {{
    background-color: #111111;
    border: 1px solid #C4A1FF;
}}

QMenu#ConsoleCustomMenu {{
    background-color: #000000;
    border: 1px solid #333333;
    border-radius: 8px;
    padding: 4px;
    icon-size: 24px;
}}
QMenu#ConsoleCustomMenu::item {{
    padding: 10px 16px 10px 18px;
    color: #E0E0E0;
    border-radius: 8px;
    font-size: {FS_BTN};
    font-weight: 500;
    min-height: 28px;
}}
QMenu#ConsoleCustomMenu::item:selected {{
    background-color: #111111;
    color: #FFFFFF;
}}
QMenu#ConsoleCustomMenu::icon {{
    left: 12px;
}}

#btnDownload, #btnHeader {{ background-color: #C4A1FF; color: #000000; font-size: {FS_BTN}; font-weight: {FW_SEMI}; padding: 8px 16px; min-height: 34px; border-radius: 8px; border: none; }}
#btnDownload:hover, #btnHeader:hover {{ background-color: #8C54FF; }}
#btnDownload:disabled, #btnHeader:disabled {{ background-color: #111111; color: #424242; border: none; }}
#btnEulaOk {{ background-color: #C4A1FF; color: #000000; font-size: {FS_BASE}; font-weight: {FW_SEMI}; padding: 8px 24px; min-height: 20px; border-radius: 8px; border: none; }}
#btnEulaOk:hover {{ background-color: #8C54FF; }}
#btnEulaCancel {{ background-color: transparent; color: #EF5350; border: 1px solid #EF5350; border-radius: 8px; padding: 8px 20px; font-size: {FS_BASE}; font-weight: {FW_SEMI}; min-height: 20px; outline: none; }}
#btnEulaCancel:hover {{ background-color: #1F0D0D; }}
#btnStop {{ background-color: #EF5350; color: #000000; font-size: {FS_BTN}; font-weight: {FW_SEMI}; padding: 8px 16px; min-height: 34px; border-radius: 8px; border: none; }}
#btnStop:hover {{ background-color: #E53935; }}
#btnWaiting {{ background-color: #FFB74D; color: #000000; font-size: {FS_BTN}; font-weight: {FW_SEMI}; padding: 8px 16px; min-height: 34px; border-radius: 8px; border: none; }}
#btnWaiting:disabled {{ background-color: #FFB74D; color: #000000; border: none; }}
#btnReset {{ background-color: transparent; color: #EF5350; border: 1px solid #EF5350; border-radius: 8px; padding: 8px 16px; font-size: {FS_BTN}; font-weight: {FW_SEMI}; min-height: 34px; outline: none; }}
#btnReset:hover {{ background-color: #1F0D0D; }}
#btnReset:disabled {{ color: #424242; border-color: #424242; background-color: transparent; }}
#btnActionDialog {{ background-color: #C4A1FF; color: #000000; border-radius: 8px; font-weight: {FW_SEMI}; font-size: {FS_BTN}; padding: 8px 16px; min-height: 34px; border: none; }}

QTextEdit, QTextEdit:focus, QTextEdit:read-only, QTextEdit:disabled,
QPlainTextEdit, QPlainTextEdit:focus, QPlainTextEdit:read-only, QPlainTextEdit:disabled {{ background-color: #000000; border: 1px solid #212121; color: #9E9E9E; font-family: {MONO_FONT}; font-size: {FS_MONO}; border-radius: 8px; padding: 8px; }}
QScrollBar:vertical {{ background-color: transparent; width: 10px; margin: 0px; }}
QScrollBar::handle:vertical {{ background-color: #333333; border-radius: 5px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background-color: #424242; }}
QScrollArea {{ border: none; background-color: transparent; }}
QScrollArea > QWidget > QWidget {{ background-color: transparent; }}
QProgressBar {{ background-color: #111111; border: none; border-radius: 4px; text-align: center; max-height: 8px; }}
QProgressBar::chunk {{ background-color: #C4A1FF; border-radius: 4px; }}
QToolTip {{ color: #ffffff; background-color: #2a2a2a; border: 1px solid #555555; border-radius: 4px; padding: 4px; }}
QFrame#WelcomeInfoBox {{ background-color: #0A0A0A; border: 1px solid #212121; border-radius: 12px; }}
QLabel#WelcomeInfoTitle {{ font-size: {FS_W_TITLE}; font-weight: bold; color: #FFFFFF; border: none; background-color: transparent; }}
QLabel#WelcomeInfoDesc {{ font-size: {FS_W_DESC}; color: #E0E0E0; border: none; background-color: transparent; }}
QLabel#WelcomeInfoRisk {{ font-size: {FS_W_RISK}; color: #FF6B6B; font-weight: bold; border: none; background-color: transparent; }}
QPushButton#BtnWelcomeHelp {{ border-radius: 12px; background-color: #111111; color: #E0E0E0; padding: 0px; font-weight: bold; border: 1px solid #333333; }}
QPushButton#BtnWelcomeHelp:hover {{ background-color: #212121; }}
QPushButton#BtnWelcomeNX, QPushButton#BtnWelcomeCTR, QPushButton#BtnWelcomeCAFE {{ font-size: {FS_W_BTN}; font-weight: bold; border-radius: 12px; background-color: #000000; color: #FFFFFF; border: 1px solid #333333; padding: 8px 16px; }}
QPushButton#BtnWelcomeNX:hover {{ background-color: #111111; border: 2px solid transparent; padding: 7px 15px; }}
QPushButton#BtnWelcomeCTR:hover {{ background-color: #111111; border: 2px solid #CE181E; padding: 7px 15px; }}
QPushButton#BtnWelcomeCAFE:hover {{ background-color: #111111; border: 2px solid #009AC7; padding: 7px 15px; }}
QSlider::groove:horizontal {{ border: 1px solid #333333; height: 6px; background: #111111; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: #C4A1FF; border: none; width: 14px; height: 14px; margin: -4px 0; border-radius: 7px; }}
QSlider::handle:horizontal:hover {{ background: #8C54FF; }}
QSlider::sub-page:horizontal {{ background: #C4A1FF; border-radius: 3px; }}
QSlider::add-page:horizontal {{ background: #111111; border-radius: 3px; }}
"""

STYLESHEET_LIGHT += _common_rules(_PALETTE_LIGHT)
STYLESHEET_DARK += _common_rules(_PALETTE_DARK)
STYLESHEET_OLED += _common_rules(_PALETTE_OLED)

DEFAULT_ACCENT_COLORS = frozenset({
    "#c6a1fa", "#bc181a", "#ff5c5f", "#4ebcff",
    "#7e57c2", "#c4a1ff", "#e60012", "#009ac7",
    "auto", "",
})

_CONSOLE_DEFAULTS = {
    "NX": ("#7E57C2", "#C4A1FF"),
    "CTR": ("#BC181A", "#FF5C5F"),
    "CAFE": ("#009AC7", "#4EBCFF"),
    "TRICORE": ("#7E57C2", "#C4A1FF"),
    "WELCOME": ("#7E57C2", "#C4A1FF"),
}

_STYLE_CACHE = {}
_COLOR_CACHE = {}


def _get_hover_color(color_hex):
    if color_hex in _COLOR_CACHE:
        return _COLOR_CACHE[color_hex]
    c = QColor(color_hex)
    hover_hex = c.darker(120).name() if c.isValid() else color_hex
    _COLOR_CACHE[color_hex] = hover_hex
    return hover_hex


def _get_contrast_text_color(bg_hex, dark_fallback="#2B2B30"):
    c = QColor(bg_hex)
    if not c.isValid():
        return dark_fallback
    luma = (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) / 255.0
    return dark_fallback if luma > 0.58 else "#FFFFFF"


def default_accent(console_mode, is_dark):
    light, dark = _CONSOLE_DEFAULTS.get(str(console_mode).strip().upper(), _CONSOLE_DEFAULTS["NX"])
    return (dark if is_dark else light).lower()


def _resolve_theme_style(app, theme_pref, custom_accent, console_mode):
    mode_key = str(console_mode).strip().upper()
    if custom_accent and QColor(custom_accent).isValid():
        light_accent = custom_accent
        dark_accent = custom_accent
    else:
        light_accent, dark_accent = _CONSOLE_DEFAULTS.get(mode_key, _CONSOLE_DEFAULTS["NX"])

    effective_theme = str(theme_pref).lower()
    if effective_theme == "auto":
        is_dark = True
        try:
            scheme = app.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Dark:
                is_dark = True
            elif scheme == Qt.ColorScheme.Light:
                is_dark = False
            else:
                try:
                    import darkdetect
                    is_dark = bool(darkdetect.isDark())
                except Exception:
                    palette = app.palette()
                    is_dark = palette.color(QPalette.ColorRole.Window).lightness() < 128
        except AttributeError:
            try:
                import darkdetect
                is_dark = bool(darkdetect.isDark())
            except Exception:
                palette = app.palette()
                is_dark = palette.color(QPalette.ColorRole.Window).lightness() < 128
        effective_theme = "dark" if is_dark else "light"

    cache_key = (effective_theme, light_accent, dark_accent)
    if cache_key in _STYLE_CACHE:
        target_style = _STYLE_CACHE[cache_key]
    else:
        if effective_theme == "light":
            light_hover = _get_hover_color(light_accent)
            target_style = STYLESHEET_LIGHT.replace("#7E57C2", light_accent).replace("#512DA8", light_hover)
        elif effective_theme == "oled":
            dark_hover = _get_hover_color(dark_accent)
            fg_oled = _get_contrast_text_color(dark_accent, "#000000")
            fg_oled_url = fg_oled.replace("#", "%23")
            target_style = (
                STYLESHEET_OLED.replace("#C4A1FF", dark_accent)
                .replace("#8C54FF", dark_hover)
                .replace("stroke='%23000000'", f"stroke='{fg_oled_url}'")
            )
            target_style = re.sub(r"(?<![\w-])color: #000000;", f"color: {fg_oled};", target_style)
        else:
            dark_hover = _get_hover_color(dark_accent)
            fg_dark = _get_contrast_text_color(dark_accent, "#2B2B30")
            fg_dark_url = fg_dark.replace("#", "%23")
            target_style = (
                STYLESHEET_DARK.replace("#C4A1FF", dark_accent)
                .replace("#8C54FF", dark_hover)
                .replace("stroke='%232B2B30'", f"stroke='{fg_dark_url}'")
            )
            target_style = re.sub(r"(?<![\w-])color: #2B2B30;", f"color: {fg_dark};", target_style)
        _STYLE_CACHE[cache_key] = target_style
    return effective_theme, target_style


def prewarm_theme_styles(app, theme_pref, custom_accent=""):
    if not app:
        return
    for mode in _CONSOLE_DEFAULTS:
        _resolve_theme_style(app, theme_pref, custom_accent, mode)


def update_app_theme(app, theme_pref, custom_accent="", console_mode="NX"):
    if not app:
        return
    effective_theme, target_style = _resolve_theme_style(app, theme_pref, custom_accent, console_mode)

    windows = [w for w in app.topLevelWidgets() if w.inherits("QMainWindow")]
    if not windows or app.property("tcdTheme") != effective_theme:
        bg_hex = "#F8F9FA" if effective_theme == "light" else ("#000000" if effective_theme == "oled" else "#2B2B30")
        pal = app.palette()
        bg_col = QColor(bg_hex)
        pal.setColor(QPalette.ColorRole.Window, bg_col)
        pal.setColor(QPalette.ColorRole.Base, bg_col)
        app.setPalette(pal)
        if not windows and app.styleSheet() != target_style:
            app.setStyleSheet(target_style)
        app.setProperty("tcdTheme", effective_theme)
        if sys.platform == "win32":
            try:
                from .app_utils_dialogs import apply_win32_dark_backdrop
                for w in app.topLevelWidgets():
                    if w.isWindow():
                        apply_win32_dark_backdrop(w)
            except Exception:
                pass

    for window in windows:
        wanted = "" if app.styleSheet() == target_style else target_style
        if window.styleSheet() != wanted:
            window.setStyleSheet(wanted)
