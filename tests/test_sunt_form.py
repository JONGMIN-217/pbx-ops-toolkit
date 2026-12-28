"""display alarms 조건 입력 화면과, 멈춘 명령 뒤의 복구 (2026-12-28 사내 CM 에서 난 문제)."""

import pytest

from pbx_ops.cm_sat.analyzer import analyze_text
from pbx_ops.collect import sunt
from pbx_ops.collect.config import parse_config
from pbx_ops.collect.runner import collect
from pbx_ops.collect.sunt import SuntSession
from pbx_ops.collect.transport import CollectError, FakeTransport, readable
from sunt_fake import CLEAR_BODY, ESC, FORM, PROMPT, FakeSunt, FakeSuntChannel


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(sunt, "RECOVER_WAIT", 0.2)
    monkeypatch.setattr(sunt, "PAGE_QUIET", 0.05)


def session(fake):
    s = SuntSession(FakeSuntChannel(fake), timeout=0.5, settle=0.01)
    s.login()
    return s


def test_form_is_submitted_once_with_f3():
    fake = FakeSunt()
    s = session(fake)
    res = s.run("display alarms")
    assert res.ok and fake.sent.count(FakeSunt.SUBMIT) == 1
    assert len(res.pages) == 1 and "options control" not in res.screen_text()
    assert "S000051" in res.screen_text() and analyze_text(res.screen_text())
    assert s.run("list station").ok


def test_next_command_runs_after_a_stuck_one():
    fake = FakeSunt()
    fake.submit_works = False
    s = session(fake)
    with pytest.raises(CollectError, match="조건 화면 제출 뒤") as e:
        s.run("display alarms")
    assert ESC not in str(e.value) and "x1b" not in str(e.value)
    assert fake.sent[-1] == FakeSunt.CANCEL and s.run("list station").ok


def test_commands_are_not_typed_into_a_stuck_screen(tmp_path):
    fake = FakeSunt()
    fake.submit_works = fake.cancel_works = False
    cfg = parse_config("[site]\nname = lab\nhost = h\nusername = u\ntimeout = 0.5\n"
                       "[sat]\ncommands =\n    display alarms\n    list station\n")
    res = collect(cfg, FakeTransport(FakeSuntChannel(fake)), tmp_path, log=lambda m: None)
    assert "list station\r" not in fake.sent
    assert [r.command for r in res.failed] == ["display alarms", "list station"]
    assert "빠져나오지 못해" in res.failed[1].error


def test_readable_and_submit_key():
    assert "Category: Trunk ( group/member ):" in readable(FORM)
    base = "[site]\nname = a\nhost = h\nusername = u\n[sat]\n{}commands =\n    list station\n"
    assert parse_config(base.format("")).submit_key == FakeSunt.SUBMIT
    assert parse_config(base.format("submit_key = esc[25~\n")).submit_key == ESC + "[25~"


class PagedDisplay(FakeSunt):
    """display capacity 가 'Page n of 3' 만 보여 주고 멈추는 장비. 두 번째부터는 쪽 번호 숫자만 다시 그린다."""

    page, frozen = 0, False

    def feed(self, data):
        if data == "display capacity\r":
            self.sent.append(data)
            self.page = 1
            return f"{CLEAR_BODY}{ESC}[1;65HPage   1 of   3{ESC}[5;1Hrow-1"
        if self.page and data == self.NEXT:
            self.sent.append(data)
            self.page += 0 if self.frozen else 1
            return f"{CLEAR_BODY}{ESC}[1;72H{self.page}{ESC}[5;1Hrow-{self.page}"
        if self.page and data == self.CANCEL:
            self.sent.append(data)
            self.page = 0
            return PROMPT + CLEAR_BODY
        return super().feed(data)


def test_display_pages_without_prompt_are_all_read():
    fake = PagedDisplay()
    s = session(fake)
    res = s.run("display capacity")
    assert res.ok and [p.split("row-")[1][0] for p in res.pages] == ["1", "2", "3"]
    assert fake.sent.count(FakeSunt.NEXT) == 2 and s.run("list station").ok


def test_page_that_does_not_advance_is_a_failure():
    fake = PagedDisplay()
    fake.frozen = True
    s = session(fake)
    with pytest.raises(CollectError, match="넘어가지 않음"):
        s.run("display capacity")
    assert s.run("list station").ok
