import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../../api/client";
import { useAuth } from "../../hooks/useAuth";
import type {
  Period,
  Room,
  ScheduleSession,
  SchoolClass,
  SchoolWeek,
  Subject,
  SystemSettings,
  TeacherStats,
  TimetableEntry,
  Unavailability,
} from "../../types";
import { formatWeekday } from "../../utils/dateUtils";

export function TeacherSchedulePage() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const [selectedWeekId, setSelectedWeekId] = useState<number>(0);
  const [sessionFilter, setSessionFilter] = useState<"all" | "1" | "2">("all");
  const [unavailWeekday, setUnavailWeekday] = useState<number>(2);
  const [unavailPeriodId, setUnavailPeriodId] = useState<string>("");
  const [unavailWeekId, setUnavailWeekId] = useState<number>(0); // 0 = mọi tuần
  const [unavailReason, setUnavailReason] = useState<string>("");

  const { data: weeks = [] } = useQuery({ queryKey: ["weeks"], queryFn: () => apiFetch<SchoolWeek[]>("/school-weeks") });
  const { data: classes = [] } = useQuery({ queryKey: ["classes"], queryFn: () => apiFetch<SchoolClass[]>("/classes") });
  const { data: subjects = [] } = useQuery({ queryKey: ["subjects"], queryFn: () => apiFetch<Subject[]>("/subjects") });
  const { data: sessions = [] } = useQuery({ queryKey: ["sessions"], queryFn: () => apiFetch<ScheduleSession[]>("/sessions") });
  const { data: periods = [] } = useQuery({ queryKey: ["periods"], queryFn: () => apiFetch<Period[]>("/periods") });
  const { data: rooms = [] } = useQuery({ queryKey: ["rooms"], queryFn: () => apiFetch<Room[]>("/rooms") });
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
    },
  });

  const classMap = useMemo(() => Object.fromEntries(classes.map((c) => [c.id, c])), [classes]);
  const subjectMap = useMemo(() => Object.fromEntries(subjects.map((s) => [s.id, s])), [subjects]);
  const roomMap = useMemo(() => Object.fromEntries(rooms.map((r) => [r.id, r])), [rooms]);
  const sessionMap = useMemo(() => Object.fromEntries(sessions.map((s) => [s.id, s])), [sessions]);
  const periodMap = useMemo(() => Object.fromEntries(periods.map((p) => [p.id, p])), [periods]);

  const weekdays = settings?.active_weekdays ?? [2, 3, 4, 5, 6, 7];

  const visibleSessions = sessions.filter((s) => {
    if (sessionFilter === "all") return true;
    return String(s.order_index) === sessionFilter;
  });

  const lookup = useMemo(() => {
    const m = new Map<string, TimetableEntry>();
    for (const e of entries) {
      m.set(`${e.weekday}-${e.period_id}`, e);
    }
    return m;
  }, [entries]);

  const prevLookup = useMemo(() => {
    const m = new Map<string, TimetableEntry>();
    for (const e of prevEntries) {
      m.set(`${e.weekday}-${e.period_id}`, e);
    }
    return m;
  }, [prevEntries]);

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-bold text-slate-900">Lịch dạy & Thống kê của tôi</h1>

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
                    Tiết {period.index_in_session}
                    <div className="text-xs text-slate-400">
                      {period.start_time?.slice(0, 5)} - {period.end_time?.slice(0, 5)}
                    </div>
                  </td>
                  {weekdays.map((wd) => {
                    const e = lookup.get(`${wd}-${period.id}`);
                    const prevE = prevWeekId > 0 ? prevLookup.get(`${wd}-${period.id}`) : undefined;
                    const isChanged =
                      Boolean(e) &&
                      prevWeekId > 0 &&
                      (!prevE || prevE.class_id !== e!.class_id || prevE.subject_id !== e!.subject_id);
                    return (
                      <td
                        key={wd}
                        className={`p-2 border-l border-slate-200 ${isChanged ? "bg-amber-50/70 ring-1 ring-inset ring-amber-300" : ""}`}
                      >
                        {e ? (
                          <div>
                            <div className="flex items-center gap-1 flex-wrap">
                              <span className="font-semibold text-slate-900">{subjectMap[e.subject_id]?.name}</span>
                              {isChanged && (
                                <span className="px-1 py-0.2 rounded bg-amber-500 text-white text-[10px] font-semibold">
                                  Mới / Đổi
                                </span>
                              )}
                            </div>
                            <div className="text-xs text-slate-600">Lớp {classMap[e.class_id]?.name}</div>
                            {e.room_id && <div className="text-xs text-blue-600">{roomMap[e.room_id]?.name}</div>}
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
                    <span className="text-xs px-2 py-0.5 rounded bg-slate-100">{u.status}</span>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
