"""Her Majesty の台本を読むだけの Svar ワークフロー。画面も通信も起こさない。"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from . import task
from .browser import session_dir
from .result import Stop
from .run import SURFACES, infer_surface


def inspect_file(path: Path, params: dict | None = None) -> dict:
    """台本の字や例外文は返さない。ファイル名は呼び手が index から引く。"""
    try:
        if not path.is_file():
            return {"state": "err", "reason": "not_file"}
        # Always read the named file. Never fall back to a recipe or a goal.
        raw = task._text_task(path.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict) or not isinstance(raw.get("params", {}), dict):
            return {"state": "err", "reason": "invalid_task"}
        if not isinstance(raw.get("steps", []), list):
            return {"state": "err", "reason": "invalid_steps"}
        plan = task.load(raw, params=params)
    except OSError:
        return {"state": "err", "reason": "unreadable"}
    except Stop as exc:
        if "step" in exc.detail:
            return {"state": "err", "reason": "invalid_step", "step": exc.detail["step"]}
        if exc.detail.get("missing_param"):
            return {"state": "err", "reason": "missing_param"}
        return {"state": "err", "reason": "invalid_task"}
    except (ValueError, RecursionError):
        return {"state": "err", "reason": "invalid_task"}

    if "start" in plan and not isinstance(plan["start"], str):
        return {"state": "err", "reason": "invalid_start"}
    surface = plan.get("surface") or infer_surface(plan)
    if surface not in SURFACES:
        return {"state": "err", "reason": "invalid_surface"}
    if surface == "browser":
        try:
            session_dir(plan.get("session"))
        except Stop:
            return {"state": "err", "reason": "invalid_session"}
    steps = plan["steps"]
    start = int(bool(plan.get("start")))
    if not steps and not start:
        return {"state": "err", "reason": "needs_decider" if plan.get("goal") else "empty"}
    return {"state": "ok", "surface": surface, "steps": len(steps) + start,
            "checks": sum(s["do"] == "expect" or bool(s.get("expect")) for s in steps),
            "downloads": sum(s["do"] == "download" for s in steps)}


def _worker(index: int, path: str) -> int:
    params = {}
    if source := os.environ.get("HER_MAJESTY_PARAMS_FILE"):
        try:
            if not Path(source).is_file():
                raise ValueError
            params = json.loads(Path(source).read_text(encoding="utf-8-sig"))
            if not isinstance(params, dict):
                raise ValueError
        except (OSError, ValueError, RecursionError):
            print(json.dumps({"index": index, "state": "err", "reason": "invalid_params_file"}))
            return 1
    result = inspect_file(Path(path), params)
    print(json.dumps({"index": index, **result}))
    return int(result["state"] != "ok")


def _summary(total: int) -> int:
    # Missing worker output must never turn a partial inspection into success.
    rows = [json.loads(line) for line in sys.stdin if line.strip()]
    if not total or [row["index"] for row in rows] != list(range(total)):
        print(json.dumps({"total": total, "reason": "incomplete" if total else "no_files"}))
        return 1
    failed = [r["index"] for r in rows if r["state"] != "ok"]
    print(json.dumps({"total": total, "ok": total - len(failed), "err": len(failed), "failed": failed}))
    return int(bool(failed))


def main(argv=None) -> int:
    """配布物の .svar を起動し、Svar の JSONL と終了コードをそのまま返す。"""
    parser = argparse.ArgumentParser(prog="her-majesty-preflight",
                                     description="台本を実行せずに Svar で並列に点検します。")
    parser.add_argument("--plan", action="store_true", help="Svar の実行計画だけを表示")
    parser.add_argument("--params-file", help="全台本の穴埋めに使う JSON オブジェクトのファイル")
    parser.add_argument("files", nargs="+", help=".hm または JSON の道")
    args = parser.parse_args(argv)
    svar = shutil.which("svar.exe" if os.name == "nt" else "svar")
    if not svar:
        parser.error("svar が PATH にありません。https://github.com/su-mi-ka/Svar")
    # Resolve every input against the caller's directory. Keep even large
    # batches machine-readable regardless of interactive Svar preferences.
    env = {**os.environ, "HER_MAJESTY_PY": sys.executable, "PYTHONSAFEPATH": "1",
           "SVAR_BRIEF": "0", "SVAR_MAX": str(max(4000, 256 * len(args.files)))}
    env.pop("SVAR_IN", None)
    env.pop("HER_MAJESTY_PARAMS_FILE", None)
    if args.params_file:
        env["HER_MAJESTY_PARAMS_FILE"] = args.params_file
    cmd = [svar, "--no-auto"]
    if args.plan:
        cmd.append("--plan")
    return subprocess.run([*cmd, str(Path(__file__).with_suffix(".svar")), *args.files], env=env).returncode


if __name__ == "__main__":
    op, arg = sys.argv[1:]
    sys.exit(_summary(int(arg)) if op == "--summary" else _worker(int(op), arg))
