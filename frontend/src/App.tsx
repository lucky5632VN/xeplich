import type { ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Layout } from "./components/Layout";
import { AuthProvider, useAuth } from "./hooks/useAuth";
import { LoginPage } from "./pages/LoginPage";
import { AdminDataPage } from "./pages/admin/AdminDataPage";
import { AdminExcelPage } from "./pages/admin/AdminExcelPage";
import { AdminAfternoonPage } from "./pages/admin/AdminAfternoonPage";
import { AdminTimetablePage } from "./pages/admin/AdminTimetablePage";
import { TeacherSchedulePage } from "./pages/teacher/TeacherSchedulePage";

const queryClient = new QueryClient();

function ProtectedRoute({
  children,
  requiredRole,
}: {
  children: ReactNode;
  requiredRole?: "admin" | "teacher";
}) {
  const { user, loading } = useAuth();
  if (loading) {
    return <div className="p-8 text-center text-sm text-slate-500">Đang tải...</div>;
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }
  if (requiredRole && user.role !== requiredRole) {
    return <Navigate to={user.role === "admin" ? "/admin/timetable" : "/teacher/schedule"} replace />;
  }
  return <Layout>{children}</Layout>;
}

function HomeRedirect() {
  const { user, loading } = useAuth();
  if (loading) return null;
  if (!user) return <Navigate to="/login" replace />;
  return <Navigate to={user.role === "admin" ? "/admin/timetable" : "/teacher/schedule"} replace />;
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/" element={<HomeRedirect />} />
            <Route
              path="/admin/timetable"
              element={
                <ProtectedRoute requiredRole="admin">
                  <AdminTimetablePage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin/afternoon"
              element={
                <ProtectedRoute requiredRole="admin">
                  <AdminAfternoonPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin/data"
              element={
                <ProtectedRoute requiredRole="admin">
                  <AdminDataPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin/excel"
              element={
                <ProtectedRoute requiredRole="admin">
                  <AdminExcelPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/teacher/schedule"
              element={
                <ProtectedRoute requiredRole="teacher">
                  <TeacherSchedulePage />
                </ProtectedRoute>
              }
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}
