# ui/theme.py — Ownize Design System

from PyQt5.QtGui import QFont, QFontDatabase, QColor
from PyQt5.QtWidgets import QApplication


# ── Palette ──────────────────────────────────────────────────────────────────
class C:
    PRIMARY         = "#5B8DEF"
    PRIMARY_HOVER   = "#3D6FD4"
    PRIMARY_TINT    = "rgba(91,141,239,0.10)"
    SUCCESS         = "#34C97A"
    WARNING         = "#F5A623"
    DANGER          = "#FF6B6B"

    BG              = "#F4F5F7"
    SURFACE         = "#FFFFFF"
    SURFACE_RAISED  = "#FAFBFF"
    BORDER          = "#E8EAED"

    TEXT            = "#1A1D23"
    TEXT_SECONDARY  = "#6B7280"
    TEXT_DISABLED   = "#B0B7C3"

    SCRIM           = "rgba(0,0,0,0.45)"
    DARK_BG         = "#1A1D23"
    DARK_SURFACE    = "#22262E"
    DARK_BORDER     = "rgba(255,255,255,0.08)"


# ── Typography ────────────────────────────────────────────────────────────────
def setup_fonts():
    """Load Inter if available, else fall back to system font."""
    db = QFontDatabase()
    families = db.families()
    for name in ("Inter", "SF Pro Display", "Segoe UI", "Helvetica Neue"):
        if name in families:
            QApplication.setFont(QFont(name, 13))
            return
    QApplication.setFont(QFont("Arial", 13))


def font(size: int, weight: int = QFont.Normal) -> QFont:
    app_font = QApplication.font()
    f = QFont(app_font.family(), size)
    f.setWeight(weight)
    return f


# ── Global QSS ────────────────────────────────────────────────────────────────
GLOBAL_QSS = f"""
/* ── App shell ── */
QMainWindow, QDialog {{
    background-color: {C.BG};
}}

/* ── Scrollbars ── */
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {C.BORDER};
    border-radius: 3px;
    min-height: 40px;
}}
QScrollBar::handle:vertical:hover {{
    background: {C.TEXT_DISABLED};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 6px;
}}
QScrollBar::handle:horizontal {{
    background: {C.BORDER};
    border-radius: 3px;
    min-width: 40px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}

/* ── Generic button reset ── */
QPushButton {{
    background-color: {C.SURFACE};
    color: {C.TEXT};
    border: 1px solid {C.BORDER};
    border-radius: 8px;
    padding: 8px 16px;
    font-size: 13px;
    font-weight: 500;
}}
QPushButton:hover {{
    background-color: {C.BG};
    border-color: {C.PRIMARY};
}}
QPushButton:pressed {{
    background-color: {C.BORDER};
}}
QPushButton:disabled {{
    color: {C.TEXT_DISABLED};
    border-color: {C.BORDER};
    background-color: {C.BG};
}}

/* ── Inputs ── */
QLineEdit, QSpinBox, QTextEdit {{
    background-color: {C.SURFACE};
    border: 1.5px solid {C.BORDER};
    border-radius: 8px;
    padding: 8px 12px;
    color: {C.TEXT};
    font-size: 13px;
    selection-background-color: {C.PRIMARY};
}}
QLineEdit:focus, QSpinBox:focus, QTextEdit:focus {{
    border-color: {C.PRIMARY};
    outline: none;
}}
QSpinBox::up-button, QSpinBox::down-button {{
    width: 20px;
    border: none;
    background: transparent;
}}

/* ── List widget ── */
QListWidget {{
    background-color: {C.SURFACE};
    border: 1px solid {C.BORDER};
    border-radius: 12px;
    padding: 8px;
    outline: none;
}}
QListWidget::item {{
    background-color: {C.BG};
    border-radius: 6px;
    padding: 5px;
    margin: 2px;
    color: {C.TEXT};
}}
QListWidget::item:hover {{
    background-color: #ECEEF2;
    border: 1px solid {C.BORDER};
}}
QListWidget::item:selected {{
    background-color: {C.PRIMARY};
    color: white;
}}

/* ── Progress bar ── */
QProgressBar {{
    border: none;
    border-radius: 4px;
    background-color: {C.BORDER};
    height: 6px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{
    background-color: {C.PRIMARY};
    border-radius: 4px;
}}

/* ── Group box ── */
QGroupBox {{
    background-color: {C.SURFACE};
    border: 1px solid {C.BORDER};
    border-radius: 12px;
    margin-top: 8px;
    padding: 16px;
    font-size: 12px;
    font-weight: 600;
    color: {C.TEXT_SECONDARY};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 4px;
}}

/* ── Slider ── */
QSlider::groove:horizontal {{
    height: 4px;
    background: {C.BORDER};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {C.PRIMARY};
    border: none;
    width: 16px;
    height: 16px;
    border-radius: 8px;
    margin: -6px 0;
}}
QSlider::sub-page:horizontal {{
    background: {C.PRIMARY};
    border-radius: 2px;
}}

/* ── Tab widget ── */
QTabWidget::pane {{
    background-color: {C.SURFACE};
    border: 1px solid {C.BORDER};
    border-radius: 12px;
}}
QTabBar::tab {{
    background-color: {C.BG};
    color: {C.TEXT_SECONDARY};
    padding: 8px 16px;
    margin-right: 2px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    font-size: 13px;
    font-weight: 500;
}}
QTabBar::tab:selected {{
    background-color: {C.PRIMARY};
    color: white;
}}
QTabBar::tab:hover:!selected {{
    background-color: #ECEEF2;
    color: {C.TEXT};
}}

/* ── Checkbox ── */
QCheckBox {{
    font-size: 13px;
    color: {C.TEXT};
    spacing: 8px;
}}
QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 5px;
    border: 2px solid {C.BORDER};
    background: white;
}}
QCheckBox::indicator:checked {{
    background-color: {C.PRIMARY};
    border-color: {C.PRIMARY};
    image: url(none);
}}
QCheckBox::indicator:hover {{
    border-color: {C.PRIMARY};
}}

/* ── Tooltip ── */
QToolTip {{
    background-color: {C.DARK_BG};
    color: white;
    border: none;
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 12px;
}}

/* ── Status bar ── */
QStatusBar {{
    background-color: {C.SURFACE};
    border-top: 1px solid {C.BORDER};
    color: {C.TEXT_SECONDARY};
    font-size: 11px;
}}

/* ── Log / text display ── */
QTextEdit {{
    # font-family: 'JetBrains Mono', 'Consolas', 'Monaco', monospace;
    font-size: 12px;
    line-height: 1.5;
    background-color: {C.DARK_BG};
    color: #A8B2C1;
    border: none;
    border-radius: 8px;
    padding: 12px;
}}

/* ── Splitter ── */
QSplitter::handle {{
    background: {C.BORDER};
    width: 1px;
    height: 1px;
}}
"""


