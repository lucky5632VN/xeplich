from datetime import date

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
from app.models.weekly_config import SchoolWeekRule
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


def _consec_setup():
    teachers = {1: TeacherInfo(1, "GV01", 30, 10, True)}
    classes = {1: ClassInfo(1, "10A1", True), 2: ClassInfo(2, "10A2", True)}
    subjects = {
        1: SubjectInfo(1, "Toán", True, allow_multi_class_same_slot=False),
        2: SubjectInfo(2, "TN-HN", True, allow_multi_class_same_slot=True),
    }
    periods = {
        1: PeriodInfo(1, session_id=1, index_in_session=1),
        2: PeriodInfo(2, session_id=1, index_in_session=2),
        3: PeriodInfo(3, session_id=1, index_in_session=3),
        4: PeriodInfo(4, session_id=1, index_in_session=4),
        5: PeriodInfo(5, session_id=1, index_in_session=5),
        6: PeriodInfo(6, session_id=2, index_in_session=1),
        7: PeriodInfo(7, session_id=2, index_in_session=2),
    }
    triples = {(1, 1, 1), (2, 1, 1), (1, 2, 1), (2, 2, 1)}
    cfg = ConflictConfig(max_consecutive_periods=2, active_weekdays=(2,))
    return teachers, classes, subjects, periods, triples, cfg


def test_max_consecutive_3_in_session_triggers_warning():
    teachers, classes, subjects, periods, triples, cfg = _consec_setup()
    res = check_timetable_conflicts(
        CandidateEntry(None, 1, 2, 3, 1, 1, 1),
        [ExistingEntry(1, 2, 1, 1, 1, 1), ExistingEntry(2, 2, 2, 1, 1, 1)],
        teachers, classes, subjects, periods, [], triples, cfg,
    )
    assert any(w.code == "EXCEEDS_MAX_CONSECUTIVE_PERIODS" for w in res.soft_warnings)


def test_max_consecutive_broken_by_gap_no_warning():
    teachers, classes, subjects, periods, triples, cfg = _consec_setup()
    # Periods 1, 2, (gap at 3), 4 -> max run = 2 <= 2
    res = check_timetable_conflicts(
        CandidateEntry(None, 1, 2, 4, 1, 1, 1),
        [ExistingEntry(1, 2, 1, 1, 1, 1), ExistingEntry(2, 2, 2, 1, 1, 1)],
        teachers, classes, subjects, periods, [], triples, cfg,
    )
    assert not any(w.code == "EXCEEDS_MAX_CONSECUTIVE_PERIODS" for w in res.soft_warnings)


def test_max_consecutive_across_lunch_not_counted():
    teachers, classes, subjects, periods, triples, cfg = _consec_setup()
    # Morning periods 4, 5 and afternoon period 6 -> max run in each session is 2 <= 2
    res = check_timetable_conflicts(
        CandidateEntry(None, 1, 2, 6, 1, 1, 1),
        [ExistingEntry(1, 2, 4, 1, 1, 1), ExistingEntry(2, 2, 5, 1, 1, 1)],
        teachers, classes, subjects, periods, [], triples, cfg,
    )
    assert not any(w.code == "EXCEEDS_MAX_CONSECUTIVE_PERIODS" for w in res.soft_warnings)


