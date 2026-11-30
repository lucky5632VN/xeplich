from dataclasses import dataclass, field


@dataclass(frozen=True)
class CandidateEntry:
    entry_id: int | None
    school_week_id: int
    weekday: int
    period_id: int
    class_id: int
    subject_id: int
    teacher_id: int
    room_id: int | None = None
    lesson_group_id: int | None = None


@dataclass(frozen=True)
class ExistingEntry:
    id: int
    weekday: int
    period_id: int
    class_id: int
    subject_id: int
    teacher_id: int
    room_id: int | None = None
    lesson_group_id: int | None = None


@dataclass(frozen=True)
class TeacherInfo:
    id: int
    full_name: str
    max_periods_per_week: int
    max_periods_per_day: int
    is_active: bool


@dataclass(frozen=True)
class ClassInfo:
    id: int
    name: str
    is_active: bool


@dataclass(frozen=True)
class SubjectInfo:
    id: int
    name: str
    is_active: bool
    allow_multi_class_same_slot: bool = False


@dataclass(frozen=True)
class PeriodInfo:
    id: int
    session_id: int
    index_in_session: int
    block_size: int = 1


@dataclass(frozen=True)
class SchoolEventInfo:
    weekday: int
    period_id: int
    scope: str
    class_id: int | None
    title: str
    is_blocking: bool


@dataclass(frozen=True)
class ClassBlockedSlotInfo:
    class_id: int
    weekday: int
    period_id: int


@dataclass(frozen=True)
class UnavailabilityInfo:
    teacher_id: int
    weekday: int
    period_id: int | None
    status: str


@dataclass(frozen=True)
class ConflictConfig:
    enable_rooms: bool = False
    require_unavailability_approval: bool = False
    max_consecutive_periods: int = 3
    active_weekdays: tuple[int, ...] = (2, 3, 4, 5, 6, 7)


@dataclass(frozen=True)
class ConflictIssue:
    code: str
    message: str


@dataclass(frozen=True)
class ConflictResult:
    hard_errors: list[ConflictIssue] = field(default_factory=list)
    soft_warnings: list[ConflictIssue] = field(default_factory=list)

    @property
    def has_hard_errors(self) -> bool:
        return len(self.hard_errors) > 0


def is_a2_multi_class_allowed(
    *,
    weekday: int,
    period_index_in_session: int | None,
    subject_allow_multi_class_same_slot: bool,
) -> bool:
    """Ngoại lệ A2 dùng chung cho conflict_checker và bộ giải CP-SAT."""
    return (
        bool(subject_allow_multi_class_same_slot)
        and weekday == 2
        and period_index_in_session == 1
    )


