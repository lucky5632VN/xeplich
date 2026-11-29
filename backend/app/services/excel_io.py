from io import BytesIO
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.settings import get_effective_settings
from app.models.academic import (
    Assignment,
    ClassSubjectRequirement,
    SchoolClass,
    Subject,
    TeacherSubject,
)
from app.models.room import Room
from app.models.schedule_config import Period, ScheduleSession, SchoolWeek
from app.models.teacher import Teacher
from app.models.timetable import TimetableEntry
from app.schemas.excel import ExcelImportResponse, ExcelRowError

VALID_EXCEL_KINDS = ("teachers", "classes", "subjects", "assignments")

TEMPLATE_HEADERS: dict[str, list[str]] = {
    "teachers": ["Mã GV", "Họ tên", "Định mức tuần", "Tối đa tiết/ngày"],
    "subjects": ["Mã môn", "Tên môn", "Cần phòng chuyên biệt (0/1)", "Loại phòng", "Môn nặng (0/1)"],
    "classes": ["Tên lớp", "Khối", "Mã GV chủ nhiệm"],
    "assignments": ["Tên lớp", "Mã môn", "Mã GV", "Số tiết/tuần"],
}

TEMPLATE_SAMPLES: dict[str, list[Any]] = {
    "teachers": ["GV01", "Nguyễn Văn Mẫu", 18, 5],
    "subjects": ["TOAN", "Toán học", 0, "", 1],
    "classes": ["6A1", "6", "GV01"],
    "assignments": ["6A1", "TOAN", "GV01", 4],
}

WEEKDAY_LABELS: dict[int, str] = {
    2: "Thứ 2",
    3: "Thứ 3",
    4: "Thứ 4",
    5: "Thứ 5",
    6: "Thứ 6",
    7: "Thứ 7",
    8: "Chủ Nhật",
}


