# -*- coding: utf-8 -*-
"""台本の形。遅いやり方も速いやり方も、同じ台本を読む。

台本は dict（または JSON の文字・JSON のファイルの道）で、steps に一手ずつ並べる。

    {"start": "https://example.com",
     "steps": [
        {"do": "type", "into": {"text": "名前をここに"}, "text": "ふたり"},
        {"do": "click", "text": "送信する", "expect": "受け付けました"},
        {"do": "download", "text": "ファイルをダウンロード"}
     ]}

一手は短い文字でも書ける（"open https://…"・"click 送信する"・"type ふたり"・"press Enter"・
"expect 受け付けました"・"wait 2"・"scroll 400"・"download https://…"）。

的（どこを押すか）は text / image / css / name / xy のどれか。
  text  … 見えている字（遅いやり方は目で、速いやり方は DOM・UIA で探す）
  image … 小さな絵（遅いやり方の目で探す）
  css   … CSS セレクタ（速いやり方のブラウザだけ）
  name  … UIA・ARIA の名前（速いやり方だけ）
  xy    … 絵の上の点 [x, y]
どの的にも nth（何番目の当たりか）・dx・dy（当たった所からずらす画素）を添えられる。
"""
from __future__ import annotations

import json
import os

from .result import Stop

TARGET_KEYS = ("text", "image", "css", "name", "xy")
DOS = ("open", "click", "type", "press", "scroll", "wait", "read", "shot",
       "download", "expect", "done", "give_up")


def load(task) -> dict:
    """台本を読んで、手を一つずつ確かめた dict にする。読めなければ Stop("input")。"""
    if isinstance(task, dict):
        t = dict(task)
    elif isinstance(task, (str, os.PathLike)):
        s = os.fspath(task)
        if s.lstrip().startswith("{"):
            try:
                t = json.loads(s)
            except json.JSONDecodeError as e:
                raise Stop("input", f"台本の JSON が読めません: {e}") from e
        elif os.path.isfile(s):
            with open(s, encoding="utf-8") as f:
                t = json.load(f)
        else:
            t = {"goal": s}
    else:
        raise Stop("input", f"台本の型が読めません: {type(task).__name__}")
    if not isinstance(t, dict):
        raise Stop("input", "台本は {…} の形で渡してください")
    steps = t.get("steps") or []
    if not isinstance(steps, list):
        raise Stop("input", "steps は配列で渡してください")
    t["steps"] = [normalize(s, i) for i, s in enumerate(steps)]
    return t


def _short(do: str, rest: str) -> dict:
    if do == "open":
        return {"url": rest}
    if do == "download":
        if rest.startswith(("http://", "https://")):
            return {"url": rest}
        return {"text": rest} if rest else {}
    if do == "click":
        return {"text": rest} if rest else {}
    if do in ("type", "expect"):
        return {"text": rest}
    if do == "press":
        return {"key": rest}
    if do == "wait":
        return {"seconds": float(rest or 1)}
    if do == "scroll":
        return {"dy": int(rest or 400)}
    if do == "read":
        return {"url": rest} if rest else {}
    if do == "done":
        return {"answer": rest}
    if do == "give_up":
        return {"why": rest}
    return {}


def target_of(step: dict) -> dict:
    """click・download の的。step そのものか step["target"]。"""
    t = step.get("target")
    if isinstance(t, dict):
        return t
    return {k: step[k] for k in (*TARGET_KEYS, "nth", "dx", "dy", "threshold") if k in step}


def has_target(t) -> bool:
    return isinstance(t, dict) and any(k in t for k in TARGET_KEYS)


def normalize(step, i: int = 0) -> dict:
    """一手を確かめる。知らない手・足りない欄は Stop("input")。"""
    if isinstance(step, str):
        head, _, rest = step.strip().partition(" ")
        try:
            step = {"do": head, **_short(head, rest.strip())}
        except ValueError as e:
            raise Stop("input", f"{i}番目の手が読めません: {step!r}") from e
    if not isinstance(step, dict):
        raise Stop("input", f"{i}番目の手が読めません")
    st = dict(step)
    do = st.get("do")
    if do not in DOS:
        raise Stop("input", f"{i}番目の do={do!r} は知らない手です（{' / '.join(DOS)}）")
    if do == "open" and not (st.get("url") or st.get("app")):
        raise Stop("input", f"{i}番目の open には url か app が要ります")
    if do == "click" and not has_target(target_of(st)):
        raise Stop("input", f"{i}番目の click には的（{' / '.join(TARGET_KEYS)}）が要ります")
    if do == "download" and not (st.get("url") or has_target(target_of(st))):
        raise Stop("input", f"{i}番目の download には url か的が要ります")
    if do == "type":
        if not isinstance(st.get("text"), str):
            raise Stop("input", f"{i}番目の type には text（打つ字）が要ります")
        if "into" in st and not has_target(st["into"]):
            raise Stop("input", f"{i}番目の type の into は的（{' / '.join(TARGET_KEYS)}）です")
    if do == "press" and not st.get("key"):
        raise Stop("input", f"{i}番目の press には key が要ります")
    if do == "expect" and not st.get("text"):
        raise Stop("input", f"{i}番目の expect には text が要ります")
    if "xy" in st and not (isinstance(st["xy"], (list, tuple)) and len(st["xy"]) == 2):
        raise Stop("input", f"{i}番目の xy は [x, y] です")
    return st
