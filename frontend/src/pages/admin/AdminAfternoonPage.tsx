import { Fragment, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, BarChart3, CalendarOff, CheckCircle2, Copy, Eraser, FileSpreadsheet, Lock, Plus, Printer, Sparkles, Trash2, Unlock, UserSearch } from "lucide-react";
import { ApiError, apiFetch, getStoredToken } from "../../api/client";
import type {
  AfternoonRequest,
  AfternoonSolveResponse,
  Assignment,
  ClassBlockedSlot,
  LessonGroup,
  Period,
  ScheduleSession,
  SchoolClass,
  SchoolEvent,
  SchoolWeek,
  Subject,
  SystemSettings,
  Teacher,
  TeacherSubject,
  TimetableEntry,
} from "../../types";
import { formatWeekday } from "../../utils/dateUtils";

const KIND_LABELS: Record<string, { label: string; badgeClass: string }> = {
  normal: { label: "Thường / Ôn thi", badgeClass: "bg-emerald-50 text-emerald-800 border-emerald-200" },
  makeup: { label: "Bù CT", badgeClass: "bg-sky-50 text-sky-800 border-sky-200" },
  extra: { label: "Hỗ trợ CĐ", badgeClass: "bg-violet-50 text-violet-800 border-violet-200" },
  review: { label: "Ôn thi TN", badgeClass: "bg-amber-50 text-amber-800 border-amber-200" },
};

function addDaysIso(startIso: string, offsetDays: number): string {
  const [y, m, d] = startIso.split("-").map(Number);
  const dt = new Date(y, m - 1, d + offsetDays);
  const dd = String(dt.getDate()).padStart(2, "0");
  const mm = String(dt.getMonth() + 1).padStart(2, "0");
  return `${dd}/${mm}`;
}

function formatGroupLabel(
  subjName: string,
  classIds: number[],
  classMap: Record<number, SchoolClass>,
  allClasses: SchoolClass[],
  kind?: string,
): { shortLabel: string; fullNames: string } {
  const names = classIds.map((cid) => classMap[cid]?.name).filter((n): n is string => Boolean(n));
  const fullNames = names.join(", ");
  if (names.length === 0) {
    return { shortLabel: kind === "hsg" ? `HSG ${subjName}` : subjName, fullNames: kind === "hsg" ? `Đội tuyển HSG ${subjName}` : "" };
  }

  const grades = new Set(
    classIds.map((cid) => {
      const c = classMap[cid];
      return c ? (String(c.grade ?? "") || c.name.slice(0, 2)) : "";
    }),
  );
  if (grades.size === 1) {
    const g = Array.from(grades)[0];
    const gradeClasses = allClasses.filter((c) => c.is_active && (String(c.grade ?? "") || c.name.slice(0, 2)) === g);
    if (gradeClasses.length > 0 && gradeClasses.every((c) => classIds.includes(c.id))) {
      return { shortLabel: `${subjName} (Tất cả ${g})`, fullNames };
    }
  }
  if (names.length <= 3) {
    return { shortLabel: `${subjName} (${names.join(", ")})`, fullNames };
  }
  return { shortLabel: `${subjName} (${names.slice(0, 2).join(", ")} +${names.length - 2})`, fullNames };
}

