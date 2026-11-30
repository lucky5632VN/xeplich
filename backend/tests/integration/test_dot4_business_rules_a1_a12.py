from collections.abc import Generator
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import get_db
from app.core.security import hash_password
from app.main import create_app
from app.models import (
    Base,
    Period,
    ScheduleSession,
    SchoolClass,
    SchoolWeek,
    Subject,
    SystemSetting,
    Teacher,
    TeacherSubject,
    User,
)
from app.scheduler.afternoon import (
    AfternoonRequestItem,
    AfternoonSolverInput,
    solve_afternoon_requests_cpsat,
)
from app.scheduler.cpsat import (
    SolverAssignment,
    SolverClass,
    SolverInput,
    SolverPeriod,
    SolverRequirement,
    SolverSubject,
    SolverTeacher,
    SolverWeights,
    solve_timetable_cpsat,
)
from app.services.conflict_checker import (
    CandidateEntry,
    ClassInfo,
    ConflictConfig,
    ExistingEntry,
    PeriodInfo,
    SubjectInfo,
    TeacherInfo,
    check_timetable_conflicts,
)


@pytest.fixture()
def rules_env(tmp_path: Path) -> Generator[dict[str, object], None, None]:
    db_file = tmp_path / "test_rules_a1_a12.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_fk(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with session_local() as db:
        admin = User(
            username="admin_rules",
            password_hash=hash_password("AdminPass123!"),
            role="admin",
            is_active=True,
        )
        db.add(admin)
        db.add(SystemSetting(key="active_weekdays", value=[2, 3, 4]))

        s_morning = ScheduleSession(name="Sáng", order_index=1)
        c1 = SchoolClass(name="10A1", grade="10", is_active=True)
        c2 = SchoolClass(name="10A2", grade="10", is_active=True)
        sub_tnhn = Subject(code="TNHN", name="TN-HN", is_heavy=False, is_active=True, auto_schedule=True, allow_multi_class_same_slot=True)
        sub_toan = Subject(code="TOAN", name="Toán", is_heavy=True, is_active=True, auto_schedule=True, allow_multi_class_same_slot=False)
        sub_gdtc = Subject(code="GDTC", name="GDTC", is_heavy=False, is_active=True, auto_schedule=False, allow_multi_class_same_slot=False)
        t1 = Teacher(code="GV01", full_name="Giáo viên 01", max_periods_per_week=30, max_periods_per_day=5, is_active=True)
        t2 = Teacher(code="GV02", full_name="Giáo viên 02", max_periods_per_week=30, max_periods_per_day=5, is_active=True)
        w1 = SchoolWeek(year=2026, week_number=1, start_date=date(2026, 9, 7), end_date=date(2026, 9, 13))
        w2 = SchoolWeek(year=2026, week_number=2, start_date=date(2026, 9, 14), end_date=date(2026, 9, 20))
        db.add_all([s_morning, c1, c2, sub_tnhn, sub_toan, sub_gdtc, t1, t2, w1, w2])
        db.flush()

        periods = [
            Period(session_id=s_morning.id, index_in_session=i, block_size=1)
            for i in range(1, 6)
        ]
        db.add_all(periods)
        db.flush()
        for t in (t1, t2):
            for s in (sub_tnhn, sub_toan, sub_gdtc):
                db.add(TeacherSubject(teacher_id=t.id, subject_id=s.id))
        db.commit()
        ids = {
            "s_morning": s_morning.id,
            "periods": [p.id for p in periods],
            "c1": c1.id,
            "c2": c2.id,
            "sub_tnhn": sub_tnhn.id,
            "sub_toan": sub_toan.id,
            "sub_gdtc": sub_gdtc.id,
            "t1": t1.id,
            "t2": t2.id,
            "w1": w1.id,
            "w2": w2.id,
        }

    with TestClient(app) as client:
        tok = client.post("/api/v1/auth/login", json={"username": "admin_rules", "password": "AdminPass123!"}).json()["access_token"]
        yield {"client": client, "headers": {"Authorization": f"Bearer {tok}"}, "ids": ids, "session_local": session_local}

    app.dependency_overrides.clear()
    engine.dispose()


