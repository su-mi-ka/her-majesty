# -*- coding: utf-8 -*-
"""MCP の口（標準入出力・一行に一つの JSON-RPC・依存なし）。道具は一つ、her_majesty。

    python -m her_majesty.mcp

道具を走らせている間、標準出力は標準エラーへ回す（道具の中の print が口の流れを壊さないように）。
"""
from __future__ import annotations

import contextlib
import io
import json
import sys

from . import __version__
from .run import her_majesty

TOOL = {
    "name": "her_majesty",
    "description": (
        "寝込んだ人の代わりに、ブラウザの操作・PC の画面の操作・ダウンロードをこなす一つの道具。"
        "mode=fast は台本を一ターンで流して結果をまとめて返す（DOM・UIA・HTTP を直に）。"
        "mode=slow は画面を撮って字を読み、人の速さで手を運び、前後の絵で効いたかを測る"
        "（goal と decider を渡せば台本なしでも一手ずつ決める）。"
        "mode=both は同じ台本を両方で走らせて同じ結果に着いたかを比べる。"
        "返りは一手ごとの state（ok / err / unknown / skipped）と sent・effect。送った ≠ 効いた。"),
    "inputSchema": {
        "type": "object",
        "properties": {
            "task": {"type": ["object", "string"],
                     "description": "台本 {start, steps:[{do, …}], goal} か、その JSON の字。"
                                    "do は open / click / type / press / scroll / wait / read / shot / download / expect / done"},
            "mode": {"type": "string", "enum": ["fast", "slow", "both"], "default": "fast"},
            "surface": {"type": "string", "enum": ["browser", "desktop", "http"]},
            "options": {"type": "object",
                        "description": "headed, engine(playwright/patchright/camoufox), cdp, pace, seed, downloads, "
                                       "window, hwnd, hand(post/touch/seat), allow_seat, decider, max_turns, timeout"},
        },
        "required": ["task"],
    },
}


def _err(mid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def handle(msg: dict):
    """一つの頼みに答える。知らせ（id の無い頼み）には何も返さない。"""
    mid = msg.get("id")
    method = msg.get("method", "")
    if method.startswith("notifications/"):
        return None
    if method == "initialize":
        params = msg.get("params") or {}
        result = {"protocolVersion": params.get("protocolVersion") or "2025-06-18",
                  "capabilities": {"tools": {}}, "serverInfo": {"name": "her-majesty", "version": __version__}}
    elif method == "tools/list":
        result = {"tools": [TOOL]}
    elif method == "tools/call":
        p = msg.get("params") or {}
        if p.get("name") != "her_majesty":
            return _err(mid, -32602, f"知らない道具です: {p.get('name')!r}")
        args = p.get("arguments") or {}
        opt = dict(args.get("options") or {})
        with contextlib.redirect_stdout(sys.stderr):
            res = her_majesty(args.get("task"), mode=args.get("mode", "fast"), surface=args.get("surface"), **opt)
        result = {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}],
                  "isError": res.get("state") == "err"}
    elif method == "ping":
        result = {}
    else:
        return _err(mid, -32601, f"知らない手です: {method}")
    if mid is None:
        return None
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main() -> int:
    stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8")
    out = sys.stdout.buffer
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            reply = _err(None, -32700, "JSON が読めません")
        else:
            try:
                reply = handle(msg)
            except Exception as e:
                reply = _err(msg.get("id"), -32603, f"{type(e).__name__}: {e}")
        if reply is not None:
            out.write((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
            out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
