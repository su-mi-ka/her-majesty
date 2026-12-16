# -*- coding: utf-8 -*-
"""人の速さ — 手の道筋と打鍵の間。決まった種（seed）から作るので、同じ種なら同じ動きになる。

- 道筋は三次ベジェ曲線。始点と終点の間に、横へずらした制御点を二つ置く（真っ直ぐには動かない）。
- 速さは最小躍度の形 s(u) = 10u³ − 15u⁴ + 6u⁵。出だしと着く手前が遅く、真ん中が速い。
- かかる時間は Fitts の法則 MT = a + b·log2(D/W + 1)。遠いほど・的が小さいほど長い。
- 打鍵は一字ごとに揺れる間を置き、句読点と空白の後は少し長く、ときどき考える間を挟む。
- Pace.scale は時間の倍率。1.0 が人の速さ、0.02 なら同じ形のまま 50 倍速い（柵で使う）。
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Pace:
    scale: float = 1.0
    seed: int | None = None
    cpm: float = 280.0
    fitts_a: float = 0.12
    fitts_b: float = 0.16


def rng(pace: Pace) -> random.Random:
    return random.Random(pace.seed)


def fitts(distance: float, width: float, pace: Pace) -> float:
    """手を運ぶ秒（Fitts の法則に pace.scale を掛けた物）。"""
    return (pace.fitts_a + pace.fitts_b * math.log2(distance / max(width, 1.0) + 1.0)) * pace.scale


def _ease(u: float) -> float:
    return u * u * u * (10.0 - 15.0 * u + 6.0 * u * u)


def path(x0, y0, x1, y1, *, width: float = 24.0, rng: random.Random, pace: Pace) -> list:
    """(x0,y0) から (x1,y1) へ手を運ぶ点の並び [(x, y, その点までの秒), …]。最後の点は必ず (x1,y1)。"""
    dx, dy = float(x1 - x0), float(y1 - y0)
    d = math.hypot(dx, dy)
    if d < 1.0:
        return [(int(round(x1)), int(round(y1)), 0.0)]
    total = fitts(d, width, pace)
    n = max(6, min(60, int(d / 14) + 6))
    nx, ny = -dy / d, dx / d
    bend = rng.uniform(-0.22, 0.22) * d
    k1, k2 = rng.uniform(0.5, 1.0), rng.uniform(0.2, 0.7)
    c1 = (x0 + dx * 0.3 + nx * bend * k1, y0 + dy * 0.3 + ny * bend * k1)
    c2 = (x0 + dx * 0.7 + nx * bend * k2, y0 + dy * 0.7 + ny * bend * k2)
    out = []
    for i in range(1, n + 1):
        s = _ease(i / n)
        m = 1.0 - s
        bx = m ** 3 * x0 + 3 * m * m * s * c1[0] + 3 * m * s * s * c2[0] + s ** 3 * x1
        by = m ** 3 * y0 + 3 * m * m * s * c1[1] + 3 * m * s * s * c2[1] + s ** 3 * y1
        if i < n:
            bx += rng.uniform(-0.6, 0.6)
            by += rng.uniform(-0.6, 0.6)
        out.append((int(round(bx)), int(round(by)), total / n))
    out[-1] = (int(round(x1)), int(round(y1)), total / n)
    return out


_LONG_AFTER = set(" 　、。，．,.!?！？\n")


def keys(text: str, *, rng: random.Random, pace: Pace) -> list:
    """打つ字と、その字を打つ前の間 [(字, 秒), …]。"""
    base = 60.0 / pace.cpm
    out = []
    for i, ch in enumerate(text):
        dt = base * rng.uniform(0.55, 1.6)
        if i and text[i - 1] in _LONG_AFTER:
            dt += rng.uniform(0.12, 0.35)
        if i and i % 11 == 0 and rng.random() < 0.3:
            dt += rng.uniform(0.3, 0.8)
        out.append((ch, dt * pace.scale))
    return out


def think(rng: random.Random, pace: Pace, words: int = 0) -> float:
    """手を出す前に、画面を読んで決める間。読む字が多いほど少し長い。"""
    return (rng.uniform(0.35, 0.9) + 0.015 * min(words, 200)) * pace.scale


def glance(rng: random.Random, pace: Pace) -> float:
    """見直すまでの短い間。"""
    return rng.uniform(0.25, 0.6) * pace.scale


def hold(rng: random.Random, pace: Pace) -> float:
    """ボタンを押してから離すまで。"""
    return rng.uniform(0.06, 0.14) * pace.scale


def wheel_ticks(dy: int, rng: random.Random, pace: Pace) -> list:
    """ホイールを一段ずつ回す [(段の量, 次までの秒), …]。人は一度に回し切らない。"""
    sign = 1 if dy >= 0 else -1
    left = abs(int(dy))
    out = []
    while left > 0:
        step = min(100, left)
        out.append((sign * step, rng.uniform(0.05, 0.18) * pace.scale))
        left -= step
    return out