def test_A1_weekly_assignment_isolated_between_weeks(rules_env: dict[str, object]):
    client: TestClient = rules_env["client"]  # type: ignore[assignment]
    headers: dict[str, str] = rules_env["headers"]  # type: ignore[assignment]
    ids: dict[str, object] = rules_env["ids"]  # type: ignore[assignment]

    for w_id, t_id in ((ids["w1"], ids["t1"]), (ids["w2"], ids["t2"])):
        r_req = client.put(
            f"/api/v1/school-weeks/{w_id}/class-requirements",
            json=[{"class_id": ids["c1"], "subject_id": ids["sub_tnhn"], "periods": 1, "block_size": 1, "session": "morning", "kind": "normal"}],
            headers=headers,
        )
        assert r_req.status_code == 200, r_req.text
        r_asn = client.put(
            f"/api/v1/school-weeks/{w_id}/assignments",
            json=[{"class_id": ids["c1"], "subject_id": ids["sub_tnhn"], "teacher_id": t_id, "periods_quota": 1}],
            headers=headers,
        )
        assert r_asn.status_code == 200, r_asn.text

    res1 = client.post(f"/api/v1/school-weeks/{ids['w1']}/timetable/auto", json={"scope": "morning", "require_morning_full_grid": False}, headers=headers)
    res2 = client.post(f"/api/v1/school-weeks/{ids['w2']}/timetable/auto", json={"scope": "morning", "require_morning_full_grid": False}, headers=headers)
    assert res1.status_code == 200 and res2.status_code == 200

    tt1 = client.get(f"/api/v1/school-weeks/{ids['w1']}/timetable", headers=headers).json()
    tt2 = client.get(f"/api/v1/school-weeks/{ids['w2']}/timetable", headers=headers).json()
    assert len(tt1) == 1 and tt1[0]["teacher_id"] == ids["t1"]
    assert len(tt2) == 1 and tt2[0]["teacher_id"] == ids["t2"]


def test_A2_multi_class_allowed_only_mon_p1_and_with_flag():
    teachers = {1: TeacherInfo(1, "GV01", 30, 5, True)}
    classes = {1: ClassInfo(1, "10A1", True), 2: ClassInfo(2, "10A2", True)}
    subjects = {
        1: SubjectInfo(1, "TN-HN", True, allow_multi_class_same_slot=True),
        2: SubjectInfo(2, "Toán", True, allow_multi_class_same_slot=False),
    }
    periods = {
        1: PeriodInfo(1, session_id=1, index_in_session=1),
        2: PeriodInfo(2, session_id=1, index_in_session=2),
    }
    triples = {(1, 1, 1), (2, 1, 1), (1, 2, 1), (2, 2, 1)}
    cfg = ConflictConfig(active_weekdays=(2, 3))

    ok = check_timetable_conflicts(
        CandidateEntry(None, 1, 2, 1, 2, 1, 1),
        [ExistingEntry(10, 2, 1, 1, 1, 1)],
        teachers, classes, subjects, periods, [], triples, cfg,
    )
    assert not any(e.code == "TEACHER_CONFLICT" for e in ok.hard_errors)

    bad_p2 = check_timetable_conflicts(
        CandidateEntry(None, 1, 2, 2, 2, 1, 1),
        [ExistingEntry(11, 2, 2, 1, 1, 1)],
        teachers, classes, subjects, periods, [], triples, cfg,
    )
    assert any(e.code == "TEACHER_CONFLICT" for e in bad_p2.hard_errors)

    bad_d3 = check_timetable_conflicts(
        CandidateEntry(None, 1, 3, 1, 2, 1, 1),
        [ExistingEntry(12, 3, 1, 1, 1, 1)],
        teachers, classes, subjects, periods, [], triples, cfg,
    )
    assert any(e.code == "TEACHER_CONFLICT" for e in bad_d3.hard_errors)

    bad_noflag = check_timetable_conflicts(
        CandidateEntry(None, 1, 2, 1, 2, 2, 1),
        [ExistingEntry(13, 2, 1, 1, 2, 1)],
        teachers, classes, subjects, periods, [], triples, cfg,
    )
    assert any(e.code == "TEACHER_CONFLICT" for e in bad_noflag.hard_errors)