def test_max_consecutive_a2_multi_class_same_slot_counted_once():
    teachers, classes, subjects, periods, triples, cfg = _consec_setup()
    # Teacher teaches 2 classes at (weekday=2, period=1) (A2) + 1 class at period 2 -> total 2 consecutive periods, NOT 3!
    res = check_timetable_conflicts(
        CandidateEntry(None, 1, 2, 2, 1, 1, 1),
        [ExistingEntry(1, 2, 1, 1, 2, 1), ExistingEntry(2, 2, 1, 2, 2, 1)],
        teachers, classes, subjects, periods, [], triples, cfg,
    )
    assert not any(w.code == "EXCEEDS_MAX_CONSECUTIVE_PERIODS" for w in res.soft_warnings)

    # Same in CP-SAT: max_consecutive=2, A2 at Mon P1 (2 classes) + P2 (1 class) -> 0 penalty!
    out = solve_timetable_cpsat(
        SolverInput(
            teachers=[SolverTeacher(id=1, full_name="GV01", max_periods_per_week=10, max_periods_per_day=5, is_active=True)],
            classes=[SolverClass(id=1, name="10A1", default_room_id=None, is_active=True), SolverClass(id=2, name="10A2", default_room_id=None, is_active=True)],
            subjects=[SolverSubject(id=1, name="Toán", is_heavy=True, is_active=True), SolverSubject(id=2, name="TN-HN", is_heavy=False, is_active=True, allow_multi_class_same_slot=True)],
            periods=[SolverPeriod(id=1, session_id=1, session_order=1, index_in_session=1), SolverPeriod(id=2, session_id=1, session_order=1, index_in_session=2)],
            requirements=[SolverRequirement(1, 2, 1), SolverRequirement(2, 2, 1), SolverRequirement(1, 1, 1)],
            assignments=[
                SolverAssignment(1, 2, 1, None, periods_per_week=1),
                SolverAssignment(2, 2, 1, None, periods_per_week=1),
                SolverAssignment(1, 1, 1, None, periods_per_week=1),
            ],
            teacher_subject_pairs={(1, 1), (1, 2)},
            locked_entries=[],
            unavailabilities=[],
            active_weekdays=[2],
            enable_rooms=False,
            max_consecutive_periods=2,
            weights=SolverWeights(consecutive_penalty=50, same_session_penalty=0, class_gap_penalty=0),
            allow_empty_morning_slots=True,
        )
    )
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert len(out.entries) == 3


