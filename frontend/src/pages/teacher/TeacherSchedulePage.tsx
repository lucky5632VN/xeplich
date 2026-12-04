import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, apiFetch } from "../../api/client";
import { useAuth } from "../../hooks/useAuth";
import type {
  AfternoonRequest,
  Assignment,
  Period,
  ScheduleSession,
  SchoolClass,
  SchoolEvent,
  SchoolWeek,
  Subject,
  SystemSettings,
  Teacher,
  TeacherStats,
  TimetableEntry,
  Unavailability,
} from "../../types";
import { formatWeekday } from "../../utils/dateUtils";

const KIND_BADGE: Record<string, { label: string; cls: string }> = {
  makeup: { label: "Bù CT", cls: "bg-sky-100 text-sky-800" },
  extra: { label: "Hỗ trợ CĐ", cls: "bg-violet-100 text-violet-800" },
  review: { label: "Ôn thi TN", cls: "bg-amber-100 text-amber-800" },
  normal: { label: "Thường", cls: "bg-emerald-100 text-emerald-800" },
};

interface TeacherSwapOptionsResponse {
  entry_id: number;
  class_id: number;
  move_options: Array<{ weekday: number; period_id: number; period_index: number; warnings_count: number }>;
  swap_options: Array<{
    other_entry_id: number;
    weekday: number;
    period_id: number;
    period_index: number;
    other_teacher_id: number;
    other_teacher_name: string;
    other_subject_id: number;
    other_subject_name: string;
  }>;
}

function formatIcsDateTime(startDateIso: string, weekday: number, timeStr: string | null | undefined, fallback: string): string {
  const [y, m, d] = startDateIso.split("-").map(Number);
  const dt = new Date(y, m - 1, d + (weekday - 2));
  const yyyy = dt.getFullYear();
  const mm = String(dt.getMonth() + 1).padStart(2, "0");
  const dd = String(dt.getDate()).padStart(2, "0");
  const cleanTime = (timeStr || fallback).slice(0, 5).replace(":", "");
  return `${yyyy}${mm}${dd}T${cleanTime}00`;
}

