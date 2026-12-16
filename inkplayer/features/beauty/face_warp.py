"""基于 MediaPipe 人脸关键点与无叠加局部液化的克制五官微调（瘦脸、大眼、下巴、瘦鼻）。"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

# MediaPipe 468/478 点人脸关键点索引
LEFT_EYE_RING = (33, 133, 159, 145)
RIGHT_EYE_RING = (362, 263, 386, 374)
# 每侧仅取颧下与下颌角 2 个独立代表点，并采用最大位移融合而非叠加，彻底杜绝三角脸
LEFT_CHEEK_UPPER = 132
LEFT_JAW_LOWER = 172
RIGHT_CHEEK_UPPER = 361
RIGHT_JAW_LOWER = 397
CHIN_TIP_PT = 152
LEFT_NOSE_PT = 129
RIGHT_NOSE_PT = 358
NOSE_CENTER_PT = 4

DETECT_MAX_SIDE = 320
DETECT_INTERVAL = 2
GRID_SCALE = 4
EMA_ALPHA = 0.65
MAX_FACES = 2


def _add_magnify(
    dx: np.ndarray,
    dy: np.ndarray,
    grid_x: np.ndarray,
    grid_y: np.ndarray,
    center: np.ndarray,
    radius: float,
    strength: float,
) -> None:
    """局部径向放大（用于大眼），大眼左右眼互不重叠。"""
    if radius <= 1.0 or strength <= 0.0:
        return
    vx = grid_x - center[0]
    vy = grid_y - center[1]
    r2 = vx * vx + vy * vy
    rad2 = radius * radius
    mask = r2 < rad2
    if not np.any(mask):
        return
    falloff = 1.0 - r2[mask] / rad2
    factor = -strength * falloff * falloff
    dx[mask] += vx[mask] * factor
    dy[mask] += vy[mask] * factor


def _merge_push(
    dx: np.ndarray,
    dy: np.ndarray,
    grid_x: np.ndarray,
    grid_y: np.ndarray,
    origin: np.ndarray,
    offset: np.ndarray,
    radius: float,
) -> None:
    """局部平滑推挤：按与现有偏移同向取幅值较大者融合，避免多个相邻控制点叠加放大。"""
    if radius <= 1.0:
        return
    vx = grid_x - origin[0]
    vy = grid_y - origin[1]
    r2 = vx * vx + vy * vy
    rad2 = radius * radius
    mask = r2 < rad2
    if not np.any(mask):
        return
    falloff = 1.0 - r2[mask] / rad2
    weight = falloff * falloff
    cand_dx = -offset[0] * weight
    cand_dy = -offset[1] * weight
    # 同方向取绝对值最大者，异方向叠加，杜绝多控制点重叠加倍畸变
    cur_dx = dx[mask]
    cur_dy = dy[mask]
    dx[mask] = np.where(np.sign(cur_dx) == np.sign(cand_dx),
                        np.where(np.abs(cand_dx) > np.abs(cur_dx), cand_dx, cur_dx),
                        cur_dx + cand_dx)
    dy[mask] = np.where(np.sign(cur_dy) == np.sign(cand_dy),
                        np.where(np.abs(cand_dy) > np.abs(cur_dy), cand_dy, cur_dy),
                        cur_dy + cand_dy)


def warp_frame_with_landmarks(
    frame_rgb: np.ndarray,
    faces_pts: list[np.ndarray],
    params: dict[str, float],
) -> np.ndarray:
    """根据人脸关键点像素坐标列表做自然克制的局部液化微调。"""
    slim_face = max(0.0, min(1.0, float(params.get("slim_face", 0.0))))
    big_eyes = max(0.0, min(1.0, float(params.get("big_eyes", 0.0))))
    chin_v = max(0.0, min(1.0, float(params.get("chin_v", 0.0))))
    slim_nose = max(0.0, min(1.0, float(params.get("slim_nose", 0.0))))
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
        left_eye_c = pts[list(LEFT_EYE_RING)].mean(axis=0)
        right_eye_c = pts[list(RIGHT_EYE_RING)].mean(axis=0)
        eye_vec = right_eye_c - left_eye_c
        eye_span = float(np.linalg.norm(eye_vec))
        if eye_span < 8.0:
            continue

        # 人脸局部正交坐标系：axis_x 指向图像右（左颊->右颊），axis_y 指向图像下（额头->下巴）
        axis_x = eye_vec / eye_span
        axis_y = np.array([-axis_x[1], axis_x[0]], dtype=np.float32)

        # 1. 大眼：100% 满拉最大 28%，日常 20%-32% 时放大约 6%-9%（眼神明显亮大而不夸张）
        if big_eyes > 0.0:
            eye_r = eye_span * 0.36
            eye_k = big_eyes * 0.28
            _add_magnify(dx, dy, grid_x, grid_y, left_eye_c, eye_r, eye_k)
            _add_magnify(dx, dy, grid_x, grid_y, right_eye_c, eye_r, eye_k)

        # 2. 瘦脸：沿面部横轴水平内收，100% 满拉最大内收 16% 眼距，日常 24%-36% 时清晰柔和而不扯成三角脸
        if slim_face > 0.0:
            cheek_r = eye_span * 0.85
            shift = eye_span * 0.16 * slim_face
            _merge_push(dx, dy, grid_x, grid_y, pts[LEFT_CHEEK_UPPER], axis_x * shift, cheek_r)
            _merge_push(dx, dy, grid_x, grid_y, pts[LEFT_JAW_LOWER], axis_x * (shift * 0.88), cheek_r * 0.92)
            _merge_push(dx, dy, grid_x, grid_y, pts[RIGHT_CHEEK_UPPER], -axis_x * shift, cheek_r)
            _merge_push(dx, dy, grid_x, grid_y, pts[RIGHT_JAW_LOWER], -axis_x * (shift * 0.88), cheek_r * 0.92)

        # 3. 下巴微调：轻微沿纵轴微提下巴尖，不挤压两侧成三角
        if chin_v > 0.0:
            chin_r = eye_span * 0.60
            chin_shift = -axis_y * (eye_span * 0.10 * chin_v)
            _merge_push(dx, dy, grid_x, grid_y, pts[CHIN_TIP_PT], chin_shift, chin_r)

        # 4. 瘦鼻：鼻翼沿横轴向鼻尖微收，100% 满拉最多收 11% 眼距
        if slim_nose > 0.0:
            nose_r = eye_span * 0.34
            nose_shift = eye_span * 0.11 * slim_nose
            _merge_push(dx, dy, grid_x, grid_y, pts[LEFT_NOSE_PT], axis_x * nose_shift, nose_r)
            _merge_push(dx, dy, grid_x, grid_y, pts[RIGHT_NOSE_PT], -axis_x * nose_shift, nose_r)

    full_dx = cv2.resize(dx, (w, h), interpolation=cv2.INTER_LINEAR)
    full_dy = cv2.resize(dy, (w, h), interpolation=cv2.INTER_LINEAR)
    base_x, base_y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    map_x = np.clip(base_x + full_dx, 0.0, w - 1.0)
    map_y = np.clip(base_y + full_dy, 0.0, h - 1.0)
    return cv2.remap(frame_rgb, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


class FaceBeautyProcessor:
    """供 VapourSynth 滤镜调用的热更新处理器（读取参数 JSON，检测并做人脸微调）。"""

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
