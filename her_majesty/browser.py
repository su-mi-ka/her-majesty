# -*- coding: utf-8 -*-
"""ブラウザの面 — 自分専用のブラウザを開いて、表示領域を相手にする。

- 既定は Playwright の Chromium（窓を出さない）。headed=True で窓を出す。
  engine="patchright"（検出されにくい Chromium）・"camoufox"（検出されにくい Firefox）も選べる。
- cdp="http://127.0.0.1:9222" で、自分で --remote-debugging-port を付けて起こしたブラウザへ繋ぐ。
- 人のブラウザのプロファイルには触らない。profile を渡した時だけ、その置き場を使う。
- 座標は表示領域の CSS 画素で、撮る絵と同じ。だから目で見つけた点へ、そのまま手を運べる。
- 待つ時は page.wait_for_timeout を使う（Playwright の同期の口は、待っている間に出来事を運ぶ。
  time.sleep で眠ると、その間のダウンロードの知らせを取りこぼす）。
"""
from __future__ import annotations

import io
import json
import os
import re
import time

from .http import file_record, safe_name, unique
from .result import Stop
from .task import home

_CLICK_ROLES = ("button", "link", "menuitem", "tab", "checkbox", "radio", "option", "switch")
_TYPE_ROLES = ("textbox", "searchbox", "combobox", "spinbutton")


def _kind(e: Exception) -> str:
    return "timeout" if "Timeout" in type(e).__name__ else "blocked"


SESSION_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}")


def session_dir(name) -> str | None:
    """ログインを持ち回る置き場（根/sessions/名前）。名前が無ければ None。名前に道は書けない。"""
    if not name:
        return None
    name = str(name)
    if not SESSION_NAME.fullmatch(name) or ".." in name:
        raise Stop("input", f"session の名前は英数字と _ . - だけです（64字まで）: {name!r}")
    return os.path.join(home(), "sessions", name)


def _fresh(profile: str) -> bool:
    return not os.path.isdir(profile) or not os.listdir(profile)


def _state_path(state: str) -> str:
    p = os.path.abspath(os.path.expanduser(str(state)))
    if not os.path.isfile(p):
        raise Stop("input", f"state のファイルがありません: {state}")
    return p


def _state_cookies(state: str) -> list:
    with open(_state_path(state), encoding="utf-8") as f:
        data = json.load(f)
    return list(data.get("cookies") or [])


