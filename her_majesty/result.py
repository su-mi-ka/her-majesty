# -*- coding: utf-8 -*-
"""結果の形。一手ごとに状態を持ち、「送った」と「効いた」を分けて返す。

- state  … ok（効いたところまで確かめた）／err（通らなかった）／
            unknown（送ったが、効いたかは分からない）／skipped（前の手で止まったので走らせなかった）
- sent   … 相手へ入力を送ったか。送った ≠ 効いた。
- effect … どうやって効いたと分かったか: changed（前後の絵が変わった）／unchanged（変わらない）／
            readback（書いた値を読み戻した）／seen（打った字が画面に見えた）／file（ファイルが届いた）／
            unknown（測れなかった）／unmeasured（測っていない）
- kind   … 通らなかった時の種類: input / not_found / timeout / blocked / mismatch / environment / internal
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

STATES = ("ok", "err", "unknown", "skipped")
KINDS = ("input", "not_found", "timeout", "blocked", "mismatch", "environment", "internal")


class Stop(Exception):
    """一手を通らなかったとして止める。kind は KINDS のどれか。detail は結果へ写す。"""

    def __init__(self, kind: str, message: str, **detail):
        super().__init__(message)
        self.kind = kind if kind in KINDS else "internal"
        self.detail = detail


@dataclass
class StepResult:
    index: int
    do: str
    state: str = "unknown"
    sent: bool = False
    effect: str = "unmeasured"
    optional: bool = False
    detail: dict = field(default_factory=dict)
    kind: str = ""
    error: str = ""
    seconds: float = 0.0


@dataclass
class Report:
    mode: str
    surface: str
    goal: str = ""
    steps: list = field(default_factory=list)
    seconds: float = 0.0
    downloads_dir: str = ""

    @property
    def state(self) -> str:
        """全体の状態。optional の手の err は全体を止めない。err が一つでもあれば err、次に unknown。"""
        hard = [s.state for s in self.steps if not (s.optional and s.state == "err")]
        if not hard:
            return "unknown"
        if "err" in hard:
            return "err"
        if "unknown" in hard or "skipped" in hard:
            return "unknown"
        return "ok"

    @property
    def downloads(self) -> list:
        return [s.detail["download"] for s in self.steps if isinstance(s.detail.get("download"), dict)]

    @property
    def answer(self) -> str:
        for s in reversed(self.steps):
            if s.do == "done" and s.detail.get("answer"):
                return str(s.detail["answer"])
        return ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["state"] = self.state
        d["downloads"] = self.downloads
        d["answer"] = self.answer
        return d

    def to_json(self, **kw) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, **kw)
