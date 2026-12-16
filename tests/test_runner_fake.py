# -*- coding: utf-8 -*-
"""偽の画面で、二つのやり方の芯（止まり方・確かめ・人の手・決める者の輪）を測る。目も Chromium も使わない。"""
from PIL import Image, ImageDraw

from her_majesty.modes import Fast, Slow
from her_majesty.result import Report, Stop
from her_majesty.run import drive
from her_majesty.see import Word
from her_majesty.task import normalize


class FakeScreen:
    """字を持つ偽の画面。「送信する」が押されたら、下の字を「受け付けました：<打った字>」に替える。"""

    name = "fake"

    def __init__(self, tmp):
        self.words = [Word("送信する", (100, 100, 180, 130), 0.99), Word("まだです", (100, 200, 200, 230), 0.99)]
        self.at = (0, 0)
        self.clicks, self.moves = [], 0
        self.typed, self.slept = "", 0.0
        self.downloads_dir = str(tmp)

    def shot(self):
        img = Image.new("RGB", (400, 300), "white")
        d = ImageDraw.Draw(img)
        for w in self.words:
            d.rectangle(w.box, fill=(len(w.text) * 9 % 200, 40, 90))
        return img

    def sleep(self, s):
        self.slept += s

    def settle(self):
        pass

    def move(self, x, y):
        self.at = (x, y)
        self.moves += 1

    def down(self):
        pass

    def up(self):
        self._press(*self.at)

    def _press(self, x, y):
        self.clicks.append((x, y))
        x0, y0, x1, y1 = self.words[0].box
        if x0 <= x <= x1 and y0 <= y <= y1:
            self.words[1] = Word("受け付けました：" + self.typed, (100, 200, 330, 230), 0.99)

    def char(self, ch):
        self.typed += ch
        self._show_typed()

    def _show_typed(self):
        self.words = self.words[:2] + ([Word(self.typed, (100, 250, 300, 280), 0.99)] if self.typed else [])

    def key(self, k):
        pass

    def select_all(self):
        self.typed = ""
        self._show_typed()
        return True

    def wheel(self, dy):
        pass

    def f_click(self, t, double=False):
        for w in self.words:
            if t.get("text") and t["text"] in w.text:
                self._press(*w.center)
                return {"by": "fake"}
        raise Stop("not_found", f"無い: {t}")

    def f_type(self, t, text):
        self.typed = text
        return {"by": "fake", "readback": text}

    def text(self):
        return " ".join(w.text for w in self.words)

    def close(self):
        pass


class FakeEye:
    def __init__(self, screen):
        self.screen = screen

    def read(self, img):
        return list(self.screen.words)


def _steps(*raw):
    return [normalize(s, i) for i, s in enumerate(raw)]


def _slow(scr, **kw):
    return Slow(scr, pace=0.01, seed=1, eye=FakeEye(scr), timeout=0.2, **kw)


def test_slow_moves_like_a_hand_and_clicks_inside_the_seen_box(tmp_path):
    scr = FakeScreen(tmp_path)
    rep = Report("slow", "fake")
    drive(_slow(scr), _steps({"do": "click", "text": "送信する", "expect": "受け付けました"}), rep)
    assert rep.state == "ok", rep.to_json()
    x, y = scr.clicks[-1]
    assert 100 <= x <= 180 and 100 <= y <= 130
    assert scr.moves >= 6 and rep.steps[0].detail["path_points"] == scr.moves
    assert scr.slept > 0
    assert rep.steps[0].detail["expect"]["met"] is True


def test_slow_type_replaces_and_is_seen(tmp_path):
    scr = FakeScreen(tmp_path)
    scr.typed = "前の字"
    rep = Report("slow", "fake")
    drive(_slow(scr), _steps({"do": "type", "into": {"text": "まだです"}, "text": "ふたり"},
                             {"do": "click", "text": "送信する", "expect": "受け付けました：ふたり"}), rep)
    assert rep.state == "ok", rep.to_json()
    assert scr.typed == "ふたり"


