import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ApiError, apiFetch, getApiBaseUrl, getStoredToken } from "../../api/client";
import type { ExcelImportResult, SchoolWeek } from "../../types";

export function AdminExcelPage() {
  const [kind, setKind] = useState<"teachers" | "classes" | "subjects" | "assignments">("teachers");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ExcelImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedWeekId, setSelectedWeekId] = useState<number>(0);

  const { data: weeks = [] } = useQuery({
    queryKey: ["weeks"],
    queryFn: () => apiFetch<SchoolWeek[]>("/school-weeks"),
  });

  const activeWeekId = selectedWeekId || weeks[0]?.id || 0;

  const downloadFile = async (urlPath: string, filename: string) => {
    const res = await fetch(`${getApiBaseUrl()}${urlPath}`, {
      headers: { Authorization: `Bearer ${getStoredToken()}` },
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleUpload = async (dryRun: boolean) => {
    if (!file) {
      setError("Vui lòng chọn file Excel (.xlsx).");
      return;
    }
    setError(null);
    const form = new FormData();
    form.append("file", file);
    try {
      const res = await apiFetch<ExcelImportResult>(`/excel/import/${kind}?dry_run=${dryRun}`, {
        method: "POST",
        body: form,
      });
      setPreview(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi khi đọc file Excel.");
    }
  };

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-bold text-slate-900">Nhập / Xuất Excel</h1>

      <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-4">
        <h2 className="font-semibold text-slate-800">1. Nhập dữ liệu từ Excel</h2>
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={kind}
            onChange={(e) => {
              setKind(e.target.value as typeof kind);
              setPreview(null);
            }}
            className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
          >
            <option value="teachers">Giáo viên</option>
            <option value="subjects">Môn học</option>
            <option value="classes">Lớp học</option>
            <option value="assignments">Phân công</option>
          </select>

          <button
            onClick={() => void downloadFile(`/excel/template/${kind}`, `mau_${kind}.xlsx`)}
            className="px-3 py-2 rounded-lg border border-slate-300 text-sm hover:bg-slate-50 cursor-pointer"
          >
            Tải file mẫu
          </button>

          <input
            type="file"
            accept=".xlsx"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="text-sm"
          />

          <button
            onClick={() => void handleUpload(true)}
            className="px-4 py-2 rounded-lg bg-amber-500 text-white text-sm font-medium hover:bg-amber-600 cursor-pointer"
          >
            Kiểm tra trước (Preview)
          </button>

          <button
            onClick={() => void handleUpload(false)}
            className="px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 cursor-pointer"
          >
            Xác nhận nhập
          </button>
        </div>

        {error && <div className="p-3 rounded bg-red-50 text-red-700 text-sm">{error}</div>}

        {preview && (
          <div className="p-4 rounded-lg bg-slate-50 border border-slate-200 space-y-2 text-sm">
            <div>
              Tổng dòng: <strong>{preview.total_rows}</strong> | Hợp lệ:{" "}
              <strong className="text-emerald-700">{preview.valid_count}</strong> | Lỗi:{" "}
              <strong className="text-red-600">{preview.error_count}</strong> | Đã ghi:{" "}
              <strong>{preview.imported_count}</strong>
            </div>
            {preview.errors.length > 0 && (
              <ul className="list-disc pl-5 text-red-600">
                {preview.errors.map((err, i) => (
                  <li key={i}>
                    Dòng {err.row_number}: {err.message}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>

      <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-4">
        <h2 className="font-semibold text-slate-800">2. Xuất thời khoá biểu ra Excel</h2>
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={activeWeekId}
            onChange={(e) => setSelectedWeekId(Number(e.target.value))}
            className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
          >
            {weeks.map((w) => (
              <option key={w.id} value={w.id}>
                Tuần {w.week_number}/{w.year} ({w.start_date})
              </option>
            ))}
          </select>

          <button
            disabled={!activeWeekId}
            onClick={() =>
              void downloadFile(
                `/excel/export/school-weeks/${activeWeekId}/timetable?by=class`,
                `tkb_tuan_${activeWeekId}_lop.xlsx`
              )
            }
            className="px-4 py-2 rounded-lg bg-emerald-600 text-white text-sm font-medium hover:bg-emerald-700 disabled:opacity-50 cursor-pointer"
          >
            Xuất theo Lớp
          </button>

          <button
            disabled={!activeWeekId}
            onClick={() =>
              void downloadFile(
                `/excel/export/school-weeks/${activeWeekId}/timetable?by=teacher`,
                `tkb_tuan_${activeWeekId}_gv.xlsx`
              )
            }
            className="px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-50 cursor-pointer"
          >
            Xuất theo Giáo viên
          </button>
        </div>
      </div>
    </div>
  );
}
