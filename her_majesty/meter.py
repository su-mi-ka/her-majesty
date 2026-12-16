# -*- coding: utf-8 -*-
"""計器 — 手を出した前後の絵を比べて「変わった／変わらない／分からない」を決める。

見比べるのは器（モデル）ではなく計器。前後の絵を灰色の小さな升目（一升およそ 16 画素）へ縮め、
升ごとの差の平均と最大を見る。平均が mean_min 以上か、どこか一升が peak_min 以上動けば changed。
どちらかの絵が無ければ unknown（推測で埋めない）。

⚠ changed は「画面が動いた」であって「狙いどおりに効いた」ではない。狙いは expect で確かめる。
"""
from __future__ import annotations


def _grid(img):
    w, h = img.size
    return (max(8, w // 16), max(8, h // 16))


def diff(a, b):
    """前後の差 (平均, 最大の升)。どちらも 0〜1。絵が無ければ None。大きさが違えば (1, 1)。"""
    if a is None or b is None:
        return None
    from PIL import Image, ImageChops, ImageStat

    if a.size != b.size:
        return (1.0, 1.0)
    size = _grid(a)
    ga = a.convert("L").resize(size, Image.BILINEAR)
    gb = b.convert("L").resize(size, Image.BILINEAR)
    d = ImageChops.difference(ga, gb)
    return (ImageStat.Stat(d).mean[0] / 255.0, d.getextrema()[1] / 255.0)


def judge(a, b, *, mean_min: float = 0.004, peak_min: float = 0.12) -> str:
    v = diff(a, b)
    if v is None:
        return "unknown"
    mean, peak = v
    return "changed" if (mean >= mean_min or peak >= peak_min) else "unchanged"
