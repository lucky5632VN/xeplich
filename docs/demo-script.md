# Kịch bản Demo Hệ thống Xếp Thời Khoá Biểu (Đã kiểm chứng thực tế)

## Chuẩn bị trước khi demo
1. Chạy `.\scripts\seed.ps1 -Reset` để tạo sạch dữ liệu mẫu (2 buổi × 5 tiết, 6 môn, 10 GV, 8 lớp, 2 tuần học, 1 tài khoản admin + 10 tài khoản GV).
2. Đảm bảo `backend\.env` đã cấu hình `JWT_SECRET` (`>= 32` ký tự) — `.\scripts\dev-backend.ps1` sẽ kiểm tra trước khi khởi động Uvicorn.
3. Mở 2 terminal:
   - Terminal 1: `.\scripts\dev-backend.ps1` (API tại `http://localhost:8000`)
   - Terminal 2: `.\scripts\dev-frontend.ps1` (Web UI tại `http://localhost:5173`)

## Các bước trình diễn & kết quả kiểm chứng thật

1. **Đăng nhập Admin & kiểm tra lưới tuần:**
   - Mở `http://localhost:5173`, đăng nhập bằng tài khoản demo trong seed (`admin`).
   - **Trạng thái:** ĐẠT (`POST /api/v1/auth/login` → `200`, `GET /api/v1/auth/me` → `200`, toàn bộ API lưới tuần `200`, `0` lỗi console).

2. **Xếp tự động tuần hiện tại (Tiêu chí 3):**
   - Vào `/admin/timetable`, chọn `Tuần 49/2026` (`school_week_id=2`), chọn phạm vi `Cả ngày (Sáng + Chiều)` và bấm **Xếp tự động**.
   - **Trạng thái:** ĐẠT (`POST /api/v1/school-weeks/2/timetable/auto` → `200`, `FEASIBLE`, `160` tiết trong `30.0373s`, `0` lỗi cứng).
   - **Ảnh minh chứng:** `C:/Users/dell/.gemini/antigravity/brain/16581b7a-7562-43b3-b1a4-3871bfc98d73/.system_generated/steps/116/media_0.png`

3. **Kiểm tra xếp tay trùng GV (Tiêu chí 4):**
   - Trên lưới `Lớp 6A1`, click ô `Thứ 2 - Tiết 1`, chọn `GV02 - Trần Thu Bình` (đã có tiết dạy lớp khác cùng tiết).
   - **Trạng thái:** ĐẠT — nút `Lưu tiết` bị khoá (`disabled`), hiển thị cảnh báo đỏ `"Giáo viên đã có lịch dạy lớp khác trong tiết này."` (sau đó bấm `Đóng`, không lưu).
   - **Ảnh minh chứng:** `C:/Users/dell/.gemini/antigravity/brain/16581b7a-7562-43b3-b1a4-3871bfc98d73/.system_generated/steps/131/media_0.png`

4. **Kiểm tra chính sách bảo vệ xoá có tham chiếu (`RESTRICT` / `409`, Tiêu chí 7):**
   - Vào `/admin/data` → **Giáo viên**, bấm **Xoá** `GV01`.
   - **Trạng thái:** ĐẠT (`DELETE /api/v1/teachers/1` → `409 Conflict`, thông báo tiếng Việt liệt kê rõ các bảng tham chiếu và hướng dẫn dùng **Ngừng hoạt động**).
   - **Ảnh minh chứng:** `C:/Users/dell/.gemini/antigravity/brain/16581b7a-7562-43b3-b1a4-3871bfc98d73/.system_generated/steps/145/media_0.png`

5. **Import Excel có lỗi & Export TKB ra `.xlsx` (Tiêu chí 6):**
   - Upload file Excel có 2 dòng lỗi tới `POST /api/v1/excel/import/teachers?dry_run=true` → `error_count=2`, báo rõ dòng `2` (`"Thiếu Họ tên giáo viên."`) và dòng `3` (`"Định mức tuần phải là số nguyên >= 0."`).
   - Export TKB Tuần 49 (`GET /api/v1/excel/export/school-weeks/2/timetable` → `200`), mở bằng `openpyxl` gồm 8 sheet (`6A1`–`7A4`), `392` ô có dữ liệu.

6. **Đăng nhập Giáo viên, truy cập chéo & đối chiếu thống kê:**
   - Đăng xuất, đăng nhập bằng tài khoản demo trong seed (`gv01`).
   - **Trạng thái:** ĐẠT — `/teacher/schedule` tải sạch (`0` lỗi console); `GET /api/v1/stats/teachers/2` → `403`, `GET /api/v1/school-weeks/2/timetable?teacher_id=2` → `403`, `GET /api/v1/teachers/1/unavailability` → `200`; thống kê `/stats/teachers/me` (`10` buổi, `18` tiết, `14` tiết còn lại tuần 49) khớp 100% với DB. *(Lưu ý: `GET /api/v1/teachers/2` trả `200` do endpoint danh bạ GV cho phép mọi user đã đăng nhập xem.)*
