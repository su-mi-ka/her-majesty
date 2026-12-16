# -*- coding: utf-8 -*-
"""二つのやり方。同じ台本の一手ずつを、別の感覚と別の速さでこなす。

Fast（速い）… DOM・UIA・HTTP を直に叩く。待つのは相手の応答だけ。一ターンで台本を流し切って結果を返す。
Slow（遅い）… 絵を撮って字を読み（目）、見つけた所へ人の速さで手を運ぶ（手）。前後の絵を計器で比べる。
              画面に見えない物（CSS・隠れた要素）には触れない。台本が無くても、目的（goal）と
              決める者（decider）を渡せば、一手ずつ見て決めて動く。
どちらも、手の後の expect を自分の感覚で確かめる（Fast は DOM・UIA の字、Slow は目で読んだ字）。
"""
from __future__ import annotations

import os
import time

from . import human, meter
from . import http as _http
from .result import StepResult, Stop
from .see import Eye, find, find_image, norm, present, words_text
from .task import normalize, target_of


def expect_of(v):
    if v is None or v == "":
        return None
    if isinstance(v, str):
        return {"text": v}
    if isinstance(v, dict) and v.get("text"):
        return v
    raise Stop("input", "expect は字か {text, absent, timeout} です")


class Runner:
    mode = ""

    def __init__(self, surface, *, timeout: float = 10.0, use_meter: bool = True):
        self.s = surface
        self.timeout = float(timeout)
        self.use_meter = use_meter
        self.downloads = getattr(surface, "downloads_dir", None) or os.path.abspath("her-majesty-downloads")

    def run_step(self, st: dict, r: StepResult) -> None:
        if not self._common(st, r):
            self.step(st, r)
        if st["do"] not in ("expect", "wait"):
            exp = expect_of(st.get("expect"))
            if exp:
                self.check(exp, r)

    def _common(self, st: dict, r: StepResult) -> bool:
        do = st["do"]
        if do == "open":
            r.detail.update(self.s.open(st))
            r.sent, r.state, r.effect = True, "ok", "readback"
            return True
        if do == "wait":
            if "until" in st:
                self.check({"text": st["until"], "timeout": st.get("timeout", self.timeout)}, r)
            else:
                self.s.sleep(float(st.get("seconds", 1.0)))
                r.state = "ok"
            return True
        if do == "download" and st.get("url"):
            self.before_act()
            rec = _http.download(st["url"], self.downloads, name=st.get("name"), sha256=st.get("sha256"),
                                 via=st.get("via", "urllib"))
            r.detail["download"] = rec
            r.sent, r.state, r.effect = True, "ok", "file"
            return True
        if do == "shot":
            img = self.s.shot()
            path = os.path.abspath(st.get("path") or os.path.join(self.downloads, f"shot-{r.index:02d}.png"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            img.save(path)
            r.detail.update({"path": path, "size": list(img.size)})
            r.state = "ok"
            return True
        if do == "done":
            r.detail["answer"] = st.get("answer", "")
            r.state = "ok"
            return True
        if do == "give_up":
            raise Stop("blocked", st.get("why") or "あきらめました")
        if do == "expect":
            self.check({k: st[k] for k in ("text", "absent", "timeout") if k in st}, r)
            return True
        if do == "read" and st.get("url"):
            r.detail.update(_http.read_url(st["url"], via=st.get("via", "urllib")))
            r.state, r.effect = "ok", "readback"
            return True
        return False

    def need(self, attr: str, do: str) -> None:
        if not hasattr(self.s, attr):
            raise Stop("input", f"{self.s.name} の面では {self.mode} の {do} は使えません")

    def before_act(self) -> None:
        """手を出す前の間（遅いやり方だけが持つ）。"""

    def sees(self, want: str) -> tuple:
        raise NotImplementedError

    def check(self, exp: dict, r: StepResult) -> None:
        want, absent = exp["text"], bool(exp.get("absent"))
        end = time.monotonic() + float(exp.get("timeout", self.timeout))
        excerpt = ""
        while True:
            hit, excerpt = self.sees(want)
            if hit != absent:
                r.detail["expect"] = {"text": want, "absent": absent, "met": True, "by": self.mode}
                r.state = "ok"
                return
            if time.monotonic() >= end:
                break
            self.s.sleep(0.4)
        raise Stop("not_found", f"確かめ: 「{want}」が{'消えません' if absent else '出ませんでした'}",
                   expect={"text": want, "absent": absent, "met": False, "by": self.mode}, seen=excerpt[:500])


class Fast(Runner):
    """速いやり方。台本を一ターンで流して、結果をまとめて返す。"""

    mode = "fast"

    def sees(self, want: str) -> tuple:
        txt = self.s.text()
        return norm(want) in norm(txt), txt

    def _shot(self):
        if not self.use_meter:
            return None
        try:
            return self.s.shot()
        except Stop:
            return None

    def _judge(self, before, r: StepResult) -> None:
        if before is None:
            r.state = "unknown"
            return
        self.s.settle()
        r.effect = meter.judge(before, self._shot())
        r.state = "ok" if r.effect == "changed" else "unknown"

    def _target(self, st: dict, r: StepResult) -> dict:
        t = target_of(st)
        if "image" in t and not any(k in t for k in ("text", "css", "name", "xy")):
            hit = find_image(self.s.shot(), t["image"], threshold=float(t.get("threshold", 0.85)))
            if not hit:
                raise Stop("not_found", "絵の的が画面に見つかりません")
            r.detail["seen"] = hit
            return {"xy": [hit["x"] + int(t.get("dx", 0)), hit["y"] + int(t.get("dy", 0))]}
        return t

    def step(self, st: dict, r: StepResult) -> None:
        do = st["do"]
        if do in ("click", "download", "type", "press", "scroll"):
            self.need("f_click", do)
        if do in ("click", "download"):
            t = self._target(st, r)
            if do == "download":
                mark = self.s.downloads_mark()
                r.detail.update(self.s.f_click(t))
                r.sent = True
                r.detail["download"] = self.s.download_wait(mark, float(st.get("timeout", 30)))
                r.effect, r.state = "file", "ok"
                return
            before = self._shot()
            r.detail.update(self.s.f_click(t, double=bool(st.get("double"))))
            r.sent = True
            self._judge(before, r)
            return
        if do == "type":
            d = self.s.f_type(st.get("into"), st["text"])
            r.detail.update(d)
            r.sent = True
            rb = d.get("readback")
            if rb is not None:
                r.effect = "readback"
                r.state = "ok" if rb == st["text"] else "unknown"
            if st.get("enter"):
                self.s.key("Enter")
            return
        if do == "press":
            before = self._shot()
            self.s.key(st["key"])
            r.sent = True
            self._judge(before, r)
            return
        if do == "scroll":
            before = self._shot()
            self.s.f_scroll(int(st.get("dy", 400)))
            r.sent = True
            self._judge(before, r)
            return
        if do == "read":
            txt = ""
            if st.get("main") and hasattr(self.s, "html"):
                txt = _http.main_text(self.s.html(), getattr(self.s, "url", ""))
            r.detail["text"] = (txt or self.s.text())[:20000]
            r.state = "ok"
            return
        raise Stop("input", f"速いやり方は {do!r} をこの面で扱えません")


class Slow(Runner):
    """遅いやり方。見て、探して、人の速さで手を動かす。"""

    mode = "slow"

    def __init__(self, surface, *, pace: float = 1.0, seed=None, eye=None, looks: int = 5, **kw):
        super().__init__(surface, **kw)
        self.pace = human.Pace(scale=float(pace), seed=seed)
        self.rng = human.rng(self.pace)
        self.eye = eye or Eye()
        self.looks = max(1, int(looks))

    def before_act(self) -> None:
        self.s.sleep(human.think(self.rng, self.pace))

    def observe(self) -> tuple:
        img = self.s.shot()
        return img, self.eye.read(img)

    def sees(self, want: str) -> tuple:
        _, words = self.observe()
        return present(words, want), words_text(words)

    def locate(self, t: dict, img, words):
        if "xy" in t:
            return {"x": int(t["xy"][0]), "y": int(t["xy"][1]), "w": 24, "by": "xy"}
        if "image" in t:
            hit = find_image(img, t["image"], threshold=float(t.get("threshold", 0.85)))
            if hit or "text" not in t:
                return hit
        if "text" in t:
            return find(words, t["text"], nth=int(t.get("nth", 0)))
        raise Stop("input", "遅いやり方は画面に見える物で探します。的には text か image か xy を渡してください"
                   "（css・name は速いやり方の手）")

    def seek(self, t: dict) -> tuple:
        """見つかるまで、人のように見直す。一度目で無ければ間を置いてもう一度、その後は下へ送ってから見る。

        的に scroll=False を書けば送らない。scroll_by で一度に送る量（既定 600 画素）。looks で見直す回数。
        """
        words = []
        for look in range(int(t.get("looks", self.looks))):
            img, words = self.observe()
            hit = self.locate(t, img, words)
            if hit:
                hit = dict(hit)
                hit["x"] += int(t.get("dx", 0))
                hit["y"] += int(t.get("dy", 0))
                hit["looks"] = look + 1
                return hit, img, words
            self.s.sleep(human.glance(self.rng, self.pace))
            if look >= 1 and t.get("scroll", True):
                self._wheel(int(t.get("scroll_by", 600)))
                self.s.settle()
        raise Stop("not_found", f"画面に見つかりません: {t.get('text') or t.get('image')}",
                   seen=words_text(words)[:500])

    def _wheel(self, dy: int) -> None:
        for amount, dt in human.wheel_ticks(dy, self.rng, self.pace):
            self.s.wheel(amount)
            self.s.sleep(dt)

    def reach(self, x: int, y: int, width: float) -> int:
        x0, y0 = self.s.at
        n = 0
        for px, py, dt in human.path(x0, y0, x, y, width=width, rng=self.rng, pace=self.pace):
            self.s.move(px, py)
            self.s.sleep(dt)
            n += 1
        return n

    def tap(self, hit: dict, words, *, double: bool = False) -> int:
        self.s.sleep(human.think(self.rng, self.pace, len(words)))
        n = self.reach(hit["x"], hit["y"], hit.get("w", 24))
        for k in range(2 if double else 1):
            self.s.down()
            self.s.sleep(human.hold(self.rng, self.pace))
            self.s.up()
            if double and k == 0:
                self.s.sleep(0.09 * self.pace.scale)
        return n

    def _after(self, before, r: StepResult) -> tuple:
        self.s.sleep(human.glance(self.rng, self.pace))
        self.s.settle()
        after, words = self.observe()
        r.effect = meter.judge(before, after)
        r.state = "ok" if r.effect == "changed" else "unknown"
        return after, words

    @staticmethod
    def _seen(hit: dict) -> dict:
        return {k: hit[k] for k in ("text", "score", "box", "by", "looks") if k in hit}

    def step(self, st: dict, r: StepResult) -> None:
        do = st["do"]
        self.need("move", do)
        if do in ("click", "download"):
            hit, before, words = self.seek(target_of(st))
            r.detail["seen"] = self._seen(hit)
            mark = self.s.downloads_mark() if do == "download" else None
            r.detail["path_points"] = self.tap(hit, words, double=bool(st.get("double")))
            r.detail["at"] = [hit["x"], hit["y"]]
            r.sent = True
            if do == "download":
                r.detail["download"] = self.s.download_wait(mark, float(st.get("timeout", 30)))
                r.effect, r.state = "file", "ok"
                return
            self._after(before, r)
            return
        if do == "type":
            into = st.get("into")
            if into:
                hit, before, words = self.seek(into)
                r.detail["seen"] = self._seen(hit)
                r.detail["path_points"] = self.tap(hit, words)
                r.detail["select_all"] = self.s.select_all()
            else:
                before = self.s.shot()
            for ch, dt in human.keys(st["text"], rng=self.rng, pace=self.pace):
                self.s.sleep(dt)
                self.s.char(ch)
            r.sent = True
            _, words = self._after(before, r)
            if present(words, st["text"]):
                r.effect, r.state = "seen", "ok"
            if st.get("enter"):
                self.s.sleep(human.think(self.rng, self.pace))
                self.s.key("Enter")
            return
        if do == "press":
            before = self.s.shot()
            self.s.sleep(human.think(self.rng, self.pace))
            self.s.key(st["key"])
            r.sent = True
            self._after(before, r)
            return
        if do == "scroll":
            before = self.s.shot()
            self._wheel(int(st.get("dy", 400)))
            r.sent = True
            self._after(before, r)
            return
        if do == "read":
            _, words = self.observe()
            r.detail["text"] = words_text(words)
            r.detail["words"] = [w.as_dict() for w in words[:300]]
            r.state = "ok"
            return
        raise Stop("input", f"遅いやり方は {do!r} を知りません")

    def pursue(self, goal: str, decider, report, *, max_turns: int = 20, shots_dir: str | None = None) -> None:
        """台本が無い時。一手ずつ、見て、決める者に訊いて、動く。前と同じ絵で待ちの後なら、訊かずにもう少し待つ。"""
        shots_dir = shots_dir or os.path.join(self.downloads, "shots")
        os.makedirs(shots_dir, exist_ok=True)
        history, last, quiet = [], None, 0
        for turn in range(max_turns):
            img, words = self.observe()
            if (last is not None and history and history[-1]["do"] == "wait" and quiet < 3
                    and meter.judge(last, img) == "unchanged"):
                quiet += 1
                self.s.sleep(min(4.0, 0.8 * quiet))
                continue
            quiet = 0
            shot = os.path.join(shots_dir, f"turn-{turn:02d}.png")
            img.save(shot)
            obs = {"goal": goal, "turn": turn, "size": list(img.size), "url": getattr(self.s, "url", ""),
                   "screenshot": os.path.abspath(shot), "words": [w.as_dict() for w in words[:250]],
                   "history": history[-8:]}
            r = StepResult(index=len(report.steps), do="decide", optional=True)
            t1 = time.monotonic()
            try:
                st = normalize(decider(obs), turn)
                r.do = st["do"]
                r.detail["action"] = st
                self.run_step(st, r)
            except Stop as e:
                r.state, r.kind, r.error = "err", e.kind, str(e)
                r.detail.update(e.detail)
                st = r.detail.get("action") or {"do": "decide"}
            except Exception as e:
                r.state, r.kind, r.error = "err", "internal", f"{type(e).__name__}: {e}"
                st = r.detail.get("action") or {"do": "decide"}
            r.seconds = round(time.monotonic() - t1, 3)
            report.steps.append(r)
            history.append({"do": st["do"], "state": r.state, "effect": r.effect, "error": r.error,
                            **{k: st[k] for k in ("text", "xy", "key", "dy") if k in st}})
            if st["do"] in ("done", "give_up"):
                r.optional = False
                return
            last = img
        report.steps.append(StepResult(index=len(report.steps), do="done", state="unknown",
                                       error=f"{max_turns} 手で目的に届きませんでした（回数の上限）"))
