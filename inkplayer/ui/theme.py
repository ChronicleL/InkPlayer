"""现代 mpv 风格主题样式表（深色护眼炭黑+暖橙 / 浅色）与内置矢量 SVG 图标。"""

from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

THEMES = ("dark", "light")

PALETTES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#111318",
        "surface": "#181B22",
        "surface_alt": "#20242D",
        "hover": "#2A303D",
        "border": "#2E3545",
        "text": "#ECF0F6",
        "muted": "#8F99AD",
        "accent": "#FF8A3D",
        "accent_hover": "#FFA05C",
        "accent_pressed": "#E67328",
        "accent_text": "#17191E",
        "slider_track": "#323949",
        "menu_bg": "#1B1F28",
    },
    "light": {
        "bg": "#F2F4F8",
        "surface": "#FFFFFF",
        "surface_alt": "#EBEEF4",
        "hover": "#E2E6EF",
        "border": "#D2D8E4",
        "text": "#181C24",
        "muted": "#5F6878",
        "accent": "#E86F24",
        "accent_hover": "#F58036",
        "accent_pressed": "#CC5C16",
        "accent_text": "#FFFFFF",
        "slider_track": "#D0D7E3",
        "menu_bg": "#FFFFFF",
    },
}

_SVG_PATHS: dict[str, str] = {
    "play": '<polygon points="7,5 19,12 7,19" fill="{c}"/>',
    "pause": '<rect x="6" y="5" width="4" height="14" rx="1" fill="{c}"/><rect x="14" y="5" width="4" height="14" rx="1" fill="{c}"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2" fill="{c}"/>',
    "prev": '<rect x="5" y="6" width="2.5" height="12" rx="1" fill="{c}"/><polygon points="18,6 9,12 18,18" fill="{c}"/>',
    "next": '<polygon points="6,6 15,12 6,18" fill="{c}"/><rect x="16.5" y="6" width="2.5" height="12" rx="1" fill="{c}"/>',
    "rewind": '<polygon points="12,6 4,12 12,18" fill="{c}"/><polygon points="20,6 12,12 20,18" fill="{c}"/>',
    "forward": '<polygon points="4,6 12,12 4,18" fill="{c}"/><polygon points="12,6 20,12 12,18" fill="{c}"/>',
    "volume": '<polygon points="4,9 8,9 13,5 13,19 8,15 4,15" fill="{c}"/><path d="M16 8.5a5 5 0 0 1 0 7M18.5 6a8.5 8.5 0 0 1 0 12" stroke="{c}" stroke-width="1.8" stroke-linecap="round" fill="none"/>',
    "mute": '<polygon points="4,9 8,9 13,5 13,19 8,15 4,15" fill="{c}"/><path d="M16 9l5 6M21 9l-5 6" stroke="{c}" stroke-width="1.8" stroke-linecap="round"/>',
    "subtitle": '<rect x="3" y="5" width="18" height="14" rx="2.5" stroke="{c}" stroke-width="1.7" fill="none"/><line x1="7" y1="13" x2="13" y2="13" stroke="{c}" stroke-width="1.7" stroke-linecap="round"/><line x1="15" y1="13" x2="17" y2="13" stroke="{c}" stroke-width="1.7" stroke-linecap="round"/><line x1="7" y1="16" x2="17" y2="16" stroke="{c}" stroke-width="1.7" stroke-linecap="round"/>',
    "audio": '<path d="M9 18V6l10-2v12" stroke="{c}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"/><circle cx="7" cy="18" r="2.3" fill="{c}"/><circle cx="17" cy="16" r="2.3" fill="{c}"/>',
    "beauty": '<path d="M12 3l1.9 4.6L18.5 9.5l-4.6 1.9L12 16l-1.9-4.6L5.5 9.5l4.6-1.9L12 3z" stroke="{c}" stroke-width="1.6" stroke-linejoin="round" fill="none"/><circle cx="18" cy="17.5" r="1.5" fill="{c}"/><circle cx="6.5" cy="17" r="1.2" fill="{c}"/>',
    "interp": '<rect x="3" y="6" width="8" height="12" rx="1.5" stroke="{c}" stroke-width="1.6" fill="none"/><path d="M14 6h5a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-5" stroke="{c}" stroke-width="1.6" stroke-dasharray="2.5 2" fill="none"/><path d="M10 12h6" stroke="{c}" stroke-width="1.8" stroke-linecap="round"/>',
    "demosaic": '<rect x="4" y="4" width="7" height="7" rx="1" fill="{c}" opacity="0.45"/><rect x="13" y="4" width="7" height="7" rx="1" stroke="{c}" stroke-width="1.6" fill="none"/><rect x="4" y="13" width="7" height="7" rx="1" stroke="{c}" stroke-width="1.6" fill="none"/><rect x="13" y="13" width="7" height="7" rx="1" fill="{c}"/>',
    "screenshot": '<rect x="3" y="6" width="18" height="13" rx="2.5" stroke="{c}" stroke-width="1.7" fill="none"/><circle cx="12" cy="12.5" r="3" stroke="{c}" stroke-width="1.7" fill="none"/><path d="M8.5 6l1.2-2h4.6l1.2 2" stroke="{c}" stroke-width="1.6" stroke-linejoin="round" fill="none"/>',
    "playlist": '<line x1="4" y1="7" x2="15" y2="7" stroke="{c}" stroke-width="1.8" stroke-linecap="round"/><line x1="4" y1="12" x2="15" y2="12" stroke="{c}" stroke-width="1.8" stroke-linecap="round"/><line x1="4" y1="17" x2="12" y2="17" stroke="{c}" stroke-width="1.8" stroke-linecap="round"/><polygon points="16,14 21,17 16,20" fill="{c}"/>',
    "fullscreen": '<path d="M4 9V5h4M16 5h4v4M20 15v4h-4M8 19H4v-4" stroke="{c}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"/>',
    "sliders": '<line x1="4" y1="7" x2="20" y2="7" stroke="{c}" stroke-width="1.7" stroke-linecap="round"/><circle cx="9" cy="7" r="2.2" fill="{c}"/><line x1="4" y1="12" x2="20" y2="12" stroke="{c}" stroke-width="1.7" stroke-linecap="round"/><circle cx="15" cy="12" r="2.2" fill="{c}"/><line x1="4" y1="17" x2="20" y2="17" stroke="{c}" stroke-width="1.7" stroke-linecap="round"/><circle cx="10" cy="17" r="2.2" fill="{c}"/>',
}