export function AdminAfternoonPage() {
  const qc = useQueryClient();
  const [selectedWeekId, setSelectedWeekId] = useState<number>(0);
  const [gradeFilter, setGradeFilter] = useState<string>("all");
  const [searchText, setSearchText] = useState<string>("");

  const [banner, setBanner] = useState<{
    type: "ok" | "warn" | "err";
    text: string;
    items?: string[];
  } | null>(null);
  const [unplacedDetails, setUnplacedDetails] = useState<
    Array<{ request_id: number; class_id: number; subject_id: number; teacher_id: number; kind: string; reason: string }>
  >([]);
  const [viewMode, setViewMode] = useState<"class" | "teacher">("class");

  // Modal tạo buổi học ghép nhiều lớp (Lesson Group)
  const [showGroupModal, setShowGroupModal] = useState(false);
  const [lgWeekday, setLgWeekday] = useState<number>(2);
  const [lgPeriodId, setLgPeriodId] = useState<number>(0);
  const [lgSubjectId, setLgSubjectId] = useState<number>(0);
  const [lgTeacherId, setLgTeacherId] = useState<number>(0);
  const [lgKind, setLgKind] = useState<"normal" | "makeup" | "hsg" | "support" | "exam_prep">("support");
  const [lgClassIds, setLgClassIds] = useState<number[]>([]);
  const [lgError, setLgError] = useState<string | null>(null);

  // Modal chỉnh ô trực tiếp trên lưới chiều
  const [editingCell, setEditingCell] = useState<{
    cls: SchoolClass;
    weekday: number;
    period: Period;
    entry?: TimetableEntry;
    blocked?: ClassBlockedSlot;
  } | null>(null);
  const [formSubjectId, setFormSubjectId] = useState<number>(0);
  const [formTeacherId, setFormTeacherId] = useState<number>(0);
  const [formNote, setFormNote] = useState<string>("");

  // Modal lịch nghỉ / sự kiện toàn trường theo tuần
  const [showEventModal, setShowEventModal] = useState(false);
  const [evTitle, setEvTitle] = useState("Họp CB, cơ quan");
  const [evWeekday, setEvWeekday] = useState<number>(5);
  const [evPeriodOpt, setEvPeriodOpt] = useState<string>("all");

  // Modal tạo tuần mới
  const [showNewWeekModal, setShowNewWeekModal] = useState(false);
  const [newWeekYear, setNewWeekYear] = useState<number>(2026);
  const [newWeekNum, setNewWeekNum] = useState<number>(14);
  const [newWeekStart, setNewWeekStart] = useState<string>("2026-12-07");
  const [copyFromCurrent, setCopyFromCurrent] = useState<boolean>(true);
  const [deductScheduled, setDeductScheduled] = useState<boolean>(false);

  // Chế độ Đổi chỗ 2 tiết trực tiếp trên lưới
  const [swapMode, setSwapMode] = useState(false);
  const [swapFirstEntry, setSwapFirstEntry] = useState<TimetableEntry | null>(null);

  // Bảng theo dõi số tiết theo GV & Lớp + highlight GV trên lưới
  const [showStatsPanel, setShowStatsPanel] = useState(false);
  const [statsTab, setStatsTab] = useState<"teacher" | "class">("teacher");
  const [highlightTeacherId, setHighlightTeacherId] = useState<number | null>(null);

  // Modal tìm GV rảnh / dạy thay tức thì
  const [showSubModal, setShowSubModal] = useState(false);
  const [subWeekday, setSubWeekday] = useState<number>(2);
  const [subPeriodId, setSubPeriodId] = useState<number>(0);
  const [subSubjectId, setSubSubjectId] = useState<number>(0);

  // Form thêm yêu cầu buổi chiều
  const [reqClassId, setReqClassId] = useState<number>(0);
  const [reqSubjectId, setReqSubjectId] = useState<number>(0);
  const [reqKind, setReqKind] = useState<"normal" | "makeup" | "extra" | "review">("normal");
  const [reqNote, setReqNote] = useState<string>("");

  // Modal xếp nhanh Full tuần (Học thêm / Học bù) cho 1 lớp
  const [showFullWeekModal, setShowFullWeekModal] = useState(false);
  const [fwClassId, setFwClassId] = useState<number>(0);
  const [fwMode, setFwMode] = useState<"extra" | "makeup">("extra");
  const [fwDays, setFwDays] = useState<number>(6);
  const [fwIncludeP34, setFwIncludeP34] = useState<boolean>(false);
  const [fwSubjectIds, setFwSubjectIds] = useState<number[]>([]);

  // Modal nhập quỹ tiết chung & cấu hình Full tuần / 4-5 buổi
  const [showRemainingModal, setShowRemainingModal] = useState(false);
  const [remTab, setRemTab] = useState<"byClass" | "byTeacher" | "modes">("byClass");
  const [remClassId, setRemClassId] = useState<number>(0);
  const [remTeacherId, setRemTeacherId] = useState<number>(0);
  const [remDraft, setRemDraft] = useState<
    Record<string, { periods: number; kind: "normal" | "makeup" | "extra" | "review" }>
  >({});
  const [gradeModesDraft, setGradeModesDraft] = useState<Record<string, string>>({
    "12": "full",
    "11": "4-5",
    "10": "4-5",
  });
  const [classModesDraft, setClassModesDraft] = useState<Record<string, string>>({});

  const { data: weeks = [] } = useQuery({ queryKey: ["weeks"], queryFn: () => apiFetch<SchoolWeek[]>("/school-weeks") });
  const { data: classes = [] } = useQuery({ queryKey: ["classes"], queryFn: () => apiFetch<SchoolClass[]>("/classes") });
  const { data: teachers = [] } = useQuery({ queryKey: ["teachers"], queryFn: () => apiFetch<Teacher[]>("/teachers") });
  const { data: subjects = [] } = useQuery({ queryKey: ["subjects"], queryFn: () => apiFetch<Subject[]>("/subjects") });
  const { data: teacherSubjects = [] } = useQuery({
    queryKey: ["teacher-subjects"],
    queryFn: () => apiFetch<TeacherSubject[]>("/teacher-subjects"),
  });
  const { data: assignments = [] } = useQuery({ queryKey: ["assignments"], queryFn: () => apiFetch<Assignment[]>("/assignments") });
  const { data: sessions = [] } = useQuery({ queryKey: ["sessions"], queryFn: () => apiFetch<ScheduleSession[]>("/sessions") });
  const { data: periods = [] } = useQuery({ queryKey: ["periods"], queryFn: () => apiFetch<Period[]>("/periods") });
  const { data: settings } = useQuery({ queryKey: ["settings"], queryFn: () => apiFetch<SystemSettings>("/settings") });

  const weekId = selectedWeekId || weeks[0]?.id || 0;
  const activeWeek = weeks.find((w) => w.id === weekId);

  const { data: entries = [] } = useQuery({
    queryKey: ["timetable", weekId],
    queryFn: () => apiFetch<TimetableEntry[]>(`/school-weeks/${weekId}/timetable`),
    enabled: weekId > 0,
  });

  const { data: requests = [] } = useQuery({
    queryKey: ["afternoon-requests", weekId],
    queryFn: () => apiFetch<AfternoonRequest[]>(`/school-weeks/${weekId}/afternoon-requests`),
    enabled: weekId > 0,
  });

  const { data: blockedSlots = [] } = useQuery({
    queryKey: ["blocked-slots", weekId],
    queryFn: () => apiFetch<ClassBlockedSlot[]>(`/class-blocked-slots?school_week_id=${weekId}`),
    enabled: weekId > 0,
  });

  const { data: schoolEvents = [] } = useQuery({
    queryKey: ["school-events", weekId],
    queryFn: () => apiFetch<SchoolEvent[]>(`/school-events?school_week_id=${weekId}`),
    enabled: weekId > 0,
  });

  const { data: lessonGroups = [] } = useQuery({
    queryKey: ["lesson-groups", weekId],
    queryFn: () => apiFetch<LessonGroup[]>(`/lesson-groups?school_week_id=${weekId}`),
    enabled: weekId > 0,
  });

  const { data: quotasData } = useQuery({
    queryKey: ["afternoon-quotas", weekId],
    queryFn: () =>
      apiFetch<{
        quotas: Array<{ class_id: number; subject_id: number; total_periods: number; kind: string }>;
        grade_modes: Record<string, string>;
        class_modes: Record<string, string>;
        taught_by_pair: Record<string, number>;
      }>(`/afternoon-quotas${weekId > 0 ? `?before_week_id=${weekId}` : ""}`),
    enabled: showRemainingModal,
  });

  const { data: weekRules = [] } = useQuery({
    queryKey: ["week-rules", weekId],
    queryFn: () =>
      apiFetch<Array<{ id: number; rule_key: string; value: unknown }>>(`/school-weeks/${weekId}/rules`),
    enabled: weekId > 0,
  });

  const allowP34Set = useMemo(() => {
    const r = weekRules.find((x) => x.rule_key === "afternoon_allow_p34_class_ids");
    if (!r || !Array.isArray(r.value)) return new Set<number>();
    return new Set<number>(r.value.map(Number).filter((n) => !Number.isNaN(n)));
  }, [weekRules]);

  const toggleClassP34Mut = useMutation({
    mutationFn: (classId: number) => {
      const next = new Set(allowP34Set);
      if (next.has(classId)) next.delete(classId);
      else next.add(classId);
      return apiFetch(`/school-weeks/${weekId}/rules`, {
        method: "PUT",
        body: JSON.stringify([
          {
            rule_key: "afternoon_allow_p34_class_ids",
            value: Array.from(next).sort((a, b) => a - b),
            scope_type: "school",
          },
        ]),
      });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["week-rules", weekId] }),
    onError: (e: unknown) => {
      setBanner({ type: "err", text: e instanceof ApiError ? e.message : "Không cập nhật được cấu hình Tiết 3,4." });
    },
  });

  const teacherMap = useMemo(() => Object.fromEntries(teachers.map((t) => [t.id, t])), [teachers]);
  const classMap = useMemo(() => Object.fromEntries(classes.map((c) => [c.id, c])), [classes]);
  const subjectMap = useMemo(() => Object.fromEntries(subjects.map((s) => [s.id, s])), [subjects]);

  const afternoonSession = useMemo(
    () => sessions.find((s) => s.order_index === 2) ?? sessions.find((s) => s.name.toLowerCase().includes("chiều")),
    [sessions],
  );

  const afternoonPeriods = useMemo(
    () =>
      periods
        .filter((p) => afternoonSession && p.session_id === afternoonSession.id)
        .sort((a, b) => a.index_in_session - b.index_in_session),
    [periods, afternoonSession],
  );
  const effectiveSubPeriodId = subPeriodId || afternoonPeriods[0]?.id || 0;

  const { data: availableTeachers = [], isFetching: loadingAvailableTeachers } = useQuery({
    queryKey: ["available-teachers", weekId, subWeekday, effectiveSubPeriodId, subSubjectId],
    queryFn: () => {
      const params = new URLSearchParams({
        weekday: String(subWeekday),
        period_id: String(effectiveSubPeriodId),
      });
      if (subSubjectId > 0) params.set("subject_id", String(subSubjectId));
      return apiFetch<
        Array<{
          teacher_id: number;
          code: string;
          full_name: string;
          matches_subject: boolean;
          week_periods: number;
          max_periods_per_week: number;
        }>
      >(`/school-weeks/${weekId}/available-teachers?${params.toString()}`);
    },
    enabled: showSubModal && weekId > 0 && effectiveSubPeriodId > 0,
  });

  const weekdays = useMemo(() => (settings?.active_weekdays ?? [2, 3, 4, 5, 6, 7]).filter((d) => d >= 2 && d <= 7), [settings]);

  // Sắp xếp lớp theo khối 12 -> 11 -> 10 giống file TKB buổi chiều
  const sortedClasses = useMemo(() => {
    const gradeOrder: Record<string, number> = { "12": 1, "11": 2, "10": 3 };
    return [...classes]
      .filter((c) => c.is_active)
      .filter((c) => gradeFilter === "all" || (c.grade ?? c.name.slice(0, 2)) === gradeFilter)
      .filter((c) => !searchText.trim() || c.name.toLowerCase().includes(searchText.trim().toLowerCase()))
      .sort((a, b) => {
        const ga = gradeOrder[a.grade ?? a.name.slice(0, 2)] ?? 9;
        const gb = gradeOrder[b.grade ?? b.name.slice(0, 2)] ?? 9;
        if (ga !== gb) return ga - gb;
        return a.name.localeCompare(b.name);
      });
  }, [classes, gradeFilter, searchText]);

  const entryLookup = useMemo(() => {
    const m = new Map<string, TimetableEntry>();
    for (const e of entries) {
      m.set(`${e.class_id}-${e.weekday}-${e.period_id}`, e);
    }
    return m;
  }, [entries]);

  const blockedLookup = useMemo(() => {
    const m = new Map<string, ClassBlockedSlot>();
    for (const b of blockedSlots) {
      m.set(`${b.class_id}-${b.weekday}-${b.period_id}`, b);
    }
    return m;
  }, [blockedSlots]);

  const eventLookup = useMemo(() => {
    const schoolMap = new Map<string, SchoolEvent>();
    const classEvMap = new Map<string, SchoolEvent>();
    for (const ev of schoolEvents) {
      if (ev.scope === "school") {
        schoolMap.set(`${ev.weekday}-${ev.period_id}`, ev);
      } else if (ev.class_id) {
        classEvMap.set(`${ev.class_id}-${ev.weekday}-${ev.period_id}`, ev);
      }
    }
    return { schoolMap, classEvMap };
  }, [schoolEvents]);

  // Yêu cầu buổi chiều theo (class_id, subject_id) để tô màu tag Bù/CĐ
  const reqKindLookup = useMemo(() => {
    const m = new Map<string, AfternoonRequest>();
    for (const r of requests) {
      m.set(`${r.class_id}-${r.subject_id}`, r);
    }
    return m;
  }, [requests]);

  const solveMut = useMutation({
    mutationFn: (randomize: boolean) => {
      const seedParam = randomize ? `&random_seed=${Math.floor(Date.now() % 100000) + 1}` : "";
      return apiFetch<AfternoonSolveResponse>(
        `/school-weeks/${weekId}/afternoon-requests/solve?save=true&replace_unlocked=true${seedParam}`,
        { method: "POST" },
      );
    },
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      const unplacedCount = res.unplaced_request_ids.length;
      setUnplacedDetails(res.unplaced_details ?? []);
      setBanner({
        type: unplacedCount > 0 ? "warn" : "ok",
        text: `Xếp buổi chiều (${res.status}): đã xếp ${res.placed_request_ids.length}/${res.placed_request_ids.length + unplacedCount} yêu cầu (${res.created_count} ô) trong ${res.solve_time_seconds.toFixed(3)}s.`,
        items: res.conflicts.length > 0 ? res.conflicts : undefined,
      });
    },
    onError: (e: unknown) => {
      setBanner({ type: "err", text: e instanceof ApiError ? e.message : "Lỗi xếp buổi chiều." });
    },
  });

  const clearAfternoonMut = useMutation({
    mutationFn: () =>
      apiFetch<{ deleted_count: number }>(`/school-weeks/${weekId}/afternoon-timetable`, { method: "DELETE" }),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      setBanner({ type: "ok", text: `Đã xoá ${res.deleted_count} ô chưa khoá của buổi chiều.` });
    },
  });

  const unlockAllBlockedMut = useMutation({
    mutationFn: async () => {
      for (const b of blockedSlots) {
        await apiFetch(`/class-blocked-slots/${b.id}`, { method: "DELETE" });
      }
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["blocked-slots", weekId] });
      setBanner({ type: "ok", text: "Đã mở lại toàn bộ các ô bị chặn (x) trong tuần." });
    },
  });

  const createWeekMut = useMutation({
    mutationFn: async () => {
      const [y, m, d] = newWeekStart.split("-").map(Number);
      const endDt = new Date(y, m - 1, d + 6);
      const endStr = `${endDt.getFullYear()}-${String(endDt.getMonth() + 1).padStart(2, "0")}-${String(endDt.getDate()).padStart(2, "0")}`;
      const created = await apiFetch<SchoolWeek>("/school-weeks", {
        method: "POST",
        body: JSON.stringify({
          year: newWeekYear,
          week_number: newWeekNum,
          start_date: newWeekStart,
          end_date: endStr,
        }),
      });
      if (copyFromCurrent && weekId > 0) {
        await apiFetch(
          `/school-weeks/${created.id}/afternoon-requests/copy-from/${weekId}?deduct_scheduled=${deductScheduled ? "true" : "false"}`,
          { method: "POST" }
        );
      }
      return created;
    },
    onSuccess: (created) => {
      qc.invalidateQueries({ queryKey: ["weeks"] });
      setSelectedWeekId(created.id);
      setShowNewWeekModal(false);
      setBanner({
        type: "ok",
        text: `Đã tạo Tuần ${created.week_number}/${created.year}${copyFromCurrent ? " và sao chép yêu cầu từ tuần trước" : ""}.`,
      });
    },
    onError: (e: unknown) => {
      setBanner({ type: "err", text: e instanceof ApiError ? e.message : "Không tạo được tuần mới (lưu ý ngày bắt đầu phải là Thứ 2)." });
    },
  });

  const createReqMut = useMutation({
    mutationFn: () =>
      apiFetch<AfternoonRequest>(`/school-weeks/${weekId}/afternoon-requests`, {
        method: "POST",
        body: JSON.stringify({
          class_id: reqClassId || sortedClasses[0]?.id,
          subject_id: reqSubjectId || subjects[0]?.id,
          periods: 2,
          block_size: 2,
          kind: reqKind,
          note: reqNote.trim() || null,
        }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["afternoon-requests", weekId] });
      setReqNote("");
    },
    onError: (e: unknown) => {
      setBanner({ type: "err", text: e instanceof ApiError ? e.message : "Không thêm được yêu cầu." });
    },
  });

  const deleteReqMut = useMutation({
    mutationFn: (reqId: number) =>
      apiFetch(`/school-weeks/${weekId}/afternoon-requests/${reqId}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["afternoon-requests", weekId] }),
  });

  const bulkFullWeekMut = useMutation({
    mutationFn: () => {
      const targetCls = fwClassId || sortedClasses[0]?.id;
      return apiFetch<{ created_requests: number }>(
        `/school-weeks/${weekId}/afternoon-requests/bulk-full-week`,
        {
          method: "POST",
          body: JSON.stringify({
            class_id: targetCls,
            mode: fwMode,
            days_count: fwDays,
            subject_ids: fwSubjectIds,
            include_p34: fwIncludeP34,
          }),
        },
      );
    },
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["afternoon-requests", weekId] });
      qc.invalidateQueries({ queryKey: ["week-rules", weekId] });
      setShowFullWeekModal(false);
      setBanner({
        type: "ok",
        text: `Đã tạo nhanh ${res.created_requests} yêu cầu buổi chiều full tuần. Bấm "Xếp tự động buổi chiều" để sắp xếp lên lưới.`,
      });
    },
    onError: (e: unknown) => {
      setBanner({ type: "err", text: e instanceof ApiError ? e.message : "Không tạo được lịch full tuần." });
    },
  });

  const openFullWeekModal = () => {
    const firstClsId = reqClassId || sortedClasses[0]?.id || 0;
    setFwClassId(firstClsId);
    const assignedSubjs = assignments
      .filter((a) => a.class_id === firstClsId)
      .map((a) => a.subject_id)
      .slice(0, 6);
    setFwSubjectIds(assignedSubjs.length > 0 ? assignedSubjs : subjects.slice(0, 4).map((s) => s.id));
    setShowFullWeekModal(true);
  };

  const openRemainingModal = (initialTab: "byClass" | "byTeacher" | "modes" = "byClass") => {
    const draft: Record<string, { periods: number; kind: "normal" | "makeup" | "extra" | "review" }> = {};
    if (quotasData?.quotas && quotasData.quotas.length > 0) {
      for (const q of quotasData.quotas) {
        draft[`${q.class_id}-${q.subject_id}`] = {
          periods: q.total_periods,
          kind: (q.kind as "normal" | "makeup" | "extra" | "review") || "extra",
        };
      }
    } else {
      for (const r of requests) {
        const k = `${r.class_id}-${r.subject_id}`;
        const prev = draft[k];
        draft[k] = {
          periods: (prev?.periods ?? 0) + r.periods,
          kind: (r.kind as "normal" | "makeup" | "extra" | "review") || prev?.kind || "extra",
        };
      }
    }
    if (quotasData?.grade_modes) setGradeModesDraft(quotasData.grade_modes);
    if (quotasData?.class_modes) setClassModesDraft(quotasData.class_modes);
    setRemDraft(draft);
    if (!remClassId && sortedClasses[0]) setRemClassId(sortedClasses[0].id);
    if (!remTeacherId && teachers[0]) setRemTeacherId(teachers[0].id);
    setRemTab(initialTab);
    setShowRemainingModal(true);
  };

  const saveQuotasMut = useMutation({
    mutationFn: async (vars: { andGenerate: boolean }) => {
      const quotas = Object.entries(remDraft)
        .filter(([, v]) => v.periods > 0)
        .map(([k, v]) => {
          const [cid, sid] = k.split("-").map(Number);
          return { class_id: cid, subject_id: sid, total_periods: v.periods, kind: v.kind };
        });
      await apiFetch("/afternoon-quotas", {
        method: "PUT",
        body: JSON.stringify({
          quotas,
          grade_modes: gradeModesDraft,
          class_modes: classModesDraft,
        }),
      });
      if (vars.andGenerate && weekId > 0) {
        return apiFetch<{ classes_processed: number; created_requests: number }>(
          `/school-weeks/${weekId}/afternoon-requests/generate-from-quotas`,
          { method: "POST" },
        );
      }
      return null;
    },
    onSuccess: (genRes, vars) => {
      void qc.invalidateQueries({ queryKey: ["afternoon-quotas", weekId] });
      if (vars.andGenerate) {
        void qc.invalidateQueries({ queryKey: ["afternoon-requests", weekId] });
        setShowRemainingModal(false);
        setBanner({
          type: "ok",
          text: `Đã lưu quỹ tiết chung & tự chia ${genRes?.created_requests ?? 0} buổi (không lặp môn) cho ${genRes?.classes_processed ?? 0} lớp. Bấm "Xếp tự động buổi chiều" để lên lịch!`,
        });
      } else {
        setBanner({ type: "ok", text: "Đã lưu quỹ tiết chung và cấu hình Full tuần / 4-5 buổi." });
      }
    },
    onError: (e: unknown) => {
      setBanner({ type: "err", text: e instanceof ApiError ? e.message : "Không lưu được quỹ tiết chung." });
    },
  });

  const syncRemainingMut = useMutation({
    mutationFn: async (items: Array<{ class_id: number; subject_id: number; remaining_periods: number; kind: string }>) => {
      return apiFetch<{ updated_pairs: number; created_requests: number }>(
        `/school-weeks/${weekId}/afternoon-requests/sync-remaining`,
        {
          method: "POST",
          body: JSON.stringify({ items }),
        }
      );
    },
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["afternoon-requests", weekId] });
      setShowRemainingModal(false);
      setBanner({
        type: "ok",
        text: `Đã cập nhật ${res.updated_pairs} môn (${res.created_requests} buổi yêu cầu). Bấm "Xếp tự động buổi chiều" để sắp xếp.`,
      });
    },
    onError: (e: unknown) => {
      setBanner({ type: "err", text: e instanceof ApiError ? e.message : "Không lưu được số tiết còn lại." });
    },
  });

  const swapMut = useMutation({
    mutationFn: async (body: {
      entry_id_1: number;
      entry_id_2?: number;
      target_weekday?: number;
      target_period_id?: number;
    }) => {
      return apiFetch<{ status: string }>(`/school-weeks/${weekId}/timetable/swap`, {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      setSwapFirstEntry(null);
      setBanner({ type: "ok", text: "Đã hoán đổi / chuyển tiết thành công." });
    },
    onError: (e: unknown) => {
      setSwapFirstEntry(null);
      setBanner({ type: "err", text: e instanceof ApiError ? e.message : "Không thể đổi chỗ 2 tiết (trùng lịch hoặc bị khoá)." });
    },
  });

  const bulkLockMut = useMutation({
    mutationFn: async (body: { is_locked: boolean; class_id?: number; weekday?: number }) => {
      return apiFetch<{ updated_count: number }>(`/school-weeks/${weekId}/timetable/bulk-lock`, {
        method: "POST",
        body: JSON.stringify({
          ...body,
          period_ids: afternoonPeriods.map((p) => p.id),
        }),
      });
    },
    onSuccess: (res, vars) => {
      qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      setBanner({
        type: "ok",
        text: `${vars.is_locked ? "Đã khoá" : "Đã mở khoá"} ${res.updated_count} ô buổi chiều.`,
      });
    },
  });

  const createGroupMut = useMutation({
    mutationFn: async () => {
      setLgError(null);
      return apiFetch("/lesson-groups", {
        method: "POST",
        body: JSON.stringify({
          school_week_id: weekId,
          weekday: lgWeekday,
          period_id: lgPeriodId || afternoonPeriods[0]?.id,
          teacher_id: lgTeacherId,
          subject_id: lgSubjectId,
          kind: lgKind,
          class_ids: lgClassIds,
        }),
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      qc.invalidateQueries({ queryKey: ["lesson-groups", weekId] });
      setLgError(null);
      setShowGroupModal(false);
      setBanner({ type: "ok", text: `Đã tạo buổi học ghép cho ${lgClassIds.length} lớp.` });
    },
    onError: (e: unknown) => {
      if (e instanceof ApiError) {
        const d = e.detail as { message?: string; hard_errors?: Array<{ message: string }> } | undefined;
        const reasons = d?.hard_errors?.map((h) => h.message).join("; ");
        setLgError(reasons ? `${d?.message ?? e.message} (${reasons})` : e.message);
      } else {
        setLgError("Không thể tạo buổi học ghép.");
      }
    },
  });

  const deleteGroupMut = useMutation({
    mutationFn: (groupId: number) => apiFetch(`/lesson-groups/${groupId}`, { method: "DELETE" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      qc.invalidateQueries({ queryKey: ["lesson-groups", weekId] });
      setBanner({ type: "ok", text: "Đã xoá buổi học ghép." });
    },
    onError: (e: unknown) => {
      setBanner({ type: "err", text: e instanceof ApiError ? e.message : "Không thể xoá buổi học ghép." });
    },
  });

  const syncWeekFirebaseMut = useMutation({
    mutationFn: () =>
      apiFetch<{ project_id: string; entries_count: number }>(`/firebase/sync-week/${weekId}`, {
        method: "POST",
      }),
    onSuccess: (res) => {
      setBanner({
        type: "ok",
        text: `Đã đồng bộ ${res.entries_count} tiết tuần này lên Firebase (${res.project_id}).`,
      });
    },
    onError: (e: unknown) => {
      setBanner({ type: "err", text: e instanceof ApiError ? e.message : "Không thể đồng bộ lên Firebase." });
    },
  });

  const saveEntryMut = useMutation({
    mutationFn: async () => {
      if (!editingCell) return;
      if (editingCell.entry) {
        return apiFetch(`/timetable/entries/${editingCell.entry.id}`, {
          method: "PUT",
          body: JSON.stringify({
            subject_id: formSubjectId,
            teacher_id: formTeacherId,
            note: formNote.trim() || null,
          }),
        });
      }
      return apiFetch(`/school-weeks/${weekId}/timetable/entries`, {
        method: "POST",
        body: JSON.stringify({
          weekday: editingCell.weekday,
          period_id: editingCell.period.id,
          class_id: editingCell.cls.id,
          subject_id: formSubjectId,
          teacher_id: formTeacherId,
          note: formNote.trim() || null,
        }),
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      setEditingCell(null);
      setBanner({ type: "ok", text: "Đã lưu tiết buổi chiều." });
    },
    onError: (e: unknown) => {
      setBanner({ type: "err", text: e instanceof ApiError ? e.message : "Không thể lưu tiết." });
    },
  });

  const deleteEntryMut = useMutation({
    mutationFn: (entryId: number) => apiFetch(`/timetable/entries/${entryId}`, { method: "DELETE" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      setEditingCell(null);
    },
  });

  const toggleLockMut = useMutation({
    mutationFn: ({ id, is_locked }: { id: number; is_locked: boolean }) =>
      apiFetch(`/timetable/entries/${id}`, {
        method: "PUT",
        body: JSON.stringify({ is_locked: !is_locked }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      setEditingCell(null);
    },
  });

  const toggleBlockedMut = useMutation({
    mutationFn: async () => {
      if (!editingCell) return;
      if (editingCell.blocked) {
        return apiFetch(`/class-blocked-slots/${editingCell.blocked.id}`, { method: "DELETE" });
      }
      return apiFetch(`/class-blocked-slots`, {
        method: "POST",
        body: JSON.stringify({
          school_week_id: weekId,
          class_id: editingCell.cls.id,
          weekday: editingCell.weekday,
          period_id: editingCell.period.id,
          reason: "Chặn xếp buổi chiều",
        }),
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["blocked-slots", weekId] });
      setEditingCell(null);
    },
  });

  const createEventMut = useMutation({
    mutationFn: async () => {
      const targetPeriods =
        evPeriodOpt === "all"
          ? afternoonPeriods
          : afternoonPeriods.filter((p) => String(p.id) === evPeriodOpt);
      for (const p of targetPeriods) {
        await apiFetch("/school-events", {
          method: "POST",
          body: JSON.stringify({
            school_week_id: weekId,
            weekday: evWeekday,
            period_id: p.id,
            scope: "school",
            title: evTitle.trim(),
            is_blocking: true,
            block_auto: true,
          }),
        });
      }
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["school-events", weekId] });
      setBanner({ type: "ok", text: "Đã thêm lịch nghỉ / sự kiện toàn trường." });
    },
    onError: (e: unknown) => {
      setBanner({ type: "err", text: e instanceof ApiError ? e.message : "Không thêm được sự kiện." });
    },
  });

  const deleteEventMut = useMutation({
    mutationFn: (eventId: number) => apiFetch(`/school-events/${eventId}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["school-events", weekId] }),
  });

  const openCellModal = (cls: SchoolClass, weekday: number, period: Period, entry?: TimetableEntry, blocked?: ClassBlockedSlot) => {
    setEditingCell({ cls, weekday, period, entry, blocked });
    const clsAssign = assignments.find((a) => a.class_id === cls.id);
    setFormSubjectId(entry?.subject_id || clsAssign?.subject_id || subjects[0]?.id || 0);
    setFormTeacherId(entry?.teacher_id || clsAssign?.teacher_id || teachers[0]?.id || 0);
    setFormNote(entry?.note ?? "");
  };

  // Lọc danh sách GV chỉ gồm những GV dạy môn đang chọn trong modal
  const teachersForFormSubject = useMemo(() => {
    const validIds = new Set<number>();
    for (const ts of teacherSubjects) {
      if (ts.subject_id === formSubjectId) validIds.add(ts.teacher_id);
    }
    if (editingCell) {
      for (const a of assignments) {
        if (a.class_id === editingCell.cls.id && a.subject_id === formSubjectId) {
          validIds.add(a.teacher_id);
        }
      }
    }
    if (validIds.size === 0) return teachers;
    return teachers.filter((t) => validIds.has(t.id));
  }, [teacherSubjects, assignments, teachers, formSubjectId, editingCell]);

  // Khi chọn môn trong modal, tự gợi ý GV được phân công cho (lớp, môn) hoặc GV đầu tiên dạy môn đó
  const handleSubjectChange = (newSubId: number) => {
    setFormSubjectId(newSubId);
    const validIds = new Set<number>();
    for (const ts of teacherSubjects) {
      if (ts.subject_id === newSubId) validIds.add(ts.teacher_id);
    }
    if (editingCell) {
      const matched = assignments.find((a) => a.class_id === editingCell.cls.id && a.subject_id === newSubId);
      if (matched) {
        setFormTeacherId(matched.teacher_id);
        return;
      }
    }
    if (!validIds.has(formTeacherId) && validIds.size > 0) {
      const firstId = Array.from(validIds)[0];
      setFormTeacherId(firstId);
    }
  };

  const teachersForGroupSubject = useMemo(() => {
    const validIds = new Set<number>();
    for (const ts of teacherSubjects) {
      if (ts.subject_id === lgSubjectId) validIds.add(ts.teacher_id);
    }
    if (validIds.size === 0) return teachers.filter((t) => t.is_active);
    return teachers.filter((t) => t.is_active && validIds.has(t.id));
  }, [teacherSubjects, teachers, lgSubjectId]);

  const groupEligibleClasses = useMemo(() => {
    const active = classes.filter((c) => c.is_active);
    if (lgKind === "exam_prep") {
      return active.filter((c) => String(c.grade) === "12" || c.name.trim().startsWith("12"));
    }
    return active;
  }, [classes, lgKind]);

  // Thống kê số tiết chiều theo GV và Lớp để theo dõi nhanh
  const afternoonPeriodIdsSet = useMemo(() => new Set(afternoonPeriods.map((p) => p.id)), [afternoonPeriods]);
  const afternoonEntries = useMemo(
    () => entries.filter((e) => afternoonPeriodIdsSet.has(e.period_id)),
    [entries, afternoonPeriodIdsSet],
  );

  const classLockSummaryMap = useMemo(() => {
    const map = new Map<number, { count: number; allLocked: boolean }>();
    for (const e of afternoonEntries) {
      const cur = map.get(e.class_id) ?? { count: 0, allLocked: true };
      cur.count += 1;
      if (!e.is_locked) cur.allLocked = false;
      map.set(e.class_id, cur);
    }
    return map;
  }, [afternoonEntries]);

  const busyClassIdsForGroupSlot = useMemo(() => {
    const effPid = lgPeriodId || afternoonPeriods[0]?.id || 0;
    const set = new Set<number>();
    for (const e of entries) {
      if (e.weekday === lgWeekday && e.period_id === effPid) set.add(e.class_id);
    }
    return set;
  }, [entries, lgWeekday, lgPeriodId, afternoonPeriods]);

  const assignmentByPairMap = useMemo(() => {
    const m = new Map<string, Assignment>();
    for (const a of assignments) {
      m.set(`${a.class_id}-${a.subject_id}`, a);
    }
    return m;
  }, [assignments]);

  const teacherStatsRows = useMemo(() => {
    const counts = new Map<number, number>();
    const dayCounts = new Map<string, number>();
    for (const e of afternoonEntries) {
      counts.set(e.teacher_id, (counts.get(e.teacher_id) ?? 0) + 2);
      const dk = `${e.teacher_id}-${e.weekday}`;
      dayCounts.set(dk, (dayCounts.get(dk) ?? 0) + 2);
    }
    return teachers
      .map((t) => {
        const total = counts.get(t.id) ?? 0;
        let maxDay = 0;
        for (const wd of weekdays) {
          const dc = dayCounts.get(`${t.id}-${wd}`) ?? 0;
          if (dc > maxDay) maxDay = dc;
        }
        return { teacher: t, totalPeriods: total, maxDayPeriods: maxDay };
      })
      .filter((r) => r.totalPeriods > 0)
      .sort((a, b) => b.totalPeriods - a.totalPeriods || a.teacher.code.localeCompare(b.teacher.code));
  }, [afternoonEntries, teachers, weekdays]);

  const classStatsRows = useMemo(() => {
    const reqTotals = new Map<number, number>();
    for (const r of requests) {
      reqTotals.set(r.class_id, (reqTotals.get(r.class_id) ?? 0) + r.periods);
    }
    const placedTotals = new Map<number, number>();
    for (const e of afternoonEntries) {
      placedTotals.set(e.class_id, (placedTotals.get(e.class_id) ?? 0) + 2);
    }
    return sortedClasses.map((c) => ({
      cls: c,
      reqPeriods: reqTotals.get(c.id) ?? 0,
      placedPeriods: placedTotals.get(c.id) ?? 0,
    }));
  }, [requests, afternoonEntries, sortedClasses]);

  const openNewWeekModal = () => {
    const latest = [...weeks].sort((a, b) => b.year - a.year || b.week_number - a.week_number)[0];
    if (latest) {
      const [y, m, d] = latest.start_date.split("-").map(Number);
      const nextMon = new Date(y, m - 1, d + 7);
      setNewWeekYear(nextMon.getFullYear());
      setNewWeekNum(latest.week_number + 1);
      setNewWeekStart(
        `${nextMon.getFullYear()}-${String(nextMon.getMonth() + 1).padStart(2, "0")}-${String(nextMon.getDate()).padStart(2, "0")}`,
      );
    }
    setShowNewWeekModal(true);
  };

  const handleExportExcel = async () => {
    if (!weekId) return;
    const token = getStoredToken();
    const apiBase = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";
    const res = await fetch(`${apiBase}/excel/export/school-weeks/${weekId}/timetable`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      setBanner({ type: "err", text: "Không xuất được file Excel." });
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `tkb_tuan_${activeWeek?.week_number ?? weekId}.xlsx`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-5">
      {/* Thanh tiêu đề & điều khiển */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold text-slate-900">
            Thời Khoá Biểu Buổi Chiều {activeWeek ? `— Tuần ${activeWeek.week_number}/${activeWeek.year}` : ""}
          </h1>
          <p className="text-xs text-slate-500">
            HSG, Hỗ trợ HSCĐ, GDQP-AN, Bù CT, Ôn thi TN (theo kíp Tiết 1,2 &amp; Tiết 3,4)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={weekId}
            onChange={(e) => setSelectedWeekId(Number(e.target.value))}
            className="border border-slate-300 rounded-lg px-2.5 py-1.5 text-sm bg-white"
          >
            {weeks.map((w) => (
              <option key={w.id} value={w.id}>
                Tuần {w.week_number}/{w.year} ({w.start_date})
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={openNewWeekModal}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-sm font-medium cursor-pointer"
            title="Tạo tuần học mới và sao chép yêu cầu"
          >
            <Plus className="w-4 h-4" />
            Tuần mới
          </button>

          <select
            value={gradeFilter}
            onChange={(e) => setGradeFilter(e.target.value)}
            className="border border-slate-300 rounded-lg px-2.5 py-1.5 text-sm bg-white"
          >
            <option value="all">Tất cả khối ({classes.length} lớp)</option>
            <option value="12">Khối 12</option>
            <option value="11">Khối 11</option>
            <option value="10">Khối 10</option>
          </select>

          <input
            type="text"
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            placeholder="Tìm lớp (vd: 12A1)..."
            className="border border-slate-300 rounded-lg px-2.5 py-1.5 text-sm w-36"
          />

          <button
            type="button"
            onClick={() => openRemainingModal("byClass")}
            disabled={weekId === 0}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-emerald-900 text-sm font-medium cursor-pointer"
            title="Nhập nhanh số tiết còn lại buổi chiều theo từng Lớp hoặc từng Giáo viên"
          >
            Nhập số tiết còn lại
          </button>

          <button
            type="button"
            onClick={() => setShowEventModal(true)}
            disabled={weekId === 0}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-amber-300 bg-amber-50 hover:bg-amber-100 text-amber-900 text-sm font-medium cursor-pointer"
          >
            <CalendarOff className="w-4 h-4" />
            Lịch nghỉ trường
            {schoolEvents.length > 0 && (
              <span className="ml-0.5 px-1.5 py-0.2 rounded-full bg-amber-600 text-white text-[11px]">
                {schoolEvents.length}
              </span>
            )}
          </button>

          <button
            type="button"
            onClick={() => {
              setSwapMode((v) => !v);
              setSwapFirstEntry(null);
            }}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-medium cursor-pointer ${
              swapMode
                ? "border-blue-600 bg-blue-600 text-white"
                : "border-slate-300 bg-white hover:bg-slate-50 text-slate-700"
            }`}
            title="Bấm chọn 2 ô trên lưới để hoán đổi vị trí hoặc chuyển sang ô trống"
          >
            {swapMode ? (swapFirstEntry ? "Chọn ô đích..." : "Đang Đổi chỗ (Bấm ô 1)") : "Đổi chỗ 2 tiết"}
          </button>

          <button
            type="button"
            onClick={() => {
              const firstSubId = subjects[0]?.id ?? 0;
              setLgWeekday(weekdays[0] ?? 2);
              setLgPeriodId(afternoonPeriods[0]?.id ?? 0);
              setLgSubjectId(firstSubId);
              const validIds = new Set(teacherSubjects.filter((ts) => ts.subject_id === firstSubId).map((ts) => ts.teacher_id));
              const matchedTeacher = teachers.find((t) => t.is_active && validIds.has(t.id)) ?? teachers[0];
              setLgTeacherId(matchedTeacher?.id ?? 0);
              setLgError(null);
              setLgClassIds([]);
              setShowGroupModal(true);
            }}
            disabled={weekId === 0}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-violet-300 bg-violet-50 hover:bg-violet-100 text-violet-900 text-sm font-medium cursor-pointer"
            title="Xếp 1 buổi học ghép nhiều lớp cùng 1 giáo viên (HSG, ôn thi, chuyên đề)"
          >
            + Ghép lớp
          </button>

          <div className="inline-flex rounded-lg border border-slate-300 overflow-hidden text-xs">
            <button
              type="button"
              onClick={() => setViewMode("class")}
              className={`px-2.5 py-1.5 font-medium cursor-pointer ${
                viewMode === "class" ? "bg-slate-800 text-white" : "bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              Xem theo Lớp
            </button>
            <button
              type="button"
              onClick={() => setViewMode("teacher")}
              className={`px-2.5 py-1.5 font-medium cursor-pointer border-l border-slate-300 ${
                viewMode === "teacher" ? "bg-slate-800 text-white" : "bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              Xem theo GV
            </button>
          </div>

          <button
            type="button"
            onClick={() => setShowStatsPanel((v) => !v)}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-medium cursor-pointer ${
              showStatsPanel
                ? "border-indigo-500 bg-indigo-50 text-indigo-800"
                : "border-slate-300 bg-white hover:bg-slate-50 text-slate-700"
            }`}
          >
            <BarChart3 className="w-4 h-4" />
            Theo dõi số tiết
          </button>

          <button
            type="button"
            onClick={() => window.print()}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-sm font-medium cursor-pointer print:hidden"
            title="In lịch buổi chiều đang xem (theo Lớp hoặc theo GV)"
          >
            <Printer className="w-4 h-4" />
            In lịch
          </button>

          <button
            type="button"
            onClick={() => setShowSubModal(true)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-emerald-800 text-sm font-medium cursor-pointer"
            title="Tìm giáo viên đang rảnh ở một tiết cụ thể để phân công dạy thay"
          >
            <UserSearch className="w-4 h-4" />
            Tìm GV dạy thay
          </button>

          {blockedSlots.length > 0 && (
            <button
              type="button"
              onClick={() => unlockAllBlockedMut.mutate()}
              disabled={unlockAllBlockedMut.isPending}
              className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-sm cursor-pointer"
              title="Mở khoá tất cả các ô đang bị đánh dấu chặn (x)"
            >
              <Unlock className="w-3.5 h-3.5" />
              Mở {blockedSlots.length} ô (x)
            </button>
          )}

          {afternoonEntries.length > 0 && (
            <button
              type="button"
              onClick={() => clearAfternoonMut.mutate()}
              disabled={clearAfternoonMut.isPending}
              className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-red-200 bg-red-50 hover:bg-red-100 text-red-700 text-sm cursor-pointer"
              title="Xoá nhanh các ô chưa khoá của buổi chiều"
            >
              <Eraser className="w-3.5 h-3.5" />
              Xoá lịch mở
            </button>
          )}

          <button
            type="button"
            onClick={handleExportExcel}
            disabled={weekId === 0}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-emerald-800 text-sm font-medium cursor-pointer"
          >
            <FileSpreadsheet className="w-4 h-4" />
            Xuất Excel
          </button>

          <button
            type="button"
            onClick={() => syncWeekFirebaseMut.mutate()}
            disabled={weekId === 0 || syncWeekFirebaseMut.isPending}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-amber-300 bg-amber-50 hover:bg-amber-100 text-amber-900 text-sm font-medium cursor-pointer"
            title="Đồng bộ TKB tuần này lên Cloud Firestore"
          >
            {syncWeekFirebaseMut.isPending ? "Đang đồng bộ..." : "Đồng bộ Firebase"}
          </button>

          <button
            onClick={() => solveMut.mutate(afternoonEntries.length > 0)}
            disabled={solveMut.isPending || weekId === 0}
            className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white text-sm font-medium cursor-pointer"
          >
            <Sparkles className="w-4 h-4" />
            {solveMut.isPending
              ? "Đang xếp chiều..."
              : afternoonEntries.length > 0
                ? "Xếp lại phương án khác"
                : "Xếp tự động buổi chiều"}
          </button>
        </div>
      </div>

      {banner && (
        <div
          className={`rounded-xl border px-4 py-3 text-sm ${
            banner.type === "ok"
              ? "bg-emerald-50 border-emerald-200 text-emerald-800"
              : banner.type === "warn"
                ? "bg-amber-50 border-amber-200 text-amber-800"
                : "bg-red-50 border-red-200 text-red-800"
          }`}
        >
          <div className="font-medium flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            {banner.text}
          </div>
          {banner.items && (
            <ul className="mt-1 list-disc list-inside text-xs space-y-0.5">
              {banner.items.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {unplacedDetails.length > 0 && (
        <div className="bg-amber-50 border border-amber-300 rounded-xl p-3 space-y-2 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-bold text-amber-900">
              Chi tiết {unplacedDetails.length} buổi chưa xếp được &amp; lý do
            </span>
            <button
              type="button"
              onClick={() => setUnplacedDetails([])}
              className="text-amber-700 hover:underline cursor-pointer"
            >
              Ẩn
            </button>
          </div>
          <div className="max-h-44 overflow-y-auto bg-white rounded-lg border border-amber-200">
            <table className="w-full text-left border-collapse">
              <thead className="bg-amber-100/60 text-amber-950">
                <tr>
                  <th className="px-2.5 py-1.5">Lớp</th>
                  <th className="px-2.5 py-1.5">Môn</th>
                  <th className="px-2.5 py-1.5">Giáo viên</th>
                  <th className="px-2.5 py-1.5">Loại</th>
                  <th className="px-2.5 py-1.5">Lý do chưa xếp được</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-amber-100">
                {unplacedDetails.map((d) => {
                  const cls = classMap[d.class_id];
                  const subj = subjectMap[d.subject_id];
                  const tch = teacherMap[d.teacher_id];
                  return (
                    <tr key={d.request_id}>
                      <td className="px-2.5 py-1.5 font-semibold">{cls?.name ?? `#${d.class_id}`}</td>
                      <td className="px-2.5 py-1.5">{subj?.name ?? `#${d.subject_id}`}</td>
                      <td className="px-2.5 py-1.5">{tch?.full_name ?? "Chưa phân công"}</td>
                      <td className="px-2.5 py-1.5">{KIND_LABELS[d.kind]?.label ?? d.kind}</td>
                      <td className="px-2.5 py-1.5 text-red-700">
                        {d.reason}
                        {d.kind === "makeup" && d.class_id && !allowP34Set.has(d.class_id) && (
                          <button
                            type="button"
                            onClick={() => toggleClassP34Mut.mutate(d.class_id)}
                            className="ml-2 px-1.5 py-0.5 rounded bg-sky-600 text-white text-[10px] cursor-pointer"
                          >
                            Bật +3,4
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {showStatsPanel && (
        <div className="bg-white rounded-xl border border-indigo-200 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setStatsTab("teacher")}
                className={`px-3 py-1 rounded-lg text-xs font-semibold cursor-pointer ${
                  statsTab === "teacher" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-700"
                }`}
              >
                Theo Giáo viên ({teacherStatsRows.length} GV có tiết chiều)
              </button>
              <button
                type="button"
                onClick={() => setStatsTab("class")}
                className={`px-3 py-1 rounded-lg text-xs font-semibold cursor-pointer ${
                  statsTab === "class" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-700"
                }`}
              >
                Theo Lớp ({classStatsRows.length} lớp)
              </button>
              {highlightTeacherId && (
                <button
                  type="button"
                  onClick={() => setHighlightTeacherId(null)}
                  className="px-2 py-1 rounded text-xs bg-amber-100 text-amber-900 cursor-pointer"
                >
                  Bỏ tô sáng GV
                </button>
              )}
            </div>
            <span className="text-xs text-slate-500">
              Tổng tiết chiều đã xếp: <b>{afternoonEntries.length * 2}</b> tiết ({afternoonEntries.length} kíp)
            </span>
          </div>

          {statsTab === "teacher" ? (
            <div className="max-h-48 overflow-y-auto grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-2 text-xs">
              {teacherStatsRows.map(({ teacher, totalPeriods, maxDayPeriods }) => (
                <button
                  key={teacher.id}
                  type="button"
                  onClick={() =>
                    setHighlightTeacherId((prev) => (prev === teacher.id ? null : teacher.id))
                  }
                  className={`p-2 rounded-lg border text-left cursor-pointer transition ${
                    highlightTeacherId === teacher.id
                      ? "border-amber-500 bg-amber-50 ring-2 ring-amber-300"
                      : "border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  <div className="font-bold text-slate-900">{teacher.code}</div>
                  <div className="text-slate-600">
                    {totalPeriods} tiết/tuần · tối đa {maxDayPeriods}/ngày
                  </div>
                </button>
              ))}
            </div>
          ) : (
            <div className="max-h-48 overflow-y-auto grid grid-cols-3 sm:grid-cols-6 md:grid-cols-9 gap-2 text-xs">
              {classStatsRows.map(({ cls, reqPeriods, placedPeriods }) => {
                const ok = placedPeriods >= reqPeriods;
                return (
                  <div
                    key={cls.id}
                    className={`p-2 rounded-lg border ${
                      reqPeriods === 0
                        ? "border-slate-200 bg-slate-50 text-slate-500"
                        : ok
                          ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                          : "border-amber-300 bg-amber-50 text-amber-900"
                    }`}
                  >
                    <div className="font-bold">{cls.name}</div>
                    <div>
                      {placedPeriods}/{reqPeriods} tiết
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Bảng lưới buổi chiều vừa khít 1 khung hình */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        {afternoonPeriods.length === 0 ? (
          <div className="p-6 text-center text-sm text-slate-500">
            Chưa cấu hình buổi chiều (`order_index = 2`). Vui lòng kiểm tra cấu hình buổi học.
          </div>
        ) : viewMode === "teacher" ? (
          <div className="overflow-x-auto">
            <table className="w-full table-fixed border-collapse text-[11px] leading-tight">
              <thead>
                <tr className="bg-slate-100 text-slate-800">
                  <th rowSpan={2} className="bg-slate-100 border border-slate-300 px-2 py-1.5 text-left font-bold w-[130px]">
                    GIÁO VIÊN
                  </th>
                  {weekdays.map((wd) => (
                    <th key={wd} colSpan={afternoonPeriods.length} className="border border-slate-300 px-1 py-1 text-center font-bold">
                      {formatWeekday(wd)}
                      {activeWeek ? ` (${addDaysIso(activeWeek.start_date, wd - 2)})` : ""}
                    </th>
                  ))}
                </tr>
                <tr className="bg-slate-50 text-slate-600">
                  {weekdays.map((wd) =>
                    afternoonPeriods.map((p) => (
                      <th key={`tv-${wd}-${p.id}`} className="border border-slate-300 px-1 py-1 text-center font-semibold">
                        {p.index_in_session === 1 ? "Tiết 1,2" : p.index_in_session === 2 ? "Tiết 3,4" : `Tiết ${p.index_in_session}`}
                      </th>
                    )),
                  )}
                </tr>
              </thead>
              <tbody>
                {teachers
                  .filter((t) => afternoonEntries.some((e) => e.teacher_id === t.id))
                  .sort((a, b) => a.full_name.localeCompare(b.full_name, "vi"))
                  .map((t) => (
                    <tr key={t.id} className="hover:bg-slate-50">
                      <td className="border border-slate-300 px-2 py-1.5 font-semibold text-slate-900 truncate" title={t.full_name}>
                        {t.full_name}
                      </td>
                      {weekdays.map((wd) =>
                        afternoonPeriods.map((p) => {
                          const cellEntries = afternoonEntries.filter(
                            (e) => e.teacher_id === t.id && e.weekday === wd && e.period_id === p.id,
                          );
                          if (cellEntries.length === 0) {
                            return <td key={`tc-${t.id}-${wd}-${p.id}`} className="border border-slate-300 px-1 py-1 text-center text-slate-300">&nbsp;</td>;
                          }
                          return (
                            <td key={`tc-${t.id}-${wd}-${p.id}`} className="border border-slate-300 px-1 py-1 text-center bg-emerald-50/70 text-slate-900 font-medium">
                              {cellEntries.map((ce) => (
                                <div key={ce.id}>
                                  {classMap[ce.class_id]?.name} - {subjectMap[ce.subject_id]?.name}
                                </div>
                              ))}
                            </td>
                          );
                        }),
                      )}
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        ) : (
          <table className="w-full table-fixed border-collapse text-[11px] leading-tight">
            <thead>
              <tr className="bg-slate-100 text-slate-800">
                <th
                  rowSpan={2}
                  className="bg-slate-100 border border-slate-300 px-1.5 py-1.5 text-left font-bold w-[92px]"
                >
                  LỚP / THỨ
                </th>
                {weekdays.map((wd) => {
                  const dayEntries = afternoonEntries.filter((e) => e.weekday === wd);
                  const allLocked = dayEntries.length > 0 && dayEntries.every((e) => e.is_locked);
                  return (
                    <th
                      key={wd}
                      colSpan={afternoonPeriods.length}
                      className="border border-slate-300 px-1 py-1 text-center font-bold bg-slate-100"
                    >
                      <div className="flex items-center justify-center gap-1">
                        <span>
                          {formatWeekday(wd)}
                          {activeWeek ? ` (${addDaysIso(activeWeek.start_date, wd - 2)})` : ""}
                        </span>
                        {dayEntries.length > 0 && (
                          <button
                            type="button"
                            onClick={() => bulkLockMut.mutate({ is_locked: !allLocked, weekday: wd })}
                            title={allLocked ? `Mở khoá cả ${formatWeekday(wd)}` : `Khoá cả ${formatWeekday(wd)}`}
                            className="p-0.5 rounded hover:bg-slate-200 text-slate-600 cursor-pointer"
                          >
                            {allLocked ? <Unlock className="w-3 h-3 text-amber-600" /> : <Lock className="w-3 h-3" />}
                          </button>
                        )}
                      </div>
                    </th>
                  );
                })}
              </tr>
              <tr className="bg-slate-50 text-slate-600">
                {weekdays.map((wd) =>
                  afternoonPeriods.map((p) => (
                    <th
                      key={`${wd}-${p.id}`}
                      className="border border-slate-300 px-1 py-1 text-center font-semibold"
                    >
                      <div>
                        {p.index_in_session === 1 ? "Tiết 1,2" : p.index_in_session === 2 ? "Tiết 3,4" : `Tiết ${p.index_in_session}`}
                      </div>
                      {p.start_time && p.end_time && (
                        <div className="text-[9px] font-normal text-slate-500">
                          {p.start_time}-{p.end_time}
                        </div>
                      )}
                    </th>
                  )),
                )}
              </tr>
            </thead>
            <tbody>
              {sortedClasses.map((cls, clsIdx) => {
                const allowP34 = allowP34Set.has(cls.id);
                const clsGrade = String(cls.grade ?? "") || cls.name.slice(0, 2);
                const nextCls = sortedClasses[clsIdx + 1];
                const nextGrade = nextCls ? (String(nextCls.grade ?? "") || nextCls.name.slice(0, 2)) : null;
                const isEndOfGrade = nextGrade !== clsGrade;
                const gradeGroups = isEndOfGrade
                  ? lessonGroups.filter((lg) => {
                      if (lg.class_ids.length === 0) return false;
                      return lg.class_ids.every((cid) => {
                        const cObj = classMap[cid];
                        const g = cObj ? (String(cObj.grade ?? "") || cObj.name.slice(0, 2)) : "";
                        return g === clsGrade;
                      });
                    })
                  : [];
                return (
                <Fragment key={cls.id}>
                <tr className="hover:bg-slate-50/70">
                  <td className="sticky left-0 z-10 bg-white border border-slate-300 px-1.5 py-1.5 font-semibold text-slate-900">
                    <div className="flex items-center justify-between gap-1">
                      <span>{cls.name}</span>
                      <div className="flex items-center gap-0.5 print:hidden">
                        {(() => {
                          const clsStat = classLockSummaryMap.get(cls.id);
                          if (!clsStat || clsStat.count === 0) return null;
                          const allClsLocked = clsStat.allLocked;
                          return (
                            <button
                              type="button"
                              onClick={() => bulkLockMut.mutate({ is_locked: !allClsLocked, class_id: cls.id })}
                              title={allClsLocked ? `Mở khoá cả lớp ${cls.name}` : `Khoá cả lớp ${cls.name}`}
                              className="p-0.5 rounded hover:bg-slate-100 text-slate-500 cursor-pointer"
                            >
                              {allClsLocked ? <Unlock className="w-3 h-3 text-amber-600" /> : <Lock className="w-3 h-3" />}
                            </button>
                          );
                        })()}
                        <button
                          type="button"
                          onClick={() => toggleClassP34Mut.mutate(cls.id)}
                        title={
                          allowP34
                            ? "Đang bật: cho phép lớp này học bù thêm Tiết 3,4 (bấm để tắt)"
                            : "Đang tắt: chỉ xếp Tiết 1,2 (bấm để cho phép bù Tiết 3,4)"
                        }
                        className={`px-1.5 py-0.5 rounded text-[10px] font-semibold border cursor-pointer transition ${
                          allowP34
                            ? "bg-sky-600 text-white border-sky-600"
                            : "bg-slate-50 text-slate-400 border-slate-200 hover:border-slate-400"
                        }`}
                      >
                        +3,4
                      </button>
                      </div>
                    </div>
                  </td>
                  {weekdays.map((wd) =>
                    afternoonPeriods.map((p) => {
                      const entry = entryLookup.get(`${cls.id}-${wd}-${p.id}`);
                      const blocked = blockedLookup.get(`${cls.id}-${wd}-${p.id}`);
                      const ev =
                        eventLookup.classEvMap.get(`${cls.id}-${wd}-${p.id}`) ??
                        eventLookup.schoolMap.get(`${wd}-${p.id}`);

                      if (ev) {
                        const hasTitle = Boolean(ev.title?.trim());
                        return (
                          <td
                            key={`${cls.id}-${wd}-${p.id}`}
                            className={`border border-slate-300 px-1.5 py-1 text-center ${
                              hasTitle ? "bg-amber-50 text-amber-800 font-medium" : "bg-white"
                            }`}
                            title={hasTitle ? ev.title : "Lịch nghỉ (không hiển thị tên, vẫn chặn xếp tiết)"}
                          >
                            {hasTitle ? ev.title : ""}
                          </td>
                        );
                      }

                      if (blocked && !entry) {
                        return (
                          <td
                            key={`${cls.id}-${wd}-${p.id}`}
                            onClick={() => openCellModal(cls, wd, p, undefined, blocked)}
                            className="border border-slate-300 px-1.5 py-1 text-center bg-slate-100 text-slate-400 font-semibold cursor-pointer hover:bg-slate-200"
                            title="Ô bị chặn ('x') — bấm để mở khoá"
                          >
                            x
                          </td>
                        );
                      }

                      if (entry) {
                        if (entry.lesson_group_id != null) {
                          return (
                            <td
                              key={`${cls.id}-${wd}-${p.id}`}
                              className="border border-slate-300 px-1.5 py-1 text-center bg-white"
                              title="Học ghép (hiển thị tại mục Lớp ghép bên dưới)"
                            >
                              &nbsp;
                            </td>
                          );
                        }
                        const subj = subjectMap[entry.subject_id];
                        const tch = teacherMap[entry.teacher_id];
                        const reqInfo = reqKindLookup.get(`${cls.id}-${entry.subject_id}`);
                        const kind = reqInfo?.kind ?? "normal";
                        const prefix = kind === "makeup" ? "Bù " : kind === "extra" ? "CĐ " : "";
                        const cellColor =
                          highlightTeacherId === entry.teacher_id
                            ? "bg-amber-200 text-amber-950 ring-2 ring-amber-500"
                            : kind === "makeup"
                              ? "bg-sky-50 text-sky-900"
                              : kind === "extra"
                                ? "bg-violet-50 text-violet-900"
                                : "bg-emerald-50/60 text-slate-900";
                        return (
                          <td
                            key={`${cls.id}-${wd}-${p.id}`}
                            onClick={() => {
                              if (swapMode) {
                                if (!swapFirstEntry) {
                                  setSwapFirstEntry(entry);
                                } else {
                                  swapMut.mutate({ entry_id_1: swapFirstEntry.id, entry_id_2: entry.id });
                                }
                              } else {
                                openCellModal(cls, wd, p, entry, blocked);
                              }
                            }}
                            className={`border border-slate-300 px-1.5 py-1 text-center cursor-pointer hover:ring-2 hover:ring-blue-400 ${cellColor} ${
                              swapFirstEntry?.id === entry.id ? "ring-2 ring-blue-600 bg-blue-100" : ""
                            }`}
                          >
                            <div className="flex items-center justify-center gap-1 font-medium">
                              {entry.is_locked && <Lock className="w-3 h-3 text-slate-500 shrink-0" />}
                              <span>
                                {prefix}
                                {subj?.name ?? `#${entry.subject_id}`} - {tch?.code ?? `#${entry.teacher_id}`}
                              </span>
                            </div>
                          </td>
                        );
                      }

                      return (
                        <td
                          key={`${cls.id}-${wd}-${p.id}`}
                          onClick={() => {
                            if (swapMode && swapFirstEntry) {
                              if (swapFirstEntry.class_id === cls.id) {
                                swapMut.mutate({
                                  entry_id_1: swapFirstEntry.id,
                                  target_weekday: wd,
                                  target_period_id: p.id,
                                });
                              } else {
                                setBanner({ type: "err", text: "Chỉ chuyển sang ô trống của cùng lớp, hoặc chọn 1 tiết khác để hoán đổi." });
                                setSwapFirstEntry(null);
                              }
                            } else {
                              openCellModal(cls, wd, p, undefined, undefined);
                            }
                          }}
                          className={`border border-slate-300 px-1.5 py-1 text-center text-slate-300 cursor-pointer hover:bg-blue-50/50 ${
                            p.index_in_session >= 2 && !allowP34 ? "bg-slate-50/70" : ""
                          }`}
                        >
                          &nbsp;
                        </td>
                      );
                    }),
                  )}
                </tr>
                {gradeGroups.length > 0 && (
                  <>
                    <tr className="bg-indigo-100/90">
                      <td
                        colSpan={1 + weekdays.length * afternoonPeriods.length}
                        className="px-3 py-1.5 font-bold text-xs uppercase tracking-wide text-indigo-950 border border-slate-300"
                      >
                        Lớp ghép / Nhóm Khối {clsGrade} ({gradeGroups.length} nhóm)
                      </td>
                    </tr>
                    {gradeGroups.map((lg) => {
                      const subj = subjectMap[lg.subject_id];
                      const tch = teacherMap[lg.teacher_id];
                      const { shortLabel, fullNames } = formatGroupLabel(subj?.name ?? "Nhóm", lg.class_ids, classMap, classes);
                      return (
                        <tr key={`lg-${lg.id}`} className="bg-indigo-50/40">
                          <td
                            className="sticky left-0 z-10 bg-indigo-50 border border-slate-300 px-3 py-1.5 font-semibold text-indigo-900 whitespace-nowrap"
                            title={fullNames}
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span>{shortLabel}</span>
                              <button
                                type="button"
                                onClick={() => deleteGroupMut.mutate(lg.id)}
                                disabled={deleteGroupMut.isPending}
                                title="Xoá lớp ghép này"
                                className="text-slate-400 hover:text-red-600 cursor-pointer shrink-0"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </td>
                          {weekdays.map((wd) =>
                            afternoonPeriods.map((p) => {
                              const match = lg.weekday === wd && lg.period_id === p.id;
                              return (
                                <td
                                  key={`lg-${lg.id}-${wd}-${p.id}`}
                                  className={`border border-slate-300 px-1.5 py-1 text-center ${
                                    match ? "bg-indigo-100 text-indigo-900 font-semibold" : "text-slate-300"
                                  }`}
                                >
                                  {match ? `${subj?.name ?? ""} - ${tch?.code ?? ""}` : ""}
                                </td>
                              );
                            }),
                          )}
                        </tr>
                      );
                    })}
                  </>
                )}
                </Fragment>
              );
              })}

              {/* Lớp ghép liên khối (nếu có) */}
              {(() => {
                const crossGroups = lessonGroups.filter((lg) => {
                  const grades = new Set(
                    lg.class_ids.map((cid) => {
                      const cObj = classMap[cid];
                      return cObj ? (String(cObj.grade ?? "") || cObj.name.slice(0, 2)) : "";
                    }),
                  );
                  return grades.size !== 1;
                });
                if (crossGroups.length === 0) return null;
                return (
                <>
                  <tr className="bg-indigo-100/90">
                    <td
                      colSpan={1 + weekdays.length * afternoonPeriods.length}
                      className="px-3 py-1.5 font-bold text-xs uppercase tracking-wide text-indigo-950 border border-slate-300"
                    >
                      Lớp ghép liên khối ({crossGroups.length} nhóm)
                    </td>
                  </tr>
                  {crossGroups.map((lg) => {
                    const subj = subjectMap[lg.subject_id];
                    const tch = teacherMap[lg.teacher_id];
                    const { shortLabel, fullNames } = formatGroupLabel(subj?.name ?? "Nhóm", lg.class_ids, classMap, classes, lg.kind);
                    return (
                      <tr key={`lg-${lg.id}`} className="bg-indigo-50/40">
                        <td
                          className="sticky left-0 z-10 bg-indigo-50 border border-slate-300 px-3 py-1.5 font-semibold text-indigo-900 whitespace-nowrap"
                          title={fullNames}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span>{shortLabel}</span>
                            <button
                              type="button"
                              onClick={() => deleteGroupMut.mutate(lg.id)}
                              disabled={deleteGroupMut.isPending}
                              title="Xoá lớp ghép này"
                              className="text-slate-400 hover:text-red-600 cursor-pointer shrink-0"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </td>
                        {weekdays.map((wd) =>
                          afternoonPeriods.map((p) => {
                            const match = lg.weekday === wd && lg.period_id === p.id;
                            return (
                              <td
                                key={`lg-${lg.id}-${wd}-${p.id}`}
                                className={`border border-slate-300 px-1.5 py-1 text-center ${
                                  match ? "bg-indigo-100 text-indigo-900 font-semibold" : "text-slate-300"
                                }`}
                              >
                                {match ? `${subj?.name ?? ""} - ${tch?.code ?? ""}` : ""}
                              </td>
                            );
                          }),
                        )}
                      </tr>
                    );
                  })}
                </>
                );
              })()}
            </tbody>
          </table>
        )}
      </div>

      {/* Danh sách yêu cầu buổi chiều & thêm nhanh */}
      {(() => {
        const nonMakeupPeriodsByPair = new Map<string, number>();
        for (const r of requests) {
          if (r.kind === "makeup") continue;
          const k = `${r.class_id}-${r.subject_id}`;
          nonMakeupPeriodsByPair.set(k, (nonMakeupPeriodsByPair.get(k) ?? 0) + r.periods);
        }
        const tt29ExceededPairs = Array.from(nonMakeupPeriodsByPair.values()).filter((v) => v > 2).length;
        const activeReqClsId = reqClassId || sortedClasses[0]?.id || 0;
        const activeReqSubjId = reqSubjectId || subjects[0]?.id || 0;
        const existingNonMakeup = nonMakeupPeriodsByPair.get(`${activeReqClsId}-${activeReqSubjId}`) ?? 0;
        const willExceedTt29 = reqKind !== "makeup" && existingNonMakeup >= 2;
        return (
      <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-3 print:hidden">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-bold text-slate-900">
              Danh sách Yêu cầu buổi chiều ({requests.length} yêu cầu)
            </h2>
            <button
              type="button"
              onClick={openFullWeekModal}
              disabled={weekId === 0}
              className="px-2.5 py-1 rounded-lg bg-violet-50 border border-violet-300 text-violet-800 hover:bg-violet-100 text-xs font-semibold cursor-pointer"
            >
              + Xếp nhanh Full tuần (Học thêm / Bù)
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={reqClassId || sortedClasses[0]?.id || 0}
              onChange={(e) => setReqClassId(Number(e.target.value))}
              className="border border-slate-300 rounded-lg px-2 py-1 text-xs"
            >
              {sortedClasses.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <select
              value={reqSubjectId || subjects[0]?.id || 0}
              onChange={(e) => setReqSubjectId(Number(e.target.value))}
              className="border border-slate-300 rounded-lg px-2 py-1 text-xs"
            >
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
            {/* Nút chọn Lịch học / Lịch bù */}
            <div className="inline-flex rounded-lg border border-slate-300 overflow-hidden text-xs">
              <button
                type="button"
                onClick={() => {
                  if (reqKind === "makeup") setReqKind("normal");
                }}
                className={`px-2.5 py-1 font-medium cursor-pointer ${
                  reqKind !== "makeup" ? "bg-emerald-600 text-white" : "bg-white text-slate-700 hover:bg-slate-50"
                }`}
              >
                Lịch học
              </button>
              <button
                type="button"
                onClick={() => setReqKind("makeup")}
                className={`px-2.5 py-1 font-medium cursor-pointer border-l border-slate-300 ${
                  reqKind === "makeup" ? "bg-sky-600 text-white" : "bg-white text-slate-700 hover:bg-slate-50"
                }`}
              >
                Lịch bù
              </button>
            </div>

            {reqKind !== "makeup" ? (
              <select
                value={reqKind}
                onChange={(e) => setReqKind(e.target.value as "normal" | "extra" | "review")}
                className="border border-slate-300 rounded-lg px-2 py-1 text-xs"
              >
                <option value="normal">Thường / Ôn thi</option>
                <option value="extra">Hỗ trợ CĐ</option>
                <option value="review">Ôn thi TN</option>
              </select>
            ) : (
              (() => {
                const activeReqClsId = reqClassId || sortedClasses[0]?.id || 0;
                const activeReqCls = classMap[activeReqClsId];
                const checked = allowP34Set.has(activeReqClsId);
                return (
                  <label className="inline-flex items-center gap-1.5 px-2 py-1 rounded-lg bg-sky-50 border border-sky-200 text-xs text-sky-900 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => activeReqClsId && toggleClassP34Mut.mutate(activeReqClsId)}
                      className="rounded border-sky-400"
                    />
                    <span>Cho phép lớp {activeReqCls?.name ?? ""} dạy thêm Tiết 3,4 khi bù</span>
                  </label>
                );
              })()
            )}
            <input
              type="text"
              value={reqNote}
              onChange={(e) => setReqNote(e.target.value)}
              placeholder="Ghi chú (tuỳ chọn)"
              className="border border-slate-300 rounded-lg px-2 py-1 text-xs w-36"
            />
            <button
              onClick={() => createReqMut.mutate()}
              disabled={createReqMut.isPending}
              className="flex items-center gap-1 px-3 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              Thêm yêu cầu (2 tiết)
            </button>
          </div>
        </div>

        {(willExceedTt29 || tt29ExceededPairs > 0) && (
          <div className="px-3 py-2 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-900 flex flex-wrap items-center justify-between gap-2">
            <span>
              <b>Quy định Thông tư 29/2024/TT-BGDĐT:</b> Dạy thêm, phụ đạo, BD HSG, ôn thi TN tối đa <b>2 tiết/môn/tuần</b> (không giới hạn với <b>Lịch bù</b>).
              {willExceedTt29 && (
                <> Lớp <b>{classMap[activeReqClsId]?.name}</b> – môn <b>{subjectMap[activeReqSubjId]?.name}</b> hiện đã có <b>{existingNonMakeup} tiết</b>.</>
              )}
            </span>
            {tt29ExceededPairs > 0 && (
              <span className="font-semibold text-amber-800">
                Đang có {tt29ExceededPairs} cặp lớp–môn vượt 2 tiết/tuần
              </span>
            )}
          </div>
        )}

        <div className="max-h-64 overflow-y-auto border border-slate-200 rounded-lg">
          <table className="w-full text-xs">
            <thead className="bg-slate-50 text-slate-600 sticky top-0">
              <tr>
                <th className="px-3 py-2 text-left">Lớp</th>
                <th className="px-3 py-2 text-left">Môn</th>
                <th className="px-3 py-2 text-left">GV phụ trách</th>
                <th className="px-3 py-2 text-center">Loại</th>
                <th className="px-3 py-2 text-center">Số tiết</th>
                <th className="px-3 py-2 text-left">Ghi chú</th>
                <th className="px-3 py-2 text-right">Xoá</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {requests
                .filter((r) => {
                  const cls = classMap[r.class_id];
                  if (!cls) return false;
                  if (gradeFilter !== "all" && (cls.grade ?? cls.name.slice(0, 2)) !== gradeFilter) return false;
                  if (searchText.trim() && !cls.name.toLowerCase().includes(searchText.trim().toLowerCase())) return false;
                  return true;
                })
                .map((r) => {
                  const cls = classMap[r.class_id];
                  const subj = subjectMap[r.subject_id];
                  const asn = assignmentByPairMap.get(`${r.class_id}-${r.subject_id}`);
                  const tch = asn ? teacherMap[asn.teacher_id] : undefined;
                  const kindMeta = KIND_LABELS[r.kind] ?? KIND_LABELS.normal;
                  return (
                    <tr key={r.id} className="hover:bg-slate-50">
                      <td className="px-3 py-1.5 font-medium">{cls?.name ?? r.class_id}</td>
                      <td className="px-3 py-1.5">{subj?.name ?? r.subject_id}</td>
                      <td className="px-3 py-1.5 text-slate-600">{tch?.code ?? "Theo phân công tuần"}</td>
                      <td className="px-3 py-1.5 text-center">
                        <span className={`inline-block px-2 py-0.5 rounded border ${kindMeta.badgeClass}`}>
                          {kindMeta.label}
                        </span>
                      </td>
                      <td className="px-3 py-1.5 text-center">
                        <span>{r.periods}</span>
                        {r.kind !== "makeup" && (nonMakeupPeriodsByPair.get(`${r.class_id}-${r.subject_id}`) ?? 0) > 2 && (
                          <span
                            className="ml-1.5 inline-block px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[10px] font-semibold"
                            title="Vượt mức tối đa 2 tiết/môn/tuần theo Thông tư 29/2024/TT-BGDĐT"
                          >
                            Vượt 2t (TT29)
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-1.5 text-slate-500">{r.note ?? ""}</td>
                      <td className="px-3 py-1.5 text-right">
                        <button
                          onClick={() => deleteReqMut.mutate(r.id)}
                          className="text-red-600 hover:text-red-800 p-1 cursor-pointer"
                          title="Xoá yêu cầu"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </td>
                    </tr>
                  );
                })}
            </tbody>
          </table>
        </div>
      </div>
        );
      })()}

      {/* Modal thao tác ô buổi chiều */}
      {editingCell && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-md w-full p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">
                {editingCell.cls.name} — {formatWeekday(editingCell.weekday)} (
                {editingCell.period.index_in_session === 1 ? "Tiết 1,2" : "Tiết 3,4"})
              </h3>
              <button
                onClick={() => setEditingCell(null)}
                className="text-slate-400 hover:text-slate-700 text-sm cursor-pointer"
              >
                Đóng
              </button>
            </div>

            <div className="space-y-3 text-sm">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Môn học</label>
                <select
                  value={formSubjectId}
                  onChange={(e) => handleSubjectChange(Number(e.target.value))}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                >
                  {subjects.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Giáo viên ({teachersForFormSubject.length} GV dạy môn này)
                </label>
                <select
                  value={formTeacherId}
                  onChange={(e) => setFormTeacherId(Number(e.target.value))}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                >
                  {teachersForFormSubject.map((t) => {
                    const isAssigned =
                      editingCell &&
                      assignments.some(
                        (a) =>
                          a.class_id === editingCell.cls.id &&
                          a.subject_id === formSubjectId &&
                          a.teacher_id === t.id,
                      );
                    const taughtClasses = Array.from(
                      new Set(
                        assignments
                          .filter((a) => a.teacher_id === t.id && a.subject_id === formSubjectId)
                          .map((a) => classMap[a.class_id]?.name)
                          .filter(Boolean),
                      ),
                    ).sort();
                    const classInfo =
                      taughtClasses.length > 0
                        ? taughtClasses.length > 4
                          ? ` — dạy: ${taughtClasses.slice(0, 4).join(", ")}... (${taughtClasses.length} lớp)`
                          : ` — dạy: ${taughtClasses.join(", ")} (${taughtClasses.length} lớp)`
                        : "";
                    const busyAtSlot = editingCell
                      ? entries.find(
                          (e) =>
                            e.teacher_id === t.id &&
                            e.weekday === editingCell.weekday &&
                            e.period_id === editingCell.period.id &&
                            e.id !== editingCell.entry?.id,
                        )
                      : undefined;
                    const slotStatus = busyAtSlot
                      ? ` [Đang dạy ${classMap[busyAtSlot.class_id]?.name ?? ""}]`
                      : " [Rảnh]";
                    return (
                      <option key={t.id} value={t.id}>
                        {t.code}
                        {t.full_name !== t.code ? ` (${t.full_name})` : ""}
                        {isAssigned ? " ★" : ""}
                        {slotStatus}
                        {classInfo}
                      </option>
                    );
                  })}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Ghi chú</label>
                <input
                  type="text"
                  value={formNote}
                  onChange={(e) => setFormNote(e.target.value)}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100">
              <div className="flex items-center gap-2">
                <button
                  onClick={() => toggleBlockedMut.mutate()}
                  className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs hover:bg-slate-50 cursor-pointer"
                >
                  <Ban className="w-3.5 h-3.5" />
                  {editingCell.blocked ? "Bỏ chặn (x)" : "Chặn ô (x)"}
                </button>
                {editingCell.entry && (
                  <>
                    <button
                      onClick={() =>
                        toggleLockMut.mutate({ id: editingCell.entry!.id, is_locked: editingCell.entry!.is_locked })
                      }
                      className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs hover:bg-slate-50 cursor-pointer"
                    >
                      {editingCell.entry.is_locked ? <Unlock className="w-3.5 h-3.5" /> : <Lock className="w-3.5 h-3.5" />}
                      {editingCell.entry.is_locked ? "Mở khoá" : "Khoá ô"}
                    </button>
                    <button
                      onClick={() => deleteEntryMut.mutate(editingCell.entry!.id)}
                      className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-red-200 text-red-600 text-xs hover:bg-red-50 cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      Xoá tiết
                    </button>
                  </>
                )}
              </div>

              <button
                onClick={() => saveEntryMut.mutate()}
                disabled={saveEntryMut.isPending}
                className="px-4 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium cursor-pointer"
              >
                Lưu tiết
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Modal quản lý Lịch nghỉ / Sự kiện toàn trường buổi chiều */}
      {showEventModal && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-lg w-full p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">
                Lịch nghỉ / Sự kiện toàn trường {activeWeek ? `(Tuần ${activeWeek.week_number})` : ""}
              </h3>
              <button
                onClick={() => setShowEventModal(false)}
                className="text-slate-400 hover:text-slate-700 text-sm cursor-pointer"
              >
                Đóng
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-sm">
              <input
                type="text"
                value={evTitle}
                onChange={(e) => setEvTitle(e.target.value)}
                placeholder="Tên lịch trình (vd: Họp CB, Nghỉ lễ...)"
                className="sm:col-span-3 border border-slate-300 rounded-lg px-2.5 py-1.5"
              />
              <select
                value={evWeekday}
                onChange={(e) => setEvWeekday(Number(e.target.value))}
                className="border border-slate-300 rounded-lg px-2.5 py-1.5"
              >
                {weekdays.map((wd) => (
                  <option key={wd} value={wd}>
                    {formatWeekday(wd)}
                  </option>
                ))}
              </select>
              <select
                value={evPeriodOpt}
                onChange={(e) => setEvPeriodOpt(e.target.value)}
                className="border border-slate-300 rounded-lg px-2.5 py-1.5"
              >
                <option value="all">Cả buổi chiều</option>
                {afternoonPeriods.map((p) => (
                  <option key={p.id} value={String(p.id)}>
                    {p.index_in_session === 1 ? "Tiết 1,2" : p.index_in_session === 2 ? "Tiết 3,4" : `Tiết ${p.index_in_session}`}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => createEventMut.mutate()}
                disabled={createEventMut.isPending}
                className="px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white font-medium cursor-pointer"
              >
                + Thêm lịch nghỉ
              </button>
            </div>

            <div className="max-h-52 overflow-y-auto border border-slate-200 rounded-lg divide-y divide-slate-100 text-xs">
              {schoolEvents.length === 0 ? (
                <div className="p-4 text-center text-slate-400">
                  Tuần này chưa có lịch nghỉ / sự kiện toàn trường nào.
                </div>
              ) : (
                schoolEvents.map((ev) => {
                  const pObj = afternoonPeriods.find((p) => p.id === ev.period_id);
                  const pLabel = pObj
                    ? pObj.index_in_session === 1
                      ? "Tiết 1,2"
                      : pObj.index_in_session === 2
                        ? "Tiết 3,4"
                        : `Tiết ${pObj.index_in_session}`
                    : `Tiết #${ev.period_id}`;
                  return (
                    <div key={ev.id} className="px-3 py-2 flex items-center justify-between gap-2">
                      <div>
                        {ev.title?.trim() ? (
                          <span className="font-semibold text-amber-900">{ev.title}</span>
                        ) : (
                          <span className="italic text-slate-400">(Để trống — vẫn chặn xếp tiết)</span>
                        )}
                        <span className="ml-2 text-slate-500">
                          {formatWeekday(ev.weekday)} — {pLabel}
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() => deleteEventMut.mutate(ev.id)}
                        className="text-red-600 hover:text-red-800 p-1 cursor-pointer"
                        title="Xoá sự kiện"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </div>
      )}
      {/* Modal tạo tuần mới */}
      {showNewWeekModal && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-md w-full p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">Tạo tuần học mới</h3>
              <button
                onClick={() => setShowNewWeekModal(false)}
                className="text-slate-400 hover:text-slate-700 text-sm cursor-pointer"
              >
                Đóng
              </button>
            </div>
            <div className="grid grid-cols-2 gap-3 text-sm">
              <div>
                <label className="block text-xs text-slate-600 mb-1">Năm học</label>
                <input
                  type="number"
                  value={newWeekYear}
                  onChange={(e) => setNewWeekYear(Number(e.target.value))}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Tuần số</label>
                <input
                  type="number"
                  value={newWeekNum}
                  onChange={(e) => setNewWeekNum(Number(e.target.value))}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </div>
              <div className="col-span-2">
                <label className="block text-xs text-slate-600 mb-1">Ngày bắt đầu (phải là Thứ 2)</label>
                <input
                  type="date"
                  value={newWeekStart}
                  onChange={(e) => setNewWeekStart(e.target.value)}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </div>
              {weekId > 0 && (
                <div className="col-span-2 space-y-2 bg-slate-50 p-2.5 rounded-lg border border-slate-200">
                  <label className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={copyFromCurrent}
                      onChange={(e) => setCopyFromCurrent(e.target.checked)}
                    />
                    <span>
                      <Copy className="w-3.5 h-3.5 inline mr-1" />
                      Sao chép yêu cầu buổi chiều &amp; cấu hình +3,4 từ Tuần {activeWeek?.week_number}
                    </span>
                  </label>
                  {copyFromCurrent && (
                    <label className="flex items-center gap-2 text-xs text-emerald-800 cursor-pointer pl-5">
                      <input
                        type="checkbox"
                        checked={deductScheduled}
                        onChange={(e) => setDeductScheduled(e.target.checked)}
                      />
                      <span>Tự động trừ số tiết đã xếp ở Tuần {activeWeek?.week_number} (chỉ chuyển phần còn lại)</span>
                    </label>
                  )}
                </div>
              )}
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
              <button
                type="button"
                onClick={() => setShowNewWeekModal(false)}
                className="px-3 py-1.5 rounded-lg border border-slate-300 text-sm cursor-pointer"
              >
                Huỷ
              </button>
              <button
                type="button"
                onClick={() => createWeekMut.mutate()}
                disabled={createWeekMut.isPending}
                className="px-4 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium cursor-pointer"
              >
                {createWeekMut.isPending ? "Đang tạo..." : "Tạo tuần mới"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Modal xếp nhanh Full tuần (Học thêm / Học bù) cho 1 lớp */}
      {showFullWeekModal && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-lg w-full p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">Xếp nhanh Full tuần cho lớp</h3>
              <button
                onClick={() => setShowFullWeekModal(false)}
                className="text-slate-400 hover:text-slate-700 text-sm cursor-pointer"
              >
                Đóng
              </button>
            </div>
            <div className="grid grid-cols-2 gap-3 text-sm">
              <div>
                <label className="block text-xs text-slate-600 mb-1">Chọn lớp</label>
                <select
                  value={fwClassId}
                  onChange={(e) => setFwClassId(Number(e.target.value))}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                >
                  {sortedClasses.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Loại lịch</label>
                <select
                  value={fwMode}
                  onChange={(e) => setFwMode(e.target.value as "extra" | "makeup")}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                >
                  <option value="extra">Full tuần Học thêm (Hỗ trợ CĐ)</option>
                  <option value="makeup">Full tuần Học bù (kíp bù CT)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Số buổi trong tuần</label>
                <select
                  value={fwDays}
                  onChange={(e) => setFwDays(Number(e.target.value))}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                >
                  <option value={5}>5 buổi (Thứ 2 → Thứ 6)</option>
                  <option value={6}>6 buổi (Thứ 2 → Thứ 7)</option>
                </select>
              </div>
              <div className="flex items-end pb-1.5">
                <label className="flex items-center gap-2 text-xs font-medium text-sky-900 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={fwIncludeP34}
                    onChange={(e) => setFwIncludeP34(e.target.checked)}
                  />
                  <span>Học cả Tiết 3,4 (2 kíp/ngày)</span>
                </label>
              </div>
            </div>

            <div>
              <label className="block text-xs text-slate-600 mb-1.5">
                Chọn các môn xoay vòng ({fwSubjectIds.length} môn đã chọn):
              </label>
              <div className="max-h-36 overflow-y-auto grid grid-cols-3 gap-1.5 p-2 border border-slate-200 rounded-lg text-xs">
                {subjects.map((s) => {
                  const checked = fwSubjectIds.includes(s.id);
                  return (
                    <label key={s.id} className="flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() =>
                          setFwSubjectIds((prev) =>
                            checked ? prev.filter((id) => id !== s.id) : [...prev, s.id],
                          )
                        }
                      />
                      <span className="truncate">{s.name}</span>
                    </label>
                  );
                })}
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
              <button
                type="button"
                onClick={() => setShowFullWeekModal(false)}
                className="px-3 py-1.5 rounded-lg border border-slate-300 text-sm cursor-pointer"
              >
                Huỷ
              </button>
              <button
                type="button"
                onClick={() => bulkFullWeekMut.mutate()}
                disabled={bulkFullWeekMut.isPending || fwSubjectIds.length === 0}
                className="px-4 py-1.5 rounded-lg bg-violet-600 hover:bg-violet-700 disabled:opacity-50 text-white text-sm font-medium cursor-pointer"
              >
                {bulkFullWeekMut.isPending
                  ? "Đang tạo..."
                  : `Tạo ${fwDays * (fwIncludeP34 ? 2 : 1)} yêu cầu`}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Modal nhập số tiết còn lại theo Lớp / Giáo viên */}
      {showRemainingModal && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-3xl w-full p-5 space-y-4 shadow-xl max-h-[90vh] flex flex-col">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">
                Nhập số tiết còn lại buổi chiều {activeWeek ? `(Tuần ${activeWeek.week_number})` : ""}
              </h3>
              <button
                type="button"
                onClick={() => setShowRemainingModal(false)}
                className="text-slate-400 hover:text-slate-700 text-sm cursor-pointer"
              >
                Đóng
              </button>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
              <div className="inline-flex rounded-lg border border-slate-300 overflow-hidden text-xs">
                <button
                  type="button"
                  onClick={() => setRemTab("byClass")}
                  className={`px-3 py-1.5 font-semibold cursor-pointer ${
                    remTab === "byClass" ? "bg-emerald-600 text-white" : "bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  Theo Lớp
                </button>
                <button
                  type="button"
                  onClick={() => setRemTab("byTeacher")}
                  className={`px-3 py-1.5 font-semibold cursor-pointer border-l border-slate-300 ${
                    remTab === "byTeacher" ? "bg-emerald-600 text-white" : "bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  Theo Giáo viên
                </button>
                <button
                  type="button"
                  onClick={() => setRemTab("modes")}
                  className={`px-3 py-1.5 font-semibold cursor-pointer border-l border-slate-300 ${
                    remTab === "modes" ? "bg-indigo-600 text-white" : "bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  Full tuần / 4-5 buổi
                </button>
              </div>

              {remTab === "byClass" ? (
                <select
                  value={remClassId || sortedClasses[0]?.id || 0}
                  onChange={(e) => setRemClassId(Number(e.target.value))}
                  className="border border-slate-300 rounded-lg px-2.5 py-1.5 text-sm font-medium"
                >
                  {sortedClasses.map((c) => (
                    <option key={c.id} value={c.id}>
                      Lớp {c.name}
                    </option>
                  ))}
                </select>
              ) : remTab === "byTeacher" ? (
                <select
                  value={remTeacherId || teachers[0]?.id || 0}
                  onChange={(e) => setRemTeacherId(Number(e.target.value))}
                  className="border border-slate-300 rounded-lg px-2.5 py-1.5 text-sm font-medium"
                >
                  {[...teachers]
                    .sort((a, b) => a.full_name.localeCompare(b.full_name, "vi"))
                    .map((t) => (
                      <option key={t.id} value={t.id}>
                        GV: {t.full_name} ({t.code})
                      </option>
                    ))}
                </select>
              ) : null}
            </div>

            {remTab === "modes" ? (
              <div className="flex-1 overflow-y-auto space-y-4 text-xs">
                <div className="p-3 rounded-lg bg-indigo-50 border border-indigo-200 text-indigo-950 space-y-2">
                  <div className="font-semibold text-sm">1. Cấu hình mặc định theo Khối</div>
                  <p className="text-indigo-800">
                    Khi bấm <b>Tự chia lịch tuần</b>, mỗi môn chỉ xếp tối đa <b>1 buổi (2 tiết) / tuần</b> (không lặp lại môn) và ưu tiên môn chưa học ở tuần trước.
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
                    {["12", "11", "10"].map((g) => (
                      <div key={g} className="bg-white border border-indigo-200 rounded-lg p-2.5 flex items-center justify-between gap-2">
                        <span className="font-bold text-slate-800">Khối {g}</span>
                        <select
                          value={gradeModesDraft[g] ?? "4-5"}
                          onChange={(e) => setGradeModesDraft((prev) => ({ ...prev, [g]: e.target.value }))}
                          className="border border-slate-300 rounded px-2 py-1 text-xs font-medium"
                        >
                          <option value="full">Full tuần (5-6 buổi)</option>
                          <option value="4-5">Random 4-5 buổi</option>
                        </select>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="border border-slate-200 rounded-lg p-3 space-y-2">
                  <div className="font-semibold text-sm text-slate-800">2. Ghi đè riêng từng Lớp (tuỳ chọn)</div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 max-h-56 overflow-y-auto">
                    {sortedClasses.map((c) => (
                      <div key={c.id} className="flex items-center justify-between gap-1.5 border border-slate-200 rounded px-2 py-1">
                        <span className="font-semibold text-slate-800">{c.name}</span>
                        <select
                          value={classModesDraft[String(c.id)] ?? ""}
                          onChange={(e) => {
                            const val = e.target.value;
                            setClassModesDraft((prev) => {
                              const next = { ...prev };
                              if (!val) delete next[String(c.id)];
                              else next[String(c.id)] = val;
                              return next;
                            });
                          }}
                          className="border border-slate-300 rounded px-1.5 py-0.5 text-[11px]"
                        >
                          <option value="">Theo Khối</option>
                          <option value="full">Full tuần</option>
                          <option value="4-5">4-5 buổi</option>
                        </select>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            ) : (() => {
              const activeClsId = remClassId || sortedClasses[0]?.id || 0;
              const activeTchId = remTeacherId || teachers[0]?.id || 0;
              const rows =
                remTab === "byClass"
                  ? assignments
                      .filter((a) => a.class_id === activeClsId)
                      .sort((a, b) =>
                        (subjectMap[a.subject_id]?.name ?? "").localeCompare(subjectMap[b.subject_id]?.name ?? "", "vi")
                      )
                  : assignments
                      .filter((a) => a.teacher_id === activeTchId)
                      .sort((a, b) =>
                        (classMap[a.class_id]?.name ?? "").localeCompare(classMap[b.class_id]?.name ?? "", "vi")
                      );

              const totalPeriods = rows.reduce((sum, a) => sum + (remDraft[`${a.class_id}-${a.subject_id}`]?.periods ?? 0), 0);

              const setCell = (
                cid: number,
                sid: number,
                patch: Partial<{ periods: number; kind: "normal" | "makeup" | "extra" | "review" }>
              ) => {
                const k = `${cid}-${sid}`;
                setRemDraft((prev) => {
                  const cur = prev[k] ?? { periods: 0, kind: "extra" };
                  return { ...prev, [k]: { ...cur, ...patch } };
                });
              };

              return (
                <>
                  <div className="flex items-center justify-between text-xs text-slate-600">
                    <span>
                      Đang hiện <b>{rows.length}</b> phân công · Tổng số tiết nhập: <b className="text-emerald-700">{totalPeriods} tiết</b> ({Math.floor(totalPeriods / 2)} buổi 2 tiết)
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setRemDraft((prev) => {
                          const next = { ...prev };
                          for (const a of rows) {
                            const k = `${a.class_id}-${a.subject_id}`;
                            next[k] = { periods: 0, kind: next[k]?.kind ?? "extra" };
                          }
                          return next;
                        });
                      }}
                      className="text-red-600 hover:underline cursor-pointer"
                    >
                      Đặt tất cả về 0
                    </button>
                  </div>

                  <div className="overflow-y-auto flex-1 border border-slate-200 rounded-lg">
                    {rows.length === 0 ? (
                      <div className="p-6 text-center text-sm text-slate-400">
                        Chưa có phân công giảng dạy nào cho lựa chọn này.
                      </div>
                    ) : (
                      <table className="w-full text-xs border-collapse">
                        <thead className="bg-slate-50 text-slate-700 sticky top-0">
                          <tr>
                            <th className="text-left px-3 py-2 border-b border-slate-200">
                              {remTab === "byClass" ? "Môn học" : "Lớp"}
                            </th>
                            <th className="text-left px-3 py-2 border-b border-slate-200">
                              {remTab === "byClass" ? "Giáo viên phụ trách" : "Môn học"}
                            </th>
                            <th className="text-center px-3 py-2 border-b border-slate-200">Số tiết còn lại</th>
                            <th className="text-center px-3 py-2 border-b border-slate-200">Loại lịch</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {rows.map((a) => {
                            const k = `${a.class_id}-${a.subject_id}`;
                            const val = remDraft[k] ?? { periods: 0, kind: "extra" };
                            return (
                              <tr key={a.id} className={val.periods > 0 ? "bg-emerald-50/40" : ""}>
                                <td className="px-3 py-2 font-semibold text-slate-900">
                                  {remTab === "byClass"
                                    ? subjectMap[a.subject_id]?.name ?? `Môn #${a.subject_id}`
                                    : classMap[a.class_id]?.name ?? `Lớp #${a.class_id}`}
                                </td>
                                <td className="px-3 py-2 text-slate-700">
                                  {remTab === "byClass"
                                    ? teacherMap[a.teacher_id]?.full_name ?? `GV #${a.teacher_id}`
                                    : subjectMap[a.subject_id]?.name ?? `Môn #${a.subject_id}`}
                                </td>
                                <td className="px-3 py-2 text-center">
                                  <div className="inline-flex items-center gap-1">
                                    <button
                                      type="button"
                                      onClick={() =>
                                        setCell(a.class_id, a.subject_id, { periods: Math.max(0, val.periods - 2) })
                                      }
                                      className="px-2 py-0.5 rounded border border-slate-300 bg-white hover:bg-slate-100 cursor-pointer"
                                    >
                                      -2
                                    </button>
                                    <input
                                      type="number"
                                      min={0}
                                      max={40}
                                      value={val.periods}
                                      onChange={(e) =>
                                        setCell(a.class_id, a.subject_id, {
                                          periods: Math.max(0, Math.min(40, Number(e.target.value) || 0)),
                                        })
                                      }
                                      className="w-14 text-center border border-slate-300 rounded px-1.5 py-0.5 font-semibold"
                                    />
                                    <button
                                      type="button"
                                      onClick={() =>
                                        setCell(a.class_id, a.subject_id, { periods: Math.min(40, val.periods + 2) })
                                      }
                                      className="px-2 py-0.5 rounded border border-slate-300 bg-white hover:bg-slate-100 cursor-pointer"
                                    >
                                      +2
                                    </button>
                                  </div>
                                </td>
                                <td className="px-3 py-2 text-center">
                                  <select
                                    value={val.kind}
                                    onChange={(e) =>
                                      setCell(a.class_id, a.subject_id, {
                                        kind: e.target.value as "normal" | "makeup" | "extra" | "review",
                                      })
                                    }
                                    className="border border-slate-300 rounded px-2 py-1 text-xs"
                                  >
                                    <option value="extra">Học thêm / CĐ</option>
                                    <option value="normal">Thường / Ôn thi</option>
                                    <option value="review">Ôn thi TN</option>
                                    <option value="makeup">Học bù</option>
                                  </select>
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    )}
                  </div>

                  <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-100 text-xs text-slate-500">
                    <span>Lưu ý: Nếu lớp có học thêm Tiết 3,4 cùng ngày thì cả Tiết 1,2 và Tiết 3,4 đều phải là Học bù.</span>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => setShowRemainingModal(false)}
                        className="px-3 py-1.5 rounded-lg border border-slate-300 text-sm text-slate-700 cursor-pointer"
                      >
                        Huỷ
                      </button>
                      <button
                        type="button"
                        disabled={syncRemainingMut.isPending || rows.length === 0}
                        onClick={() => {
                          const items = rows.map((a) => {
                            const cur = remDraft[`${a.class_id}-${a.subject_id}`] ?? { periods: 0, kind: "extra" };
                            return {
                              class_id: a.class_id,
                              subject_id: a.subject_id,
                              remaining_periods: cur.periods,
                              kind: cur.kind,
                            };
                          });
                          syncRemainingMut.mutate(items);
                        }}
                        className="px-4 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm font-medium cursor-pointer"
                      >
                        {syncRemainingMut.isPending ? "Đang lưu..." : "Lưu số tiết tuần này"}
                      </button>
                      <button
                        type="button"
                        disabled={saveQuotasMut.isPending}
                        onClick={() => saveQuotasMut.mutate({ andGenerate: true })}
                        className="px-4 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-sm font-medium cursor-pointer"
                        title="Lưu quỹ tiết chung & tự chọn 4-5 buổi (hoặc Full tuần) không lặp lại môn cho tuần này"
                      >
                        {saveQuotasMut.isPending ? "Đang chia..." : "Lưu quỹ & Tự chia tuần"}
                      </button>
                    </div>
                  </div>
                </>
              );
            })()}
            {remTab === "modes" && (
              <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowRemainingModal(false)}
                  className="px-3 py-1.5 rounded-lg border border-slate-300 text-sm text-slate-700 cursor-pointer"
                >
                  Huỷ
                </button>
                <button
                  type="button"
                  disabled={saveQuotasMut.isPending}
                  onClick={() => saveQuotasMut.mutate({ andGenerate: false })}
                  className="px-4 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-900 disabled:opacity-50 text-white text-sm font-medium cursor-pointer"
                >
                  Lưu cấu hình
                </button>
                <button
                  type="button"
                  disabled={saveQuotasMut.isPending}
                  onClick={() => saveQuotasMut.mutate({ andGenerate: true })}
                  className="px-4 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-sm font-medium cursor-pointer"
                >
                  {saveQuotasMut.isPending ? "Đang chia..." : "Lưu & Tự chia lịch tuần này"}
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Modal tạo buổi học ghép nhiều lớp */}
      {showGroupModal && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-lg w-full p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">Tạo buổi học ghép nhiều lớp</h3>
              <button type="button" onClick={() => setShowGroupModal(false)} className="text-slate-400 hover:text-slate-700 text-sm cursor-pointer">
                Đóng
              </button>
            </div>
            <div className="grid grid-cols-2 gap-3 text-sm">
              <div>
                <label className="block text-xs text-slate-600 mb-1">Thứ</label>
                <select value={lgWeekday} onChange={(e) => setLgWeekday(Number(e.target.value))} className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5">
                  {weekdays.map((wd) => (
                    <option key={wd} value={wd}>{formatWeekday(wd)}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Ca học</label>
                <select value={lgPeriodId} onChange={(e) => setLgPeriodId(Number(e.target.value))} className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5">
                  {afternoonPeriods.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.index_in_session === 1 ? "Tiết 1,2" : p.index_in_session === 2 ? "Tiết 3,4" : `Tiết ${p.index_in_session}`}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Môn học</label>
                <select
                  value={lgSubjectId}
                  onChange={(e) => {
                    const nextSubId = Number(e.target.value);
                    setLgSubjectId(nextSubId);
                    const validIds = new Set(teacherSubjects.filter((ts) => ts.subject_id === nextSubId).map((ts) => ts.teacher_id));
                    const matched = teachers.find((t) => t.is_active && validIds.has(t.id));
                    if (matched) setLgTeacherId(matched.id);
                  }}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                >
                  {subjects.map((s) => (
                    <option key={s.id} value={s.id}>{s.name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Giáo viên (theo môn)</label>
                <select value={lgTeacherId} onChange={(e) => setLgTeacherId(Number(e.target.value))} className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5">
                  {teachersForGroupSubject.map((t) => (
                    <option key={t.id} value={t.id}>{t.full_name} ({t.code})</option>
                  ))}
                </select>
              </div>
              <div className="col-span-2">
                <label className="block text-xs text-slate-600 mb-1">Loại buổi ghép</label>
                <select
                  value={lgKind}
                  onChange={(e) => {
                    const nextKind = e.target.value as "normal" | "makeup" | "hsg" | "support" | "exam_prep";
                    setLgKind(nextKind);
                    if (nextKind === "exam_prep") {
                      const grade12Ids = new Set(
                        classes.filter((c) => c.is_active && (String(c.grade) === "12" || c.name.trim().startsWith("12"))).map((c) => c.id),
                      );
                      setLgClassIds((prev) => prev.filter((id) => grade12Ids.has(id)));
                    }
                  }}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                >
                  <option value="support">Phụ đạo / Chuyên đề</option>
                  <option value="exam_prep">Ôn thi TN</option>
                  <option value="hsg">Bồi dưỡng HSG</option>
                  <option value="makeup">Học bù</option>
                  <option value="normal">Thường</option>
                </select>
              </div>
              <div className="col-span-2">
                <label className="block text-xs text-slate-600 mb-1">
                  {lgKind === "hsg"
                    ? `Chọn lớp (không bắt buộc với Đội tuyển HSG — đã chọn ${lgClassIds.length} lớp)`
                    : `Chọn các lớp học chung (${lgClassIds.length} lớp)${lgKind === "exam_prep" ? " · Chỉ hiện Khối 12" : ""}`}
                </label>
                {lgKind === "hsg" && (
                  <p className="text-[11px] text-violet-700 mb-1.5">
                    Đội tuyển HSG không gắn cố định 1 lớp — bạn có thể bấm tạo ngay mà không cần chọn lớp.
                  </p>
                )}
                <div className="flex flex-wrap gap-1.5 max-h-36 overflow-y-auto border border-slate-200 rounded-lg p-2">
                  {groupEligibleClasses.map((c) => {
                    const checked = lgClassIds.includes(c.id);
                    const busy = busyClassIdsForGroupSlot.has(c.id);
                    return (
                      <label key={c.id} className={`inline-flex items-center gap-1 text-xs px-2 py-1 rounded border cursor-pointer ${checked ? "bg-violet-100 border-violet-400 text-violet-900" : busy ? "bg-amber-50 border-amber-200 text-amber-800" : "bg-slate-50 border-slate-200"}`}>
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => setLgClassIds((prev) => (checked ? prev.filter((x) => x !== c.id) : [...prev, c.id]))}
                        />
                        <span>{c.name}{busy ? " (đã có tiết)" : ""}</span>
                      </label>
                    );
                  })}
                </div>
              </div>
              {lgError && (
                <div className="col-span-2 p-2.5 rounded-lg bg-red-50 border border-red-200 text-xs text-red-700">
                  {lgError}
                </div>
              )}
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
              <button type="button" onClick={() => setShowGroupModal(false)} className="px-3 py-1.5 rounded-lg border text-sm cursor-pointer">
                Huỷ
              </button>
              <button
                type="button"
                onClick={() => createGroupMut.mutate()}
                disabled={createGroupMut.isPending || (lgKind !== "hsg" && lgClassIds.length < 2)}
                className="px-4 py-1.5 rounded-lg bg-violet-600 hover:bg-violet-700 disabled:opacity-50 text-white text-sm font-medium cursor-pointer"
              >
                {createGroupMut.isPending
                  ? "Đang tạo..."
                  : lgKind === "hsg" && lgClassIds.length === 0
                    ? "Tạo lịch HSG"
                    : `Tạo buổi ghép (${lgClassIds.length} lớp)`}
              </button>
            </div>
          </div>
        </div>
      )}

      {showSubModal && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-2xl w-full p-5 space-y-4 shadow-xl max-h-[85vh] flex flex-col">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3 className="font-bold text-slate-900">Tìm Giáo viên rảnh / Dạy thay tức thì</h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Lọc những giáo viên không trùng lịch dạy và không báo bận tại khung giờ bạn cần phân công.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowSubModal(false)}
                className="text-slate-400 hover:text-slate-700 text-sm cursor-pointer"
              >
                ✕
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-sm">
              <select
                value={subWeekday}
                onChange={(e) => setSubWeekday(Number(e.target.value))}
                className="border border-slate-300 rounded-lg px-2.5 py-1.5"
              >
                {[2, 3, 4, 5, 6, 7].map((wd) => (
                  <option key={wd} value={wd}>
                    {formatWeekday(wd)}
                  </option>
                ))}
              </select>

              <select
                value={effectiveSubPeriodId}
                onChange={(e) => setSubPeriodId(Number(e.target.value))}
                className="border border-slate-300 rounded-lg px-2.5 py-1.5"
              >
                {afternoonPeriods.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.index_in_session === 1 ? "Chiều - Tiết 1,2" : p.index_in_session === 2 ? "Chiều - Tiết 3,4" : `Chiều - Tiết ${p.index_in_session}`}
                  </option>
                ))}
              </select>

              <select
                value={subSubjectId}
                onChange={(e) => setSubSubjectId(Number(e.target.value))}
                className="border border-slate-300 rounded-lg px-2.5 py-1.5"
              >
                <option value={0}>-- Tất cả môn học --</option>
                {subjects.map((s) => (
                  <option key={s.id} value={s.id}>
                    Ưu tiên môn: {s.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex-1 overflow-y-auto border border-slate-200 rounded-lg divide-y divide-slate-100">
              {loadingAvailableTeachers ? (
                <div className="p-6 text-center text-sm text-slate-500">Đang kiểm tra lịch giáo viên...</div>
              ) : availableTeachers.length === 0 ? (
                <div className="p-6 text-center text-sm text-slate-500">Không có giáo viên nào rảnh ở khung giờ này.</div>
              ) : (
                availableTeachers.map((t) => (
                  <div key={t.teacher_id} className="px-3.5 py-2.5 flex items-center justify-between gap-2 text-sm hover:bg-slate-50">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-medium text-slate-900">{t.full_name}</span>
                      <span className="text-xs text-slate-400">({t.code})</span>
                      {t.matches_subject && (
                        <span className="px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[11px] font-semibold">
                          Cùng môn
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-slate-600 shrink-0">
                      Đã xếp tuần này: <b>{t.week_periods}</b> / {t.max_periods_per_week} tiết
                    </div>
                  </div>
                ))
              )}
            </div>

            <div className="flex items-center justify-between pt-2 border-t border-slate-100 text-xs text-slate-500">
              <span>Tìm thấy {availableTeachers.length} giáo viên rảnh (xếp theo cùng môn &amp; ít tiết nhất trước).</span>
              <button type="button" onClick={() => setShowSubModal(false)} className="px-3 py-1.5 rounded-lg border text-sm text-slate-700 cursor-pointer">
                Đóng
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

