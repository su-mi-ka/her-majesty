# -*- coding: utf-8 -*-
"""HTTP の面: 落とす・指紋・続きから・無い頁・頁の本文・X のポストの読み（口は偽物に差し替える）。"""
import json
import shutil

import pytest

from her_majesty import http
from her_majesty.result import Stop
from her_majesty.run import her_majesty
from tests.pages import BIG, BIG_SHA, HELLO_SHA


def test_download_checks_the_fingerprint(server, tmp_path):
    rec = http.download(server + "/files/hello.txt", str(tmp_path), sha256=HELLO_SHA)
    assert rec["name"] == "hello.txt" and rec["sha256"] == HELLO_SHA
    with pytest.raises(Stop) as e:
        http.download(server + "/files/hello.txt", str(tmp_path), sha256="0" * 64)
    assert e.value.kind == "mismatch" and e.value.detail["download"]["sha256"] == HELLO_SHA


def test_download_resumes_from_part(server, tmp_path):
    n = len(BIG) // 2
    (tmp_path / "big.bin.part").write_bytes(b"X" * n)
    rec = http.download(server + "/big.bin", str(tmp_path))
    got = open(rec["path"], "rb").read()
    assert rec["resumed_from"] == n and got[:n] == b"X" * n and got[n:] == BIG[n:], "続きは手元の分の後ろへ足す"


@pytest.mark.skipif(shutil.which("curl") is None, reason="curl が無い")
def test_curl_downloads_resumes_and_names_404(server, tmp_path):
    rec = http.download(server + "/files/hello.txt", str(tmp_path), via="curl", sha256=HELLO_SHA)
    assert rec["via"] == "curl" and rec["sha256"] == HELLO_SHA
    n = len(BIG) // 3
    (tmp_path / "big.bin.part").write_bytes(b"X" * n)
    rec = http.download(server + "/big.bin", str(tmp_path), via="curl")
    got = open(rec["path"], "rb").read()
    assert rec["resumed_from"] == n and got[:n] == b"X" * n and got[n:] == BIG[n:], "続きは手元の分の後ろへ足す"
    with pytest.raises(Stop) as e:
        http.download(server + "/nothing", str(tmp_path), via="curl")
    assert e.value.kind == "not_found"


def test_missing_page_is_not_found(server, tmp_path):
    with pytest.raises(Stop) as e:
        http.download(server + "/nothing", str(tmp_path))
    assert e.value.kind == "not_found"


def test_read_page_and_tool_on_http_surface(server, tmp_path):
    res = her_majesty({"steps": [f"read {server}/", f"download {server}/files/hello.txt"]},
                   mode="fast", downloads=str(tmp_path))
    assert res["surface"] == "http" and res["state"] == "ok", res
    assert "受け付けました" not in res["steps"][0]["detail"]["text"]
    assert res["downloads"][0]["sha256"] == HELLO_SHA


def test_post_reads_text_and_media(monkeypatch):
    seen = {}

    def fake_fetch(url, **kw):
        seen["url"] = url
        return json.dumps({"tweet": {"text": "ゆるいポスト", "author": {"screen_name": "someone", "name": "誰か"},
                                     "created_at": "Wed Dec 17", "media": {"all": [{"type": "photo", "url": "https://p/1.jpg"}]}}}), 200

    monkeypatch.setattr(http, "fetch", fake_fetch)
    info = http.read_url("https://x.com/someone/status/123?s=20")
    assert seen["url"] == "https://api.fxtwitter.com/someone/status/123"
    assert info["kind"] == "post" and info["text"] == "ゆるいポスト" and info["media"][0]["type"] == "photo"
    assert not http.is_post("https://example.com/someone/status/1")
