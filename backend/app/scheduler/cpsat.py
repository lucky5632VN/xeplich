from collections import defaultdict
from dataclasses import dataclass, field
import time as time_mod

from ortools.sat.python import cp_model


@dataclass(frozen=True)
class SolverTeacher:
    id: int
    full_name: str
    max_periods_per_week: int
    max_periods_per_day: int
    is_active: bool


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


@dataclass(frozen=True)
class SolverPeriod:
    id: int
    session_id: int
    session_order: int
    index_in_session: int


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
class SolverWeights:
    same_session_penalty: int = 10
    consecutive_penalty: int = 8
    heavy_afternoon_penalty: int = 3
    class_gap_penalty: int = 2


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


@dataclass(frozen=True)
class GeneratedEntry:
    weekday: int
    period_id: int
    class_id: int
    subject_id: int
    teacher_id: int
    room_id: int | None


@dataclass(frozen=True)
class SolverOutput:
    status: str  # OPTIMAL | FEASIBLE | INFEASIBLE
    solve_time_seconds: float
    entries: list[GeneratedEntry]
    conflicts: list[str]


def _diagnose_infeasibility(data: SolverInput) -> list[str]:
    """Phân tích nguyên nhân gây vô nghiệm khi CP-SAT trả về INFEASIBLE."""
    reasons: list[str] = []
    teachers_map = {t.id: t for t in data.teachers if t.is_active}
    classes_map = {c.id: c for c in data.classes if c.is_active}
    subjects_map = {s.id: s for s in data.subjects if s.is_active}
    assign_map = {(a.class_id, a.subject_id): a for a in data.assignments}

    total_slots = len(data.active_weekdays) * len(data.periods)

    # 1. Yêu cầu môn học của lớp vượt số tiết khả dụng hoặc thiếu phân công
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

    # 2. Tổng tiết phân công của GV vượt định mức tuần hoặc vượt số slot rảnh
    unavail_slots_by_teacher: dict[int, set[tuple[int, int]]] = defaultdict(set)
    for u in data.unavailabilities:
        for p in data.periods:
            if u.period_id is None or u.period_id == p.id:
                unavail_slots_by_teacher[u.teacher_id].add((u.weekday, p.id))

    for t_id, needed in teacher_req_totals.items():
        t = teachers_map[t_id]
        if needed > t.max_periods_per_week:
            reasons.append(
                f"Giáo viên {t.full_name} được phân công {needed} tiết/tuần, vượt định mức ({t.max_periods_per_week} tiết)."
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
            "Không tìm được phương án xếp thoả mãn đồng thời các ràng buộc cứng (trùng lịch GV, lớp, phòng, ô khoá hoặc lịch bận)."
        )
    return reasons


