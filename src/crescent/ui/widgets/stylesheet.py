"""Dynamic QSS stylesheet compiler driven by Crescent's theme tokens."""
from __future__ import annotations


def build_stylesheet(colors) -> str:
    """Compile the full application QSS stylesheet from a Colors instance."""
    from ..icons import icon_path

    c = colors.colors
    m = colors.metrics
    font_family = colors.fontFamily
    mono_family = colors.monoFamily
    r_sm = int(m.get("radiusSm", 4))
    r_md = int(m.get("radiusMd", 8))
    f_body = int(m.get("fontBody", 12))
    f_cap = int(m.get("fontCaption", 11))
    f_small = float(m.get("fontSmall", 11.5))
    chevron_svg = str(icon_path("chevron-down")).replace("\\", "/")
    check_svg = str(icon_path("check")).replace("\\", "/")

    return f"""
/* ===== Global ===== */
QWidget {{
    font-family: "{font_family}", "Cantarell", "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: {f_body}px;
    color: {c["textPrimary"]};
    selection-background-color: {c["accent"]};
    selection-color: {c["onAccent"]};
}}

QMainWindow, QDialog {{
    background-color: {c["windowBg"]};
    color: {c["textPrimary"]};
}}

QWidget[role="headerBar"] {{
    background-color: {c["base"]};
    border-bottom: 1px solid {c["border"]};
}}

QWidget[role="sidebar"] {{
    background-color: {c["mantle"]};
    border-right: 1px solid {c["border"]};
}}

QWidget[role="sessionBar"] {{
    background-color: {c["mantle"]};
    border-bottom: 1px solid {c["border"]};
}}

QWidget[role="statusBar"] {{
    background-color: {c["mantle"]};
    border-top: 1px solid {c["border"]};
}}

QWidget[role="settingsRail"] {{
    background-color: {c["mantle"]};
    border-right: 1px solid {c["border"]};
}}

QWidget[role="footerBar"] {{
    background-color: {c["mantle"]};
    border-top: 1px solid {c["border"]};
}}

/* ===== Cards & Containers ===== */
QFrame[card="true"] {{
    background-color: {c["cardBg"]};
    border: 1px solid {c["border"]};
    border-radius: {r_md}px;
}}

QFrame[card="true"][surface="mantle"] {{
    background-color: {c["mantle"]};
}}

QFrame[card="true"][surface="base"] {{
    background-color: {c["base"]};
}}

QFrame[divider="h"] {{
    background-color: {c["divider"]};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}

QFrame[divider="v"] {{
    background-color: {c["divider"]};
    max-width: 1px;
    min-width: 1px;
    border: none;
}}

/* ===== Labels ===== */
QLabel {{
    background: transparent;
    border: none;
}}

QLabel[role="secondary"] {{
    color: {c["textSecondary"]};
}}

QLabel[role="muted"] {{
    color: {c["textMuted"]};
    font-size: {f_cap}px;
}}

QLabel[role="sectionLabel"] {{
    color: {c["textSecondary"]};
    font-size: {f_cap}px;
    font-weight: 600;
    letter-spacing: 0.4px;
}}

QLabel[role="pageTitle"] {{
    color: {c["textPrimary"]};
    font-size: {int(m.get("fontTitle1", 22))}px;
    font-weight: 600;
}}

QLabel[role="cardTitle"] {{
    color: {c["textPrimary"]};
    font-size: {int(m.get("fontBodyLarge", 14))}px;
    font-weight: 600;
}}

QLabel[role="mono"] {{
    font-family: "{mono_family}", "Noto Sans Mono", "DejaVu Sans Mono", monospace;
    font-size: {f_cap}px;
}}

QLabel[role="metricValue"] {{
    font-family: "{mono_family}", "Noto Sans Mono", "DejaVu Sans Mono", monospace;
    font-size: {int(m.get("fontValue", 20))}px;
    font-weight: 600;
    color: {c["textPrimary"]};
}}

QLabel[role="wordmark"] {{
    font-family: "{colors.displayFamily}", "Space Grotesk", "Noto Sans", sans-serif;
    font-size: 15px;
    font-weight: 700;
    color: {c["accent"]};
    letter-spacing: 1.4px;
}}

QLabel[role="error"] {{
    color: {c["danger"]};
    font-size: {f_cap}px;
}}

QLabel[role="warning"] {{
    color: {c["warning"]};
    font-size: {f_cap}px;
}}

QLabel[role="success"] {{
    color: {c["success"]};
    font-size: {f_cap}px;
}}

/* ===== Buttons ===== */
QPushButton {{
    background-color: {c["surface0"]};
    color: {c["textPrimary"]};
    border: 1px solid {c["borderStrong"]};
    border-radius: {r_sm + 2}px;
    padding: 6px 12px;
    font-weight: 500;
}}

QPushButton[compact="true"] {{
    padding: 4px 10px;
    font-size: {f_small:.1f}px;
    min-height: 20px;
}}

QPushButton:hover {{
    background-color: {c["cardHover"]};
    border-color: {c["surface2"]};
}}

QPushButton:pressed {{
    background-color: {c["surface1"]};
}}

QPushButton:focus {{
    border: 2px solid {c["focusRing"]};
    padding: 5px 11px;
}}

QPushButton[compact="true"]:focus {{
    border: 2px solid {c["focusRing"]};
    padding: 3px 9px;
}}

QPushButton:disabled {{
    background-color: {c["base"]};
    color: {c["textMuted"]};
    border-color: {c["border"]};
}}

QPushButton[variant="primary"] {{
    background-color: {c["accent"]};
    color: {c["onAccent"]};
    border: 1px solid {c["accent"]};
    font-weight: 600;
}}

QPushButton[variant="primary"]:hover {{
    background-color: {c["accentHover"]};
    border-color: {c["accentHover"]};
}}

QPushButton[variant="primary"]:pressed {{
    background-color: {c["accentPressed"]};
    border-color: {c["accentPressed"]};
}}

QPushButton[variant="primary"]:focus {{
    border: 2px solid {c["textPrimary"]};
    padding: 5px 11px;
}}

QPushButton[variant="primary"][compact="true"]:focus {{
    border: 2px solid {c["textPrimary"]};
    padding: 3px 9px;
}}

QPushButton[variant="primary"]:disabled {{
    background-color: {c["surface1"]};
    color: {c["textMuted"]};
    border-color: {c["border"]};
}}

QPushButton[variant="danger"] {{
    background-color: {c["danger"]};
    color: {c["onDanger"]};
    border: 1px solid {c["danger"]};
    font-weight: 600;
}}

QPushButton[variant="danger"]:hover {{
    background-color: {c["dangerHover"]};
    border-color: {c["dangerHover"]};
}}

QPushButton[variant="danger"]:pressed {{
    background-color: {c["dangerPressed"]};
    border-color: {c["dangerPressed"]};
}}

QPushButton[variant="ghost"] {{
    background-color: transparent;
    color: {c["textSecondary"]};
    border: 1px solid transparent;
}}

QPushButton[variant="ghost"]:hover {{
    background-color: {c["cardHover"]};
    color: {c["textPrimary"]};
    border-color: {c["border"]};
}}

QPushButton[variant="ghost"]:pressed {{
    background-color: {c["surface1"]};
}}

QPushButton[variant="ghost"]:focus {{
    border: 2px solid {c["focusRing"]};
    padding: 5px 11px;
}}

QPushButton[variant="ghost"][compact="true"]:focus {{
    border: 2px solid {c["focusRing"]};
    padding: 3px 9px;
}}

QPushButton[variant="ghost"]:checked {{
    background-color: {c["accentSoft"]};
    color: {c["accent"]};
    border-color: {c["accent"]};
}}

/* ===== Icon / Tool Buttons ===== */
QToolButton {{
    background-color: transparent;
    color: {c["textSecondary"]};
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    padding: 4px;
}}

QToolButton:hover {{
    background-color: {c["cardHover"]};
    color: {c["textPrimary"]};
}}

QToolButton:pressed {{
    background-color: {c["surface1"]};
}}

QToolButton:checked {{
    background-color: {c["accentSoft"]};
    color: {c["accent"]};
    border: 1px solid {c["accent"]};
}}

QToolButton:focus {{
    border: 2px solid {c["focusRing"]};
    padding: 3px;
}}

QToolButton:disabled {{
    color: {c["textMuted"]};
}}

QToolButton[role="navItem"] {{
    text-align: left;
    padding: 8px 10px;
    border-radius: {r_sm + 2}px;
    font-size: {f_small:.1f}px;
    font-weight: 500;
    color: {c["textSecondary"]};
    border: 1px solid transparent;
}}

QToolButton[role="navItem"]:hover {{
    background-color: {c["cardHover"]};
    color: {c["textPrimary"]};
}}

QToolButton[role="navItem"]:checked {{
    background-color: {c["sidebarActiveBg"]};
    color: {c["accent"]};
    font-weight: 600;
    border: 1px solid transparent;
}}

QToolButton[role="navItem"]:focus {{
    border: 2px solid {c["focusRing"]};
    padding: 7px 9px;
}}

QToolButton[role="segmented"] {{
    padding: 4px 10px;
    border-radius: {r_sm}px;
    color: {c["textMuted"]};
    font-size: {f_cap}px;
    font-weight: 500;
    border: 1px solid transparent;
}}

QToolButton[role="segmented"]:hover {{
    background-color: {c["cardHover"]};
    color: {c["textPrimary"]};
}}

QToolButton[role="segmented"]:checked {{
    background-color: {c["surface1"]};
    color: {c["textPrimary"]};
    font-weight: 600;
}}

/* ===== Inputs ===== */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox {{
    background-color: {c["inputBg"]};
    color: {c["textPrimary"]};
    border: 1px solid {c["inputBorder"]};
    border-radius: {r_sm}px;
    padding: 5px 8px;
}}

QLineEdit:hover, QPlainTextEdit:hover, QTextEdit:hover,
QSpinBox:hover, QDoubleSpinBox:hover {{
    border-color: {c["overlay0"]};
}}

QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus,
QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 2px solid {c["focusRing"]};
    padding: 4px 7px;
}}

QLineEdit[readOnly="true"]:focus, QPlainTextEdit[readOnly="true"]:focus, QTextEdit[readOnly="true"]:focus {{
    border: 1px solid {c["inputBorder"]};
    padding: 5px 8px;
}}

QLineEdit[error="true"], QPlainTextEdit[error="true"], QTextEdit[error="true"] {{
    border: 1px solid {c["danger"]};
}}

QLineEdit:disabled, QPlainTextEdit:disabled, QTextEdit:disabled,
QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background-color: {c["base"]};
    color: {c["textMuted"]};
    border-color: {c["border"]};
}}

/* ===== ComboBox ===== */
QComboBox {{
    background-color: {c["inputBg"]};
    color: {c["textPrimary"]};
    border: 1px solid {c["inputBorder"]};
    border-radius: {r_sm}px;
    padding: 4px 10px;
    min-height: 22px;
    combobox-popup: 0;
}}

QComboBox:hover {{
    border-color: {c["overlay0"]};
}}

QComboBox:focus {{
    border: 2px solid {c["focusRing"]};
    padding: 3px 9px;
}}

QComboBox:disabled {{
    background-color: {c["base"]};
    color: {c["textMuted"]};
    border-color: {c["border"]};
}}

QComboBox::drop-down {{
    border: none;
    width: 22px;
    subcontrol-origin: padding;
    subcontrol-position: top right;
}}

QComboBox::down-arrow {{
    image: url("{chevron_svg}");
    width: 12px;
    height: 12px;
}}

QComboBox QAbstractItemView {{
    background-color: {c["mantle"]};
    color: {c["textPrimary"]};
    border: 1px solid {c["borderStrong"]};
    border-radius: {r_sm + 2}px;
    selection-background-color: {c["accentSoft"]};
    selection-color: {c["textPrimary"]};
    outline: none;
    padding: 4px;
}}

/* ===== CheckBox ===== */
QCheckBox {{
    spacing: 8px;
    color: {c["textPrimary"]};
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: {r_sm}px;
    border: 1px solid {c["inputBorder"]};
    background-color: {c["inputBg"]};
}}

QCheckBox::indicator:hover {{
    border-color: {c["accent"]};
}}

QCheckBox::indicator:checked {{
    background-color: {c["accent"]};
    border-color: {c["accent"]};
    image: url("{check_svg}");
}}

QCheckBox::indicator:disabled {{
    background-color: {c["base"]};
    border-color: {c["border"]};
}}

QCheckBox:focus {{
    outline: 2px solid {c["focusRing"]};
}}

/* ===== Sliders ===== */
QSlider::groove:horizontal {{
    height: 4px;
    background: {c["surface1"]};
    border-radius: 2px;
}}

QSlider::sub-page:horizontal {{
    background: {c["accent"]};
    border-radius: 2px;
}}

QSlider::handle:horizontal {{
    background: {c["textPrimary"]};
    border: 2px solid {c["accent"]};
    width: 12px;
    height: 12px;
    margin: -5px 0;
    border-radius: 7px;
}}

QSlider::handle:horizontal:hover {{
    background: {c["accent"]};
}}

/* ===== ScrollBars & ScrollAreas ===== */
QScrollArea {{
    background: transparent;
    border: none;
}}

QScrollArea > QWidget > QWidget {{
    background: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: {c["surface2"]};
    min-height: 24px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical:hover {{
    background: {c["overlay0"]};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
    height: 0px;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 2px;
}}

QScrollBar::handle:horizontal {{
    background: {c["surface2"]};
    min-width: 24px;
    border-radius: 4px;
}}

QScrollBar::handle:horizontal:hover {{
    background: {c["overlay0"]};
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: none;
    width: 0px;
}}

/* ===== Lists / Tables / Trees ===== */
QListView, QListWidget, QTreeWidget, QTableWidget {{
    background-color: {c["mantle"]};
    border: 1px solid {c["border"]};
    border-radius: {r_md}px;
    outline: none;
    padding: 4px;
}}

QListView::item, QListWidget::item, QTreeWidget::item {{
    padding: 5px 8px;
    border-radius: {r_sm}px;
}}

QListView::item:hover, QListWidget::item:hover, QTreeWidget::item:hover {{
    background-color: {c["cardHover"]};
}}

QListView::item:selected, QListWidget::item:selected, QTreeWidget::item:selected {{
    background-color: {c["accentSoft"]};
    color: {c["textPrimary"]};
}}

QListWidget#profilesList::item {{
    padding: 9px 12px;
    font-size: 14px;
}}

/* ===== Menus ===== */
QMenu {{
    background-color: {c["mantle"]};
    color: {c["textPrimary"]};
    border: 1px solid {c["borderStrong"]};
    border-radius: {r_md}px;
    padding: 4px;
}}

QMenu::item {{
    padding: 6px 20px 6px 12px;
    border-radius: {r_sm}px;
}}

QMenu::item:selected {{
    background-color: {c["accentSoft"]};
    color: {c["textPrimary"]};
}}

QMenu::separator {{
    height: 1px;
    background-color: {c["divider"]};
    margin: 4px 6px;
}}

/* ===== ToolTips ===== */
QToolTip {{
    background-color: {c["mantle"]};
    color: {c["textPrimary"]};
    border: 1px solid {c["borderStrong"]};
    border-radius: {r_sm}px;
    padding: 4px 8px;
    font-size: {f_cap}px;
}}

/* ===== Banners / Badges / Chips ===== */
QFrame[role="banner"] {{
    border-radius: {r_md}px;
    border: 1px solid {c["border"]};
    background-color: {c["cardBg"]};
}}

QFrame[role="banner"][tone="warning"] {{
    background-color: {c["warningSoft"]};
    border-color: {c["warning"]};
}}

QFrame[role="banner"][tone="danger"] {{
    background-color: {c["dangerSoft"]};
    border-color: {c["danger"]};
}}

QFrame[role="banner"][tone="info"] {{
    background-color: {c["infoSoft"]};
    border-color: {c["info"]};
}}

QFrame[role="banner"][tone="success"] {{
    background-color: {c["successSoft"]};
    border-color: {c["success"]};
}}

QLabel[role="chip"] {{
    background-color: {c["surface0"]};
    color: {c["textSecondary"]};
    border: 1px solid {c["border"]};
    border-radius: {r_sm}px;
    padding: 2px 7px;
    font-size: {int(m.get("fontChip", 10))}px;
    font-weight: 500;
}}

QLabel[role="chip"][tone="accent"] {{
    background-color: {c["accentSoft"]};
    color: {c["accent"]};
    border-color: {c["accent"]};
}}

QLabel[role="chip"][tone="success"] {{
    background-color: {c["successSoft"]};
    color: {c["success"]};
    border-color: {c["success"]};
}}

QLabel[role="chip"][tone="warning"] {{
    background-color: {c["warningSoft"]};
    color: {c["warning"]};
    border-color: {c["warning"]};
}}

QLabel[role="chip"][tone="danger"] {{
    background-color: {c["dangerSoft"]};
    color: {c["danger"]};
    border-color: {c["danger"]};
}}

QWidget[role="segmentedGroup"] {{
    background-color: {c["base"]};
    border: 1px solid {c["border"]};
    border-radius: {r_sm + 2}px;
}}

QFrame[role="toast"] {{
    background-color: {c["surface1"]};
    color: {c["textPrimary"]};
    border: 1px solid {c["borderStrong"]};
    border-radius: {r_md}px;
}}

QSplitter::handle {{
    background-color: {c["border"]};
}}

QWidget[role="readerRoot"] {{
    background: transparent;
}}

QFrame[role="readerToolbar"] {{
    background-color: {c["toolbarBg"]};
    border-bottom: 1px solid {c["readerBorder"]};
    border-radius: 0px;
}}
"""
