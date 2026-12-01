import type { ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { Calendar, Database, FileSpreadsheet, LogOut } from "lucide-react";
import { useAuth } from "../hooks/useAuth";

export function Layout({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  const linkClass = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-2 px-3 py-2 rounded-lg text-sm font-medium transition ${
      isActive
        ? "bg-blue-600 text-white"
        : "text-slate-700 hover:bg-slate-100"
    }`;

  return (
    <div className="min-h-screen flex flex-col bg-slate-50">
      <header className="bg-white border-b border-slate-200 sticky top-0 z-20">
        <div className="max-w-7xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Calendar className="w-6 h-6 text-blue-600" />
            <div>
              <span className="font-semibold text-slate-900">Xếp Thời Khoá Biểu</span>
              <span className="ml-2 text-xs px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                {user?.role === "admin" ? "Quản trị viên" : "Giáo viên"}
              </span>
            </div>
          </div>

          <nav className="flex flex-wrap items-center gap-2">
            {user?.role === "admin" ? (
              <>
                <NavLink to="/admin/timetable" className={linkClass}>
                  <Calendar className="w-4 h-4" />
                  Xếp TKB
                </NavLink>
                <NavLink to="/admin/afternoon" className={linkClass}>
                  <Calendar className="w-4 h-4" />
                  TKB Chiều
                </NavLink>
                <NavLink to="/admin/data" className={linkClass}>
                  <Database className="w-4 h-4" />
                  Quản lý dữ liệu
                </NavLink>
                <NavLink to="/admin/excel" className={linkClass}>
                  <FileSpreadsheet className="w-4 h-4" />
                  Excel
                </NavLink>
              </>
            ) : (
              <NavLink to="/teacher/schedule" className={linkClass}>
                <Calendar className="w-4 h-4" />
                Lịch dạy của tôi
              </NavLink>
            )}
            <button
              onClick={handleLogout}
              className="flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium text-red-600 hover:bg-red-50 cursor-pointer"
            >
              <LogOut className="w-4 h-4" />
              Đăng xuất ({user?.username})
            </button>
          </nav>
        </div>
      </header>
      <main className="flex-1 max-w-[1440px] w-full mx-auto p-3 md:p-4">{children}</main>
    </div>
  );
}
