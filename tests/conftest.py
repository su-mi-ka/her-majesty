# -*- coding: utf-8 -*-
import os
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tests import pages  # noqa: E402


@pytest.fixture(autouse=True)
def _no_seat(monkeypatch):
    """柵は人の席（マウスのポインタと鍵盤）を一度も動かさない。席を借りる口を呼んだら、その場で落とす。"""
    from her_majesty import desktop

    def boom(*a, **k):
        raise AssertionError("柵が人の席を動かそうとした")

    monkeypatch.setattr(desktop, "_send_input", boom)
    monkeypatch.setattr(desktop, "_set_cursor", boom)


@pytest.fixture(scope="session")
def server():
    srv = pages.serve()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture
def winapp():
    """画面の外に置いた試しの窓を起こして、その番号を渡す。終わったら閉じる。"""
    if sys.platform != "win32":
        pytest.skip("画面の面は Windows だけ")
    p = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(ROOT, "tests", "winapp.py")],
                         stdout=subprocess.PIPE, text=True)
    try:
        hwnd = int(p.stdout.readline().strip())
        time.sleep(0.4)
        yield hwnd
    finally:
        p.kill()
        p.wait(10)
