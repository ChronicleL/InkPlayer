"""主题与图标。"""

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QByteArray, QSize, Qt  # noqa: E402
from PySide6.QtGui import QPainter, QPixmap  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from inkplayer.ui import theme  # noqa: E402


@pytest.fixture(autouse=True)
def app(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("ratio", [1.5, 2.0])
def test_icons_are_rendered_natively_at_high_dpi(ratio):
    # 回归：只渲染逻辑尺寸的像素图，150% / 200% 缩放下被放大而发虚
    size, color = 16, "#FFFFFF"
    icon = theme.svg_icon("play", color, size)
    got = icon.pixmap(QSize(size, size), ratio).toImage()

    xml = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{theme._SVG_PATHS["play"].format(c=color)}</svg>'
    pixels = round(size * ratio)
    native_pixmap = QPixmap(pixels, pixels)
    native_pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(native_pixmap)
    QSvgRenderer(QByteArray(xml.encode("utf-8"))).render(painter)
    painter.end()
    native = native_pixmap.toImage()
    assert got.size() == native.size()
    assert got == native.convertToFormat(got.format())  # 原生渲染，而不是把小图放大


def test_icon_at_normal_scale_is_unchanged():
    icon = theme.svg_icon("play", "#FFFFFF", 16)
    assert icon.pixmap(QSize(16, 16), 1.0).size() == QSize(16, 16)
