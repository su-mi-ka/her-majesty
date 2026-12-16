# -*- coding: utf-8 -*-
"""画面の面（Windows）— 窓を一つ相手にする（window の題の正規表現か hwnd）か、画面全体を相手にする。

目:
  窓    … PrintWindow（PW_RENDERFULLCONTENT）。前に出ていない窓も、画面の外に置いた窓も撮れる。
  全体  … mss で仮想画面全体。
手（hand）:
  post  … 窓へ直に PostMessage（既定）。人のマウスの席を一ミリも動かさない。
          押す点の下の子窓を幾何で辿って送るので、画面の外の窓にも届く。生入力を読む窓（ゲーム等）には届かない。
  touch … 合成タッチ（fio-synthetic-touch）。人のマウスとは別の装置の接点。画面に本当に触れる。
  seat  … SendInput（人と同じポインタ）。allow_seat=True の時だけ。終わったらポインタを元の位置へ戻す。
速い手:
  UIA（pywinauto）で窓の中の部品を名前・値から引き、Invoke と Value で押す・書く。
"""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes

from .http import DirWatch
from .result import Stop
from .see import norm

WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP = 0x0200, 0x0201, 0x0202
WM_MOUSEWHEEL, WM_KEYDOWN, WM_KEYUP, WM_CHAR = 0x020A, 0x0100, 0x0101, 0x0102
MK_LBUTTON, EM_SETSEL = 0x0001, 0x00B1
PW_RENDERFULLCONTENT = 2
CWP_SKIPINVISIBLE, CWP_SKIPTRANSPARENT = 0x0001, 0x0004
VK = {"enter": 0x0D, "return": 0x0D, "tab": 0x09, "escape": 0x1B, "esc": 0x1B, "backspace": 0x08,
      "delete": 0x2E, "space": 0x20, "arrowup": 0x26, "arrowdown": 0x28, "arrowleft": 0x25,
      "arrowright": 0x27, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22}
CHAR_OF = {0x0D: "\r", 0x09: "\t", 0x08: "\b", 0x1B: "\x1b", 0x20: " "}
_CLICK_KINDS = ("Button", "Hyperlink", "MenuItem", "ListItem", "CheckBox", "RadioButton", "TabItem",
                "SplitButton", "TreeItem")
_TYPE_KINDS = ("Edit", "Document", "ComboBox")


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTU(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTU)]


POINT = wintypes.POINT
_API = None


