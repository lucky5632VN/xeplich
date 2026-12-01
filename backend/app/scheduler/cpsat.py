from collections import defaultdict
from dataclasses import dataclass, field
import time as time_mod

from ortools.sat.python import cp_model

from app.services.conflict_checker import is_a2_multi_class_allowed


@dataclass(frozen=True)
class SolverTeacher:
    id: int
    full_name: str
    max_periods_per_week: int
    max_periods_per_day: int
    is_active: bool
    max_consecutive_periods: int | None = None
    reduction_periods: int = 0
    avoid_first_period: bool = False
    avoid_morning_last_and_afternoon_first: bool = False


@dataclass(frozen=True)
class SolverClass:
    id: int
    name: str
    default_room_id: int | None
    is_active: bool


@dataclass(frozen=True)
class SolverSubject:
    id: int
    name: str
    is_heavy: bool
    is_active: bool
    auto_schedule: bool = True
    allow_multi_class_same_slot: bool = False


@dataclass(frozen=True)
class SolverPeriod:
    id: int
    session_id: int
    session_order: int
    index_in_session: int
    block_size: int = 1


@dataclass(frozen=True)
class SolverRequirement:
    class_id: int
    subject_id: int
    periods_per_week: int


@dataclass(frozen=True)
class SolverAssignment:
    class_id: int
    subject_id: int
    teacher_id: int
    room_id: int | None
    periods_per_week: int | None = None
    periods_quota: int | None = None


@dataclass(frozen=True)
class SolverLockedEntry:
    weekday: int
    period_id: int
    class_id: int
    subject_id: int
    teacher_id: int
    room_id: int | None


@dataclass(frozen=True)
class SolverUnavailability:
    teacher_id: int
    weekday: int
    period_id: int | None


@dataclass(frozen=True)
class SolverBlockedSlot:
    class_id: int
    weekday: int
    period_id: int


@dataclass(frozen=True)
class SolverSchoolEvent:
    weekday: int
    period_id: int
    scope: str  # 'school' | 'class'
    class_id: int | None
    is_blocking: bool = True
    block_auto: bool = True


@dataclass(frozen=True)
class SolverLessonGroup:
    id: int
    class_ids: tuple[int, ...]
    subject_id: int
    teacher_id: int
    periods_per_week: int = 1
    session_id: int | None = None


@dataclass(frozen=True)
class SolverWeights:
    same_session_penalty: int = 10
    consecutive_penalty: int = 8
    heavy_afternoon_penalty: int = 3
    class_gap_penalty: int = 2
    repair_change_penalty: int = 20


@dataclass(frozen=True)
class SolverInput:
    teachers: list[SolverTeacher]
    classes: list[SolverClass]
    subjects: list[SolverSubject]
    periods: list[SolverPeriod]
    requirements: list[SolverRequirement]
    assignments: list[SolverAssignment]
    teacher_subject_pairs: set[tuple[int, int]]  # (teacher_id, subject_id)
    locked_entries: list[SolverLockedEntry]
    unavailabilities: list[SolverUnavailability]
    active_weekdays: list[int]
    enable_rooms: bool
    max_consecutive_periods: int
    timeout_seconds: int = 30
    weights: SolverWeights = field(default_factory=SolverWeights)
    session_weekdays: dict[int, list[int]] | None = None
    blocked_slots: list[SolverBlockedSlot] = field(default_factory=list)
    school_events: list[SolverSchoolEvent] = field(default_factory=list)
    lesson_groups: list[SolverLessonGroup] = field(default_factory=list)
    morning_session_id: int | None = None
    require_morning_full_grid: bool = False
    mode: str = "full"  # 'full' | 'repair'
    base_entries: list[SolverLockedEntry] = field(default_factory=list)
    reference_entries: list[SolverLockedEntry] = field(default_factory=list)
    reference_weight: int = 0
    enforce_max_2_same_subject_per_day: bool = False
    forbidden_subject_periods: dict[int, set[int]] = field(default_factory=dict)
    is_holiday_week: bool = False
    allow_empty_morning_slots: bool = False


@dataclass(frozen=True)
class GeneratedEntry:
    weekday: int
    period_id: int
    class_id: int
    subject_id: int
    teacher_id: int
    room_id: int | None
    lesson_group_id: int | None = None
    allow_multi_class_slot: bool = False


