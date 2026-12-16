# -*- coding: utf-8 -*-
"""目も手も使わない部品の柵: 人の速さ・計器・字の探し方・台本・報告の状態・決める者の返事の読み方。"""
import math

import pytest
from PIL import Image, ImageDraw

from her_majesty import human, meter
from her_majesty import task as T
from her_majesty.deciders import parse_action, resolve
from her_majesty.result import Report, StepResult, Stop
from her_majesty.see import Word, find, present


def _pace(seed=3, scale=1.0):
    return human.Pace(scale=scale, seed=seed)


def test_path_ends_on_target_and_takes_fitts_time():
    p = _pace()
    pts = human.path(10, 20, 610, 420, width=30, rng=human.rng(p), pace=p)
    assert pts[-1][:2] == (610, 420)
    assert 6 <= len(pts) <= 60
    assert abs(sum(t for _, _, t in pts) - human.fitts(math.hypot(600, 400), 30, p)) < 1e-9


def test_path_bends_and_same_seed_same_motion():
    bends = []
    for seed in range(10):
        p = _pace(seed)
        pts = human.path(0, 0, 800, 0, rng=human.rng(p), pace=p)
        bends.append(max(abs(y) for _, y, _ in pts))
    assert max(bends) > 20, "手は真っ直ぐには動かない"
    p = _pace(7)
    assert human.path(0, 0, 500, 300, rng=human.rng(p), pace=p) == human.path(0, 0, 500, 300, rng=human.rng(p), pace=p)


def test_path_speed_is_slow_at_both_ends():
    p = _pace(5)
    pts = human.path(0, 0, 900, 0, rng=human.rng(p), pace=p)
    steps = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]
    mid = steps[len(steps) // 2]
    assert steps[0] < mid / 3 and steps[-1] < mid / 3, "出だしと着く手前は、真ん中よりずっと遅い（最小躍度）"


def test_keys_keep_text_and_scale_time():
    text = "こんにちは、世界"
    slow = human.keys(text, rng=human.rng(_pace(1)), pace=_pace(1))
    fast = human.keys(text, rng=human.rng(_pace(1, 0.02)), pace=_pace(1, 0.02))
    assert "".join(c for c, _ in slow) == text
    assert all(dt > 0 for _, dt in slow)
    assert abs(sum(d for _, d in fast) / sum(d for _, d in slow) - 0.02) < 1e-9


def test_meter_changed_unchanged_unknown():
    a = Image.new("RGB", (640, 400), "white")
    assert meter.judge(a, a.copy()) == "unchanged"
    b = a.copy()
    ImageDraw.Draw(b).rectangle((100, 100, 180, 130), fill="black")
    assert meter.judge(a, b) == "changed"
    caret = a.copy()
    ImageDraw.Draw(caret).line((300, 100, 300, 118), fill="black")
    assert meter.judge(a, caret) == "unchanged", "一画素の棒（入力欄の点滅）は変化に数えない"
    assert meter.judge(a, None) == "unknown"


def test_find_cuts_the_hit_out_of_a_long_box():
    words = [Word("送信するDownload", (16, 86, 282, 122), 0.99)]
    right = find(words, "Download")
    left = find(words, "送信する")
    assert right["x"] > 150 > left["x"]


def test_find_nfkc_fuzzy_and_absent():
    words = [Word("受け付けました:ふたり", (0, 0, 200, 30), 0.9)]
    assert present(words, "受け付けました：ふたり")
    assert find([Word("ファイルをダウンロ一ド", (0, 0, 10, 10), 0.9)], "ファイルをダウンロード") is not None
    assert find(words, "存在しない字") is None


def test_find_reads_top_to_bottom_and_nth():
    words = [Word("押す", (10, 100, 40, 120), 0.99), Word("押す", (10, 10, 40, 30), 0.99)]
    assert find(words, "押す")["y"] == 20
    assert find(words, "押す", nth=1)["y"] == 110
    assert find(words, "押す", nth=2) is None


def test_task_shorthand_and_input_errors():
    t = T.load({"start": "http://x", "steps": ["click 送信する", "type ふたり", "press Enter", "expect 受け付け",
                                                "wait 2", "download http://x/a.txt", "read https://x.com/a/status/1"]})
    assert t["steps"][0] == {"do": "click", "text": "送信する"}
    assert t["steps"][5] == {"do": "download", "url": "http://x/a.txt"}
    assert t["steps"][6]["url"].startswith("https://x.com/")
    for bad in ({"do": "fly"}, {"do": "click"}, {"do": "type", "into": {"foo": 1}, "text": "a"}, {"do": "press"}):
        with pytest.raises(Stop) as e:
            T.load({"steps": [bad]})
        assert e.value.kind == "input"
    assert T.load("天気を調べて")["goal"] == "天気を調べて"


def test_report_state_rules():
    ok, unk, err = (StepResult(0, "open", state="ok"), StepResult(1, "click", state="unknown"),
                    StepResult(2, "click", state="err"))
    assert Report("fast", "http", steps=[ok]).state == "ok"
    assert Report("fast", "http", steps=[ok, unk]).state == "unknown"
    assert Report("fast", "http", steps=[ok, unk, err]).state == "err"
    assert Report("fast", "http", steps=[ok, StepResult(1, "x", state="err", optional=True)]).state == "ok"
    assert Report("fast", "http").state == "unknown"


def test_same_result_sees_a_different_file():
    from her_majesty.run import same_result

    def rep(sha):
        return Report("fast", "browser", steps=[StepResult(0, "download", state="ok",
                                                           detail={"download": {"sha256": sha}})])
    assert same_result(rep("a" * 64), rep("a" * 64))["same"] is True
    assert same_result(rep("a" * 64), rep("b" * 64))["same"] is False


def test_parse_action_and_resolve():
    assert parse_action('では {"do":"click","xy":[3,4]} で') == {"do": "click", "xy": [3, 4]}
    with pytest.raises(Stop):
        parse_action("何もしない")
    f = lambda obs: {"do": "done"}  # noqa: E731
    assert resolve(f) is f
    with pytest.raises(Stop):
        resolve(None)
