# -*- coding: utf-8 -*-
"""決める者 — 遅いやり方で、台本ではなく目的（goal）だけを渡した時に、次の一手を決める。

決める者は observation（目的・絵の道・目で読めた字と位置・これまでの手）を受けて、一手
（台本と同じ形の dict）を返す。終わりは {"do": "done", "answer": …}、無理なら {"do": "give_up", "why": …}。

- 関数をそのまま渡す
- command([...])  … 外のプログラムへ observation を JSON で標準入力に渡し、標準出力の JSON を一手として読む
- claude()        … Claude Code の CLI（claude -p）に、絵の道と読めた字を渡して一手を決めさせる
                    （絵は Read の道具で開いて見る）。パスワード・認証コード・支払いの欄には書かせない。
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess

from .result import Stop

PROMPT = """あなたは、寝込んでいる人の代わりにパソコンの前に座り、手を動かします。
目的: {goal}
いまの画面の絵: {shot}
（Read の道具でこの絵を開いて、自分の目で見てください。座標は絵の画素です。）
目で読めた字と位置（box は x0,y0,x1,y1）:
{words}
これまでの手（古い順）:
{history}

次の一手を、JSON 一つだけで返してください。説明は要りません。使える形:
{{"do":"click","text":"見えている字"}} / {{"do":"click","xy":[x,y]}} /
{{"do":"type","into":{{"text":"欄の字"}},"text":"打つ字"}} / {{"do":"press","key":"Enter"}} /
{{"do":"scroll","dy":400}} / {{"do":"wait","seconds":2}} / {{"do":"download","text":"リンクの字"}} /
{{"do":"done","answer":"人に伝える一言"}} / {{"do":"give_up","why":"できない訳"}}
パスワード・認証コード・支払いの欄には書かず、give_up で人に返してください。"""


def parse_action(text: str) -> dict:
    """文の中から最初の JSON の {…} を一つ取り出す。"""
    dec = json.JSONDecoder()
    i = text.find("{")
    while i >= 0:
        try:
            obj, _ = dec.raw_decode(text, i)
            if isinstance(obj, dict) and "do" in obj:
                return obj
        except json.JSONDecodeError:
            pass
        i = text.find("{", i + 1)
    raise Stop("input", f"決める者の返事に一手（JSON）がありません: {text[:200]!r}")


def command(argv, *, timeout: float = 300.0, cwd: str | None = None):
    """外のプログラムを決める者にする。observation を JSON で標準入力へ、一手を標準出力の JSON で受ける。"""
    argv = shlex.split(argv) if isinstance(argv, str) else list(argv)

    def decide(obs: dict) -> dict:
        try:
            p = subprocess.run(argv, input=json.dumps(obs, ensure_ascii=False), capture_output=True,
                               text=True, encoding="utf-8", timeout=timeout, cwd=cwd)
        except subprocess.TimeoutExpired as e:
            raise Stop("timeout", f"決める者が {timeout} 秒で返しませんでした") from e
        except OSError as e:
            raise Stop("environment", f"決める者を起こせません: {e}") from e
        if p.returncode != 0:
            raise Stop("environment", f"決める者が止まりました（終了 {p.returncode}）: {p.stderr[-300:]}")
        return parse_action(p.stdout)

    return decide


def _lines(obs: dict) -> tuple:
    words = "\n".join(f"- {w['text']}  box={w['box']}" for w in obs.get("words", [])) or "（読めた字はありません）"
    hist = "\n".join(json.dumps(h, ensure_ascii=False) for h in obs.get("history", [])) or "（まだありません）"
    return words, hist


def claude(*, model: str | None = None, timeout: float = 300.0, exe: str | None = None):
    """Claude Code の CLI を決める者にする。プロンプトは標準入力で渡す（長い字が引数で崩れないように）。"""
    exe = exe or shutil.which("claude")
    if not exe:
        raise Stop("environment", "claude（Claude Code の CLI）が見つかりません")

    def decide(obs: dict) -> dict:
        words, hist = _lines(obs)
        prompt = PROMPT.format(goal=obs["goal"], shot=obs["screenshot"], words=words, history=hist)
        argv = [exe, "-p", "--output-format", "text", "--allowedTools", "Read"]
        if model:
            argv += ["--model", model]
        try:
            p = subprocess.run(argv, input=prompt, capture_output=True, text=True, encoding="utf-8",
                               timeout=timeout, cwd=os.path.dirname(obs["screenshot"]))
        except subprocess.TimeoutExpired as e:
            raise Stop("timeout", f"claude が {timeout} 秒で返しませんでした") from e
        if p.returncode != 0:
            raise Stop("environment", f"claude が止まりました（終了 {p.returncode}）: {(p.stderr or p.stdout)[-300:]}")
        return parse_action(p.stdout)

    return decide


def resolve(decider):
    """decider の渡し方を一つにそろえる: 関数・"claude"・"claude:モデル"・argv の配列・コマンドの字。"""
    if callable(decider):
        return decider
    if isinstance(decider, str) and decider.split(":", 1)[0] == "claude":
        _, _, model = decider.partition(":")
        return claude(model=model or None)
    if isinstance(decider, (list, tuple, str)) and decider:
        return command(decider)
    raise Stop("input", f"decider が読めません: {decider!r}")
