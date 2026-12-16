# -*- coding: utf-8 -*-
"""壊した写し — 本体の一か所をわざと壊して、柵が赤くなるかを測る。赤くならなければ、その柵は見張っていない。

    python tools/mutate.py --list
    python tools/mutate.py NAME     # 壊した写しで柵を回す。赤くなれば（捕まえた）終了 0、緑のままなら 1、壊せなければ 2
    python tools/mutate.py --svar   # 全部を並べて回す svar の記術を出す（check.svar が svar() で展開して走らせる）

元の木には触らない。写しは一時フォルダに作って、終わったら消す。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PURE = ["tests/test_pure.py", "tests/test_runner_fake.py"]

# 名前: (壊すファイル, 元, 壊した形, 回す柵, 握る資源)
M = {
    "meter_always_changed": ("her_majesty/meter.py",
                             'return "changed" if (mean >= mean_min or peak >= peak_min) else "unchanged"',
                             'return "changed"', PURE, ""),
    "path_straight": ("her_majesty/human.py", "bend = rng.uniform(-0.22, 0.22) * d", "bend = 0.0", PURE, ""),
    "speed_constant": ("her_majesty/human.py", "s = _ease(i / n)", "s = i / n", PURE, ""),
    "keys_ignore_pace": ("her_majesty/human.py", "out.append((ch, dt * pace.scale))", "out.append((ch, dt))", PURE, ""),
    "find_ignores_target": ("her_majesty/see.py", "k = n.find(t)", "k = 0", PURE, ""),
    "report_hides_err": ("her_majesty/result.py", 'if "err" in hard:\n            return "err"',
                         'if False:\n            return "err"', PURE, ""),
    "drive_never_stops": ("her_majesty/run.py", 'if r.state == "err" and not r.optional:\n            stopped = True',
                          'if False:\n            stopped = True', PURE, ""),
    "same_result_always": ("her_majesty/run.py", "same = a.state == b.state and da == db and ea == eb",
                           "same = True", PURE, ""),
    "sent_counts_as_done": ("her_majesty/modes.py", 'if before is None:\n            r.state = "unknown"',
                            'if before is None:\n            r.state = "ok"', PURE, ""),
    "expect_always_met": ("her_majesty/modes.py", "if hit != absent:", "if True:", PURE, ""),
    "slow_blind_click": ("her_majesty/modes.py", 'return find(words, t["text"], nth=int(t.get("nth", 0)))',
                         'return {"x": 0, "y": 0, "w": 24, "by": "ocr"}', PURE, ""),
    "slow_teleports": ("her_majesty/modes.py",
                       "for px, py, dt in human.path(x0, y0, x, y, width=width, rng=self.rng, pace=self.pace):",
                       "for px, py, dt in [(x, y, 0.0)]:", PURE, ""),
    "decider_every_turn": ("her_majesty/modes.py", 'and meter.judge(last, img) == "unchanged"):', "and False):", PURE, ""),
    "sha_unchecked": ("her_majesty/http.py", 'if sha256 and rec["sha256"].lower() != sha256.lower():', "if False:",
                      ["tests/test_http.py"], ""),
    "resume_ignored": ("her_majesty/http.py",
                       "else 0\n    req = urllib.request.Request(", "and False else 0\n    req = urllib.request.Request(",
                       ["tests/test_http.py"], ""),
    "curl_resume_ignored": ("her_majesty/http.py", 'if have:\n            args += ["-C", "-"]',
                            'if False:\n            args += ["-C", "-"]', ["tests/test_http.py"], ""),
    "post_not_detected": ("her_majesty/http.py", "    if is_post(url):\n        return post(url, timeout=timeout)\n",
                          "", ["tests/test_http.py"], ""),
    "mcp_no_tools": ("her_majesty/mcp.py", 'result = {"tools": [TOOL]}', 'result = {"tools": []}',
                     ["tests/test_cli_mcp.py"], ""),
    "seat_without_permission": ("her_majesty/desktop.py", 'if hand == "seat" and not allow_seat:', "if False:",
                                ["tests/test_desktop.py", "-k", "seat"], ""),
    "post_to_top_window": ("her_majesty/desktop.py", "return self._child_at(self.hwnd, p.x, p.y)",
                           "return int(self.hwnd), p.x, p.y", ["tests/test_desktop.py", "-k", "slow"], "win"),
    "edit_not_cleared": ("her_majesty/desktop.py", 'if h and "edit" in _class(h).lower():', "if False:",
                         ["tests/test_desktop.py", "-k", "slow"], "win"),
    "browser_skips_downloads": ("her_majesty/browser.py",
                                'self.page.on("download", lambda d: self._downloads.append(d))',
                                'self.page.on("download", lambda d: None)',
                                ["tests/test_browser.py", "-k", "fast"], "browser"),
    "slow_never_scrolls": ("her_majesty/modes.py", 'if look >= 1 and t.get("scroll", True):', "if False:",
                           ["tests/test_browser.py", "-k", "slow"], "browser"),
}


def run(name: str) -> int:
    f, old, new, tests, _ = M[name]
    with open(os.path.join(ROOT, f), encoding="utf-8") as fh:
        src = fh.read()
    n = src.count(old)
    if n != 1:
        print(json.dumps({"name": name, "caught": None, "why": f"壊す所が {n} か所"}, ensure_ascii=False))
        return 2
    with tempfile.TemporaryDirectory(prefix="her-majesty-mut-") as tmp:
        for d in ("her_majesty", "tests"):
            shutil.copytree(os.path.join(ROOT, d), os.path.join(tmp, d), ignore=shutil.ignore_patterns("__pycache__"))
        with open(os.path.join(tmp, f), "w", encoding="utf-8", newline="") as fh:
            fh.write(src.replace(old, new))
        p = subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *tests],
                           cwd=tmp, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, timeout=900)
    tail = [line for line in (p.stdout or "").splitlines() if line.strip()][-1:]
    caught = p.returncode == 1
    print(json.dumps({"name": name, "caught": caught, "rc": p.returncode, "tail": tail}, ensure_ascii=False))
    return 0 if caught else (2 if p.returncode not in (0, 1) else 1)


def svar_script() -> str:
    root = ROOT.replace("\\", "/")
    lines = ["As フィオ, plz."]
    for i, (name, (_, _, _, _, hold)) in enumerate(M.items()):
        head = f"@hold({hold or f'lane{i % 6}'}) "
        lines.append(f'{head}m{i:02d} = sh("cd {root} && \\"${{HER_MAJESTY_PY:-python}}\\" -X utf8 tools/mutate.py {name}")')
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "--list"
    if arg == "--list":
        print("\n".join(M))
    elif arg == "--svar":
        sys.stdout.write(svar_script())
    elif arg in M:
        sys.exit(run(arg))
    else:
        print(f"知らない壊し方です: {arg}", file=sys.stderr)
        sys.exit(2)
