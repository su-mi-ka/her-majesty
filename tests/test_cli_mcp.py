# -*- coding: utf-8 -*-
"""コマンドの口と MCP の口。どちらも同じ一つの道具 her_majesty に着く。"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
from tests.pages import HELLO_SHA


def _env():
    return {**os.environ, "PYTHONPATH": ROOT, "PYTHONIOENCODING": "utf-8"}


def test_cli_runs_a_task_and_exits_by_state(server, tmp_path):
    task = json.dumps({"steps": [f"download {server}/files/hello.txt"]})
    p = subprocess.run([sys.executable, "-m", "her_majesty", task, "--downloads", str(tmp_path)],
                       capture_output=True, text=True, encoding="utf-8", env=_env(), timeout=120)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)
    assert out["state"] == "ok" and out["downloads"][0]["sha256"] == HELLO_SHA
    bad = subprocess.run([sys.executable, "-m", "her_majesty", '{"steps":[{"do":"fly"}]}'],
                         capture_output=True, text=True, encoding="utf-8", env=_env(), timeout=120)
    assert bad.returncode == 1 and json.loads(bad.stdout)["steps"][0]["kind"] == "input"


def test_mcp_lists_one_tool_and_calls_it(server, tmp_path):
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "her_majesty", "arguments": {
            "task": {"steps": [f"download {server}/files/hello.txt"]}, "mode": "fast",
            "options": {"downloads": str(tmp_path)}}}},
    ]
    p = subprocess.run([sys.executable, "-m", "her_majesty.mcp"], input="\n".join(json.dumps(m) for m in msgs) + "\n",
                       capture_output=True, text=True, encoding="utf-8", env=_env(), timeout=120)
    replies = [json.loads(line) for line in p.stdout.splitlines() if line.strip()]
    assert [r["id"] for r in replies] == [1, 2, 3], p.stderr
    tools = replies[1]["result"]["tools"]
    assert [t["name"] for t in tools] == ["her_majesty"]
    assert tools[0]["inputSchema"]["properties"]["mode"]["enum"] == ["fast", "slow", "both"]
    res = json.loads(replies[2]["result"]["content"][0]["text"])
    assert res["state"] == "ok" and res["downloads"][0]["sha256"] == HELLO_SHA
    assert replies[2]["result"]["isError"] is False
