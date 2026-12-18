# -*- coding: utf-8 -*-
"""一つの道具 her_majesty(台本, mode=…)。面を選び、やり方を選び、台本を流して、一手ごとの結果を返す。"""
from __future__ import annotations

import os
import time

from . import task as _task
from .modes import Fast, Slow
from .result import Report, StepResult, Stop

MODES = ("fast", "slow", "both")
SURFACES = ("browser", "desktop", "http")


def infer_surface(t: dict) -> str:
    """面を決めていない台本から面を推す。窓の手がかりがあれば画面、url だけのダウンロードなら http。"""
    steps = t["steps"]
    if t.get("window") or t.get("hwnd") or any(s.get("app") for s in steps):
        return "desktop"
    if steps and not t.get("start") and all(s["do"] in ("download", "read") and s.get("url") for s in steps):
        return "http"
    return "browser"


def make_surface(kind: str, t: dict, opt: dict):
    downloads = opt.get("downloads") or t.get("downloads")
    if kind == "browser":
        from .browser import Browser, session_dir

        return Browser(headed=bool(opt.get("headed") or t.get("headed")), viewport=tuple(opt.get("viewport") or t.get("viewport") or (1280, 800)),
                       downloads=downloads, profile=opt.get("profile") or session_dir(opt.get("session") or t.get("session")),
                       state=opt.get("state") or t.get("state"),
                       engine=opt.get("engine") or t.get("engine") or "playwright",
                       cdp=opt.get("cdp"), timeout=float(opt.get("timeout", 15.0)))
    if kind == "desktop":
        from .desktop import Desktop

        return Desktop(window=opt.get("window") or t.get("window") or "", hwnd=opt.get("hwnd") or t.get("hwnd"),
                       hand=opt.get("hand") or t.get("hand") or "post", allow_seat=bool(opt.get("allow_seat")),
                       downloads=downloads)
    if kind == "http":
        from .http import Http

        return Http(downloads=downloads, via=opt.get("via") or t.get("via") or "urllib")
    raise Stop("input", f"surface は {' / '.join(SURFACES)} のどれかです: {kind!r}")


def run_task(task, *, mode: str = "fast", surface: str | None = None, decider=None, pace: float = 1.0,
             seed=None, max_turns: int = 20, timeout: float = 10.0, meter: bool = True,
             shots: str | None = None, **opt) -> Report:
    """一つのやり方で台本を流して Report を返す。通らなかった手の後ろは skipped（optional の手は止めない）。"""
    t0 = time.monotonic()
    rep = Report(mode=mode, surface=surface or "")
    try:
        t = _task.load(task, params=opt.pop("params", None))
        rep.goal = t.get("goal", "")
        if mode not in ("fast", "slow"):
            raise Stop("input", f"mode は {' / '.join(MODES)} のどれかです: {mode!r}")
        kind = surface or t.get("surface") or infer_surface(t)
        if kind not in SURFACES:
            raise Stop("input", f"surface は {' / '.join(SURFACES)} のどれかです: {kind!r}")
        rep.surface = kind
        steps = list(t["steps"])
        if t.get("start"):
            steps.insert(0, _task.normalize({"do": "open", "url": t["start"]}))
        if not steps and not (mode == "slow" and decider):
            raise Stop("input", "台本（steps）がありません。目的（goal）だけで動くのは、遅いやり方に decider を渡した時です")
        if decider and mode == "slow" and not t.get("goal"):
            raise Stop("input", "decider を渡す時は、台本に goal（目的）を書いてください")
        s = make_surface(kind, t, opt)
    except Stop as e:
        rep.steps.append(StepResult(index=0, do="plan", state="err", kind=e.kind, error=str(e), detail=dict(e.detail)))
        rep.seconds = round(time.monotonic() - t0, 3)
        return rep
    rep.downloads_dir = getattr(s, "downloads_dir", "")
    try:
        if mode == "slow":
            runner = Slow(s, pace=pace, seed=seed, timeout=timeout, use_meter=meter)
        else:
            runner = Fast(s, timeout=timeout, use_meter=meter)
        stopped = drive(runner, steps, rep)
        if not stopped and mode == "slow" and decider:
            from .deciders import resolve

            runner.pursue(t["goal"], resolve(decider), rep, max_turns=max_turns, shots_dir=shots)
    finally:
        s.close()
    rep.seconds = round(time.monotonic() - t0, 3)
    return rep


def drive(runner, steps: list, rep: Report) -> bool:
    """一手ずつ流す。通らなかった手（optional でない）の後ろは skipped。止まったら True。"""
    stopped = False
    for i, st in enumerate(steps):
        r = StepResult(index=i, do=st["do"], optional=bool(st.get("optional")))
        if stopped:
            r.state = "skipped"
            rep.steps.append(r)
            continue
        t1 = time.monotonic()
        try:
            runner.run_step(st, r)
        except Stop as e:
            r.state, r.kind, r.error = "err", e.kind, str(e)
            r.detail.update(e.detail)
        except Exception as e:
            r.state, r.kind, r.error = "err", "internal", f"{type(e).__name__}: {e}"
        r.seconds = round(time.monotonic() - t1, 3)
        rep.steps.append(r)
        if r.state == "err" and not r.optional:
            stopped = True
    return stopped


def same_result(a: Report, b: Report) -> dict:
    """二つの報告が同じ結果に着いたか: 全体の状態・届いたファイルの指紋・確かめの成否。"""
    da = sorted(d["sha256"] for d in a.downloads)
    db = sorted(d["sha256"] for d in b.downloads)
    ea = [s.detail["expect"]["met"] for s in a.steps if isinstance(s.detail.get("expect"), dict)]
    eb = [s.detail["expect"]["met"] for s in b.steps if isinstance(s.detail.get("expect"), dict)]
    same = a.state == b.state and da == db and ea == eb
    return {"same": same, "state": [a.state, b.state], "downloads": [da, db], "expects": [ea, eb]}


def her_majesty(task, mode: str = "fast", surface: str | None = None, **opt) -> dict:
    """一つの道具。

    mode="fast" … 台本を一ターンで流して、結果をまとめて返す（DOM・UIA・HTTP を直に）。
    mode="slow" … 画面を撮って字を読み、人の速さで手を運ぶ。goal と decider だけでも動く。
    mode="both" … 同じ台本を両方で走らせ、同じ結果に着いたかを比べる。
    """
    if mode == "both":
        base = opt.pop("downloads", None) or os.path.abspath("her-majesty-downloads")
        a = run_task(task, mode="fast", surface=surface, downloads=os.path.join(base, "fast"), **opt)
        b = run_task(task, mode="slow", surface=surface, downloads=os.path.join(base, "slow"), **opt)
        cmp = same_result(a, b)
        if cmp["same"] and a.state == "ok":
            state = "ok"
        elif "err" in (a.state, b.state):
            state = "err"
        else:
            state = "unknown"
        return {"mode": "both", "state": state, "same": cmp, "fast": a.to_dict(), "slow": b.to_dict()}
    return run_task(task, mode=mode, surface=surface, **opt).to_dict()
