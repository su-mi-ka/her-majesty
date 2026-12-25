# -*- coding: utf-8 -*-
"""Svar で台本を並べて調べる。手は実行せず、台本の中身を返りに残さない。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SVAR = shutil.which("svar")
needs_svar = pytest.mark.skipif(not SVAR, reason="svar が PATH に無い")


def _run(tmp_path, *paths, plan=False):
    args = [SVAR, "--no-auto"]
    if plan:
        args.append("--plan")
    env = {**os.environ, "HER_MAJESTY_PY": sys.executable, "SVAR_BRIEF": "0",
           "HER_MAJESTY_HOME": str(tmp_path / "home")}
    env.pop("HER_MAJESTY_PARAMS_FILE", None)
    env.pop("SVAR_IN", None)
    return subprocess.run([*args, "her_majesty/preflight.svar", *paths], cwd=ROOT, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=60)


def _results(p, count):
    rows = [json.loads(line) for line in p.stdout.splitlines()]
    by_name = {r["name"]: r for r in rows if "name" in r}
    assert by_name["inspect"]["items"]["total"] == count
    items = [json.loads(line) for line in by_name["inspect"]["out"].splitlines()]
    assert [item["index"] for item in items] == list(range(count))
    return items, json.loads(by_name["summary"]["out"])


@needs_svar
def test_preflight_checks_both_formats_without_running_them(tmp_path, server):
    chant = tmp_path / "台本 $(echo x) ' a.hm"
    chant.write_text("@session private_session\n@start about:blank\ntype private_text\n", encoding="utf-8")
    task = tmp_path / "download.json"
    dest = tmp_path / "downloads"
    task.write_text(json.dumps({"downloads": str(dest), "steps": [f"download {server}/files/hello.txt"]}),
                    encoding="utf-8")
    p = _run(tmp_path, chant, task)
    assert p.returncode == 0, p.stdout + p.stderr
    items, summary = _results(p, 2)
    assert [(r["state"], r["surface"], r["steps"]) for r in items] == [
        ("ok", "browser", 2), ("ok", "http", 1)]
    assert summary["ok"] == summary["total"] == 2 and summary["failed"] == []
    assert not dest.exists() and not (tmp_path / "home").exists()
    for secret in ("private_session", "private_text", server):
        assert secret not in p.stdout + p.stderr


@needs_svar
def test_preflight_collects_all_failures_in_input_order(tmp_path):
    unfilled, valid, bad = (tmp_path / name for name in ("missing.hm", "valid.hm", "bad.json"))
    unfilled.write_text("type {{who}}\n", encoding="utf-8")
    valid.write_text("read https://example.org/\n", encoding="utf-8")
    bad.write_text('{"steps": [{"do": "private_bad_step"}]}', encoding="utf-8")
    p = _run(tmp_path, unfilled, valid, bad, tmp_path / "absent.hm")
    assert p.returncode == 1, p.stdout + p.stderr
    items, summary = _results(p, 4)
    assert [r["state"] for r in items] == ["err", "ok", "err", "err"]
    assert [items[i]["reason"] for i in (0, 2, 3)] == ["missing_param", "invalid_step", "not_file"]
    assert items[2]["step"] == 0
    assert [summary[k] for k in ("total", "ok", "err", "failed")] == [4, 1, 3, [0, 2, 3]]
    assert "private_bad_step" not in p.stdout + p.stderr


@needs_svar
def test_preflight_plan_only_and_empty_input(tmp_path):
    p = _run(tmp_path, tmp_path / "absent.hm", plan=True)
    assert p.returncode == 0, p.stdout + p.stderr
    plan = json.loads(p.stdout)["plan"]
    assert {"inspect", "summary"} <= {line["name"] for line in plan["lines"]}
    assert _run(tmp_path).returncode == 1


@needs_svar
def test_preflight_command_params_and_relative_paths(tmp_path, monkeypatch, capfd):
    from her_majesty.preflight import main

    monkeypatch.chdir(tmp_path)
    # The checkout is importable even when testing without pip install.
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    monkeypatch.setenv("SVAR_IN", str(ROOT))
    monkeypatch.setenv("SVAR_BRIEF", "1")
    monkeypatch.setenv("SVAR_MAX", "10")
    script = tmp_path / "read.hm"
    script.write_text("read https://example.org/{{key}}\n", encoding="utf-8")
    params = tmp_path / "params.json"
    params.write_text('{"key":"private_value"}', encoding="utf-8")
    argv = ["--params-file", params.name, script.name]
    assert main(argv) == 0
    out, err = capfd.readouterr()
    assert "private_value" not in out + err
    rows = [json.loads(line) for line in out.splitlines()]
    item = json.loads(next(r["out"] for r in rows if r.get("name") == "inspect"))
    assert item["state"] == "ok" and item["surface"] == "http"

    params.write_text("private_malformed", encoding="utf-8")
    assert main(argv) == 1
    out, err = capfd.readouterr()
    assert "invalid_params_file" in out and "private_malformed" not in out + err


def test_preflight_requires_svar(monkeypatch, capsys):
    from her_majesty.preflight import main

    monkeypatch.setenv("PATH", "")
    with pytest.raises(SystemExit) as exc:
        main(["sample.hm"])
    assert exc.value.code == 2
    assert "su-mi-ka/Svar" in capsys.readouterr().err
