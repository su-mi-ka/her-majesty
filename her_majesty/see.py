# -*- coding: utf-8 -*-
"""目 — 絵の中の字を読み（RapidOCR）、言われた字や絵がどこにあるかを探す。

読むのは絵だけ。DOM も UIA も見ない（それは速いやり方の手）。だから遅いやり方は、
人に見えている物しか押せない。字の比べ方は NFKC で揃え、空白を無視し、英字の大小を無視する。
"""
from __future__ import annotations

import logging
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

from .result import Stop


@dataclass
class Word:
    text: str
    box: tuple
    score: float

    @property
    def center(self) -> tuple:
        x0, y0, x1, y1 = self.box
        return ((x0 + x1) // 2, (y0 + y1) // 2)

    def as_dict(self) -> dict:
        return {"text": self.text, "box": list(self.box), "score": round(self.score, 3)}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "")
    return "".join(s.split()).lower()


def _width(ch: str) -> float:
    return 0.55 if ord(ch) < 0x2E80 else 1.0


def _quiet():
    for name in ("RapidOCR", "rapidocr"):
        logging.getLogger(name).setLevel(logging.ERROR)


class Eye:
    """RapidOCR を一度だけ起こして使い回す。"""

    def __init__(self, min_score: float = 0.5):
        self.min_score = min_score
        self._engine = None

    def _get(self):
        if self._engine is None:
            _quiet()
            try:
                from rapidocr import RapidOCR
            except ImportError as e:
                raise Stop("environment", "目には rapidocr が要ります（pip install her_majesty[eyes]）") from e
            _quiet()
            self._engine = RapidOCR()
            _quiet()
        return self._engine

    def read(self, img) -> list:
        """絵の中の字を、上から下・左から右の順で返す。"""
        if img is None:
            return []
        import numpy as np

        arr = np.asarray(img.convert("RGB"))[:, :, ::-1].copy()
        r = self._get()(arr)
        boxes = getattr(r, "boxes", None)
        if boxes is None:
            return []
        txts = getattr(r, "txts", None) or ()
        scores = getattr(r, "scores", None) or ()
        out = []
        for b, t, sc in zip(boxes.tolist(), txts, scores):
            if float(sc) < self.min_score:
                continue
            xs = [p[0] for p in b]
            ys = [p[1] for p in b]
            out.append(Word(str(t), (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))), float(sc)))
        out.sort(key=lambda w: (w.box[1] // 12, w.box[0]))
        return out


def find(words, target: str, *, nth: int = 0, min_ratio: float = 0.75):
    """読めた字の中から target を探す。当たれば {x, y, w, box, text, score, by}。無ければ None。

    一つの箱に target より長い字が入っていたら、字の幅の比で、当たった所だけを切り出す。
    同じ字が無ければ、似ている（SequenceMatcher の比が min_ratio 以上の）箱を、確かさを下げて当てる。
    """
    t = norm(target)
    if not t:
        return None
    hits = []
    for w in words:
        n = norm(w.text)
        if not n:
            continue
        k = n.find(t)
        x0, y0, x1, y1 = w.box
        if k >= 0:
            ws = [_width(c) for c in n]
            tot = sum(ws) or 1.0
            a = sum(ws[:k]) / tot
            b = sum(ws[:k + len(t)]) / tot
            box = (int(x0 + (x1 - x0) * a), y0, int(x0 + (x1 - x0) * b), y1)
            hits.append((1.0 if len(n) == len(t) else 0.9, box, w))
        else:
            r = SequenceMatcher(None, t, n).ratio()
            if r >= min_ratio:
                hits.append((r * 0.85, (x0, y0, x1, y1), w))
    if not hits:
        return None
    hits.sort(key=lambda h: (-round(h[0], 3), h[1][1] // 12, h[1][0]))
    if nth >= len(hits):
        return None
    sc, (x0, y0, x1, y1), w = hits[nth]
    return {"x": (x0 + x1) // 2, "y": (y0 + y1) // 2, "w": max(8, x1 - x0),
            "box": [x0, y0, x1, y1], "text": w.text, "score": round(sc * w.score, 3), "by": "ocr"}


def present(words, target: str) -> bool:
    """target が画面に見えているか。箱ごとと、全部をつないだ字の両方で見る。"""
    if find(words, target, min_ratio=0.8) is not None:
        return True
    return norm(target) in norm("".join(w.text for w in words))


def words_text(words) -> str:
    return " ".join(w.text for w in words)


def find_image(img, needle, *, threshold: float = 0.85):
    """小さな絵 needle（道か PIL の絵）を img の中から探す。当たれば {x, y, w, score, by}。"""
    try:
        import cv2
        import numpy as np
        from PIL import Image
    except ImportError as e:
        raise Stop("environment", "絵で探すには opencv-python と numpy が要ります") from e
    if img is None:
        return None
    nd = Image.open(needle) if isinstance(needle, str) else needle
    hay = cv2.cvtColor(np.asarray(img.convert("RGB")), cv2.COLOR_RGB2GRAY)
    pin = cv2.cvtColor(np.asarray(nd.convert("RGB")), cv2.COLOR_RGB2GRAY)
    if pin.shape[0] > hay.shape[0] or pin.shape[1] > hay.shape[1]:
        return None
    res = cv2.matchTemplate(hay, pin, cv2.TM_CCOEFF_NORMED)
    _, mx, _, loc = cv2.minMaxLoc(res)
    if mx < threshold:
        return None
    h, w = pin.shape[:2]
    return {"x": loc[0] + w // 2, "y": loc[1] + h // 2, "w": w,
            "box": [loc[0], loc[1], loc[0] + w, loc[1] + h], "score": round(float(mx), 3), "by": "image"}
