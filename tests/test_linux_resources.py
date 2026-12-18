"""리눅스 서버 자원 (top / free / df) — 가상 샘플."""

from pathlib import Path

from pbx_ops.linux import resources as res

SAMPLE = Path(__file__).resolve().parent.parent / "samples" / "linux" / "virtual" / "cti_resources.txt"


def _text():
    return SAMPLE.read_text(encoding="utf-8")


def test_split_and_parse():
    host, cmds = res.split_commands(_text())
    assert host == "cti01" and set(cmds) == {"top", "free", "df"}
    assert res.parse_top(cmds["top"]) == {"idle": 96.4, "busy": 3.6}
    mem = res.parse_free(cmds["free"])
    assert mem["total"] == "15Gi" and mem["used"] == "3.1Gi" and round(mem["ratio"], 2) == 0.2
    mounts = [d["mount"] for d in res.parse_df(cmds["df"])]
    assert mounts == ["/", "/boot", "/data", "/log"]  # tmpfs·devtmpfs 제외


def test_summary_ok():
    s = res.item_summary(_text())
    assert s.status == "OK" and s.item == "서버 자원 (cti01)"
    assert s.detail == "CPU 사용 3.6% (IDLE 96.4%), 메모리 3.1Gi/15Gi, 디스크 / 24%, /boot 30%, /data 59%, /log 42%"


def test_summary_check_on_high_usage():
    t = _text().replace(" 96.4 id", "  5.0 id").replace("200G  118G   83G  59% /data", "200G  186G   14G  93% /data")
    t = t.replace("Mem:            15Gi       3.1Gi       9.7Gi        21Mi       2.7Gi        12Gi",
                  "Mem:            15Gi        14Gi       0.5Gi        21Mi       0.5Gi       0.6Gi")
    s = res.item_summary(t)
    assert s.status == "확인필요" and s.issues == 3
    assert "CPU 사용 95%" in s.detail and "디스크 /data 93%" in s.detail and "메모리 사용 96%" in s.detail


def test_without_prompt_and_wrapped_df():
    t = ("Filesystem      Size  Used Avail Use% Mounted on\n"
         "/dev/mapper/very-long-volume-name\n"
         "                 50G   46G  4.0G  92% /\n")
    assert res.looks_like(t)
    s = res.item_summary(t)
    assert s.item == "서버 자원" and s.status == "확인필요" and "디스크 / 92%" in s.detail


def test_not_other_outputs():
    root = Path(__file__).resolve().parent.parent / "samples"
    for p in [root / "cm_sat/real/display_capacity.txt", root / "astra/real/astramprc.txt",
              root / "aura/real/aes_swversion_statapp.txt", root / "g450/real/show_system_mgc_faults.txt"]:
        assert not res.looks_like(p.read_text(encoding="utf-8")), p.name


def test_gui_model_row():
    from pbx_ops.gui.model import build_view

    view = build_view([str(SAMPLE)])
    assert [i.item for i in view.items] == ["서버 자원 (cti01)"]


def test_real_astra_sample():
    real = SAMPLE.parent.parent / "real" / "astra_top_free_df.txt"
    s = res.item_summary(real.read_text(encoding="utf-8"))
    assert s.status == "OK" and s.item == "서버 자원 (astra01)"
    assert s.detail == "CPU 사용 8.3% (IDLE 91.7%), 메모리 1.5Gi/3.6Gi, 디스크 / 9%, /boot 27%"
