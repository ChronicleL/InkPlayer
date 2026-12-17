"""只装基础依赖（PySide6 + python-mpv）时，主程序必须能导入启动。

可选依赖（AI 库、VapourSynth 等）只能在用到的函数里导入；一旦有人在启动路径上顶层导入，
`uv sync` 不带可选依赖的用户就会在启动时直接崩溃。
"""

import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# pyproject.toml 中各可选依赖组提供的顶层模块
OPTIONAL_MODULES = (
    "numpy", "cv2", "av", "onnxruntime", "mediapipe", "vapoursynth",
    "faster_whisper", "ctranslate2", "transformers", "sentencepiece", "huggingface_hub",
)
TIMEOUT_S = 60


def test_app_imports_without_optional_dependencies():
    # 在子进程里屏蔽可选模块，避免影响本测试进程里已导入的 numpy 等
    script = (
        "import sys\n"
        f"for name in {OPTIONAL_MODULES!r}:\n"
        "    sys.modules[name] = None\n"
        "import inkplayer.app\n"
        "import inkplayer.ui.main_window\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=PROJECT_ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_S,
    )
    assert result.returncode == 0, result.stderr[-2000:]
