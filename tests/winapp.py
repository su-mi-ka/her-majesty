# -*- coding: utf-8 -*-
"""柵のための小さな Windows の窓（ctypes だけ）。STATIC・EDIT・BUTTON・STATIC が一つずつ。

「送信する」が押されたら、下の STATIC に「受け付けました：<EDIT の字>」を書く。
起きたら窓の番号を一行で標準出力へ出す。人の前に出ないように、画面の外（既定 -24000, -24000）に、
活性にならない道具窓（タスクバーに出ない）として置く。
    python tests/winapp.py [x] [y]
"""
import ctypes
import sys
from ctypes import wintypes

u = ctypes.WinDLL("user32", use_last_error=True)
g = ctypes.WinDLL("gdi32")
k = ctypes.WinDLL("kernel32")
try:
    u.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    pass

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
u.DefWindowProcW.restype = LRESULT
u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, ctypes.c_void_p,
                              wintypes.HINSTANCE, ctypes.c_void_p]
u.CreateWindowExW.restype = wintypes.HWND
u.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
u.RegisterClassW.restype = wintypes.ATOM
u.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
u.SendMessageW.restype = LRESULT
u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
u.SetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
u.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
u.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
u.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
u.PostQuitMessage.argtypes = [ctypes.c_int]
u.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
u.LoadCursorW.restype = wintypes.HANDLE
g.CreateFontW.argtypes = [ctypes.c_int] * 5 + [wintypes.DWORD] * 8 + [wintypes.LPCWSTR]
g.CreateFontW.restype = wintypes.HFONT
g.GetStockObject.argtypes = [ctypes.c_int]
g.GetStockObject.restype = wintypes.HGDIOBJ
k.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
k.GetModuleHandleW.restype = wintypes.HMODULE

WM_COMMAND, WM_DESTROY, WM_SETFONT = 0x0111, 0x0002, 0x0030
WS_OVERLAPPEDWINDOW, WS_VISIBLE, WS_CHILD, WS_BORDER, WS_TABSTOP = 0x00CF0000, 0x10000000, 0x40000000, 0x00800000, 0x00010000
ES_AUTOHSCROLL, BS_PUSHBUTTON = 0x0080, 0
WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80, 0x08000000
SW_SHOWNOACTIVATE = 4
ID_EDIT, ID_BUTTON, ID_MSG = 101, 102, 103
state = {}


def proc(h, m, w, l):
    if m == WM_COMMAND and (w & 0xFFFF) == ID_BUTTON and ((w >> 16) & 0xFFFF) == 0:
        buf = ctypes.create_unicode_buffer(256)
        u.GetWindowTextW(state["edit"], buf, 256)
        u.SetWindowTextW(state["msg"], "受け付けました：" + buf.value)
        return 0
    if m == WM_DESTROY:
        u.PostQuitMessage(0)
        return 0
    return u.DefWindowProcW(h, m, w, l)


def main():
    x = int(sys.argv[1]) if len(sys.argv) > 1 else -24000
    y = int(sys.argv[2]) if len(sys.argv) > 2 else -24000
    hinst = k.GetModuleHandleW(None)
    wp = WNDPROC(proc)
    state["wp"] = wp
    wc = WNDCLASSW()
    wc.lpfnWndProc = wp
    wc.hInstance = hinst
    wc.lpszClassName = "MigawariTest"
    wc.hbrBackground = g.GetStockObject(0)
    wc.hCursor = u.LoadCursorW(None, ctypes.c_void_p(32512))
    u.RegisterClassW(ctypes.byref(wc))
    top = u.CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, "MigawariTest", "身代わりのためし（窓）",
                            WS_OVERLAPPEDWINDOW, x, y, 560, 240, None, None, hinst, None)
    font = g.CreateFontW(-24, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, "Yu Gothic UI")

    def child(cls, text, style, cx, cy, cw, ch, cid):
        hw = u.CreateWindowExW(0, cls, text, WS_CHILD | WS_VISIBLE | style, cx, cy, cw, ch, top,
                               ctypes.c_void_p(cid), hinst, None)
        u.SendMessageW(hw, WM_SETFONT, font or 0, 1)
        return hw

    child("STATIC", "名前", 0, 20, 26, 70, 34, 100)
    state["edit"] = child("EDIT", "名前をここに", WS_BORDER | ES_AUTOHSCROLL | WS_TABSTOP, 100, 20, 260, 38, ID_EDIT)
    child("BUTTON", "送信する", BS_PUSHBUTTON | WS_TABSTOP, 380, 18, 140, 42, ID_BUTTON)
    state["msg"] = child("STATIC", "まだです", 0, 20, 100, 500, 40, ID_MSG)
    u.ShowWindow(top, SW_SHOWNOACTIVATE)
    print(int(top), flush=True)
    msg = wintypes.MSG()
    while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        u.TranslateMessage(ctypes.byref(msg))
        u.DispatchMessageW(ctypes.byref(msg))


if __name__ == "__main__":
    main()
