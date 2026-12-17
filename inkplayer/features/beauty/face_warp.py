"""基于 MediaPipe 人脸关键点与人物前景分割的护背景美颜、分区轻妆容与克制五官微调。"""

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

FACE_OVAL_INDICES = (
    10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288,
    397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136,
    172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109,
)
OUTER_LIP_INDICES = (
    61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291,
    375, 321, 405, 314, 17, 84, 181, 91, 146,
)
INNER_LIP_INDICES = (
    78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308,
    324, 318, 402, 317, 14, 87, 178, 88, 95,
)
# 苹果肌与眼下晕染关键点：(landmark_idx, 相对眼距半径系数, 权重)
BLUSH_ANCHORS = ((117, 0.25, 1.0), (346, 0.25, 1.0), (50, 0.21, 0.70), (280, 0.21, 0.70))
L_EYE_ALL = (33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7)
R_EYE_ALL = (362, 398, 384, 385, 386, 387, 388, 466, 263, 249, 390, 373, 374, 380, 381, 382)
# 仅取外眼角 60% 下眼睑做下至晕染，保留内眼角清透感
L_OUTER_LOWER_LID = (33, 7, 163, 144, 145)
R_OUTER_LOWER_LID = (374, 373, 390, 249, 263)
L_UPPER_EYELINER = (33, 246, 161, 160, 159, 158, 157)
R_UPPER_EYELINER = (385, 386, 387, 388, 466, 263)

DETECT_MAX_SIDE = 320
DETECT_INTERVAL = 2
MAKEUP_WORK_SIDE = 320
GRID_SCALE = 4
EMA_ALPHA = 0.65
MAX_FACES = 2
MAX_MISSED_DETECTIONS = 3  # 连续漏检这么多次才清空效果，避免侧脸 / 运动模糊时一闪一闪
FACE_MATCH_MAX_EYE_SPANS = 1.0  # 两次检测之间鼻尖移动超过一个眼距，视为不同的人，不做平滑
LEFT_EYE_OUTER_PT, RIGHT_EYE_OUTER_PT = 33, 263


def limit_overflow_keep_hue(base: np.ndarray, adjusted: np.ndarray) -> np.ndarray:
    """提亮后某个通道超过 1 时，按同一比例缩小这个像素的整体增量，让最亮的通道刚好到 1。

    逐通道截断会让 R、B 先顶满而 G 没到，皮肤偏成品红；全部顶满则变成没有纹理的纯白。
    没有溢出的像素原样返回，所以预设附近的效果不变。
    """
    delta = adjusted - base
    with np.errstate(divide="ignore", invalid="ignore"):
        room = np.where(delta > 0, (1.0 - base) / delta, np.inf)
    scale = np.clip(np.min(room, axis=-1, keepdims=True), 0.0, 1.0)
    return base + delta * scale


def smooth_faces(
    previous: list[np.ndarray], detected: list[np.ndarray], missed: int,
) -> tuple[list[np.ndarray], int]:
    """把新检测到的人脸与上一次结果按鼻尖位置配对后做 EMA 平滑，返回 (平滑结果, 连续漏检次数)。

    MediaPipe 不保证多张脸的返回顺序，按列表下标配对会把两个人的关键点混在一起。
    """
    if not detected:
        missed += 1
        return (previous if missed < MAX_MISSED_DETECTIONS else []), missed
    unused = list(range(len(previous)))
    smoothed: list[np.ndarray] = []
    for cur in detected:
        nose = cur[NOSE_CENTER_PT]
        eye_span = max(1.0, float(np.linalg.norm(cur[LEFT_EYE_OUTER_PT] - cur[RIGHT_EYE_OUTER_PT])))
        best = min(unused, key=lambda i: float(np.linalg.norm(previous[i][NOSE_CENTER_PT] - nose)), default=None)
        if best is not None and np.linalg.norm(previous[best][NOSE_CENTER_PT] - nose) <= FACE_MATCH_MAX_EYE_SPANS * eye_span:
            unused.remove(best)
            smoothed.append(EMA_ALPHA * cur + (1.0 - EMA_ALPHA) * previous[best])
        else:
            smoothed.append(cur)
    return smoothed, 0

_BASE_GRID_CACHE: dict[tuple[int, int], tuple[np.ndarray, np.ndarray]] = {}


