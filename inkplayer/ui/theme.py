"""PotPlayer 风格暗黑极简主题（深炭黑 + 琥珀金细点缀 / 浅色切换）与矢量 SVG 图标。"""

from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

THEMES = ("dark", "light")
ICON_DEVICE_RATIOS = (1.0, 1.25, 1.5, 2.0, 3.0)  # Windows 常见的显示缩放比例

PALETTES: dict[str, dict[str, str]] = {
    "dark": {
        "video_bg": "#0B0C0E",
        "bg": "#121316",
        "bar": "#18191C",
        "sidebar": "#1D1F24",
        "surface_alt": "#24272E",
        "hover": "#2B2F38",
        "border": "#282B33",
        "text": "#C8CBD2",
        "text_bright": "#F0F2F6",
        "muted": "#6E7480",
        "accent": "#E5A93C",
        "accent_hover": "#F0B954",
        "accent_text": "#15161A",
        "track": "#30343E",
        "menu_bg": "#1B1D22",
        "danger_hover": "#C93B3B",
    },
    "light": {
        "video_bg": "#1A1C20",
        "bg": "#F2F4F8",
        "bar": "#F7F8FA",
        "sidebar": "#FFFFFF",
        "surface_alt": "#EBEEF4",
        "hover": "#E2E6EF",
        "border": "#D5DBE5",
        "text": "#2A2F3A",
        "text_bright": "#11141B",
        "muted": "#6E7787",
        "accent": "#D48817",
        "accent_hover": "#E59A2B",
        "accent_text": "#FFFFFF",
        "track": "#D0D6E2",
        "menu_bg": "#FFFFFF",
        "danger_hover": "#D94343",
    },
}

