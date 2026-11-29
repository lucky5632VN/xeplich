import type {
  Assignment,
  ConflictIssue,
  Period,
  SchoolClass,
  Subject,
  SystemSettings,
  Teacher,
  TimetableEntry,
  Unavailability,
} from "../types";

export interface CandidateSlot {
  entryId?: number;
  weekday: number;
  periodId: number;
  classId: number;
  subjectId: number;
  teacherId: number;
  roomId?: number | null;
}

export interface ClientConflictResult {
  hardErrors: ConflictIssue[];
  softWarnings: ConflictIssue[];
}

export function checkTimetableConflictsClient(
  candidate: CandidateSlot,
  existingEntries: TimetableEntry[],
  teachersById: Record<number, Teacher>,
  classesById: Record<number, SchoolClass>,
  subjectsById: Record<number, Subject>,
  periodsById: Record<number, Period>,
  unavailabilities: Unavailability[],
  assignments: Assignment[],
  settings: SystemSettings
): ClientConflictResult {
  const hardErrors: ConflictIssue[] = [];
  const softWarnings: ConflictIssue[] = [];

  const teacher = teachersById[candidate.teacherId];
  const schoolClass = classesById[candidate.classId];
  const subject = subjectsById[candidate.subjectId];
  const period = periodsById[candidate.periodId];

  if (!teacher || !teacher.is_active) {
    hardErrors.push({
      code: "TEACHER_INACTIVE",
      message: "Giáo viên không tồn tại hoặc đã ngừng hoạt động.",
    });
  }
  if (!schoolClass || !schoolClass.is_active) {
    hardErrors.push({
      code: "CLASS_INACTIVE",
      message: "Lớp học không tồn tại hoặc đã ngừng hoạt động.",
    });
  }
  if (!subject || !subject.is_active) {
    hardErrors.push({
      code: "SUBJECT_INACTIVE",
      message: "Môn học không tồn tại hoặc đã ngừng hoạt động.",
    });
  }
  if (!settings.active_weekdays.includes(candidate.weekday)) {
    hardErrors.push({
      code: "WEEKDAY_INACTIVE",
      message: `Thứ ${candidate.weekday} chưa được bật trong cấu hình tuần học.`,
    });
  }

  const isAssigned = assignments.some(
    (a) =>
      a.class_id === candidate.classId &&
      a.subject_id === candidate.subjectId &&
      a.teacher_id === candidate.teacherId
  );
  if (!isAssigned) {
    hardErrors.push({
      code: "NOT_ASSIGNED",
      message: "Giáo viên chưa được phân công dạy môn học này cho lớp.",
    });
  }

  const validStatuses = settings.require_unavailability_approval
    ? ["approved"]
    : ["approved", "pending"];
  const isUnavailable = unavailabilities.some(
    (u) =>
      u.teacher_id === candidate.teacherId &&
      u.weekday === candidate.weekday &&
      validStatuses.includes(u.status) &&
      (u.period_id === null || u.period_id === candidate.periodId)
  );
  if (isUnavailable) {
    hardErrors.push({
      code: "TEACHER_UNAVAILABLE",
      message: "Giáo viên đã báo bận vào tiết hoặc ngày này.",
    });
  }

  const others = existingEntries.filter((e) => e.id !== candidate.entryId);
  for (const e of others) {
    if (e.weekday !== candidate.weekday || e.period_id !== candidate.periodId) {
      continue;
    }
    if (e.teacher_id === candidate.teacherId) {
      hardErrors.push({
        code: "TEACHER_CONFLICT",
        message: "Giáo viên đã có lịch dạy lớp khác trong tiết này.",
      });
    }
    if (e.class_id === candidate.classId) {
      hardErrors.push({
        code: "CLASS_CONFLICT",
        message: "Lớp học đã có môn khác được xếp trong tiết này.",
      });
    }
    if (
      settings.enable_rooms &&
      candidate.roomId != null &&
      e.room_id === candidate.roomId
    ) {
      hardErrors.push({
        code: "ROOM_CONFLICT",
        message: "Phòng học đã được lớp khác sử dụng trong tiết này.",
      });
    }
  }

  if (teacher) {
    const teacherWeek = others.filter((e) => e.teacher_id === candidate.teacherId);
    if (teacherWeek.length + 1 > teacher.max_periods_per_week) {
      softWarnings.push({
        code: "EXCEEDS_MAX_PERIODS_PER_WEEK",
        message: `Giáo viên ${teacher.full_name} vượt định mức tuần (${teacherWeek.length + 1}/${teacher.max_periods_per_week}).`,
      });
    }

    const teacherDay = teacherWeek.filter((e) => e.weekday === candidate.weekday);
    if (teacherDay.length + 1 > teacher.max_periods_per_day) {
      softWarnings.push({
        code: "EXCEEDS_MAX_PERIODS_PER_DAY",
        message: `Giáo viên ${teacher.full_name} vượt tối đa tiết/ngày (${teacherDay.length + 1}/${teacher.max_periods_per_day}).`,
      });
    }

    if (period) {
      const indices = new Set<number>([period.index_in_session]);
      for (const e of teacherDay) {
        const ep = periodsById[e.period_id];
        if (ep && ep.session_id === period.session_id) {
          indices.add(ep.index_in_session);
        }
      }
      const sorted = Array.from(indices).sort((a, b) => a - b);
      let maxRun = 0;
      let run = 0;
      let prev: number | null = null;
      for (const idx of sorted) {
        run = prev !== null && idx === prev + 1 ? run + 1 : 1;
        maxRun = Math.max(maxRun, run);
        prev = idx;
      }
      if (maxRun > settings.max_consecutive_periods) {
        softWarnings.push({
          code: "EXCEEDS_MAX_CONSECUTIVE_PERIODS",
          message: `Giáo viên ${teacher.full_name} dạy ${maxRun} tiết liên tiếp trong cùng buổi.`,
        });
      }
    }
  }

  if (period && schoolClass && subject) {
    const daySubjectEntries = others.filter(
      (e) =>
        e.class_id === candidate.classId &&
        e.subject_id === candidate.subjectId &&
        e.weekday === candidate.weekday
    );
    const totalDayForSubject = 1 + daySubjectEntries.length;
    const sessionsUsed = new Set<number>([period.session_id]);
    for (const e of daySubjectEntries) {
      const ep = periodsById[e.period_id];
      if (ep) sessionsUsed.add(ep.session_id);
    }

    if (totalDayForSubject >= 2 && sessionsUsed.size === 1) {
      softWarnings.push({
        code: "SUBJECT_CONCENTRATED_IN_ONE_SESSION",
        message: `Môn ${subject.name} của lớp ${schoolClass.name} có toàn bộ ${totalDayForSubject} tiết trong ngày dồn vào một buổi.`,
      });
    }
  }

  return { hardErrors, softWarnings };
}

