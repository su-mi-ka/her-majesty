# -*- coding: utf-8 -*-
"""柵のための小さなウェブの口（手元の 127.0.0.1・空いた港）。

/                 … 名前の欄・送信する・ファイルをダウンロード・ずっと下のボタン
/files/hello.txt  … Content-Disposition 付きのファイル（指紋は HELLO_SHA）
/big.bin          … Range に答える 1 MiB（続きから取る柵のため）
"""
import hashlib
import http.server
import threading

PAGE = """<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><title>身代わりのためし</title>
<style>
body{font-family:"Yu Gothic UI","Meiryo","Noto Sans CJK JP",sans-serif;font-size:22px;margin:36px;background:#fff;color:#111}
h1{font-size:26px} input{font-size:22px;padding:6px 10px;width:280px} button{font-size:22px;padding:8px 18px}
a{font-size:22px} p{margin:18px 0}
</style></head><body>
<h1>身代わりのためし</h1>
<p><input id="name" placeholder="名前をここに"> <button id="send">送信する</button></p>
<p id="msg">まだです</p>
<p><a id="dl" href="/files/hello.txt" download>ファイルをダウンロード</a></p>
<p style="margin-top:1400px">ずっと下 <button id="far">下の確認</button></p>
<p id="farmsg">まだ下</p>
<script>
document.getElementById('send').onclick = function(){
  document.getElementById('msg').textContent = '受け付けました：' + document.getElementById('name').value;
};
document.getElementById('far').onclick = function(){
  document.getElementById('farmsg').textContent = '下まで来ました';
};
</script></body></html>"""

HELLO = ("身代わりのためし\n" * 64).encode("utf-8")
HELLO_SHA = hashlib.sha256(HELLO).hexdigest()
BIG = bytes(range(256)) * 4096
BIG_SHA = hashlib.sha256(BIG).hexdigest()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif self.path == "/files/hello.txt":
            self._send(200, HELLO, "text/plain; charset=utf-8",
                       {"Content-Disposition": 'attachment; filename="hello.txt"'})
        elif self.path == "/big.bin":
            rng = self.headers.get("Range", "")
            if rng.startswith("bytes="):
                start = int(rng[6:].split("-")[0])
                self._send(206, BIG[start:], "application/octet-stream",
                           {"Content-Range": f"bytes {start}-{len(BIG) - 1}/{len(BIG)}"})
            else:
                self._send(200, BIG, "application/octet-stream")
        elif self.path == "/login":
            self._send(200, "<p>入りました</p>".encode("utf-8"), "text/html; charset=utf-8",
                       {"Set-Cookie": "who=fio; Max-Age=3600; Path=/"})
        elif self.path == "/me":
            ck = self.headers.get("Cookie", "")
            who = "fio" if "who=fio" in ck else "まだ"
            self._send(200, f"<p>あなたは {who}</p>".encode("utf-8"), "text/html; charset=utf-8")
        else:
            self._send(404, b"no", "text/plain")


def serve():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
