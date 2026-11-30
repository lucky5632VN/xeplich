# Ghi nhận các vấn đề & giải pháp tạm thời (`blockers.md`)

Hiện tại trong quá trình triển khai G0–G12e **không có lỗi kỹ thuật nào chặn luồng chạy demo end-to-end**. Dưới đây là các giới hạn có chủ đích / mục chờ xác nhận đang áp dụng:

1. **Rate-limit đăng nhập lưu trong bộ nhớ (`LoginRateLimiter`)**
   - **Vấn đề:** Bộ đếm lưu trong RAM của tiến trình Python nên chỉ chính xác khi chạy 1 worker và mất trạng thái khi restart server.
   - **Giải pháp tạm thời:** Phù hợp cho bản demo 1 worker (`uvicorn`). Đã tách logic thành class riêng (`app/core/rate_limit.py`) để dễ thay bằng Redis khi triển khai production nhiều worker.

2. **Chưa kiểm thử migration trên PostgreSQL thực tế**
   - **Vấn đề:** Máy phát triển hiện dùng SQLite; các migration Alembic (đặc biệt `59694eae905a` có `drop_constraint` tên FK) chưa chạy thử trên instance PostgreSQL thật.
   - **Việc cần làm sau:** Trước khi chuyển sang PostgreSQL, chạy `alembic upgrade head` trên một database PostgreSQL trống để xác nhận tên constraint khớp hoàn toàn.

3. **Chưa triển khai `check_needs_rehash` cho Argon2**
   - **Vấn đề:** Khi nâng tham số bảo mật Argon2 trong tương lai, hash cũ chưa tự động re-hash khi người dùng đăng nhập.
   - **Việc cần làm sau:** Bổ sung `PasswordHasher.check_needs_rehash` trong luồng `POST /auth/login`.

4. **Xung đột GV trong dữ liệu TKB gốc (`conflict_audit_v2.csv`)**
   - **Đã xử lý theo ngoại lệ A2:** **20/21 nhóm (56/58 dòng)** trong `TKB số 3` và `TKB số 5` (`TN-HN` tại Thứ 2 Tiết 1) được phân loại **`ngoại_lệ_A2`** (hợp lệ).
   - **Còn lại:** **1 nhóm (2 dòng)** tại `TKB số 5` Thứ 5 Tiết 5 (`Thuỷ` ở `10B4 (TN-HN)` và `12B3 (Văn học)`) được phân loại **`cần_đối_chiếu_PDF_goc`** (chưa kết luận là lỗi trường khi chưa đối chiếu PDF nhị phân gốc).

5. **Dữ liệu OCR của 5 file TKB buổi sáng chưa đối chiếu 100% với PDF nhị phân**
   - **Vấn đề:** Chỉ có `TKB SO 7 - HS (CHOT).pdf` được parse trực tiếp bằng `pdfplumber`; 5 bản còn lại (`TKB 3, 4, 5, 6, 7 CHÍNH THỨC`) được trích từ văn bản OCR đính kèm (đã kiểm chứng ngẫu nhiên `30/30` ô `seed=20261130` trên `TKB_7_CHOT` khớp 100%).
   - **Việc cần làm sau:** Khi có đủ 6 file PDF gốc trên máy chủ, chạy `grid_parser.parse_grid_file` trực tiếp trên từng file PDF để đối chiếu 100%.

6. **Chờ nhà trường xác nhận (A11, A12 và ngưỡng `max_consecutive`)**
   - **A11:** Định mức và chế độ miễn giảm GV chưa xác định chính thức; hiện dùng giá trị demo.
   - **A12:** "2 môn năng khiếu/phụ" tạm gán là `GDTC` và `GDQP` (`auto_schedule=false`), cần xác nhận trước khi chốt cấu hình chính thức.
   - **Ngưỡng `max_consecutive`:** Theo định nghĩa mới (GV, cùng buổi, tiết trống cắt chuỗi, trùng lớp A2 tính 1 tiết), chỉ `max_consecutive = 5` đạt 100% (`6/6` tuần, tương đương tắt giới hạn trên buổi 5 tiết); mức `3` đạt `0/6` và mức `4` đạt `4/6`. Do đó giữ trạng thái **chưa chốt cứng ngưỡng 3 hoặc 4** (mặc định tắt theo **A7**, cấu hình được theo GV/tuần qua `teacher_week_rules`).
   - *(Ghi chú: Mục "64 cặp `needs_review`" trước đây đã được giải quyết bằng mô hình phân công theo tuần `school_week_assignments` ở `G12a`.)*
