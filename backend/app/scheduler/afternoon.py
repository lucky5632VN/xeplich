from collections import Counter, defaultdict
from dataclasses import dataclass, field
import random
import time as time_mod

from ortools.sat.python import cp_model

from app.scheduler.cpsat import (
    GeneratedEntry,
    SolverBlockedSlot,
    SolverClass,
    SolverLockedEntry,
    SolverPeriod,
    SolverSchoolEvent,
    SolverSubject,
    SolverTeacher,
    SolverUnavailability,
)


@dataclass(frozen=True)
class AfternoonRequestItem:
    id: int
    class_id: int
    subject_id: int
    teacher_id: int
    periods: int
    block_size: int = 2
    kind: str = "normal"


@dataclass(frozen=True)
class AfternoonSolverInput:
    teachers: list[SolverTeacher]
    classes: list[SolverClass]
    subjects: list[SolverSubject]
    afternoon_periods: list[SolverPeriod]
    requests: list[AfternoonRequestItem]
    existing_entries: list[SolverLockedEntry]  # cả sáng + chiều đã xếp/khoá
    existing_period_block_sizes: dict[int, int] = field(default_factory=dict)
    unavailabilities: list[SolverUnavailability] = field(default_factory=list)
    afternoon_weekdays: list[int] = field(default_factory=lambda: [2, 3, 4, 5, 6])
    blocked_slots: list[SolverBlockedSlot] = field(default_factory=list)
    school_events: list[SolverSchoolEvent] = field(default_factory=list)
    allow_p34_class_ids: set[int] | None = None
    morning_last_period_ids: set[int] = field(default_factory=set)
    random_seed: int | None = None
    timeout_seconds: int = 30


@dataclass(frozen=True)
class UnplacedRequestDetail:
    request_id: int
    class_id: int
    subject_id: int
    teacher_id: int
    kind: str
    reason: str


@dataclass(frozen=True)
class AfternoonSolverOutput:
    status: str  # OPTIMAL | FEASIBLE | INFEASIBLE | UNKNOWN
    solve_time_seconds: float
    entries: list[GeneratedEntry]
    placed_request_ids: list[int]
    unplaced_request_ids: list[int]
    conflicts: list[str]
    max_requests_per_class: int = 0
    unplaced_details: list[UnplacedRequestDetail] = field(default_factory=list)


