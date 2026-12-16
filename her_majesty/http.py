# -*- coding: utf-8 -*-
"""HTTP の面 — 画面を使わずに直に取る。url を渡したダウンロードは、どちらのやり方でもここを通る。

- 途中で切れたら .part から続きを Range で取る（resume=True）。
- sha256 を渡すと、届いた物の指紋を照らし、合わなければ mismatch で止める（ファイルは残す）。
- 名前は Content-Disposition か URL の末尾から決め、パスの区切りと使えない字を外す。
- via で取り方を選べる: urllib（既定・依存なし）／curl・wget（機体のコマンドで取る。Windows に wget が無ければ
  WSL の wget）／curl_cffi（ブラウザの TLS の顔で取る）／scrapling（壁に当たる頁を読む・fetch だけ）／
  media（yt-dlp で動画や音の頁から本体を落とす）。
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from .result import Stop

UA = "her-majesty/0.1 (+https://github.com/su-mi-ka/her-majesty)"
_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
UA_SHORT = "her-majesty/0.1"
VIAS = ("urllib", "curl", "wget", "curl_cffi", "scrapling", "media")


def safe_name(name: str) -> str:
    name = _BAD.sub("_", (name or "").strip()).strip(" .")
    return name[:180] or "download"


def unique(path: str) -> str:
    if not os.path.exists(path):
        return path
    root, ext = os.path.splitext(path)
    for i in range(2, 10000):
        p = f"{root} ({i}){ext}"
        if not os.path.exists(p):
            return p
    raise Stop("internal", f"同じ名前が多すぎます: {path}")


def file_record(path: str, **extra) -> dict:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return {"path": os.path.abspath(path), "name": os.path.basename(path),
            "size": os.path.getsize(path), "sha256": h.hexdigest(), **extra}


def _name_from(url: str, headers) -> str:
    cd = headers.get("Content-Disposition") or ""
    m = re.search(r"filename\*\s*=\s*UTF-8''([^;]+)", cd, re.I)
    if m:
        return safe_name(urllib.parse.unquote(m.group(1)))
    m = re.search(r'filename\s*=\s*"?([^";]+)"?', cd, re.I)
    if m:
        return safe_name(m.group(1))
    return safe_name(urllib.parse.unquote(os.path.basename(urllib.parse.urlparse(url).path)))


def _kind_of(code: int) -> str:
    return "not_found" if code == 404 else "blocked"


def _check_sha(rec: dict, sha256: str | None) -> dict:
    if sha256 and rec["sha256"].lower() != sha256.lower():
        raise Stop("mismatch", f"指紋が合いません: {rec['sha256']} ≠ {sha256}", download=rec)
    return rec


def download(url: str, dest: str, *, name: str | None = None, sha256: str | None = None,
             resume: bool = True, timeout: float = 30.0, headers: dict | None = None,
             via: str = "urllib") -> dict:
    """url を dest へ落として記録 {path, name, size, sha256, url, resumed_from} を返す。"""
    if via == "media":
        return _check_sha(media(url, dest), sha256)
    if via == "curl_cffi":
        return _check_sha(_download_curl(url, dest, name=name, timeout=timeout), sha256)
    if via in ("curl", "wget"):
        return _check_sha(_download_cli(url, dest, name=name, timeout=timeout, tool=via, resume=resume), sha256)
    if via != "urllib":
        raise Stop("input", f"download の via は urllib / curl / wget / curl_cffi / media です: {via!r}")
    os.makedirs(dest, exist_ok=True)
    guess = safe_name(name or urllib.parse.unquote(os.path.basename(urllib.parse.urlparse(url).path)))
    part = os.path.join(dest, guess + ".part")
    have = os.path.getsize(part) if (resume and os.path.exists(part)) else 0
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    if have:
        req.add_header("Range", f"bytes={have}-")
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code == 416 and have:
            resp = None
        else:
            raise Stop(_kind_of(e.code), f"HTTP {e.code}: {url}", status=e.code) from e
    except (urllib.error.URLError, OSError) as e:
        raise Stop("timeout" if "timed out" in str(e) else "environment", f"繋がりません: {e}") from e
    real = name
    if resp is not None:
        with resp:
            if have and resp.status != 206:
                have = 0
            with open(part, "ab" if have else "wb") as f:
                shutil.copyfileobj(resp, f, 1 << 16)
            real = real or _name_from(url, resp.headers)
    final = unique(os.path.join(dest, safe_name(real or guess)))
    os.replace(part, final)
    return _check_sha(file_record(final, url=url, resumed_from=have), sha256)


def _wsl_path(path: str) -> str:
    p = os.path.abspath(path).replace("\\", "/")
    if len(p) > 1 and p[1] == ":":
        return f"/mnt/{p[0].lower()}{p[2:]}"
    return p


def _cli(tool: str, args: list) -> list:
    """curl・wget の argv。Windows に wget が無ければ WSL の wget（道は /mnt/… に直す）。"""
    exe = shutil.which(tool)
    if exe:
        return [exe, *args]
    if tool == "wget" and sys.platform == "win32" and shutil.which("wsl.exe"):
        return ["wsl.exe", "--", "wget", *[(_wsl_path(a[5:]) if a.startswith("PATH:") else a) for a in args]]
    raise Stop("environment", f"{tool} が見つかりません（Windows では WSL の wget も探します）")


def _cli_run(tool: str, argv: list, timeout: float):
    argv = [a[5:] if a.startswith("PATH:") else a for a in argv]
    try:
        p = subprocess.run(argv, capture_output=True, timeout=timeout + 30)
    except subprocess.TimeoutExpired as e:
        raise Stop("timeout", f"{tool} が {timeout} 秒で終わりませんでした") from e
    if p.returncode != 0:
        err = (p.stderr or b"").decode("utf-8", "replace").strip()[-300:]
        m = re.search(r"\b(404|401|403|429|5\d\d)\b", err)
        kind = "not_found" if (m and m.group(1) == "404") else ("blocked" if m else "environment")
        raise Stop(kind, f"{tool} が通りませんでした（終了 {p.returncode}）: {err}")
    return p


def _download_cli(url: str, dest: str, *, name: str | None, timeout: float, tool: str, resume: bool) -> dict:
    os.makedirs(dest, exist_ok=True)
    guess = safe_name(name or urllib.parse.unquote(os.path.basename(urllib.parse.urlparse(url).path)))
    part = os.path.join(dest, guess + ".part")
    have = os.path.getsize(part) if (resume and os.path.exists(part)) else 0
    t = str(int(timeout))
    if tool == "curl":
        args = ["-L", "--fail", "-sS", "--max-time", t, "-A", UA_SHORT, "-o", "PATH:" + part]
        if have:
            args += ["-C", "-"]
    else:
        args = ["-nv", "-T", t, "-U", UA_SHORT, "-O", "PATH:" + part] + (["-c"] if have else [])
    _cli_run(tool, _cli(tool, args + [url]), timeout)
    final = unique(os.path.join(dest, guess))
    os.replace(part, final)
    return file_record(final, url=url, resumed_from=have, via=tool)


def _download_curl(url: str, dest: str, *, name: str | None, timeout: float) -> dict:
    try:
        from curl_cffi import requests as creq
    except ImportError as e:
        raise Stop("environment", "via=curl_cffi には curl_cffi が要ります（pip install her_majesty[net]）") from e
    r = creq.get(url, impersonate="chrome", timeout=timeout)
    if r.status_code >= 400:
        raise Stop(_kind_of(r.status_code), f"HTTP {r.status_code}: {url}", status=r.status_code)
    os.makedirs(dest, exist_ok=True)
    final = unique(os.path.join(dest, name and safe_name(name) or _name_from(url, r.headers)))
    with open(final, "wb") as f:
        f.write(r.content)
    return file_record(final, url=url, resumed_from=0, via="curl_cffi")


def media(url: str, dest: str) -> dict:
    """動画や音の頁から、本体を yt-dlp で落とす（頁の作り手の規約が許す物だけに使う）。"""
    try:
        import yt_dlp
    except ImportError as e:
        raise Stop("environment", "via=media には yt-dlp が要ります（pip install her_majesty[net]）") from e
    os.makedirs(dest, exist_ok=True)
    opts = {"outtmpl": os.path.join(dest, "%(title).120B [%(id)s].%(ext)s"), "quiet": True,
            "noprogress": True, "no_warnings": True}
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=True)
            got = [d.get("filepath") for d in (info.get("requested_downloads") or []) if d.get("filepath")]
            path = got[0] if got else y.prepare_filename(info)
    except Exception as e:
        raise Stop("blocked", f"yt-dlp で落とせませんでした: {e}") from e
    if not os.path.exists(path):
        raise Stop("not_found", f"落としたはずのファイルが見当たりません: {path}")
    return file_record(path, url=url, resumed_from=0, via="media", title=info.get("title", ""))


def fetch(url: str, *, timeout: float = 30.0, via: str = "urllib") -> tuple:
    """url の本文を (字, 状態の番号) で返す。"""
    if via == "curl_cffi":
        try:
            from curl_cffi import requests as creq
        except ImportError as e:
            raise Stop("environment", "via=curl_cffi には curl_cffi が要ります") from e
        r = creq.get(url, impersonate="chrome", timeout=timeout)
        if r.status_code >= 400:
            raise Stop(_kind_of(r.status_code), f"HTTP {r.status_code}: {url}", status=r.status_code)
        return r.text, r.status_code
    if via in ("curl", "wget"):
        args = ["-L", "--fail", "-sS", "-A", UA_SHORT, "--max-time", str(int(timeout)), url] if via == "curl" \
            else ["-q", "-U", UA_SHORT, "-T", str(int(timeout)), "-O", "-", url]
        p = _cli_run(via, _cli(via, args), timeout)
        return p.stdout.decode("utf-8", "replace"), 200
    if via == "scrapling":
        try:
            from scrapling.fetchers import Fetcher
        except ImportError as e:
            raise Stop("environment", "via=scrapling には scrapling が要ります") from e
        page = Fetcher.get(url, impersonate="chrome", stealthy_headers=True)
        status = int(getattr(page, "status", 0) or 0)
        if status >= 400:
            raise Stop(_kind_of(status), f"HTTP {status}: {url}", status=status)
        return str(getattr(page, "html_content", "") or ""), status
    if via != "urllib":
        raise Stop("input", f"fetch の via は urllib / curl / wget / curl_cffi / scrapling です: {via!r}")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            cs = resp.headers.get_content_charset() or "utf-8"
            return raw.decode(cs, "replace"), resp.status
    except urllib.error.HTTPError as e:
        raise Stop(_kind_of(e.code), f"HTTP {e.code}: {url}", status=e.code) from e
    except (urllib.error.URLError, OSError) as e:
        raise Stop("timeout" if "timed out" in str(e) else "environment", f"繋がりません: {e}") from e


_POST = re.compile(r"^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([^/?#]+)/status/(\d+)", re.I)


def is_post(url: str) -> bool:
    return bool(_POST.match(url or ""))


def post(url: str, *, timeout: float = 30.0) -> dict:
    """X（Twitter）のポストを、ログインの要らない fxtwitter の口で読む: 本文・書き手・日時・絵と動画の道。"""
    import json

    m = _POST.match(url or "")
    if not m:
        raise Stop("input", f"X のポストの道ではありません: {url}")
    raw, _ = fetch(f"https://api.fxtwitter.com/{m.group(1)}/status/{m.group(2)}", timeout=timeout)
    try:
        tw = (json.loads(raw) or {}).get("tweet") or {}
    except ValueError as e:
        raise Stop("blocked", "ポストの返事が JSON ではありません") from e
    if not tw:
        raise Stop("not_found", f"ポストが読めません（消えたか鍵が掛かっている）: {url}")
    media = [{"type": x.get("type"), "url": x.get("url")} for x in ((tw.get("media") or {}).get("all") or [])]
    q = tw.get("quote") or {}
    out = {"kind": "post", "url": url, "author": (tw.get("author") or {}).get("screen_name", ""),
           "name": (tw.get("author") or {}).get("name", ""), "created_at": tw.get("created_at", ""),
           "text": tw.get("text", ""), "media": media}
    if q:
        out["quote"] = {"author": (q.get("author") or {}).get("screen_name", ""), "text": q.get("text", ""),
                        "url": q.get("url", "")}
    return out


def read_url(url: str, *, via: str = "urllib", timeout: float = 30.0) -> dict:
    """url を読む。X のポストなら本文と添付の道、それ以外の頁なら本文（trafilatura が在れば本文だけ）。"""
    if is_post(url):
        return post(url, timeout=timeout)
    html, status = fetch(url, timeout=timeout, via=via)
    return {"kind": "page", "url": url, "status": status,
            "text": (main_text(html, url) or _visible_text(html))[:20000]}


def main_text(html: str, url: str = "") -> str:
    """頁の本文だけを取り出す（trafilatura が在れば）。取れなければ空。"""
    try:
        import trafilatura
    except ImportError:
        return ""
    try:
        return trafilatura.extract(html, url=url or None) or ""
    except Exception:
        return ""


def _visible_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    import html as _h

    return re.sub(r"[ \t\r\f\v]+", " ", _h.unescape(text)).strip()


class DirWatch:
    """フォルダに新しく増えて、書き終わった（大きさが止まった）ファイルを待つ。"""

    PARTIAL = (".part", ".crdownload", ".tmp", ".download", ".partial")

    def __init__(self, folder: str):
        self.folder = folder

    def mark(self) -> set:
        os.makedirs(self.folder, exist_ok=True)
        return set(os.listdir(self.folder))

    def wait(self, since: set, timeout: float, sleep) -> dict:
        end = time.monotonic() + timeout
        last = {}
        while time.monotonic() < end:
            for n in sorted(set(os.listdir(self.folder)) - since):
                if n.endswith(self.PARTIAL):
                    continue
                p = os.path.join(self.folder, n)
                size = os.path.getsize(p)
                if last.get(n) == size and size > 0:
                    return file_record(p)
                last[n] = size
            sleep(0.25)
        raise Stop("timeout", f"{self.folder} に新しいファイルが届きませんでした")


class Http:
    """画面の無い面。open（取って読む）・download・read・expect・wait だけを持つ。"""

    name = "http"

    def __init__(self, *, downloads: str | None = None, timeout: float = 30.0, via: str = "urllib"):
        self.downloads_dir = os.path.abspath(downloads or "her-majesty-downloads")
        self.timeout = timeout
        self.via = via
        self._html = ""
        self.url = ""

    def sleep(self, sec: float) -> None:
        if sec > 0:
            time.sleep(sec)

    def settle(self) -> None:
        pass

    def shot(self):
        raise Stop("input", "http の面には絵がありません")

    def open(self, step: dict) -> dict:
        self._html, status = fetch(step["url"], timeout=self.timeout, via=step.get("via", self.via))
        self.url = step["url"]
        return {"url": self.url, "status": status, "chars": len(self._html)}

    def html(self) -> str:
        return self._html

    def text(self) -> str:
        return _visible_text(self._html)

    def close(self) -> None:
        pass
