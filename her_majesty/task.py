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
import re

from .result import Stop

TARGET_KEYS = ("text", "image", "css", "name", "xy")
DOS = ("open", "click", "type", "press", "scroll", "wait", "read", "shot",
       "download", "expect", "done", "give_up")


PARAM = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
# 一行ずつの台本（.hm）の印。headed は値なし、param は 名前=値。
CHANT_OPTIONS = ("start", "session", "state", "engine", "surface", "goal", "window", "via", "headed", "param")
RECIPE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}")


def home() -> str:
    """Her Majesty の置き場の根。HER_MAJESTY_HOME か ~/.her-majesty（sessions/ と recipes/ を置く）。"""
    return os.environ.get("HER_MAJESTY_HOME") or os.path.join(os.path.expanduser("~"), ".her-majesty")


def recipe_path(name: str) -> str | None:
    """名前だけで呼ぶ台本（手順書）の道。根/recipes/名前.hm が在れば返す。名前に道は書けない。"""
    n = name.strip()
    if n.endswith(".hm"):
        n = n[:-3]
    if not RECIPE.fullmatch(n) or ".." in n:
        return None
    p = os.path.join(home(), "recipes", n + ".hm")
    return p if os.path.isfile(p) else None


def _json(s: str):
    try:
        return json.loads(s)
    except json.JSONDecodeError as e:
        raise Stop("input", f"台本の JSON が読めません: {e}") from e


def is_chant(s: str) -> bool:
    """字の台本が一行ずつの台本として読めるか。改行がある・@ か # で始まる・頭の語が手の名前。"""
    head = s.strip()
    if not head:
        return False
    if "\n" in head or head.startswith(("@", "#")):
        return True
    return head.split(None, 1)[0] in DOS


def chant(text: str) -> dict:
    """一行ずつの台本（.hm）を読む。空行と # の行は読まない。{ で始まる行は JSON の一手。

        @session myportal          ログインを持ち回る置き場（HER_MAJESTY_HOME/sessions/名前）
        @state   C:/…/state.json   session を初めて作る時だけ読む Playwright の状態（クッキー）
        @engine  patchright
        @param   thread=123456789  穴埋めの既定（params で上書きする）
        @start   https://example.com/messages/{{thread}}/
        click 送信する
        {"do": "type", "into": {"text": "名前をここに"}, "text": "{{who}}"}
        read
    """
    t: dict = {"steps": []}
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("@"):
            key, _, val = line[1:].partition(" ")
            key, val = key.strip(), val.strip()
            if key not in CHANT_OPTIONS:
                raise Stop("input", f"{no}行目の @{key} は知らない印です（{' / '.join('@' + k for k in CHANT_OPTIONS)}）")
            if key == "headed":
                t["headed"] = val.lower() not in ("0", "false", "no", "off")
            elif key == "param":
                name, eq, value = val.partition("=")
                if not eq or not name.strip():
                    raise Stop("input", f"{no}行目の @param は 名前=値 の形です: {val!r}")
                t.setdefault("params", {})[name.strip()] = value.strip()
            elif not val:
                raise Stop("input", f"{no}行目の @{key} に値がありません")
            else:
                t[key] = val
            continue
        t["steps"].append(_json(line) if line.startswith("{") else line)
    return t


def fill(t: dict, params: dict | None) -> dict:
    """{{名前}} を params の値で埋める。値の無い名前が残れば、何も走らせる前に Stop("input")。"""
    vals = {str(k): str(v) for k, v in (params or {}).items()}

    def one(m):
        if m.group(1) not in vals:
            raise Stop("input", f"{{{{{m.group(1)}}}}} の値がありません（params で渡してください）", missing_param=True)
        return vals[m.group(1)]

    def sub(v):
        if isinstance(v, str):
            return PARAM.sub(one, v)
        if isinstance(v, list):
            return [sub(x) for x in v]
        if isinstance(v, dict):
            return {k: sub(x) for k, x in v.items()}
        return v

    return {k: (v if k == "params" else sub(v)) for k, v in t.items()}


def _text_task(s: str) -> dict:
    if s.lstrip().startswith("{"):
        if "\n" not in s.strip():
            return _json(s)
        try:
            return json.loads(s)
        except json.JSONDecodeError:
            return chant(s)
    return chant(s)


def load(task, params: dict | None = None) -> dict:
    """台本を読んで、手を一つずつ確かめた dict にする。読めなければ Stop("input")。

    受けるのは dict・JSON の字・一行ずつの台本の字・手の配列（["open …", "read"]）・JSON か .hm のファイルの道・
    名前だけの手順書（根/recipes/名前.hm）。
    それ以外の字は目的（goal）として読む（遅いやり方に decider を渡す時）。{{名前}} は params で埋める。"""
    if isinstance(task, dict):
        t = dict(task)
    elif isinstance(task, list):
        t = {"steps": list(task)}
    elif isinstance(task, (str, os.PathLike)):
        s = os.fspath(task)
        one = "\n" not in s and not s.lstrip().startswith("{")
        found = (s if os.path.isfile(s) else recipe_path(s)) if one else None
        if found:
            with open(found, encoding="utf-8-sig") as f:
                t = _text_task(f.read())
        elif s.lstrip().startswith("{") or is_chant(s):
            t = _text_task(s)
        else:
            t = {"goal": s}
    else:
        raise Stop("input", f"台本の型が読めません: {type(task).__name__}")
    if not isinstance(t, dict):
        raise Stop("input", "台本は {…} の形で渡してください")
    t = fill(t, {**(t.get("params") or {}), **(params or {})})
    steps = t.get("steps") or []
    if not isinstance(steps, list):
        raise Stop("input", "steps は配列で渡してください")
    t["steps"] = []
    for i, step in enumerate(steps):
        try:
            t["steps"].append(normalize(step, i))
        except Stop as exc:
            exc.detail["step"] = i
            raise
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
