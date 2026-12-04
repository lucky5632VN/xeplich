from io import BytesIO

import openpyxl

from app.services.grid_parser import (
    expand_group_class_tokens,
    parse_grid_file,
    parse_grid_tables,
    split_subject_prefix,
)


def test_split_subject_prefix_handles_missing_space():
    norm, base, kind = split_subject_prefix("BùToán")
    assert norm == "Bù Toán"
    assert base == "Toán"
    assert kind == "bu"

    norm2, base2, kind2 = split_subject_prefix("CĐLý")
    assert norm2 == "CĐ Lý"
    assert base2 == "Lý"
    assert kind2 == "chuyen_de"

    norm3, base3, kind3 = split_subject_prefix("KTToán")
    assert norm3 == "KT Toán"
    assert base3 == "Toán"
    assert kind3 == "kiem_tra"

    norm4, base4, kind4 = split_subject_prefix("KTPL")
    assert norm4 == "KTPL"
    assert base4 is None
    assert kind4 is None

    norm5, base5, kind5 = split_subject_prefix("Bù CĐHoá")
    assert norm5 == "Bù CĐ Hoá"
    assert base5 == "Hoá"
    assert kind5 == "bu"


def test_expand_group_class_tokens_sinh_and_anh_all_12():
    known_12 = [f"12A{i}" for i in range(1, 7)] + [f"12B{i}" for i in range(1, 7)]
    assert expand_group_class_tokens("A1,2,3", "12A1", known_12) == [
        "12A1",
        "12A2",
        "12A3",
    ]
    assert expand_group_class_tokens("12A1,B5", "12A1", known_12) == [
        "12A1",
        "12B5",
    ]
    all_12 = expand_group_class_tokens("tất cả 12", "12A1", known_12)
    assert len(all_12) == 12
    assert all_12 == known_12


def test_parse_grid_excel_merged_multiline_group_and_blocked():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "TKB Chiều"
    # Header row
    ws.append(["Thứ", "Ca", "12A1", "12A2", "12A3", "12B1"])
    # Row 2 & 3 merged weekday "Thứ 2"
    ws.append(["Thứ 2", "1", "Sinh(A1,2,3)-GV01", "Sinh(A1,2,3)-GV01", "x", "BùToán-GV02"])
    ws.append(["", "2", "Toán-GV02\nLý-GV03", "Đia-GV04", "Họp CB, cơ quan", "Tin(12A1,B1)-GV05"])
    ws.merge_cells("A2:A3")

    buf = BytesIO()
    wb.save(buf)

    known = [f"12A{i}" for i in range(1, 7)] + [f"12B{i}" for i in range(1, 7)]
    result = parse_grid_file("tkb_chieu.xlsx", buf.getvalue(), known_classes=known)

    assert result.classes == ["12A1", "12A2", "12A3", "12B1"]
    assert len(result.blocked_slots) == 1
    assert result.blocked_slots[0].class_name == "12A3"
    assert result.blocked_slots[0].weekday == 2
    assert result.blocked_slots[0].period_index == 1

    assert len(result.events) == 1
    assert "Họp CB" in result.events[0].title

    # Check Sinh(A1,2,3)
    sinh_entries = [e for e in result.entries if e.subject_raw == "Sinh"]
    assert len(sinh_entries) == 2
    assert sinh_entries[0].is_group is True
    assert sinh_entries[0].group_classes == ["12A1", "12A2", "12A3"]
    assert sinh_entries[0].teacher_raw == "GV01"

    # Check multiline cell in 12A1 ca 2
    a1_ca2 = [e for e in result.entries if e.class_name == "12A1" and e.period_index == 2]
    assert [(e.subject_raw, e.teacher_raw) for e in a1_ca2] == [
        ("Toán", "GV02"),
        ("Lý", "GV03"),
    ]

    # Check BùToán
    bu_toan = [e for e in result.entries if e.class_name == "12B1" and e.period_index == 1][0]
    assert bu_toan.subject_raw == "Bù Toán"
    assert bu_toan.variant_kind == "bu"

    # Check Đia is preserved (not dropped)
    dia = [e for e in result.entries if e.subject_raw == "Đia"]
    assert len(dia) == 1
    assert dia[0].teacher_raw == "GV04"


def test_parse_grid_tables_anh_all_12():
    known_12 = [f"12A{i}" for i in range(1, 7)] + [f"12B{i}" for i in range(1, 7)]
    tables = [
        [
            ["Thứ", "Ca", "12A1", "12A2"],
            ["Thứ 4", "1", "Anh(tất cả 12)-GV06", ""],
        ]
    ]
    res = parse_grid_tables(tables, known_classes=known_12)
    assert len(res.entries) == 1
    assert res.entries[0].is_group is True
    assert len(res.entries[0].group_classes) == 12