def test_slow_refuses_targets_it_cannot_see(tmp_path):
    rep = Report("slow", "fake")
    drive(_slow(FakeScreen(tmp_path)), _steps({"do": "click", "css": "#send"}), rep)
    assert rep.steps[0].state == "err" and rep.steps[0].kind == "input"


def test_stop_after_err_and_optional_keeps_going(tmp_path):
    rep = Report("fast", "fake")
    drive(Fast(FakeScreen(tmp_path), timeout=0.2),
          _steps({"do": "click", "text": "無いボタン"}, {"do": "click", "text": "送信する"}), rep)
    assert [s.state for s in rep.steps] == ["err", "skipped"]
    assert rep.steps[0].kind == "not_found" and rep.state == "err"
    rep2 = Report("fast", "fake")
    drive(Fast(FakeScreen(tmp_path), timeout=0.2),
          _steps({"do": "click", "text": "無いボタン", "optional": True},
                 {"do": "click", "text": "送信する", "expect": "受け付けました"}), rep2)
    assert [s.state for s in rep2.steps] == ["err", "ok"] and rep2.state == "ok"


def test_unmet_expect_is_err_in_both_modes(tmp_path):
    for runner in (Fast(FakeScreen(tmp_path), timeout=0.2), _slow(FakeScreen(tmp_path))):
        rep = Report(runner.mode, "fake")
        drive(runner, _steps({"do": "click", "text": "送信する", "expect": "違う字"}), rep)
        assert rep.steps[0].state == "err" and rep.steps[0].kind == "not_found", runner.mode
        assert rep.steps[0].detail["expect"]["met"] is False


def test_fast_click_without_expect_is_only_sent(tmp_path):
    scr = FakeScreen(tmp_path)
    rep = Report("fast", "fake")
    drive(Fast(scr, timeout=0.2, use_meter=False), _steps({"do": "click", "text": "送信する"}), rep)
    assert rep.steps[0].sent is True and rep.steps[0].state == "unknown", "送った ≠ 効いた"


def test_goal_loop_asks_the_decider_and_skips_when_nothing_changed(tmp_path):
    scr = FakeScreen(tmp_path)
    turns = []

    def decider(obs):
        turns.append(obs["turn"])
        assert obs["words"] and obs["screenshot"]
        return {"do": "wait", "seconds": 0} if len(turns) < 3 else {"do": "done", "answer": "待ちました"}

    rep = Report("slow", "fake")
    _slow(scr).pursue("待つだけ", decider, rep, max_turns=12, shots_dir=str(tmp_path / "shots"))
    assert turns == [0, 4, 8], "前と同じ絵で待ちの後は、決める者に訊かずにもう少し待つ"
    assert rep.steps[-1].do == "done" and rep.state == "ok" and rep.answer == "待ちました"


def test_goal_loop_clicks_what_the_decider_says(tmp_path):
    scr = FakeScreen(tmp_path)
    plan = iter([{"do": "click", "text": "送信する"}, {"do": "done", "answer": "押しました"}])
    rep = Report("slow", "fake")
    _slow(scr).pursue("送信する", lambda obs: next(plan), rep, max_turns=5, shots_dir=str(tmp_path / "s"))
    assert [s.do for s in rep.steps] == ["click", "done"] and rep.state == "ok"
    assert scr.words[1].text.startswith("受け付けました")


def test_goal_loop_give_up_is_err(tmp_path):
    rep = Report("slow", "fake")
    _slow(FakeScreen(tmp_path)).pursue("無理", lambda obs: {"do": "give_up", "why": "パスワードの欄"}, rep,
                                      max_turns=3, shots_dir=str(tmp_path / "s"))
    assert rep.state == "err" and rep.steps[-1].kind == "blocked"
