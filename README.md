# Hệ thống xếp thời khoá biểu (TKB) buổi sáng và buổi chiều theo tuần

Web app hỗ trợ nhà trường xếp thời khoá biểu buổi sáng và buổi chiều theo từng tuần, tự động kiểm tra và ngăn chặn xung đột lịch giáo viên, lớp học và phòng học (tuỳ chọn).

## Cấu trúc dự án

- `backend/`: API FastAPI, SQLAlchemy 2.0, Alembic migration, kiểm tra xung đột, import/export Excel, thuật toán xếp tự động (OR-Tools CP-SAT ở giai đoạn 2).
- `frontend/`: Giao diện React + Vite + TypeScript + Tailwind CSS.
- `docs/`: Tài liệu thiết kế và các giả định (`docs/assumptions.md`).
- `scripts/`: Script chạy môi trường phát triển.

## Yêu cầu môi trường

- Python 3.11+ (đã kiểm tra trên Python 3.12)
- Node.js 20+ và npm

## Hướng dẫn chạy thử (Giai đoạn 0)

### 1. Thiết lập biến môi trường

Sao chép `.env.example` thành `.env` ở thư mục gốc (hoặc trong `backend/`):

```powershell
Copy-Item .env.example .env
```

### 2. Chạy Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Kiểm tra health check tại: `http://localhost:8000/health`

Chạy unit test backend:

```powershell
cd backend
pytest
```

### 3. Chạy Frontend

```powershell
cd frontend
npm install
npm run dev
```

Mở trình duyệt tại: `http://localhost:5173`

