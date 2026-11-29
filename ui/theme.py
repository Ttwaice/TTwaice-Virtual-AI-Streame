"""Кольори й таблиця стилів (QSS) за дизайном з Figma."""

PURPLE, GREEN, RED, YELLOW = "#8d57ea", "#30d158", "#ff453a", "#ffd60a"

QSS = """
QWidget { color: #d4d4d4; font-family: "Inter", "Segoe UI", "SF Pro Text", "Helvetica Neue", Arial, sans-serif; font-size: 12px; }
QMainWindow, QWidget#root { background: #1a1a1d; }
QLabel { background: transparent; }
QLabel[cls="muted"] { color: #a3a3a3; font-size: 11px; }
QLabel[cls="hint"] { color: #737373; font-size: 10px; }
QLabel[cls="bad"] { color: #fca5a5; font-size: 10px; }
QLabel[cls="cardtitle"] { color: #d4d4d4; font-size: 11px; font-weight: 600; }
QLabel[cls="strong"] { color: #e5e5e5; font-weight: 500; }
QLabel[cls="big"] { color: white; font-size: 22px; font-weight: 700; }
QLabel[cls="ok"] { color: #30d158; }
QLabel[cls="err"] { color: #ff453a; }
QLabel[cls="warn"] { color: #ffd60a; }
QLabel[cls="off"] { color: #737373; }
QLabel[cls="tag"] { color: #a3a3a3; border: 1px solid rgba(255,255,255,26); border-radius: 5px; background: rgba(0,0,0,150); padding: 2px 8px; font-size: 11px; }
QLabel[cls="chip"] { border: 1px solid rgba(255,255,255,18); border-radius: 5px; background: rgba(255,255,255,13); padding: 2px 10px; font-size: 11px; font-weight: 500; color: #a3a3a3; }
QLabel[cls="chip"][live="true"] { color: #ff453a; border-color: rgba(255,69,58,64); background: rgba(255,69,58,38); }
QLabel[cls="chip"][live="ok"] { color: #30d158; }

QWidget#sidebar { background: #121214; border-right: 1px solid rgba(255,255,255,20); }
QWidget#header { background: #161619; border-bottom: 1px solid rgba(255,255,255,20); }
QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget { background: #19191c; }
QScrollArea { border: none; }
QLabel#brand { color: #6b7280; font-size: 11px; font-weight: 700; padding: 14px 0 2px 0; }
QLabel#pagetitle { color: white; font-size: 13px; font-weight: 600; }
QFrame#bannerbox { background: rgba(255,69,58,31); border-bottom: 1px solid rgba(255,69,58,64); }
QFrame#bannerbox QLabel { color: #fca5a5; font-size: 11px; }
QFrame#bannerbox[level="warn"] { background: rgba(255,214,10,25); border-bottom: 1px solid rgba(255,214,10,64); }
QFrame#bannerbox[level="warn"] QLabel { color: #ffd60a; }
QLabel#toast { background: #17251c; color: #86efac; border: 1px solid rgba(48,209,88,90); border-radius: 8px; padding: 9px 14px; font-size: 12px; }
QLabel#toast[err="true"] { background: #2a1a1a; color: #fca5a5; border-color: rgba(255,69,58,100); }

QDialog, QMessageBox, QInputDialog { background: #1a1a1d; }
QFrame#streamer { background: #17171b; border: 1px solid rgba(255,255,255,13); border-radius: 9px; }
QFrame#streamer[active="true"] { background: rgba(141,87,234,26); border-color: rgba(141,87,234,150); }
QLabel[cls="live"] { color: #30d158; border: 1px solid rgba(48,209,88,90); border-radius: 5px; background: rgba(48,209,88,26); padding: 1px 8px; font-size: 10px; font-weight: 600; }
QLabel#thumb { background: #0e0e11; border: 1px solid rgba(255,255,255,20); border-radius: 10px; color: #8d57ea; font-size: 22px; font-weight: 700; }
QFrame#card { background: #1e1e23; border: 1px solid rgba(255,255,255,18); border-radius: 9px; }
QFrame#event { background: #17171b; border: 1px solid rgba(255,255,255,10); border-radius: 6px; }
QFrame#sandbox { background: #1e1e23; border: 1px solid rgba(255,255,255,18); border-radius: 9px; }
QFrame#health { background: #141417; border-radius: 6px; }
QFrame#dsp { background: #141417; border: 1px solid rgba(255,255,255,13); border-radius: 7px; }

QPushButton { background: #28282d; border: 1px solid rgba(255,255,255,26); border-radius: 6px; padding: 5px 10px; color: #e5e5e5; }
QPushButton:hover { background: #303036; }
QPushButton:disabled { color: #737373; }
QPushButton[variant="primary"] { background: #8d57ea; border: none; color: white; font-weight: 600; padding: 6px 12px; }
QPushButton[variant="primary"]:hover { background: #9b69f0; }
QPushButton[variant="danger"] { background: #ff453a; border: none; color: white; font-weight: 600; padding: 6px 14px; }
QPushButton[variant="danger"]:hover { background: #ff5f55; }
QPushButton[variant="off"] { background: rgba(239,68,68,26); border: 1px solid rgba(239,68,68,64); color: #fca5a5; }
QPushButton[variant="link"] { background: transparent; border: none; color: #8d57ea; padding: 0; font-size: 11px; }
QPushButton[variant="link"]:hover { color: #b08cf5; }
QPushButton[variant="choice"] { background: #141417; border: 1px solid rgba(255,255,255,13); padding: 6px 12px; color: #d4d4d4; text-align: left; }
QPushButton[variant="choice"]:hover { background: #1b1b20; }
QPushButton[variant="choice"]:checked { background: rgba(141,87,234,51); border-color: rgba(141,87,234,102); color: #f3e8ff; }
QPushButton[variant="chip"] { background: #141417; border: 1px solid rgba(255,255,255,26); border-radius: 5px; padding: 4px 9px; color: #a3a3a3; font-size: 11px; }
QPushButton[variant="chip"]:checked { background: rgba(141,87,234,64); border-color: rgba(141,87,234,102); color: #e9d5ff; }
QPushButton[variant="emotion"] { background: rgba(0,0,0,150); border: 1px solid rgba(255,255,255,20); border-radius: 5px; padding: 4px 8px; color: #a3a3a3; font-size: 10px; }
QPushButton[variant="emotion"]:hover { color: white; background: #8d57ea; }
QPushButton[variant="skin"] { background: #1a1a1d; border: 1px solid #36363d; border-radius: 7px; padding: 8px 10px; text-align: left; color: #d4d4d4; }
QPushButton[variant="skin"]:checked { background: #36264d; border-color: #8d57ea; }
QPushButton[variant="voice"] { background: #141417; border: 1px solid rgba(255,255,255,13); border-radius: 7px; padding: 10px 12px; text-align: left; color: #d4d4d4; }
QPushButton[variant="voice"]:checked { background: rgba(141,87,234,38); border-color: rgba(141,87,234,128); }
QPushButton#nav { background: transparent; border: none; border-radius: 9px; padding: 0 12px; text-align: left; color: #9ca3af; font-size: 13px; font-weight: 500; min-height: 37px; }
QPushButton#nav:hover { background: rgba(255,255,255,10); }
QPushButton#nav:checked { background: #8d57ea; color: white; }
QPushButton#bannerbtn { background: transparent; border: 1px solid #fca5a5; color: #fca5a5; padding: 2px 10px; border-radius: 5px; font-size: 11px; }

QLineEdit, QPlainTextEdit, QSpinBox, QComboBox { background: #141417; border: 1px solid rgba(255,255,255,26); border-radius: 6px; padding: 6px 10px; color: #e5e5e5; selection-background-color: #8d57ea; }
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: rgba(141,87,234,180); }
QLineEdit:read-only { color: #a3a3a3; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: #1e1e23; color: #e5e5e5; border: 1px solid rgba(255,255,255,26); selection-background-color: #8d57ea; outline: none; }
QSpinBox::up-button, QSpinBox::down-button { width: 0; border: none; }

QSlider::groove:horizontal { height: 4px; background: #39393f; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #8d57ea; border-radius: 2px; }
QSlider::handle:horizontal { background: #8d57ea; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }
QProgressBar { background: #141417; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: #30d158; border-radius: 3px; }
QProgressBar[high="true"]::chunk { background: #ffd60a; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #39393f; border-radius: 5px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { height: 0; }
QToolTip { background: #1e1e23; color: #e5e5e5; border: 1px solid rgba(255,255,255,26); }
"""