def _api():
    global _API
    if _API is not None:
        return _API
    if sys.platform != "win32":
        raise Stop("environment", "画面の面は Windows だけです（ブラウザの面はどの OS でも動きます）")
    u = ctypes.WinDLL("user32", use_last_error=True)
    g = ctypes.WinDLL("gdi32", use_last_error=True)
    H, HDC, UINT = wintypes.HWND, wintypes.HDC, wintypes.UINT
    sig = {
        "GetWindowRect": ([H, ctypes.POINTER(RECT)], wintypes.BOOL),
        "ClientToScreen": ([H, ctypes.POINTER(POINT)], wintypes.BOOL),
        "ScreenToClient": ([H, ctypes.POINTER(POINT)], wintypes.BOOL),
        "MapWindowPoints": ([H, H, ctypes.POINTER(POINT), UINT], ctypes.c_int),
        "ChildWindowFromPointEx": ([H, POINT, UINT], H),
        "WindowFromPoint": ([POINT], H),
        "PostMessageW": ([H, UINT, wintypes.WPARAM, wintypes.LPARAM], wintypes.BOOL),
        "GetWindowDC": ([H], HDC),
        "ReleaseDC": ([H, HDC], ctypes.c_int),
        "PrintWindow": ([H, HDC, UINT], wintypes.BOOL),
        "IsWindow": ([H], wintypes.BOOL),
        "IsWindowVisible": ([H], wintypes.BOOL),
        "GetWindowTextLengthW": ([H], ctypes.c_int),
        "GetWindowTextW": ([H, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
        "GetClassNameW": ([H, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
        "GetWindowThreadProcessId": ([H, ctypes.POINTER(wintypes.DWORD)], wintypes.DWORD),
        "MapVirtualKeyW": ([UINT, UINT], UINT),
        "GetCursorPos": ([ctypes.POINTER(POINT)], wintypes.BOOL),
        "SetCursorPos": ([ctypes.c_int, ctypes.c_int], wintypes.BOOL),
        "SendInput": ([UINT, ctypes.POINTER(INPUT), ctypes.c_int], UINT),
        "GetSystemMetrics": ([ctypes.c_int], ctypes.c_int),
    }
    for name, (args, res) in sig.items():
        f = getattr(u, name)
        f.argtypes, f.restype = args, res
    gsig = {
        "CreateCompatibleDC": ([HDC], HDC),
        "CreateCompatibleBitmap": ([HDC, ctypes.c_int, ctypes.c_int], wintypes.HBITMAP),
        "SelectObject": ([HDC, wintypes.HGDIOBJ], wintypes.HGDIOBJ),
        "DeleteObject": ([wintypes.HGDIOBJ], wintypes.BOOL),
        "DeleteDC": ([HDC], wintypes.BOOL),
        "GetDIBits": ([HDC, wintypes.HBITMAP, UINT, UINT, ctypes.c_void_p,
                       ctypes.POINTER(BITMAPINFOHEADER), UINT], ctypes.c_int),
    }
    for name, (args, res) in gsig.items():
        f = getattr(g, name)
        f.argtypes, f.restype = args, res
    try:
        u.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
    _API = (u, g)
    return _API


def _lparam(x: int, y: int) -> int:
    return ((int(y) & 0xFFFF) << 16) | (int(x) & 0xFFFF)


def _title(h) -> str:
    u, _ = _api()
    n = u.GetWindowTextLengthW(h)
    buf = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(h, buf, n + 1)
    return buf.value


def _class(h) -> str:
    u, _ = _api()
    buf = ctypes.create_unicode_buffer(256)
    u.GetClassNameW(h, buf, 256)
    return buf.value


def windows() -> list:
    """見えているトップレベルの窓 [(hwnd, 題, pid), …]。"""
    u, _ = _api()
    out = []
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(h, _l):
        if u.IsWindowVisible(h):
            t = _title(h)
            if t:
                pid = wintypes.DWORD()
                u.GetWindowThreadProcessId(h, ctypes.byref(pid))
                out.append((int(h), t, int(pid.value)))
        return True

    u.EnumWindows.argtypes = [PROC, wintypes.LPARAM]
    u.EnumWindows(PROC(each), 0)
    return out


def find_window(pattern: str = "", *, pid: int | None = None, timeout: float = 10.0) -> int:
    """題が pattern（正規表現）に当たるか、pid の窓が見えるまで待って hwnd を返す。"""
    rx = re.compile(pattern) if pattern else None
    end = time.monotonic() + timeout
    while True:
        for h, t, p in windows():
            if (rx is None or rx.search(t)) and (pid is None or p == pid):
                return h
        if time.monotonic() >= end:
            raise Stop("not_found", f"窓が見つかりません: {pattern or pid}")
        time.sleep(0.2)


def print_window(hwnd: int):
    """窓を PrintWindow で撮って PIL の絵にする。撮れなければ None。"""
    from PIL import Image

    u, g = _api()
    r = RECT()
    if not u.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    w, h = r.right - r.left, r.bottom - r.top
    if w <= 0 or h <= 0:
        return None
    wdc = u.GetWindowDC(hwnd)
    mdc = g.CreateCompatibleDC(wdc)
    bmp = g.CreateCompatibleBitmap(wdc, w, h)
    old = g.SelectObject(mdc, bmp)
    try:
        ok = u.PrintWindow(hwnd, mdc, PW_RENDERFULLCONTENT)
        g.SelectObject(mdc, old)
        bi = BITMAPINFOHEADER()
        bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.biWidth, bi.biHeight, bi.biPlanes, bi.biBitCount = w, -h, 1, 32
        buf = ctypes.create_string_buffer(w * h * 4)
        got = g.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    finally:
        g.DeleteObject(bmp)
        g.DeleteDC(mdc)
        u.ReleaseDC(hwnd, wdc)
    if not ok or got != h:
        return None
    return Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1)


def _send_input(items: list) -> int:
    """人と同じポインタ・鍵盤へ送る（席を借りる）。hand=seat かつ allow_seat=True の時だけ呼ばれる。"""
    u, _ = _api()
    arr = (INPUT * len(items))(*items)
    return u.SendInput(len(items), arr, ctypes.sizeof(INPUT))


def _set_cursor(x: int, y: int) -> None:
    """人と同じポインタを置く（席を借りる）。hand=seat の時だけ呼ばれる。"""
    u, _ = _api()
    u.SetCursorPos(int(x), int(y))


def _cursor() -> tuple:
    u, _ = _api()
    p = POINT()
    u.GetCursorPos(ctypes.byref(p))
    return (p.x, p.y)


class Desktop:
    name = "desktop"

    def __init__(self, *, window: str = "", hwnd: int | None = None, hand: str = "post",
                 allow_seat: bool = False, downloads: str | None = None, timeout: float = 10.0):
        self.u, self.g = _api()
        if hand not in ("post", "touch", "seat"):
            raise Stop("input", f"hand は post / touch / seat のどれかです: {hand!r}")
        if hand == "seat" and not allow_seat:
            raise Stop("blocked", "hand=seat は人と同じポインタを動かします。allow_seat=True を渡した時だけ使えます")
        self.hand = hand
        self.hwnd = int(hwnd) if hwnd else (find_window(window, timeout=timeout) if window else None)
        self.timeout = timeout
        self.downloads_dir = os.path.abspath(downloads or "her-majesty-downloads")
        self._watch = DirWatch(self.downloads_dir)
        self._origin_screen = (0, 0)
        self._focus = None
        self._pressed = False
        self._touch = None
        self._seat_home = None
        self.at = (0, 0)
        self._proc = None

    # 座標
    def _origin(self) -> tuple:
        if self.hwnd:
            r = RECT()
            self.u.GetWindowRect(self.hwnd, ctypes.byref(r))
            return (r.left, r.top)
        return self._origin_screen

    def _screen(self, x, y) -> tuple:
        ox, oy = self._origin()
        return (ox + int(x), oy + int(y))

    def _child_at(self, parent, cx, cy) -> tuple:
        cur, px, py = parent, int(cx), int(cy)
        for _ in range(16):
            ch = self.u.ChildWindowFromPointEx(cur, POINT(px, py), CWP_SKIPINVISIBLE | CWP_SKIPTRANSPARENT)
            if not ch or int(ch) == int(cur):
                break
            p = POINT(px, py)
            self.u.MapWindowPoints(cur, ch, ctypes.byref(p), 1)
            cur, px, py = ch, p.x, p.y
        return int(cur), px, py

    def target_at(self, x, y) -> tuple:
        """絵の点 → (送る窓, その窓の中の点)。窓が決まっていれば子を幾何で辿る（画面の外の窓でも当たる）。"""
        sx, sy = self._screen(x, y)
        if self.hwnd:
            p = POINT(sx, sy)
            self.u.ScreenToClient(self.hwnd, ctypes.byref(p))
            return self._child_at(self.hwnd, p.x, p.y)
        h = self.u.WindowFromPoint(POINT(sx, sy))
        if not h:
            raise Stop("not_found", "その点に窓がありません")
        p = POINT(sx, sy)
        self.u.ScreenToClient(h, ctypes.byref(p))
        return int(h), p.x, p.y

    # 時と目
    def sleep(self, sec: float) -> None:
        if sec > 0:
            time.sleep(sec)

    def settle(self) -> None:
        time.sleep(0.15)

    def shot(self):
        if self.hwnd:
            if not self.u.IsWindow(self.hwnd):
                raise Stop("not_found", "窓が閉じられました")
            img = print_window(self.hwnd)
            if img is None:
                raise Stop("environment", "窓を撮れませんでした（PrintWindow）")
            return img
        try:
            import mss
            from PIL import Image
        except ImportError as e:
            raise Stop("environment", "画面全体を撮るには mss が要ります（pip install her_majesty[desktop]）") from e
        with mss.mss() as m:
            mon = m.monitors[0]
            self._origin_screen = (mon["left"], mon["top"])
            raw = m.grab(mon)
            return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

    def open(self, step: dict) -> dict:
        app = step.get("app")
        if not app:
            raise Stop("input", "画面の open には app（起こすプログラム）が要ります")
        args = step.get("args") or []
        try:
            self._proc = subprocess.Popen([app, *args])
        except OSError as e:
            raise Stop("environment", f"起こせませんでした: {e}") from e
        self.hwnd = find_window(step.get("window", ""), pid=None if step.get("window") else self._proc.pid,
                                timeout=float(step.get("timeout", self.timeout)))
        return {"app": app, "hwnd": self.hwnd, "title": _title(self.hwnd)}

    # 人の手（遅いやり方）
    def _post(self, h, msg, wp, lp) -> None:
        if not self.u.PostMessageW(h, msg, wp, lp):
            raise Stop("blocked", f"窓へ送れませんでした（PostMessage・{ctypes.get_last_error()}）")

    def _touch_dev(self):
        if self._touch is None:
            try:
                import synthetic_touch as st
            except ImportError as e:
                raise Stop("environment", "hand=touch には fio-synthetic-touch が要ります（pip install her_majesty[touch]）") from e
            ok, why = st.使えるか()
            if not ok:
                raise Stop("environment", f"合成タッチが使えません: {why}")
            self._touch = st.合成タッチ(1)
        return self._touch

    def move(self, x, y) -> None:
        self.at = (int(x), int(y))
        if self.hand == "post":
            h, cx, cy = self.target_at(x, y)
            self._post(h, WM_MOUSEMOVE, MK_LBUTTON if self._pressed else 0, _lparam(cx, cy))
        elif self.hand == "touch":
            if self._pressed:
                self._touch_dev().触れる(0, *self._screen(x, y))
        else:
            if self._seat_home is None:
                self._seat_home = _cursor()
            _set_cursor(*self._screen(x, y))

    def down(self) -> None:
        x, y = self.at
        self._pressed = True
        if self.hand == "post":
            h, cx, cy = self.target_at(x, y)
            self._focus = h
            self._post(h, WM_LBUTTONDOWN, MK_LBUTTON, _lparam(cx, cy))
        elif self.hand == "touch":
            self._touch_dev().触れる(0, *self._screen(x, y))
            self._focus = self.target_at(x, y)[0]
        else:
            self._seat_mouse(0x0002)

    def up(self) -> None:
        x, y = self.at
        self._pressed = False
        if self.hand == "post":
            h, cx, cy = self.target_at(x, y)
            self._post(h, WM_LBUTTONUP, 0, _lparam(cx, cy))
        elif self.hand == "touch":
            self._touch_dev().離す(0)
        else:
            self._seat_mouse(0x0004)

    def _seat_mouse(self, flags: int, data: int = 0) -> None:
        i = INPUT(type=0)
        i.u.mi = MOUSEINPUT(0, 0, data & 0xFFFFFFFF, flags, 0, 0)
        _send_input([i])

    def _seat_key(self, vk: int = 0, ch: str = "") -> None:
        items = []
        for up in (0, 0x0002):
            i = INPUT(type=1)
            if ch:
                i.u.ki = KEYBDINPUT(0, ord(ch), 0x0004 | up, 0, 0)
            else:
                i.u.ki = KEYBDINPUT(vk, 0, up, 0, 0)
            items.append(i)
        _send_input(items)

    def _key_target(self):
        if self._focus:
            return self._focus
        if self.hwnd:
            return self.hwnd
        raise Stop("input", "打つ先の窓が決まっていません（先に押すか、window を渡してください）")

    def char(self, ch: str) -> None:
        if self.hand == "seat":
            for unit in _utf16(ch):
                self._seat_key(ch=unit)
            return
        h = self._key_target()
        for unit in _utf16(ch):
            self._post(h, WM_CHAR, ord(unit), 1)

    def key(self, name: str) -> None:
        vk = VK.get(name.replace(" ", "").lower())
        if vk is None and len(name) == 1:
            self.char(name)
            return
        if vk is None:
            raise Stop("input", f"知らない鍵です: {name}（{', '.join(sorted(VK))}）")
        if self.hand == "seat":
            self._seat_key(vk=vk)
            return
        h = self._key_target()
        scan = self.u.MapVirtualKeyW(vk, 0)
        self._post(h, WM_KEYDOWN, vk, 1 | (scan << 16))
        if vk in CHAR_OF:
            self._post(h, WM_CHAR, ord(CHAR_OF[vk]), 1 | (scan << 16))
        self._post(h, WM_KEYUP, vk, 1 | (scan << 16) | (1 << 30) | (1 << 31))

    def select_all(self) -> bool:
        """押した先が入力欄なら、中の字を全部選ぶ（打つ字で置き換えるため）。"""
        if self.hand == "seat":
            items = []
            for vk, up in ((0x11, 0), (0x41, 0), (0x41, 2), (0x11, 2)):
                i = INPUT(type=1)
                i.u.ki = KEYBDINPUT(vk, 0, up, 0, 0)
                items.append(i)
            _send_input(items)
            return True
        h = self._focus
        if h and "edit" in _class(h).lower():
            self._post(h, EM_SETSEL, 0, -1)
            return True
        return False

    def wheel(self, dy: int) -> None:
        x, y = self.at
        if self.hand == "seat":
            self._seat_mouse(0x0800, -int(dy))
            return
        h, _, _ = self.target_at(x, y)
        sx, sy = self._screen(x, y)
        delta = (-int(dy)) & 0xFFFF
        self._post(h, WM_MOUSEWHEEL, delta << 16, _lparam(sx, sy))

    # 速い手（UIA）
    def _uia_root(self):
        if not self.hwnd:
            raise Stop("input", "速いやり方の画面の面には window か hwnd が要ります（UIA で窓の中を引くため）")
        try:
            from pywinauto import Desktop as _UIA
        except ImportError as e:
            raise Stop("environment", "速いやり方の画面の面には pywinauto が要ります（pip install her_majesty[desktop]）") from e
        return _UIA(backend="uia").window(handle=self.hwnd).wrapper_object()

    def _uia_all(self) -> list:
        root = self._uia_root()
        return [root, *root.descendants()]

    @staticmethod
    def _value(el) -> str:
        for get in (lambda: el.get_value(), lambda: el.iface_value.CurrentValue):
            try:
                v = get()
                if v:
                    return str(v)
            except Exception:
                pass
        return ""

    def locate_uia(self, t: dict, *, action: str):
        want = norm(t.get("text") or t.get("name") or "")
        if not want:
            raise Stop("input", "UIA で引く的には text か name が要ります")
        prefer = _TYPE_KINDS if action == "type" else _CLICK_KINDS
        hits = []
        for el in self._uia_all():
            info = el.element_info
            ct = info.control_type or ""
            name = norm(info.name or "")
            val = norm(self._value(el)) if ct in _TYPE_KINDS else ""
            if want in (name, val):
                q = 0
            elif want in name or want in val:
                q = 1
            else:
                continue
            hits.append((0 if ct in prefer else 1, q, el))
        hits.sort(key=lambda h: (h[0], h[1]))
        nth = int(t.get("nth", 0))
        if len(hits) <= nth:
            raise Stop("not_found", f"窓の中に見つかりません: {t.get('text') or t.get('name')}")
        return hits[nth][2]

    def f_click(self, t: dict, *, double: bool = False) -> dict:
        if "xy" in t:
            self.at = tuple(int(v) for v in t["xy"])
            for _ in range(2 if double else 1):
                self.down()
                self.up()
            return {"by": "xy"}
        el = self.locate_uia(t, action="click")
        info = {"control": el.element_info.control_type, "name": el.element_info.name}
        for by, act in (("uia:invoke", lambda: el.invoke()), ("uia:toggle", lambda: el.toggle()),
                        ("uia:select", lambda: el.select())):
            try:
                act()
                return {"by": by, **info}
            except Exception:
                continue
        r = el.rectangle()
        ox, oy = self._origin()
        self.at = ((r.left + r.right) // 2 - ox, (r.top + r.bottom) // 2 - oy)
        self.down()
        self.up()
        return {"by": "post:center", **info}

    def f_type(self, t, text: str) -> dict:
        if not t:
            for ch in text:
                self.char(ch)
            return {"by": "focus", "readback": None}
        el = self.locate_uia(t, action="type")
        try:
            if hasattr(el, "set_edit_text"):
                el.set_edit_text(text)
            else:
                el.iface_value.SetValue(text)
        except Exception as e:
            raise Stop("blocked", f"書けませんでした: {e}") from e
        return {"by": "uia:value", "control": el.element_info.control_type, "readback": self._value(el)}

    def f_scroll(self, dy: int) -> None:
        if self.at == (0, 0) and self.hwnd:
            img = self.shot()
            self.at = (img.size[0] // 2, img.size[1] // 2)
        self.wheel(dy)

    def text(self) -> str:
        if not self.hwnd:
            return ""
        parts = []
        for el in self._uia_all():
            info = el.element_info
            if info.name:
                parts.append(info.name)
            if (info.control_type or "") in _TYPE_KINDS:
                v = self._value(el)
                if v:
                    parts.append(v)
        return "\n".join(parts)

    # ダウンロード（窓のアプリが置いたファイルを、置き場で待つ）
    def downloads_mark(self):
        return self._watch.mark()

    def download_wait(self, mark, timeout: float) -> dict:
        return self._watch.wait(mark, timeout, self.sleep)

    def close(self) -> None:
        if self._pressed:
            try:
                self.up()
            except Exception:
                pass
        if self._touch is not None:
            try:
                self._touch.壊す()
            except Exception:
                pass
        if self._seat_home is not None:
            _set_cursor(*self._seat_home)


def _utf16(ch: str) -> list:
    """一字を UTF-16 の単位へ（サロゲートの字は二つ送る）。"""
    b = ch.encode("utf-16-le")
    return [chr(int.from_bytes(b[i:i + 2], "little")) for i in range(0, len(b), 2)]
