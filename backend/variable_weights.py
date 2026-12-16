"""
variable_weights.py — สัดส่วนตัวแปรความเสี่ยงรากเน่า

แอปไม่ได้ import ไฟล์นี้ และค่าที่ได้ยังไม่มีผลต่อแผนที่หรือระดับความเสี่ยง

คำสั่ง
  python variable_weights.py template answers.csv      สร้างแบบกรอกเปล่า (1 คน = 10 คู่)
  python variable_weights.py weights answers.csv       คำนวณสัดส่วนจากคำตอบผู้เชี่ยวชาญ
  python variable_weights.py field validations.csv     เช็กข้อมูลภาคสนาม (ไฟล์จาก /admin/validations/export.csv)

สูตร (AHP เทียบทีละคู่)
  น้ำหนักรายคน = ค่าเฉลี่ยเรขาคณิตของแต่ละแถว แล้วปรับให้รวม 1        (arXiv:2108.02595)
  CR = ((λmax − n) / (n − 1)) / RI ต้องน้อยกว่า 0.10, RI = 1.12 เมื่อ n = 5   (arXiv:2512.04035 หน้า 6–7)
  หลายคน = ค่าเฉลี่ยเรขาคณิตของน้ำหนักจากคนที่ผ่านเกณฑ์ แล้วปรับให้รวม 1
  ตัวแปรที่ยังไม่มีข้อมูลถูกตัดออก แล้วปรับที่เหลือให้รวม 1
ถ้าไม่มีคำตอบที่ผ่านเกณฑ์ จะไม่ออกตัวเลขใด ๆ

ทางข้อมูลจริง: คำตอบภาคสนามเก็บพิกัด วันเวลา และค่าที่แอปแสดงตอนนั้น (ความชื้นเรดาร์ ความลาด จุดน้ำรวม)
ส่วน NDVI ความชื้น และความสูงของจุดใด ๆ ดึงย้อนหลังจากคลังภาพ Sentinel-1/2 และ SRTM ตามพิกัดกับวันที่ได้
สิ่งที่ขาดคือคำตอบจากแปลงจริง และตัวดึงค่าย้อนหลังที่ยังไม่ได้เขียน — คำสั่ง field จึงบอกสถานะอย่างเดียว
"""

import argparse
import csv
import json
import math
import sys

VARIABLES = ("drainage", "soil_moisture", "rain", "canopy", "disease_history")
NAMES_TH = ("การระบายน้ำ/ภูมิประเทศ", "ความชื้นผิวดิน", "ฝน", "สภาพทรงพุ่ม", "ประวัติโรคในแปลง")
NO_DATA_DEFAULT = ("disease_history",)
PAIRS = tuple((i, j) for i in range(len(VARIABLES)) for j in range(i + 1, len(VARIABLES)))
RANDOM_INDEX = 1.12
CR_LIMIT = 0.10
MIN_PLOTS = 20          # ขั้นต่ำที่เสนอในเอกสารโครงการ (docs/v2/grant-v2-changes.md)

PASS, INCONSISTENT, INCOMPLETE, EMPTY = "ผ่าน", "ไม่สอดคล้อง", "กรอกไม่ครบ", "ยังไม่กรอก"


def _ratio(side: str, level: str) -> float | None:
    """คำตอบหนึ่งคู่ → a_ij · None = ยังไม่ครบหรือค่าผิด"""
    side, level = str(side or "").strip(), str(level if level is not None else "").strip()
    if not level.isdigit() or not 1 <= int(level) <= 9:
        return None
    n = int(level)
    if n == 1:
        return 1.0
    if side == "ก":
        return float(n)
    if side == "ข":
        return 1.0 / n
    return None


def expert_weights(answers: list[tuple[str, str]]) -> dict:
    """answers = [(ก/ข, ระดับ 1–9)] เรียงตาม PAIRS"""
    if all(not str(s or "").strip() and not str(v if v is not None else "").strip() for s, v in answers):
        return {"status": EMPTY, "cr": None, "weights": None}
    ratios = [_ratio(s, v) for s, v in answers]
    if len(answers) != len(PAIRS) or any(r is None for r in ratios):
        return {"status": INCOMPLETE, "cr": None, "weights": None}

    n = len(VARIABLES)
    a = [[1.0] * n for _ in range(n)]
    for (i, j), r in zip(PAIRS, ratios):
        a[i][j], a[j][i] = r, 1.0 / r
    gm = [math.prod(row) ** (1.0 / n) for row in a]
    w = [g / sum(gm) for g in gm]
    lambda_max = sum(sum(a[i][j] * w[j] for j in range(n)) / w[i] for i in range(n)) / n
    cr = max(0.0, (lambda_max - n) / (n - 1)) / RANDOM_INDEX
    return {"status": PASS if cr < CR_LIMIT else INCONSISTENT, "cr": cr, "weights": w}