def test_A3_blocking_event_and_repair_only_moves_affected(rules_env: dict[str, object]):
    client: TestClient = rules_env["client"]  # type: ignore[assignment]
    headers: dict[str, str] = rules_env["headers"]  # type: ignore[assignment]
    ids: dict[str, object] = rules_env["ids"]  # type: ignore[assignment]

    client.put(
        f"/api/v1/school-weeks/{ids['w1']}/class-requirements",
        json=[{"class_id": ids["c1"], "subject_id": ids["sub_toan"], "periods": 2, "block_size": 1, "session": "morning", "kind": "normal"}],
        headers=headers,
    )
    client.put(
        f"/api/v1/school-weeks/{ids['w1']}/assignments",
        json=[{"class_id": ids["c1"], "subject_id": ids["sub_toan"], "teacher_id": ids["t1"], "periods_quota": 2}],
        headers=headers,
    )
    r_solve = client.post(f"/api/v1/school-weeks/{ids['w1']}/timetable/auto", json={"scope": "morning", "require_morning_full_grid": False}, headers=headers)
    assert r_solve.status_code == 200, r_solve.text
    before = client.get(f"/api/v1/school-weeks/{ids['w1']}/timetable", headers=headers).json()
    assert len(before) == 2

    target = before[0]
    r_ev = client.post(
        "/api/v1/school-events",
        json={
            "school_week_id": ids["w1"],
            "title": "Hoạt động ngoài trời",
            "weekday": target["weekday"],
            "period_id": target["period_id"],
            "scope": "school",
            "is_blocking": True,
            "block_auto": True,
        },
        headers=headers,
    )
    assert r_ev.status_code in (200, 201), r_ev.text

    r_repair = client.post(f"/api/v1/school-weeks/{ids['w1']}/timetable/auto", json={"scope": "morning", "mode": "repair", "require_morning_full_grid": False}, headers=headers)
    assert r_repair.status_code == 200, r_repair.text
    after = client.get(f"/api/v1/school-weeks/{ids['w1']}/timetable", headers=headers).json()
    assert len(after) == 2
    after_slots = {(e["weekday"], e["period_id"]) for e in after}
    assert (target["weekday"], target["period_id"]) not in after_slots
    assert (before[1]["weekday"], before[1]["period_id"]) in after_slots


def test_A4_non_auto_subject_requires_manual_lock(rules_env: dict[str, object]):
    client: TestClient = rules_env["client"]  # type: ignore[assignment]
    headers: dict[str, str] = rules_env["headers"]  # type: ignore[assignment]
    ids: dict[str, object] = rules_env["ids"]  # type: ignore[assignment]

    client.put(
        f"/api/v1/school-weeks/{ids['w1']}/class-requirements",
        json=[{"class_id": ids["c1"], "subject_id": ids["sub_gdtc"], "periods": 2, "block_size": 1, "session": "morning", "kind": "normal"}],
        headers=headers,
    )
    client.put(
        f"/api/v1/school-weeks/{ids['w1']}/assignments",
        json=[{"class_id": ids["c1"], "subject_id": ids["sub_gdtc"], "teacher_id": ids["t1"], "periods_quota": 2}],
        headers=headers,
    )
    r_fail = client.post(f"/api/v1/school-weeks/{ids['w1']}/timetable/auto", json={"scope": "morning", "require_morning_full_grid": False}, headers=headers)
    assert r_fail.status_code == 200
    body = r_fail.json()
    assert body["status"] == "INFEASIBLE"
    assert any("thiếu tiết xếp tay" in c.lower() for c in body["conflicts"])


def test_A5_no_distribution_rule_3_periods_same_day_valid():
    data = SolverInput(
        teachers=[SolverTeacher(id=1, full_name="GV01", max_periods_per_week=10, max_periods_per_day=5, is_active=True)],
        classes=[SolverClass(id=1, name="10A1", default_room_id=None, is_active=True)],
        subjects=[SolverSubject(id=1, name="Toán", is_heavy=True, is_active=True, auto_schedule=True)],
        periods=[SolverPeriod(id=i, session_id=1, session_order=1, index_in_session=i) for i in range(1, 4)],
        requirements=[SolverRequirement(class_id=1, subject_id=1, periods_per_week=3)],
        assignments=[SolverAssignment(class_id=1, subject_id=1, teacher_id=1, room_id=None, periods_per_week=3)],
        teacher_subject_pairs={(1, 1)},
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2],
        enable_rooms=False,
        max_consecutive_periods=0,
        allow_empty_morning_slots=True,
        enforce_max_2_same_subject_per_day=False,
    )
    out = solve_timetable_cpsat(data)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert len(out.entries) == 3
    assert len(out.conflicts) == 0


