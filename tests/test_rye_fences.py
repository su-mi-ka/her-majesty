# -*- coding: utf-8 -*-
"""rye-fences（壊れても赤くならない形を数える柵）をこの木に当てる。手元に rye-fences が無ければ飛ばす。"""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))



def test_tree_has_no_rye_shapes():
    src = os.environ.get("RYE_FENCES_SRC") or os.path.join(os.path.dirname(ROOT), "rye-fences")
    if not os.path.isdir(os.path.join(src, "rye_fences")):
        pytest.skip("rye-fences が手元に無い（RYE_FENCES_SRC で場所を渡せる）")
    p = subprocess.run([sys.executable, "-m", "rye_fences", ROOT], capture_output=True, text=True,
                       encoding="utf-8", env={**os.environ, "PYTHONPATH": src}, timeout=120)
    assert p.returncode == 0, p.stdout + p.stderr
