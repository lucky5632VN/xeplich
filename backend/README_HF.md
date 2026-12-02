# Hướng dẫn Deploy 100% Miễn phí (Firebase Hosting + Hugging Face Spaces + Cloud Firestore)

Kiến trúc triển khai hoàn toàn miễn phí, không cần thẻ tín dụng và giữ backend luôn thức:

1. **Frontend**: Firebase Hosting (`https://stemhub-safety-db.web.app`) — gói Spark miễn phí.
2. **Backend (FastAPI + OR-Tools)**: Hugging Face Spaces (SDK: **Docker**, gói **CPU Basic Free 2 vCPU / 16 GB RAM**).
3. **Database bền vững**: SQLite chạy trong container + tự động đồng bộ/khôi phục từ **Cloud Firestore** (`school_config/backup` và `timetable_weeks/*`) mỗi khi Space khởi động lại.
4. **Chống ngủ (Always-on)**: Ping endpoint `GET /health` mỗi 10–15 phút bằng `cron-job.org` hoặc `UptimeRobot` miễn phí.

---

## Bước 1: Tạo Space trên Hugging Face

1. Đăng nhập [huggingface.co](https://huggingface.co) -> **New Space**.
2. Đặt tên Space (ví dụ: `stemhub-scheduler-api`), chọn **SDK: Docker** -> **Blank** -> **CPU basic (free)**.
3. Đẩy toàn bộ thư mục `backend/` lên repo của Space (hoặc kết nối GitHub và đặt `app_port: 7860` trong `README.md` của Space nếu dùng root repo).
   - `backend/Dockerfile` đã cấu hình sẵn `PORT=7860`, tự chạy `alembic upgrade head` và khởi động `uvicorn`.

## Bước 2: Cấu hình Secrets trên Hugging Face Space

Vào **Space -> Settings -> Variables and secrets** và thêm các **Secrets** sau:

| Tên biến | Giá trị |
|---|---|
| `JWT_SECRET` | Chuỗi bí mật ngẫu nhiên dài (ít nhất 32 ký tự) |
| `FIREBASE_CREDENTIALS_JSON` | Toàn bộ nội dung file JSON Service Account Firebase (1 dòng hoặc nguyên văn JSON) |
| `CORS_ORIGINS` | `https://stemhub-safety-db.web.app,https://stemhub-safety-db.firebaseapp.com` |

> **Lưu ý bảo mật**: Không bao giờ commit file `*-firebase-adminsdk-*.json` lên Git hoặc Hugging Face repo công khai; luôn dán nội dung JSON vào **Secrets**.

## Bước 3: Kết nối Frontend Firebase Hosting tới Backend Hugging Face

Sau khi Space build xong (trạng thái **Running**), copy URL trực tiếp của Space (dạng `https://<username>-<space-name>.hf.space`), sau đó build và deploy frontend:

```powershell
cd frontend
$env:VITE_API_BASE_URL="https://<username>-<space-name>.hf.space/api/v1"
npm run build
cd ..
firebase deploy --only hosting
```

## Bước 4: Giữ Backend không bị ngủ (tuỳ chọn)

Hugging Face Spaces Free chỉ ngủ sau ~48 giờ không có traffic. Để backend luôn thức 24/7:
1. Tạo tài khoản miễn phí tại [cron-job.org](https://cron-job.org) hoặc [uptimerobot.com](https://uptimerobot.com).
2. Tạo job/monitor gửi `GET` tới `https://<username>-<space-name>.hf.space/health` mỗi **15 phút**.