class Browser:
    name = "browser"

    def __init__(self, *, headed: bool = False, viewport=(1280, 800), downloads: str | None = None,
                 profile: str | None = None, state: str | None = None, engine: str = "playwright", cdp: str | None = None,
                 timeout: float = 15.0, locale: str = "ja-JP"):
        if engine not in ("playwright", "patchright", "camoufox"):
            raise Stop("input", f"engine は playwright / patchright / camoufox のどれかです: {engine!r}")
        try:
            if engine == "patchright":
                from patchright.sync_api import sync_playwright
            else:
                from playwright.sync_api import sync_playwright
        except ImportError as e:
            raise Stop("environment", "ブラウザの面には playwright が要ります"
                       "（pip install her_majesty[browser] と python -m playwright install chromium）") from e
        self.downloads_dir = os.path.abspath(downloads or "her-majesty-downloads")
        self._pw = sync_playwright().start()
        self._browser = None
        try:
            self._start(headed, viewport, profile, engine, cdp, timeout, locale, state)
        except Stop:
            self.close()
            raise
        except Exception as e:
            self.close()
            raise Stop("environment", f"ブラウザを起こせませんでした: {e}") from e

    def _start(self, headed, viewport, profile, engine, cdp, timeout, locale, state=None) -> None:
        self._ctx = None
        w, h = int(viewport[0]), int(viewport[1])
        if cdp:
            self._browser = self._pw.chromium.connect_over_cdp(cdp)
            ctx = self._browser.contexts[0] if self._browser.contexts else self._browser.new_context()
        elif engine == "camoufox":
            try:
                from camoufox.sync_api import NewBrowser
            except ImportError as e:
                raise Stop("environment", "engine=camoufox には camoufox が要ります（pip install camoufox と camoufox fetch）") from e
            self._browser = NewBrowser(self._pw, headless=not headed)
            ctx = self._browser.new_context(viewport={"width": w, "height": h}, accept_downloads=True,
                                            locale=locale)
        elif profile:
            cookies = _state_cookies(state) if state and _fresh(profile) else None
            ctx = self._pw.chromium.launch_persistent_context(
                profile, headless=not headed, viewport={"width": w, "height": h},
                accept_downloads=True, locale=locale, device_scale_factor=1)
            if cookies:
                ctx.add_cookies(cookies)
        else:
            self._browser = self._pw.chromium.launch(headless=not headed)
            ctx = self._browser.new_context(viewport={"width": w, "height": h}, accept_downloads=True,
                                            locale=locale, device_scale_factor=1,
                                                storage_state=_state_path(state) if state else None)
        self._ctx = ctx
        self.page = ctx.pages[0] if ctx.pages else ctx.new_page()
        self.page.set_default_timeout(int(timeout * 1000))
        self._downloads = []
        self.page.on("download", lambda d: self._downloads.append(d))
        ctx.on("page", lambda p: p.on("download", lambda d: self._downloads.append(d)))
        self.at = (0, 0)

    @property
    def url(self) -> str:
        return self.page.url

    # 時と目
    def sleep(self, sec: float) -> None:
        if sec > 0:
            self.page.wait_for_timeout(sec * 1000.0)

    def settle(self) -> None:
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=3000)
        except Exception:
            pass
        self.page.wait_for_timeout(150)

    def shot(self):
        from PIL import Image

        png = self.page.screenshot(caret="hide")
        return Image.open(io.BytesIO(png)).convert("RGB")

    def open(self, step: dict) -> dict:
        url = step.get("url")
        if not url:
            raise Stop("input", "ブラウザの open には url が要ります")
        try:
            resp = self.page.goto(url, wait_until="domcontentloaded")
        except Exception as e:
            raise Stop(_kind(e), f"開けませんでした: {e}") from e
        return {"url": self.page.url, "status": resp.status if resp else None, "title": self.page.title()}

    def text(self) -> str:
        try:
            return self.page.inner_text("body")
        except Exception:
            return ""

    # 人の手（遅いやり方）
    def move(self, x, y) -> None:
        self.page.mouse.move(x, y)
        self.at = (x, y)

    def down(self) -> None:
        self.page.mouse.down()

    def up(self) -> None:
        self.page.mouse.up()

    def char(self, ch: str) -> None:
        self.page.keyboard.type(ch)

    def key(self, name: str) -> None:
        self.page.keyboard.press(name)

    def select_all(self) -> bool:
        self.page.keyboard.press("Control+A")
        return True

    def wheel(self, dy: int) -> None:
        self.page.mouse.wheel(0, dy)

    # 速い手
    def locate(self, t: dict, *, action: str):
        page = self.page
        nth = int(t.get("nth", 0))
        if "css" in t:
            cands = [("css", page.locator(t["css"]))]
        elif "text" in t or "name" in t:
            s = t.get("text") or t.get("name")
            roles = _TYPE_ROLES if action == "type" else _CLICK_ROLES
            cands = [(f"role:{r}", page.get_by_role(r, name=s)) for r in roles]
            first = [("placeholder", page.get_by_placeholder(s)), ("label", page.get_by_label(s))]
            cands = (first + cands) if action == "type" else (cands + first)
            cands.append(("text", page.get_by_text(s)))
        elif "xy" in t:
            return "xy", None
        else:
            raise Stop("input", "速いやり方のブラウザの的は text / css / name / xy のどれかです")
        for by, loc in cands:
            try:
                n = loc.count()
            except Exception:
                continue
            seen = [loc.nth(k) for k in range(n)]
            vis = [el for el in seen if _visible(el)]
            if len(vis) > nth:
                return by, vis[nth]
        raise Stop("not_found", f"ページに見つかりません: {t.get('text') or t.get('name') or t.get('css')}")

    def f_click(self, t: dict, *, double: bool = False) -> dict:
        by, el = self.locate(t, action="click")
        try:
            if el is None:
                x, y = t["xy"]
                (self.page.mouse.dblclick if double else self.page.mouse.click)(x, y)
            elif double:
                el.dblclick()
            else:
                el.click()
        except Exception as e:
            raise Stop(_kind(e), f"押せませんでした: {e}", by=by) from e
        return {"by": by}

    def f_type(self, t, text: str) -> dict:
        if not t:
            self.page.keyboard.insert_text(text)
            return {"by": "focus", "readback": None}
        by, el = self.locate(t, action="type")
        try:
            if el is None:
                self.page.mouse.click(*t["xy"])
                self.page.keyboard.press("Control+A")
                self.page.keyboard.insert_text(text)
                return {"by": by, "readback": None}
            el.fill(text)
            try:
                rb = el.input_value()
            except Exception:
                rb = None
        except Exception as e:
            raise Stop(_kind(e), f"書けませんでした: {e}", by=by) from e
        return {"by": by, "readback": rb}

    def f_scroll(self, dy: int) -> None:
        self.page.mouse.wheel(0, dy)

    # ダウンロード
    def downloads_mark(self) -> int:
        return len(self._downloads)

    def download_wait(self, mark: int, timeout: float) -> dict:
        end = time.monotonic() + timeout
        while len(self._downloads) <= mark:
            if time.monotonic() >= end:
                raise Stop("timeout", "ダウンロードが始まりませんでした")
            self.page.wait_for_timeout(100)
        d = self._downloads[mark]
        os.makedirs(self.downloads_dir, exist_ok=True)
        path = unique(os.path.join(self.downloads_dir, safe_name(d.suggested_filename)))
        try:
            d.save_as(path)
        except Exception as e:
            raise Stop("blocked", f"ダウンロードを保存できませんでした: {e}") from e
        return file_record(path, url=d.url)

    def close(self) -> None:
        ctx = getattr(self, "_ctx", None)
        for f in ((ctx.close if ctx else None), (self._browser.close if self._browser else None), self._pw.stop):
            if f is None:
                continue
            try:
                f()
            except Exception:
                pass


def _visible(el) -> bool:
    try:
        return el.is_visible()
    except Exception:
        return False
