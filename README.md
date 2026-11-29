# Hệ thống xếp thời khoá biểu (TKB) buổi sáng và buổi chiều theo tuần

Web app hỗ trợ nhà trường xếp thời khoá biểu buổi sáng và buổi chiều theo từng tuần, tự động kiểm tra và ngăn chặn xung đột lịch giáo viên, lớp học và phòng học (tuỳ chọn), tích hợp bộ giải tối ưu Google OR-Tools (CP-SAT) và nhập/xuất Excel.

## Cấu trúc dự án

- `backend/`: FastAPI, SQLAlchemy 2.0, Alembic migration, Argon2 + JWT Auth, Conflict Checker, OR-Tools CP-SAT, Excel import/export, Seed script.
- `frontend/`: React + Vite + TypeScript (strict), Tailwind CSS, React Router, TanStack Query, Vitest.
- `docs/`: [assumptions.md](docs/assumptions.md), [blockers.md](docs/blockers.md), [demo-script.md](docs/demo-script.md).
- `scripts/`: `dev-backend.ps1`, `dev-frontend.ps1`, `seed.ps1`.

## Cài đặt và chạy cho người mới clone repo

### 1. Thiết lập biến môi trường

```powershell
Copy-Item .env.example .env
```
*(Chỉnh `JWT_SECRET` dài tối thiểu 32 ký tự và `SEED_ADMIN_PASSWORD` trong `.env` nếu cần.)*

### 2. Cài đặt Backend & chạy Migration + Seed dữ liệu mẫu

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd ..
.\scripts\seed.ps1
```

### 3. Cài đặt Frontend

```powershell
cd frontend
npm install
cd ..
```

### 4. Chạy ứng dụng (2 terminal)

```powershell
# Terminal 1: Backend API (http://localhost:8000)
.\scripts\dev-backend.ps1

# Terminal 2: Frontend Web (http://localhost:5173)
.\scripts\dev-frontend.ps1
```

### 5. Chạy kiểm thử tự động

```powershell
# Backend (pytest)
cd backend
.\.venv\Scripts\pytest.exe -v -W default

# Frontend (Vitest + TypeScript build)
cd ..\frontend
npm run build
npx vitest run
```
