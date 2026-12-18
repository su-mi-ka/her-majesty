# -*- coding: utf-8 -*-
"""コマンドの口。python -m her_majesty 台本 --mode slow|fast|both

終了コード: 0 = ok（効いたところまで確かめた）／1 = err（通らなかった手がある）／3 = unknown（送ったまで）
"""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .run import her_majesty


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="her-majesty",
        description="寝込んだ人の代わりに、ブラウザ・PC の画面・ダウンロードをこなす。"
                    "mode=slow（見て人の速さで）/ fast（一ターンで台本を流す）/ both（両方で走らせて比べる）")
    ap.add_argument("task", nargs="?", default="-",
                    help="台本（JSON のファイルの道・JSON の字・目的の文）。- なら標準入力から")
    ap.add_argument("--call", action="store_true",
                    help="標準入力の {task, mode, surface, options} をそのまま渡して呼ぶ（道具の口から呼ぶ時）")
    ap.add_argument("--mode", choices=["fast", "slow", "both"], default="fast")
    ap.add_argument("--surface", choices=["browser", "desktop", "http"])
    ap.add_argument("--headed", action="store_true", help="ブラウザの窓を出す")
    ap.add_argument("--engine", choices=["playwright", "patchright", "camoufox"])
    ap.add_argument("--cdp", help="自分で起こしたブラウザの CDP の口（http://127.0.0.1:9222 など）")
    ap.add_argument("--profile", help="ブラウザのプロファイルの置き場（人のプロファイルは渡さない）")
    ap.add_argument("--session", help="ログインを持ち回る置き場の名前（HER_MAJESTY_HOME/sessions/名前）")
    ap.add_argument("--state", help="session を初めて作る時に読む Playwright の状態（クッキー）の JSON")
    ap.add_argument("--param", action="append", default=[], metavar="名前=値", help="台本の {{名前}} を埋める（何度でも）")
    ap.add_argument("--pace", type=float, default=1.0, help="遅いやり方の時間の倍率（1.0 が人の速さ）")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--downloads", help="ダウンロードと絵を置くフォルダ")
    ap.add_argument("--window", help="画面の面: 相手にする窓の題（正規表現）")
    ap.add_argument("--hwnd", type=int)
    ap.add_argument("--hand", choices=["post", "touch", "seat"], help="画面の面の手（既定 post＝席を奪わない）")
    ap.add_argument("--allow-seat", action="store_true", help="hand=seat（人と同じポインタ）を許す")
    ap.add_argument("--decider", help="遅いやり方で目的だけを渡す時: claude / claude:モデル / 外のコマンド")
    ap.add_argument("--max-turns", type=int, default=20)
    ap.add_argument("--timeout", type=float, default=10.0, help="確かめ（expect）を待つ秒")
    ap.add_argument("--out", help="結果の JSON を書くファイル")
    ap.add_argument("--version", action="version", version=f"her-majesty {__version__}")
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.call:
        import io

        args = json.load(io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8"))
        res = her_majesty(args.get("task"), mode=args.get("mode") or "fast", surface=args.get("surface") or None,
                          **dict(args.get("options") or {}))
        sys.stdout.buffer.write(json.dumps(res, ensure_ascii=False).encode("utf-8"))
        return {"ok": 0, "err": 1}.get(res.get("state"), 3)
    task = sys.stdin.read() if a.task == "-" else a.task
    opt = {"headed": a.headed or None, "engine": a.engine, "cdp": a.cdp, "profile": a.profile, "session": a.session, "state": a.state,
           "seed": a.seed, "downloads": a.downloads, "window": a.window, "hwnd": a.hwnd, "hand": a.hand,
           "allow_seat": a.allow_seat or None, "decider": a.decider}
    opt = {k: v for k, v in opt.items() if v is not None}
    params = {}
    for p in a.param:
        k, eq, v = p.partition("=")
        if not eq or not k:
            build_parser().error(f"--param は 名前=値 の形です: {p!r}")
        params[k] = v
    if params:
        opt["params"] = params
    res = her_majesty(task, mode=a.mode, surface=a.surface, pace=a.pace, max_turns=a.max_turns,
                   timeout=a.timeout, **opt)
    out = json.dumps(res, ensure_ascii=False, indent=2)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(out)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(out)
    return {"ok": 0, "err": 1}.get(res.get("state"), 3)


if __name__ == "__main__":
    sys.exit(main())
