import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, CalendarOff, CheckCircle2, Lock, Plus, Sparkles, Trash2, Unlock } from "lucide-react";
import { ApiError, apiFetch } from "../../api/client";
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

  // Form thêm yêu cầu buổi chiều
  const [reqClassId, setReqClassId] = useState<number>(0);
  const [reqSubjectId, setReqSubjectId] = useState<number>(0);
  const [reqKind, setReqKind] = useState<"normal" | "makeup" | "extra" | "review">("normal");
  const [reqNote, setReqNote] = useState<string>("");

  const { data: weeks = [] } = useQuery({ queryKey: ["weeks"], queryFn: () => apiFetch<SchoolWeek[]>("/school-weeks") });
  const { data: classes = [] } = useQuery({ queryKey: ["classes"], queryFn: () => apiFetch<SchoolClass[]>("/classes") });
  const { data: teachers = [] } = useQuery({ queryKey: ["teachers"], queryFn: () => apiFetch<Teacher[]>("/teachers") });
  const { data: subjects = [] } = useQuery({ queryKey: ["subjects"], queryFn: () => apiFetch<Subject[]>("/subjects") });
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
    mutationFn: () =>
      apiFetch<AfternoonSolveResponse>(`/school-weeks/${weekId}/afternoon-requests/solve?save=true&replace_unlocked=true`, {
        method: "POST",
      }),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      const unplacedCount = res.unplaced_request_ids.length;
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
            title: evTitle.trim() || "Nghỉ toàn trường",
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

  // Khi chọn môn trong modal, tự gợi ý GV được phân công cho (lớp, môn)
  const handleSubjectChange = (newSubId: number) => {
    setFormSubjectId(newSubId);
    if (editingCell) {
      const matched = assignments.find((a) => a.class_id === editingCell.cls.id && a.subject_id === newSubId);
      if (matched) setFormTeacherId(matched.teacher_id);
    }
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
            onClick={() => solveMut.mutate()}
            disabled={solveMut.isPending || weekId === 0}
            className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white text-sm font-medium cursor-pointer"
          >
            <Sparkles className="w-4 h-4" />
            {solveMut.isPending ? "Đang xếp chiều..." : "Xếp tự động buổi chiều"}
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

      {/* Bảng lưới buổi chiều vừa khít 1 khung hình */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        {afternoonPeriods.length === 0 ? (
          <div className="p-6 text-center text-sm text-slate-500">
            Chưa cấu hình buổi chiều (`order_index = 2`). Vui lòng kiểm tra cấu hình buổi học.
          </div>
        ) : (
          <table className="w-full table-fixed border-collapse text-[11px] leading-tight">
            <thead>
              <tr className="bg-slate-100 text-slate-800">
                <th
                  rowSpan={2}
                  className="bg-slate-100 border border-slate-300 px-1.5 py-1.5 text-left font-bold w-[84px]"
                >
                  LỚP / THỨ
                </th>
                {weekdays.map((wd) => (
                  <th
                    key={wd}
                    colSpan={afternoonPeriods.length}
                    className="border border-slate-300 px-1 py-1 text-center font-bold bg-slate-100"
                  >
                    {formatWeekday(wd)}
                    {activeWeek ? ` (${addDaysIso(activeWeek.start_date, wd - 2)})` : ""}
                  </th>
                ))}
              </tr>
              <tr className="bg-slate-50 text-slate-600">
                {weekdays.map((wd) =>
                  afternoonPeriods.map((p) => (
                    <th
                      key={`${wd}-${p.id}`}
                      className="border border-slate-300 px-1 py-1 text-center font-semibold"
                    >
                      {p.index_in_session === 1 ? "Tiết 1,2" : p.index_in_session === 2 ? "Tiết 3,4" : `Tiết ${p.index_in_session}`}
                    </th>
                  )),
                )}
              </tr>
            </thead>
            <tbody>
              {sortedClasses.map((cls) => {
                const allowP34 = allowP34Set.has(cls.id);
                return (
                <tr key={cls.id} className="hover:bg-slate-50/70">
                  <td className="sticky left-0 z-10 bg-white border border-slate-300 px-2.5 py-1.5 font-semibold text-slate-900">
                    <div className="flex items-center justify-between gap-1.5">
                      <span>{cls.name}</span>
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
                  </td>
                  {weekdays.map((wd) =>
                    afternoonPeriods.map((p) => {
                      const entry = entryLookup.get(`${cls.id}-${wd}-${p.id}`);
                      const blocked = blockedLookup.get(`${cls.id}-${wd}-${p.id}`);
                      const ev =
                        eventLookup.classEvMap.get(`${cls.id}-${wd}-${p.id}`) ??
                        eventLookup.schoolMap.get(`${wd}-${p.id}`);

                      if (ev) {
                        return (
                          <td
                            key={`${cls.id}-${wd}-${p.id}`}
                            className="border border-slate-300 px-1.5 py-1 text-center bg-amber-50 text-amber-800 font-medium"
                            title={ev.title}
                          >
                            {ev.title}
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
                        const subj = subjectMap[entry.subject_id];
                        const tch = teacherMap[entry.teacher_id];
                        const reqInfo = reqKindLookup.get(`${cls.id}-${entry.subject_id}`);
                        const kind = reqInfo?.kind ?? "normal";
                        const prefix = kind === "makeup" ? "Bù " : kind === "extra" ? "CĐ " : "";
                        const cellColor =
                          kind === "makeup"
                            ? "bg-sky-50 text-sky-900"
                            : kind === "extra"
                              ? "bg-violet-50 text-violet-900"
                              : "bg-emerald-50/60 text-slate-900";
                        return (
                          <td
                            key={`${cls.id}-${wd}-${p.id}`}
                            onClick={() => openCellModal(cls, wd, p, entry, blocked)}
                            className={`border border-slate-300 px-1.5 py-1 text-center cursor-pointer hover:ring-2 hover:ring-blue-400 ${cellColor}`}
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
                          onClick={() => openCellModal(cls, wd, p, undefined, undefined)}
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
              );
              })}

              {/* Hàng nhóm gộp (LessonGroups) giống Sinh(A1,2,3), Anh(tất cả 12)... */}
              {lessonGroups.map((lg) => {
                const subj = subjectMap[lg.subject_id];
                const tch = teacherMap[lg.teacher_id];
                const clsNames = lg.class_ids.map((cid) => classMap[cid]?.name).filter(Boolean).join(", ");
                return (
                  <tr key={`lg-${lg.id}`} className="bg-indigo-50/40">
                    <td className="sticky left-0 z-10 bg-indigo-50 border border-slate-300 px-3 py-1.5 font-semibold text-indigo-900">
                      Nhóm {subj?.name} ({clsNames})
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
            </tbody>
          </table>
        )}
      </div>

      {/* Danh sách yêu cầu buổi chiều & thêm nhanh */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-slate-900">
            Danh sách Yêu cầu buổi chiều ({requests.length} yêu cầu)
          </h2>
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
                  const asn = assignments.find((a) => a.class_id === r.class_id && a.subject_id === r.subject_id);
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
                      <td className="px-3 py-1.5 text-center">{r.periods}</td>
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
                <label className="block text-xs font-medium text-slate-600 mb-1">Giáo viên</label>
                <select
                  value={formTeacherId}
                  onChange={(e) => setFormTeacherId(Number(e.target.value))}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                >
                  {teachers.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.code} ({t.full_name})
                    </option>
                  ))}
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
                disabled={createEventMut.isPending || !evTitle.trim()}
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
                        <span className="font-semibold text-amber-900">{ev.title}</span>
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
    </div>
  );
}

