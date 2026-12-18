# -*- coding: utf-8 -*-
"""一行ずつの台本（.hm）・穴埋め（{{名前}}）・ログインの置き場（session）の名前・コマンドの口の柵。ブラウザは使わない。"""
import pytest

from her_majesty import task as T
from her_majesty.browser import session_dir
from her_majesty.result import Stop

CHANT = """
# 注釈は読まない
@session myportal
@engine patchright
@param thread=1
@start https://example.com/messages/{{thread}}/
click 送信する
{"do": "type", "into": {"text": "名前をここに"}, "text": "{{who}}"}
read
"""


def test_chant_reads_marks_steps_and_json_lines():
    t = T.load(CHANT, params={"who": "ふたり"})
    assert t["session"] == "myportal" and t["engine"] == "patchright"
    assert t["start"] == "https://example.com/messages/1/"
    assert [s["do"] for s in t["steps"]] == ["click", "type", "read"]
    assert t["steps"][0]["text"] == "送信する"
    assert t["steps"][1]["into"] == {"text": "名前をここに"} and t["steps"][1]["text"] == "ふたり"


def test_params_override_the_default_and_a_missing_one_stops():
    assert T.load(CHANT, params={"thread": "468", "who": "x"})["start"].endswith("/468/")
    with pytest.raises(Stop) as e:
        T.load(CHANT)
    assert e.value.kind == "input" and "{{who}}" in str(e.value)


def test_unknown_mark_and_bad_param_stop_before_anything_runs():
    for bad in ("@sesion x\nread", "@param thread\nread", "@session\nread", "click\nread"):
        with pytest.raises(Stop):
            T.load(bad)


def test_one_line_step_list_and_files_are_scripts_and_a_sentence_is_a_goal(tmp_path):
    assert T.load("read https://example.com/")["steps"][0] == {"do": "read", "url": "https://example.com/"}
    assert [s["do"] for s in T.load(["open https://example.com/", "read"])["steps"]] == ["open", "read"]
    p = tmp_path / "x.hm"
    p.write_text("@session s1\nopen https://example.com/{{a}}\n", encoding="utf-8")
    t = T.load(str(p), params={"a": "b"})
    assert t["session"] == "s1" and t["steps"][0]["url"] == "https://example.com/b"
    j = tmp_path / "x.json"
    j.write_text('{"steps": ["read https://example.com/{{a}}"]}', encoding="utf-8")
    assert T.load(str(j), params={"a": "c"})["steps"][0]["url"] == "https://example.com/c"
    assert T.load("フォームに名前を入れて送る") == {"goal": "フォームに名前を入れて送る", "steps": []}
    assert T.load('{"do": "read"}\nread')["steps"][0]["do"] == "read", "頭が JSON の一手でも、二行あれば一行ずつの台本"


def test_a_bare_name_loads_the_recipe_from_home(monkeypatch, tmp_path):
    monkeypatch.setenv("HER_MAJESTY_HOME", str(tmp_path))
    (tmp_path / "recipes").mkdir()
    (tmp_path / "recipes" / "biz_read.hm").write_text("@session biz\nopen https://example.com/{{thread}}/\nread\n",
                                                      encoding="utf-8")
    t = T.load("biz_read", params={"thread": "9"})
    assert t["session"] == "biz" and t["steps"][0]["url"] == "https://example.com/9/"
    assert T.load("biz_read.hm", params={"thread": "9"})["session"] == "biz"
    assert T.load("nothing_here") == {"goal": "nothing_here", "steps": []}
    assert T.load("../recipes/biz_read") == {"goal": "../recipes/biz_read", "steps": []}, "名前に道は書けない"


def test_session_dir_lives_under_home_and_refuses_paths(monkeypatch, tmp_path):
    monkeypatch.setenv("HER_MAJESTY_HOME", str(tmp_path))
    assert session_dir("myportal") == str(tmp_path / "sessions" / "myportal")
    assert session_dir("") is None and session_dir(None) is None
    for bad in ("../x", "a/b", "a\\b", "..", "a..b", " x", "x" * 65):
        with pytest.raises(Stop):
            session_dir(bad)


def test_cli_passes_session_state_and_params(monkeypatch):
    import her_majesty.__main__ as M

    seen = {}

    def fake(task, **kw):
        seen.update(kw, task=task)
        return {"state": "ok"}

    monkeypatch.setattr(M, "her_majesty", fake)
    assert M.main(["read https://e.example/", "--session", "s", "--state", "st.json",
                   "--param", "a=1", "--param", "b=x=y"]) == 0
    assert seen["session"] == "s" and seen["state"] == "st.json" and seen["params"] == {"a": "1", "b": "x=y"}
    with pytest.raises(SystemExit):
        M.main(["read https://e.example/", "--param", "novalue"])
