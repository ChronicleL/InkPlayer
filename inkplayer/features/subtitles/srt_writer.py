"""字幕片段与 SRT / 双语 ASS 输出。"""

from __future__ import annotations

from dataclasses import dataclass

MS_PER_SECOND = 1000
CS_PER_SECOND = 100

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Translation,Microsoft YaHei,64,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,3,1,2,40,40,40,1
Style: Original,Microsoft YaHei,44,&H00C8C8C8,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,40,40,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str


def _split_ms(seconds: float) -> tuple[int, int, int, int]:
    total_ms = max(0, round(seconds * MS_PER_SECOND))
    hours, rest = divmod(total_ms, 3600 * MS_PER_SECOND)
    minutes, rest = divmod(rest, 60 * MS_PER_SECOND)
    secs, ms = divmod(rest, MS_PER_SECOND)
    return hours, minutes, secs, ms


def format_srt_time(seconds: float) -> str:
    h, m, s, ms = _split_ms(seconds)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def format_ass_time(seconds: float) -> str:
    h, m, s, ms = _split_ms(seconds)
    return f"{h:d}:{m:02d}:{s:02d}.{ms * CS_PER_SECOND // MS_PER_SECOND:02d}"


def to_srt(segments: list[Segment]) -> str:
    blocks = [
        f"{i}\n{format_srt_time(seg.start)} --> {format_srt_time(seg.end)}\n{seg.text}\n"
        for i, seg in enumerate(segments, start=1)
    ]
    return "\n".join(blocks)


def _escape_ass(text: str) -> str:
    # ASS 用 {} 表示样式覆盖、\N 表示换行，原文中的花括号替换为全角避免被解析
    return text.replace("{", "｛").replace("}", "｝").replace("\r\n", "\n").replace("\n", r"\N")


def to_bilingual_ass(segments: list[Segment], translations: list[str]) -> str:
    """译文在下方大字，原文在其上方小字。"""
    if len(segments) != len(translations):
        raise ValueError(f"片段数 {len(segments)} 与译文数 {len(translations)} 不一致")
    lines = [ASS_HEADER]
    for seg, translated in zip(segments, translations):
        text = f"{_escape_ass(translated)}\\N{{\\rOriginal}}{_escape_ass(seg.text)}"
        lines.append(
            f"Dialogue: 0,{format_ass_time(seg.start)},{format_ass_time(seg.end)},Translation,,0,0,0,,{text}\n"
        )
    return "".join(lines)
