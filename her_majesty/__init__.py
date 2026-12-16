# -*- coding: utf-8 -*-
"""Her Majesty（身代わり）— 寝込んだ人の代わりに、ブラウザと PC の画面とダウンロードをこなす一つの道具。

二つのやり方が、真逆の道から同じ結果を目指す:

- mode="slow" … 見て、探して、人の速さで手を動かす。画面の絵を撮り、字を読み（OCR）、
                手を曲線で運び、一字ずつ打ち、前後の絵を比べて効いたかを測る。
- mode="fast" … 一ターンで台本を流して、結果をまとめて返す。DOM・UIA・HTTP を直に叩く。
- mode="both" … 同じ台本を両方で走らせ、結果（状態・届いたファイルの指紋・確かめ）が同じかを比べる。

    from her_majesty import her_majesty
    report = her_majesty({"start": "https://example.com", "steps": [...]}, mode="slow")
"""
from __future__ import annotations

__version__ = "0.1.0"

from .result import Report, StepResult, Stop  # noqa: E402
from .run import her_majesty, run_task, same_result  # noqa: E402

__all__ = ["her_majesty", "run_task", "same_result", "Report", "StepResult", "Stop", "__version__"]
