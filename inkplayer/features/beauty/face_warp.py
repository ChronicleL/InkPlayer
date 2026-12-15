"""基于 MediaPipe 人脸关键点与局部液化映射的实时五官塑形（瘦脸、大眼、V 下巴、瘦鼻）。"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

# MediaPipe 468/478 点人脸关键点索引（左右从图像视角定义，对称处理）
LEFT_EYE_RING = (33, 133, 159, 145)
RIGHT_EYE_RING = (362, 263, 386, 374)
LEFT_CHEEK_PTS = (234, 93, 132, 58, 172, 136)
RIGHT_CHEEK_PTS = (454, 323, 361, 288, 397, 365)
CHIN_TIP_PT = 152
CHIN_SIDE_PTS = (148, 176, 377, 400)
LEFT_NOSE_PT = 129
RIGHT_NOSE_PT = 358
NOSE_CENTER_PT = 4
FACE_CENTER_PT = 1

DETECT_MAX_SIDE = 320
DETECT_INTERVAL = 2
GRID_SCALE = 4
EMA_ALPHA = 0.65
MAX_FACES = 2


def _mean_pt(landmarks: Any, indices: tuple[int, ...], w: int, h: int) -> np.ndarray:
    xs = [landmarks[i].x * w for i in indices]
    ys = [landmarks[i].y * h for i in indices]
    return np.array([sum(xs) / len(xs), sum(ys) / len(ys)], dtype=np.float32)


def _pt(landmarks: Any, idx: int, w: int, h: int) -> np.ndarray:
    lm = landmarks[idx]
    return np.array([lm.x * w, lm.y * h], dtype=np.float32)


def _apply_magnify(
    dx: np.ndarray,
    dy: np.ndarray,
    grid_x: np.ndarray,
    grid_y: np.ndarray,
    center: np.ndarray,
    radius: float,
    strength: float,
) -> None:
    """局部径向放大（用于大眼），直接累加逆向采样偏移到 dx, dy。"""
    if radius <= 1.0 or strength <= 0.0:
        return
    vx = grid_x - center[0]
    vy = grid_y - center[1]
    r2 = vx * vx + vy * vy
    rad2 = radius * radius
    mask = r2 < rad2
    if not np.any(mask):
        return
    factor = -strength * (1.0 - r2[mask] / rad2)
    dx[mask] += vx[mask] * factor
    dy[mask] += vy[mask] * factor


def _apply_push(
    dx: np.ndarray,
    dy: np.ndarray,
    grid_x: np.ndarray,
    grid_y: np.ndarray,
    src: np.ndarray,
    dst: np.ndarray,
    radius: float,
    strength: float,
) -> None:
    """局部平滑推挤液化（用于瘦脸 / V 下巴 / 瘦鼻）。"""
    if radius <= 1.0 or strength <= 0.0:
        return
    vx = grid_x - src[0]
    vy = grid_y - src[1]
    r2 = vx * vx + vy * vy
    rad2 = radius * radius
    mask = r2 < rad2
    if not np.any(mask):
        return
    # 平滑四次多项式衰减，保证边界导数为 0 不产生边缘折痕
    falloff = 1.0 - r2[mask] / rad2
    weight = strength * falloff * falloff
    push = dst - src
    dx[mask] -= push[0] * weight
    dy[mask] -= push[1] * weight


def warp_frame_with_landmarks(
    frame_rgb: np.ndarray,
    faces_pts: list[np.ndarray],
    params: dict[str, float],
) -> np.ndarray:
    """根据人脸关键点像素坐标列表 (N, 468+, 2) 对 RGB 图像做局部液化变形。"""
    slim_face = float(params.get("slim_face", 0.0))
    big_eyes = float(params.get("big_eyes", 0.0))
    chin_v = float(params.get("chin_v", 0.0))
    slim_nose = float(params.get("slim_nose", 0.0))
    if not faces_pts or max(slim_face, big_eyes, chin_v, slim_nose) <= 0.0:
        return frame_rgb

    import cv2

    h, w = frame_rgb.shape[:2]
    gw = max(2, w // GRID_SCALE)
    gh = max(2, h // GRID_SCALE)
    gx_1d = np.linspace(0.0, w - 1.0, gw, dtype=np.float32)
    gy_1d = np.linspace(0.0, h - 1.0, gh, dtype=np.float32)
    grid_x, grid_y = np.meshgrid(gx_1d, gy_1d)
    dx = np.zeros_like(grid_x)
    dy = np.zeros_like(grid_y)

    for pts in faces_pts:
        face_center = pts[FACE_CENTER_PT]
        nose_center = pts[NOSE_CENTER_PT]
        left_eye_c = pts[list(LEFT_EYE_RING)].mean(axis=0)
        right_eye_c = pts[list(RIGHT_EYE_RING)].mean(axis=0)
        eye_span = float(np.linalg.norm(right_eye_c - left_eye_c))
        if eye_span < 8.0:
            continue

        # 1. 大眼
        if big_eyes > 0.0:
            eye_r = eye_span * 0.36
            eye_k = big_eyes * 0.32
            _apply_magnify(dx, dy, grid_x, grid_y, left_eye_c, eye_r, eye_k)
            _apply_magnify(dx, dy, grid_x, grid_y, right_eye_c, eye_r, eye_k)

        # 2. 瘦脸（左右两颊轮廓向面部中心收窄）
        if slim_face > 0.0:
            cheek_r = eye_span * 1.15
            cheek_k = slim_face * 0.16
            for idx in LEFT_CHEEK_PTS:
                _apply_push(dx, dy, grid_x, grid_y, pts[idx], face_center, cheek_r, cheek_k)
            for idx in RIGHT_CHEEK_PTS:
                _apply_push(dx, dy, grid_x, grid_y, pts[idx], face_center, cheek_r, cheek_k)

        # 3. V 下巴（收下颌侧边并微提下巴）
        if chin_v > 0.0:
            chin_r = eye_span * 0.85
            chin_k = chin_v * 0.14
            for idx in CHIN_SIDE_PTS:
                _apply_push(dx, dy, grid_x, grid_y, pts[idx], pts[CHIN_TIP_PT], chin_r * 0.85, chin_k)
            _apply_push(dx, dy, grid_x, grid_y, pts[CHIN_TIP_PT], face_center, chin_r, chin_k * 0.85)

        # 4. 瘦鼻（鼻翼向鼻中轴收窄）
        if slim_nose > 0.0:
            nose_r = eye_span * 0.42
            nose_k = slim_nose * 0.22
            _apply_push(dx, dy, grid_x, grid_y, pts[LEFT_NOSE_PT], nose_center, nose_r, nose_k)
            _apply_push(dx, dy, grid_x, grid_y, pts[RIGHT_NOSE_PT], nose_center, nose_r, nose_k)

    full_dx = cv2.resize(dx, (w, h), interpolation=cv2.INTER_LINEAR)
    full_dy = cv2.resize(dy, (w, h), interpolation=cv2.INTER_LINEAR)
    base_x, base_y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    map_x = np.clip(base_x + full_dx, 0.0, w - 1.0)
    map_y = np.clip(base_y + full_dy, 0.0, h - 1.0)
    return cv2.remap(frame_rgb, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


class FaceBeautyProcessor:
    """供 VapourSynth 滤镜调用的无状态热更新处理器（读取参数 JSON，检测并做人脸变形）。"""

    def __init__(self, model_path: Path, params_path: Path) -> None:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions, RunningMode

        self._mp = mp
        self._params_path = params_path
        self._params: dict[str, float] = {}
        self._last_param_read = 0.0
        self._frame_idx = 0
        self._smoothed_faces: list[np.ndarray] = []

        opts = FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=model_path.read_bytes()),
            running_mode=RunningMode.IMAGE,
            num_faces=MAX_FACES,
        )
        self._landmarker = FaceLandmarker.create_from_options(opts)

    def _read_params(self) -> dict[str, float]:
        now = time.monotonic()
        if now - self._last_param_read < 0.08:
            return self._params
        self._last_param_read = now
        try:
            self._params = json.loads(self._params_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
        return self._params

    def _detect(self, frame_rgb: np.ndarray) -> list[np.ndarray]:
        import cv2

        h, w = frame_rgb.shape[:2]
        scale = min(1.0, DETECT_MAX_SIDE / max(h, w))
        if scale < 1.0:
            small = cv2.resize(frame_rgb, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
        else:
            small = frame_rgb
        mp_img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=np.ascontiguousarray(small))
        result = self._landmarker.detect(mp_img)
        faces: list[np.ndarray] = []
        for lm_list in result.face_landmarks:
            pts = np.array([[lm.x * w, lm.y * h] for lm in lm_list], dtype=np.float32)
            faces.append(pts)
        return faces

    def process(self, frame_rgb: np.ndarray) -> np.ndarray:
        params = self._read_params()
        if max(
            float(params.get("slim_face", 0.0)),
            float(params.get("big_eyes", 0.0)),
            float(params.get("chin_v", 0.0)),
            float(params.get("slim_nose", 0.0)),
        ) <= 0.0:
            return frame_rgb

        if self._frame_idx % DETECT_INTERVAL == 0 or not self._smoothed_faces:
            detected = self._detect(frame_rgb)
            if not detected:
                self._smoothed_faces = []
            elif len(detected) == len(self._smoothed_faces):
                self._smoothed_faces = [
                    EMA_ALPHA * cur + (1.0 - EMA_ALPHA) * prev
                    for cur, prev in zip(detected, self._smoothed_faces)
                ]
            else:
                self._smoothed_faces = detected
        self._frame_idx += 1

        return warp_frame_with_landmarks(frame_rgb, self._smoothed_faces, params)
