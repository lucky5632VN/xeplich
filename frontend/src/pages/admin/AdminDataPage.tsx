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
} from "../../types";

type TabKey = "teachers" | "subjects" | "classes" | "assignments" | "schedule" | "rooms" | "settings";

export function AdminDataPage() {
  const qc = useQueryClient();
  const [tab, setTab] = useState<TabKey>("teachers");
  const [msg, setMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const { data: teachers = [] } = useQuery({ queryKey: ["teachers"], queryFn: () => apiFetch<Teacher[]>("/teachers") });
  const { data: subjects = [] } = useQuery({ queryKey: ["subjects"], queryFn: () => apiFetch<Subject[]>("/subjects") });
  const { data: classes = [] } = useQuery({ queryKey: ["classes"], queryFn: () => apiFetch<SchoolClass[]>("/classes") });
  const { data: assignments = [] } = useQuery({ queryKey: ["assignments"], queryFn: () => apiFetch<Assignment[]>("/assignments") });
  const { data: sessions = [] } = useQuery({ queryKey: ["sessions"], queryFn: () => apiFetch<ScheduleSession[]>("/sessions") });
  const { data: periods = [] } = useQuery({ queryKey: ["periods"], queryFn: () => apiFetch<Period[]>("/periods") });
  const { data: weeks = [] } = useQuery({ queryKey: ["weeks"], queryFn: () => apiFetch<SchoolWeek[]>("/school-weeks") });
  const { data: rooms = [] } = useQuery({ queryKey: ["rooms"], queryFn: () => apiFetch<Room[]>("/rooms") });
  const { data: settings } = useQuery({ queryKey: ["settings"], queryFn: () => apiFetch<SystemSettings>("/settings") });

  const [tForm, setTForm] = useState({ code: "", full_name: "", max_periods_per_week: 20, max_periods_per_day: 5 });
  const [sForm, setSForm] = useState({ code: "", name: "", is_heavy: false });
  const [cForm, setCForm] = useState({ name: "", grade: "6" });
  const [aForm, setAForm] = useState({ class_id: 0, subject_id: 0, teacher_id: 0 });
  const [rForm, setRForm] = useState({ name: "", capacity: 40, room_type: "normal" });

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
    mutationFn: () => apiFetch("/classes", { method: "POST", body: JSON.stringify(cForm) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["classes"] });
      setCForm({ name: "", grade: "6" });
      notify("ok", "Đã thêm lớp học.");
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

  const tabs: { key: TabKey; label: string }[] = [
    { key: "teachers", label: `Giáo viên (${teachers.length})` },
    { key: "subjects", label: `Môn học (${subjects.length})` },
    { key: "classes", label: `Lớp học (${classes.length})` },
    { key: "assignments", label: `Phân công (${assignments.length})` },
    { key: "schedule", label: "Khung tiết & Tuần học" },
    { key: "rooms", label: `Phòng học (${rooms.length})` },
    { key: "settings", label: "Cấu hình" },
  ];

  const teacherMap = Object.fromEntries(teachers.map((t) => [t.id, t]));
  const subjectMap = Object.fromEntries(subjects.map((s) => [s.id, s]));
  const classMap = Object.fromEntries(classes.map((c) => [c.id, c]));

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
                {teachers.map((t) => (
                  <tr key={t.id} className="border-b border-slate-100">
                    <td className="p-3 font-medium">{t.code}</td>
                    <td className="p-3">{t.full_name}</td>
                    <td className="p-3">{t.max_periods_per_week} / {t.max_periods_per_day}</td>
                    <td className="p-3">
                      <span className={`px-2 py-0.5 rounded text-xs ${t.is_active ? "bg-emerald-100 text-emerald-700" : "bg-slate-200 text-slate-600"}`}>
                        {t.is_active ? "Đang dạy" : "Ngừng hoạt động"}
                      </span>
                    </td>
                    <td className="p-3 text-right space-x-2">
                      <button
                        onClick={() => toggleTeacher.mutate(t)}
                        className="px-2.5 py-1 rounded border border-slate-300 text-xs hover:bg-slate-50 cursor-pointer"
                      >
                        {t.is_active ? "Ngừng hoạt động" : "Kích hoạt lại"}
                      </button>
                      <button
                        onClick={() => deleteTeacher.mutate(t.id)}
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
          <div className="bg-white p-4 rounded-xl border border-slate-200 grid grid-cols-1 md:grid-cols-3 gap-3">
            <input placeholder="Tên lớp (VD: 6A1)" value={cForm.name} onChange={(e) => setCForm({ ...cForm, name: e.target.value })} className="border border-slate-300 rounded-lg px-3 py-2 text-sm" />
            <input placeholder="Khối (VD: 6)" value={cForm.grade} onChange={(e) => setCForm({ ...cForm, grade: e.target.value })} className="border border-slate-300 rounded-lg px-3 py-2 text-sm" />
            <button onClick={() => createClass.mutate()} className="bg-blue-600 text-white rounded-lg px-4 py-2 text-sm font-medium cursor-pointer">
              Thêm lớp học
            </button>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 border-b border-slate-200">
                <tr><th className="p-3">Tên lớp</th><th className="p-3">Khối</th><th className="p-3">GVCN</th></tr>
              </thead>
              <tbody>
                {classes.map((c) => (
                  <tr key={c.id} className="border-b border-slate-100">
                    <td className="p-3 font-medium">{c.name}</td>
                    <td className="p-3">{c.grade}</td>
                    <td className="p-3">{c.homeroom_teacher_id ? teacherMap[c.homeroom_teacher_id]?.full_name : "-"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "assignments" && (
        <div className="space-y-4">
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
              {teachers.map((t) => <option key={t.id} value={t.id}>{t.code} - {t.full_name}</option>)}
            </select>
            <button onClick={() => createAssignment.mutate()} className="bg-blue-600 text-white rounded-lg px-4 py-2 text-sm font-medium cursor-pointer">
              Lưu phân công
            </button>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 border-b border-slate-200">
                <tr><th className="p-3">Lớp</th><th className="p-3">Môn học</th><th className="p-3">Giáo viên</th></tr>
              </thead>
              <tbody>
                {assignments.map((a) => (
                  <tr key={a.id} className="border-b border-slate-100">
                    <td className="p-3">{classMap[a.class_id]?.name}</td>
                    <td className="p-3">{subjectMap[a.subject_id]?.name}</td>
                    <td className="p-3">{teacherMap[a.teacher_id]?.full_name}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "schedule" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="bg-white p-4 rounded-xl border border-slate-200">
            <h2 className="font-semibold mb-2">Khung buổi & tiết học</h2>
            {sessions.map((s) => (
              <div key={s.id} className="mb-3">
                <div className="font-medium text-blue-700">{s.name}</div>
                <ul className="text-sm text-slate-600 pl-4 list-disc">
                  {periods.filter((p) => p.session_id === s.id).map((p) => (
                    <li key={p.id}>Tiết {p.index_in_session}: {p.start_time ?? "--"} - {p.end_time ?? "--"}</li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
          <div className="bg-white p-4 rounded-xl border border-slate-200">
            <h2 className="font-semibold mb-2">Danh sách tuần học</h2>
            <ul className="space-y-2 text-sm">
              {weeks.map((w) => (
                <li key={w.id} className="p-2 rounded bg-slate-50 border border-slate-200 flex justify-between">
                  <span className="font-medium">Tuần {w.week_number} / {w.year}</span>
                  <span className="text-slate-500">{w.start_date} → {w.end_date}</span>
                </li>
              ))}
            </ul>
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
        <div className="bg-white p-6 rounded-xl border border-slate-200 space-y-4 max-w-xl">
          <label className="flex items-center justify-between text-sm">
            <span>Bật kiểm tra trùng phòng học</span>
            <input
              type="checkbox"
              checked={settings.enable_rooms}
              onChange={(e) => updateSetting.mutate({ enable_rooms: e.target.checked })}
            />
          </label>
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
              className="w-20 border border-slate-300 rounded px-2 py-1"
              value={settings.max_consecutive_periods}
              onChange={(e) => updateSetting.mutate({ max_consecutive_periods: Number(e.target.value) })}
            />
          </div>
        </div>
      )}
    </div>
  );
}
