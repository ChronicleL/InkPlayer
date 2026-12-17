"""底栏进度条的鼠标交互（离屏 Qt 真实发送鼠标事件）。"""

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from inkplayer.ui.control_bar import SLIDER_STEPS, ControlBar  # noqa: E402

DURATION_S = 100.0
BAR_WIDTH = 1000


@pytest.fixture
def bar(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    QApplication.instance() or QApplication([])
    widget = ControlBar()
    widget.resize(BAR_WIDTH, 60)
    widget.show()
    widget.set_duration(DURATION_S)
    yield widget
    widget.close()


def _point(slider, ratio: float) -> QPoint:
    return QPoint(round(slider.width() * ratio), slider.height() // 2)


def test_dragging_seek_bar_seeks_to_release_position(bar):
    # 回归：按下时没进入"按下"状态，拖动时滑块不跟手，还被播放进度拉回去，只能点击不能拖动
    seeks = []
    bar.seek_requested.connect(seeks.append)
    slider = bar._slider

    QTest.mousePress(slider, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _point(slider, 0.1))
    QTest.mouseMove(slider, _point(slider, 0.7))
    bar.set_position(5.0)  # 拖动中播放进度照常回写
    assert slider.value() == pytest.approx(0.7 * SLIDER_STEPS, abs=SLIDER_STEPS * 0.01)
    QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _point(slider, 0.7))

    assert seeks[-1] == pytest.approx(0.7 * DURATION_S, abs=1.0)
    bar.set_position(70.0)
    assert slider.value() == pytest.approx(0.7 * SLIDER_STEPS, abs=SLIDER_STEPS * 0.01)  # 松开后恢复跟随播放


def test_click_seeks_once(bar):
    seeks = []
    bar.seek_requested.connect(seeks.append)
    slider = bar._slider
    QTest.mouseClick(slider, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _point(slider, 0.4))
    assert len(seeks) == 1
    assert seeks[0] == pytest.approx(0.4 * DURATION_S, abs=1.0)
