import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, History, Lock, Sparkles, Unlock } from "lucide-react";
import { ApiError, apiFetch } from "../../api/client";
import type {
  Assignment,
  AutoScheduleResponse,
  ConflictIssue,
  Period,
  Room,
  ScheduleSession,
  SchoolClass,
  SchoolWeek,
  Subject,
  SystemSettings,
  Teacher,
  TimetableChangeLog,
  TimetableEntry,
} from "../../types";
import { checkTimetableConflictsClient } from "../../utils/conflictChecker";
import { formatWeekday } from "../../utils/dateUtils";

export function AdminTimetablePage() {
  const qc = useQueryClient();
  const [selectedWeekId, setSelectedWeekId] = useState<number>(0);
  const [filterMode, setFilterMode] = useState<"class" | "teacher">("class");
  const [selectedTargetId, setSelectedTargetId] = useState<number>(0);
  const [scope, setScope] = useState<"both" | "morning" | "afternoon">("both");
  const [showHistory, setShowHistory] = useState(false);

  const [editingSlot, setEditingSlot] = useState<{
    weekday: number;
    periodId: number;
    entry?: TimetableEntry;
  } | null>(null);
  const [formSubjectId, setFormSubjectId] = useState<number>(0);
  const [formTeacherId, setFormTeacherId] = useState<number>(0);
  const [formRoomId, setFormRoomId] = useState<number | null>(null);

  const [banner, setBanner] = useState<{
    type: "ok" | "warn" | "err";
    text: string;
    items?: string[];
  } | null>(null);

  const { data: weeks = [] } = useQuery({ queryKey: ["weeks"], queryFn: () => apiFetch<SchoolWeek[]>("/school-weeks") });
  const { data: classes = [] } = useQuery({ queryKey: ["classes"], queryFn: () => apiFetch<SchoolClass[]>("/classes") });
  const { data: teachers = [] } = useQuery({ queryKey: ["teachers"], queryFn: () => apiFetch<Teacher[]>("/teachers") });
  const { data: subjects = [] } = useQuery({ queryKey: ["subjects"], queryFn: () => apiFetch<Subject[]>("/subjects") });
  const { data: assignments = [] } = useQuery({ queryKey: ["assignments"], queryFn: () => apiFetch<Assignment[]>("/assignments") });
  const { data: sessions = [] } = useQuery({ queryKey: ["sessions"], queryFn: () => apiFetch<ScheduleSession[]>("/sessions") });
  const { data: periods = [] } = useQuery({ queryKey: ["periods"], queryFn: () => apiFetch<Period[]>("/periods") });
  const { data: rooms = [] } = useQuery({ queryKey: ["rooms"], queryFn: () => apiFetch<Room[]>("/rooms") });
  const { data: settings } = useQuery({ queryKey: ["settings"], queryFn: () => apiFetch<SystemSettings>("/settings") });

  const weekId = selectedWeekId || weeks[0]?.id || 0;
  const targetId =
    selectedTargetId || (filterMode === "class" ? classes[0]?.id || 0 : teachers[0]?.id || 0);

  const { data: entries = [] } = useQuery({
    queryKey: ["timetable", weekId],
    queryFn: () => apiFetch<TimetableEntry[]>(`/school-weeks/${weekId}/timetable`),
    enabled: weekId > 0,
  });

  const { data: historyLogs = [] } = useQuery({
    queryKey: ["timetable-history", weekId],
    queryFn: () => apiFetch<TimetableChangeLog[]>(`/school-weeks/${weekId}/timetable/history`),
    enabled: weekId > 0 && showHistory,
  });

  const teacherMap = useMemo(() => Object.fromEntries(teachers.map((t) => [t.id, t])), [teachers]);
  const classMap = useMemo(() => Object.fromEntries(classes.map((c) => [c.id, c])), [classes]);
  const subjectMap = useMemo(() => Object.fromEntries(subjects.map((s) => [s.id, s])), [subjects]);
  const periodMap = useMemo(() => Object.fromEntries(periods.map((p) => [p.id, p])), [periods]);
  const roomMap = useMemo(() => Object.fromEntries(rooms.map((r) => [r.id, r])), [rooms]);

  const weekdays = settings?.active_weekdays ?? [2, 3, 4, 5, 6, 7];

  const filteredLookup = useMemo(() => {
    const map = new Map<string, TimetableEntry>();
    for (const e of entries) {
      if (
        (filterMode === "class" && e.class_id === targetId) ||
        (filterMode === "teacher" && e.teacher_id === targetId)
      ) {
        map.set(`${e.weekday}-${e.period_id}`, e);
      }
    }
    return map;
  }, [entries, filterMode, targetId]);

  const clientConflictPreview = useMemo(() => {
    if (!editingSlot || !settings || filterMode !== "class" || !formSubjectId || !formTeacherId) {
      return { hardErrors: [] as ConflictIssue[], softWarnings: [] as ConflictIssue[] };
    }
    return checkTimetableConflictsClient(
      {
        entryId: editingSlot.entry?.id,
        weekday: editingSlot.weekday,
        periodId: editingSlot.periodId,
        classId: targetId,
        subjectId: formSubjectId,
        teacherId: formTeacherId,
        roomId: formRoomId,
      },
      entries,
      teacherMap,
      classMap,
      subjectMap,
      periodMap,
      [],
      assignments,
      settings
    );
  }, [
    editingSlot,
    settings,
    filterMode,
    formSubjectId,
    formTeacherId,
    formRoomId,
    targetId,
    entries,
    teacherMap,
    classMap,
    subjectMap,
    periodMap,
    assignments,
  ]);

  const autoSchedule = useMutation({
    mutationFn: () =>
      apiFetch<AutoScheduleResponse>(`/school-weeks/${weekId}/timetable/auto`, {
        method: "POST",
        body: JSON.stringify({ scope }),
      }),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      void qc.invalidateQueries({ queryKey: ["timetable-history", weekId] });
      if (res.status === "INFEASIBLE") {
        setBanner({
          type: "err",
          text: "Không thể xếp tự động do mâu thuẫn ràng buộc cứng:",
          items: res.conflicts,
        });
      } else if (res.soft_warnings.length > 0) {
        setBanner({
          type: "warn",
          text: `Xếp tự động ${res.status} (${res.created_count} tiết trong ${res.solve_time_seconds}s) kèm cảnh báo mềm:`,
          items: res.soft_warnings.map((w) => w.message),
        });
      } else {
        setBanner({
          type: "ok",
          text: `Xếp tự động thành công (${res.status}): ${res.created_count} tiết trong ${res.solve_time_seconds}s.`,
        });
      }
    },
    onError: (err) => {
      setBanner({ type: "err", text: err instanceof ApiError ? err.message : "Lỗi xếp tự động." });
    },
  });

  const copyPrevWeek = useMutation({
    mutationFn: () => {
      const idx = weeks.findIndex((w) => w.id === weekId);
      const prev = idx >= 0 && idx + 1 < weeks.length ? weeks[idx + 1] : null;
      if (!prev) throw new Error("Không tìm thấy tuần trước đó.");
      return apiFetch<{ copied_count: number; skipped_count: number }>(
        `/school-weeks/${weekId}/timetable/copy-from/${prev.id}`,
        { method: "POST" }
      );
    },
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      setBanner({
        type: "ok",
        text: `Đã sao chép ${res.copied_count} tiết từ tuần trước (bỏ qua ${res.skipped_count} tiết trùng).`,
      });
    },
    onError: (err) => {
      setBanner({ type: "err", text: err instanceof Error ? err.message : "Lỗi sao chép tuần." });
    },
  });

  const saveManualEntry = useMutation({
    mutationFn: async () => {
      if (!editingSlot) return;
      if (editingSlot.entry) {
        return apiFetch<{ soft_warnings: ConflictIssue[] }>(
          `/timetable/entries/${editingSlot.entry.id}`,
          {
            method: "PATCH",
            body: JSON.stringify({
              subject_id: formSubjectId,
              teacher_id: formTeacherId,
              room_id: formRoomId,
            }),
          }
        );
      }
      return apiFetch<{ soft_warnings: ConflictIssue[] }>(
        `/school-weeks/${weekId}/timetable/entries`,
        {
          method: "POST",
          body: JSON.stringify({
            weekday: editingSlot.weekday,
            period_id: editingSlot.periodId,
            class_id: targetId,
            subject_id: formSubjectId,
            teacher_id: formTeacherId,
            room_id: formRoomId,
          }),
        }
      );
    },
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      setEditingSlot(null);
      if (res && res.soft_warnings.length > 0) {
        setBanner({
          type: "warn",
          text: "Đã lưu tiết học kèm cảnh báo mềm:",
          items: res.soft_warnings.map((w) => w.message),
        });
      } else {
        setBanner({ type: "ok", text: "Đã lưu tiết học." });
      }
    },
    onError: (err) => {
      if (err instanceof ApiError && err.detail && typeof err.detail === "object" && "hard_errors" in err.detail) {
        const errs = (err.detail as { hard_errors: ConflictIssue[] }).hard_errors;
        setBanner({ type: "err", text: "Vi phạm ràng buộc cứng:", items: errs.map((e) => e.message) });
      } else {
        setBanner({ type: "err", text: err instanceof ApiError ? err.message : "Lỗi lưu tiết." });
      }
    },
  });

  const toggleLock = useMutation({
    mutationFn: (entry: TimetableEntry) =>
      apiFetch(`/timetable/entries/${entry.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_locked: !entry.is_locked }),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      setEditingSlot(null);
    },
  });

  const deleteEntry = useMutation({
    mutationFn: (id: number) => apiFetch(`/timetable/entries/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["timetable", weekId] });
      setEditingSlot(null);
    },
  });

  const openSlotModal = (weekday: number, periodId: number, entry?: TimetableEntry) => {
    if (filterMode !== "class") return;
    setEditingSlot({ weekday, periodId, entry });
    setFormSubjectId(entry?.subject_id ?? subjects[0]?.id ?? 0);
    const defaultAssign = assignments.find(
      (a) => a.class_id === targetId && a.subject_id === (entry?.subject_id ?? subjects[0]?.id)
    );
    setFormTeacherId(entry?.teacher_id ?? defaultAssign?.teacher_id ?? teachers[0]?.id ?? 0);
    setFormRoomId(entry?.room_id ?? null);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-bold text-slate-900">Xếp Thời Khoá Biểu Tuần</h1>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={scope}
            onChange={(e) => setScope(e.target.value as typeof scope)}
            className="border border-slate-300 rounded-lg px-3 py-2 text-sm bg-white"
          >
            <option value="both">Cả ngày (Sáng + Chiều)</option>
            <option value="morning">Chỉ buổi Sáng</option>
            <option value="afternoon">Chỉ buổi Chiều</option>
          </select>

          <button
            disabled={!weekId || autoSchedule.isPending}
            onClick={() => autoSchedule.mutate()}
            className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-50 cursor-pointer"
          >
            <Sparkles className="w-4 h-4" />
            {autoSchedule.isPending ? "Đang xếp..." : "Xếp tự động"}
          </button>

          <button
            disabled={!weekId || copyPrevWeek.isPending}
            onClick={() => copyPrevWeek.mutate()}
            className="flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm hover:bg-slate-50 cursor-pointer"
          >
            <Copy className="w-4 h-4" />
            Sao chép tuần trước
          </button>

          <button
            onClick={() => setShowHistory(!showHistory)}
            className="flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm hover:bg-slate-50 cursor-pointer"
          >
            <History className="w-4 h-4" />
            Lịch sử
          </button>
        </div>
      </div>

      <div className="bg-white p-4 rounded-xl border border-slate-200 flex flex-wrap items-center gap-3">
        <select
          value={weekId}
          onChange={(e) => setSelectedWeekId(Number(e.target.value))}
          className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
        >
          {weeks.map((w) => (
            <option key={w.id} value={w.id}>
              Tuần {w.week_number}/{w.year} ({w.start_date} → {w.end_date})
            </option>
          ))}
        </select>

        <select
          value={filterMode}
          onChange={(e) => {
            setFilterMode(e.target.value as "class" | "teacher");
            setSelectedTargetId(0);
          }}
          className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
        >
          <option value="class">Xem & Xếp theo Lớp</option>
          <option value="teacher">Xem theo Giáo viên</option>
        </select>

        <select
          value={targetId}
          onChange={(e) => setSelectedTargetId(Number(e.target.value))}
          className="border border-slate-300 rounded-lg px-3 py-2 text-sm min-w-44"
        >
          {filterMode === "class"
            ? classes.map((c) => <option key={c.id} value={c.id}>Lớp {c.name}</option>)
            : teachers.map((t) => <option key={t.id} value={t.id}>{t.code} - {t.full_name}</option>)}
        </select>
      </div>

      {banner && (
        <div
          className={`p-3 rounded-lg border text-sm ${
            banner.type === "ok"
              ? "bg-emerald-50 border-emerald-200 text-emerald-800"
              : banner.type === "warn"
              ? "bg-amber-50 border-amber-200 text-amber-800"
              : "bg-red-50 border-red-200 text-red-700"
          }`}
        >
          <div className="font-medium">{banner.text}</div>
          {banner.items && banner.items.length > 0 && (
            <ul className="list-disc pl-5 mt-1">
              {banner.items.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
        <table className="w-full text-sm border-collapse">
          <thead>
            <tr className="bg-slate-100 border-b border-slate-200">
              <th className="p-2.5 text-left w-24">Buổi</th>
              <th className="p-2.5 text-left w-24">Tiết</th>
              {weekdays.map((wd) => (
                <th key={wd} className="p-2.5 text-center min-w-36 border-l border-slate-200">
                  {formatWeekday(wd)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sessions.map((sess) => {
              const sessPeriods = periods.filter((p) => p.session_id === sess.id);
              return sessPeriods.map((period, pIdx) => (
                <tr key={period.id} className="border-b border-slate-200">
                  {pIdx === 0 && (
                    <td
                      rowSpan={sessPeriods.length}
                      className="p-2.5 font-semibold text-blue-800 bg-blue-50/40 align-middle text-center border-r border-slate-200"
                    >
                      {sess.name}
                    </td>
                  )}
                  <td className="p-2.5 text-slate-600 whitespace-nowrap">
                    <div className="font-medium">Tiết {period.index_in_session}</div>
                    <div className="text-xs text-slate-400">
                      {period.start_time?.slice(0, 5)} - {period.end_time?.slice(0, 5)}
                    </div>
                  </td>
                  {weekdays.map((wd) => {
                    const entry = filteredLookup.get(`${wd}-${period.id}`);
                    return (
                      <td
                        key={wd}
                        onClick={() => openSlotModal(wd, period.id, entry)}
                        className={`p-2 border-l border-slate-200 align-top transition ${
                          filterMode === "class" ? "cursor-pointer hover:bg-blue-50/50" : ""
                        } ${entry?.is_locked ? "bg-slate-200/70" : ""}`}
                      >
                        {entry ? (
                          <div className="space-y-0.5">
                            <div className="flex items-center justify-between gap-1">
                              <span className="font-semibold text-slate-900">
                                {subjectMap[entry.subject_id]?.name}
                              </span>
                              {entry.is_locked && <Lock className="w-3.5 h-3.5 text-slate-600" />}
                            </div>
                            <div className="text-xs text-slate-600">
                              {filterMode === "class"
                                ? teacherMap[entry.teacher_id]?.full_name
                                : `Lớp ${classMap[entry.class_id]?.name}`}
                            </div>
                            {entry.room_id && (
                              <div className="text-xs text-blue-600">
                                {roomMap[entry.room_id]?.name}
                              </div>
                            )}
                          </div>
                        ) : (
                          <span className="text-xs text-slate-300">--</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ));
            })}
          </tbody>
        </table>
      </div>

      {showHistory && (
        <div className="bg-white p-4 rounded-xl border border-slate-200 space-y-2">
          <h2 className="font-semibold text-slate-800">Lịch sử thay đổi tuần này</h2>
          <ul className="space-y-1 text-sm text-slate-600 max-h-60 overflow-y-auto">
            {historyLogs.map((log) => (
              <li key={log.id} className="border-b border-slate-100 py-1">
                <span className="text-xs text-slate-400 mr-2">{log.created_at}</span>
                <span className="font-medium text-slate-800">[{log.action}]</span> {log.summary}
              </li>
            ))}
          </ul>
        </div>
      )}

      {editingSlot && (
        <div className="fixed inset-0 bg-black/40 flex items-center justify-center p-4 z-50">
          <div className="bg-white rounded-xl max-w-md w-full p-5 space-y-4 shadow-lg">
            <h3 className="font-bold text-slate-900">
              Xếp tiết: {formatWeekday(editingSlot.weekday)} - Tiết{" "}
              {periodMap[editingSlot.periodId]?.index_in_session}
            </h3>

            <div className="space-y-3 text-sm">
              <div>
                <label className="block font-medium mb-1">Môn học</label>
                <select
                  value={formSubjectId}
                  onChange={(e) => {
                    const sId = Number(e.target.value);
                    setFormSubjectId(sId);
                    const assign = assignments.find((a) => a.class_id === targetId && a.subject_id === sId);
                    if (assign) setFormTeacherId(assign.teacher_id);
                  }}
                  className="w-full border border-slate-300 rounded-lg px-3 py-2"
                >
                  {subjects.map((s) => (
                    <option key={s.id} value={s.id}>{s.name}</option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block font-medium mb-1">Giáo viên</label>
                <select
                  value={formTeacherId}
                  onChange={(e) => setFormTeacherId(Number(e.target.value))}
                  className="w-full border border-slate-300 rounded-lg px-3 py-2"
                >
                  {teachers.map((t) => {
                    const busy = entries.find(
                      (e) =>
                        e.teacher_id === t.id &&
                        e.weekday === editingSlot.weekday &&
                        e.period_id === editingSlot.periodId &&
                        e.id !== editingSlot.entry?.id,
                    );
                    const clsName = busy ? classes.find((c) => c.id === busy.class_id)?.name : undefined;
                    return (
                      <option key={t.id} value={t.id}>
                        {t.code} - {t.full_name} {busy ? `[Đang dạy ${clsName ?? ""}]` : "[Rảnh]"}
                      </option>
                    );
                  })}
                </select>
              </div>

              {settings?.enable_rooms && (
                <div>
                  <label className="block font-medium mb-1">Phòng học (tuỳ chọn)</label>
                  <select
                    value={formRoomId ?? ""}
                    onChange={(e) => setFormRoomId(e.target.value ? Number(e.target.value) : null)}
                    className="w-full border border-slate-300 rounded-lg px-3 py-2"
                  >
                    <option value="">-- Không gán phòng --</option>
                    {rooms.map((r) => (
                      <option key={r.id} value={r.id}>{r.name}</option>
                    ))}
                  </select>
                </div>
              )}

              {clientConflictPreview.hardErrors.length > 0 && (
                <div className="p-2.5 rounded bg-red-50 border border-red-200 text-red-700 text-xs space-y-1">
                  <div className="font-semibold">Lỗi cứng (chặn lưu):</div>
                  {clientConflictPreview.hardErrors.map((e, i) => (
                    <div key={i}>• {e.message}</div>
                  ))}
                </div>
              )}

              {clientConflictPreview.softWarnings.length > 0 && (
                <div className="p-2.5 rounded bg-amber-50 border border-amber-200 text-amber-800 text-xs space-y-1">
                  <div className="font-semibold">Cảnh báo mềm (vẫn cho lưu):</div>
                  {clientConflictPreview.softWarnings.map((w, i) => (
                    <div key={i}>• {w.message}</div>
                  ))}
                </div>
              )}
            </div>

            <div className="flex flex-wrap justify-between gap-2 pt-2">
              <div className="flex gap-2">
                {editingSlot.entry && (
                  <>
                    <button
                      onClick={() => toggleLock.mutate(editingSlot.entry!)}
                      className="flex items-center gap-1 px-3 py-1.5 rounded border border-slate-300 text-xs cursor-pointer"
                    >
                      {editingSlot.entry.is_locked ? <Unlock className="w-3.5 h-3.5" /> : <Lock className="w-3.5 h-3.5" />}
                      {editingSlot.entry.is_locked ? "Mở khoá" : "Khoá ô"}
                    </button>
                    <button
                      onClick={() => deleteEntry.mutate(editingSlot.entry!.id)}
                      className="px-3 py-1.5 rounded border border-red-200 text-red-600 text-xs cursor-pointer"
                    >
                      Xoá tiết
                    </button>
                  </>
                )}
              </div>

              <div className="flex gap-2">
                <button
                  onClick={() => setEditingSlot(null)}
                  className="px-3 py-1.5 rounded border border-slate-300 text-sm cursor-pointer"
                >
                  Đóng
                </button>
                <button
                  disabled={clientConflictPreview.hardErrors.length > 0 || saveManualEntry.isPending}
                  onClick={() => saveManualEntry.mutate()}
                  className="px-4 py-1.5 rounded bg-blue-600 text-white text-sm font-medium disabled:opacity-50 cursor-pointer"
                >
                  Lưu tiết
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
