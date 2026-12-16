# -*- coding: utf-8 -*-
"""画面の外に置いた本物の Windows の窓で、二つのやり方を測る。人の席（ポインタ）は動かさない（conftest が見張る）。"""
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("画面の面は Windows だけ", allow_module_level=True)
pytest.importorskip("rapidocr")
pytest.importorskip("pywinauto")

from her_majesty import desktop  # noqa: E402
from her_majesty.result import Stop  # noqa: E402
from her_majesty.run import run_task  # noqa: E402

TASK = {"steps": [
    {"do": "type", "into": {"text": "名前をここに"}, "text": "ふたり"},
    {"do": "click", "text": "送信する", "expect": "受け付けました：ふたり"},
]}


def test_window_off_screen_can_be_seen(winapp):
    img = desktop.print_window(winapp)
    assert img is not None and img.size[0] > 300
    assert img.convert("L").getextrema() != (0, 0), "真っ黒ではない"


def test_fast_uses_uia(winapp):
    rep = run_task(TASK, mode="fast", surface="desktop", hwnd=winapp)
    assert rep.state == "ok", rep.to_json(indent=1)
    assert rep.steps[0].detail["readback"] == "ふたり"
    assert rep.steps[1].detail["by"] == "uia:invoke"


def test_slow_sees_and_posts_without_the_seat(winapp):
    rep = run_task(TASK, mode="slow", surface="desktop", hwnd=winapp, pace=0.03, seed=9)
    assert rep.state == "ok", rep.to_json(indent=1)
    assert rep.steps[0].effect == "seen" and rep.steps[0].detail["select_all"] is True
    assert rep.steps[1].detail["seen"]["by"] == "ocr"


def test_seat_needs_permission():
    with pytest.raises(Stop) as e:
        desktop.Desktop(hand="seat")
    assert e.value.kind == "blocked"
