# -*- coding: utf-8 -*-
"""本物の Chromium（窓を出さない）と本物の目（RapidOCR）で、二つのやり方が同じ結果に着くかを測る。"""
import pytest

pytest.importorskip("playwright")
pytest.importorskip("rapidocr")

from her_majesty.run import her_majesty, run_task  # noqa: E402
from tests.pages import HELLO_SHA  # noqa: E402

PACE = 0.02


def _task(server):
    return {"start": server + "/", "steps": [
        {"do": "type", "into": {"text": "名前をここに"}, "text": "ふたり"},
        {"do": "click", "text": "送信する", "expect": "受け付けました：ふたり"},
        {"do": "download", "text": "ファイルをダウンロード"},
        {"do": "click", "text": "下の確認", "expect": "下まで来ました"},
    ]}


def test_fast_reaches_the_result(server, tmp_path):
    rep = run_task(_task(server), mode="fast", surface="browser", downloads=str(tmp_path))
    assert rep.state == "ok", rep.to_json(indent=1)
    assert rep.downloads[0]["sha256"] == HELLO_SHA
    assert rep.steps[1].detail["by"] == "placeholder"
    assert rep.steps[2].detail["expect"]["by"] == "fast"


def test_slow_sees_and_moves_like_a_person(server, tmp_path):
    rep = run_task(_task(server), mode="slow", surface="browser", downloads=str(tmp_path), pace=PACE, seed=2)
    assert rep.state == "ok", rep.to_json(indent=1)
    assert rep.downloads[0]["sha256"] == HELLO_SHA
    typed, sent, far = rep.steps[1], rep.steps[2], rep.steps[4]
    assert typed.detail["seen"]["by"] == "ocr" and typed.effect == "seen"
    assert sent.detail["path_points"] >= 6 and sent.detail["expect"]["by"] == "slow"
    assert far.detail["seen"]["looks"] >= 2, "画面の下にある物は、送ってから見つける"


def test_both_modes_arrive_at_the_same_result(server, tmp_path):
    res = her_majesty(_task(server), mode="both", surface="browser", downloads=str(tmp_path), pace=PACE, seed=4)
    assert res["state"] == "ok" and res["same"]["same"], res["same"]
    assert res["same"]["downloads"][0] == [HELLO_SHA]


def test_unmet_expectation_stops_the_rest(server, tmp_path):
    t = {"start": server + "/", "steps": [{"do": "click", "text": "送信する", "expect": "受け付けません"},
                                         {"do": "download", "text": "ファイルをダウンロード"}]}
    rep = run_task(t, mode="fast", surface="browser", downloads=str(tmp_path), timeout=1.0)
    assert [s.state for s in rep.steps] == ["ok", "err", "skipped"]
    assert rep.steps[1].kind == "not_found"