def _get_base_grid(w: int, h: int) -> tuple[np.ndarray, np.ndarray]:
    key = (w, h)
    cached = _BASE_GRID_CACHE.get(key)
    if cached is not None:
        return cached
    grid = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    if len(_BASE_GRID_CACHE) >= 4:
        _BASE_GRID_CACHE.clear()
    _BASE_GRID_CACHE[key] = grid
    return grid


def _add_magnify(
    dx: np.ndarray,
    dy: np.ndarray,
    grid_x: np.ndarray,
    grid_y: np.ndarray,
    center: np.ndarray,
    radius: float,
    strength: float,
) -> None:
    """局部径向放大（用于大眼），左右眼互不重叠。"""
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
    cur_dx = dx[mask]
    cur_dy = dy[mask]
    dx[mask] = np.where(
        np.sign(cur_dx) == np.sign(cand_dx),
        np.where(np.abs(cand_dx) > np.abs(cur_dx), cand_dx, cur_dx),
        cur_dx + cand_dx,
    )
    dy[mask] = np.where(
        np.sign(cur_dy) == np.sign(cand_dy),
        np.where(np.abs(cand_dy) > np.abs(cur_dy), cand_dy, cur_dy),
        cur_dy + cand_dy,
    )


def warp_frame_with_landmarks(
    frame_rgb: np.ndarray,
    faces_pts: list[np.ndarray],
    params: dict[str, Any],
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

        axis_x = eye_vec / eye_span
        axis_y = np.array([-axis_x[1], axis_x[0]], dtype=np.float32)

        if big_eyes > 0.0:
            eye_r = eye_span * 0.36
            eye_k = big_eyes * 0.28
            _add_magnify(dx, dy, grid_x, grid_y, left_eye_c, eye_r, eye_k)
            _add_magnify(dx, dy, grid_x, grid_y, right_eye_c, eye_r, eye_k)

        if slim_face > 0.0:
            cheek_r = eye_span * 0.85
            shift = eye_span * 0.16 * slim_face
            _merge_push(dx, dy, grid_x, grid_y, pts[LEFT_CHEEK_UPPER], axis_x * shift, cheek_r)
            _merge_push(dx, dy, grid_x, grid_y, pts[LEFT_JAW_LOWER], axis_x * (shift * 0.88), cheek_r * 0.92)
            _merge_push(dx, dy, grid_x, grid_y, pts[RIGHT_CHEEK_UPPER], -axis_x * shift, cheek_r)
            _merge_push(dx, dy, grid_x, grid_y, pts[RIGHT_JAW_LOWER], -axis_x * (shift * 0.88), cheek_r * 0.92)

        if chin_v > 0.0:
            chin_r = eye_span * 0.60
            chin_shift = -axis_y * (eye_span * 0.10 * chin_v)
            _merge_push(dx, dy, grid_x, grid_y, pts[CHIN_TIP_PT], chin_shift, chin_r)

        if slim_nose > 0.0:
            nose_r = eye_span * 0.34
            nose_shift = eye_span * 0.11 * slim_nose
            _merge_push(dx, dy, grid_x, grid_y, pts[LEFT_NOSE_PT], axis_x * nose_shift, nose_r)
            _merge_push(dx, dy, grid_x, grid_y, pts[RIGHT_NOSE_PT], -axis_x * nose_shift, nose_r)

    full_dx = cv2.resize(dx, (w, h), interpolation=cv2.INTER_LINEAR)
    full_dy = cv2.resize(dy, (w, h), interpolation=cv2.INTER_LINEAR)
    base_x, base_y = _get_base_grid(w, h)
    map_x = cv2.add(base_x, full_dx)
    map_y = cv2.add(base_y, full_dy)
    return cv2.remap(frame_rgb, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def apply_person_beauty_and_makeup(
    frame_rgb: np.ndarray,
    faces_pts: list[np.ndarray],
    person_mask_small: np.ndarray | None,
    params: dict[str, Any],
) -> np.ndarray:
    """只对人物皮肤与面部区域施加冷白提亮、光影对比与眼下腮红/唇色，低分辨率算增量再高清合成。"""
    whiten = max(0.0, min(1.0, float(params.get("whiten", 0.0))))
    cool_white = max(0.0, min(1.0, float(params.get("cool_white", 0.0))))
    rosy = max(0.0, min(1.0, float(params.get("rosy", 0.0))))
    highlight = max(0.0, min(1.0, float(params.get("highlight", 0.0))))
    contrast = max(0.0, min(1.0, float(params.get("contrast", 0.0))))
    blush = max(0.0, min(1.0, float(params.get("blush", 0.0))))
    lip_tint = max(0.0, min(1.0, float(params.get("lip_tint", 0.0))))
    eye_makeup = max(0.0, min(1.0, float(params.get("eye_makeup", 0.0))))

    if not params.get("person_only", False) and max(blush, lip_tint, eye_makeup) <= 0.0:
        return frame_rgb
    if max(whiten, cool_white, rosy, highlight, contrast, blush, lip_tint, eye_makeup) <= 0.0:
        return frame_rgb

    import cv2

    h, w = frame_rgb.shape[:2]
    scale = min(1.0, MAKEUP_WORK_SIDE / max(h, w))
    mw, mh = max(16, round(w * scale)), max(16, round(h * scale))
    sx, sy = mw / max(1, w), mh / max(1, h)

    # 1. 构建低分辨率前景软掩码（仅人物区域 > 0，背景彻底为 0）
    if person_mask_small is not None:
        fg_s = cv2.resize(person_mask_small, (mw, mh), interpolation=cv2.INTER_LINEAR)
    elif faces_pts:
        fg_s = np.zeros((mh, mw), dtype=np.float32)
        for pts in faces_pts:
            poly = np.round(pts[list(FACE_OVAL_INDICES)] * [sx, sy]).astype(np.int32)
            cv2.fillPoly(fg_s, [poly], 1.0)
        fg_s = cv2.GaussianBlur(fg_s, (0, 0), max(3.0, mw * 0.02))
    else:
        return frame_rgb

    # 2. 在工作分辨率上算收紧后的肤色掩码 ∩ 人物前景，并算平滑色调增量图
    small_rgb = cv2.resize(frame_rgb, (mw, mh), interpolation=cv2.INTER_LINEAR)
    ycrcb = cv2.cvtColor(small_rgb, cv2.COLOR_RGB2YCrCb).astype(np.float32) * (1.0 / 255.0)
    Y, Cr, Cb = ycrcb[:, :, 0], ycrcb[:, :, 1], ycrcb[:, :, 2]
    skin_s = (
        np.clip((Cr - 0.505) / 0.045, 0.0, 1.0)
        * np.clip((0.72 - Cr) / 0.07, 0.0, 1.0)
        * np.clip((Cb - 0.28) / 0.06, 0.0, 1.0)
        * np.clip((0.505 - Cb) / 0.045, 0.0, 1.0)
        * np.clip((Y - 0.18) / 0.16, 0.0, 1.0)
        * np.clip(fg_s, 0.0, 1.0)
    )
    skin_s = cv2.GaussianBlur(skin_s, (7, 7), 2.0)
    skin = skin_s[..., None]

    base_s = small_rgb.astype(np.float32) * (1.0 / 255.0)
    res_s = base_s.copy()

    # 3. 人物冷白瓷肌提亮 + 暗沉淡化 + 对比度
    if params.get("person_only", False) and max(whiten, cool_white, highlight, rosy, contrast) > 0.0:
        lum = res_s[:, :, 0:1] * 0.299 + res_s[:, :, 1:2] * 0.587 + res_s[:, :, 2:3] * 0.114
        anti_blow = 1.0 - np.clip((lum - 0.66) / 0.28, 0.0, 1.0) * 0.70

        if whiten > 0.0 or cool_white > 0.0:
            lift_vec = np.array(
                [0.16 * whiten + 0.04 * cool_white, 0.17 * whiten + 0.08 * cool_white, 0.19 * whiten + 0.15 * cool_white],
                dtype=np.float32,
            )
            res_s = res_s + lift_vec * (anti_blow * skin)

        if highlight > 0.0:
            res_s = res_s + np.clip((0.68 - lum) / 0.50, 0.0, 1.0) * (0.11 * highlight) * skin

        if rosy > 0.0:
            res_s = res_s + np.array([0.032, -0.008, 0.004], dtype=np.float32) * (rosy * skin)

        if contrast > 0.0:
            c = 1.0 + contrast * 0.45
            contrasted = (res_s - 0.47) * c + 0.47
            res_s = res_s * (1.0 - skin * 0.80) + contrasted * (skin * 0.80)

        res_s = limit_overflow_keep_hue(base_s, res_s)

    eye_inside = np.zeros((mh, mw), dtype=np.float32)
    max_eye_span = 0.0
    if faces_pts:
        for pts in faces_pts:
            span = float(np.linalg.norm(pts[33] - pts[263])) * sx
            max_eye_span = max(max_eye_span, span)
            for poly_idx in (L_EYE_ALL, R_EYE_ALL):
                cv2.fillPoly(eye_inside, [np.round(pts[list(poly_idx)] * [sx, sy]).astype(np.int32)], 1.0)

    # 4. 轻盈微醺眼妆（外眼角下至粉棕眼影 + 极细内眼线 + 瞳孔亮眼）
    if eye_makeup > 0.0 and faces_pts and max_eye_span >= 4.0:
        shadow_s = np.zeros((mh, mw), dtype=np.float32)
        liner_s = np.zeros((mh, mw), dtype=np.float32)
        iris_s = np.zeros((mh, mw), dtype=np.float32)
        for pts in faces_pts:
            span = float(np.linalg.norm(pts[33] - pts[263])) * sx
            if span < 4.0:
                continue
            for lid in (L_OUTER_LOWER_LID, R_OUTER_LOWER_LID):
                curve = pts[list(lid)] * [sx, sy]
                curve[:, 1] += span * 0.028
                cv2.polylines(shadow_s, [np.round(curve).astype(np.int32)], False, 1.0, max(1, int(round(span * 0.048))))
            for corner in (33, 263):
                cv2.circle(
                    shadow_s,
                    (int(round(pts[corner, 0] * sx)), int(round(pts[corner, 1] * sy + span * 0.01))),
                    max(2, int(round(span * 0.04))),
                    0.75,
                    -1,
                )
            for ulid in (L_UPPER_EYELINER, R_UPPER_EYELINER):
                curve = pts[list(ulid)] * [sx, sy]
                curve[:, 1] -= 0.6
                cv2.polylines(liner_s, [np.round(curve).astype(np.int32)], False, 1.0, max(1, int(round(span * 0.014))))
            if len(pts) > 474:
                for ic, ie in ((468, 469), (473, 474)):
                    rad = max(2, int(round(np.linalg.norm(pts[ic] - pts[ie]) * sx)))
                    cv2.circle(iris_s, (int(round(pts[ic, 0] * sx)), int(round(pts[ic, 1] * sy))), rad, 1.0, -1)

        shadow_s = np.clip(shadow_s - eye_inside, 0.0, 1.0)
        shadow_s = cv2.GaussianBlur(shadow_s, (0, 0), max(1.5, max_eye_span * 0.036))
        shadow_alpha = (np.clip(shadow_s, 0.0, 1.0) * (1.0 - eye_inside))[..., None] * min(0.50, 0.72 * eye_makeup)
        res_s = res_s * (1.0 - shadow_alpha) + (res_s * np.array([0.92, 0.56, 0.58], dtype=np.float32)) * shadow_alpha

        liner_alpha = cv2.GaussianBlur(liner_s, (3, 3), 0.8)[..., None] * min(0.45, 0.62 * eye_makeup)
        res_s = res_s * (1.0 - liner_alpha)

        iris_alpha = (cv2.GaussianBlur(iris_s, (3, 3), 0.8) * eye_inside)[..., None] * min(0.45, 0.80 * eye_makeup)
        bright_iris = np.clip((res_s - 0.18) * 1.28 + 0.20, 0.0, 1.0)
        res_s = res_s * (1.0 - iris_alpha) + bright_iris * iris_alpha

    # 5. 正片叠底粉嫩腮红（贴合苹果肌与眼下颧骨，不显灰脏）
    if blush > 0.0 and faces_pts and max_eye_span >= 4.0:
        blush_s = np.zeros((mh, mw), dtype=np.float32)
        for pts in faces_pts:
            span = float(np.linalg.norm(pts[33] - pts[263])) * sx
            if span < 4.0:
                continue
            for idx, rad_k, weight in BLUSH_ANCHORS:
                cx_b = int(round(pts[idx, 0] * sx))
                cy_b = int(round(pts[idx, 1] * sy))
                rad = max(3, int(round(span * rad_k)))
                cv2.circle(blush_s, (cx_b, cy_b), rad, weight, -1)
        sigma = max(2.0, max_eye_span * 0.14)
        blush_s = cv2.GaussianBlur(blush_s, (0, 0), sigma)
        blush_alpha = (np.clip(blush_s, 0.0, 1.0) * np.clip(skin_s * 1.2, 0.0, 1.0) * (1.0 - eye_inside))[..., None] * min(0.60, 0.94 * blush)
        blush_mul = np.array([0.98, 0.73, 0.76], dtype=np.float32)
        res_s = res_s * (1.0 - blush_alpha) + (res_s * blush_mul) * blush_alpha

    # 6. 清透咬唇渐变唇妆（外淡珊瑚粉、内深玫瑰红，自动排除内口腔/牙齿）
    if lip_tint > 0.0 and faces_pts and max_eye_span >= 4.0:
        outer_s = np.zeros((mh, mw), dtype=np.float32)
        inner_s = np.zeros((mh, mw), dtype=np.float32)
        for pts in faces_pts:
            outer = np.round(pts[list(OUTER_LIP_INDICES)] * [sx, sy]).astype(np.int32)
            inner = np.round(pts[list(INNER_LIP_INDICES)] * [sx, sy]).astype(np.int32)
            cv2.fillPoly(outer_s, [outer], 1.0)
            cv2.fillPoly(inner_s, [inner], 1.0)
        lip_ring = np.clip(outer_s - inner_s, 0.0, 1.0)
        inner_blur = cv2.GaussianBlur(inner_s, (0, 0), max(1.5, max_eye_span * 0.055))
        lip_outer_alpha = cv2.GaussianBlur(lip_ring, (5, 5), 1.4)[..., None] * min(0.45, 0.86 * lip_tint)
        lip_core_alpha = (lip_ring * np.clip(inner_blur * 2.0, 0.0, 1.0))[..., None] * min(0.50, 0.93 * lip_tint)
        res_s = res_s * (1.0 - lip_outer_alpha) + (res_s * np.array([0.97, 0.64, 0.68], dtype=np.float32)) * lip_outer_alpha
        res_s = res_s * (1.0 - lip_core_alpha) + (res_s * np.array([0.86, 0.42, 0.48], dtype=np.float32)) * lip_core_alpha

    # 6. 仅对实际发生变化的人物/面部包围盒高精度叠加色调增量，背景零拷贝零修改
    delta_s = np.round((res_s - base_s) * 255.0).astype(np.int16)
    nz_y, nz_x = np.where(np.any(delta_s != 0, axis=2))
    if nz_y.size == 0:
        return frame_rgb
    sy0, sy1 = int(nz_y.min()), int(nz_y.max()) + 1
    sx0, sx1 = int(nz_x.min()), int(nz_x.max()) + 1
    y0 = max(0, int(sy0 / sy))
    y1 = min(h, int(np.ceil(sy1 / sy)))
    x0 = max(0, int(sx0 / sx))
    x1 = min(w, int(np.ceil(sx1 / sx)))
    delta_roi = cv2.resize(delta_s[sy0:sy1, sx0:sx1], (x1 - x0, y1 - y0), interpolation=cv2.INTER_LINEAR)
    out = frame_rgb.copy()
    out[y0:y1, x0:x1] = cv2.add(out[y0:y1, x0:x1], delta_roi, dtype=cv2.CV_8U)
    return out


class FaceBeautyProcessor:
    """供 VapourSynth 滤镜调用的热更新处理器（人物前景分割 + 轻妆容 + 人脸关键点微调）。"""

    def __init__(self, model_path: Path, params_path: Path, segmenter_path: Path | None = None) -> None:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import (
            FaceLandmarker, FaceLandmarkerOptions, ImageSegmenter, ImageSegmenterOptions, RunningMode,
        )

        self._mp = mp
        self._params_path = params_path
        self._params: dict[str, Any] = {}
        self._last_param_read = 0.0
        self._reset_tracking()

        opts = FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=model_path.read_bytes()),
            running_mode=RunningMode.IMAGE,
            num_faces=MAX_FACES,
        )
        self._landmarker = FaceLandmarker.create_from_options(opts)

        seg_file = segmenter_path or (model_path.parent / "selfie_segmenter.tflite")
        self._segmenter = None
        if seg_file.is_file() and seg_file.stat().st_size > 0:
            seg_opts = ImageSegmenterOptions(
                base_options=BaseOptions(model_asset_buffer=seg_file.read_bytes()),
                running_mode=RunningMode.IMAGE,
                output_confidence_masks=True,
            )
            self._segmenter = ImageSegmenter.create_from_options(seg_opts)

    def _read_params(self) -> dict[str, Any]:
        now = time.monotonic()
        if now - self._last_param_read < 0.08:
            return self._params
        self._last_param_read = now
        try:
            self._params = json.loads(self._params_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
        return self._params

    def _detect(self, frame_rgb: np.ndarray, need_segmenter: bool) -> tuple[list[np.ndarray], np.ndarray | None]:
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

        person_mask: np.ndarray | None = None
        if need_segmenter and self._segmenter is not None:
            seg_res = self._segmenter.segment(mp_img)
            if seg_res.confidence_masks:
                cm0 = np.squeeze(seg_res.confidence_masks[0].numpy_view()).astype(np.float32)
                if len(seg_res.confidence_masks) > 1:
                    cm1 = np.squeeze(seg_res.confidence_masks[1].numpy_view()).astype(np.float32)
                    person_mask = cm1 if self._pick_person_channel(cm1, faces, h, w) >= self._pick_person_channel(cm0, faces, h, w) else cm0
                elif faces:
                    person_mask = cm0 if self._pick_person_channel(cm0, faces, h, w) >= 0.45 else (1.0 - cm0)
                else:
                    person_mask = cm0
        return faces, person_mask

    @staticmethod
    def _pick_person_channel(mask: np.ndarray, faces: list[np.ndarray], h: int, w: int) -> float:
        if not faces:
            return float(mask.mean())
        mh, mw = mask.shape[:2]
        cx = max(0, min(mw - 1, int(faces[0][NOSE_CENTER_PT, 0] / max(1, w) * mw)))
        cy = max(0, min(mh - 1, int(faces[0][NOSE_CENTER_PT, 1] / max(1, h) * mh)))
        return float(mask[cy, cx])

    def _reset_tracking(self) -> None:
        self._frame_idx = 0  # 为 0 时下一帧立即检测
        self._last_frame_number: int | None = None
        self._missed_detections = 0
        self._smoothed_faces: list[np.ndarray] = []
        self._smoothed_person_mask: np.ndarray | None = None

    def process(self, frame_rgb: np.ndarray, frame_number: int | None = None) -> np.ndarray:
        """frame_number：VapourSynth 传入的帧号。帧号不连续（拖动进度条、切换片段）时
        清空平滑状态并立即重新检测，否则新画面会和旧位置的关键点混在一起。"""
        if frame_number is not None:
            if self._last_frame_number is not None and frame_number != self._last_frame_number + 1:
                self._reset_tracking()
            self._last_frame_number = frame_number
        params = self._read_params()
        has_warp = max(
            float(params.get("slim_face", 0.0)),
            float(params.get("big_eyes", 0.0)),
            float(params.get("chin_v", 0.0)),
            float(params.get("slim_nose", 0.0)),
        ) > 0.0
        has_person_fx = bool(params.get("person_only", False)) and max(
            float(params.get("whiten", 0.0)),
            float(params.get("cool_white", 0.0)),
            float(params.get("rosy", 0.0)),
            float(params.get("highlight", 0.0)),
            float(params.get("contrast", 0.0)),
            float(params.get("blush", 0.0)),
            float(params.get("lip_tint", 0.0)),
            float(params.get("eye_makeup", 0.0)),
        ) > 0.0
        has_makeup = max(
            float(params.get("blush", 0.0)),
            float(params.get("lip_tint", 0.0)),
            float(params.get("eye_makeup", 0.0)),
        ) > 0.0
        if not (has_warp or has_person_fx or has_makeup):
            return frame_rgb

        need_segmenter = bool(params.get("person_only", False))
        if self._frame_idx % DETECT_INTERVAL == 0 or (not self._smoothed_faces and self._smoothed_person_mask is None):
            detected, pmask = self._detect(frame_rgb, need_segmenter=need_segmenter)
            self._smoothed_faces, self._missed_detections = smooth_faces(
                self._smoothed_faces, detected, self._missed_detections,
            )

            if pmask is None:
                self._smoothed_person_mask = None
            elif self._smoothed_person_mask is not None and self._smoothed_person_mask.shape == pmask.shape:
                self._smoothed_person_mask = EMA_ALPHA * pmask + (1.0 - EMA_ALPHA) * self._smoothed_person_mask
            else:
                self._smoothed_person_mask = pmask
        self._frame_idx += 1

        # 先在原始五官位置上妆，再变形，妆容才会跟着五官一起移动（反过来大眼时眼线会落到眼白上）
        out = frame_rgb
        if has_person_fx or has_makeup:
            out = apply_person_beauty_and_makeup(out, self._smoothed_faces, self._smoothed_person_mask, params)
        if has_warp and self._smoothed_faces:
            out = warp_frame_with_landmarks(out, self._smoothed_faces, params)
        return out