def check_timetable_conflicts(
    candidate: CandidateEntry,
    existing_entries: list[ExistingEntry],
    teachers_by_id: dict[int, TeacherInfo],
    classes_by_id: dict[int, ClassInfo],
    subjects_by_id: dict[int, SubjectInfo],
    periods_by_id: dict[int, PeriodInfo],
    unavailabilities: list[UnavailabilityInfo],
    assigned_triples: set[tuple[int, int, int]],
    config: ConflictConfig,
    session_weekdays_map: dict[int, set[int]] | None = None,
    events: list[SchoolEventInfo] | None = None,
    blocked_slots: list[ClassBlockedSlotInfo] | None = None,
) -> ConflictResult:
    """Hàm thuần tuý kiểm tra lỗi cứng và cảnh báo mềm cho một tiết TKB dự kiến."""
    hard_errors: list[ConflictIssue] = []
    soft_warnings: list[ConflictIssue] = []

    teacher = teachers_by_id.get(candidate.teacher_id)
    school_class = classes_by_id.get(candidate.class_id)
    subject = subjects_by_id.get(candidate.subject_id)
    period = periods_by_id.get(candidate.period_id)

    # 1. Kiểm tra trạng thái hoạt động & ngày hợp lệ
    if teacher is None or not teacher.is_active:
        hard_errors.append(
            ConflictIssue(
                code="TEACHER_INACTIVE",
                message="Giáo viên không tồn tại hoặc đã ngừng hoạt động.",
            )
        )
    if school_class is None or not school_class.is_active:
        hard_errors.append(
            ConflictIssue(
                code="CLASS_INACTIVE",
                message="Lớp học không tồn tại hoặc đã ngừng hoạt động.",
            )
        )
    if subject is None or not subject.is_active:
        hard_errors.append(
            ConflictIssue(
                code="SUBJECT_INACTIVE",
                message="Môn học không tồn tại hoặc đã ngừng hoạt động.",
            )
        )
    if period is None:
        hard_errors.append(
            ConflictIssue(
                code="PERIOD_NOT_FOUND",
                message="Tiết học không tồn tại trong cấu hình khung tiết.",
            )
        )
    if candidate.weekday not in config.active_weekdays:
        hard_errors.append(
            ConflictIssue(
                code="WEEKDAY_INACTIVE",
                message=f"Thứ {candidate.weekday} hiện chưa được bật trong cấu hình tuần học.",
            )
        )
    if period is not None and session_weekdays_map and period.session_id in session_weekdays_map:
        if candidate.weekday not in session_weekdays_map[period.session_id]:
            hard_errors.append(
                ConflictIssue(
                    code="SESSION_WEEKDAY_DISABLED",
                    message=f"Buổi học này không hoạt động vào Thứ {candidate.weekday}.",
                )
            )

    if events:
        for ev in events:
            if (
                ev.is_blocking
                and ev.weekday == candidate.weekday
                and ev.period_id == candidate.period_id
                and (ev.scope == "school" or (ev.scope == "class" and ev.class_id == candidate.class_id))
            ):
                hard_errors.append(
                    ConflictIssue(
                        code="BLOCKED_BY_EVENT",
                        message=f"Ô này bị chặn bởi sự kiện: {ev.title}.",
                    )
                )
                break

    if blocked_slots:
        for bs in blocked_slots:
            if (
                bs.class_id == candidate.class_id
                and bs.weekday == candidate.weekday
                and bs.period_id == candidate.period_id
            ):
                hard_errors.append(
                    ConflictIssue(
                        code="CLASS_SLOT_BLOCKED",
                        message="Ô này đã bị đánh dấu chặn ('x') cho lớp học.",
                    )
                )
                break

    # 2. Kiểm tra phân công giảng dạy
    if (candidate.class_id, candidate.subject_id, candidate.teacher_id) not in assigned_triples:
        hard_errors.append(
            ConflictIssue(
                code="NOT_ASSIGNED",
                message="Giáo viên chưa được phân công dạy môn học này cho lớp.",
            )
        )

    # 3. Kiểm tra lịch bận của giáo viên
    effective_statuses = {"approved"} if config.require_unavailability_approval else {"approved", "pending"}
    for unavail in unavailabilities:
        if (
            unavail.teacher_id == candidate.teacher_id
            and unavail.weekday == candidate.weekday
            and unavail.status in effective_statuses
            and (unavail.period_id is None or unavail.period_id == candidate.period_id)
        ):
            hard_errors.append(
                ConflictIssue(
                    code="TEACHER_UNAVAILABLE",
                    message="Giáo viên đã báo bận vào tiết hoặc ngày này.",
                )
            )
            break

    # Lọc các tiết hiện có (loại bỏ chính ô đang sửa nếu là update)
    other_entries = [e for e in existing_entries if e.id != candidate.entry_id]

    # 4. Kiểm tra trùng GV, trùng lớp, trùng phòng cùng (weekday, period_id)
    for entry in other_entries:
        if entry.weekday != candidate.weekday or entry.period_id != candidate.period_id:
            continue
        if entry.teacher_id == candidate.teacher_id:
            same_group = (
                candidate.lesson_group_id is not None
                and entry.lesson_group_id == candidate.lesson_group_id
            )
            is_a2_exception = (
                period is not None
                and subject is not None
                and entry.subject_id == candidate.subject_id
                and is_a2_multi_class_allowed(
                    weekday=candidate.weekday,
                    period_index_in_session=period.index_in_session,
                    subject_allow_multi_class_same_slot=bool(
                        getattr(subject, "allow_multi_class_same_slot", False)
                    ),
                )
            )
            if not same_group and not is_a2_exception:
                hard_errors.append(
                    ConflictIssue(
                        code="TEACHER_CONFLICT",
                        message="Giáo viên đã có lịch dạy lớp khác trong tiết này.",
                    )
                )
        if entry.class_id == candidate.class_id:
            hard_errors.append(
                ConflictIssue(
                    code="CLASS_CONFLICT",
                    message="Lớp học đã có môn khác được xếp trong tiết này.",
                )
            )
        if (
            config.enable_rooms
            and candidate.room_id is not None
            and entry.room_id == candidate.room_id
        ):
            hard_errors.append(
                ConflictIssue(
                    code="ROOM_CONFLICT",
                    message="Phòng học đã được lớp khác sử dụng trong tiết này.",
                )
            )

    # --- Cảnh báo mềm ---
    if teacher is not None:
        teacher_week_entries = [e for e in other_entries if e.teacher_id == candidate.teacher_id]
        total_week = len(teacher_week_entries) + 1
        if total_week > teacher.max_periods_per_week:
            soft_warnings.append(
                ConflictIssue(
                    code="EXCEEDS_MAX_PERIODS_PER_WEEK",
                    message=(
                        f"Giáo viên {teacher.full_name} vượt định mức tuần "
                        f"({total_week}/{teacher.max_periods_per_week} tiết)."
                    ),
                )
            )

        teacher_day_entries = [e for e in teacher_week_entries if e.weekday == candidate.weekday]
        total_day = len(teacher_day_entries) + 1
        if total_day > teacher.max_periods_per_day:
            soft_warnings.append(
                ConflictIssue(
                    code="EXCEEDS_MAX_PERIODS_PER_DAY",
                    message=(
                        f"Giáo viên {teacher.full_name} dạy quá số tiết tối đa/ngày "
                        f"({total_day}/{teacher.max_periods_per_day} tiết)."
                    ),
                )
            )

        # Kiểm tra số tiết liên tiếp trong cùng một buổi
        if period is not None:
            session_indices: set[int] = {period.index_in_session}
            for e in teacher_day_entries:
                ep = periods_by_id.get(e.period_id)
                if ep is not None and ep.session_id == period.session_id:
                    session_indices.add(ep.index_in_session)

            max_run = 0
            current_run = 0
            prev_idx: int | None = None
            for idx in sorted(session_indices):
                if prev_idx is not None and idx == prev_idx + 1:
                    current_run += 1
                else:
                    current_run = 1
                max_run = max(max_run, current_run)
                prev_idx = idx

            if max_run > config.max_consecutive_periods:
                soft_warnings.append(
                    ConflictIssue(
                        code="EXCEEDS_MAX_CONSECUTIVE_PERIODS",
                        message=(
                            f"Giáo viên {teacher.full_name} dạy {max_run} tiết liên tiếp trong cùng buổi "
                            f"(ngưỡng {config.max_consecutive_periods})."
                        ),
                    )
                )

    # Cảnh báo mềm: quá 2 tiết cùng môn của lớp trong một ngày (cộng gộp cả sáng + chiều, nhân block_size)
    if period is not None and school_class is not None and subject is not None:
        same_class_subject_day_entries = [
            e
            for e in other_entries
            if e.class_id == candidate.class_id
            and e.subject_id == candidate.subject_id
            and e.weekday == candidate.weekday
        ]
        total_day_for_subject = period.block_size + sum(
            (periods_by_id[e.period_id].block_size if e.period_id in periods_by_id else 1)
            for e in same_class_subject_day_entries
        )
        if total_day_for_subject > 2:
            soft_warnings.append(
                ConflictIssue(
                    code="EXCEEDS_2_PERIODS_SAME_SUBJECT_PER_DAY",
                    message=(
                        f"Môn {subject.name} của lớp {school_class.name} có {total_day_for_subject} tiết "
                        f"trong ngày (quá 2 tiết cùng môn trong ngày)."
                    ),
                )
            )

    return ConflictResult(hard_errors=hard_errors, soft_warnings=soft_warnings)

