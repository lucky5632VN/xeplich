"""Nạp toàn bộ dữ liệu GV, lớp, môn, phân công từ các TKB thật trong docs/samples/ vào DB."""

from collections import defaultdict
from datetime import date
from pathlib import Path
import re
import sys

from openpyxl import load_workbook
from sqlalchemy import delete, select

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import (
    Assignment,
    ClassBlockedSlot,
    ClassSubjectRequirement,
    LessonGroup,
    Period,
    ScheduleSession,
    SchoolClass,
    SchoolEvent,
    SchoolSessionWeekday,
    SchoolWeek,
    Subject,
    SystemSetting,
    Teacher,
    TeacherSubject,
    TeacherUnavailability,
    TimetableChangeLog,
    TimetableEntry,
    User,
)
from app.models.timetable import LessonGroupClass
from app.models.weekly_config import (
    AfternoonRequest,
    SchoolWeekAssignment,
    SchoolWeekClassRequirement,
    SchoolWeekRule,
    TeacherWeekRule,
)
from app.services.morning_extractor import parse_ocr_file

SUBJECT_CODE_MAP = {
    "Toán học": ("TOAN", True),
    "Toán học CĐ": ("TOAN_CD", True),
    "Văn học": ("VAN", True),
    "Văn học CĐ": ("VAN_CD", True),
    "Ngoại ngữ": ("ANH", False),
    "Vật lí": ("LY", True),
    "Vật lí CĐ": ("LY_CD", True),
    "Hoá học": ("HOA", True),
    "Sinh học": ("SINH", False),
    "Lịch sử": ("SU", False),
    "Địa lí": ("DIA", False),
    "Địa lí CĐ": ("DIA_CD", False),
    "GDKT-PL": ("KTPL", False),
    "GDKT-PL CĐ": ("KTPL_CD", False),
    "Tin học": ("TIN", False),
    "Công nghệ": ("CN", False),
    "Công nghệ TT": ("CN_TT", False),
    "GDTC": ("GDTC", False),
    "GDQP": ("GDQP", False),
    "GDĐP": ("GDDP", False),
    "TN-HN": ("TNHN", False),
    "TN-HN-cn": ("TNHN_CN", False),
}

AFTERNOON_SUBJ_ALIAS = {
    "Toán": "Toán học",
    "Văn": "Văn học",
    "Anh": "Ngoại ngữ",
    "Lý": "Vật lí",
    "Hoá": "Hoá học",
    "Sinh": "Sinh học",
    "Sử": "Lịch sử",
    "Địa": "Địa lí",
    "KTPL": "GDKT-PL",
    "Tin": "Tin học",
    "CN": "Công nghệ",
    "GDTC": "GDTC",
    "Qp": "GDQP",
}


def parse_homerooms_from_ocr(ocr_path: Path) -> dict[str, str]:
    text = ocr_path.read_text(encoding="utf-8")
    homerooms: dict[str, str] = {}
    for m in re.finditer(r"\b(1[012][AB]\d)\s*\(([^)]+)\)", text):
        homerooms[m.group(1)] = m.group(2).strip()
    return homerooms


def parse_afternoon_cell(raw_val: str | None) -> tuple[str, str, str, str] | None:
    """Trả về (kind, subj_short, teacher_short, raw_text) hoặc None."""
    if not raw_val:
        return None
    s = " ".join(str(raw_val).split()).strip()
    if not s or s.lower() == "x":
        return None
    if "-" not in s:
        return None
    left, right = s.rsplit("-", 1)
    left = left.strip()
    teacher_short = right.strip()
    kind = "normal"
    if left.startswith("Bù"):
        kind = "makeup"
        left = left[2:].strip()
    elif left.startswith("CĐ"):
        kind = "extra"
        left = left[2:].strip()
    return kind, left, teacher_short, s