_SVG_PATHS: dict[str, str] = {
    "play": '<polygon points="7,5 19,12 7,19" fill="{c}"/>',
    "pause": '<rect x="6" y="5" width="3.8" height="14" rx="1" fill="{c}"/><rect x="14.2" y="5" width="3.8" height="14" rx="1" fill="{c}"/>',
    "stop": '<rect x="6.5" y="6.5" width="11" height="11" rx="1.5" fill="{c}"/>',
    "prev": '<rect x="5" y="6" width="2.2" height="12" rx="0.8" fill="{c}"/><polygon points="18,6 9,12 18,18" fill="{c}"/>',
    "next": '<polygon points="6,6 15,12 6,18" fill="{c}"/><rect x="16.8" y="6" width="2.2" height="12" rx="0.8" fill="{c}"/>',
    "open": '<polygon points="12,5 19,12 5,12" fill="{c}"/><rect x="5" y="15" width="14" height="2.6" rx="0.8" fill="{c}"/>',
    "volume": '<polygon points="4,9.5 8,9.5 13,5.5 13,18.5 8,14.5 4,14.5" fill="{c}"/><path d="M15.8 8.8a4.6 4.6 0 0 1 0 6.4M18.3 6.5a8 8 0 0 1 0 11" stroke="{c}" stroke-width="1.6" stroke-linecap="round" fill="none"/>',
    "mute": '<polygon points="4,9.5 8,9.5 13,5.5 13,18.5 8,14.5 4,14.5" fill="{c}"/><path d="M16 9.5l5 5M21 9.5l-5 5" stroke="{c}" stroke-width="1.6" stroke-linecap="round"/>',
    "audio": '<path d="M9 17.5V6l9-2v11.5" stroke="{c}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" fill="none"/><circle cx="7" cy="17.5" r="2.2" fill="{c}"/><circle cx="16" cy="15.5" r="2.2" fill="{c}"/>',
    "subtitle": '<rect x="3.5" y="5.5" width="17" height="13" rx="2" stroke="{c}" stroke-width="1.5" fill="none"/><line x1="7" y1="13" x2="12.5" y2="13" stroke="{c}" stroke-width="1.5" stroke-linecap="round"/><line x1="14.5" y1="13" x2="17" y2="13" stroke="{c}" stroke-width="1.5" stroke-linecap="round"/><line x1="7" y1="16" x2="17" y2="16" stroke="{c}" stroke-width="1.5" stroke-linecap="round"/>',
    "beauty": '<path d="M12 3.5l1.7 4.3L18 9.5l-4.3 1.7L12 15.5l-1.7-4.3L6 9.5l4.3-1.7L12 3.5z" stroke="{c}" stroke-width="1.5" stroke-linejoin="round" fill="none"/><circle cx="17.8" cy="17.5" r="1.3" fill="{c}"/>',
    "sliders": '<line x1="5" y1="8" x2="19" y2="8" stroke="{c}" stroke-width="1.5" stroke-linecap="round"/><circle cx="9" cy="8" r="1.9" fill="{c}"/><line x1="5" y1="12" x2="19" y2="12" stroke="{c}" stroke-width="1.5" stroke-linecap="round"/><circle cx="15" cy="12" r="1.9" fill="{c}"/><line x1="5" y1="16" x2="19" y2="16" stroke="{c}" stroke-width="1.5" stroke-linecap="round"/><circle cx="10.5" cy="16" r="1.9" fill="{c}"/>',
    "interp": '<rect x="3.5" y="6.5" width="7.5" height="11" rx="1.2" stroke="{c}" stroke-width="1.5" fill="none"/><path d="M14 6.5h4.5a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H14" stroke="{c}" stroke-width="1.5" stroke-dasharray="2.4 2" fill="none"/><path d="M10.5 12h5.5" stroke="{c}" stroke-width="1.6" stroke-linecap="round"/>',
    "demosaic": '<rect x="4.5" y="4.5" width="6.5" height="6.5" rx="1" fill="{c}" opacity="0.45"/><rect x="13" y="4.5" width="6.5" height="6.5" rx="1" stroke="{c}" stroke-width="1.5" fill="none"/><rect x="4.5" y="13" width="6.5" height="6.5" rx="1" stroke="{c}" stroke-width="1.5" fill="none"/><rect x="13" y="13" width="6.5" height="6.5" rx="1" fill="{c}"/>',
    "screenshot": '<rect x="3.5" y="6.5" width="17" height="12" rx="2" stroke="{c}" stroke-width="1.5" fill="none"/><circle cx="12" cy="12.5" r="2.8" stroke="{c}" stroke-width="1.5" fill="none"/>',
    "playlist": '<line x1="4" y1="7" x2="15" y2="7" stroke="{c}" stroke-width="1.6" stroke-linecap="round"/><line x1="4" y1="12" x2="15" y2="12" stroke="{c}" stroke-width="1.6" stroke-linecap="round"/><line x1="4" y1="17" x2="11.5" y2="17" stroke="{c}" stroke-width="1.6" stroke-linecap="round"/><polygon points="15.5,14.2 20.5,17 15.5,19.8" fill="{c}"/>',
    "settings": '<circle cx="12" cy="12" r="2.8" stroke="{c}" stroke-width="1.6" fill="none"/><path d="M12 4.5v2M12 17.5v2M4.5 12h2M17.5 12h2M6.7 6.7l1.4 1.4M15.9 15.9l1.4 1.4M17.3 6.7l-1.4 1.4M8.1 15.9l-1.4 1.4" stroke="{c}" stroke-width="1.6" stroke-linecap="round"/>',
    "fullscreen": '<path d="M4.5 9V5.5H8M16 5.5h3.5V9M19.5 15v3.5H16M8 18.5H4.5V15" stroke="{c}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" fill="none"/>',
    "pin": '<path d="M9 4h6l-1 5 2.5 2.5v1.5H13v5.5l-1 1.5-1-1.5V13H7.5v-1.5L10 9z" stroke="{c}" stroke-width="1.4" stroke-linejoin="round" fill="none"/>',
    "theme": '<path d="M14.5 4.5a7.5 7.5 0 1 0 5 11.8 6 6 0 0 1-5-11.8z" stroke="{c}" stroke-width="1.6" stroke-linejoin="round" fill="none"/>',
    "minimize": '<line x1="6" y1="12" x2="18" y2="12" stroke="{c}" stroke-width="1.6" stroke-linecap="round"/>',
    "maximize": '<rect x="6.5" y="6.5" width="11" height="11" rx="1" stroke="{c}" stroke-width="1.5" fill="none"/>',
    "close": '<path d="M7 7l10 10M17 7L7 17" stroke="{c}" stroke-width="1.6" stroke-linecap="round"/>',
    "plus": '<path d="M12 6v12M6 12h12" stroke="{c}" stroke-width="1.7" stroke-linecap="round"/>',
    "minus": '<line x1="6" y1="12" x2="18" y2="12" stroke="{c}" stroke-width="1.7" stroke-linecap="round"/>',
    "trash": '<path d="M5 7h14M9.5 7V5h5v2M7.5 7l.8 11.5h7.4L16.5 7" stroke="{c}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>',
    "watermark_play": '<circle cx="12" cy="12" r="9.5" fill="{c}" opacity="0.18"/><polygon points="10,8 17,12 10,16" fill="{c}" opacity="0.55"/>',
}


def _render_svg(renderer: QSvgRenderer, pixels: int) -> QPixmap:
    pixmap = QPixmap(pixels, pixels)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return pixmap


