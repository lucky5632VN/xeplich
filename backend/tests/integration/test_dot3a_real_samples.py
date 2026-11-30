from pathlib import Path

import pytest

from app.services.grid_parser import parse_grid_file
from app.services.morning_extractor import (
    check_parsed_result,
    extract_and_solve_morning,
    parse_ocr_file,
)

ROOT_DIR = Path(__file__).resolve().parents[3]
SAMPLES_DIR = ROOT_DIR / "docs" / "samples"
CHOT_PDF = SAMPLES_DIR / "TKB SO 7 - HS (CHOT).pdf"
OCR_DIR = SAMPLES_DIR / "ocr"


@pytest.mark.skipif(not CHOT_PDF.exists(), reason="Thiếu file TKB SO 7 - HS (CHOT).pdf trong docs/samples/")
def test_t7_real_pdf_chot_parses_37_classes_1110_cells_zero_conflicts():
    res = parse_grid_file(CHOT_PDF.name, CHOT_PDF.read_bytes())
    chk = check_parsed_result(CHOT_PDF.name, res)
    assert chk.class_count == 37
    assert chk.cell_count == 1110
    assert chk.parse_errors == 0
    assert len(chk.teacher_conflicts) == 0


@pytest.mark.skipif(
    not (OCR_DIR / "tkb7_chinh_thuc.txt").exists() or not CHOT_PDF.exists(),
    reason="Thiếu dữ liệu mẫu trong docs/samples/",
)
def test_t7_real_6_files_extract_and_solve_morning_zero_hard_errors():
    sources = {
        "TKB_3": parse_ocr_file(OCR_DIR / "tkb3.txt"),
        "TKB_4": parse_ocr_file(OCR_DIR / "tkb4.txt"),
        "TKB_5": parse_ocr_file(OCR_DIR / "tkb5.txt"),
        "TKB_6": parse_ocr_file(OCR_DIR / "tkb6.txt"),
        "TKB_7_CHINH_THUC": parse_ocr_file(OCR_DIR / "tkb7_chinh_thuc.txt"),
        "TKB_7_CHOT": parse_grid_file(CHOT_PDF.name, CHOT_PDF.read_bytes()),
    }
    for name, res in sources.items():
        chk = check_parsed_result(name, res)
        assert chk.class_count == 37
        assert chk.cell_count == 1110
        assert chk.parse_errors == 0

    summary = extract_and_solve_morning(
        sources=sources,
        official_key="TKB_7_CHINH_THUC",
        out_dir=SAMPLES_DIR / "out",
        timeout_seconds=30,
        reference_weight=5,
    )
    assert summary["classes_not_30"] == []
    assert summary["solver_status"] in {"OPTIMAL", "FEASIBLE"}
    assert summary["solved_entries_count"] == 1110
    assert summary["hard_errors_count"] == 0
    assert summary["solve_time_seconds"] < 30.0


@pytest.mark.skipif(
    not (OCR_DIR / "tkb7_chinh_thuc.txt").exists(),
    reason="Thiếu dữ liệu mẫu trong docs/samples/",
)
def test_g12e_flexible_morning_on_real_tkb7_with_a2_and_a4():
    from collections import defaultdict
    from app.scheduler.cpsat import (
        SolverAssignment,
        SolverClass,
        SolverInput,
        SolverLockedEntry,
        SolverPeriod,
        SolverRequirement,
        SolverSubject,
        SolverTeacher,
        solve_timetable_cpsat,
    )

    official = parse_ocr_file(OCR_DIR / "tkb7_chinh_thuc.txt")
    classes_sorted = sorted(official.classes)
    subj_sorted = sorted({e.subject_raw for e in official.entries})
    teacher_sorted = sorted({e.teacher_raw for e in official.entries if e.teacher_raw})
    cls_id = {c: i + 1 for i, c in enumerate(classes_sorted)}
    subj_id = {s: i + 1 for i, s in enumerate(subj_sorted)}
    teacher_id = {t: i + 1 for i, t in enumerate(teacher_sorted)}

    reqs_count: dict[tuple[str, str], int] = defaultdict(int)
    cst_count: dict[tuple[str, str, str], int] = defaultdict(int)
    locked_manual: list[SolverLockedEntry] = []
    for e in official.entries:
        reqs_count[(e.class_name, e.subject_raw)] += 1
        if e.teacher_raw:
            cst_count[(e.class_name, e.subject_raw, e.teacher_raw)] += 1
            if e.subject_raw in {"GDTC", "GDQP"}:
                locked_manual.append(
                    SolverLockedEntry(
                        e.weekday,
                        e.period_index,
                        cls_id[e.class_name],
                        subj_id[e.subject_raw],
                        teacher_id[e.teacher_raw],
                        None,
                    )
                )

    out = solve_timetable_cpsat(
        SolverInput(
            teachers=[SolverTeacher(teacher_id[t], t, 30, 5, True) for t in teacher_sorted],
            classes=[SolverClass(cls_id[c], c, None, True) for c in classes_sorted],
            subjects=[
                SolverSubject(
                    subj_id[s],
                    s,
                    False,
                    True,
                    auto_schedule=(s not in {"GDTC", "GDQP"}),
                    allow_multi_class_same_slot=(s == "TN-HN"),
                )
                for s in subj_sorted
            ],
            periods=[SolverPeriod(p, 1, 1, p, 1) for p in range(1, 6)],
            requirements=[
                SolverRequirement(cls_id[c], subj_id[s], cnt)
                for (c, s), cnt in sorted(reqs_count.items())
            ],
            assignments=[
                SolverAssignment(cls_id[c], subj_id[s], teacher_id[t], None, periods_per_week=cnt)
                for (c, s, t), cnt in sorted(cst_count.items())
            ],
            teacher_subject_pairs={(teacher_id[t], subj_id[s]) for (_, s, t) in cst_count},
            locked_entries=locked_manual,
            unavailabilities=[],
            active_weekdays=[2, 3, 4, 5, 6, 7],
            enable_rooms=False,
            max_consecutive_periods=0,
            timeout_seconds=30,
            morning_session_id=1,
            allow_empty_morning_slots=True,
        )
    )
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert len(locked_manual) + len(out.entries) == 1110

