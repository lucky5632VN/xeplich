import { describe, expect, it } from "vitest";
import { checkTimetableConflictsClient } from "./conflictChecker";
import type { Period, SchoolClass, Subject, SystemSettings, Teacher, TimetableEntry } from "../types";

const teachers: Record<number, Teacher> = {
  1: { id: 1, code: "GV01", full_name: "Nguyễn Văn A", max_periods_per_week: 3, max_periods_per_day: 2, is_active: true },
  2: { id: 2, code: "GV02", full_name: "Trần Thị B", max_periods_per_week: 10, max_periods_per_day: 4, is_active: false },
};
const classes: Record<number, SchoolClass> = {
  1: { id: 1, name: "6A1", grade: "6", homeroom_teacher_id: null, default_room_id: null, is_active: true },
  2: { id: 2, name: "6A2", grade: "6", homeroom_teacher_id: null, default_room_id: null, is_active: true },
};
const subjects: Record<number, Subject> = {
  1: { id: 1, code: "TOAN", name: "Toán", requires_special_room: false, special_room_type: null, is_heavy: true, is_active: true },
};
const periods: Record<number, Period> = {
  1: { id: 1, session_id: 1, index_in_session: 1, start_time: "07:00", end_time: "07:45" },
  2: { id: 2, session_id: 1, index_in_session: 2, start_time: "07:50", end_time: "08:35" },
  3: { id: 3, session_id: 1, index_in_session: 3, start_time: "08:45", end_time: "09:30" },
};
const settings: SystemSettings = {
  active_weekdays: [2, 3, 4, 5, 6, 7],
  max_consecutive_periods: 2,
  enable_rooms: true,
  require_unavailability_approval: true,
  solver_timeout_seconds: 30,
};

describe("checkTimetableConflictsClient", () => {
  it("phát hiện lỗi cứng trùng GV và trùng phòng", () => {
    const existing: TimetableEntry[] = [
      { id: 10, school_week_id: 1, weekday: 2, period_id: 1, class_id: 1, subject_id: 1, teacher_id: 1, room_id: 5, is_locked: false, note: null },
    ];
    const res = checkTimetableConflictsClient(
      { weekday: 2, periodId: 1, classId: 2, subjectId: 1, teacherId: 1, roomId: 5 },
      existing,
      teachers,
      classes,
      subjects,
      periods,
      [],
      [{ id: 1, class_id: 2, subject_id: 1, teacher_id: 1, room_id: 5 }],
      settings
    );
    const codes = res.hardErrors.map((e) => e.code);
    expect(codes).toContain("TEACHER_CONFLICT");
    expect(codes).toContain("ROOM_CONFLICT");
  });

  it("phát hiện cảnh báo mềm vượt ngày và dạy liên tiếp", () => {
    const existing: TimetableEntry[] = [
      { id: 1, school_week_id: 1, weekday: 2, period_id: 1, class_id: 1, subject_id: 1, teacher_id: 1, room_id: null, is_locked: false, note: null },
      { id: 2, school_week_id: 1, weekday: 2, period_id: 2, class_id: 2, subject_id: 1, teacher_id: 1, room_id: null, is_locked: false, note: null },
    ];
    const res = checkTimetableConflictsClient(
      { weekday: 2, periodId: 3, classId: 1, subjectId: 1, teacherId: 1, roomId: null },
      existing,
      teachers,
      classes,
      subjects,
      periods,
      [],
      [{ id: 1, class_id: 1, subject_id: 1, teacher_id: 1, room_id: null }],
      settings
    );
    expect(res.hardErrors).toHaveLength(0);
    const warnCodes = res.softWarnings.map((w) => w.code);
    expect(warnCodes).toContain("EXCEEDS_MAX_PERIODS_PER_DAY");
    expect(warnCodes).toContain("EXCEEDS_MAX_CONSECUTIVE_PERIODS");
    expect(warnCodes).toContain("SUBJECT_CONCENTRATED_IN_ONE_SESSION");
  });

  it("không cảnh báo dồn tiết khi môn học có tiết rải cả sáng và chiều trong ngày", () => {
    const periodsWithAfternoon: Record<number, Period> = {
      ...periods,
      10: { id: 10, session_id: 2, index_in_session: 1, start_time: "13:30", end_time: "14:15" },
    };
    const existing: TimetableEntry[] = [
      { id: 1, school_week_id: 1, weekday: 2, period_id: 1, class_id: 1, subject_id: 1, teacher_id: 1, room_id: null, is_locked: false, note: null },
      { id: 2, school_week_id: 1, weekday: 2, period_id: 2, class_id: 1, subject_id: 1, teacher_id: 1, room_id: null, is_locked: false, note: null },
    ];
    const res = checkTimetableConflictsClient(
      { weekday: 2, periodId: 10, classId: 1, subjectId: 1, teacherId: 1, roomId: null },
      existing,
      teachers,
      classes,
      subjects,
      periodsWithAfternoon,
      [],
      [{ id: 1, class_id: 1, subject_id: 1, teacher_id: 1, room_id: null }],
      settings
    );
    expect(res.hardErrors).toHaveLength(0);
    expect(res.softWarnings.map((w) => w.code)).not.toContain("SUBJECT_CONCENTRATED_IN_ONE_SESSION");
  });
});