# ── Reusable button styles ────────────────────────────────────────────────────
def btn_primary(height: int = 36) -> str:
    return f"""
    QPushButton {{
        background-color: {C.PRIMARY};
        color: white;
        border: none;
        border-radius: 8px;
        padding: 8px 20px;
        font-size: 13px;
        font-weight: 600;
        min-height: {height}px;
    }}
    QPushButton:hover:enabled {{
        background-color: {C.PRIMARY_HOVER};
    }}
    QPushButton:pressed:enabled {{
        background-color: #2D5BB8;
    }}
    QPushButton:disabled {{
        background-color: {C.TEXT_DISABLED};
        color: white;
    }}
    """


def btn_danger(height: int = 36) -> str:
    return f"""
    QPushButton {{
        background-color: {C.DANGER};
        color: white;
        border: none;
        border-radius: 8px;
        padding: 8px 20px;
        font-size: 13px;
        font-weight: 600;
        min-height: {height}px;
    }}
    QPushButton:hover:enabled {{
        background-color: #E85555;
    }}
    QPushButton:disabled {{
        background-color: {C.TEXT_DISABLED};
    }}
    """


def btn_success(height: int = 36) -> str:
    return f"""
    QPushButton {{
        background-color: {C.SUCCESS};
        color: white;
        border: none;
        border-radius: 8px;
        padding: 8px 20px;
        font-size: 13px;
        font-weight: 600;
        min-height: {height}px;
    }}
    QPushButton:hover:enabled {{
        background-color: #28B86E;
    }}
    QPushButton:disabled {{
        background-color: {C.TEXT_DISABLED};
    }}
    """


def btn_ghost(height: int = 36) -> str:
    return f"""
    QPushButton {{
        background-color: transparent;
        color: {C.TEXT_SECONDARY};
        border: 1.5px solid {C.BORDER};
        border-radius: 8px;
        padding: 8px 16px;
        font-size: 13px;
        font-weight: 500;
        min-height: {height}px;
    }}
    QPushButton:hover:enabled {{
        border-color: {C.PRIMARY};
        color: {C.PRIMARY};
        background-color: {C.PRIMARY_TINT};
    }}
    """


def similarity_color(pct: float) -> str:
    if pct >= 80:
        return C.SUCCESS
    if pct >= 60:
        return C.WARNING
    return C.DANGER