export function TeacherSchedulePage() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const [selectedWeekId, setSelectedWeekId] = useState<number>(0);
  const [sessionFilter, setSessionFilter] = useState<"all" | "1" | "2">("2");
  const [unavailWeekday, setUnavailWeekday] = useState<number>(2);
  const [unavailPeriodId, setUnavailPeriodId] = useState<string>("");
  const [unavailWeekId, setUnavailWeekId] = useState<number>(0); // 0 = mọi tuần
  const [unavailReason, setUnavailReason] = useState<string>("");
  const [msg, setMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);
  const [showPwdModal, setShowPwdModal] = useState(false);
  const [curPwd, setCurPwd] = useState("");
  const [newPwd, setNewPwd] = useState("");
  const [swapTargetEntry, setSwapTargetEntry] = useState<TimetableEntry | null>(null);

  const { data: weeks = [] } = useQuery({ queryKey: ["weeks"], queryFn: () => apiFetch<SchoolWeek[]>("/school-weeks") });
  const { data: classes = [] } = useQuery({ queryKey: ["classes"], queryFn: () => apiFetch<SchoolClass[]>("/classes") });
  const { data: subjects = [] } = useQuery({ queryKey: ["subjects"], queryFn: () => apiFetch<Subject[]>("/subjects") });
  const { data: sessions = [] } = useQuery({ queryKey: ["sessions"], queryFn: () => apiFetch<ScheduleSession[]>("/sessions") });
  const { data: periods = [] } = useQuery({ queryKey: ["periods"], queryFn: () => apiFetch<Period[]>("/periods") });
  const { data: settings } = useQuery({ queryKey: ["settings"], queryFn: () => apiFetch<SystemSettings>("/settings") });

  const weekId = selectedWeekId || weeks[0]?.id || 0;
  const activeWeekIdx = weeks.findIndex((w) => w.id === weekId);
  const prevWeek = activeWeekIdx > 0 ? weeks[activeWeekIdx - 1] : activeWeekIdx === 0 && weeks.length > 1 ? weeks[1] : undefined;
  const prevWeekId =
    prevWeek && weeks[activeWeekIdx] && prevWeek.week_number < weeks[activeWeekIdx].week_number
      ? prevWeek.id
      : 0;

  const { data: entries = [] } = useQuery({
    queryKey: ["my-timetable", weekId],
    queryFn: () => apiFetch<TimetableEntry[]>(`/school-weeks/${weekId}/timetable`),
    enabled: weekId > 0,
  });

  const { data: prevEntries = [] } = useQuery({
    queryKey: ["my-timetable", prevWeekId],
    queryFn: () => apiFetch<TimetableEntry[]>(`/school-weeks/${prevWeekId}/timetable`),
    enabled: prevWeekId > 0,
  });

  const { data: stats } = useQuery({
    queryKey: ["my-stats"],
    queryFn: () => apiFetch<TeacherStats>("/stats/teachers/me"),
    enabled: user?.teacher_id != null,
  });

  const { data: unavailList = [] } = useQuery({
    queryKey: ["my-unavail", user?.teacher_id],
    queryFn: () => apiFetch<Unavailability[]>(`/teachers/${user!.teacher_id}/unavailability`),
    enabled: user?.teacher_id != null,
  });

  const { data: myProfile } = useQuery({
    queryKey: ["my-teacher-profile", user?.teacher_id],
    queryFn: () => apiFetch<Teacher>(`/teachers/${user!.teacher_id}`),
    enabled: user?.teacher_id != null,
  });

  const { data: myAssignments = [] } = useQuery({
    queryKey: ["my-assignments", user?.teacher_id],
    queryFn: () => apiFetch<Assignment[]>(`/assignments?teacher_id=${user!.teacher_id}`),
    enabled: user?.teacher_id != null,
  });

  const { data: schoolEvents = [] } = useQuery({
    queryKey: ["school-events", weekId],
    queryFn: () => apiFetch<SchoolEvent[]>(`/school-events?school_week_id=${weekId}`),
    enabled: weekId > 0,
  });

  const { data: afternoonRequests = [] } = useQuery({
    queryKey: ["afternoon-requests", weekId],
    queryFn: () => apiFetch<AfternoonRequest[]>(`/school-weeks/${weekId}/afternoon-requests`),
    enabled: weekId > 0,
  });

  const { data: swapOptions, isFetching: loadingSwapOptions } = useQuery({
    queryKey: ["teacher-swap-options", weekId, swapTargetEntry?.id],
    queryFn: () =>
      apiFetch<TeacherSwapOptionsResponse>(
        `/school-weeks/${weekId}/teacher-swap-options?entry_id=${swapTargetEntry!.id}`,
      ),
    enabled: weekId > 0 && swapTargetEntry !== null,
  });

  const addUnavail = useMutation({
    mutationFn: () => {
      const isSession = unavailPeriodId.startsWith("session:");
      const sessionId = isSession ? Number(unavailPeriodId.replace("session:", "")) : null;
      const periodId = !isSession && unavailPeriodId ? Number(unavailPeriodId) : null;
      return apiFetch(`/teachers/${user!.teacher_id}/unavailability`, {
        method: "POST",
        body: JSON.stringify({
          weekday: unavailWeekday,
          period_id: periodId,
          session_id: sessionId,
          school_week_id: unavailWeekId > 0 ? unavailWeekId : null,
          reason: unavailReason || null,
        }),
      });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["my-unavail", user?.teacher_id] });
      setUnavailReason("");
      setMsg({ type: "ok", text: "Đã gửi khai báo lịch bận." });
    },
    onError: (e: unknown) => setMsg({ type: "err", text: e instanceof ApiError ? e.message : "Không gửi được lịch bận." }),
  });

  const deleteUnavailMut = useMutation({
    mutationFn: (unavailId: number) =>
      apiFetch(`/teachers/${user!.teacher_id}/unavailability/${unavailId}`, { method: "DELETE" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["my-unavail", user?.teacher_id] });
      setMsg({ type: "ok", text: "Đã xoá lịch bận." });
    },
  });

  const updatePrefsMut = useMutation({
    mutationFn: (prefs: { avoid_first_period: boolean; avoid_morning_last_and_afternoon_first: boolean }) =>
      apiFetch<Teacher>("/teachers/me/preferences", {
        method: "PATCH",
        body: JSON.stringify(prefs),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["my-teacher-profile", user?.teacher_id] });
      setMsg({ type: "ok", text: "Đã cập nhật nguyện vọng xếp lịch." });
    },
    onError: (e: unknown) => setMsg({ type: "err", text: e instanceof ApiError ? e.message : "Không cập nhật được nguyện vọng." }),
  });

  const changePwdMut = useMutation({
    mutationFn: () =>
      apiFetch<{ message: string }>("/auth/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: curPwd, new_password: newPwd }),
      }),
    onSuccess: (res) => {
      setShowPwdModal(false);
      setCurPwd("");
      setNewPwd("");
      setMsg({ type: "ok", text: res.message || "Đã đổi mật khẩu thành công." });
    },
    onError: (e: unknown) => setMsg({ type: "err", text: e instanceof ApiError ? e.message : "Không đổi được mật khẩu." }),
  });

  const classMap = useMemo(() => Object.fromEntries(classes.map((c) => [c.id, c])), [classes]);
  const subjectMap = useMemo(() => Object.fromEntries(subjects.map((s) => [s.id, s])), [subjects]);
  const sessionMap = useMemo(() => Object.fromEntries(sessions.map((s) => [s.id, s])), [sessions]);
  const periodMap = useMemo(() => Object.fromEntries(periods.map((p) => [p.id, p])), [periods]);

  const weekdays = settings?.active_weekdays ?? [2, 3, 4, 5, 6, 7];

  const visibleSessions = sessions.filter((s) => {
    if (sessionFilter === "all") return true;
    return String(s.order_index) === sessionFilter;
  });

  const lookup = useMemo(() => {
    const m = new Map<string, TimetableEntry[]>();
    for (const e of entries) {
      const k = `${e.weekday}-${e.period_id}`;
      const list = m.get(k) ?? [];
      list.push(e);
      m.set(k, list);
    }
    return m;
  }, [entries]);

  const schoolEventMap = useMemo(() => {
    const m = new Map<string, SchoolEvent>();
    for (const ev of schoolEvents) {
      if (ev.scope === "school") m.set(`${ev.weekday}-${ev.period_id}`, ev);
    }
    return m;
  }, [schoolEvents]);

  const reqKindLookup = useMemo(() => {
    const m = new Map<string, AfternoonRequest>();
    for (const r of afternoonRequests) {
      m.set(`${r.class_id}-${r.subject_id}`, r);
    }
    return m;
  }, [afternoonRequests]);

  const myProgressRows = useMemo(() => {
    const myPairs = new Set(myAssignments.map((a) => `${a.class_id}-${a.subject_id}`));
    const reqByPair = new Map<string, { class_id: number; subject_id: number; reqPeriods: number; kind: string }>();
    for (const r of afternoonRequests) {
      const k = `${r.class_id}-${r.subject_id}`;
      if (!myPairs.has(k)) continue;
      const cur = reqByPair.get(k) ?? { class_id: r.class_id, subject_id: r.subject_id, reqPeriods: 0, kind: r.kind };
      cur.reqPeriods += r.periods;
      reqByPair.set(k, cur);
    }
    const placedByPair = new Map<string, number>();
    for (const e of entries) {
      const p = periodMap[e.period_id];
      const s = p ? sessionMap[p.session_id] : null;
      if (s?.order_index !== 2) continue;
      const k = `${e.class_id}-${e.subject_id}`;
      placedByPair.set(k, (placedByPair.get(k) ?? 0) + (p?.block_size ?? 2));
      if (!reqByPair.has(k)) {
        reqByPair.set(k, { class_id: e.class_id, subject_id: e.subject_id, reqPeriods: 0, kind: "normal" });
      }
    }
    return Array.from(reqByPair.values())
      .map((item) => ({
        ...item,
        placedPeriods: placedByPair.get(`${item.class_id}-${item.subject_id}`) ?? 0,
      }))
      .sort((a, b) => (classMap[a.class_id]?.name ?? "").localeCompare(classMap[b.class_id]?.name ?? "", "vi"));
  }, [myAssignments, afternoonRequests, entries, periodMap, sessionMap, classMap]);

  const prevLookup = useMemo(() => {
    const m = new Map<string, TimetableEntry>();
    for (const e of prevEntries) {
      m.set(`${e.weekday}-${e.period_id}`, e);
    }
    return m;
  }, [prevEntries]);

  const activeWeek = weeks.find((w) => w.id === weekId);

  const handleExportIcs = () => {
    if (!activeWeek || entries.length === 0) {
      setMsg({ type: "err", text: "Chưa có tiết dạy trong tuần này để xuất lịch." });
      return;
    }
    const lines: string[] = [
      "BEGIN:VCALENDAR",
      "VERSION:2.0",
      "PRODID:-//XepLich//TeacherSchedule//VI",
      "CALSCALE:GREGORIAN",
    ];
    for (const e of entries) {
      const p = periodMap[e.period_id];
      const dtStart = formatIcsDateTime(activeWeek.start_date, e.weekday, p?.start_time, "14:00");
      const dtEnd = formatIcsDateTime(activeWeek.start_date, e.weekday, p?.end_time, "15:30");
      const subj = subjectMap[e.subject_id]?.name ?? `Môn #${e.subject_id}`;
      const cls = classMap[e.class_id]?.name ?? `Lớp #${e.class_id}`;
      lines.push(
        "BEGIN:VEVENT",
        `UID:tkb-w${activeWeek.id}-e${e.id}@xeplich`,
        `DTSTART;TZID=Asia/Ho_Chi_Minh:${dtStart}`,
        `DTEND;TZID=Asia/Ho_Chi_Minh:${dtEnd}`,
        `SUMMARY:${subj} - Lớp ${cls}`,
        `DESCRIPTION:Tuần ${activeWeek.week_number}/${activeWeek.year}${e.note ? ` · ${e.note}` : ""}`,
        "BEGIN:VALARM",
        "TRIGGER:-PT15M",
        "ACTION:DISPLAY",
        `DESCRIPTION:Sắp đến giờ dạy ${subj} lớp ${cls}`,
        "END:VALARM",
        "END:VEVENT",
      );
    }
    lines.push("END:VCALENDAR");
    const blob = new Blob([lines.join("\r\n")], { type: "text/calendar;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `TKB_Tuan_${activeWeek.week_number}_${myProfile?.code ?? "GV"}.ics`;
    a.click();
    URL.revokeObjectURL(url);
    setMsg({ type: "ok", text: "Đã tải file lịch (.ics). Mở file để thêm vào Google/Apple Calendar!" });
  };

  const handleCopySwapMessage = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setMsg({ type: "ok", text: "Đã sao chép tin nhắn mẫu vào bộ nhớ tạm!" });
    } catch {
      setMsg({ type: "err", text: "Trình duyệt chưa cấp quyền sao chép." });
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Lịch dạy &amp; Thống kê của tôi</h1>
          {myProfile && (
            <div className="text-xs text-slate-500 mt-0.5">
              GV: <b className="text-slate-800">{myProfile.full_name}</b> ({myProfile.code}) · Định mức tuần:{" "}
              <b className="text-blue-700">
                {Math.max(0, myProfile.max_periods_per_week - (myProfile.reduction_periods ?? 0))} tiết
              </b>
              {(myProfile.reduction_periods ?? 0) > 0 && (
                <span>
                  {" "}
                  (gốc {myProfile.max_periods_per_week}, giảm {myProfile.reduction_periods}
                  {myProfile.concurrent_role ? ` · ${myProfile.concurrent_role}` : ""})
                </span>
              )}
            </div>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2 print:hidden">
          <button
            type="button"
            onClick={handleExportIcs}
            className="px-3 py-1.5 rounded-lg border border-blue-200 bg-blue-50 hover:bg-blue-100 text-xs font-medium text-blue-700 cursor-pointer"
          >
            Tải lịch (.ics)
          </button>
          <button
            type="button"
            onClick={() => window.print()}
            className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 cursor-pointer"
          >
            In / Lưu PDF
          </button>
          <button
            type="button"
            onClick={() => setShowPwdModal(true)}
            className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 cursor-pointer"
          >
            Đổi mật khẩu
          </button>
        </div>
      </div>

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

      {stats && (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="bg-white p-4 rounded-xl border border-slate-200">
            <div className="text-sm text-slate-500">Số buổi đã dạy (đến hôm nay)</div>
            <div className="text-2xl font-bold text-blue-600 mt-1">{stats.taught_sessions_to_date} buổi</div>
          </div>
          <div className="bg-white p-4 rounded-xl border border-slate-200">
            <div className="text-sm text-slate-500">Số tiết đã dạy (đến hôm nay)</div>
            <div className="text-2xl font-bold text-emerald-600 mt-1">{stats.taught_periods_to_date} tiết</div>
          </div>
          <div className="bg-white p-4 rounded-xl border border-slate-200">
            <div className="text-sm text-slate-500">Số tiết còn lại tuần này</div>
            <div className="text-2xl font-bold text-amber-600 mt-1">{stats.remaining_periods_current_week} tiết</div>
          </div>
        </div>
      )}

      <div className="bg-white p-4 rounded-xl border border-slate-200 flex flex-wrap gap-3">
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
          value={sessionFilter}
          onChange={(e) => setSessionFilter(e.target.value as typeof sessionFilter)}
          className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
        >
          <option value="all">Cả ngày (Sáng + Chiều)</option>
          <option value="1">Chỉ buổi Sáng</option>
          <option value="2">Chỉ buổi Chiều</option>
        </select>
      </div>

      {/* Lưới tuần trên desktop */}
      <div className="hidden md:block bg-white rounded-xl border border-slate-200 overflow-x-auto">
        <table className="w-full text-sm border-collapse">
          <thead>
            <tr className="bg-slate-100 border-b border-slate-200">
              <th className="p-2.5 text-left">Buổi</th>
              <th className="p-2.5 text-left">Tiết</th>
              {weekdays.map((wd) => (
                <th key={wd} className="p-2.5 text-center border-l border-slate-200">
                  {formatWeekday(wd)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visibleSessions.map((sess) => {
              const sessPeriods = periods.filter((p) => p.session_id === sess.id);
              return sessPeriods.map((period, idx) => (
                <tr key={period.id} className="border-b border-slate-200">
                  {idx === 0 && (
                    <td rowSpan={sessPeriods.length} className="p-2.5 font-semibold text-blue-700 text-center border-r border-slate-200">
                      {sess.name}
                    </td>
                  )}
                  <td className="p-2.5">
                    {sess.order_index === 2
                      ? period.index_in_session === 1
                        ? "Tiết 1,2"
                        : period.index_in_session === 2
                          ? "Tiết 3,4"
                          : `Tiết ${period.index_in_session}`
                      : `Tiết ${period.index_in_session}`}
                    <div className="text-xs text-slate-400">
                      {period.start_time?.slice(0, 5)} - {period.end_time?.slice(0, 5)}
                    </div>
                  </td>
                  {weekdays.map((wd) => {
                    const cellEntries = lookup.get(`${wd}-${period.id}`) ?? [];
                    const ev = schoolEventMap.get(`${wd}-${period.id}`);
                    if (ev && cellEntries.length === 0) {
                      const hasTitle = Boolean(ev.title?.trim());
                      return (
                        <td
                          key={wd}
                          className={`p-2 border-l border-slate-200 text-center text-xs ${
                            hasTitle ? "bg-amber-50 text-amber-800 font-medium" : "bg-white"
                          }`}
                        >
                          {hasTitle ? ev.title : ""}
                        </td>
                      );
                    }
                    const e = cellEntries[0];
                    const prevE = prevWeekId > 0 ? prevLookup.get(`${wd}-${period.id}`) : undefined;
                    const isChanged =
                      Boolean(e) &&
                      prevWeekId > 0 &&
                      (!prevE || prevE.class_id !== e!.class_id || prevE.subject_id !== e!.subject_id);
                    const reqInfo = e ? reqKindLookup.get(`${e.class_id}-${e.subject_id}`) : undefined;
                    const badge = reqInfo ? KIND_BADGE[reqInfo.kind] : undefined;
                    return (
                      <td
                        key={wd}
                        className={`p-2 border-l border-slate-200 ${isChanged ? "bg-amber-50/70 ring-1 ring-inset ring-amber-300" : ""}`}
                      >
                        {cellEntries.length > 0 ? (
                          <button
                            type="button"
                            onClick={() => setSwapTargetEntry(e)}
                            title="Bấm để xem gợi ý đổi tiết / dời tiết"
                            className="w-full text-left space-y-0.5 rounded p-0.5 hover:bg-blue-50/80 transition cursor-pointer"
                          >
                            <div className="flex items-center gap-1 flex-wrap">
                              <span className="font-semibold text-slate-900">{subjectMap[e.subject_id]?.name}</span>
                              {badge && (
                                <span className={`px-1 py-0.2 rounded text-[10px] font-semibold ${badge.cls}`}>
                                  {badge.label}
                                </span>
                              )}
                              {cellEntries.length > 1 && (
                                <span className="px-1 py-0.2 rounded bg-violet-100 text-violet-800 text-[10px] font-semibold">
                                  Ghép {cellEntries.length} lớp
                                </span>
                              )}
                              {isChanged && (
                                <span className="px-1 py-0.2 rounded bg-amber-500 text-white text-[10px] font-semibold">
                                  Mới / Đổi
                                </span>
                              )}
                            </div>
                            <div className="text-xs text-slate-600">
                              Lớp {cellEntries.map((ce) => classMap[ce.class_id]?.name).filter(Boolean).join(", ")}
                            </div>
                          </button>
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

      {/* Danh sách trên điện thoại */}
      <div className="md:hidden space-y-3">
        {weekdays.map((wd) => {
          const dayEntries = entries.filter((e) => {
            if (e.weekday !== wd) return false;
            const p = periodMap[e.period_id];
            if (!p) return false;
            const s = sessionMap[p.session_id];
            if (sessionFilter !== "all" && String(s?.order_index) !== sessionFilter) return false;
            return true;
          });
          if (dayEntries.length === 0) return null;
          return (
            <div key={wd} className="bg-white p-4 rounded-xl border border-slate-200 space-y-2">
              <div className="font-bold text-slate-900">{formatWeekday(wd)}</div>
              {dayEntries.map((e) => {
                const p = periodMap[e.period_id];
                const s = p ? sessionMap[p.session_id] : null;
                return (
                  <div key={e.id} className="p-2.5 rounded-lg bg-slate-50 border border-slate-100 text-sm">
                    <div className="font-medium">
                      {s?.name} - Tiết {p?.index_in_session} ({p?.start_time?.slice(0, 5)} - {p?.end_time?.slice(0, 5)})
                    </div>
                    <div className="text-slate-700">
                      {subjectMap[e.subject_id]?.name} • Lớp {classMap[e.class_id]?.name}
                    </div>
                  </div>
                );
              })}
            </div>
          );
        })}
      </div>

      {/* Khai báo lịch bận */}
      {user?.teacher_id && (
        <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-4">
          <h2 className="font-semibold text-slate-900">Khai báo lịch bận</h2>
          <div className="grid grid-cols-1 md:grid-cols-5 gap-3">
            <select
              value={unavailWeekId}
              onChange={(e) => setUnavailWeekId(Number(e.target.value))}
              className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
            >
              <option value={0}>Mọi tuần (cố định)</option>
              {weeks.map((w) => (
                <option key={w.id} value={w.id}>
                  Chỉ Tuần {w.week_number}/{w.year}
                </option>
              ))}
            </select>
            <select
              value={unavailWeekday}
              onChange={(e) => setUnavailWeekday(Number(e.target.value))}
              className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
            >
              {weekdays.map((wd) => (
                <option key={wd} value={wd}>{formatWeekday(wd)}</option>
              ))}
            </select>
            <select
              value={unavailPeriodId}
              onChange={(e) => setUnavailPeriodId(e.target.value)}
              className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
            >
              <option value="">Cả ngày</option>
              {sessions.map((s) => (
                <option key={`s-${s.id}`} value={`session:${s.id}`}>
                  Cả buổi {s.name}
                </option>
              ))}
              {periods.map((p) => (
                <option key={p.id} value={p.id}>
                  {sessionMap[p.session_id]?.name} - Tiết {p.index_in_session}
                </option>
              ))}
            </select>
            <input
              placeholder="Lý do (VD: Họp tổ, công tác...)"
              value={unavailReason}
              onChange={(e) => setUnavailReason(e.target.value)}
              className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
            />
            <button
              onClick={() => addUnavail.mutate()}
              className="bg-blue-600 text-white rounded-lg px-4 py-2 text-sm font-medium cursor-pointer"
            >
              Gửi lịch bận
            </button>
          </div>

          {unavailList.length > 0 && (
            <ul className="space-y-1 text-sm">
              {unavailList.map((u) => {
                const wObj = u.school_week_id ? weeks.find((w) => w.id === u.school_week_id) : null;
                const scopeText = u.period_id
                  ? `Tiết ${periodMap[u.period_id]?.index_in_session}`
                  : u.session_id
                    ? `Cả buổi ${sessionMap[u.session_id]?.name ?? ""}`
                    : "Cả ngày";
                return (
                  <li key={u.id} className="flex items-center justify-between py-1 border-b border-slate-100">
                    <span>
                      <span className="font-medium text-blue-700 mr-1.5">
                        [{wObj ? `Tuần ${wObj.week_number}` : "Mọi tuần"}]
                      </span>
                      {formatWeekday(u.weekday)} — {scopeText} ({u.reason || "Không có lý do"})
                    </span>
                    <span className="flex items-center gap-2">
                      <span className="text-xs px-2 py-0.5 rounded bg-slate-100">{u.status}</span>
                      <button
                        type="button"
                        onClick={() => deleteUnavailMut.mutate(u.id)}
                        className="text-xs text-red-600 hover:underline cursor-pointer"
                      >
                        Xoá
                      </button>
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}

      {/* Tiến độ dạy chiều theo Lớp & Nguyện vọng cá nhân */}
      {user?.teacher_id && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-3">
            <h2 className="font-semibold text-slate-900">Tiến độ dạy chiều theo Lớp (Tuần đang xem)</h2>
            {myProgressRows.length === 0 ? (
              <div className="text-sm text-slate-400">Chưa có yêu cầu / tiết dạy chiều nào trong tuần này.</div>
            ) : (
              <div className="max-h-56 overflow-y-auto border border-slate-200 rounded-lg">
                <table className="w-full text-xs text-left border-collapse">
                  <thead className="bg-slate-50 text-slate-700">
                    <tr>
                      <th className="px-3 py-2 border-b border-slate-200">Lớp</th>
                      <th className="px-3 py-2 border-b border-slate-200">Môn</th>
                      <th className="px-3 py-2 border-b border-slate-200 text-right">Đã xếp / Yêu cầu</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {myProgressRows.map((row) => (
                      <tr key={`${row.class_id}-${row.subject_id}`}>
                        <td className="px-3 py-2 font-semibold">{classMap[row.class_id]?.name}</td>
                        <td className="px-3 py-2">{subjectMap[row.subject_id]?.name}</td>
                        <td className="px-3 py-2 text-right font-medium">
                          <span className={row.placedPeriods >= row.reqPeriods ? "text-emerald-700" : "text-amber-700"}>
                            {row.placedPeriods} / {row.reqPeriods} tiết
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {myProfile && (
            <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-3">
              <h2 className="font-semibold text-slate-900">Nguyện vọng xếp lịch cá nhân</h2>
              <p className="text-xs text-slate-500">
                Hệ thống sẽ ưu tiên sắp xếp theo nguyện vọng này khi chạy xếp lịch tự động.
              </p>
              <label className="flex items-center gap-2 text-sm cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean(myProfile.avoid_first_period)}
                  onChange={(e) =>
                    updatePrefsMut.mutate({
                      avoid_first_period: e.target.checked,
                      avoid_morning_last_and_afternoon_first: Boolean(myProfile.avoid_morning_last_and_afternoon_first),
                    })
                  }
                />
                <span>Hạn chế xếp Tiết 1 sáng (nhà xa)</span>
              </label>
              <label className="flex items-center gap-2 text-sm cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean(myProfile.avoid_morning_last_and_afternoon_first)}
                  onChange={(e) =>
                    updatePrefsMut.mutate({
                      avoid_first_period: Boolean(myProfile.avoid_first_period),
                      avoid_morning_last_and_afternoon_first: e.target.checked,
                    })
                  }
                />
                <span>Tránh xếp Tiết cuối sáng + Tiết 1,2 chiều cùng ngày</span>
              </label>
            </div>
          )}
        </div>
      )}

      {swapTargetEntry && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-lg w-full p-5 space-y-4 shadow-xl max-h-[85vh] overflow-y-auto">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3 className="font-bold text-slate-900">Gợi ý Đổi tiết / Dời tiết thông minh</h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Lớp <b>{classMap[swapTargetEntry.class_id]?.name}</b> · Môn{" "}
                  <b>{subjectMap[swapTargetEntry.subject_id]?.name}</b> · {formatWeekday(swapTargetEntry.weekday)} (Tiết{" "}
                  {periodMap[swapTargetEntry.period_id]?.index_in_session ?? swapTargetEntry.period_id})
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSwapTargetEntry(null)}
                className="text-slate-400 hover:text-slate-700 text-sm cursor-pointer"
              >
                ✕
              </button>
            </div>

            {loadingSwapOptions ? (
              <div className="text-sm text-slate-500 py-4 text-center">Đang tìm phương án hợp lệ...</div>
            ) : !swapOptions ? null : (
              <div className="space-y-4 text-sm">
                <div>
                  <div className="font-semibold text-emerald-700 mb-1.5">
                    1. Dời sang tiết trống của lớp ({swapOptions.move_options.length})
                  </div>
                  {swapOptions.move_options.length === 0 ? (
                    <div className="text-xs text-slate-500">Không có ô trống phù hợp trong tuần này.</div>
                  ) : (
                    <div className="space-y-1.5">
                      {swapOptions.move_options.slice(0, 5).map((opt) => {
                        const slotLabel =
                          opt.period_index === 1 ? "Tiết 1,2" : opt.period_index === 2 ? "Tiết 3,4" : `Tiết ${opt.period_index}`;
                        const msgText = `Chào thầy/cô quản lý TKB, em xin phép dời tiết ${subjectMap[swapTargetEntry.subject_id]?.name ?? ""} lớp ${classMap[swapTargetEntry.class_id]?.name ?? ""} từ ${formatWeekday(swapTargetEntry.weekday)} sang ${formatWeekday(opt.weekday)} (${slotLabel}) tuần ${activeWeek?.week_number ?? ""}.`;
                        return (
                          <div
                            key={`${opt.weekday}-${opt.period_id}`}
                            className="flex items-center justify-between gap-2 p-2 rounded-lg bg-emerald-50 border border-emerald-200"
                          >
                            <span className="text-xs text-emerald-900">
                              <b>{formatWeekday(opt.weekday)}</b> · {slotLabel} (Lớp trống, bạn rảnh)
                            </span>
                            <button
                              type="button"
                              onClick={() => void handleCopySwapMessage(msgText)}
                              className="px-2 py-1 rounded bg-white border border-emerald-300 text-xs font-medium text-emerald-800 hover:bg-emerald-100 cursor-pointer"
                            >
                              Copy tin nhắn
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                <div>
                  <div className="font-semibold text-blue-700 mb-1.5">
                    2. Đổi chéo với đồng nghiệp cùng lớp ({swapOptions.swap_options.length})
                  </div>
                  {swapOptions.swap_options.length === 0 ? (
                    <div className="text-xs text-slate-500">Chưa có đồng nghiệp cùng lớp nào rảnh chéo hai chiều.</div>
                  ) : (
                    <div className="space-y-1.5">
                      {swapOptions.swap_options.slice(0, 6).map((opt) => {
                        const slotLabel =
                          opt.period_index === 1 ? "Tiết 1,2" : opt.period_index === 2 ? "Tiết 3,4" : `Tiết ${opt.period_index}`;
                        const msgText = `Chào thầy/cô ${opt.other_teacher_name}, em xin phép đổi tiết lớp ${classMap[swapTargetEntry.class_id]?.name ?? ""} tuần ${activeWeek?.week_number ?? ""}: em dạy bù vào ${formatWeekday(opt.weekday)} (${slotLabel}), thầy/cô dạy thay em vào ${formatWeekday(swapTargetEntry.weekday)} nhé!`;
                        return (
                          <div
                            key={opt.other_entry_id}
                            className="flex items-center justify-between gap-2 p-2 rounded-lg bg-blue-50 border border-blue-200"
                          >
                            <div className="text-xs text-blue-950">
                              Đổi với <b>{opt.other_teacher_name}</b> ({opt.other_subject_name}) ·{" "}
                              <b>{formatWeekday(opt.weekday)}</b> ({slotLabel})
                            </div>
                            <button
                              type="button"
                              onClick={() => void handleCopySwapMessage(msgText)}
                              className="px-2 py-1 rounded bg-white border border-blue-300 text-xs font-medium text-blue-800 hover:bg-blue-100 cursor-pointer shrink-0"
                            >
                              Copy tin nhắn
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            )}

            <div className="flex justify-end pt-2 border-t border-slate-100">
              <button
                type="button"
                onClick={() => setSwapTargetEntry(null)}
                className="px-3 py-1.5 rounded-lg border text-sm cursor-pointer"
              >
                Đóng
              </button>
            </div>
          </div>
        </div>
      )}

      {showPwdModal && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-sm w-full p-5 space-y-4 shadow-xl">
            <h3 className="font-bold text-slate-900">Đổi mật khẩu đăng nhập</h3>
            <div className="space-y-3 text-sm">
              <div>
                <label className="block text-xs text-slate-600 mb-1">Mật khẩu hiện tại</label>
                <input
                  type="password"
                  value={curPwd}
                  onChange={(e) => setCurPwd(e.target.value)}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Mật khẩu mới (tối thiểu 4 ký tự)</label>
                <input
                  type="password"
                  value={newPwd}
                  onChange={(e) => setNewPwd(e.target.value)}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
              <button
                type="button"
                onClick={() => setShowPwdModal(false)}
                className="px-3 py-1.5 rounded-lg border text-sm cursor-pointer"
              >
                Huỷ
              </button>
              <button
                type="button"
                disabled={!curPwd || newPwd.length < 4 || changePwdMut.isPending}
                onClick={() => changePwdMut.mutate()}
                className="px-4 py-1.5 rounded-lg bg-blue-600 text-white text-sm font-medium disabled:opacity-50 cursor-pointer"
              >
                Lưu mật khẩu
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