@dataclass(frozen=True)
class SolverOutput:
    status: str  # OPTIMAL | FEASIBLE | INFEASIBLE
    solve_time_seconds: float
    entries: list[GeneratedEntry]
    conflicts: list[str]
    diff: list[dict] = field(default_factory=list)


def _allowed_weekdays_for_session(data: SolverInput, session_id: int) -> list[int]:
    if data.session_weekdays and session_id in data.session_weekdays:
        return data.session_weekdays[session_id]
    return data.active_weekdays


def _build_blocked_and_event_sets(
    data: SolverInput,
) -> tuple[set[tuple[int, int, int]], set[tuple[int, int]]]:
    class_blocked: set[tuple[int, int, int]] = {
        (b.class_id, b.weekday, b.period_id) for b in data.blocked_slots
    }
    school_blocked: set[tuple[int, int]] = set()
    for ev in data.school_events:
        if not ev.is_blocking and not ev.block_auto:
            continue
        if ev.scope == "school":
            school_blocked.add((ev.weekday, ev.period_id))
        elif ev.scope == "class" and ev.class_id is not None:
            class_blocked.add((ev.class_id, ev.weekday, ev.period_id))
    return class_blocked, school_blocked


def _check_morning_full_grid(
    data: SolverInput,
    classes_map: dict[int, SolverClass],
    class_blocked: set[tuple[int, int, int]],
    school_blocked: set[tuple[int, int]],
) -> list[str]:
    if not (data.require_morning_full_grid or data.allow_empty_morning_slots) or data.morning_session_id is None:
        return []
    morning_periods = [p for p in data.periods if p.session_id == data.morning_session_id]
    if not morning_periods:
        return []
    morning_weekdays = _allowed_weekdays_for_session(data, data.morning_session_id)
    errors: list[str] = []

    req_by_class: dict[int, int] = defaultdict(int)
    for req in data.requirements:
        if req.periods_per_week > 0 and req.class_id in classes_map:
            req_by_class[req.class_id] += req.periods_per_week

    for cls_id, cls in classes_map.items():
        available_morning_slots = 0
        for wd in morning_weekdays:
            for p in morning_periods:
                if (wd, p.id) in school_blocked:
                    continue
                if (cls_id, wd, p.id) in class_blocked:
                    continue
                available_morning_slots += p.block_size
        needed = req_by_class.get(cls_id, 0)
        if data.allow_empty_morning_slots:
            if needed > available_morning_slots:
                errors.append(
                    f"Lớp {cls.name} có tổng số tiết yêu cầu buổi sáng ({needed}) "
                    f"vượt quá sức chứa lưới sáng ({available_morning_slots})."
                )
        elif needed != available_morning_slots:
            errors.append(
                f"Lớp {cls.name} có tổng số tiết yêu cầu buổi sáng ({needed}) "
                f"không khớp sức chứa lưới sáng ({available_morning_slots})."
            )
    return errors


def _diagnose_infeasibility(data: SolverInput) -> list[str]:
    """Phân tích nguyên nhân gây vô nghiệm khi CP-SAT trả về INFEASIBLE."""
    reasons: list[str] = []
    teachers_map = {t.id: t for t in data.teachers if t.is_active}
    classes_map = {c.id: c for c in data.classes if c.is_active}
    subjects_map = {s.id: s for s in data.subjects if s.is_active}
    assign_map = {(a.class_id, a.subject_id): a for a in data.assignments}

    total_slots = sum(
        len(_allowed_weekdays_for_session(data, p.session_id)) for p in data.periods
    )

    class_req_totals: dict[int, int] = defaultdict(int)
    teacher_req_totals: dict[int, int] = defaultdict(int)

    for req in data.requirements:
        if req.periods_per_week <= 0:
            continue
        cls = classes_map.get(req.class_id)
        subj = subjects_map.get(req.subject_id)
        if cls is None or subj is None:
            continue
        class_req_totals[cls.id] += req.periods_per_week

        assign = assign_map.get((req.class_id, req.subject_id))
        if assign is None or assign.teacher_id not in teachers_map:
            reasons.append(
                f"Lớp {cls.name} yêu cầu {req.periods_per_week} tiết môn {subj.name} nhưng chưa có phân công GV hợp lệ."
            )
        else:
            teacher_req_totals[assign.teacher_id] += req.periods_per_week

    for cls_id, needed in class_req_totals.items():
        if needed > total_slots:
            reasons.append(
                f"Lớp {classes_map[cls_id].name} yêu cầu {needed} tiết/tuần nhưng phạm vi đang chọn chỉ có {total_slots} tiết."
            )

    unavail_slots_by_teacher: dict[int, set[tuple[int, int]]] = defaultdict(set)
    for u in data.unavailabilities:
        for p in data.periods:
            if u.period_id is None or u.period_id == p.id:
                unavail_slots_by_teacher[u.teacher_id].add((u.weekday, p.id))

    for t_id, needed in teacher_req_totals.items():
        t = teachers_map[t_id]
        eff_week_max = max(0, t.max_periods_per_week - t.reduction_periods)
        if needed > eff_week_max:
            reasons.append(
                f"Giáo viên {t.full_name} được phân công {needed} tiết/tuần, vượt định mức ({eff_week_max} tiết)."
            )
        available_slots = total_slots - len(unavail_slots_by_teacher[t_id])
        if needed > available_slots:
            reasons.append(
                f"Giáo viên {t.full_name} cần {needed} tiết nhưng chỉ còn {available_slots} tiết rảnh (sau khi trừ lịch bận)."
            )
        max_possible_by_day = len(data.active_weekdays) * t.max_periods_per_day
        if needed > max_possible_by_day:
            reasons.append(
                f"Giáo viên {t.full_name} cần {needed} tiết/tuần, vượt giới hạn {t.max_periods_per_day} tiết/ngày × {len(data.active_weekdays)} ngày."
            )

    if not reasons:
        reasons.append(
            "Không tìm được phương án xếp thoả mãn đồng thời các ràng buộc cứng (trùng lịch GV, lớp, phòng, ô khoá, ô chặn, sự kiện hoặc lịch bận)."
        )
    return reasons


