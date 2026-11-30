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
    assert (1110 - summary["diff_total_vs_official"]) >= 1000

