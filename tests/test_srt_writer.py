import pytest

from inkplayer.features.subtitles.srt_writer import (
    MIN_DISPLAY_S, Segment, fix_timeline, format_ass_time, format_srt_time, to_bilingual_ass, to_srt,
)


def test_srt_time_rounding_carries_into_next_unit():
    # 59.9995s 四舍五入到毫秒后必须进位成 1 分钟，否则会出现 "00:00:59,1000" 这种非法时间
    assert format_srt_time(59.9995) == "00:01:00,000"
    assert format_srt_time(3723.25) == "01:02:03,250"


def test_negative_time_clamped_to_zero():
    assert format_srt_time(-0.2) == "00:00:00,000"


def test_ass_time_uses_centiseconds():
    assert format_ass_time(3723.256) == "1:02:03.25"


def test_srt_blocks_numbered_from_one_and_separated():
    text = to_srt([Segment(0, 1.5, "你好"), Segment(2, 3, "world")])
    assert text == "1\n00:00:00,000 --> 00:00:01,500\n你好\n\n2\n00:00:02,000 --> 00:00:03,000\nworld\n"


def test_ass_escapes_braces_so_text_cannot_inject_style_tags():
    ass = to_bilingual_ass([Segment(0, 1, "{\\pos(0,0)}hi")], ["{\\an8}译文"])
    dialogue = ass.splitlines()[-1]
    assert "{\\pos" not in dialogue and "{\\an8}" not in dialogue
    assert "{\\rOriginal}" in dialogue  # 我们自己的样式切换仍然保留


def test_ass_multiline_text_uses_ass_newline():
    ass = to_bilingual_ass([Segment(0, 1, "a\nb")], ["c"])
    assert ass.splitlines()[-1].endswith("a\\Nb")


def test_zero_length_cues_get_minimum_display_time():
    # 零时长的条目播放器根本不显示（审查时实测 to_srt 会原样输出 1,000 --> 1,000）
    fixed = fix_timeline([Segment(1.0, 1.0, "a")])
    assert fixed[0].end == pytest.approx(1.0 + MIN_DISPLAY_S)


def test_overlapping_cues_end_when_next_starts():
    fixed = fix_timeline([Segment(0.5, 3.0, "a"), Segment(2.0, 4.0, "b")])
    assert fixed[0].end == 2.0 and fixed[1].end == 4.0


def test_minimum_display_never_pushes_into_next_cue():
    fixed = fix_timeline([Segment(1.0, 1.0, "a"), Segment(1.1, 2.0, "b")])
    assert fixed[0].end == 1.1


def test_out_of_order_cues_are_sorted():
    fixed = fix_timeline([Segment(5.0, 6.0, "b"), Segment(1.0, 2.0, "a")])
    assert [s.text for s in fixed] == ["a", "b"]


def test_translation_count_mismatch_rejected():
    with pytest.raises(ValueError):
        to_bilingual_ass([Segment(0, 1, "a")], [])