def svg_icon(name: str, color: str, size: int = 18) -> QIcon:
    """按常见的屏幕缩放比例各渲染一张，Qt 按当前屏幕挑最合适的；
    只渲染逻辑尺寸的话，150% / 200% 缩放下图标会被放大而发虚。"""
    body = _SVG_PATHS.get(name, "")
    xml = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body.format(c=color)}</svg>'
    renderer = QSvgRenderer(QByteArray(xml.encode("utf-8")))
    icon = QIcon()
    for ratio in ICON_DEVICE_RATIOS:
        pixmap = _render_svg(renderer, round(size * ratio))
        pixmap.setDevicePixelRatio(ratio)
        icon.addPixmap(pixmap)
    return icon


def palette_for(theme: str) -> dict[str, str]:
    return PALETTES.get(theme, PALETTES["dark"])


def build_stylesheet(theme: str) -> str:
    p = palette_for(theme)
    return f"""
    QMainWindow, QDialog {{
        background-color: {p['bg']};
        color: {p['text']};
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
        font-size: 12px;
    }}
    QWidget#titleBar {{
        background-color: {p['bar']};
        border-bottom: 1px solid {p['border']};
    }}
    QPushButton#brandMenuBtn {{
        background-color: transparent;
        color: {p['text_bright']};
        border: none;
        border-radius: 4px;
        padding: 3px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#brandMenuBtn:hover {{
        background-color: {p['hover']};
    }}
    QLabel#titleText {{
        color: {p['muted']};
        font-size: 12px;
    }}
    QWidget#videoHost {{
        background-color: {p['video_bg']};
    }}
    QLabel#watermarkText {{
        color: {p['muted']};
        font-size: 24px;
        font-weight: 600;
        letter-spacing: 0.5px;
    }}
    QWidget#controlBar {{
        background-color: {p['bar']};
        border-top: 1px solid {p['border']};
    }}
    QWidget#playlistPanel {{
        background-color: {p['sidebar']};
        border-left: 1px solid {p['border']};
    }}
    QWidget#playlistHeader {{
        background-color: {p['bar']};
        border-bottom: 1px solid {p['border']};
    }}
    QWidget#playlistFooter {{
        background-color: {p['bar']};
        border-top: 1px solid {p['border']};
    }}
    QMenu {{
        background-color: {p['menu_bg']};
        color: {p['text']};
        border: 1px solid {p['border']};
        border-radius: 4px;
        padding: 4px;
    }}
    QMenu::item {{
        padding: 5px 24px 5px 14px;
        border-radius: 3px;
    }}
    QMenu::item:selected {{
        background-color: {p['hover']};
        color: {p['accent']};
    }}
    QMenu::separator {{
        height: 1px;
        background: {p['border']};
        margin: 4px 6px;
    }}
    QStatusBar {{
        background-color: {p['bar']};
        color: {p['muted']};
        border-top: 1px solid {p['border']};
        font-size: 11px;
    }}
    QToolButton, QPushButton {{
        background-color: {p['surface_alt']};
        color: {p['text']};
        border: 1px solid {p['border']};
        border-radius: 4px;
        padding: 4px 10px;
        min-height: 22px;
    }}
    QToolButton:hover, QPushButton:hover {{
        background-color: {p['hover']};
        color: {p['text_bright']};
        border-color: {p['accent']};
    }}
    QToolButton#flatIconBtn {{
        background-color: transparent;
        border: none;
        border-radius: 4px;
        padding: 3px;
        min-width: 24px;
        min-height: 24px;
    }}
    QToolButton#flatIconBtn::menu-indicator {{
        image: none;
        width: 0px;
    }}
    QToolButton#flatIconBtn:hover {{
        background-color: {p['hover']};
    }}
    QToolButton#flatIconBtn:checked {{
        background-color: {p['surface_alt']};
        color: {p['accent']};
    }}
    QToolButton#winCloseBtn {{
        background-color: transparent;
        border: none;
        border-radius: 0px;
        min-width: 34px;
        min-height: 28px;
    }}
    QToolButton#winCloseBtn:hover {{
        background-color: {p['danger_hover']};
    }}
    QToolButton#winCtrlBtn {{
        background-color: transparent;
        border: none;
        border-radius: 0px;
        min-width: 32px;
        min-height: 28px;
    }}
    QToolButton#winCtrlBtn:hover {{
        background-color: {p['hover']};
    }}
    QToolButton#winCtrlBtn:checked {{
        color: {p['accent']};
    }}
    QToolButton#compactTextBtn {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 4px;
        color: {p['text']};
        padding: 2px 6px;
        min-height: 22px;
        font-size: 11px;
    }}
    QToolButton#compactTextBtn:hover {{
        background-color: {p['hover']};
        color: {p['text_bright']};
    }}
    QToolButton#compactTextBtn:checked {{
        color: {p['accent']};
        border-color: {p['border']};
        background-color: {p['surface_alt']};
    }}
    QComboBox#speedCombo {{
        background-color: transparent;
        border: none;
        color: {p['text']};
        padding: 2px 4px;
        font-size: 11px;
    }}
    QComboBox#speedCombo:hover {{
        background-color: {p['hover']};
        border-radius: 4px;
    }}
    QPushButton#presetBtn {{
        padding: 4px 9px;
        font-size: 11px;
    }}
    QLabel#timeLabel {{
        color: {p['muted']};
        font-family: "Cascadia Mono", "Consolas", monospace;
        font-size: 11px;
        padding: 0 6px;
    }}
    QLabel#sectionTitle {{
        color: {p['accent']};
        font-weight: 600;
        font-size: 12px;
        padding-top: 6px;
    }}
    QLabel#hintLabel {{
        color: {p['muted']};
        font-size: 11px;
    }}
    /* 细长暗金进度条与音量条 */
    QSlider#seekSlider::groove:horizontal {{
        height: 3px;
        background: {p['track']};
        border-radius: 1px;
    }}
    QSlider#seekSlider::sub-page:horizontal {{
        background: {p['accent']};
        border-radius: 1px;
    }}
    QSlider#seekSlider::handle:horizontal {{
        background: {p['accent']};
        width: 8px;
        height: 8px;
        margin: -3px 0;
        border-radius: 4px;
    }}
    QSlider#seekSlider::handle:horizontal:hover {{
        background: {p['accent_hover']};
        width: 11px;
        height: 11px;
        margin: -4px 0;
        border-radius: 5px;
    }}
    QSlider::groove:horizontal {{
        height: 3px;
        background: {p['track']};
        border-radius: 1px;
    }}
    QSlider::sub-page:horizontal {{
        background: {p['accent']};
        border-radius: 1px;
    }}
    QSlider::handle:horizontal {{
        background: {p['text_bright']};
        border: 1px solid {p['accent']};
        width: 10px;
        height: 10px;
        margin: -4px 0;
        border-radius: 5px;
    }}
    QComboBox, QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox {{
        background-color: {p['surface_alt']};
        color: {p['text_bright']};
        border: 1px solid {p['border']};
        border-radius: 4px;
        padding: 3px 6px;
    }}
    QComboBox:focus, QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border-color: {p['accent']};
    }}
    QListWidget {{
        background-color: {p['sidebar']};
        color: {p['text']};
        border: none;
        outline: none;
        padding: 4px;
    }}
    QListWidget::item {{
        padding: 6px 8px;
        border-radius: 3px;
    }}
    QListWidget::item:hover {{
        background-color: {p['hover']};
        color: {p['text_bright']};
    }}
    QListWidget::item:selected {{
        background-color: {p['surface_alt']};
        color: {p['accent']};
        font-weight: 600;
    }}
    QTabWidget::pane {{
        border: 1px solid {p['border']};
        border-radius: 4px;
        background-color: {p['bar']};
    }}
    QTabBar::tab {{
        background-color: {p['bg']};
        color: {p['muted']};
        padding: 6px 14px;
        margin-right: 2px;
    }}
    QTabBar::tab:selected {{
        background-color: {p['bar']};
        color: {p['accent']};
        font-weight: 600;
    }}
    QProgressBar {{
        background-color: {p['surface_alt']};
        border: 1px solid {p['border']};
        border-radius: 3px;
        text-align: center;
        color: {p['text_bright']};
        height: 12px;
        font-size: 10px;
    }}
    QProgressBar::chunk {{
        background-color: {p['accent']};
    }}
    QToolTip {{
        background-color: {p['menu_bg']};
        color: {p['text_bright']};
        border: 1px solid {p['border']};
        padding: 4px 8px;
        font-size: 11px;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 7px;
        margin: 2px 1px;
    }}
    QScrollBar::handle:vertical {{
        background: {p['track']};
        border-radius: 3px;
        min-height: 24px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {p['muted']};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: transparent;
        height: 0px;
    }}
    QTableWidget {{
        background-color: {p['sidebar']};
        color: {p['text']};
        border: 1px solid {p['border']};
        border-radius: 4px;
        gridline-color: {p['border']};
        selection-background-color: {p['surface_alt']};
        selection-color: {p['text_bright']};
    }}
    QHeaderView::section {{
        background-color: {p['bar']};
        color: {p['muted']};
        border: none;
        border-bottom: 1px solid {p['border']};
        padding: 5px 8px;
        font-weight: 600;
        font-size: 11px;
    }}
    """