def main() -> None:
    ocr_dir = ROOT_DIR / "docs" / "samples" / "ocr"
    tkb7_path = ocr_dir / "tkb7_chinh_thuc.txt"
    aft_xlsx_path = ROOT_DIR / "docs" / "samples" / "TKB TUẦN 13( BUỔI CHIỀU).xlsx"

    all_ocr_files = sorted(ocr_dir.glob("tkb*.txt"))
    parsed_tkb7 = parse_ocr_file(tkb7_path)
    homerooms = parse_homerooms_from_ocr(tkb7_path)

    all_classes: set[str] = set()
    all_subjects: set[str] = set()
    all_teachers: set[str] = set()
    teacher_subjects: set[tuple[str, str]] = set()
    tkb7_assignments: dict[tuple[str, str], str] = {}
    tkb7_req_counts: dict[tuple[str, str], int] = defaultdict(int)

    for f in all_ocr_files:
        p = parse_ocr_file(f)
        for e in p.entries:
            all_classes.add(e.class_name)
            all_subjects.add(e.subject_raw)
            if e.teacher_raw:
                all_teachers.add(e.teacher_raw)
                teacher_subjects.add((e.teacher_raw, e.subject_raw))

    for e in parsed_tkb7.entries:
        if e.teacher_raw:
            tkb7_assignments[(e.class_name, e.subject_raw)] = e.teacher_raw
            tkb7_req_counts[(e.class_name, e.subject_raw)] += 1

    with SessionLocal() as db:
        # Giữ lại users hiện có (admin...), xoá dữ liệu TKB/trường cũ để nạp sạch dữ liệu thật
        for model in (
            TimetableChangeLog,
            TimetableEntry,
            AfternoonRequest,
            SchoolWeekAssignment,
            SchoolWeekClassRequirement,
            TeacherWeekRule,
            SchoolWeekRule,
            ClassBlockedSlot,
            SchoolEvent,
            LessonGroupClass,
            LessonGroup,
            TeacherUnavailability,
            Assignment,
            ClassSubjectRequirement,
            TeacherSubject,
            Period,
            SchoolSessionWeekday,
            ScheduleSession,
            SchoolClass,
            Subject,
            Teacher,
            SchoolWeek,
        ):
            db.execute(delete(model))
        db.flush()

        # Đảm bảo tài khoản admin tồn tại
        admin = db.scalar(select(User).where(User.username == "admin"))
        if not admin:
            db.add(
                User(
                    username="admin",
                    password_hash=hash_password("AdminDemo@2026!"),
                    role="admin",
                    is_active=True,
                )
            )

        # Settings mặc định
        for k, v in {
            "active_weekdays": [2, 3, 4, 5, 6, 7],
            "max_consecutive_periods": 0,
            "enable_rooms": False,
            "require_unavailability_approval": False,
            "solver_timeout_seconds": 30,
        }.items():
            s_row = db.scalar(select(SystemSetting).where(SystemSetting.key == k))
            if s_row:
                s_row.value = v
            else:
                db.add(SystemSetting(key=k, value=v))

        # Sessions & Periods (Sáng 5 tiết đơn, Chiều 2 kíp 2 tiết: Tiết 1,2 & Tiết 3,4)
        s_morning = ScheduleSession(name="Sáng", order_index=1)
        s_afternoon = ScheduleSession(name="Chiều", order_index=2)
        db.add_all([s_morning, s_afternoon])
        db.flush()

        for wd in range(2, 8):
            db.add(SchoolSessionWeekday(session_id=s_morning.id, weekday=wd, is_active=True))
            db.add(SchoolSessionWeekday(session_id=s_afternoon.id, weekday=wd, is_active=True))

        morning_periods: dict[int, Period] = {}
        for idx in range(1, 6):
            p = Period(session_id=s_morning.id, index_in_session=idx, block_size=1)
            db.add(p)
            db.flush()
            morning_periods[idx] = p

        aft_p12 = Period(session_id=s_afternoon.id, index_in_session=1, block_size=2)
        aft_p34 = Period(session_id=s_afternoon.id, index_in_session=2, block_size=2)
        db.add_all([aft_p12, aft_p34])
        db.flush()

        # Teachers
        teacher_by_code: dict[str, Teacher] = {}
        for t_code in sorted(all_teachers):
            t = Teacher(
                code=t_code,
                full_name=t_code,
                max_periods_per_week=35,
                max_periods_per_day=8,
                is_active=True,
            )
            db.add(t)
            db.flush()
            teacher_by_code[t_code] = t

        # Subjects
        subj_by_name: dict[str, Subject] = {}
        for s_name in sorted(all_subjects):
            short_code, is_heavy = SUBJECT_CODE_MAP.get(s_name, (s_name[:12].upper(), False))
            s = Subject(
                code=short_code,
                name=s_name,
                is_heavy=is_heavy,
                is_active=True,
                auto_schedule=s_name not in {"GDTC", "GDQP"},
                allow_multi_class_same_slot=(s_name == "TN-HN"),
            )
            db.add(s)
            db.flush()
            subj_by_name[s_name] = s

        # TeacherSubject
        for t_code, s_name in sorted(teacher_subjects):
            db.add(
                TeacherSubject(
                    teacher_id=teacher_by_code[t_code].id,
                    subject_id=subj_by_name[s_name].id,
                )
            )

        # Classes
        class_by_name: dict[str, SchoolClass] = {}
        for c_name in sorted(all_classes):
            hr_code = homerooms.get(c_name)
            hr_id = teacher_by_code[hr_code].id if hr_code and hr_code in teacher_by_code else None
            c = SchoolClass(
                name=c_name,
                grade=c_name[:2],
                homeroom_teacher_id=hr_id,
                is_active=True,
            )
            db.add(c)
            db.flush()
            class_by_name[c_name] = c

        # Assignments & Morning Requirements from TKB 7 Chính thức
        for (c_name, s_name), t_code in sorted(tkb7_assignments.items()):
            db.add(
                Assignment(
                    class_id=class_by_name[c_name].id,
                    subject_id=subj_by_name[s_name].id,
                    teacher_id=teacher_by_code[t_code].id,
                )
            )
        for (c_name, s_name), cnt in sorted(tkb7_req_counts.items()):
            db.add(
                ClassSubjectRequirement(
                    class_id=class_by_name[c_name].id,
                    subject_id=subj_by_name[s_name].id,
                    periods_per_week=cnt,
                )
            )

        # Tuần 13 (30/11 -> 06/12/2026)
        w13 = SchoolWeek(
            year=2026,
            week_number=13,
            start_date=date(2026, 11, 30),
            end_date=date(2026, 12, 6),
        )
        db.add(w13)
        db.flush()

        # Import dữ liệu buổi chiều từ TKB TUẦN 13( BUỔI CHIỀU).xlsx
        wb = load_workbook(aft_xlsx_path, data_only=True)
        ws = wb.active
        # Cột thứ -> (weekday, period_obj)
        col_slot_map = {
            2: (2, aft_p12), 3: (2, aft_p34),
            4: (3, aft_p12), 5: (3, aft_p34),
            6: (4, aft_p12), 7: (4, aft_p34),
            8: (5, aft_p12), 9: (5, aft_p34),
            10: (6, aft_p12), 11: (6, aft_p34),
            12: (7, aft_p12), 13: (7, aft_p34),
        }

        # Sự kiện Thứ 5 Tiết 1,2: "Họp CB, cơ quan"
        db.add(
            SchoolEvent(
                school_week_id=w13.id,
                weekday=5,
                period_id=aft_p12.id,
                scope="school",
                title="Họp CB, cơ quan",
                is_blocking=True,
                block_auto=True,
            )
        )

        # Resolve short teacher name by class+subject or suffix match
        def resolve_teacher(c_name: str, s_name: str, t_short: str) -> Teacher:
            # 1. Exact code match
            if t_short in teacher_by_code:
                return teacher_by_code[t_short]
            # 2. Assigned teacher for this class & subject in TKB 7
            if (c_name, s_name) in tkb7_assignments:
                cand = tkb7_assignments[(c_name, s_name)]
                if cand == t_short or cand.endswith(t_short):
                    return teacher_by_code[cand]
            # 3. Any teacher assigned to this class whose code ends with t_short
            for (cn, _sn), tc in tkb7_assignments.items():
                if cn == c_name and tc.endswith(t_short):
                    return teacher_by_code[tc]
            # 4. Any teacher whose code ends with t_short
            matches = [t for code, t in teacher_by_code.items() if code.endswith(t_short)]
            if matches:
                return matches[0]
            # Fallback: create teacher
            t_new = Teacher(code=t_short, full_name=t_short, max_periods_per_week=35, max_periods_per_day=8, is_active=True)
            db.add(t_new)
            db.flush()
            teacher_by_code[t_short] = t_new
            return t_new

        req_added = 0
        blocked_added = 0
        for r in range(5, ws.max_row + 1):
            raw_row_label = ws.cell(r, 1).value
            if not raw_row_label:
                continue
            row_label = " ".join(str(raw_row_label).split()).strip()
            if row_label not in class_by_name:
                continue
            cls = class_by_name[row_label]
            for c_idx, (wd, p_obj) in col_slot_map.items():
                cell_val = ws.cell(r, c_idx).value
                if not cell_val:
                    continue
                txt = " ".join(str(cell_val).split()).strip()
                if not txt:
                    continue
                if txt.lower() == "x":
                    db.add(
                        ClassBlockedSlot(
                            school_week_id=w13.id,
                            class_id=cls.id,
                            weekday=wd,
                            period_id=p_obj.id,
                            reason="Chặn xếp buổi chiều (TKB 13)",
                        )
                    )
                    blocked_added += 1
                    continue
                parsed_cell = parse_afternoon_cell(txt)
                if not parsed_cell:
                    continue
                kind, subj_short, t_short, _ = parsed_cell
                s_name = AFTERNOON_SUBJ_ALIAS.get(subj_short, subj_short)
                if s_name not in subj_by_name:
                    continue
                subj = subj_by_name[s_name]
                tch = resolve_teacher(row_label, s_name, t_short)
                # Ensure TeacherSubject & SchoolWeekAssignment for afternoon
                exists_assign = db.scalar(
                    select(SchoolWeekAssignment).where(
                        SchoolWeekAssignment.school_week_id == w13.id,
                        SchoolWeekAssignment.class_id == cls.id,
                        SchoolWeekAssignment.subject_id == subj.id,
                        SchoolWeekAssignment.teacher_id == tch.id,
                    )
                )
                if not exists_assign:
                    db.add(
                        SchoolWeekAssignment(
                            school_week_id=w13.id,
                            class_id=cls.id,
                            subject_id=subj.id,
                            teacher_id=tch.id,
                            periods_quota=None,
                        )
                    )
                db.add(
                    AfternoonRequest(
                        school_week_id=w13.id,
                        class_id=cls.id,
                        subject_id=subj.id,
                        periods=2,
                        block_size=2,
                        kind=kind,
                        note=txt,
                    )
                )
                req_added += 1

        # Nhóm gộp khối 12 (Thứ 7 Tiết 1,2) theo file TKB 13 chiều
        group_defs = [
            ("Sinh(A1,2,3)", "Sinh học", "Huân", ["12A1", "12A2", "12A3"]),
            ("Sử(A4,5,6)", "Lịch sử", "Triển", ["12A4", "12A5", "12A6"]),
            ("KTPL(B1,2)", "GDKT-PL", "Đạt", ["12B1", "12B2"]),
            ("Anh(tất cả 12)", "Ngoại ngữ", "Nghĩa", [f"12A{i}" for i in range(1, 7)] + [f"12B{i}" for i in range(1, 7)]),
            ("Tin(12A1,B5)", "Tin học", "Hài", ["12A1", "12B5"]),
        ]
        for _g_name, s_name, t_short, c_list in group_defs:
            tch = resolve_teacher(c_list[0], s_name, t_short)
            lg = LessonGroup(
                school_week_id=w13.id,
                weekday=7,
                period_id=aft_p12.id,
                teacher_id=tch.id,
                subject_id=subj_by_name[s_name].id,
                kind="exam_prep",
            )
            db.add(lg)
            db.flush()
            for cn in c_list:
                db.add(LessonGroupClass(group_id=lg.id, class_id=class_by_name[cn].id))

        db.commit()
        print(
            f"Imported successfully: teachers={len(teacher_by_code)}, classes={len(class_by_name)}, "
            f"subjects={len(subj_by_name)}, assignments={len(tkb7_assignments)}, "
            f"w13_id={w13.id}, afternoon_requests={req_added}, blocked_slots={blocked_added}, lesson_groups={len(group_defs)}"
        )


if __name__ == "__main__":
    main()