def build_template_workbook(kind: str) -> bytes:
    """Tạo file Excel mẫu cho loại dữ liệu tương ứng."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = kind

    headers = TEMPLATE_HEADERS[kind]
    ws.append(headers)
    ws.append(TEMPLATE_SAMPLES[kind])

    header_fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = Font(bold=True)
        cell.fill = header_fill
        ws.column_dimensions[cell.column_letter].width = max(len(header) + 6, 18)

    output = BytesIO()
    wb.save(output)
    return output.getvalue()


def _parse_int(val: Any) -> int | None:
    if val is None or str(val).strip() == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _parse_bool_flag(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if val is None or str(val).strip() == "":
        return False
    return str(val).strip().lower() in {"1", "true", "có", "yes", "x"}


def import_excel_data(
    db: Session,
    *,
    kind: str,
    file_bytes: bytes,
    dry_run: bool,
) -> ExcelImportResponse:
    """Đọc và kiểm tra file Excel từng dòng; chỉ ghi DB khi không có lỗi và dry_run=False."""
    wb = load_workbook(filename=BytesIO(file_bytes), data_only=True)
    ws = wb.active
    assert ws is not None

    rows = list(ws.iter_rows(values_only=True))
    if len(rows) <= 1:
        return ExcelImportResponse(
            kind=kind,
            dry_run=dry_run,
            total_rows=0,
            valid_count=0,
            error_count=0,
            imported_count=0,
            errors=[],
        )

    data_rows = rows[1:]
    errors: list[ExcelRowError] = []
    parsed_items: list[dict[str, Any]] = []

    if kind == "teachers":
        seen_codes: set[str] = set()
        for idx, row in enumerate(data_rows, start=2):
            code = str(row[0]).strip() if len(row) > 0 and row[0] is not None else ""
            full_name = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ""
            max_week = _parse_int(row[2] if len(row) > 2 else None)
            max_day = _parse_int(row[3] if len(row) > 3 else None)

            if not code:
                errors.append(ExcelRowError(row_number=idx, message="Thiếu Mã GV."))
                continue
            if code in seen_codes:
                errors.append(ExcelRowError(row_number=idx, message=f"Trùng Mã GV '{code}' trong file."))
                continue
            if not full_name:
                errors.append(ExcelRowError(row_number=idx, message="Thiếu Họ tên giáo viên."))
                continue
            if max_week is None or max_week < 0:
                errors.append(ExcelRowError(row_number=idx, message="Định mức tuần phải là số nguyên >= 0."))
                continue
            if max_day is None or max_day < 0:
                errors.append(ExcelRowError(row_number=idx, message="Tối đa tiết/ngày phải là số nguyên >= 0."))
                continue
            seen_codes.add(code)
            parsed_items.append(
                {
                    "code": code,
                    "full_name": full_name,
                    "max_periods_per_week": max_week,
                    "max_periods_per_day": max_day,
                }
            )

    elif kind == "subjects":
        seen_codes = set()
        for idx, row in enumerate(data_rows, start=2):
            code = str(row[0]).strip() if len(row) > 0 and row[0] is not None else ""
            name = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ""
            req_room = _parse_bool_flag(row[2] if len(row) > 2 else None)
            room_type = str(row[3]).strip() if len(row) > 3 and row[3] is not None else None
            is_heavy = _parse_bool_flag(row[4] if len(row) > 4 else None)

            if not code:
                errors.append(ExcelRowError(row_number=idx, message="Thiếu Mã môn."))
                continue
            if code in seen_codes:
                errors.append(ExcelRowError(row_number=idx, message=f"Trùng Mã môn '{code}' trong file."))
                continue
            if not name:
                errors.append(ExcelRowError(row_number=idx, message="Thiếu Tên môn."))
                continue
            seen_codes.add(code)
            parsed_items.append(
                {
                    "code": code,
                    "name": name,
                    "requires_special_room": req_room,
                    "special_room_type": room_type or None,
                    "is_heavy": is_heavy,
                }
            )

    elif kind == "classes":
        teachers_by_code = {t.code: t for t in db.execute(select(Teacher)).scalars().all()}
        seen_names: set[str] = set()
        for idx, row in enumerate(data_rows, start=2):
            name = str(row[0]).strip() if len(row) > 0 and row[0] is not None else ""
            grade = str(row[1]).strip() if len(row) > 1 and row[1] is not None else None
            hr_code = str(row[2]).strip() if len(row) > 2 and row[2] is not None else ""

            if not name:
                errors.append(ExcelRowError(row_number=idx, message="Thiếu Tên lớp."))
                continue
            if name in seen_names:
                errors.append(ExcelRowError(row_number=idx, message=f"Trùng Tên lớp '{name}' trong file."))
                continue
            hr_id: int | None = None
            if hr_code:
                t = teachers_by_code.get(hr_code)
                if t is None:
                    errors.append(ExcelRowError(row_number=idx, message=f"Không tìm thấy GV chủ nhiệm mã '{hr_code}'."))
                    continue
                hr_id = t.id
            seen_names.add(name)
            parsed_items.append({"name": name, "grade": grade or None, "homeroom_teacher_id": hr_id})

    elif kind == "assignments":
        classes_by_name = {c.name: c for c in db.execute(select(SchoolClass)).scalars().all()}
        subjects_by_code = {s.code: s for s in db.execute(select(Subject)).scalars().all()}
        teachers_by_code = {t.code: t for t in db.execute(select(Teacher)).scalars().all()}
        seen_pairs: set[tuple[int, int]] = set()

        for idx, row in enumerate(data_rows, start=2):
            cls_name = str(row[0]).strip() if len(row) > 0 and row[0] is not None else ""
            subj_code = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ""
            teacher_code = str(row[2]).strip() if len(row) > 2 and row[2] is not None else ""
            periods_val = _parse_int(row[3] if len(row) > 3 else None)

            cls = classes_by_name.get(cls_name)
            if cls is None:
                errors.append(ExcelRowError(row_number=idx, message=f"Không tìm thấy lớp '{cls_name}'."))
                continue
            subj = subjects_by_code.get(subj_code)
            if subj is None:
                errors.append(ExcelRowError(row_number=idx, message=f"Không tìm thấy môn '{subj_code}'."))
                continue
            teacher = teachers_by_code.get(teacher_code)
            if teacher is None:
                errors.append(ExcelRowError(row_number=idx, message=f"Không tìm thấy GV mã '{teacher_code}'."))
                continue
            if (cls.id, subj.id) in seen_pairs:
                errors.append(
                    ExcelRowError(row_number=idx, message=f"Trùng phân công lớp '{cls_name}' - môn '{subj_code}' trong file.")
                )
                continue
            if len(row) > 3 and row[3] is not None and str(row[3]).strip() != "" and (periods_val is None or periods_val < 0):
                errors.append(ExcelRowError(row_number=idx, message="Số tiết/tuần phải là số nguyên >= 0."))
                continue
            seen_pairs.add((cls.id, subj.id))
            parsed_items.append(
                {
                    "class_id": cls.id,
                    "subject_id": subj.id,
                    "teacher_id": teacher.id,
                    "periods_per_week": periods_val,
                }
            )

    total_rows = len(data_rows)
    valid_count = len(parsed_items)
    error_count = len(errors)

    if errors or dry_run:
        return ExcelImportResponse(
            kind=kind,
            dry_run=dry_run,
            total_rows=total_rows,
            valid_count=valid_count,
            error_count=error_count,
            imported_count=0,
            errors=errors,
        )

    # Thực hiện ghi vào DB (upsert)
    imported_count = 0
    if kind == "teachers":
        for item in parsed_items:
            existing = db.execute(select(Teacher).where(Teacher.code == item["code"])).scalar_one_or_none()
            if existing is None:
                db.add(Teacher(**item))
            else:
                existing.full_name = item["full_name"]
                existing.max_periods_per_week = item["max_periods_per_week"]
                existing.max_periods_per_day = item["max_periods_per_day"]
            imported_count += 1

    elif kind == "subjects":
        for item in parsed_items:
            existing = db.execute(select(Subject).where(Subject.code == item["code"])).scalar_one_or_none()
            if existing is None:
                db.add(Subject(**item))
            else:
                existing.name = item["name"]
                existing.requires_special_room = item["requires_special_room"]
                existing.special_room_type = item["special_room_type"]
                existing.is_heavy = item["is_heavy"]
            imported_count += 1

    elif kind == "classes":
        for item in parsed_items:
            existing = db.execute(select(SchoolClass).where(SchoolClass.name == item["name"])).scalar_one_or_none()
            if existing is None:
                db.add(SchoolClass(**item))
            else:
                existing.grade = item["grade"]
                existing.homeroom_teacher_id = item["homeroom_teacher_id"]
            imported_count += 1

    elif kind == "assignments":
        for item in parsed_items:
            if db.get(TeacherSubject, (item["teacher_id"], item["subject_id"])) is None:
                db.add(TeacherSubject(teacher_id=item["teacher_id"], subject_id=item["subject_id"]))
            existing_assign = db.execute(
                select(Assignment).where(
                    Assignment.class_id == item["class_id"],
                    Assignment.subject_id == item["subject_id"],
                )
            ).scalar_one_or_none()
            if existing_assign is None:
                db.add(
                    Assignment(
                        class_id=item["class_id"],
                        subject_id=item["subject_id"],
                        teacher_id=item["teacher_id"],
                    )
                )
            else:
                existing_assign.teacher_id = item["teacher_id"]

            if item["periods_per_week"] is not None:
                req = db.get(ClassSubjectRequirement, (item["class_id"], item["subject_id"]))
                if req is None:
                    db.add(
                        ClassSubjectRequirement(
                            class_id=item["class_id"],
                            subject_id=item["subject_id"],
                            periods_per_week=item["periods_per_week"],
                        )
                    )
                else:
                    req.periods_per_week = item["periods_per_week"]
            imported_count += 1

    db.commit()
    return ExcelImportResponse(
        kind=kind,
        dry_run=False,
        total_rows=total_rows,
        valid_count=valid_count,
        error_count=0,
        imported_count=imported_count,
        errors=[],
    )


def export_week_timetable_excel(
    db: Session,
    *,
    week: SchoolWeek,
    by: str,
) -> bytes:
    """Xuất thời khoá biểu của một tuần ra file Excel (theo lớp hoặc theo giáo viên)."""
    eff = get_effective_settings(db)
    weekdays = [int(d) for d in eff["active_weekdays"]]

    sessions = {
        s.id: s for s in db.execute(select(ScheduleSession).order_by(ScheduleSession.order_index)).scalars().all()
    }
    periods = list(
        db.execute(
            select(Period)
            .join(ScheduleSession, Period.session_id == ScheduleSession.id)
            .order_by(ScheduleSession.order_index, Period.index_in_session)
        )
        .scalars()
        .all()
    )
    teachers = {t.id: t for t in db.execute(select(Teacher)).scalars().all()}
    classes = {c.id: c for c in db.execute(select(SchoolClass)).scalars().all()}
    subjects = {s.id: s for s in db.execute(select(Subject)).scalars().all()}
    rooms = {r.id: r for r in db.execute(select(Room)).scalars().all()}

    entries = db.execute(
        select(TimetableEntry).where(TimetableEntry.school_week_id == week.id)
    ).scalars().all()

    wb = Workbook()
    # Xoá sheet mặc định sau khi tạo các sheet cần thiết
    default_ws = wb.active

    thin_side = Side(style="thin", color="CBD5E1")
    border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    header_fill = PatternFill(start_color="DBEAFE", end_color="DBEAFE", fill_type="solid")

    if by == "class":
        targets = sorted(classes.values(), key=lambda c: c.name)
    else:
        targets = sorted(teachers.values(), key=lambda t: t.code)

    if not targets:
        assert default_ws is not None
        default_ws.title = "TKB"
        default_ws.append(["Chưa có dữ liệu để xuất."])
    else:
        for target in targets:
            sheet_title = target.name if by == "class" else f"{target.code}_{target.full_name}"
            ws = wb.create_sheet(title=sheet_title[:31])

            title_text = (
                f"THỜI KHOÁ BIỂU LỚP {target.name} - Tuần {week.week_number}/{week.year}"
                if by == "class"
                else f"LỊCH DẠY GV {target.full_name} ({target.code}) - Tuần {week.week_number}/{week.year}"
            )
            ws.cell(row=1, column=1, value=title_text).font = Font(bold=True, size=12)

            headers = ["Buổi", "Tiết"] + [WEEKDAY_LABELS.get(d, f"Thứ {d}") for d in weekdays]
            for col_idx, h in enumerate(headers, start=1):
                cell = ws.cell(row=3, column=col_idx, value=h)
                cell.font = Font(bold=True)
                cell.fill = header_fill
                cell.border = border
                cell.alignment = Alignment(horizontal="center", vertical="center")

            lookup: dict[tuple[int, int], TimetableEntry] = {}
            for e in entries:
                if (by == "class" and e.class_id == target.id) or (
                    by == "teacher" and e.teacher_id == target.id
                ):
                    lookup[(e.weekday, e.period_id)] = e

            for row_offset, period in enumerate(periods, start=4):
                sess = sessions.get(period.session_id)
                ws.cell(row=row_offset, column=1, value=sess.name if sess else "").border = border
                ws.cell(row=row_offset, column=2, value=f"Tiết {period.index_in_session}").border = border

                for col_offset, wd in enumerate(weekdays, start=3):
                    cell = ws.cell(row=row_offset, column=col_offset)
                    cell.border = border
                    cell.alignment = Alignment(wrap_text=True, vertical="center")
                    entry = lookup.get((wd, period.id))
                    if entry is not None:
                        subj = subjects.get(entry.subject_id)
                        subj_name = subj.name if subj else ""
                        if by == "class":
                            t_obj = teachers.get(entry.teacher_id)
                            second = t_obj.full_name if t_obj else ""
                        else:
                            c_obj = classes.get(entry.class_id)
                            second = f"Lớp {c_obj.name}" if c_obj else ""
                        room_txt = f" ({rooms[entry.room_id].name})" if entry.room_id and entry.room_id in rooms else ""
                        cell.value = f"{subj_name}\n{second}{room_txt}"

            ws.column_dimensions["A"].width = 12
            ws.column_dimensions["B"].width = 10
            for col_offset in range(3, 3 + len(weekdays)):
                col_letter = ws.cell(row=3, column=col_offset).column_letter
                ws.column_dimensions[col_letter].width = 22

        if default_ws is not None and len(wb.sheetnames) > 1:
            wb.remove(default_ws)

    output = BytesIO()
    wb.save(output)
    return output.getvalue()