def solve_timetable_cpsat(data: SolverInput) -> SolverOutput:
    """Giải bài toán xếp thời khoá biểu bằng Google OR-Tools CP-SAT."""
    start_ts = time_mod.perf_counter()

    teachers_map = {t.id: t for t in data.teachers if t.is_active}
    classes_map = {c.id: c for c in data.classes if c.is_active}
    subjects_map = {s.id: s for s in data.subjects if s.is_active}
    periods_map = {p.id: p for p in data.periods}

    unavail_set: set[tuple[int, int, int]] = set()
    for u in data.unavailabilities:
        for p in data.periods:
            if u.period_id is None or u.period_id == p.id:
                unavail_set.add((u.teacher_id, u.weekday, p.id))

    locked_class_slots: set[tuple[int, int, int]] = set()
    locked_teacher_slots: set[tuple[int, int, int]] = set()
    locked_room_slots: set[tuple[int, int, int]] = set()
    locked_cs_counts: dict[tuple[int, int], int] = defaultdict(int)
    locked_teacher_week_counts: dict[int, int] = defaultdict(int)
    locked_teacher_day_counts: dict[tuple[int, int], int] = defaultdict(int)

    for le in data.locked_entries:
        locked_class_slots.add((le.class_id, le.weekday, le.period_id))
        locked_teacher_slots.add((le.teacher_id, le.weekday, le.period_id))
        if data.enable_rooms and le.room_id is not None:
            locked_room_slots.add((le.room_id, le.weekday, le.period_id))
        locked_cs_counts[(le.class_id, le.subject_id)] += 1
        locked_teacher_week_counts[le.teacher_id] += 1
        locked_teacher_day_counts[(le.teacher_id, le.weekday)] += 1

    # Kiểm tra nhanh các mâu thuẫn rõ ràng trước khi dựng mô hình
    pre_conflicts = _diagnose_infeasibility(data)
    assign_map: dict[tuple[int, int], SolverAssignment] = {}
    for a in data.assignments:
        if (
            a.class_id in classes_map
            and a.subject_id in subjects_map
            and a.teacher_id in teachers_map
            and (a.teacher_id, a.subject_id) in data.teacher_subject_pairs
        ):
            assign_map[(a.class_id, a.subject_id)] = a

    model = cp_model.CpModel()

    # Biến x[(t, c, s, w, p)] chỉ tạo cho các tổ hợp hợp lệ
    x: dict[tuple[int, int, int, int, int], cp_model.IntVar] = {}
    by_teacher_slot: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    by_class_slot: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    by_room_slot: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    by_class_subject: dict[tuple[int, int], list[cp_model.IntVar]] = defaultdict(list)
    by_teacher_week: dict[int, list[cp_model.IntVar]] = defaultdict(list)
    by_teacher_day: dict[tuple[int, int], list[cp_model.IntVar]] = defaultdict(list)

    # Nhóm phụ trợ cho ràng buộc mềm
    by_class_subject_day_session: dict[tuple[int, int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    by_teacher_day_period: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)

    for req in data.requirements:
        if req.periods_per_week <= 0:
            continue
        cls = classes_map.get(req.class_id)
        subj = subjects_map.get(req.subject_id)
        if cls is None or subj is None:
            continue
        assign = assign_map.get((req.class_id, req.subject_id))
        if assign is None:
            elapsed = round(time_mod.perf_counter() - start_ts, 4)
            return SolverOutput("INFEASIBLE", elapsed, [], pre_conflicts)

        t_id = assign.teacher_id
        effective_room_id = assign.room_id if assign.room_id is not None else cls.default_room_id

        for wd in data.active_weekdays:
            for p in data.periods:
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
                by_teacher_slot[(t_id, wd, p.id)].append(var)
                by_class_slot[(cls.id, wd, p.id)].append(var)
                if data.enable_rooms and effective_room_id is not None:
                    by_room_slot[(effective_room_id, wd, p.id)].append(var)
                by_class_subject[(cls.id, subj.id)].append(var)
                by_teacher_week[t_id].append(var)
                by_teacher_day[(t_id, wd)].append(var)
                by_class_subject_day_session[(cls.id, subj.id, wd, p.session_id)].append(var)
                by_teacher_day_period[(t_id, wd, p.id)].append(var)

    # 1. Mỗi (GV, thứ, tiết) tối đa 1 lớp
    for vars_list in by_teacher_slot.values():
        if len(vars_list) > 1:
            model.Add(sum(vars_list) <= 1)

    # 2. Mỗi (lớp, thứ, tiết) tối đa 1 môn
    for vars_list in by_class_slot.values():
        if len(vars_list) > 1:
            model.Add(sum(vars_list) <= 1)

    # 3. Mỗi (phòng, thứ, tiết) tối đa 1 lớp (khi bật phòng)
    if data.enable_rooms:
        for vars_list in by_room_slot.values():
            if len(vars_list) > 1:
                model.Add(sum(vars_list) <= 1)

    # 4. Mỗi (lớp, môn) đủ số tiết yêu cầu trong tuần (trừ số tiết đã khoá)
    for req in data.requirements:
        if req.periods_per_week <= 0:
            continue
        if req.class_id not in classes_map or req.subject_id not in subjects_map:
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

    # 5. Tổng tiết GV/tuần và GV/ngày không vượt ngưỡng
    for t_id, teacher in teachers_map.items():
        remaining_week = teacher.max_periods_per_week - locked_teacher_week_counts.get(t_id, 0)
        if remaining_week < 0:
            elapsed = round(time_mod.perf_counter() - start_ts, 4)
            return SolverOutput(
                "INFEASIBLE",
                elapsed,
                [],
                [f"Giáo viên {teacher.full_name} có số tiết đã khoá vượt định mức tuần."],
            )
        if t_id in by_teacher_week:
            model.Add(sum(by_teacher_week[t_id]) <= remaining_week)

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
            if (t_id, wd) in by_teacher_day:
                model.Add(sum(by_teacher_day[(t_id, wd)]) <= remaining_day)

    # --- Ràng buộc mềm (hàm mục tiêu tối thiểu hoá penalty) ---
    penalties: list[cp_model.LinearExpr] = []
    w = data.weights

    # M1: Hạn chế dồn >= 2 tiết cùng môn của cùng lớp vào 1 buổi
    for vars_list in by_class_subject_day_session.values():
        if len(vars_list) >= 2:
            excess = model.NewIntVar(0, len(vars_list), "excess_sess")
            model.Add(excess >= sum(vars_list) - 1)
            penalties.append(w.same_session_penalty * excess)

    # M2: Hạn chế GV dạy quá max_consecutive_periods tiết liên tiếp trong cùng buổi
    periods_by_session: dict[int, list[SolverPeriod]] = defaultdict(list)
    for p in data.periods:
        periods_by_session[p.session_id].append(p)
    for sess_periods in periods_by_session.values():
        sess_periods.sort(key=lambda sp: sp.index_in_session)

    window_len = data.max_consecutive_periods + 1
    for t_id in teachers_map:
        for wd in data.active_weekdays:
            for sess_periods in periods_by_session.values():
                if len(sess_periods) < window_len:
                    continue
                for start_i in range(len(sess_periods) - window_len + 1):
                    win = sess_periods[start_i : start_i + window_len]
                    win_vars = []
                    for sp in win:
                        win_vars.extend(by_teacher_day_period.get((t_id, wd, sp.id), []))
                    if len(win_vars) >= window_len:
                        over = model.NewBoolVar("consec_over")
                        model.Add(sum(win_vars) <= data.max_consecutive_periods + over)
                        penalties.append(w.consecutive_penalty * over)

    # M3: Ưu tiên môn nặng vào buổi sáng (session_order == 1)
    for (t_id, cls_id, subj_id, wd, p_id), var in x.items():
        if subjects_map[subj_id].is_heavy and periods_map[p_id].session_order > 1:
            penalties.append(w.heavy_afternoon_penalty * var)

    if penalties:
        model.Minimize(sum(penalties))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(data.timeout_seconds)
    solver.parameters.num_search_workers = 4
    status_code = solver.Solve(model)
    elapsed = round(time_mod.perf_counter() - start_ts, 4)

    if status_code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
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
            assign = assign_map[(cls_id, subj_id)]
            cls = classes_map[cls_id]
            room_id = assign.room_id if assign.room_id is not None else cls.default_room_id
            generated.append(
                GeneratedEntry(
                    weekday=wd,
                    period_id=p_id,
                    class_id=cls_id,
                    subject_id=subj_id,
                    teacher_id=t_id,
                    room_id=room_id if data.enable_rooms or assign.room_id is not None else None,
                )
            )

    return SolverOutput(
        status=status_label,
        solve_time_seconds=elapsed,
        entries=generated,
        conflicts=[],
    )