def solve_afternoon_requests_cpsat(data: AfternoonSolverInput) -> AfternoonSolverOutput:
    """Bộ giải buổi chiều: chỉ đặt danh sách afternoon_requests vào ô trống buổi chiều."""
    start_ts = time_mod.perf_counter()

    if not data.requests:
        return AfternoonSolverOutput("OPTIMAL", 0.0, [], [], [], [], max_requests_per_class=0)

    max_reqs_per_class = max(Counter(r.class_id for r in data.requests).values(), default=0)

    teachers_map = {t.id: t for t in data.teachers if t.is_active}
    classes_map = {c.id: c for c in data.classes if c.is_active}
    subjects_map = {s.id: s for s in data.subjects if s.is_active}
    sorted_periods = sorted(data.afternoon_periods, key=lambda p: p.index_in_session)

    if not sorted_periods:
        return AfternoonSolverOutput(
            "INFEASIBLE",
            0.0,
            [],
            [],
            [r.id for r in data.requests],
            ["Không có tiết buổi chiều."],
            max_requests_per_class=max_reqs_per_class,
        )

    class_blocked = {(b.class_id, b.weekday, b.period_id) for b in data.blocked_slots}
    school_blocked: set[tuple[int, int]] = set()
    for ev in data.school_events:
        if not ev.is_blocking and not ev.block_auto:
            continue
        if ev.scope == "school":
            school_blocked.add((ev.weekday, ev.period_id))
        elif ev.scope == "class" and ev.class_id is not None:
            class_blocked.add((ev.class_id, ev.weekday, ev.period_id))

    unavail_set: set[tuple[int, int, int]] = set()
    for u in data.unavailabilities:
        for p in sorted_periods:
            if u.period_id is None or u.period_id == p.id:
                unavail_set.add((u.teacher_id, u.weekday, p.id))

    occupied_class_slots: set[tuple[int, int, int]] = set()
    occupied_teacher_slots: set[tuple[int, int, int]] = set()
    existing_teacher_week: dict[int, int] = defaultdict(int)
    existing_teacher_day: dict[tuple[int, int], int] = defaultdict(int)

    for ee in data.existing_entries:
        bs = data.existing_period_block_sizes.get(ee.period_id, 1)
        occupied_class_slots.add((ee.class_id, ee.weekday, ee.period_id))
        occupied_teacher_slots.add((ee.teacher_id, ee.weekday, ee.period_id))
        existing_teacher_week[ee.teacher_id] += bs
        existing_teacher_day[(ee.teacher_id, ee.weekday)] += bs

    model = cp_model.CpModel()
    # Option tuple: (req_id, weekday, tuple_of_period_ids, total_periods_covered)
    x: dict[tuple[int, int, tuple[int, ...]], cp_model.IntVar] = {}
    by_req: dict[int, list[tuple[cp_model.IntVar, int]]] = defaultdict(list)
    by_teacher_slot: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    by_class_slot: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    by_teacher_week: dict[int, list[tuple[cp_model.IntVar, int]]] = defaultdict(list)
    by_teacher_day: dict[tuple[int, int], list[tuple[cp_model.IntVar, int]]] = defaultdict(list)

    unplaceable: list[int] = []
    p34_vars: list[cp_model.IntVar] = []
    p34_by_cd: dict[tuple[int, int], list[cp_model.IntVar]] = defaultdict(list)
    p12_makeup_by_cd: dict[tuple[int, int], list[cp_model.IntVar]] = defaultdict(list)
    p12_non_makeup_by_cd: dict[tuple[int, int], list[cp_model.IntVar]] = defaultdict(list)
    p12_period_ids = {p.id for p in sorted_periods if p.index_in_session == 1}
    req_by_id = {r.id: r for r in data.requests}

    def _slot_allowed(req_item: AfternoonRequestItem, period_index: int) -> bool:
        if period_index >= 2:
            if req_item.kind != "makeup":
                return False
            if data.allow_p34_class_ids is not None and req_item.class_id not in data.allow_p34_class_ids:
                return False
        return True

    for req in data.requests:
        if req.class_id not in classes_map or req.subject_id not in subjects_map or req.teacher_id not in teachers_map:
            unplaceable.append(req.id)
            continue

        # Xây dựng các tổ hợp slot hợp lệ cho 1 khối (block_size=1 hoặc block_size=2)
        for wd in data.afternoon_weekdays:
            if req.block_size == 2:
                # Ưu tiên tiết có sẵn block_size == 2, hoặc ghép 2 tiết liên tiếp có block_size == 1
                for p in sorted_periods:
                    if p.block_size == 2 and _slot_allowed(req, p.index_in_session):
                        pids = (p.id,)
                        if any(
                            (wd, pid) in school_blocked
                            or (req.class_id, wd, pid) in class_blocked
                            or (req.class_id, wd, pid) in occupied_class_slots
                            or (req.teacher_id, wd, pid) in occupied_teacher_slots
                            or (req.teacher_id, wd, pid) in unavail_set
                            for pid in pids
                        ):
                            continue
                        var = model.NewBoolVar(f"ar_{req.id}_{wd}_{p.id}")
                        x[(req.id, wd, pids)] = var
                        by_req[req.id].append((var, 2))
                        if p.index_in_session >= 2:
                            p34_vars.append(var)
                            p34_by_cd[(req.class_id, wd)].append(var)
                        elif p.index_in_session == 1:
                            if req.kind == "makeup":
                                p12_makeup_by_cd[(req.class_id, wd)].append(var)
                            else:
                                p12_non_makeup_by_cd[(req.class_id, wd)].append(var)
                        by_teacher_slot[(req.teacher_id, wd, p.id)].append(var)
                        by_class_slot[(req.class_id, wd, p.id)].append(var)
                        by_teacher_week[req.teacher_id].append((var, 2))
                        by_teacher_day[(req.teacher_id, wd)].append((var, 2))

                for i in range(len(sorted_periods) - 1):
                    p1, p2 = sorted_periods[i], sorted_periods[i + 1]
                    if p1.block_size == 1 and p2.block_size == 1 and p2.index_in_session == p1.index_in_session + 1:
                        pids = (p1.id, p2.id)
                        if any(
                            (wd, pid) in school_blocked
                            or (req.class_id, wd, pid) in class_blocked
                            or (req.class_id, wd, pid) in occupied_class_slots
                            or (req.teacher_id, wd, pid) in occupied_teacher_slots
                            or (req.teacher_id, wd, pid) in unavail_set
                            for pid in pids
                        ):
                            continue
                        var = model.NewBoolVar(f"ar_{req.id}_{wd}_{p1.id}_{p2.id}")
                        x[(req.id, wd, pids)] = var
                        by_req[req.id].append((var, 2))
                        for pid in pids:
                            by_teacher_slot[(req.teacher_id, wd, pid)].append(var)
                            by_class_slot[(req.class_id, wd, pid)].append(var)
                        by_teacher_week[req.teacher_id].append((var, 2))
                        by_teacher_day[(req.teacher_id, wd)].append((var, 2))
            else:
                for p in sorted_periods:
                    if p.block_size != 1:
                        continue
                    pids = (p.id,)
                    if (
                        (wd, p.id) in school_blocked
                        or (req.class_id, wd, p.id) in class_blocked
                        or (req.class_id, wd, p.id) in occupied_class_slots
                        or (req.teacher_id, wd, p.id) in occupied_teacher_slots
                        or (req.teacher_id, wd, p.id) in unavail_set
                    ):
                        continue
                    var = model.NewBoolVar(f"ar_{req.id}_{wd}_{p.id}")
                    x[(req.id, wd, pids)] = var
                    by_req[req.id].append((var, 1))
                    by_teacher_slot[(req.teacher_id, wd, p.id)].append(var)
                    by_class_slot[(req.class_id, wd, p.id)].append(var)
                    by_teacher_week[req.teacher_id].append((var, 1))
                    by_teacher_day[(req.teacher_id, wd)].append((var, 1))

    # Tối đa hoá số yêu cầu đặt được (dùng biến req_satisfied[req_id])
    req_satisfied: dict[int, cp_model.IntVar] = {}
    for req in data.requests:
        if req.id in unplaceable:
            continue
        opts = by_req.get(req.id, [])
        if not opts:
            unplaceable.append(req.id)
            continue
        sat_var = model.NewBoolVar(f"sat_{req.id}")
        req_satisfied[req.id] = sat_var
        model.Add(sum(v * cnt for v, cnt in opts) == req.periods * sat_var)

    for vlist in by_teacher_slot.values():
        if len(vlist) > 1:
            model.Add(sum(vlist) <= 1)
    for vlist in by_class_slot.values():
        if len(vlist) > 1:
            model.Add(sum(vlist) <= 1)

    # Nếu có học thêm Tiết 3,4 trên cùng (lớp, thứ) thì cả Tiết 1,2 và Tiết 3,4 đều phải là học bù (makeup)
    for (cid, wd), p34_list in p34_by_cd.items():
        non_makeup_p12 = p12_non_makeup_by_cd.get((cid, wd), [])
        if non_makeup_p12:
            model.Add(sum(p34_list) + sum(non_makeup_p12) <= 1)
        p12_occupied = any((cid, wd, pid) in occupied_class_slots for pid in p12_period_ids)
        if not p12_occupied:
            makeup_p12 = p12_makeup_by_cd.get((cid, wd), [])
            model.Add(sum(p34_list) <= sum(makeup_p12))

    for t_id, teacher in teachers_map.items():
        eff_week_max = max(0, teacher.max_periods_per_week - teacher.reduction_periods)
        rem_w = max(0, eff_week_max - existing_teacher_week.get(t_id, 0))
        if t_id in by_teacher_week:
            model.Add(sum(v * cnt for v, cnt in by_teacher_week[t_id]) <= rem_w)
        for wd in data.afternoon_weekdays:
            rem_d = max(0, teacher.max_periods_per_day - existing_teacher_day.get((t_id, wd), 0))
            if (t_id, wd) in by_teacher_day:
                model.Add(sum(v * cnt for v, cnt in by_teacher_day[(t_id, wd)]) <= rem_d)

    # Nguyện vọng tránh dạy Tiết cuối sáng + Tiết 1,2 chiều cùng ngày
    soft_morning_aft_penalties: list[cp_model.IntVar] = []
    if data.morning_last_period_ids:
        teacher_has_morning_last = {
            (ee.teacher_id, ee.weekday)
            for ee in data.existing_entries
            if ee.period_id in data.morning_last_period_ids
        }
        for (rid, wd, pids), var in x.items():
            req = req_by_id[rid]
            t_obj = teachers_map.get(req.teacher_id)
            if t_obj and t_obj.avoid_morning_last_and_afternoon_first:
                if (req.teacher_id, wd) in teacher_has_morning_last and any(
                    pid in p12_period_ids for pid in pids
                ):
                    soft_morning_aft_penalties.append(var)

    # Gom gọn buổi dạy chiều cho GV: phạt nhẹ số ngày khác nhau GV phải đi dạy chiều
    teacher_used_day_vars: list[cp_model.IntVar] = []
    for (t_id, wd), vlist in by_teacher_day.items():
        if vlist:
            used_var = model.NewBoolVar(f"tud_{t_id}_{wd}")
            for v, _ in vlist:
                model.Add(v <= used_var)
            teacher_used_day_vars.append(used_var)

    if req_satisfied:
        if data.random_seed is not None:
            rng = random.Random(data.random_seed)
            rand_terms = [rng.randint(1, 50) * v for v in x.values()]
            model.Maximize(
                10000 * sum(req_satisfied.values())
                - 100 * sum(p34_vars)
                - 150 * sum(teacher_used_day_vars)
                - 30 * sum(soft_morning_aft_penalties)
                + sum(rand_terms)
            )
        else:
            model.Maximize(
                1000 * sum(req_satisfied.values())
                - sum(p34_vars)
                - 15 * sum(teacher_used_day_vars)
                - 10 * sum(soft_morning_aft_penalties)
            )

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(data.timeout_seconds)
    solver.parameters.num_search_workers = 4
    if data.random_seed is not None:
        solver.parameters.random_seed = data.random_seed
        solver.parameters.randomize_search = True
        solver.parameters.num_search_workers = 1
    status_code = solver.Solve(model)
    elapsed = round(time_mod.perf_counter() - start_ts, 4)

    if status_code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return AfternoonSolverOutput(
            "INFEASIBLE" if status_code == cp_model.INFEASIBLE else "UNKNOWN",
            elapsed,
            [],
            [],
            [r.id for r in data.requests],
            ["Không tìm được phương án đặt yêu cầu buổi chiều."],
            max_requests_per_class=max_reqs_per_class,
        )

    placed_ids: list[int] = []
    unplaced_ids = list(unplaceable)
    for rid, svar in req_satisfied.items():
        if solver.Value(svar) == 1:
            placed_ids.append(rid)
        else:
            unplaced_ids.append(rid)

    entries: list[GeneratedEntry] = []
    for (rid, wd, pids), var in x.items():
        if solver.Value(var) == 1:
            req = req_by_id[rid]
            for pid in pids:
                entries.append(
                    GeneratedEntry(
                        weekday=wd,
                        period_id=pid,
                        class_id=req.class_id,
                        subject_id=req.subject_id,
                        teacher_id=req.teacher_id,
                        room_id=None,
                    )
                )

    unplaced_details: list[UnplacedRequestDetail] = []
    unplaceable_set = set(unplaceable)
    for rid in sorted(unplaced_ids):
        req = req_by_id[rid]
        if req.teacher_id not in teachers_map:
            reason = "Chưa có giáo viên phân công hoặc giáo viên đang tạm nghỉ."
        elif req.class_id not in classes_map:
            reason = "Lớp học đang ngừng hoạt động."
        elif req.subject_id not in subjects_map:
            reason = "Môn học đang ngừng hoạt động."
        else:
            class_free_slots = 0
            for wd in data.afternoon_weekdays:
                for p in sorted_periods:
                    if not _slot_allowed(req, p.index_in_session):
                        continue
                    if (
                        (wd, p.id) not in school_blocked
                        and (req.class_id, wd, p.id) not in class_blocked
                        and (req.class_id, wd, p.id) not in occupied_class_slots
                    ):
                        class_free_slots += 1
            if class_free_slots == 0:
                if req.kind != "makeup":
                    reason = "Lớp đã hết ô trống Tiết 1,2 (Tiết 3,4 chỉ dùng cho Học bù)."
                elif data.allow_p34_class_ids is not None and req.class_id not in data.allow_p34_class_ids:
                    reason = "Lớp đã kín Tiết 1,2 (có thể bật nút +3,4 cho lớp để xếp thêm)."
                else:
                    reason = "Lớp đã kín toàn bộ ô trống buổi chiều (hoặc bị chặn/nghỉ)."
            elif rid in unplaceable_set:
                reason = "Giáo viên bận hoặc trùng lịch dạy lớp khác ở tất cả các buổi trống của lớp."
            else:
                t_obj = teachers_map[req.teacher_id]
                eff_w = max(0, t_obj.max_periods_per_week - t_obj.reduction_periods)
                if existing_teacher_week.get(req.teacher_id, 0) + req.periods > eff_w:
                    reason = "Giáo viên vượt định mức tiết/tuần."
                else:
                    reason = "Xung đột trùng giờ giáo viên hoặc sức chứa lớp với các môn khác trong tuần."
        unplaced_details.append(
            UnplacedRequestDetail(
                request_id=req.id,
                class_id=req.class_id,
                subject_id=req.subject_id,
                teacher_id=req.teacher_id,
                kind=req.kind,
                reason=reason,
            )
        )

    conflicts: list[str] = []
    if unplaced_ids:
        conflicts.append(
            f"Không thể xếp {len(unplaced_ids)} yêu cầu buổi chiều (vượt sức chứa ô trống hoặc xung đột định mức/lịch bận)."
        )

    status_str = "OPTIMAL" if status_code == cp_model.OPTIMAL else "FEASIBLE"
    return AfternoonSolverOutput(
        status=status_str,
        solve_time_seconds=elapsed,
        entries=entries,
        placed_request_ids=sorted(placed_ids),
        unplaced_request_ids=sorted(unplaced_ids),
        conflicts=conflicts,
        max_requests_per_class=max_reqs_per_class,
        unplaced_details=unplaced_details,
    )