def test_A6_copy_requirements_from_previous_week(rules_env: dict[str, object]):
    client: TestClient = rules_env["client"]  # type: ignore[assignment]
    headers: dict[str, str] = rules_env["headers"]  # type: ignore[assignment]
    ids: dict[str, object] = rules_env["ids"]  # type: ignore[assignment]

    r_put = client.put(
        f"/api/v1/school-weeks/{ids['w1']}/class-requirements",
        json=[
            {"class_id": ids["c1"], "subject_id": ids["sub_toan"], "periods": 4, "block_size": 1, "session": "morning", "kind": "normal"},
            {"class_id": ids["c2"], "subject_id": ids["sub_tnhn"], "periods": 1, "block_size": 1, "session": "morning", "kind": "normal"},
        ],
        headers=headers,
    )
    assert r_put.status_code == 200, r_put.text
    src_before = client.get(f"/api/v1/school-weeks/{ids['w1']}/class-requirements", headers=headers).json()
    src_keys_before = sorted((r["class_id"], r["subject_id"], r["periods"], r["block_size"], r["session"], r["kind"]) for r in src_before)

    r_copy1 = client.post(
        f"/api/v1/school-weeks/{ids['w2']}/class-requirements/copy-from/{ids['w1']}",
        headers=headers,
    )
    assert r_copy1.status_code == 200, r_copy1.text
    dst_after_1 = client.get(f"/api/v1/school-weeks/{ids['w2']}/class-requirements", headers=headers).json()
    dst_keys_1 = sorted((r["class_id"], r["subject_id"], r["periods"], r["block_size"], r["session"], r["kind"]) for r in dst_after_1)
    assert dst_keys_1 == src_keys_before

    # Tuần nguồn không thay đổi
    src_after = client.get(f"/api/v1/school-weeks/{ids['w1']}/class-requirements", headers=headers).json()
    src_keys_after = sorted((r["class_id"], r["subject_id"], r["periods"], r["block_size"], r["session"], r["kind"]) for r in src_after)
    assert src_keys_after == src_keys_before

    # Sao chép hai lần liên tiếp không tạo dòng trùng
    r_copy2 = client.post(
        f"/api/v1/school-weeks/{ids['w2']}/class-requirements/copy-from/{ids['w1']}",
        headers=headers,
    )
    assert r_copy2.status_code == 200, r_copy2.text
    dst_after_2 = client.get(f"/api/v1/school-weeks/{ids['w2']}/class-requirements", headers=headers).json()
    assert len(dst_after_2) == len(dst_after_1)
    dst_keys_2 = sorted((r["class_id"], r["subject_id"], r["periods"], r["block_size"], r["session"], r["kind"]) for r in dst_after_2)
    assert dst_keys_2 == src_keys_before


def test_A7_teacher_week_rule_consecutive_off_by_default():
    data = SolverInput(
        teachers=[SolverTeacher(id=1, full_name="GV01", max_periods_per_week=10, max_periods_per_day=5, is_active=True, max_consecutive_periods=None)],
        classes=[SolverClass(id=1, name="10A1", default_room_id=None, is_active=True)],
        subjects=[SolverSubject(id=1, name="Toán", is_heavy=True, is_active=True, auto_schedule=True)],
        periods=[SolverPeriod(id=i, session_id=1, session_order=1, index_in_session=i) for i in range(1, 5)],
        requirements=[SolverRequirement(class_id=1, subject_id=1, periods_per_week=4)],
        assignments=[SolverAssignment(class_id=1, subject_id=1, teacher_id=1, room_id=None, periods_per_week=4)],
        teacher_subject_pairs={(1, 1)},
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2],
        enable_rooms=False,
        max_consecutive_periods=0,
        weights=SolverWeights(consecutive_penalty=0),
        allow_empty_morning_slots=True,
    )
    out = solve_timetable_cpsat(data)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert len(out.entries) == 4