def combine(experts: dict[str, list], no_data: tuple[str, ...] = NO_DATA_DEFAULT) -> dict:
    """รวมผู้เชี่ยวชาญที่ผ่านเกณฑ์ · shares = None เมื่อไม่มีใครผ่าน"""
    unknown = set(no_data) - set(VARIABLES)
    if unknown:
        raise ValueError(f"ไม่รู้จักตัวแปร: {', '.join(sorted(unknown))}")
    results = {name: expert_weights(ans) for name, ans in experts.items()}
    passed = [r["weights"] for r in results.values() if r["status"] == PASS]
    out = {
        "passed": len(passed),
        "experts": {k: {"status": r["status"], "cr": None if r["cr"] is None else round(r["cr"], 3)}
                    for k, r in results.items()},
        "weights": None,
        "shares": None,
    }
    if not passed:
        return out
    n = len(VARIABLES)
    gm = [math.prod(w[i] for w in passed) ** (1.0 / len(passed)) for i in range(n)]
    weights = [g / sum(gm) for g in gm]
    kept = [0.0 if VARIABLES[i] in no_data else weights[i] for i in range(n)]
    out["weights"] = {v: round(weights[i], 4) for i, v in enumerate(VARIABLES)}
    if sum(kept) > 0:
        out["shares"] = {v: round(kept[i] / sum(kept), 4) for i, v in enumerate(VARIABLES)}
    return out


def read_answers(path: str) -> dict[str, list]:
    experts: dict[str, dict] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            pair = (NAMES_TH.index(row["a"]), NAMES_TH.index(row["b"]))
            experts.setdefault(row["expert"], {})[pair] = (row.get("side"), row.get("level"))
    return {name: [answers.get(p, ("", "")) for p in PAIRS] for name, answers in experts.items()}


def write_template(path: str) -> None:
    # "x" = ไม่เขียนทับไฟล์ที่กรอกแล้ว
    with open(path, "x", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["expert", "a", "b", "side", "level"])
        for i, j in PAIRS:
            w.writerow(["1", NAMES_TH[i], NAMES_TH[j], "", ""])


def field_status(rows: list[dict]) -> str:
    """สรุปว่าข้อมูลภาคสนามไปถึงไหน — ยังไม่ได้เขียนขั้นคำนวณสัดส่วนจากข้อมูลจริง (ดูหัวไฟล์)"""
    decided = [r for r in rows if r.get("problem") == "tree_symptom" and r.get("answer") in ("true", "false")]
    plots = len({r.get("plot_id") for r in decided})
    positives = sum(r["answer"] == "true" for r in decided)
    have = f"มีคำตอบเรื่องอาการต้น {len(decided)} ข้อ จาก {plots} แปลง (พบอาการ {positives} ข้อ)"
    if plots < MIN_PLOTS:
        return f"ข้อมูลยังไม่พอ: {have} · ต้องอย่างน้อย {MIN_PLOTS} แปลง"
    return (f"จำนวนแปลงถึงขั้นต่ำแล้ว: {have} · แต่ยังคำนวณไม่ได้ เพราะยังไม่ได้เขียนตัวดึง NDVI ฝน ความสูง "
            "ย้อนหลังตามพิกัดและวันที่ตอบ และจำนวนจุดที่มีอาการขั้นต่ำต้องให้ผู้เชี่ยวชาญสถิติกำหนด")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="สัดส่วนตัวแปรความเสี่ยงรากเน่า")
    parser.add_argument("command", choices=("template", "weights", "field"))
    parser.add_argument("path")
    parser.add_argument("--no-data", default=",".join(NO_DATA_DEFAULT),
                        help="ตัวแปรที่ระบบยังไม่มีข้อมูล คั่นด้วยจุลภาค")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if args.command == "template":
        write_template(args.path)
        print(f"สร้างแบบกรอกแล้ว: {args.path}")
        return 0
    if args.command == "field":
        with open(args.path, encoding="utf-8-sig", newline="") as f:
            print(field_status(list(csv.DictReader(f))))
        return 1
    result = combine(read_answers(args.path), tuple(x for x in args.no_data.split(",") if x))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["shares"] is None:
        print("ยังไม่มีคำตอบที่ผ่านเกณฑ์ จึงไม่มีสัดส่วน", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
