import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, apiFetch } from "../../api/client";
import type {
  Assignment,
  Period,
  Room,
  ScheduleSession,
  SchoolClass,
  SchoolWeek,
  Subject,
  SystemSettings,
  Teacher,
  TeacherSubject,
  Unavailability,
} from "../../types";
import { formatWeekday } from "../../utils/dateUtils";

type TabKey = "teachers" | "subjects" | "classes" | "assignments" | "schedule" | "rooms" | "settings";

export function AdminDataPage() {
  const qc = useQueryClient();
  const [tab, setTab] = useState<TabKey>("teachers");
  const [msg, setMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const { data: teachers = [] } = useQuery({ queryKey: ["teachers"], queryFn: () => apiFetch<Teacher[]>("/teachers") });
  const { data: subjects = [] } = useQuery({ queryKey: ["subjects"], queryFn: () => apiFetch<Subject[]>("/subjects") });
  const { data: teacherSubjects = [] } = useQuery({
    queryKey: ["teacher-subjects"],
    queryFn: () => apiFetch<TeacherSubject[]>("/teacher-subjects"),
  });
  const { data: classes = [] } = useQuery({ queryKey: ["classes"], queryFn: () => apiFetch<SchoolClass[]>("/classes") });
  const { data: assignments = [] } = useQuery({ queryKey: ["assignments"], queryFn: () => apiFetch<Assignment[]>("/assignments") });
  const { data: sessions = [] } = useQuery({ queryKey: ["sessions"], queryFn: () => apiFetch<ScheduleSession[]>("/sessions") });
  const { data: periods = [] } = useQuery({ queryKey: ["periods"], queryFn: () => apiFetch<Period[]>("/periods") });
  const { data: weeks = [] } = useQuery({ queryKey: ["weeks"], queryFn: () => apiFetch<SchoolWeek[]>("/school-weeks") });
  const { data: rooms = [] } = useQuery({ queryKey: ["rooms"], queryFn: () => apiFetch<Room[]>("/rooms") });
  const { data: settings } = useQuery({ queryKey: ["settings"], queryFn: () => apiFetch<SystemSettings>("/settings") });

  const [tForm, setTForm] = useState({ code: "", full_name: "", max_periods_per_week: 20, max_periods_per_day: 5 });
  const [sForm, setSForm] = useState({ code: "", name: "", is_heavy: false });
  const [cForm, setCForm] = useState({ name: "", grade: "10", homeroom_teacher_id: 0 });
  const [aForm, setAForm] = useState({ class_id: 0, subject_id: 0, teacher_id: 0 });
  const [rForm, setRForm] = useState({ name: "", capacity: 40, room_type: "normal" });

  // Sửa GV / Chuyển dạy thay khi GV nghỉ dài hạn
  const [editingTeacher, setEditingTeacher] = useState<Teacher | null>(null);
  const [subModalTeacher, setSubModalTeacher] = useState<Teacher | null>(null);
  const [subTeacherId, setSubTeacherId] = useState<number>(0);
  const [subWeekId, setSubWeekId] = useState<number>(0); // 0 = toàn năm, -1 = khoảng tuần
  const [subFromWeekId, setSubFromWeekId] = useState<number>(0);
  const [subToWeekId, setSubToWeekId] = useState<number>(0);
  const [subClassIds, setSubClassIds] = useState<number[]>([]);

  // Cài đặt giờ vào học tự động (Sáng +15p -> 45p/5p; Chiều 1h30p -> 15p -> 1h30p)
  const [morningStartTime, setMorningStartTime] = useState("06:45");
  const [afternoonStartTime, setAfternoonStartTime] = useState("13:30");

  // Sửa Lớp học
  const [editingClass, setEditingClass] = useState<SchoolClass | null>(null);

  // Lọc & Sửa Phân công + Phân công nhanh theo GV (tích chọn nhiều lớp)
  const [assignViewMode, setAssignViewMode] = useState<"by_teacher" | "list">("by_teacher");
  const [bulkTeacherId, setBulkTeacherId] = useState<number>(0);
  const [bulkSubjectId, setBulkSubjectId] = useState<number>(0);
  const [bulkClassIds, setBulkClassIds] = useState<number[]>([]);
  const [assignFilterClassId, setAssignFilterClassId] = useState<number>(0);
  const [assignFilterTeacherId, setAssignFilterTeacherId] = useState<number>(0);
  const [editingAssign, setEditingAssign] = useState<Assignment | null>(null);
  const [editAssignTeacherId, setEditAssignTeacherId] = useState<number>(0);

  // #1: Tìm kiếm & lọc Giáo viên / Lớp học
  const [teacherSearch, setTeacherSearch] = useState("");
  const [teacherSubjectFilter, setTeacherSubjectFilter] = useState<number>(0);
  const [teacherStatusFilter, setTeacherStatusFilter] = useState<"all" | "active" | "inactive">("all");
  const [classGradeFilter, setClassGradeFilter] = useState<string>("all");
  const [classSearch, setClassSearch] = useState("");

  // #2: Quản lý & Duyệt lịch bận GV
  const [unavailModalTeacher, setUnavailModalTeacher] = useState<Teacher | null>(null);
  const [uWeekId, setUWeekId] = useState<number>(0);
  const [uWeekday, setUWeekday] = useState<number>(2);
  const [uSlotOpt, setUSlotOpt] = useState<string>("");
  const [uReason, setUReason] = useState<string>("");

  // #3: Gán môn dạy & Tài khoản đăng nhập GV trong modal Sửa GV
  const [editTeacherSubjIds, setEditTeacherSubjIds] = useState<number[]>([]);
  const [acctUsername, setAcctUsername] = useState("");
  const [acctPassword, setAcctPassword] = useState("");

  // #4: Kiểm tra phân công thiếu
  const [showMissingAssigns, setShowMissingAssigns] = useState(false);

  // #5: Sửa / Xoá tuần học & Ẩn gọn buổi sáng
  const [editingWeek, setEditingWeek] = useState<SchoolWeek | null>(null);
  const [showMorningPeriods, setShowMorningPeriods] = useState(false);

  // Cấu hình buổi chiều & sao lưu
  const [p34CfgWeekId, setP34CfgWeekId] = useState<number>(0);

  // Cấp tài khoản hàng loạt cho GV
  const [showBulkAcctModal, setShowBulkAcctModal] = useState(false);
  const [bulkDefaultPwd, setBulkDefaultPwd] = useState("123456");
  const [bulkCleanupOrphans, setBulkCleanupOrphans] = useState(true);
  const [bulkAcctResult, setBulkAcctResult] = useState<{
    created_count: number;
    cleaned_orphans: number;
    accounts: Array<{ teacher_id: number; code: string; full_name: string; username: string }>;
  } | null>(null);

  const { data: teacherAccounts = [] } = useQuery({
    queryKey: ["teacher-accounts"],
    queryFn: () => apiFetch<Array<{ teacher_id: number; username: string }>>("/teachers/accounts"),
  });

  const { data: fbStatus } = useQuery({
    queryKey: ["firebase-status"],
    queryFn: () =>
      apiFetch<{ configured: boolean; connected: boolean; project_id: string | null; detail?: string }>(
        "/firebase/status",
      ),
  });

  const syncFirebaseBackupMut = useMutation({
    mutationFn: () =>
      apiFetch<{ project_id: string; teachers_count: number; classes_count: number; assignments_count: number }>(
        "/firebase/sync-backup",
        { method: "POST" },
      ),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ["firebase-status"] });
      notify(
        "ok",
        `Đã đồng bộ lên Firebase (${res.project_id}): ${res.teachers_count} GV, ${res.classes_count} lớp, ${res.assignments_count} phân công.`,
      );
    },
    onError: (err: unknown) => handleErr(err),
  });

  const { data: sessionWeekdays = [] } = useQuery({
    queryKey: ["session-weekdays"],
    queryFn: () => apiFetch<Array<{ id: number; session_id: number; weekday: number; is_active: boolean }>>("/session-weekdays"),
  });

  const activeP34WeekId = p34CfgWeekId || weeks[0]?.id || 0;
  const { data: cfgWeekRules = [] } = useQuery({
    queryKey: ["week-rules", activeP34WeekId],
    queryFn: () =>
      apiFetch<Array<{ rule_key: string; value: unknown }>>(`/school-weeks/${activeP34WeekId}/rules`),
    enabled: activeP34WeekId > 0,
  });

  const { data: pendingUnavails = [] } = useQuery({
    queryKey: ["pending-unavails"],
    queryFn: () => apiFetch<Unavailability[]>("/teachers/unavailability/pending"),
  });

  const { data: modalTeacherUnavails = [] } = useQuery({
    queryKey: ["teacher-unavails", unavailModalTeacher?.id],
    queryFn: () => apiFetch<Unavailability[]>(`/teachers/${unavailModalTeacher!.id}/unavailability`),
    enabled: unavailModalTeacher !== null,
  });

  const { data: teacherAcct } = useQuery({
    queryKey: ["teacher-account", editingTeacher?.id],
    queryFn: () =>
      apiFetch<{ has_account: boolean; username: string | null }>(`/teachers/${editingTeacher!.id}/account`),
    enabled: editingTeacher !== null,
  });

  const notify = (type: "ok" | "err", text: string) => setMsg({ type, text });
  const handleErr = (err: unknown) => {
    notify("err", err instanceof ApiError ? err.message : "Có lỗi xảy ra.");
  };

  const createTeacher = useMutation({
    mutationFn: () => apiFetch("/teachers", { method: "POST", body: JSON.stringify(tForm) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["teachers"] });
      setTForm({ code: "", full_name: "", max_periods_per_week: 20, max_periods_per_day: 5 });
      notify("ok", "Đã thêm giáo viên.");
    },
    onError: handleErr,
  });

  const toggleTeacher = useMutation({
    mutationFn: (t: Teacher) =>
      apiFetch(`/teachers/${t.id}`, { method: "PATCH", body: JSON.stringify({ is_active: !t.is_active }) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["teachers"] });
      notify("ok", "Đã cập nhật trạng thái giáo viên.");
    },
    onError: handleErr,
  });

  const deleteTeacher = useMutation({
    mutationFn: (id: number) => apiFetch(`/teachers/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["teachers"] });
      notify("ok", "Đã xoá giáo viên.");
    },
    onError: handleErr,
  });

  const updateTeacher = useMutation({
    mutationFn: async (t: Teacher) => {
      await apiFetch(`/teachers/${t.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          code: t.code,
          full_name: t.full_name,
          max_periods_per_week: t.max_periods_per_week,
          max_periods_per_day: t.max_periods_per_day,
          concurrent_role: t.concurrent_role ?? null,
          reduction_periods: t.reduction_periods ?? 0,
          avoid_first_period: Boolean(t.avoid_first_period),
          avoid_morning_last_and_afternoon_first: Boolean(t.avoid_morning_last_and_afternoon_first),
        }),
      });
      await apiFetch(`/teachers/${t.id}/subjects`, {
        method: "PUT",
        body: JSON.stringify({ subject_ids: editTeacherSubjIds }),
      });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["teachers"] });
      void qc.invalidateQueries({ queryKey: ["teacher-subjects"] });
      setEditingTeacher(null);
      notify("ok", "Đã cập nhật thông tin & môn dạy giáo viên.");
    },
    onError: handleErr,
  });

  const upsertTeacherAccountMut = useMutation({
    mutationFn: () =>
      apiFetch<{ has_account: boolean; username: string }>(`/teachers/${editingTeacher!.id}/account`, {
        method: "POST",
        body: JSON.stringify({ username: acctUsername, password: acctPassword }),
      }),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ["teacher-account", editingTeacher?.id] });
      void qc.invalidateQueries({ queryKey: ["teacher-accounts"] });
      setAcctPassword("");
      notify("ok", `Đã cập nhật tài khoản '${res.username}' cho giáo viên.`);
    },
    onError: handleErr,
  });

  const bulkCreateAccountsMut = useMutation({
    mutationFn: () =>
      apiFetch<{
        created_count: number;
        cleaned_orphans: number;
        accounts: Array<{ teacher_id: number; code: string; full_name: string; username: string }>;
      }>("/teachers/bulk-accounts", {
        method: "POST",
        body: JSON.stringify({
          default_password: bulkDefaultPwd,
          cleanup_orphan_teacher_users: bulkCleanupOrphans,
        }),
      }),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ["teacher-accounts"] });
      setBulkAcctResult(res);
      notify(
        "ok",
        `Đã cấp ${res.created_count} tài khoản GV mới${res.cleaned_orphans > 0 ? ` và dọn ${res.cleaned_orphans} TK mẫu cũ` : ""}.`,
      );
    },
    onError: handleErr,
  });

  const addTeacherUnavailMut = useMutation({
    mutationFn: () => {
      const isSession = uSlotOpt.startsWith("session:");
      const sessionId = isSession ? Number(uSlotOpt.replace("session:", "")) : null;
      const periodId = !isSession && uSlotOpt ? Number(uSlotOpt) : null;
      return apiFetch(`/teachers/${unavailModalTeacher!.id}/unavailability`, {
        method: "POST",
        body: JSON.stringify({
          weekday: uWeekday,
          period_id: periodId,
          session_id: sessionId,
          school_week_id: uWeekId > 0 ? uWeekId : null,
          reason: uReason || null,
        }),
      });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["teacher-unavails", unavailModalTeacher?.id] });
      void qc.invalidateQueries({ queryKey: ["pending-unavails"] });
      setUReason("");
      notify("ok", "Đã thêm lịch bận cho giáo viên.");
    },
    onError: handleErr,
  });

  const patchUnavailStatusMut = useMutation({
    mutationFn: (vars: { teacherId: number; unavailId: number; status: "approved" | "rejected" }) =>
      apiFetch(`/teachers/${vars.teacherId}/unavailability/${vars.unavailId}`, {
        method: "PATCH",
        body: JSON.stringify({ status: vars.status }),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["pending-unavails"] });
      if (unavailModalTeacher) {
        void qc.invalidateQueries({ queryKey: ["teacher-unavails", unavailModalTeacher.id] });
      }
      notify("ok", "Đã cập nhật trạng thái lịch bận.");
    },
    onError: handleErr,
  });

  const deleteUnavailMut = useMutation({
    mutationFn: (vars: { teacherId: number; unavailId: number }) =>
      apiFetch(`/teachers/${vars.teacherId}/unavailability/${vars.unavailId}`, { method: "DELETE" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["pending-unavails"] });
      if (unavailModalTeacher) {
        void qc.invalidateQueries({ queryKey: ["teacher-unavails", unavailModalTeacher.id] });
      }
    },
    onError: handleErr,
  });

  const updateWeekMut = useMutation({
    mutationFn: (w: SchoolWeek) =>
      apiFetch(`/school-weeks/${w.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          week_number: w.week_number,
          year: w.year,
          start_date: w.start_date,
          end_date: w.end_date,
        }),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["weeks"] });
      setEditingWeek(null);
      notify("ok", "Đã cập nhật tuần học.");
    },
    onError: handleErr,
  });

  const deleteWeekMut = useMutation({
    mutationFn: (id: number) => apiFetch(`/school-weeks/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["weeks"] });
      notify("ok", "Đã xoá tuần học.");
    },
    onError: handleErr,
  });

  const toggleSessionWeekdayMut = useMutation({
    mutationFn: (vars: { session_id: number; weekday: number; is_active: boolean }) =>
      apiFetch("/session-weekdays", {
        method: "POST",
        body: JSON.stringify(vars),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["session-weekdays"] });
      notify("ok", "Đã cập nhật ngày học buổi chiều trong tuần.");
    },
    onError: handleErr,
  });

  const bulkGradeP34Mut = useMutation({
    mutationFn: (vars: { grade: string; enable: boolean }) => {
      const rule = cfgWeekRules.find((r) => r.rule_key === "afternoon_allow_p34_class_ids");
      const curSet = new Set<number>(Array.isArray(rule?.value) ? rule.value.map(Number) : []);
      const gradeClassIds = classes
        .filter((c) => c.is_active && (c.grade === vars.grade || c.name.startsWith(vars.grade)))
        .map((c) => c.id);
      for (const cid of gradeClassIds) {
        if (vars.enable) curSet.add(cid);
        else curSet.delete(cid);
      }
      return apiFetch(`/school-weeks/${activeP34WeekId}/rules`, {
        method: "PUT",
        body: JSON.stringify({
          rules: [{ rule_key: "afternoon_allow_p34_class_ids", value: Array.from(curSet), scope_type: "school" }],
        }),
      });
    },
    onSuccess: (_res, vars) => {
      void qc.invalidateQueries({ queryKey: ["week-rules", activeP34WeekId] });
      notify("ok", `Đã ${vars.enable ? "bật" : "tắt"} +3,4 học bù cho toàn bộ Khối ${vars.grade}.`);
    },
    onError: handleErr,
  });

  const handleDownloadBackup = async () => {
    try {
      const data = await apiFetch<Record<string, unknown>>("/settings/backup");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `timetable-backup-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      notify("ok", "Đã tải xuống bản sao lưu dữ liệu (.json).");
    } catch (err) {
      handleErr(err);
    }
  };

  const substituteTeacherMut = useMutation({
    mutationFn: () => {
      if (!subModalTeacher) return Promise.resolve({ updated_assignments: 0 });
      const body: Record<string, unknown> = {
        substitute_teacher_id: subTeacherId,
        deactivate_original: subWeekId === 0,
      };
      if (subWeekId === -1) {
        body.from_week_id = subFromWeekId;
        body.to_week_id = subToWeekId;
      } else if (subWeekId > 0) {
        body.school_week_id = subWeekId;
      }
      if (subClassIds.length > 0) {
        body.class_ids = subClassIds;
      }
      return apiFetch<{ updated_assignments: number }>(`/teachers/${subModalTeacher.id}/substitute`, {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ["teachers"] });
      void qc.invalidateQueries({ queryKey: ["assignments"] });
      setSubModalTeacher(null);
      const cnt = (res as { updated_assignments?: number } | undefined)?.updated_assignments ?? 0;
      notify("ok", `Đã chuyển ${cnt} phân công sang giáo viên dạy thay.`);
    },
    onError: handleErr,
  });

  const createSubject = useMutation({
    mutationFn: () => apiFetch("/subjects", { method: "POST", body: JSON.stringify(sForm) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["subjects"] });
      setSForm({ code: "", name: "", is_heavy: false });
      notify("ok", "Đã thêm môn học.");
    },
    onError: handleErr,
  });

  const createClass = useMutation({
    mutationFn: () =>
      apiFetch("/classes", {
        method: "POST",
        body: JSON.stringify({
          name: cForm.name,
          grade: cForm.grade,
          homeroom_teacher_id: cForm.homeroom_teacher_id > 0 ? cForm.homeroom_teacher_id : null,
        }),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["classes"] });
      setCForm({ name: "", grade: "10", homeroom_teacher_id: 0 });
      notify("ok", "Đã thêm lớp học.");
    },
    onError: handleErr,
  });

  const updateClass = useMutation({
    mutationFn: (c: SchoolClass) =>
      apiFetch(`/classes/${c.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: c.name,
          grade: c.grade,
          homeroom_teacher_id: c.homeroom_teacher_id || null,
        }),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["classes"] });
      setEditingClass(null);
      notify("ok", "Đã cập nhật lớp học & GVCN.");
    },
    onError: handleErr,
  });

  const deleteClass = useMutation({
    mutationFn: (id: number) => apiFetch(`/classes/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["classes"] });
      notify("ok", "Đã xoá lớp học.");
    },
    onError: handleErr,
  });

  const createAssignment = useMutation({
    mutationFn: () => apiFetch("/assignments", { method: "POST", body: JSON.stringify(aForm) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["assignments"] });
      notify("ok", "Đã thêm phân công.");
    },
    onError: handleErr,
  });

  const updateAssignment = useMutation({
    mutationFn: () => {
      if (!editingAssign) return Promise.resolve();
      return apiFetch(`/assignments/${editingAssign.id}`, {
        method: "PATCH",
        body: JSON.stringify({ teacher_id: editAssignTeacherId }),
      });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["assignments"] });
      setEditingAssign(null);
      notify("ok", "Đã đổi giáo viên phân công.");
    },
    onError: handleErr,
  });

  const deleteAssignment = useMutation({
    mutationFn: (id: number) => apiFetch(`/assignments/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["assignments"] });
      notify("ok", "Đã xoá phân công.");
    },
    onError: handleErr,
  });

  const bulkAssignByTeacherMut = useMutation({
    mutationFn: () =>
      apiFetch<{ assigned_count: number; removed_count: number }>("/assignments/by-teacher", {
        method: "PUT",
        body: JSON.stringify({
          teacher_id: bulkTeacherId || teachers[0]?.id,
          subject_id: bulkSubjectId || subjects[0]?.id,
          class_ids: bulkClassIds,
        }),
      }),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ["assignments"] });
      void qc.invalidateQueries({ queryKey: ["teacher-subjects"] });
      notify("ok", `Đã lưu phân công: ${res.assigned_count} lớp được gán (gỡ ${res.removed_count} lớp).`);
    },
    onError: handleErr,
  });

  const syncBulkSelection = (tId: number, sId: number) => {
    const matched = assignments
      .filter((a) => a.teacher_id === tId && a.subject_id === sId)
      .map((a) => a.class_id);
    setBulkClassIds(matched);
  };

  const handleBulkTeacherChange = (newTId: number) => {
    setBulkTeacherId(newTId);
    // Tự gợi ý môn chính mà GV đang dạy
    const tsRow = teacherSubjects.find((ts) => ts.teacher_id === newTId);
    const asnRow = assignments.find((a) => a.teacher_id === newTId);
    const nextSubId = tsRow?.subject_id ?? asnRow?.subject_id ?? (bulkSubjectId || subjects[0]?.id || 0);
    setBulkSubjectId(nextSubId);
    syncBulkSelection(newTId, nextSubId);
  };

  const handleBulkSubjectChange = (newSId: number) => {
    setBulkSubjectId(newSId);
    const effTId = bulkTeacherId || teachers[0]?.id || 0;
    syncBulkSelection(effTId, newSId);
  };

  const createRoom = useMutation({
    mutationFn: () => apiFetch("/rooms", { method: "POST", body: JSON.stringify(rForm) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["rooms"] });
      setRForm({ name: "", capacity: 40, room_type: "normal" });
      notify("ok", "Đã thêm phòng học.");
    },
    onError: handleErr,
  });

  const updateSetting = useMutation({
    mutationFn: (patch: Partial<SystemSettings>) =>
      apiFetch("/settings", { method: "PATCH", body: JSON.stringify(patch) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["settings"] });
      notify("ok", "Đã lưu cấu hình hệ thống.");
    },
    onError: handleErr,
  });

  const applyAutoTimes = useMutation({
    mutationFn: () =>
      apiFetch<Period[]>("/periods/auto-times", {
        method: "POST",
        body: JSON.stringify({
          morning_start: morningStartTime,
          afternoon_start: afternoonStartTime,
        }),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["periods"] });
      notify("ok", "Đã tự động tính và cập nhật khung giờ học Sáng & Chiều.");
    },
    onError: handleErr,
  });

  const tabs: { key: TabKey; label: string }[] = [
    { key: "teachers", label: `Giáo viên (${teachers.length})` },
    { key: "subjects", label: `Môn học (${subjects.length})` },
    { key: "classes", label: `Lớp học (${classes.length})` },
    { key: "assignments", label: `Phân công (${assignments.length})` },
    { key: "schedule", label: "Khung tiết & Tuần học" },
    { key: "settings", label: "Cấu hình" },
  ];

  const teacherMap = Object.fromEntries(teachers.map((t) => [t.id, t]));
  const subjectMap = Object.fromEntries(subjects.map((s) => [s.id, s]));
  const classMap = Object.fromEntries(classes.map((c) => [c.id, c]));
  const accountByTeacherId = Object.fromEntries(teacherAccounts.map((a) => [a.teacher_id, a.username]));

  const getTeachersForSubject = (subjectId: number) => {
    if (!subjectId) return teachers;
    const validIds = new Set<number>();
    for (const ts of teacherSubjects) {
      if (ts.subject_id === subjectId) validIds.add(ts.teacher_id);
    }
    for (const a of assignments) {
      if (a.subject_id === subjectId) validIds.add(a.teacher_id);
    }
    return validIds.size > 0 ? teachers.filter((t) => validIds.has(t.id)) : teachers;
  };

  const formatTeacherWithClasses = (t: Teacher, subjectId?: number) => {
    const taughtClassNames = Array.from(
      new Set(
        assignments
          .filter((a) => a.teacher_id === t.id && (!subjectId || a.subject_id === subjectId))
          .map((a) => classMap[a.class_id]?.name)
          .filter(Boolean),
      ),
    ).sort();
    const base = t.full_name !== t.code ? `${t.code} (${t.full_name})` : t.code;
    if (taughtClassNames.length === 0) return `${base} — chưa dạy lớp nào`;
    const preview =
      taughtClassNames.length > 5
        ? `${taughtClassNames.slice(0, 5).join(", ")}... (${taughtClassNames.length} lớp)`
        : `${taughtClassNames.join(", ")} (${taughtClassNames.length} lớp)`;
    return `${base} — dạy: ${preview}`;
  };

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold text-slate-900">Quản lý dữ liệu nhà trường</h1>

      {msg && (
        <div
          className={`p-3 rounded-lg text-sm border ${
            msg.type === "ok"
              ? "bg-emerald-50 border-emerald-200 text-emerald-800"
              : "bg-red-50 border-red-200 text-red-700"
          }`}
        >
          {msg.text}
        </div>
      )}

      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2">
        {tabs.map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium cursor-pointer ${
              tab === t.key ? "bg-blue-600 text-white" : "bg-white text-slate-700 border border-slate-200"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "teachers" && (
        <div className="space-y-4">
          <div className="bg-white p-4 rounded-xl border border-slate-200 grid grid-cols-1 md:grid-cols-5 gap-3">
            <input
              placeholder="Mã GV"
              value={tForm.code}
              onChange={(e) => setTForm({ ...tForm, code: e.target.value })}
              className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
            />
            <input
              placeholder="Họ tên giáo viên"
              value={tForm.full_name}
              onChange={(e) => setTForm({ ...tForm, full_name: e.target.value })}
              className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
            />
            <input
              type="number"
              placeholder="Định mức tuần"
              value={tForm.max_periods_per_week}
              onChange={(e) => setTForm({ ...tForm, max_periods_per_week: Number(e.target.value) })}
              className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
            />
            <input
              type="number"
              placeholder="Tối đa tiết/ngày"
              value={tForm.max_periods_per_day}
              onChange={(e) => setTForm({ ...tForm, max_periods_per_day: Number(e.target.value) })}
              className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
            />
            <button
              onClick={() => createTeacher.mutate()}
              className="bg-blue-600 text-white rounded-lg px-4 py-2 text-sm font-medium hover:bg-blue-700 cursor-pointer"
            >
              Thêm giáo viên
            </button>
          </div>

          {pendingUnavails.length > 0 && (
            <div className="bg-amber-50 border border-amber-300 rounded-xl p-3 space-y-2 text-xs">
              <div className="font-bold text-amber-900">
                Có {pendingUnavails.length} yêu cầu lịch bận của giáo viên đang chờ duyệt
              </div>
              <div className="max-h-40 overflow-y-auto bg-white rounded-lg border border-amber-200 divide-y divide-amber-100">
                {pendingUnavails.map((u) => {
                  const tObj = teacherMap[u.teacher_id];
                  const wObj = u.school_week_id ? weeks.find((w) => w.id === u.school_week_id) : null;
                  const pObj = u.period_id ? periods.find((p) => p.id === u.period_id) : null;
                  const sObj = u.session_id ? sessions.find((s) => s.id === u.session_id) : null;
                  const scopeLabel = pObj ? `Tiết ${pObj.index_in_session}` : sObj ? `Cả buổi ${sObj.name}` : "Cả ngày";
                  return (
                    <div key={u.id} className="px-3 py-2 flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span className="font-semibold text-slate-900">{tObj?.full_name ?? `GV #${u.teacher_id}`}</span>
                        <span className="ml-2 text-blue-700">[{wObj ? `Tuần ${wObj.week_number}` : "Mọi tuần"}]</span>
                        <span className="ml-2 text-slate-700">
                          {formatWeekday(u.weekday)} — {scopeLabel}
                        </span>
                        {u.reason && <span className="ml-2 text-slate-500">({u.reason})</span>}
                      </div>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => patchUnavailStatusMut.mutate({ teacherId: u.teacher_id, unavailId: u.id, status: "approved" })}
                          className="px-2 py-0.5 rounded bg-emerald-600 text-white cursor-pointer"
                        >
                          Duyệt
                        </button>
                        <button
                          type="button"
                          onClick={() => patchUnavailStatusMut.mutate({ teacherId: u.teacher_id, unavailId: u.id, status: "rejected" })}
                          className="px-2 py-0.5 rounded bg-red-100 text-red-700 cursor-pointer"
                        >
                          Từ chối
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Bộ lọc tìm kiếm giáo viên */}
          <div className="bg-white p-3 rounded-xl border border-slate-200 flex flex-wrap items-center gap-2 text-sm">
            <input
              placeholder="Tìm mã hoặc tên giáo viên..."
              value={teacherSearch}
              onChange={(e) => setTeacherSearch(e.target.value)}
              className="border border-slate-300 rounded-lg px-3 py-1.5 text-sm flex-1 min-w-[200px]"
            />
            <select
              value={teacherSubjectFilter}
              onChange={(e) => setTeacherSubjectFilter(Number(e.target.value))}
              className="border border-slate-300 rounded-lg px-3 py-1.5 text-sm"
            >
              <option value={0}>Tất cả môn dạy</option>
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>{s.name}</option>
              ))}
            </select>
            <select
              value={teacherStatusFilter}
              onChange={(e) => setTeacherStatusFilter(e.target.value as "all" | "active" | "inactive")}
              className="border border-slate-300 rounded-lg px-3 py-1.5 text-sm"
            >
              <option value="all">Tất cả trạng thái</option>
              <option value="active">Đang dạy</option>
              <option value="inactive">Tạm nghỉ / Ngừng dạy</option>
            </select>
            <button
              type="button"
              onClick={() => {
                setBulkAcctResult(null);
                setShowBulkAcctModal(true);
              }}
              className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold cursor-pointer"
            >
              Cấp TK hàng loạt ({teachers.filter((t) => !accountByTeacherId[t.id]).length} GV chưa có)
            </button>
          </div>

          <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 border-b border-slate-200">
                <tr>
                  <th className="p-3">Mã GV</th>
                  <th className="p-3">Họ tên</th>
                  <th className="p-3">Tuần / Ngày</th>
                  <th className="p-3">Trạng thái</th>
                  <th className="p-3 text-right">Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {teachers
                  .filter((t) => {
                    const q = teacherSearch.trim().toLowerCase();
                    if (q && !t.code.toLowerCase().includes(q) && !t.full_name.toLowerCase().includes(q)) return false;
                    if (teacherStatusFilter === "active" && !t.is_active) return false;
                    if (teacherStatusFilter === "inactive" && t.is_active) return false;
                    if (teacherSubjectFilter > 0) {
                      const teaches =
                        teacherSubjects.some((ts) => ts.teacher_id === t.id && ts.subject_id === teacherSubjectFilter) ||
                        assignments.some((a) => a.teacher_id === t.id && a.subject_id === teacherSubjectFilter);
                      if (!teaches) return false;
                    }
                    return true;
                  })
                  .map((t) => (
                  <tr key={t.id} className="border-b border-slate-100">
                    <td className="p-3 font-medium">{t.code}</td>
                    <td className="p-3">{t.full_name}</td>
                    <td className="p-3">
                      {t.max_periods_per_week - (t.reduction_periods ?? 0)} / {t.max_periods_per_day}
                      {(t.reduction_periods ?? 0) > 0 && (
                        <span className="ml-1 text-[11px] text-amber-700">
                          (gốc {t.max_periods_per_week}, giảm {t.reduction_periods}
                          {t.concurrent_role ? ` · ${t.concurrent_role}` : ""})
                        </span>
                      )}
                      {(t.avoid_first_period || t.avoid_morning_last_and_afternoon_first) && (
                        <div className="text-[11px] text-indigo-600 mt-0.5">
                          {[
                            t.avoid_first_period ? "Tránh T1 sáng" : "",
                            t.avoid_morning_last_and_afternoon_first ? "Tránh T5 sáng + T1,2 chiều" : "",
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </div>
                      )}
                    </td>
                    <td className="p-3">
                      <span className={`px-2 py-0.5 rounded text-xs ${t.is_active ? "bg-emerald-100 text-emerald-700" : "bg-amber-100 text-amber-800"}`}>
                        {t.is_active ? "Đang dạy" : "Tạm nghỉ / Ngừng dạy"}
                      </span>
                      <div className="text-[11px] mt-0.5">
                        {accountByTeacherId[t.id] ? (
                          <span className="text-slate-600">TK: <b>{accountByTeacherId[t.id]}</b></span>
                        ) : (
                          <span className="text-slate-400">Chưa có TK</span>
                        )}
                      </div>
                    </td>
                    <td className="p-3 text-right space-x-1.5 whitespace-nowrap">
                      <button
                        onClick={() => {
                          setEditingTeacher({ ...t });
                          const curSubjs = teacherSubjects.filter((ts) => ts.teacher_id === t.id).map((ts) => ts.subject_id);
                          setEditTeacherSubjIds(curSubjs);
                          setAcctUsername(t.code.toLowerCase());
                          setAcctPassword("");
                        }}
                        className="px-2 py-1 rounded border border-slate-300 text-xs hover:bg-slate-50 cursor-pointer"
                      >
                        Sửa
                      </button>
                      <button
                        onClick={() => {
                          setUnavailModalTeacher(t);
                          setUWeekId(0);
                          setUWeekday(2);
                          setUSlotOpt("");
                          setUReason("");
                        }}
                        className="px-2 py-1 rounded border border-indigo-300 bg-indigo-50 text-indigo-800 text-xs hover:bg-indigo-100 cursor-pointer"
                        title="Xem, thêm hoặc duyệt lịch bận của giáo viên"
                      >
                        Lịch bận
                      </button>
                      <button
                        onClick={() => {
                          setSubModalTeacher(t);
                          const firstOther = teachers.find((x) => x.id !== t.id && x.is_active);
                          setSubTeacherId(firstOther?.id ?? 0);
                          setSubWeekId(0);
                          setSubFromWeekId(weeks[0]?.id ?? 0);
                          setSubToWeekId(weeks[weeks.length - 1]?.id ?? weeks[0]?.id ?? 0);
                          setSubClassIds([]);
                        }}
                        className="px-2 py-1 rounded border border-sky-300 bg-sky-50 text-sky-800 text-xs hover:bg-sky-100 cursor-pointer"
                        title="Chuyển phân công sang GV dạy thay khi nghỉ sinh/nghỉ phép"
                      >
                        Dạy thay
                      </button>
                      <button
                        onClick={() => toggleTeacher.mutate(t)}
                        className="px-2 py-1 rounded border border-slate-300 text-xs hover:bg-slate-50 cursor-pointer"
                      >
                        {t.is_active ? "Tạm nghỉ" : "Đi dạy lại"}
                      </button>
                      <button
                        onClick={() => deleteTeacher.mutate(t.id)}
                        className="px-2 py-1 rounded border border-red-200 text-red-600 text-xs hover:bg-red-50 cursor-pointer"
                      >
                        Xoá
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "subjects" && (
        <div className="space-y-4">
          <div className="bg-white p-4 rounded-xl border border-slate-200 grid grid-cols-1 md:grid-cols-4 gap-3">
            <input placeholder="Mã môn" value={sForm.code} onChange={(e) => setSForm({ ...sForm, code: e.target.value })} className="border border-slate-300 rounded-lg px-3 py-2 text-sm" />
            <input placeholder="Tên môn" value={sForm.name} onChange={(e) => setSForm({ ...sForm, name: e.target.value })} className="border border-slate-300 rounded-lg px-3 py-2 text-sm" />
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={sForm.is_heavy} onChange={(e) => setSForm({ ...sForm, is_heavy: e.target.checked })} />
              Môn nặng (ưu tiên sáng)
            </label>
            <button onClick={() => createSubject.mutate()} className="bg-blue-600 text-white rounded-lg px-4 py-2 text-sm font-medium cursor-pointer">
              Thêm môn học
            </button>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 border-b border-slate-200">
                <tr>
                  <th className="p-3">Mã môn</th>
                  <th className="p-3">Tên môn</th>
                  <th className="p-3">Môn nặng</th>
                  <th className="p-3">Phòng chuyên biệt</th>
                </tr>
              </thead>
              <tbody>
                {subjects.map((s) => (
                  <tr key={s.id} className="border-b border-slate-100">
                    <td className="p-3 font-medium">{s.code}</td>
                    <td className="p-3">{s.name}</td>
                    <td className="p-3">{s.is_heavy ? "Có" : "Không"}</td>
                    <td className="p-3">{s.requires_special_room ? s.special_room_type || "Có" : "Không"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "classes" && (
        <div className="space-y-4">
          <div className="bg-white p-4 rounded-xl border border-slate-200 grid grid-cols-1 md:grid-cols-4 gap-3">
            <input placeholder="Tên lớp (VD: 10A1)" value={cForm.name} onChange={(e) => setCForm({ ...cForm, name: e.target.value })} className="border border-slate-300 rounded-lg px-3 py-2 text-sm" />
            <input placeholder="Khối (VD: 10)" value={cForm.grade} onChange={(e) => setCForm({ ...cForm, grade: e.target.value })} className="border border-slate-300 rounded-lg px-3 py-2 text-sm" />
            <select
              value={cForm.homeroom_teacher_id}
              onChange={(e) => setCForm({ ...cForm, homeroom_teacher_id: Number(e.target.value) })}
              className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
            >
              <option value={0}>-- Chọn GVCN (tuỳ chọn) --</option>
              {teachers.map((t) => (
                <option key={t.id} value={t.id}>{t.code} ({t.full_name})</option>
              ))}
            </select>
            <button onClick={() => createClass.mutate()} className="bg-blue-600 text-white rounded-lg px-4 py-2 text-sm font-medium cursor-pointer">
              Thêm lớp học
            </button>
          </div>
          <div className="bg-white p-3 rounded-xl border border-slate-200 flex flex-wrap items-center gap-2 text-sm">
            <input
              placeholder="Tìm tên lớp..."
              value={classSearch}
              onChange={(e) => setClassSearch(e.target.value)}
              className="border border-slate-300 rounded-lg px-3 py-1.5 text-sm w-48"
            />
            <div className="inline-flex rounded-lg border border-slate-300 overflow-hidden text-xs">
              {["all", "10", "11", "12"].map((g) => (
                <button
                  key={g}
                  type="button"
                  onClick={() => setClassGradeFilter(g)}
                  className={`px-3 py-1.5 font-medium cursor-pointer ${
                    classGradeFilter === g ? "bg-blue-600 text-white" : "bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  {g === "all" ? "Tất cả khối" : `Khối ${g}`}
                </button>
              ))}
            </div>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 border-b border-slate-200">
                <tr>
                  <th className="p-3">Tên lớp</th>
                  <th className="p-3">Khối</th>
                  <th className="p-3">GVCN</th>
                  <th className="p-3 text-right">Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {classes
                  .filter((c) => {
                    const q = classSearch.trim().toLowerCase();
                    if (q && !c.name.toLowerCase().includes(q)) return false;
                    if (classGradeFilter !== "all" && c.grade !== classGradeFilter && !c.name.startsWith(classGradeFilter)) {
                      return false;
                    }
                    return true;
                  })
                  .map((c) => (
                  <tr key={c.id} className="border-b border-slate-100">
                    <td className="p-3 font-medium">{c.name}</td>
                    <td className="p-3">{c.grade}</td>
                    <td className="p-3">{c.homeroom_teacher_id ? teacherMap[c.homeroom_teacher_id]?.full_name : "-"}</td>
                    <td className="p-3 text-right space-x-2">
                      <button
                        onClick={() => setEditingClass({ ...c })}
                        className="px-2.5 py-1 rounded border border-slate-300 text-xs hover:bg-slate-50 cursor-pointer"
                      >
                        Sửa
                      </button>
                      <button
                        onClick={() => deleteClass.mutate(c.id)}
                        className="px-2.5 py-1 rounded border border-red-200 text-red-600 text-xs hover:bg-red-50 cursor-pointer"
                      >
                        Xoá
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "assignments" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setAssignViewMode("by_teacher");
                const t0 = bulkTeacherId || teachers[0]?.id || 0;
                const s0 = bulkSubjectId || teacherSubjects.find((ts) => ts.teacher_id === t0)?.subject_id || subjects[0]?.id || 0;
                if (!bulkTeacherId && t0) setBulkTeacherId(t0);
                if (!bulkSubjectId && s0) setBulkSubjectId(s0);
                if (t0 && s0 && bulkClassIds.length === 0) syncBulkSelection(t0, s0);
              }}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                assignViewMode === "by_teacher"
                  ? "bg-blue-600 text-white"
                  : "bg-white border border-slate-300 text-slate-700"
              }`}
            >
              Phân công nhanh theo Giáo viên (Tích chọn lớp)
            </button>
            <button
              type="button"
              onClick={() => setAssignViewMode("list")}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                assignViewMode === "list"
                  ? "bg-blue-600 text-white"
                  : "bg-white border border-slate-300 text-slate-700"
              }`}
            >
              Xem danh sách ({assignments.length} phân công)
            </button>
            <button
              type="button"
              onClick={() => setShowMissingAssigns((v) => !v)}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                showMissingAssigns
                  ? "bg-amber-600 text-white"
                  : "bg-amber-50 border border-amber-300 text-amber-900"
              }`}
            >
              Kiểm tra phân công thiếu
            </button>
          </div>

          {showMissingAssigns && (() => {
            const activeClasses = classes.filter((c) => c.is_active);
            const normalSubjs = subjects.filter((s) => s.is_active && s.variant_kind === "normal");
            const missingRows: Array<{ cls: SchoolClass; missingSubjects: Subject[] }> = [];
            const gradeGroups = new Map<string, SchoolClass[]>();
            for (const c of activeClasses) {
              const g = c.grade || c.name.slice(0, 2);
              const list = gradeGroups.get(g) ?? [];
              list.push(c);
              gradeGroups.set(g, list);
            }
            for (const [, gClasses] of gradeGroups.entries()) {
              const commonSubjs = normalSubjs.filter((s) => {
                const count = gClasses.filter((c) => assignments.some((a) => a.class_id === c.id && a.subject_id === s.id)).length;
                return count >= Math.ceil(gClasses.length * 0.5);
              });
              for (const c of gClasses) {
                const miss = commonSubjs.filter((s) => !assignments.some((a) => a.class_id === c.id && a.subject_id === s.id));
                if (miss.length > 0) missingRows.push({ cls: c, missingSubjects: miss });
              }
            }
            return (
              <div className="bg-amber-50 border border-amber-300 rounded-xl p-4 space-y-2 text-xs">
                <div className="font-bold text-amber-900">
                  {missingRows.length === 0
                    ? "Tuyệt vời! Tất cả các lớp đều đã có đủ phân công cho các môn phổ biến trong khối."
                    : `Phát hiện ${missingRows.length} lớp có thể còn thiếu phân công GV:`}
                </div>
                {missingRows.length > 0 && (
                  <div className="max-h-48 overflow-y-auto bg-white rounded-lg border border-amber-200 divide-y divide-amber-100">
                    {missingRows.map(({ cls, missingSubjects }) => (
                      <div key={cls.id} className="px-3 py-2 flex flex-wrap items-center gap-2">
                        <span className="font-bold text-slate-900 w-16">{cls.name}</span>
                        <span className="text-red-700">
                          Thiếu: {missingSubjects.map((s) => s.name).join(", ")}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })()}

          {assignViewMode === "by_teacher" ? (
            (() => {
              const effTeacherId = bulkTeacherId || teachers[0]?.id || 0;
              const effSubjectId =
                bulkSubjectId ||
                teacherSubjects.find((ts) => ts.teacher_id === effTeacherId)?.subject_id ||
                subjects[0]?.id ||
                0;
              const teacherSubIds = new Set(
                teacherSubjects.filter((ts) => ts.teacher_id === effTeacherId).map((ts) => ts.subject_id),
              );
              const sortedSubjsForTeacher = [...subjects].sort((a, b) => {
                const aHas = teacherSubIds.has(a.id) ? 0 : 1;
                const bHas = teacherSubIds.has(b.id) ? 0 : 1;
                if (aHas !== bHas) return aHas - bHas;
                return a.name.localeCompare(b.name);
              });
              const grades = ["12", "11", "10"];

              return (
                <div className="bg-white p-4 rounded-xl border border-slate-200 space-y-4">
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-slate-600 mb-1">1. Chọn Giáo viên</label>
                      <select
                        value={effTeacherId}
                        onChange={(e) => handleBulkTeacherChange(Number(e.target.value))}
                        className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
                      >
                        {teachers.map((t) => (
                          <option key={t.id} value={t.id}>
                            {t.code}
                            {t.full_name !== t.code ? ` (${t.full_name})` : ""}
                            {!t.is_active ? " [Tạm nghỉ]" : ""}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-600 mb-1">2. Chọn Môn phụ trách</label>
                      <select
                        value={effSubjectId}
                        onChange={(e) => handleBulkSubjectChange(Number(e.target.value))}
                        className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
                      >
                        {sortedSubjsForTeacher.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name}
                            {teacherSubIds.has(s.id) ? " ★ (Chuyên môn GV)" : ""}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="flex items-end gap-2">
                      <button
                        type="button"
                        onClick={() => syncBulkSelection(effTeacherId, effSubjectId)}
                        className="px-3 py-2 rounded-lg border border-slate-300 text-xs font-medium hover:bg-slate-50 cursor-pointer"
                      >
                        Tải lớp hiện tại
                      </button>
                      <button
                        type="button"
                        onClick={() => bulkAssignByTeacherMut.mutate()}
                        disabled={bulkAssignByTeacherMut.isPending}
                        className="flex-1 bg-blue-600 hover:bg-blue-700 text-white rounded-lg px-4 py-2 text-sm font-medium cursor-pointer"
                      >
                        {bulkAssignByTeacherMut.isPending
                          ? "Đang lưu..."
                          : `Lưu phân công (${bulkClassIds.length} lớp)`}
                      </button>
                    </div>
                  </div>

                  <div className="space-y-3">
                    {grades.map((g) => {
                      const gClasses = classes
                        .filter((c) => (c.grade ?? c.name.slice(0, 2)) === g)
                        .sort((a, b) => a.name.localeCompare(b.name));
                      if (gClasses.length === 0) return null;
                      return (
                        <div key={g} className="border border-slate-200 rounded-lg p-3 space-y-2">
                          <div className="flex items-center justify-between">
                            <span className="text-xs font-bold text-slate-700">Khối {g} ({gClasses.length} lớp)</span>
                            <div className="space-x-2 text-xs">
                              <button
                                type="button"
                                onClick={() =>
                                  setBulkClassIds((prev) =>
                                    Array.from(new Set([...prev, ...gClasses.map((c) => c.id)])),
                                  )
                                }
                                className="text-blue-600 hover:underline cursor-pointer"
                              >
                                Chọn cả khối {g}
                              </button>
                              <button
                                type="button"
                                onClick={() =>
                                  setBulkClassIds((prev) =>
                                    prev.filter((id) => !gClasses.some((c) => c.id === id)),
                                  )
                                }
                                className="text-slate-500 hover:underline cursor-pointer"
                              >
                                Bỏ chọn khối {g}
                              </button>
                            </div>
                          </div>
                          <div className="grid grid-cols-3 sm:grid-cols-5 md:grid-cols-7 gap-2">
                            {gClasses.map((c) => {
                              const checked = bulkClassIds.includes(c.id);
                              const curAsn = assignments.find(
                                (a) => a.class_id === c.id && a.subject_id === effSubjectId,
                              );
                              const otherTeacher =
                                curAsn && curAsn.teacher_id !== effTeacherId
                                  ? teacherMap[curAsn.teacher_id]?.code
                                  : null;
                              return (
                                <button
                                  key={c.id}
                                  type="button"
                                  onClick={() =>
                                    setBulkClassIds((prev) =>
                                      checked ? prev.filter((id) => id !== c.id) : [...prev, c.id],
                                    )
                                  }
                                  className={`p-2 rounded-lg border text-left transition cursor-pointer ${
                                    checked
                                      ? "bg-blue-600 text-white border-blue-600"
                                      : "bg-slate-50 text-slate-800 border-slate-200 hover:border-blue-400"
                                  }`}
                                >
                                  <div className="text-xs font-bold">{c.name}</div>
                                  <div
                                    className={`text-[10px] truncate ${
                                      checked ? "text-blue-100" : "text-slate-500"
                                    }`}
                                  >
                                    {otherTeacher ? `Hiện: ${otherTeacher}` : checked ? "Đã chọn" : "Trống"}
                                  </div>
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })()
          ) : (
            <>
              <div className="bg-white p-4 rounded-xl border border-slate-200 grid grid-cols-1 md:grid-cols-4 gap-3">
                <select value={aForm.class_id} onChange={(e) => setAForm({ ...aForm, class_id: Number(e.target.value) })} className="border border-slate-300 rounded-lg px-3 py-2 text-sm">
                  <option value={0}>-- Chọn lớp --</option>
                  {classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
                <select value={aForm.subject_id} onChange={(e) => setAForm({ ...aForm, subject_id: Number(e.target.value) })} className="border border-slate-300 rounded-lg px-3 py-2 text-sm">
                  <option value={0}>-- Chọn môn --</option>
                  {subjects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
                <select value={aForm.teacher_id} onChange={(e) => setAForm({ ...aForm, teacher_id: Number(e.target.value) })} className="border border-slate-300 rounded-lg px-3 py-2 text-sm">
                  <option value={0}>-- Chọn giáo viên --</option>
                  {getTeachersForSubject(aForm.subject_id).map((t) => (
                    <option key={t.id} value={t.id}>
                      {formatTeacherWithClasses(t, aForm.subject_id || undefined)}
                    </option>
                  ))}
                </select>
                <button onClick={() => createAssignment.mutate()} className="bg-blue-600 text-white rounded-lg px-4 py-2 text-sm font-medium cursor-pointer">
                  Lưu phân công
                </button>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="text-slate-600 font-medium">Lọc nhanh:</span>
                <select
                  value={assignFilterClassId}
                  onChange={(e) => setAssignFilterClassId(Number(e.target.value))}
                  className="border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white"
                >
                  <option value={0}>Tất cả lớp</option>
                  {classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
                <select
                  value={assignFilterTeacherId}
                  onChange={(e) => setAssignFilterTeacherId(Number(e.target.value))}
                  className="border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white"
                >
                  <option value={0}>Tất cả giáo viên</option>
                  {teachers.map((t) => <option key={t.id} value={t.id}>{t.code}</option>)}
                </select>
              </div>
              <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
                <table className="w-full text-sm text-left">
                  <thead className="bg-slate-50 border-b border-slate-200">
                    <tr>
                      <th className="p-3">Lớp</th>
                      <th className="p-3">Môn học</th>
                      <th className="p-3">Giáo viên</th>
                      <th className="p-3 text-right">Thao tác</th>
                    </tr>
                  </thead>
                  <tbody>
                    {assignments
                      .filter((a) => (!assignFilterClassId || a.class_id === assignFilterClassId) && (!assignFilterTeacherId || a.teacher_id === assignFilterTeacherId))
                      .map((a) => (
                        <tr key={a.id} className="border-b border-slate-100">
                          <td className="p-3 font-medium">{classMap[a.class_id]?.name}</td>
                          <td className="p-3">{subjectMap[a.subject_id]?.name}</td>
                          <td className="p-3">{teacherMap[a.teacher_id]?.full_name}</td>
                          <td className="p-3 text-right space-x-2">
                            <button
                              onClick={() => {
                                setEditingAssign(a);
                                setEditAssignTeacherId(a.teacher_id);
                              }}
                              className="px-2.5 py-1 rounded border border-slate-300 text-xs hover:bg-slate-50 cursor-pointer"
                            >
                              Đổi GV
                            </button>
                            <button
                              onClick={() => deleteAssignment.mutate(a.id)}
                              className="px-2.5 py-1 rounded border border-red-200 text-red-600 text-xs hover:bg-red-50 cursor-pointer"
                            >
                              Xoá
                            </button>
                          </td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}

      {tab === "schedule" && (
        <div className="space-y-4">
          <div className="bg-white p-4 rounded-xl border border-slate-200 space-y-3">
            <h2 className="font-semibold text-slate-900">Tự động tính giờ học từ giờ vào lớp</h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Giờ vào học Sáng (+15p đầu giờ, tiết 45p, ra chơi 5p)
                </label>
                <input
                  type="time"
                  value={morningStartTime}
                  onChange={(e) => setMorningStartTime(e.target.value)}
                  className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Giờ vào học Chiều (Tiết 1,2: 1h30p · ra chơi 15p · Tiết 3,4: 1h30p)
                </label>
                <input
                  type="time"
                  value={afternoonStartTime}
                  onChange={(e) => setAfternoonStartTime(e.target.value)}
                  className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
                />
              </div>
              <button
                type="button"
                onClick={() => applyAutoTimes.mutate()}
                disabled={applyAutoTimes.isPending}
                className="bg-blue-600 hover:bg-blue-700 text-white rounded-lg px-4 py-2 text-sm font-medium cursor-pointer"
              >
                {applyAutoTimes.isPending ? "Đang tính..." : "Áp dụng giờ học"}
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="bg-white p-4 rounded-xl border border-slate-200">
              <div className="flex items-center justify-between mb-2">
                <h2 className="font-semibold">Khung buổi &amp; tiết học</h2>
                <button
                  type="button"
                  onClick={() => setShowMorningPeriods((v) => !v)}
                  className="text-xs text-blue-600 hover:underline cursor-pointer"
                >
                  {showMorningPeriods ? "Ẩn buổi sáng" : "Hiện buổi sáng"}
                </button>
              </div>
              {sessions
                .filter((s) => showMorningPeriods || s.order_index !== 1)
                .map((s) => (
                <div key={s.id} className="mb-3">
                  <div className="font-medium text-blue-700">{s.name}</div>
                  <ul className="text-sm text-slate-600 pl-4 list-disc">
                    {periods.filter((p) => p.session_id === s.id).map((p) => (
                      <li key={p.id}>
                        {s.order_index === 2
                          ? p.index_in_session === 1
                            ? "Tiết 1,2"
                            : p.index_in_session === 2
                              ? "Tiết 3,4"
                              : `Tiết ${p.index_in_session}`
                          : `Tiết ${p.index_in_session}`}
                        : <b>{p.start_time ?? "--"} - {p.end_time ?? "--"}</b>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
            <div className="bg-white p-4 rounded-xl border border-slate-200">
              <h2 className="font-semibold mb-2">Danh sách tuần học</h2>
              <ul className="space-y-2 text-sm max-h-72 overflow-y-auto">
                {weeks.map((w) => (
                  <li key={w.id} className="p-2 rounded bg-slate-50 border border-slate-200 flex items-center justify-between gap-2">
                    <div>
                      <span className="font-medium">Tuần {w.week_number} / {w.year}</span>
                      <span className="ml-2 text-slate-500 text-xs">{w.start_date} → {w.end_date}</span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => setEditingWeek({ ...w })}
                        className="px-2 py-0.5 rounded border border-slate-300 bg-white text-xs hover:bg-slate-100 cursor-pointer"
                      >
                        Sửa
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          if (window.confirm(`Xoá Tuần ${w.week_number}/${w.year}?`)) deleteWeekMut.mutate(w.id);
                        }}
                        className="px-2 py-0.5 rounded border border-red-200 text-red-600 bg-white text-xs hover:bg-red-50 cursor-pointer"
                      >
                        Xoá
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}

      {tab === "rooms" && (
        <div className="space-y-4">
          <div className="bg-white p-4 rounded-xl border border-slate-200 grid grid-cols-1 md:grid-cols-4 gap-3">
            <input placeholder="Tên phòng" value={rForm.name} onChange={(e) => setRForm({ ...rForm, name: e.target.value })} className="border border-slate-300 rounded-lg px-3 py-2 text-sm" />
            <input type="number" placeholder="Sức chứa" value={rForm.capacity} onChange={(e) => setRForm({ ...rForm, capacity: Number(e.target.value) })} className="border border-slate-300 rounded-lg px-3 py-2 text-sm" />
            <input placeholder="Loại phòng (normal/lab)" value={rForm.room_type} onChange={(e) => setRForm({ ...rForm, room_type: e.target.value })} className="border border-slate-300 rounded-lg px-3 py-2 text-sm" />
            <button onClick={() => createRoom.mutate()} className="bg-blue-600 text-white rounded-lg px-4 py-2 text-sm font-medium cursor-pointer">
              Thêm phòng
            </button>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 p-4">
            <ul className="space-y-1 text-sm">
              {rooms.map((r) => (
                <li key={r.id}>{r.name} (Sức chứa: {r.capacity ?? "-"}, Loại: {r.room_type ?? "-"})</li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {tab === "settings" && settings && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="bg-white p-6 rounded-xl border border-slate-200 space-y-4">
            <h2 className="font-semibold text-slate-900">Cài đặt chung &amp; Bộ xếp lịch</h2>
            <label className="flex items-center justify-between text-sm">
              <span>Bật Chủ Nhật (Thứ 8)</span>
              <input
                type="checkbox"
                checked={settings.active_weekdays.includes(8)}
                onChange={(e) =>
                  updateSetting.mutate({
                    active_weekdays: e.target.checked ? [2, 3, 4, 5, 6, 7, 8] : [2, 3, 4, 5, 6, 7],
                  })
                }
              />
            </label>
            <label className="flex items-center justify-between text-sm">
              <span>Lịch bận GV cần admin duyệt</span>
              <input
                type="checkbox"
                checked={settings.require_unavailability_approval}
                onChange={(e) => updateSetting.mutate({ require_unavailability_approval: e.target.checked })}
              />
            </label>
            <div className="flex items-center justify-between text-sm">
              <span>Ngưỡng tiết liên tiếp tối đa trong buổi</span>
              <input
                type="number"
                className="w-24 border border-slate-300 rounded px-2 py-1 text-right"
                value={settings.max_consecutive_periods}
                onChange={(e) => updateSetting.mutate({ max_consecutive_periods: Number(e.target.value) })}
              />
            </div>
            <div className="flex items-center justify-between text-sm">
              <span>Thời gian giải tối đa (giây)</span>
              <select
                value={settings.solver_timeout_seconds}
                onChange={(e) => updateSetting.mutate({ solver_timeout_seconds: Number(e.target.value) })}
                className="w-28 border border-slate-300 rounded px-2 py-1"
              >
                <option value={15}>15 giây</option>
                <option value={30}>30 giây</option>
                <option value={60}>60 giây</option>
                <option value={120}>120 giây</option>
              </select>
            </div>
            <div className="pt-3 border-t border-slate-100 flex items-center justify-between">
              <div className="text-xs text-slate-500">
                Xuất toàn bộ GV, môn, lớp, phân công, tuần học ra file JSON để lưu trữ.
              </div>
              <button
                type="button"
                onClick={handleDownloadBackup}
                className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-900 text-white text-xs font-medium shrink-0 cursor-pointer"
              >
                Sao lưu dữ liệu (.json)
              </button>
            </div>
            <div className="pt-3 border-t border-slate-100 flex items-center justify-between gap-2">
              <div className="text-xs">
                <span className="font-semibold text-slate-800">Kết nối Firebase: </span>
                {fbStatus?.connected ? (
                  <span className="text-emerald-700 font-medium">Đã kết nối ({fbStatus.project_id})</span>
                ) : fbStatus?.configured ? (
                  <span className="text-red-600">Lỗi kết nối ({fbStatus.detail ?? "kiểm tra Firestore"})</span>
                ) : (
                  <span className="text-slate-400">Chưa cấu hình</span>
                )}
              </div>
              <button
                type="button"
                disabled={!fbStatus?.connected || syncFirebaseBackupMut.isPending}
                onClick={() => syncFirebaseBackupMut.mutate()}
                className="px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white text-xs font-medium shrink-0 cursor-pointer"
              >
                {syncFirebaseBackupMut.isPending ? "Đang đồng bộ..." : "Đồng bộ lên Firebase"}
              </button>
            </div>
          </div>

          <div className="bg-white p-6 rounded-xl border border-slate-200 space-y-5">
            {(() => {
              const aftSession = sessions.find((s) => s.order_index === 2);
              if (!aftSession) return null;
              const wdList = settings.active_weekdays ?? [2, 3, 4, 5, 6, 7];
              return (
                <div className="space-y-2">
                  <h2 className="font-semibold text-slate-900">Các ngày học Buổi chiều cố định</h2>
                  <p className="text-xs text-slate-500">
                    Bỏ chọn ngày nào thì hệ thống tự động nghỉ buổi chiều ngày đó ở mọi tuần (VD: nghỉ chiều Thứ 7).
                  </p>
                  <div className="flex flex-wrap gap-2 pt-1">
                    {wdList.map((wd) => {
                      const sw = sessionWeekdays.find((x) => x.session_id === aftSession.id && x.weekday === wd);
                      const isActive = sw ? sw.is_active : wd !== 8;
                      return (
                        <button
                          key={wd}
                          type="button"
                          onClick={() =>
                            toggleSessionWeekdayMut.mutate({
                              session_id: aftSession.id,
                              weekday: wd,
                              is_active: !isActive,
                            })
                          }
                          className={`px-3 py-1.5 rounded-lg text-xs font-semibold border cursor-pointer ${
                            isActive
                              ? "bg-emerald-600 text-white border-emerald-600"
                              : "bg-slate-100 text-slate-500 border-slate-300 line-through"
                          }`}
                        >
                          {formatWeekday(wd)}
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            })()}

            <div className="pt-4 border-t border-slate-100 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-semibold text-slate-900">Bật/Tắt nhanh +3,4 học bù theo Khối</h2>
                <select
                  value={activeP34WeekId}
                  onChange={(e) => setP34CfgWeekId(Number(e.target.value))}
                  className="border border-slate-300 rounded px-2 py-1 text-xs"
                >
                  {weeks.map((w) => (
                    <option key={w.id} value={w.id}>
                      Tuần {w.week_number}/{w.year}
                    </option>
                  ))}
                </select>
              </div>
              <div className="grid grid-cols-3 gap-2 text-xs">
                {["10", "11", "12"].map((g) => (
                  <div key={g} className="p-2.5 rounded-lg border border-slate-200 bg-slate-50 space-y-1.5 text-center">
                    <div className="font-bold text-slate-800">Khối {g}</div>
                    <div className="flex justify-center gap-1">
                      <button
                        type="button"
                        disabled={activeP34WeekId === 0 || bulkGradeP34Mut.isPending}
                        onClick={() => bulkGradeP34Mut.mutate({ grade: g, enable: true })}
                        className="px-2 py-1 rounded bg-sky-600 text-white cursor-pointer"
                      >
                        Bật +3,4
                      </button>
                      <button
                        type="button"
                        disabled={activeP34WeekId === 0 || bulkGradeP34Mut.isPending}
                        onClick={() => bulkGradeP34Mut.mutate({ grade: g, enable: false })}
                        className="px-2 py-1 rounded border border-slate-300 bg-white text-slate-700 cursor-pointer"
                      >
                        Tắt
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {editingTeacher && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-md w-full p-5 space-y-4 shadow-xl">
            <h3 className="font-bold text-slate-900">Sửa thông tin Giáo viên</h3>
            <div className="space-y-3 text-sm">
              <div>
                <label className="block text-xs text-slate-600 mb-1">Mã GV</label>
                <input
                  value={editingTeacher.code}
                  onChange={(e) => setEditingTeacher({ ...editingTeacher, code: e.target.value })}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Họ tên</label>
                <input
                  value={editingTeacher.full_name}
                  onChange={(e) => setEditingTeacher({ ...editingTeacher, full_name: e.target.value })}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs text-slate-600 mb-1">Định mức tuần</label>
                  <input
                    type="number"
                    value={editingTeacher.max_periods_per_week}
                    onChange={(e) =>
                      setEditingTeacher({ ...editingTeacher, max_periods_per_week: Number(e.target.value) })
                    }
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="block text-xs text-slate-600 mb-1">Tối đa tiết/ngày</label>
                  <input
                    type="number"
                    value={editingTeacher.max_periods_per_day}
                    onChange={(e) =>
                      setEditingTeacher({ ...editingTeacher, max_periods_per_day: Number(e.target.value) })
                    }
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs text-slate-600 mb-1">Chức vụ kiêm nhiệm</label>
                  <input
                    placeholder="VD: GVCN, Tổ trưởng CM..."
                    value={editingTeacher.concurrent_role ?? ""}
                    onChange={(e) =>
                      setEditingTeacher({ ...editingTeacher, concurrent_role: e.target.value || null })
                    }
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="block text-xs text-slate-600 mb-1">
                    Giảm trừ tiết/tuần (còn {Math.max(0, editingTeacher.max_periods_per_week - (editingTeacher.reduction_periods ?? 0))})
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={30}
                    value={editingTeacher.reduction_periods ?? 0}
                    onChange={(e) =>
                      setEditingTeacher({ ...editingTeacher, reduction_periods: Math.max(0, Number(e.target.value) || 0) })
                    }
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                  />
                </div>
              </div>
              <div className="space-y-1.5 pt-1 border-t border-slate-100 text-xs">
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={Boolean(editingTeacher.avoid_first_period)}
                    onChange={(e) =>
                      setEditingTeacher({ ...editingTeacher, avoid_first_period: e.target.checked })
                    }
                  />
                  <span>Hạn chế xếp Tiết 1 sáng (GV nhà xa)</span>
                </label>
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={Boolean(editingTeacher.avoid_morning_last_and_afternoon_first)}
                    onChange={(e) =>
                      setEditingTeacher({
                        ...editingTeacher,
                        avoid_morning_last_and_afternoon_first: e.target.checked,
                      })
                    }
                  />
                  <span>Tránh xếp Tiết cuối sáng + Tiết 1,2 chiều cùng ngày</span>
                </label>
              </div>
              <div className="pt-2 border-t border-slate-100 space-y-1.5">
                <div className="text-xs font-medium text-slate-700">
                  Môn giảng dạy chuyên môn ({editTeacherSubjIds.length} môn)
                </div>
                <div className="flex flex-wrap gap-1.5 max-h-24 overflow-y-auto border border-slate-200 rounded-lg p-2">
                  {subjects.filter((s) => s.is_active).map((s) => {
                    const checked = editTeacherSubjIds.includes(s.id);
                    return (
                      <label key={s.id} className={`inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded border cursor-pointer ${checked ? "bg-blue-50 border-blue-300 text-blue-900" : "bg-slate-50 border-slate-200"}`}>
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() =>
                            setEditTeacherSubjIds((prev) =>
                              checked ? prev.filter((x) => x !== s.id) : [...prev, s.id]
                            )
                          }
                        />
                        <span>{s.name}</span>
                      </label>
                    );
                  })}
                </div>
              </div>
              <div className="pt-2 border-t border-slate-100 space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-slate-700">Tài khoản đăng nhập GV</span>
                  <span className={teacherAcct?.has_account ? "text-emerald-700 font-medium" : "text-slate-400"}>
                    {teacherAcct?.has_account ? `Đang dùng: ${teacherAcct.username}` : "Chưa có tài khoản"}
                  </span>
                </div>
                <div className="grid grid-cols-3 gap-2">
                  <input
                    placeholder="Tên đăng nhập"
                    value={acctUsername}
                    onChange={(e) => setAcctUsername(e.target.value)}
                    className="border border-slate-300 rounded px-2 py-1 text-xs"
                  />
                  <input
                    type="password"
                    placeholder="Mật khẩu mới"
                    value={acctPassword}
                    onChange={(e) => setAcctPassword(e.target.value)}
                    className="border border-slate-300 rounded px-2 py-1 text-xs"
                  />
                  <button
                    type="button"
                    disabled={!acctUsername.trim() || acctPassword.length < 4 || upsertTeacherAccountMut.isPending}
                    onClick={() => upsertTeacherAccountMut.mutate()}
                    className="px-2 py-1 rounded bg-emerald-600 text-white text-xs font-medium disabled:opacity-50 cursor-pointer"
                  >
                    Cấp / Đặt lại MK
                  </button>
                </div>
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
              <button onClick={() => setEditingTeacher(null)} className="px-3 py-1.5 rounded-lg border text-sm cursor-pointer">
                Huỷ
              </button>
              <button
                onClick={() => updateTeacher.mutate(editingTeacher)}
                className="px-4 py-1.5 rounded-lg bg-blue-600 text-white text-sm font-medium cursor-pointer"
              >
                Lưu
              </button>
            </div>
          </div>
        </div>
      )}

      {subModalTeacher && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-md w-full p-5 space-y-4 shadow-xl">
            <h3 className="font-bold text-slate-900">
              Chuyển phân công dạy thay cho {subModalTeacher.code}
            </h3>
            <p className="text-xs text-slate-600">
              Dùng khi giáo viên nghỉ sinh, nghỉ ốm hoặc công tác dài hạn. Toàn bộ lớp đang phân công cho GV này sẽ chuyển sang GV dạy thay.
            </p>
            <div className="space-y-3 text-sm">
              <div>
                <label className="block text-xs text-slate-600 mb-1">Giáo viên dạy thay</label>
                <select
                  value={subTeacherId}
                  onChange={(e) => setSubTeacherId(Number(e.target.value))}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                >
                  {(() => {
                    const origSubjIds = new Set(
                      assignments.filter((a) => a.teacher_id === subModalTeacher.id).map((a) => a.subject_id),
                    );
                    const sameSubjectTeachers = teachers.filter(
                      (x) =>
                        x.id !== subModalTeacher.id &&
                        x.is_active &&
                        (origSubjIds.size === 0 ||
                          teacherSubjects.some((ts) => ts.teacher_id === x.id && origSubjIds.has(ts.subject_id)) ||
                          assignments.some((a) => a.teacher_id === x.id && origSubjIds.has(a.subject_id))),
                    );
                    const list =
                      sameSubjectTeachers.length > 0
                        ? sameSubjectTeachers
                        : teachers.filter((x) => x.id !== subModalTeacher.id && x.is_active);
                    return list.map((x) => (
                      <option key={x.id} value={x.id}>
                        {formatTeacherWithClasses(x)}
                      </option>
                    ));
                  })()}
                </select>
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Phạm vi áp dụng</label>
                <select
                  value={subWeekId}
                  onChange={(e) => setSubWeekId(Number(e.target.value))}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                >
                  <option value={0}>Toàn bộ phân công mặc định (+ chuyển trạng thái Tạm nghỉ)</option>
                  <option value={-1}>Theo khoảng tuần (Nghỉ dài hạn / Thai sản)</option>
                  {weeks.map((w) => (
                    <option key={w.id} value={w.id}>
                      Chỉ Tuần {w.week_number}/{w.year} ({w.start_date})
                    </option>
                  ))}
                </select>
              </div>
              {subWeekId === -1 && (
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-xs text-slate-600 mb-1">Từ tuần</label>
                    <select
                      value={subFromWeekId}
                      onChange={(e) => setSubFromWeekId(Number(e.target.value))}
                      className="w-full border border-slate-300 rounded-lg px-2 py-1.5 text-xs"
                    >
                      {weeks.map((w) => (
                        <option key={w.id} value={w.id}>
                          Tuần {w.week_number}/{w.year}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs text-slate-600 mb-1">Đến tuần</label>
                    <select
                      value={subToWeekId}
                      onChange={(e) => setSubToWeekId(Number(e.target.value))}
                      className="w-full border border-slate-300 rounded-lg px-2 py-1.5 text-xs"
                    >
                      {weeks.map((w) => (
                        <option key={w.id} value={w.id}>
                          Tuần {w.week_number}/{w.year}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              )}
              {(() => {
                const origClasses = Array.from(
                  new Set(assignments.filter((a) => a.teacher_id === subModalTeacher.id).map((a) => a.class_id))
                );
                if (origClasses.length === 0) return null;
                return (
                  <div>
                    <label className="block text-xs text-slate-600 mb-1">
                      Chọn lớp dạy thay (để trống = tất cả {origClasses.length} lớp)
                    </label>
                    <div className="flex flex-wrap gap-1.5 max-h-24 overflow-y-auto border border-slate-200 rounded-lg p-2">
                      {origClasses.map((cid) => {
                        const cls = classes.find((c) => c.id === cid);
                        const checked = subClassIds.includes(cid);
                        return (
                          <label key={cid} className="inline-flex items-center gap-1 text-xs cursor-pointer px-1.5 py-0.5 rounded bg-slate-50 border border-slate-200">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() =>
                                setSubClassIds((prev) =>
                                  checked ? prev.filter((x) => x !== cid) : [...prev, cid]
                                )
                              }
                            />
                            <span>{cls?.name ?? cid}</span>
                          </label>
                        );
                      })}
                    </div>
                  </div>
                );
              })()}
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
              <button onClick={() => setSubModalTeacher(null)} className="px-3 py-1.5 rounded-lg border text-sm cursor-pointer">
                Huỷ
              </button>
              <button
                onClick={() => substituteTeacherMut.mutate()}
                disabled={!subTeacherId || substituteTeacherMut.isPending}
                className="px-4 py-1.5 rounded-lg bg-sky-600 text-white text-sm font-medium cursor-pointer"
              >
                Xác nhận chuyển
              </button>
            </div>
          </div>
        </div>
      )}

      {editingClass && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-md w-full p-5 space-y-4 shadow-xl">
            <h3 className="font-bold text-slate-900">Sửa thông tin Lớp học</h3>
            <div className="space-y-3 text-sm">
              <div>
                <label className="block text-xs text-slate-600 mb-1">Tên lớp</label>
                <input
                  value={editingClass.name}
                  onChange={(e) => setEditingClass({ ...editingClass, name: e.target.value })}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Khối</label>
                <input
                  value={editingClass.grade ?? ""}
                  onChange={(e) => setEditingClass({ ...editingClass, grade: e.target.value })}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Giáo viên chủ nhiệm (GVCN)</label>
                <select
                  value={editingClass.homeroom_teacher_id ?? 0}
                  onChange={(e) =>
                    setEditingClass({
                      ...editingClass,
                      homeroom_teacher_id: Number(e.target.value) || null,
                    })
                  }
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                >
                  <option value={0}>-- Chưa phân công GVCN --</option>
                  {teachers.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.code} ({t.full_name})
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
              <button onClick={() => setEditingClass(null)} className="px-3 py-1.5 rounded-lg border text-sm cursor-pointer">
                Huỷ
              </button>
              <button
                onClick={() => updateClass.mutate(editingClass)}
                className="px-4 py-1.5 rounded-lg bg-blue-600 text-white text-sm font-medium cursor-pointer"
              >
                Lưu
              </button>
            </div>
          </div>
        </div>
      )}

      {editingAssign && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-md w-full p-5 space-y-4 shadow-xl">
            <h3 className="font-bold text-slate-900">
              Đổi GV phụ trách: {classMap[editingAssign.class_id]?.name} — {subjectMap[editingAssign.subject_id]?.name}
            </h3>
            <p className="text-xs text-slate-500">
              Chỉ hiển thị các GV dạy môn {subjectMap[editingAssign.subject_id]?.name} và các lớp đang phụ trách:
            </p>
            <select
              value={editAssignTeacherId}
              onChange={(e) => setEditAssignTeacherId(Number(e.target.value))}
              className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 text-sm"
            >
              {getTeachersForSubject(editingAssign.subject_id).map((t) => (
                <option key={t.id} value={t.id}>
                  {formatTeacherWithClasses(t, editingAssign.subject_id)}
                </option>
              ))}
            </select>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
              <button onClick={() => setEditingAssign(null)} className="px-3 py-1.5 rounded-lg border text-sm cursor-pointer">
                Huỷ
              </button>
              <button
                onClick={() => updateAssignment.mutate()}
                className="px-4 py-1.5 rounded-lg bg-blue-600 text-white text-sm font-medium cursor-pointer"
              >
                Lưu thay đổi
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Modal quản lý & duyệt lịch bận của GV */}
      {unavailModalTeacher && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-2xl w-full p-5 space-y-4 shadow-xl max-h-[90vh] flex flex-col">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">
                Lịch bận của GV: {unavailModalTeacher.full_name} ({unavailModalTeacher.code})
              </h3>
              <button type="button" onClick={() => setUnavailModalTeacher(null)} className="text-slate-400 hover:text-slate-700 text-sm cursor-pointer">
                Đóng
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-5 gap-2 text-xs">
              <select value={uWeekId} onChange={(e) => setUWeekId(Number(e.target.value))} className="border border-slate-300 rounded-lg px-2 py-1.5">
                <option value={0}>Mọi tuần</option>
                {weeks.map((w) => (
                  <option key={w.id} value={w.id}>Tuần {w.week_number}/{w.year}</option>
                ))}
              </select>
              <select value={uWeekday} onChange={(e) => setUWeekday(Number(e.target.value))} className="border border-slate-300 rounded-lg px-2 py-1.5">
                {[2, 3, 4, 5, 6, 7].map((wd) => (
                  <option key={wd} value={wd}>{formatWeekday(wd)}</option>
                ))}
              </select>
              <select value={uSlotOpt} onChange={(e) => setUSlotOpt(e.target.value)} className="border border-slate-300 rounded-lg px-2 py-1.5">
                <option value="">Cả ngày</option>
                {sessions.map((s) => (
                  <option key={`us-${s.id}`} value={`session:${s.id}`}>Cả buổi {s.name}</option>
                ))}
                {periods.map((p) => (
                  <option key={p.id} value={String(p.id)}>
                    {sessions.find((s) => s.id === p.session_id)?.name} - Tiết {p.index_in_session}
                  </option>
                ))}
              </select>
              <input placeholder="Lý do..." value={uReason} onChange={(e) => setUReason(e.target.value)} className="border border-slate-300 rounded-lg px-2 py-1.5" />
              <button
                type="button"
                onClick={() => addTeacherUnavailMut.mutate()}
                disabled={addTeacherUnavailMut.isPending}
                className="bg-blue-600 text-white rounded-lg px-3 py-1.5 font-medium cursor-pointer"
              >
                + Thêm bận
              </button>
            </div>

            <div className="overflow-y-auto flex-1 border border-slate-200 rounded-lg divide-y divide-slate-100 text-xs">
              {modalTeacherUnavails.length === 0 ? (
                <div className="p-6 text-center text-slate-400">Giáo viên này chưa có lịch bận nào.</div>
              ) : (
                modalTeacherUnavails.map((u) => {
                  const wObj = u.school_week_id ? weeks.find((w) => w.id === u.school_week_id) : null;
                  const pObj = u.period_id ? periods.find((p) => p.id === u.period_id) : null;
                  const sObj = u.session_id ? sessions.find((s) => s.id === u.session_id) : null;
                  const scopeLabel = pObj ? `Tiết ${pObj.index_in_session}` : sObj ? `Cả buổi ${sObj.name}` : "Cả ngày";
                  return (
                    <div key={u.id} className="px-3 py-2 flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span className="font-semibold text-blue-700 mr-1.5">[{wObj ? `Tuần ${wObj.week_number}` : "Mọi tuần"}]</span>
                        <span className="font-medium text-slate-900">{formatWeekday(u.weekday)} — {scopeLabel}</span>
                        {u.reason && <span className="ml-2 text-slate-500">({u.reason})</span>}
                      </div>
                      <div className="flex items-center gap-1.5">
                        <span className={`px-2 py-0.5 rounded ${u.status === "approved" ? "bg-emerald-100 text-emerald-700" : u.status === "pending" ? "bg-amber-100 text-amber-800" : "bg-red-100 text-red-700"}`}>
                          {u.status}
                        </span>
                        {u.status !== "approved" && (
                          <button
                            type="button"
                            onClick={() => patchUnavailStatusMut.mutate({ teacherId: u.teacher_id, unavailId: u.id, status: "approved" })}
                            className="px-2 py-0.5 rounded bg-emerald-600 text-white cursor-pointer"
                          >
                            Duyệt
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => deleteUnavailMut.mutate({ teacherId: u.teacher_id, unavailId: u.id })}
                          className="px-2 py-0.5 rounded border border-red-200 text-red-600 cursor-pointer"
                        >
                          Xoá
                        </button>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </div>
      )}

      {/* Modal sửa tuần học */}
      {editingWeek && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-md w-full p-5 space-y-4 shadow-xl">
            <h3 className="font-bold text-slate-900">Sửa thông tin Tuần học</h3>
            <div className="grid grid-cols-2 gap-3 text-sm">
              <div>
                <label className="block text-xs text-slate-600 mb-1">Số tuần</label>
                <input
                  type="number"
                  value={editingWeek.week_number}
                  onChange={(e) => setEditingWeek({ ...editingWeek, week_number: Number(e.target.value) })}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Năm</label>
                <input
                  type="number"
                  value={editingWeek.year}
                  onChange={(e) => setEditingWeek({ ...editingWeek, year: Number(e.target.value) })}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Ngày bắt đầu (Thứ 2)</label>
                <input
                  type="date"
                  value={editingWeek.start_date}
                  onChange={(e) => setEditingWeek({ ...editingWeek, start_date: e.target.value })}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Ngày kết thúc</label>
                <input
                  type="date"
                  value={editingWeek.end_date}
                  onChange={(e) => setEditingWeek({ ...editingWeek, end_date: e.target.value })}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
              <button type="button" onClick={() => setEditingWeek(null)} className="px-3 py-1.5 rounded-lg border text-sm cursor-pointer">
                Huỷ
              </button>
              <button
                type="button"
                onClick={() => updateWeekMut.mutate(editingWeek)}
                disabled={updateWeekMut.isPending}
                className="px-4 py-1.5 rounded-lg bg-blue-600 text-white text-sm font-medium cursor-pointer"
              >
                Lưu tuần học
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Modal cấp tài khoản hàng loạt cho GV */}
      {showBulkAcctModal && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-lg w-full p-5 space-y-4 shadow-xl max-h-[90vh] flex flex-col">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">Cấp tài khoản đăng nhập hàng loạt cho GV</h3>
              <button type="button" onClick={() => setShowBulkAcctModal(false)} className="text-slate-400 hover:text-slate-700 text-sm cursor-pointer">
                Đóng
              </button>
            </div>

            {!bulkAcctResult ? (
              <div className="space-y-3 text-sm">
                <p className="text-xs text-slate-600">
                  Hệ thống sẽ tự động tạo tên đăng nhập không dấu theo <b>Mã GV</b> (VD: <code>Thúy</code> → <code>thuy</code>) cho toàn bộ{" "}
                  <b>{teachers.filter((t) => !accountByTeacherId[t.id]).length}</b> giáo viên chưa có tài khoản.
                </p>
                <div>
                  <label className="block text-xs text-slate-600 mb-1">Mật khẩu mặc định ban đầu (tối thiểu 4 ký tự)</label>
                  <input
                    type="text"
                    value={bulkDefaultPwd}
                    onChange={(e) => setBulkDefaultPwd(e.target.value)}
                    className="w-full border border-slate-300 rounded-lg px-3 py-1.5"
                  />
                </div>
                <label className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={bulkCleanupOrphans}
                    onChange={(e) => setBulkCleanupOrphans(e.target.checked)}
                  />
                  <span>Dọn các tài khoản mẫu cũ không gắn với GV nào (gv01..gv10)</span>
                </label>
                <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
                  <button type="button" onClick={() => setShowBulkAcctModal(false)} className="px-3 py-1.5 rounded-lg border text-sm cursor-pointer">
                    Huỷ
                  </button>
                  <button
                    type="button"
                    disabled={bulkDefaultPwd.length < 4 || bulkCreateAccountsMut.isPending}
                    onClick={() => bulkCreateAccountsMut.mutate()}
                    className="px-4 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm font-medium cursor-pointer"
                  >
                    {bulkCreateAccountsMut.isPending ? "Đang cấp..." : "Xác nhận cấp tài khoản"}
                  </button>
                </div>
              </div>
            ) : (
              <div className="space-y-3 flex-1 flex flex-col min-h-0">
                <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-900">
                  Đã tạo <b>{bulkAcctResult.created_count}</b> tài khoản mới (mật khẩu ban đầu: <b>{bulkDefaultPwd}</b>)
                  {bulkAcctResult.cleaned_orphans > 0 ? ` và đã dọn ${bulkAcctResult.cleaned_orphans} TK mẫu cũ` : ""}.
                </div>
                {bulkAcctResult.accounts.length > 0 && (
                  <div className="overflow-y-auto flex-1 border border-slate-200 rounded-lg max-h-60">
                    <table className="w-full text-xs text-left">
                      <thead className="bg-slate-50 sticky top-0">
                        <tr>
                          <th className="px-2.5 py-1.5">Mã GV</th>
                          <th className="px-2.5 py-1.5">Họ tên</th>
                          <th className="px-2.5 py-1.5">Tên đăng nhập</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {bulkAcctResult.accounts.map((a) => (
                          <tr key={a.teacher_id}>
                            <td className="px-2.5 py-1.5 font-medium">{a.code}</td>
                            <td className="px-2.5 py-1.5">{a.full_name}</td>
                            <td className="px-2.5 py-1.5 font-semibold text-blue-700">{a.username}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                <div className="flex justify-between gap-2 pt-2 border-t border-slate-100">
                  <button
                    type="button"
                    onClick={() => {
                      const csv = [
                        "\uFEFFMa_GV,Ho_ten,Ten_dang_nhap,Mat_khau_mac_dinh",
                        ...bulkAcctResult.accounts.map(
                          (a) => `"${a.code}","${a.full_name}","${a.username}","${bulkDefaultPwd}"`,
                        ),
                      ].join("\n");
                      const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
                      const url = URL.createObjectURL(blob);
                      const link = document.createElement("a");
                      link.href = url;
                      link.download = "tai-khoan-giao-vien.csv";
                      link.click();
                      URL.revokeObjectURL(url);
                    }}
                    className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs font-medium hover:bg-slate-50 cursor-pointer"
                  >
                    Tải danh sách (.csv)
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowBulkAcctModal(false)}
                    className="px-4 py-1.5 rounded-lg bg-blue-600 text-white text-sm font-medium cursor-pointer"
                  >
                    Đóng
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