def svg_icon(name: str, color: str, size: int = 20) -> QIcon:
    body = _SVG_PATHS.get(name, "")
    xml = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body.format(c=color)}</svg>'
    renderer = QSvgRenderer(QByteArray(xml.encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


def palette_for(theme: str) -> dict[str, str]:
    return PALETTES.get(theme, PALETTES["dark"])


def build_stylesheet(theme: str) -> str:
    p = palette_for(theme)
    return f"""
    QMainWindow, QDialog {{
        background-color: {p['bg']};
        color: {p['text']};
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
        font-size: 13px;
    }}
    QMenuBar {{
        background-color: {p['surface']};
        color: {p['text']};
        border-bottom: 1px solid {p['border']};
        padding: 2px 6px;
    }}
    QMenuBar::item {{
        padding: 5px 10px;
        border-radius: 5px;
    }}
    QMenuBar::item:selected {{
        background-color: {p['hover']};
    }}
    QMenu {{
        background-color: {p['menu_bg']};
        color: {p['text']};
        border: 1px solid {p['border']};
        border-radius: 8px;
        padding: 4px;
    }}
    QMenu::item {{
        padding: 6px 22px 6px 14px;
        border-radius: 5px;
    }}
    QMenu::item:selected {{
        background-color: {p['accent']};
        color: {p['accent_text']};
    }}
    QStatusBar {{
        background-color: {p['surface']};
        color: {p['muted']};
        border-top: 1px solid {p['border']};
    }}
    QWidget#controlBar {{
        background-color: {p['surface']};
        border-top: 1px solid {p['border']};
    }}
    QToolButton, QPushButton {{
        background-color: {p['surface_alt']};
        color: {p['text']};
        border: 1px solid {p['border']};
        border-radius: 7px;
        padding: 5px 10px;
        min-height: 24px;
    }}
    QToolButton:hover, QPushButton:hover {{
        background-color: {p['hover']};
        border-color: {p['accent']};
    }}
    QToolButton:checked, QPushButton:checked {{
        background-color: {p['accent']};
        color: {p['accent_text']};
        border-color: {p['accent']};
        font-weight: 600;
    }}
    QToolButton#iconBtn {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 7px;
        padding: 4px;
        min-width: 28px;
        min-height: 28px;
    }}
    QToolButton#iconBtn:hover {{
        background-color: {p['hover']};
    }}
    QToolButton#iconBtn:checked {{
        background-color: {p['accent']};
        color: {p['accent_text']};
    }}
    QPushButton#playPrimaryBtn {{
        background-color: {p['accent']};
        color: {p['accent_text']};
        border: none;
        border-radius: 17px;
        min-width: 34px;
        max-width: 34px;
        min-height: 34px;
        max-height: 34px;
        padding: 0px;
    }}
    QPushButton#playPrimaryBtn:hover {{
        background-color: {p['accent_hover']};
    }}
    QPushButton#playPrimaryBtn:pressed {{
        background-color: {p['accent_pressed']};
    }}
    QPushButton#presetBtn {{
        padding: 5px 11px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel#timeLabel {{
        color: {p['text']};
        font-family: "Cascadia Mono", "Consolas", "Microsoft YaHei UI", monospace;
        font-size: 12px;
        padding: 0 6px;
    }}
    QLabel#sectionTitle {{
        color: {p['accent']};
        font-weight: 600;
        font-size: 13px;
        padding-top: 6px;
    }}
    QLabel#hintLabel {{
        color: {p['muted']};
        font-size: 12px;
    }}
    QSlider::groove:horizontal {{
        height: 5px;
        background: {p['slider_track']};
        border-radius: 2px;
    }}
    QSlider::sub-page:horizontal {{
        background: {p['accent']};
        border-radius: 2px;
    }}
    QSlider::handle:horizontal {{
        background: {p['accent']};
        border: 2px solid {p['surface']};
        width: 13px;
        height: 13px;
        margin: -5px 0;
        border-radius: 7px;
    }}
    QSlider::handle:horizontal:hover {{
        background: {p['accent_hover']};
    }}
    QComboBox, QLineEdit, QPlainTextEdit, QSpinBox {{
        background-color: {p['surface_alt']};
        color: {p['text']};
        border: 1px solid {p['border']};
        border-radius: 6px;
        padding: 4px 8px;
    }}
    QComboBox:focus, QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus {{
        border-color: {p['accent']};
    }}
    QDockWidget {{
        color: {p['text']};
        titlebar-close-icon: none;
    }}
    QDockWidget::title {{
        background-color: {p['surface']};
        border-bottom: 1px solid {p['border']};
        padding: 7px 10px;
        font-weight: 600;
    }}
    QListWidget {{
        background-color: {p['bg']};
        color: {p['text']};
        border: none;
        outline: none;
        padding: 4px;
    }}
    QListWidget::item {{
        padding: 7px 10px;
        border-radius: 6px;
    }}
    QListWidget::item:hover {{
        background-color: {p['hover']};
    }}
    QListWidget::item:selected {{
        background-color: {p['accent']};
        color: {p['accent_text']};
        font-weight: 600;
    }}
    QTabWidget::pane {{
        border: 1px solid {p['border']};
        border-radius: 6px;
        background-color: {p['surface']};
    }}
    QTabBar::tab {{
        background-color: {p['surface_alt']};
        color: {p['muted']};
        padding: 6px 14px;
        margin-right: 2px;
        border-top-left-radius: 6px;
        border-top-right-radius: 6px;
    }}
    QTabBar::tab:selected {{
        background-color: {p['surface']};
        color: {p['accent']};
        font-weight: 600;
    }}
    QProgressBar {{
        background-color: {p['surface_alt']};
        border: 1px solid {p['border']};
        border-radius: 5px;
        text-align: center;
        color: {p['text']};
        height: 14px;
    }}
    QProgressBar::chunk {{
        background-color: {p['accent']};
        border-radius: 4px;
    }}
    """
