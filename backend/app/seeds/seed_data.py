import argparse
from datetime import date, time, timedelta
import os
import secrets

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import (
    Assignment,
    ClassSubjectRequirement,
    Period,
    Room,
    ScheduleSession,
    SchoolClass,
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
from app.scheduler.cpsat import (
    SolverAssignment,
    SolverClass,
    SolverInput,
    SolverPeriod,
    SolverRequirement,
    SolverSubject,
    SolverTeacher,
    SolverUnavailability,
    solve_timetable_cpsat,
)


def _nearest_monday(today: date) -> date:
    return today - timedelta(days=today.weekday())


def seed_all(db: Session, *, reset: bool = False, admin_password: str | None = None) -> dict[str, object]:
    """Tạo dữ liệu giả mẫu phục vụ demo (idempotent hoặc reset hoàn toàn)."""
    resolved_admin_password = admin_password or os.environ.get("SEED_ADMIN_PASSWORD")
    if not resolved_admin_password:
        raise RuntimeError(
            "Thiếu biến môi trường SEED_ADMIN_PASSWORD. Hãy cấu hình trong .env trước khi chạy seed."
        )

    if reset:
        for model in (
            TimetableChangeLog,
            TimetableEntry,
            TeacherUnavailability,
            Assignment,
            ClassSubjectRequirement,
            TeacherSubject,
            User,
            SchoolClass,
            Period,
            ScheduleSession,
            SchoolWeek,
            Room,
            Subject,
            Teacher,
            SystemSetting,
        ):
            db.execute(delete(model))
        db.commit()

    # 1. System settings mặc định
    defaults = {
        "active_weekdays": [2, 3, 4, 5, 6, 7],
        "max_consecutive_periods": 3,
        "enable_rooms": False,
        "require_unavailability_approval": False,
        "solver_timeout_seconds": 30,
    }
    for k, v in defaults.items():
        if db.execute(select(SystemSetting).where(SystemSetting.key == k)).scalar_one_or_none() is None:
            db.add(SystemSetting(key=k, value=v))

    # 2. Buổi học & Tiết học (2 buổi × 5 tiết)
    sessions_spec = [("Sáng", 1, 7), ("Chiều", 2, 13)]
    sessions_by_order: dict[int, ScheduleSession] = {}
    all_periods: list[Period] = []
    for name, order_idx, base_hour in sessions_spec:
        sess = db.execute(select(ScheduleSession).where(ScheduleSession.order_index == order_idx)).scalar_one_or_none()
        if sess is None:
            sess = ScheduleSession(name=name, order_index=order_idx)
            db.add(sess)
            db.flush()
        sessions_by_order[order_idx] = sess

        for idx in range(1, 6):
            p = db.execute(
                select(Period).where(Period.session_id == sess.id, Period.index_in_session == idx)
            ).scalar_one_or_none()
            if p is None:
                start_h = base_hour + (idx - 1)
                p = Period(
                    session_id=sess.id,
                    index_in_session=idx,
                    start_time=time(start_h, 0),
                    end_time=time(start_h, 45),
                )
                db.add(p)
                db.flush()
            all_periods.append(p)

    # 3. Phòng học mẫu (tuỳ chọn)
    for r_name, cap, r_type in [("P.Tin 01", 40, "lab"), ("P.101", 40, "normal"), ("P.102", 40, "normal")]:
        if db.execute(select(Room).where(Room.name == r_name)).scalar_one_or_none() is None:
            db.add(Room(name=r_name, capacity=cap, room_type=r_type, is_active=True))

    # 4. 6 Môn học
    subjects_spec = [
        ("TOAN", "Toán", False, None, True),
        ("VAN", "Ngữ văn", False, None, True),
        ("ANH", "Tiếng Anh", False, None, False),
        ("TIN", "Tin học", True, "lab", False),
        ("KHTN", "Khoa học", False, None, False),
        ("LSDL", "Lịch sử - Địa lý", False, None, False),
    ]
    subjects_by_code: dict[str, Subject] = {}
    for code, name, req_room, r_type, heavy in subjects_spec:
        subj = db.execute(select(Subject).where(Subject.code == code)).scalar_one_or_none()
        if subj is None:
            subj = Subject(
                code=code,
                name=name,
                requires_special_room=req_room,
                special_room_type=r_type,
                is_heavy=heavy,
                is_active=True,
            )
            db.add(subj)
            db.flush()
        subjects_by_code[code] = subj

    # 5. 10 Giáo viên giả
    teachers_spec = [
        ("GV01", "Nguyễn Minh An", 24, 6, ["TOAN", "TIN"]),
        ("GV02", "Trần Thu Bình", 24, 6, ["TOAN"]),
        ("GV03", "Lê Hoàng Cường", 24, 6, ["VAN"]),
        ("GV04", "Phạm Lan Dung", 24, 6, ["VAN", "LSDL"]),
        ("GV05", "Hoàng Quốc Đạt", 24, 6, ["ANH"]),
        ("GV06", "Vũ Thị Em", 24, 6, ["ANH", "TIN"]),
        ("GV07", "Đặng Văn Giang", 24, 6, ["KHTN"]),
        ("GV08", "Bùi Ngọc Hà", 24, 6, ["KHTN", "TOAN"]),
        ("GV09", "Đỗ Thanh Hùng", 24, 6, ["LSDL"]),
        ("GV10", "Ngô Mỹ Linh", 24, 6, ["TIN", "KHTN"]),
    ]
    teachers_by_code: dict[str, Teacher] = {}
    for code, full_name, max_w, max_d, subj_codes in teachers_spec:
        t = db.execute(select(Teacher).where(Teacher.code == code)).scalar_one_or_none()
        if t is None:
            t = Teacher(
                code=code,
                full_name=full_name,
                max_periods_per_week=max_w,
                max_periods_per_day=max_d,
                is_active=True,
            )
            db.add(t)
            db.flush()
        teachers_by_code[code] = t
        for sc in subj_codes:
            s = subjects_by_code[sc]
            if db.get(TeacherSubject, (t.id, s.id)) is None:
                db.add(TeacherSubject(teacher_id=t.id, subject_id=s.id))

    # 6. 8 Lớp học (2 khối × 4 lớp)
    classes_spec = [
        ("6A1", "6", "GV01"), ("6A2", "6", "GV03"), ("6A3", "6", "GV05"), ("6A4", "6", "GV07"),
        ("7A1", "7", "GV02"), ("7A2", "7", "GV04"), ("7A3", "7", "GV06"), ("7A4", "7", "GV08"),
    ]
    classes_by_name: dict[str, SchoolClass] = {}
    for c_name, grade, hr_code in classes_spec:
        cls = db.execute(select(SchoolClass).where(SchoolClass.name == c_name)).scalar_one_or_none()
        if cls is None:
            cls = SchoolClass(
                name=c_name,
                grade=grade,
                homeroom_teacher_id=teachers_by_code[hr_code].id,
                is_active=True,
            )
            db.add(cls)
            db.flush()
        classes_by_name[c_name] = cls

    # 7. Yêu cầu môn & Phân công (tổng 20 tiết/lớp × 8 lớp = 160 tiết)
    req_per_class = {"TOAN": 4, "VAN": 4, "ANH": 3, "TIN": 2, "KHTN": 4, "LSDL": 3}
    assignment_matrix: dict[str, dict[str, str]] = {
        "6A1": {"TOAN": "GV01", "VAN": "GV03", "ANH": "GV05", "TIN": "GV01", "KHTN": "GV07", "LSDL": "GV09"},
        "6A2": {"TOAN": "GV01", "VAN": "GV03", "ANH": "GV05", "TIN": "GV06", "KHTN": "GV07", "LSDL": "GV09"},
        "6A3": {"TOAN": "GV02", "VAN": "GV03", "ANH": "GV05", "TIN": "GV06", "KHTN": "GV08", "LSDL": "GV04"},
        "6A4": {"TOAN": "GV02", "VAN": "GV04", "ANH": "GV06", "TIN": "GV10", "KHTN": "GV08", "LSDL": "GV09"},
        "7A1": {"TOAN": "GV02", "VAN": "GV03", "ANH": "GV05", "TIN": "GV10", "KHTN": "GV07", "LSDL": "GV09"},
        "7A2": {"TOAN": "GV01", "VAN": "GV04", "ANH": "GV06", "TIN": "GV01", "KHTN": "GV07", "LSDL": "GV04"},
        "7A3": {"TOAN": "GV02", "VAN": "GV04", "ANH": "GV05", "TIN": "GV10", "KHTN": "GV10", "LSDL": "GV09"},
        "7A4": {"TOAN": "GV08", "VAN": "GV03", "ANH": "GV06", "TIN": "GV06", "KHTN": "GV08", "LSDL": "GV04"},
    }
    for c_name, cls in classes_by_name.items():
        for sc, p_cnt in req_per_class.items():
            s = subjects_by_code[sc]
            if db.get(ClassSubjectRequirement, (cls.id, s.id)) is None:
                db.add(ClassSubjectRequirement(class_id=cls.id, subject_id=s.id, periods_per_week=p_cnt))
            t = teachers_by_code[assignment_matrix[c_name][sc]]
            existing_a = db.execute(
                select(Assignment).where(Assignment.class_id == cls.id, Assignment.subject_id == s.id)
            ).scalar_one_or_none()
            if existing_a is None:
                db.add(Assignment(class_id=cls.id, subject_id=s.id, teacher_id=t.id))

    # 8. Lịch bận mẫu cho 2 GV (tiết 5 chiều thứ 7 & thứ 4)
    p_afternoon_5 = next(
        p for p in all_periods if p.session_id == sessions_by_order[2].id and p.index_in_session == 5
    )
    for t_code, wd, reason in [("GV01", 7, "Sinh hoạt chuyên môn"), ("GV02", 4, "Công tác đoàn thể")]:
        t_id = teachers_by_code[t_code].id
        exists_u = db.execute(
            select(TeacherUnavailability).where(
                TeacherUnavailability.teacher_id == t_id,
                TeacherUnavailability.weekday == wd,
                TeacherUnavailability.period_id == p_afternoon_5.id,
            )
        ).scalar_one_or_none()
        if exists_u is None:
            db.add(
                TeacherUnavailability(
                    teacher_id=t_id,
                    weekday=wd,
                    period_id=p_afternoon_5.id,
                    reason=reason,
                    status="approved",
                )
            )

    # 9. Tuần trước & Tuần hiện tại
    curr_monday = _nearest_monday(date.today())
    prev_monday = curr_monday - timedelta(days=7)
    prev_iso = prev_monday.isocalendar()
    curr_iso = curr_monday.isocalendar()

    def _get_or_create_week(mon: date, yr: int, wk_num: int) -> SchoolWeek:
        wk = db.execute(
            select(SchoolWeek).where(SchoolWeek.year == yr, SchoolWeek.week_number == wk_num)
        ).scalar_one_or_none()
        if wk is None:
            wk = SchoolWeek(year=yr, week_number=wk_num, start_date=mon, end_date=mon + timedelta(days=6))
            db.add(wk)
            db.flush()
        return wk

    prev_week = _get_or_create_week(prev_monday, prev_iso.year, prev_iso.week)
    curr_week = _get_or_create_week(curr_monday, curr_iso.year, curr_iso.week)

    # Xếp sẵn TKB tuần trước bằng CP-SAT nếu tuần trước chưa có tiết nào
    existing_prev = db.execute(
        select(TimetableEntry).where(TimetableEntry.school_week_id == prev_week.id)
    ).scalars().first()
    if existing_prev is None:
        solver_out = solve_timetable_cpsat(
            SolverInput(
                teachers=[
                    SolverTeacher(t.id, t.full_name, t.max_periods_per_week, t.max_periods_per_day, t.is_active)
                    for t in teachers_by_code.values()
                ],
                classes=[SolverClass(c.id, c.name, c.default_room_id, c.is_active) for c in classes_by_name.values()],
                subjects=[SolverSubject(s.id, s.name, s.is_heavy, s.is_active) for s in subjects_by_code.values()],
                periods=[
                    SolverPeriod(p.id, p.session_id, 1 if p.session_id == sessions_by_order[1].id else 2, p.index_in_session)
                    for p in all_periods
                ],
                requirements=[
                    SolverRequirement(r.class_id, r.subject_id, r.periods_per_week)
                    for r in db.execute(select(ClassSubjectRequirement)).scalars().all()
                ],
                assignments=[
                    SolverAssignment(a.class_id, a.subject_id, a.teacher_id, a.room_id)
                    for a in db.execute(select(Assignment)).scalars().all()
                ],
                teacher_subject_pairs={
                    (ts.teacher_id, ts.subject_id) for ts in db.execute(select(TeacherSubject)).scalars().all()
                },
                locked_entries=[],
                unavailabilities=[],
                active_weekdays=[2, 3, 4, 5, 6, 7],
                enable_rooms=False,
                max_consecutive_periods=3,
                timeout_seconds=15,
            )
        )
        for gen in solver_out.entries:
            db.add(
                TimetableEntry(
                    school_week_id=prev_week.id,
                    weekday=gen.weekday,
                    period_id=gen.period_id,
                    class_id=gen.class_id,
                    subject_id=gen.subject_id,
                    teacher_id=gen.teacher_id,
                    room_id=gen.room_id,
                    is_locked=False,
                )
            )

    # 10. Tài khoản Admin & 10 tài khoản GV
    created_teacher_passwords: dict[str, str] = {}
    if db.execute(select(User).where(User.username == "admin")).scalar_one_or_none() is None:
        db.add(
            User(
                username="admin",
                password_hash=hash_password(resolved_admin_password),
                role="admin",
                teacher_id=None,
                is_active=True,
            )
        )

    for code, t in teachers_by_code.items():
        uname = code.lower()
        if db.execute(select(User).where(User.username == uname)).scalar_one_or_none() is None:
            raw_pwd = secrets.token_urlsafe(8)
            created_teacher_passwords[uname] = raw_pwd
            db.add(
                User(
                    username=uname,
                    password_hash=hash_password(raw_pwd),
                    role="teacher",
                    teacher_id=t.id,
                    is_active=True,
                )
            )

    db.commit()
    return {
        "prev_week_id": prev_week.id,
        "curr_week_id": curr_week.id,
        "created_teacher_passwords": created_teacher_passwords,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed dữ liệu mẫu cho hệ thống TKB.")
    parser.add_argument("--reset", action="store_true", help="Xoá dữ liệu cũ và tạo lại từ đầu.")
    args = parser.parse_args()

    with SessionLocal() as db:
        result = seed_all(db, reset=args.reset)
        print(f"Seed hoàn tất! Tuần trước ID={result['prev_week_id']}, Tuần hiện tại ID={result['curr_week_id']}")
        pwds: dict[str, str] = result["created_teacher_passwords"]  # type: ignore[assignment]
        if pwds:
            print("Mật khẩu tài khoản giáo viên mới tạo (chỉ hiển thị 1 lần):")
            for uname, pwd in pwds.items():
                print(f"  - {uname}: {pwd}")
        else:
            print("Các tài khoản giáo viên đã tồn tại từ trước.")


if __name__ == "__main__":
    main()

