"""
ตรวจสูตรใน variable_weights.py

คำตอบในไฟล์นี้เป็น **ข้อมูลสมมติสำหรับทดสอบสูตร** ไม่ใช่ความเห็นผู้เชี่ยวชาญ ห้ามนำผลไปอ้างเป็นสัดส่วนของโครงการ
"""
import pytest

import variable_weights as vw

# สร้างจากน้ำหนัก 4,2,2,1,1 (สอดคล้องกันทุกคู่) → 40/20/20/10/10
CONSISTENT = [("ก", "2"), ("ก", "2"), ("ก", "4"), ("ก", "4"), ("", "1"),
              ("ก", "2"), ("ก", "2"), ("ก", "2"), ("ก", "2"), ("", "1")]
# 1 > 2 > 3 > 1 ที่ระดับ 9 = ขัดกันเอง
CYCLE = [("ก", "9"), ("ข", "9"), ("", "1"), ("", "1"), ("ก", "9"),
         ("", "1"), ("", "1"), ("", "1"), ("", "1"), ("", "1")]
ALL_EQUAL = [("", "1")] * 10
BLANK = [("", "")] * 10


def shares(experts, no_data=()):
    out = vw.combine(experts, no_data)
    return None if out["shares"] is None else [round(out["shares"][v] * 100, 1) for v in vw.VARIABLES]


def test_consistent_answers_give_back_the_weights():
    r = vw.expert_weights(CONSISTENT)
    assert r["status"] == vw.PASS
    assert r["cr"] == pytest.approx(0, abs=1e-9)
    assert r["weights"] == pytest.approx([0.4, 0.2, 0.2, 0.1, 0.1])


def test_contradictory_answers_are_rejected_and_left_out():
    r = vw.expert_weights(CYCLE)
    assert r["status"] == vw.INCONSISTENT
    assert r["cr"] == pytest.approx(0.952, abs=0.001)
    assert shares({"1": CONSISTENT, "2": CYCLE}) == [40.0, 20.0, 20.0, 10.0, 10.0]


def test_several_experts_use_geometric_mean():
    assert shares({"1": CONSISTENT, "2": ALL_EQUAL}) == [29.3, 20.7, 20.7, 14.6, 14.6]


def test_variable_without_data_is_dropped_and_rest_renormalised():
    assert shares({"1": CONSISTENT, "2": ALL_EQUAL}, ("disease_history",)) == [34.3, 24.3, 24.3, 17.2, 0.0]


@pytest.mark.parametrize("answers, status", [
    (BLANK, vw.EMPTY),
    ([("ก", "3")] + BLANK[1:], vw.INCOMPLETE),
    ([("", "3")] + CONSISTENT[1:], vw.INCOMPLETE),       # ระดับ > 1 แต่ไม่บอกว่าฝั่งไหน
    ([("ก", "10")] + CONSISTENT[1:], vw.INCOMPLETE),
])
def test_unfinished_answers_give_no_numbers(answers, status):
    assert vw.expert_weights(answers)["status"] == status
    assert shares({"1": answers}) is None


def test_unknown_variable_name_is_an_error():
    with pytest.raises(ValueError):
        vw.combine({"1": CONSISTENT}, ("swab",))


def test_template_round_trip(tmp_path):
    path = str(tmp_path / "answers.csv")
    vw.write_template(path)
    assert vw.read_answers(path) == {"1": BLANK}
    assert vw.main(["weights", path]) == 1          # แบบเปล่า → ไม่มีตัวเลข
    with pytest.raises(FileExistsError):
        vw.write_template(path)                     # ไม่เขียนทับคำตอบเดิม


def test_field_status_reports_shortfall_and_never_gives_weights():
    assert "ข้อมูลยังไม่พอ" in vw.field_status([])
    rows = [{"problem": "tree_symptom", "answer": "true", "plot_id": str(i)} for i in range(vw.MIN_PLOTS)]
    rows.append({"problem": "tree_symptom", "answer": "unsure", "plot_id": "999"})
    message = vw.field_status(rows)
    assert f"จาก {vw.MIN_PLOTS} แปลง" in message
    assert "ยังคำนวณไม่ได้" in message
