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
