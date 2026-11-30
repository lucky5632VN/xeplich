# Ghi nhận các vấn đề & giải pháp tạm thời (`blockers.md`)

Hiện tại trong quá trình triển khai G0–G9 **không có lỗi kỹ thuật nào chặn luồng chạy demo end-to-end**. Dưới đây là các giới hạn có chủ đích / giải pháp tạm thời đang áp dụng ở giai đoạn thử nghiệm:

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
   - **Cập nhật Đợt 4:** Áp dụng ngoại lệ **A2** (`TN-HN` tại Thứ 2 Tiết 1 với `allow_multi_class_same_slot=true`), **20/21 nhóm (56/58 dòng)** trong `TKB số 3` và `TKB số 5` được phân loại **`ngoại_lệ_A2`** (hợp lệ).
   - **Còn lại:** **1 nhóm (2 dòng)** tại `TKB số 5` Thứ 5 Tiết 5 (`Thuỷ` ở `10B4 (TN-HN)` và `12B3 (Văn học)`) được phân loại **`cần_đối_chiếu_PDF_goc`** (chưa kết luận là lỗi trường khi chưa đối chiếu PDF nhị phân gốc).

5. **Các mục chờ nhà trường xác nhận thêm (A11, A12)**
   - **A11:** Định mức và chế độ miễn giảm GV chưa xác định chính thức; hiện dùng giá trị demo.
   - **A12:** "2 môn năng khiếu/phụ" tạm gán là `GDTC` và `GDQP` (`auto_schedule=false`), cần xác nhận trước khi chốt cấu hình chính thức.

5. **64 cặp `(lớp, môn)` ở trạng thái `needs_review`**
   - **Vấn đề:** Giữa các tuần 3–7 có 64/537 cặp `(lớp, môn)` thay đổi mã GV (do đổi phân công hoặc khác mã giữa các tuần). Nếu loại bỏ hoàn toàn 64 cặp này khỏi lần chạy CP-SAT, tổng tiết mỗi lớp không đủ 30 để lấp kín lưới buổi sáng.
   - **Việc cần làm sau:** Admin rà soát `docs/samples/out/assignments_candidate.csv` để chốt phân công chính thức trước khi đưa vào vận hành.

6. **Dữ liệu OCR của 5 file TKB buổi sáng chưa đối chiếu 100% với PDF nhị phân**
   - **Vấn đề:** Chỉ có `TKB SO 7 - HS (CHOT).pdf` được parse trực tiếp bằng `pdfplumber`; 5 bản còn lại (`TKB 3, 4, 5, 6, 7 CHÍNH THỨC`) được trích từ văn bản OCR đính kèm. Đã kiểm chứng ngẫu nhiên 30 ô (`seed=20261130`) trên `TKB_7_CHOT` đạt `30/30` khớp tuyệt đối với `pdfplumber`.
   - **Việc cần làm sau:** Khi có đủ 6 file PDF gốc trên máy chủ, chạy `grid_parser.parse_grid_file` trực tiếp trên từng file PDF để đối chiếu 100%.
