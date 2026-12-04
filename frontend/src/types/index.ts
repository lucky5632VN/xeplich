export type UserRole = "admin" | "teacher";

export interface UserMe {
  id: number;
  username: string;
  role: UserRole;
  teacher_id: number | null;
  is_active: boolean;
}

export interface Teacher {
  id: number;
  code: string;
  full_name: string;
  max_periods_per_week: number;
  max_periods_per_day: number;
  concurrent_role?: string | null;
  reduction_periods?: number;
  avoid_first_period?: boolean;
  avoid_morning_last_and_afternoon_first?: boolean;
  is_active: boolean;
}

export interface Subject {
  id: number;
  code: string;
  name: string;
  requires_special_room: boolean;
  special_room_type: string | null;
  is_heavy: boolean;
  variant_kind?: string;
  is_active: boolean;
}

export interface SchoolClass {
  id: number;
  name: string;
  grade: string | null;
  homeroom_teacher_id: number | null;
  default_room_id: number | null;
  is_active: boolean;
}

export interface TeacherSubject {
  teacher_id: number;
  subject_id: number;
}

export interface ClassSubjectRequirement {
  class_id: number;
  subject_id: number;
  periods_per_week: number;
}

export interface Assignment {
  id: number;
  class_id: number;
  subject_id: number;
  teacher_id: number;
  room_id: number | null;
}

export interface ScheduleSession {
  id: number;
  name: string;
  order_index: number;
}

export interface Period {
  id: number;
  session_id: number;
  index_in_session: number;
  block_size?: number;
  start_time: string | null;
  end_time: string | null;
}

export interface SchoolWeek {
  id: number;
  year: number;
  week_number: number;
  start_date: string;
  end_date: string;
}

export interface Room {
  id: number;
  name: string;
  capacity: number | null;
  room_type: string | null;
  is_active: boolean;
}

export interface SystemSettings {
  active_weekdays: number[];
  max_consecutive_periods: number;
  enable_rooms: boolean;
  require_unavailability_approval: boolean;
  solver_timeout_seconds: number;
}

export interface TimetableEntry {
  id: number;
  school_week_id: number;
  weekday: number;
  period_id: number;
  class_id: number;
  subject_id: number;
  teacher_id: number;
  room_id: number | null;
  lesson_group_id?: number | null;
  is_locked: boolean;
  note: string | null;
}

export interface ConflictIssue {
  code: string;
  message: string;
}

export interface AutoScheduleResponse {
  status: "OPTIMAL" | "FEASIBLE" | "INFEASIBLE";
  solve_time_seconds: number;
  created_count: number;
  kept_locked_count: number;
  conflicts: string[];
  soft_warnings: ConflictIssue[];
  entries: TimetableEntry[];
}

export interface TeacherStats {
  teacher_id: number;
  as_of_date: string;
  taught_sessions_to_date: number;
  taught_periods_to_date: number;
  remaining_periods_current_week: number;
  current_week_id: number | null;
}

export interface Unavailability {
  id: number;
  teacher_id: number;
  weekday: number;
  period_id: number | null;
  school_week_id?: number | null;
  session_id?: number | null;
  reason: string | null;
  status: "pending" | "approved" | "rejected";
}

export interface TimetableChangeLog {
  id: number;
  school_week_id: number;
  user_id: number | null;
  created_at: string;
  action: string;
  summary: string;
}

export interface AfternoonRequest {
  id: number;
  school_week_id: number;
  class_id: number;
  subject_id: number;
  periods: number;
  block_size: number;
  kind: "normal" | "makeup" | "extra" | "review";
  note: string | null;
}

export interface AfternoonSolveResponse {
  status: string;
  solve_time_seconds: number;
  placed_request_ids: number[];
  unplaced_request_ids: number[];
  created_count: number;
  conflicts: string[];
  max_requests_per_class: number;
  unplaced_details?: Array<{
    request_id: number;
    class_id: number;
    subject_id: number;
    teacher_id: number;
    kind: string;
    reason: string;
  }>;
}

export interface ClassBlockedSlot {
  id: number;
  school_week_id: number | null;
  class_id: number;
  weekday: number;
  period_id: number;
  reason: string | null;
}

export interface SchoolEvent {
  id: number;
  school_week_id: number;
  weekday: number;
  period_id: number;
  scope: "school" | "class";
  class_id: number | null;
  title: string;
  is_blocking: boolean;
  block_auto: boolean;
}

export interface LessonGroup {
  id: number;
  school_week_id: number;
  weekday: number;
  period_id: number;
  teacher_id: number;
  subject_id: number;
  kind: string;
  class_ids: number[];
}

export interface ExcelImportResult {
  kind: string;
  dry_run: boolean;
  total_rows: number;
  valid_count: number;
  error_count: number;
  imported_count: number;
  errors: { row_number: number; message: string }[];
}
