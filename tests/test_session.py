# -*- coding: utf-8 -*-
"""ログインを持ち回る置き場（session）と、初めて作る時だけ読む状態（state）の柵。本物の Chromium（窓を出さない）。"""
import json
import time

from her_majesty.run import run_task


def _run(script, **opt):
    return run_task(script, mode="fast", surface="browser", timeout=2.0, **opt).to_dict()


def _me(server, **opt):
    return _run(f"open {server}/me\nexpect あなたは fio", **opt)["state"]


def _state(who):
    return json.dumps({"cookies": [{"name": "who", "value": who, "domain": "127.0.0.1", "path": "/",
                                    "expires": int(time.time()) + 3600, "httpOnly": False, "secure": False,
                                    "sameSite": "Lax"}], "origins": []})


def test_session_keeps_the_login_between_runs(server, tmp_path, monkeypatch):
    monkeypatch.setenv("HER_MAJESTY_HOME", str(tmp_path / "home"))
    d = str(tmp_path / "d")
    first = _run(f"@session s\nopen {server}/login\nexpect 入りました", downloads=d)
    assert first["state"] == "ok", first
    assert _me(server, session="s", downloads=d) == "ok", "同じ置き場の二度目は入ったまま"
    assert _me(server, session="other", downloads=d) == "err", "別の置き場には持ち越さない"
    assert _me(server, downloads=d) == "err", "session なしは毎回まっさら"


def test_state_seeds_a_new_session_only_once(server, tmp_path, monkeypatch):
    monkeypatch.setenv("HER_MAJESTY_HOME", str(tmp_path / "home"))
    d = str(tmp_path / "d")
    fio, bob = tmp_path / "fio.json", tmp_path / "bob.json"
    fio.write_text(_state("fio"), encoding="utf-8")
    bob.write_text(_state("bob"), encoding="utf-8")
    assert _me(server, session="seed", state=str(fio), downloads=d) == "ok"
    assert _me(server, session="seed", state=str(bob), downloads=d) == "ok", "二度目からは state を読まない（新しい札を古い控えで上書きしない）"
    assert _me(server, state=str(fio), downloads=d) == "ok", "session なしでも state は読む"
    assert _me(server, state=str(bob), downloads=d) == "err"
    res = _run(f"open {server}/me", state=str(tmp_path / "none.json"), downloads=d)
    assert res["state"] == "err" and res["steps"][0]["kind"] == "input", res