def test_A8_multi_teacher_quotas_2_and_3_for_5_periods():
    data = SolverInput(
        teachers=[
            SolverTeacher(id=1, full_name="GV01", max_periods_per_week=10, max_periods_per_day=5, is_active=True),
            SolverTeacher(id=2, full_name="GV02", max_periods_per_week=10, max_periods_per_day=5, is_active=True),
        ],
        classes=[SolverClass(id=1, name="10A1", default_room_id=None, is_active=True)],
        subjects=[SolverSubject(id=1, name="GDĐP", is_heavy=False, is_active=True, auto_schedule=True)],
        periods=[SolverPeriod(id=i, session_id=1, session_order=1, index_in_session=i) for i in range(1, 6)],
        requirements=[SolverRequirement(class_id=1, subject_id=1, periods_per_week=5)],
        assignments=[
            SolverAssignment(class_id=1, subject_id=1, teacher_id=1, room_id=None, periods_quota=2),
            SolverAssignment(class_id=1, subject_id=1, teacher_id=2, room_id=None, periods_quota=3),
        ],
        teacher_subject_pairs={(1, 1), (2, 1)},
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2],
        enable_rooms=False,
        max_consecutive_periods=0,
        allow_empty_morning_slots=True,
    )
    out = solve_timetable_cpsat(data)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert len(out.entries) == 5
    assert sum(1 for e in out.entries if e.teacher_id == 1) == 2
    assert sum(1 for e in out.entries if e.teacher_id == 2) == 3


def test_A9_empty_slots_allowed_and_over_capacity_rejected():
    periods = [SolverPeriod(id=i, session_id=1, session_order=1, index_in_session=i) for i in range(1, 6)]
    teachers = [SolverTeacher(id=1, full_name="GV01", max_periods_per_week=30, max_periods_per_day=5, is_active=True)]
    classes = [SolverClass(id=1, name="10A1", default_room_id=None, is_active=True)]
    subjects = [SolverSubject(id=1, name="Toán", is_heavy=True, is_active=True, auto_schedule=True)]

    ok = solve_timetable_cpsat(
        SolverInput(
            teachers=teachers,
            classes=classes,
            subjects=subjects,
            periods=periods,
            requirements=[SolverRequirement(class_id=1, subject_id=1, periods_per_week=3)],
            assignments=[SolverAssignment(class_id=1, subject_id=1, teacher_id=1, room_id=None, periods_per_week=3)],
            teacher_subject_pairs={(1, 1)},
            locked_entries=[],
            unavailabilities=[],
            active_weekdays=[2],
            enable_rooms=False,
            max_consecutive_periods=0,
            allow_empty_morning_slots=True,
        )
    )
    assert ok.status in {"OPTIMAL", "FEASIBLE"}
    assert len(ok.entries) == 3

    bad = solve_timetable_cpsat(
        SolverInput(
            teachers=teachers,
            classes=classes,
            subjects=subjects,
            periods=periods,
            requirements=[SolverRequirement(class_id=1, subject_id=1, periods_per_week=6)],
            assignments=[SolverAssignment(class_id=1, subject_id=1, teacher_id=1, room_id=None, periods_per_week=6)],
            teacher_subject_pairs={(1, 1)},
            locked_entries=[],
            unavailabilities=[],
            active_weekdays=[2],
            enable_rooms=False,
            max_consecutive_periods=0,
            allow_empty_morning_slots=True,
        )
    )
    assert bad.status == "INFEASIBLE"
    assert len(bad.conflicts) > 0


def test_A10_afternoon_block_2_and_separate_makeup_extra():
    out = solve_afternoon_requests_cpsat(
        AfternoonSolverInput(
            teachers=[SolverTeacher(id=1, full_name="GV01", max_periods_per_week=30, max_periods_per_day=10, is_active=True)],
            classes=[SolverClass(id=1, name="10A1", default_room_id=None, is_active=True)],
            subjects=[SolverSubject(id=1, name="Toán", is_heavy=True, is_active=True, auto_schedule=True)],
            afternoon_periods=[
                SolverPeriod(id=10, session_id=2, session_order=2, index_in_session=1),
                SolverPeriod(id=11, session_id=2, session_order=2, index_in_session=2),
                SolverPeriod(id=12, session_id=2, session_order=2, index_in_session=3),
            ],
            requests=[
                AfternoonRequestItem(id=1, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="makeup"),
                AfternoonRequestItem(id=2, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="extra"),
            ],
            existing_entries=[],
            afternoon_weekdays=[2, 3],
        )
    )
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert set(out.placed_request_ids) == {1, 2}
    assert out.unplaced_request_ids == []
    assert len(out.entries) == 4
    by_day: dict[int, list[int]] = {}
    for e in out.entries:
        by_day.setdefault(e.weekday, []).append(e.period_id)
    assert len(by_day) == 2
    for pids in by_day.values():
        pids.sort()
        assert len(pids) == 2 and pids[1] - pids[0] == 1