def solve_timetable_cpsat(data: SolverInput) -> SolverOutput:
    """Giải bài toán xếp thời khoá biểu bằng Google OR-Tools CP-SAT (hỗ trợ 2 buổi, block_size, lesson_groups, repair)."""
    start_ts = time_mod.perf_counter()

    if data.is_holiday_week:
        return SolverOutput(
            status="OPTIMAL",
            solve_time_seconds=round(time_mod.perf_counter() - start_ts, 4),
            entries=[],
            conflicts=[],
        )

    teachers_map = {t.id: t for t in data.teachers if t.is_active}
    classes_map = {c.id: c for c in data.classes if c.is_active}
    subjects_map = {s.id: s for s in data.subjects if s.is_active}
    periods_map = {p.id: p for p in data.periods}

    class_blocked, school_blocked = _build_blocked_and_event_sets(data)
    morning_errors = _check_morning_full_grid(data, classes_map, class_blocked, school_blocked)
    if morning_errors:
        elapsed = round(time_mod.perf_counter() - start_ts, 4)
        return SolverOutput("INFEASIBLE", elapsed, [], morning_errors)

    unavail_set: set[tuple[int, int, int]] = set()
    for u in data.unavailabilities:
        for p in data.periods:
            if u.period_id is None or u.period_id == p.id:
                unavail_set.add((u.teacher_id, u.weekday, p.id))

    locked_class_slots: set[tuple[int, int, int]] = set()
    locked_teacher_slots: set[tuple[int, int, int]] = set()
    locked_room_slots: set[tuple[int, int, int]] = set()
    locked_cs_counts: dict[tuple[int, int], int] = defaultdict(int)
    locked_cst_counts: dict[tuple[int, int, int], int] = defaultdict(int)
    locked_teacher_week_counts: dict[int, int] = defaultdict(int)
    locked_teacher_day_counts: dict[tuple[int, int], int] = defaultdict(int)

    for le in data.locked_entries:
        b_size = periods_map[le.period_id].block_size if le.period_id in periods_map else 1
        locked_class_slots.add((le.class_id, le.weekday, le.period_id))
        locked_teacher_slots.add((le.teacher_id, le.weekday, le.period_id))
        if data.enable_rooms and le.room_id is not None:
            locked_room_slots.add((le.room_id, le.weekday, le.period_id))
        if le.period_id in periods_map:
            locked_cs_counts[(le.class_id, le.subject_id)] += 1
            locked_cst_counts[(le.class_id, le.subject_id, le.teacher_id)] += 1
        locked_teacher_week_counts[le.teacher_id] += b_size
        locked_teacher_day_counts[(le.teacher_id, le.weekday)] += b_size

    pre_conflicts = _diagnose_infeasibility(data)
    assigns_by_cs: dict[tuple[int, int], list[SolverAssignment]] = defaultdict(list)
    assign_by_tcs: dict[tuple[int, int, int], SolverAssignment] = {}
    for a in data.assignments:
        if (
            a.class_id in classes_map
            and a.subject_id in subjects_map
            and a.teacher_id in teachers_map
            and (a.teacher_id, a.subject_id) in data.teacher_subject_pairs
        ):
            assigns_by_cs[(a.class_id, a.subject_id)].append(a)
            assign_by_tcs[(a.teacher_id, a.class_id, a.subject_id)] = a

    model = cp_model.CpModel()

    x: dict[tuple[int, int, int, int, int], cp_model.IntVar] = {}
    g_vars: dict[tuple[int, int, int], cp_model.IntVar] = {}

    by_teacher_slot: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    a2_slot_vars: dict[tuple[int, int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    by_class_slot: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    by_room_slot: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    by_class_subject: dict[tuple[int, int], list[cp_model.IntVar]] = defaultdict(list)
    by_class_subject_teacher: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    by_teacher_week_weighted: dict[int, list[tuple[cp_model.IntVar, int]]] = defaultdict(list)
    by_teacher_day_weighted: dict[tuple[int, int], list[tuple[cp_model.IntVar, int]]] = defaultdict(list)
    by_class_subject_day_weighted: dict[tuple[int, int, int], list[tuple[cp_model.IntVar, int]]] = defaultdict(list)
    by_teacher_day_period: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    by_group: dict[int, list[cp_model.IntVar]] = defaultdict(list)

    for req in data.requirements:
        if req.periods_per_week <= 0:
            continue
        cls = classes_map.get(req.class_id)
        subj = subjects_map.get(req.subject_id)
        if cls is None or subj is None:
            continue
        if not subj.auto_schedule:
            locked_cnt = locked_cs_counts.get((req.class_id, req.subject_id), 0)
            if locked_cnt < req.periods_per_week:
                elapsed = round(time_mod.perf_counter() - start_ts, 4)
                return SolverOutput(
                    "INFEASIBLE",
                    elapsed,
                    [],
                    [
                        f"Môn {subj.name} (lớp {cls.name}) có auto_schedule=false nhưng thiếu tiết xếp tay "
                        f"({locked_cnt}/{req.periods_per_week})."
                    ],
                )
            continue
        cs_assigns = assigns_by_cs.get((req.class_id, req.subject_id), [])
        if not cs_assigns:
            elapsed = round(time_mod.perf_counter() - start_ts, 4)
            return SolverOutput("INFEASIBLE", elapsed, [], pre_conflicts)

        forbidden_periods = data.forbidden_subject_periods.get(subj.id, set())
        for assign in cs_assigns:
            t_id = assign.teacher_id
            effective_room_id = assign.room_id if assign.room_id is not None else cls.default_room_id

            for p in data.periods:
                if p.index_in_session in forbidden_periods:
                    continue
                allowed_wds = _allowed_weekdays_for_session(data, p.session_id)
                for wd in allowed_wds:
                    if (wd, p.id) in school_blocked:
                        continue
                    if (cls.id, wd, p.id) in class_blocked:
                        continue
                    if (cls.id, wd, p.id) in locked_class_slots:
                        continue
                    if (t_id, wd, p.id) in locked_teacher_slots:
                        continue
                    if (t_id, wd, p.id) in unavail_set:
                        continue
                    if data.enable_rooms and effective_room_id is not None:
                        if (effective_room_id, wd, p.id) in locked_room_slots:
                            continue

                    var = model.NewBoolVar(f"x_{t_id}_{cls.id}_{subj.id}_{wd}_{p.id}")
                    key = (t_id, cls.id, subj.id, wd, p.id)
                    x[key] = var
                    if is_a2_multi_class_allowed(
                        weekday=wd,
                        period_index_in_session=p.index_in_session,
                        subject_allow_multi_class_same_slot=subj.allow_multi_class_same_slot,
                    ):
                        a2_slot_vars[(t_id, subj.id, wd, p.id)].append(var)
                    else:
                        by_teacher_slot[(t_id, wd, p.id)].append(var)
                    by_class_slot[(cls.id, wd, p.id)].append(var)
                    if data.enable_rooms and effective_room_id is not None:
                        by_room_slot[(effective_room_id, wd, p.id)].append(var)
                    by_class_subject[(cls.id, subj.id)].append(var)
                    by_class_subject_teacher[(cls.id, subj.id, t_id)].append(var)
                    by_teacher_week_weighted[t_id].append((var, p.block_size))
                    by_teacher_day_weighted[(t_id, wd)].append((var, p.block_size))
                    by_class_subject_day_weighted[(cls.id, subj.id, wd)].append((var, p.block_size))
                    by_teacher_day_period[(t_id, wd, p.id)].append(var)

    # Nhóm liên lớp (LessonGroup): chiếm 1 GV và tất cả các lớp trong nhóm
    group_map = {lg.id: lg for lg in data.lesson_groups}
    for lg in data.lesson_groups:
        if lg.teacher_id not in teachers_map or lg.subject_id not in subjects_map:
            continue
        valid_classes = [cid for cid in lg.class_ids if cid in classes_map]
        if not valid_classes:
            continue
        for p in data.periods:
            if lg.session_id is not None and p.session_id != lg.session_id:
                continue
            allowed_wds = _allowed_weekdays_for_session(data, p.session_id)
            for wd in allowed_wds:
                if (wd, p.id) in school_blocked:
                    continue
                if (lg.teacher_id, wd, p.id) in locked_teacher_slots:
                    continue
                if (lg.teacher_id, wd, p.id) in unavail_set:
                    continue
                if any(
                    (cid, wd, p.id) in class_blocked or (cid, wd, p.id) in locked_class_slots
                    for cid in valid_classes
                ):
                    continue
                g_var = model.NewBoolVar(f"lg_{lg.id}_{wd}_{p.id}")
                g_vars[(lg.id, wd, p.id)] = g_var
                by_group[lg.id].append(g_var)
                by_teacher_slot[(lg.teacher_id, wd, p.id)].append(g_var)
                for cid in valid_classes:
                    by_class_slot[(cid, wd, p.id)].append(g_var)
                by_teacher_week_weighted[lg.teacher_id].append((g_var, p.block_size))
                by_teacher_day_weighted[(lg.teacher_id, wd)].append((g_var, p.block_size))
                by_teacher_day_period[(lg.teacher_id, wd, p.id)].append(g_var)

    # 1. Mỗi (GV, thứ, tiết) tối đa 1 lớp hoặc 1 nhóm liên lớp (ngoại lệ A2: Thứ 2 Tiết 1 môn allow_multi_class_same_slot)
    for (t_id, subj_id, wd, p_id), avars in a2_slot_vars.items():
        a2_active = model.NewBoolVar(f"a2_{t_id}_{subj_id}_{wd}_{p_id}")
        for av in avars:
            model.Add(av <= a2_active)
        by_teacher_slot[(t_id, wd, p_id)].append(a2_active)

    for vars_list in by_teacher_slot.values():
        if len(vars_list) > 1:
            model.Add(sum(vars_list) <= 1)

    # 2. Mỗi (lớp, thứ, tiết) tối đa 1 môn (hoặc đúng 1 môn nếu require_morning_full_grid)
    for (c_id, wd, p_id), vars_list in by_class_slot.items():
        is_morning_slot = (
            data.require_morning_full_grid
            and data.morning_session_id is not None
            and p_id in periods_map
            and periods_map[p_id].session_id == data.morning_session_id
            and (c_id, wd, p_id) not in locked_class_slots
            and (c_id, wd, p_id) not in class_blocked
            and (wd, p_id) not in school_blocked
        )
        if is_morning_slot:
            if not vars_list:
                elapsed = round(time_mod.perf_counter() - start_ts, 4)
                return SolverOutput(
                    "INFEASIBLE",
                    elapsed,
                    [],
                    [f"Lớp #{c_id} không có tiết hợp lệ ở thứ {wd}, tiết #{p_id} để lấp đầy lưới sáng."],
                )
            model.Add(sum(vars_list) == 1)
        elif len(vars_list) > 1:
            model.Add(sum(vars_list) <= 1)

    # 3. Mỗi (phòng, thứ, tiết) tối đa 1 lớp
    if data.enable_rooms:
        for vars_list in by_room_slot.values():
            if len(vars_list) > 1:
                model.Add(sum(vars_list) <= 1)

    # 4. Mỗi (lớp, môn) đủ số tiết yêu cầu trong tuần
    for req in data.requirements:
        if req.periods_per_week <= 0:
            continue
        if req.class_id not in classes_map or req.subject_id not in subjects_map:
            continue
        if not subjects_map[req.subject_id].auto_schedule:
            continue
        needed = req.periods_per_week - locked_cs_counts.get((req.class_id, req.subject_id), 0)
        if needed < 0:
            elapsed = round(time_mod.perf_counter() - start_ts, 4)
            return SolverOutput(
                "INFEASIBLE",
                elapsed,
                [],
                [f"Số tiết đã khoá vượt quá số tiết yêu cầu cho lớp #{req.class_id}, môn #{req.subject_id}."],
            )
        if needed == 0:
            for v in by_class_subject.get((req.class_id, req.subject_id), []):
                model.Add(v == 0)
            continue
        vars_list = by_class_subject.get((req.class_id, req.subject_id), [])
        if len(vars_list) < needed:
            elapsed = round(time_mod.perf_counter() - start_ts, 4)
            return SolverOutput("INFEASIBLE", elapsed, [], pre_conflicts)
        model.Add(sum(vars_list) == needed)
        # Nếu có phân công nhiều GV kèm số tiết từng GV (ví dụ GDĐP), ép đúng số tiết từng GV
        for assign in assigns_by_cs.get((req.class_id, req.subject_id), []):
            if assign.periods_per_week is not None:
                needed_t = assign.periods_per_week - locked_cst_counts.get(
                    (req.class_id, req.subject_id, assign.teacher_id), 0
                )
                if needed_t < 0:
                    elapsed = round(time_mod.perf_counter() - start_ts, 4)
                    return SolverOutput("INFEASIBLE", elapsed, [], pre_conflicts)
                t_vars = by_class_subject_teacher.get(
                    (req.class_id, req.subject_id, assign.teacher_id), []
                )
                if len(t_vars) < needed_t:
                    elapsed = round(time_mod.perf_counter() - start_ts, 4)
                    return SolverOutput("INFEASIBLE", elapsed, [], pre_conflicts)
                model.Add(sum(t_vars) == needed_t)
            if assign.periods_quota is not None:
                rem_quota = assign.periods_quota - locked_cst_counts.get(
                    (req.class_id, req.subject_id, assign.teacher_id), 0
                )
                if rem_quota < 0:
                    elapsed = round(time_mod.perf_counter() - start_ts, 4)
                    return SolverOutput("INFEASIBLE", elapsed, [], pre_conflicts)
                t_vars = by_class_subject_teacher.get(
                    (req.class_id, req.subject_id, assign.teacher_id), []
                )
                if t_vars:
                    model.Add(sum(t_vars) <= rem_quota)

    # 4b. Nhóm liên lớp đủ số buổi yêu cầu
    for lg in data.lesson_groups:
        if lg.periods_per_week <= 0:
            continue
        vars_list = by_group.get(lg.id, [])
        if len(vars_list) < lg.periods_per_week:
            elapsed = round(time_mod.perf_counter() - start_ts, 4)
            return SolverOutput(
                "INFEASIBLE",
                elapsed,
                [],
                [f"Nhóm liên lớp #{lg.id} không đủ slot hợp lệ cho {lg.periods_per_week} buổi."],
            )
        model.Add(sum(vars_list) == lg.periods_per_week)

    # 5. Tổng tiết GV/tuần và GV/ngày không vượt ngưỡng (nhân block_size)
    for t_id, teacher in teachers_map.items():
        eff_week_max = max(0, teacher.max_periods_per_week - teacher.reduction_periods)
        remaining_week = eff_week_max - locked_teacher_week_counts.get(t_id, 0)
        if remaining_week < 0:
            elapsed = round(time_mod.perf_counter() - start_ts, 4)
            return SolverOutput(
                "INFEASIBLE",
                elapsed,
                [],
                [f"Giáo viên {teacher.full_name} có số tiết đã khoá vượt định mức tuần."],
            )
        if t_id in by_teacher_week_weighted:
            model.Add(
                sum(v * bs for v, bs in by_teacher_week_weighted[t_id]) <= remaining_week
            )

        for wd in data.active_weekdays:
            remaining_day = teacher.max_periods_per_day - locked_teacher_day_counts.get((t_id, wd), 0)
            if remaining_day < 0:
                elapsed = round(time_mod.perf_counter() - start_ts, 4)
                return SolverOutput(
                    "INFEASIBLE",
                    elapsed,
                    [],
                    [f"Giáo viên {teacher.full_name} có số tiết đã khoá thứ {wd} vượt giới hạn ngày."],
                )
            if (t_id, wd) in by_teacher_day_weighted:
                model.Add(
                    sum(v * bs for v, bs in by_teacher_day_weighted[(t_id, wd)]) <= remaining_day
                )

    # --- Ràng buộc mềm ---
    penalties: list[cp_model.LinearExpr] = []
    w = data.weights

    # M1: Không quá 2 tiết cùng môn của cùng lớp trong một ngày (cứng nếu enforce_max_2_same_subject_per_day)
    for weighted_list in by_class_subject_day_weighted.values():
        max_possible = sum(bs for _, bs in weighted_list)
        if max_possible > 2:
            if data.enforce_max_2_same_subject_per_day:
                model.Add(sum(v * bs for v, bs in weighted_list) <= 2)
            else:
                excess = model.NewIntVar(0, max_possible, "excess_day_subj")
                model.Add(excess >= sum(v * bs for v, bs in weighted_list) - 2)
                penalties.append(w.same_session_penalty * excess)

    # M2: Hạn chế GV dạy quá max_consecutive_periods tiết liên tiếp trong cùng buổi
    periods_by_session: dict[int, list[SolverPeriod]] = defaultdict(list)
    for p in data.periods:
        periods_by_session[p.session_id].append(p)
    for sess_periods in periods_by_session.values():
        sess_periods.sort(key=lambda sp: sp.index_in_session)

    for t_id, teacher in teachers_map.items():
        eff_max_consec = (
            teacher.max_consecutive_periods
            if teacher.max_consecutive_periods is not None
            else data.max_consecutive_periods
        )
        t_window_len = eff_max_consec + 1 if eff_max_consec > 0 else 0
        for wd in data.active_weekdays:
            for sess_periods in periods_by_session.values():
                if w.consecutive_penalty > 0 and t_window_len > 1 and len(sess_periods) >= t_window_len:
                    for start_i in range(len(sess_periods) - t_window_len + 1):
                        win = sess_periods[start_i : start_i + t_window_len]
                        slot_active_vars = []
                        for sp in win:
                            svars = by_teacher_day_period.get((t_id, wd, sp.id), [])
                            if not svars:
                                continue
                            if len(svars) == 1:
                                slot_active_vars.append(svars[0])
                            else:
                                s_act = model.NewBoolVar("slot_act")
                                model.AddMaxEquality(s_act, svars)
                                slot_active_vars.append(s_act)
                        if len(slot_active_vars) >= t_window_len:
                            over = model.NewBoolVar("consec_over")
                            model.Add(sum(slot_active_vars) <= eff_max_consec + over)
                            penalties.append(w.consecutive_penalty * over)

                # M4: Hạn chế tiết trống (gap) giữa các tiết của GV trong cùng buổi
                if w.class_gap_penalty > 0 and len(sess_periods) >= 3:
                    for mid_i in range(1, len(sess_periods) - 1):
                        prev_vars = by_teacher_day_period.get((t_id, wd, sess_periods[mid_i - 1].id), [])
                        curr_vars = by_teacher_day_period.get((t_id, wd, sess_periods[mid_i].id), [])
                        next_vars = by_teacher_day_period.get((t_id, wd, sess_periods[mid_i + 1].id), [])
                        if prev_vars and next_vars:
                            gap = model.NewBoolVar("teacher_gap")
                            model.Add(
                                sum(prev_vars) + sum(next_vars) - sum(curr_vars) <= 1 + gap
                            )
                            penalties.append(w.class_gap_penalty * gap)

    # M3: Ưu tiên môn nặng vào buổi sáng (session_order == 1) & nguyện vọng tránh Tiết 1 sáng
    for (t_id, cls_id, subj_id, wd, p_id), var in x.items():
        per = periods_map[p_id]
        if subjects_map[subj_id].is_heavy and per.session_order > 1:
            penalties.append(w.heavy_afternoon_penalty * var)
        if teachers_map[t_id].avoid_first_period and per.session_order == 1 and per.index_in_session == 1:
            penalties.append(5 * var)

    # M5: Chế độ repair — phạt mỗi ô thay đổi so với base_entries
    base_key_set = {
        (be.teacher_id, be.class_id, be.subject_id, be.weekday, be.period_id)
        for be in data.base_entries
    }
    if data.mode == "repair" and base_key_set:
        for key, var in x.items():
            if key in base_key_set:
                penalties.append(w.repair_change_penalty * (1 - var))
            else:
                penalties.append(w.repair_change_penalty * var)

    # S4: Chế độ tham chiếu — thưởng (giảm penalty) cho mỗi ô trùng với TKB tham chiếu
    if data.reference_weight > 0 and data.reference_entries:
        ref_key_set = {
            (re_e.teacher_id, re_e.class_id, re_e.subject_id, re_e.weekday, re_e.period_id)
            for re_e in data.reference_entries
        }
        for key, var in x.items():
            if key in ref_key_set:
                penalties.append(-data.reference_weight * var)

    if penalties:
        model.Minimize(sum(penalties))

    solver = cp_model.CpSolver()
    build_elapsed = time_mod.perf_counter() - start_ts
    solver.parameters.max_time_in_seconds = max(0.5, float(data.timeout_seconds) - build_elapsed - 0.5)
    solver.parameters.relative_gap_limit = 0.05
    solver.parameters.num_search_workers = 4
    status_code = solver.Solve(model)
    elapsed = round(time_mod.perf_counter() - start_ts, 4)

    if status_code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        if status_code == cp_model.UNKNOWN:
            return SolverOutput(
                status="UNKNOWN",
                solve_time_seconds=elapsed,
                entries=[],
                conflicts=["Hết thời gian giải (timeout) trước khi tìm được phương án hợp lệ."],
            )
        return SolverOutput(
            status="INFEASIBLE",
            solve_time_seconds=elapsed,
            entries=[],
            conflicts=pre_conflicts,
        )

    status_label = "OPTIMAL" if status_code == cp_model.OPTIMAL else "FEASIBLE"
    generated: list[GeneratedEntry] = []
    for (t_id, cls_id, subj_id, wd, p_id), var in x.items():
        if solver.Value(var) == 1:
            assign = assign_by_tcs[(t_id, cls_id, subj_id)]
            cls = classes_map[cls_id]
            room_id = assign.room_id if assign.room_id is not None else cls.default_room_id
            subj = subjects_map[subj_id]
            per = periods_map[p_id]
            is_a2 = is_a2_multi_class_allowed(
                weekday=wd,
                period_index_in_session=per.index_in_session,
                subject_allow_multi_class_same_slot=subj.allow_multi_class_same_slot,
            )
            generated.append(
                GeneratedEntry(
                    weekday=wd,
                    period_id=p_id,
                    class_id=cls_id,
                    subject_id=subj_id,
                    teacher_id=t_id,
                    room_id=room_id if data.enable_rooms or assign.room_id is not None else None,
                    allow_multi_class_slot=is_a2,
                )
            )

    for (lg_id, wd, p_id), g_var in g_vars.items():
        if solver.Value(g_var) == 1:
            lg = group_map[lg_id]
            for cid in lg.class_ids:
                if cid in classes_map:
                    generated.append(
                        GeneratedEntry(
                            weekday=wd,
                            period_id=p_id,
                            class_id=cid,
                            subject_id=lg.subject_id,
                            teacher_id=lg.teacher_id,
                            room_id=None,
                            lesson_group_id=lg_id,
                        )
                    )

    diff: list[dict] = []
    if data.mode == "repair":
        new_by_slot = {(ge.class_id, ge.weekday, ge.period_id): ge for ge in generated}
        old_by_slot = {(be.class_id, be.weekday, be.period_id): be for be in data.base_entries}
        for slot in sorted(set(new_by_slot.keys()) | set(old_by_slot.keys())):
            old_e = old_by_slot.get(slot)
            new_e = new_by_slot.get(slot)
            if old_e is None and new_e is not None:
                diff.append({"action": "added", "class_id": slot[0], "weekday": slot[1], "period_id": slot[2], "subject_id": new_e.subject_id, "teacher_id": new_e.teacher_id})
            elif old_e is not None and new_e is None:
                diff.append({"action": "removed", "class_id": slot[0], "weekday": slot[1], "period_id": slot[2], "subject_id": old_e.subject_id, "teacher_id": old_e.teacher_id})
            elif old_e is not None and new_e is not None and (old_e.subject_id != new_e.subject_id or old_e.teacher_id != new_e.teacher_id):
                diff.append({
                    "action": "changed",
                    "class_id": slot[0],
                    "weekday": slot[1],
                    "period_id": slot[2],
                    "old_subject_id": old_e.subject_id,
                    "old_teacher_id": old_e.teacher_id,
                    "new_subject_id": new_e.subject_id,
                    "new_teacher_id": new_e.teacher_id,
                })

    return SolverOutput(
        status=status_label,
        solve_time_seconds=elapsed,
        entries=generated,
        conflicts=[],
        diff=diff,
    )