def test_A2_weekly_override_via_school_week_rules_and_two_path_parity(tmp_path):
    db_file = tmp_path / "test_a2_override.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False}, future=True)

    @event.listens_for(engine, "connect")
    def _set_fk(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    app = create_app()

    def override_get_db():
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with session_local() as db:
        admin = User(username="admin_a2", password_hash=hash_password("AdminPass123!"), role="admin", is_active=True)
        db.add(admin)
        db.add(SystemSetting(key="active_weekdays", value=[2]))
        sess = ScheduleSession(name="Sáng", order_index=1)
        c1 = SchoolClass(name="10A1", grade="10", is_active=True)
        c2 = SchoolClass(name="10A2", grade="10", is_active=True)
        # Subject has allow_multi_class_same_slot=False globally!
        sub = Subject(code="TNHN", name="TN-HN", is_heavy=False, is_active=True, auto_schedule=True, allow_multi_class_same_slot=False)
        t1 = Teacher(code="GV01", full_name="Giáo viên 01", max_periods_per_week=30, max_periods_per_day=5, is_active=True)
        w1 = SchoolWeek(year=2026, week_number=10, start_date=date(2026, 11, 9), end_date=date(2026, 11, 15))
        db.add_all([sess, c1, c2, sub, t1, w1])
        db.flush()
        p1 = Period(session_id=sess.id, index_in_session=1, block_size=1)
        db.add(p1)
        db.flush()
        db.add(TeacherSubject(teacher_id=t1.id, subject_id=sub.id))
        # Override in week 10: allow_multi_class_same_slot = True for sub.id
        db.add(SchoolWeekRule(school_week_id=w1.id, rule_key="allow_multi_class_same_slot_overrides", value={str(sub.id): True}, scope_type="school"))
        db.commit()
        ids = {"w1": w1.id, "c1": c1.id, "c2": c2.id, "sub": sub.id, "t1": t1.id, "p1": p1.id}

    with TestClient(app) as client:
        tok = client.post("/api/v1/auth/login", json={"username": "admin_a2", "password": "AdminPass123!"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {tok}"}

        client.put(
            f"/api/v1/school-weeks/{ids['w1']}/class-requirements",
            json=[
                {"class_id": ids["c1"], "subject_id": ids["sub"], "periods": 1, "block_size": 1, "session": "morning", "kind": "normal"},
                {"class_id": ids["c2"], "subject_id": ids["sub"], "periods": 1, "block_size": 1, "session": "morning", "kind": "normal"},
            ],
            headers=headers,
        )
        client.put(
            f"/api/v1/school-weeks/{ids['w1']}/assignments",
            json=[
                {"class_id": ids["c1"], "subject_id": ids["sub"], "teacher_id": ids["t1"], "periods_quota": 1},
                {"class_id": ids["c2"], "subject_id": ids["sub"], "teacher_id": ids["t1"], "periods_quota": 1},
            ],
            headers=headers,
        )
        res = client.post(f"/api/v1/school-weeks/{ids['w1']}/timetable/auto", json={"scope": "morning", "require_morning_full_grid": False}, headers=headers)
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["status"] in {"OPTIMAL", "FEASIBLE"}
        assert len(data["entries"]) == 2
        assert all(e["weekday"] == 2 and e["period_id"] == ids["p1"] for e in data["entries"])

    with session_local() as db:
        from app.models.timetable import TimetableEntry

        rows = db.query(TimetableEntry).filter_by(school_week_id=ids["w1"]).all()
        assert len(rows) == 2 and all(r.allow_multi_class_slot for r in rows)

    app.dependency_overrides.clear()
    engine.dispose()


def test_A2_solver_and_conflict_checker_identical_decisions():
    teachers = [SolverTeacher(id=1, full_name="GV01", max_periods_per_week=30, max_periods_per_day=5, is_active=True)]
    classes = [SolverClass(id=1, name="10A1", default_room_id=None, is_active=True), SolverClass(id=2, name="10A2", default_room_id=None, is_active=True)]
    cc_teachers = {1: TeacherInfo(1, "GV01", 30, 5, True)}
    cc_classes = {1: ClassInfo(1, "10A1", True), 2: ClassInfo(2, "10A2", True)}
    cc_triples = {(1, 1, 1), (2, 1, 1)}

    for allow_flag, wd, p_idx, expected_ok in [
        (True, 2, 1, True),
        (True, 2, 2, False),
        (True, 3, 1, False),
        (False, 2, 1, False),
    ]:
        # 1) Solver decision on single-slot grid (wd, p_idx)
        out = solve_timetable_cpsat(
            SolverInput(
                teachers=teachers,
                classes=classes,
                subjects=[SolverSubject(id=1, name="TN-HN", is_heavy=False, is_active=True, allow_multi_class_same_slot=allow_flag)],
                periods=[SolverPeriod(id=1, session_id=1, session_order=1, index_in_session=p_idx)],
                requirements=[SolverRequirement(1, 1, 1), SolverRequirement(2, 1, 1)],
                assignments=[SolverAssignment(1, 1, 1, None, periods_per_week=1), SolverAssignment(2, 1, 1, None, periods_per_week=1)],
                teacher_subject_pairs={(1, 1)},
                locked_entries=[],
                unavailabilities=[],
                active_weekdays=[wd],
                enable_rooms=False,
                max_consecutive_periods=0,
                allow_empty_morning_slots=True,
            )
        )
        solver_ok = out.status in {"OPTIMAL", "FEASIBLE"}

        # 2) Conflict checker decision on same slot
        cc_res = check_timetable_conflicts(
            CandidateEntry(None, 1, wd, 1, 2, 1, 1),
            [ExistingEntry(10, wd, 1, 1, 1, 1)],
            cc_teachers,
            cc_classes,
            {1: SubjectInfo(1, "TN-HN", True, allow_multi_class_same_slot=allow_flag)},
            {1: PeriodInfo(1, session_id=1, index_in_session=p_idx)},
            [],
            cc_triples,
            ConflictConfig(active_weekdays=(wd,)),
        )
        cc_ok = not cc_res.has_hard_errors
        assert solver_ok is expected_ok
        assert cc_ok is expected_ok
        assert solver_ok == cc_ok
