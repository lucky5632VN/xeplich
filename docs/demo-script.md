# Kịch bản Demo Hệ thống Xếp Thời Khoá Biểu (10 bước)

## Chuẩn bị trước khi demo
1. Chạy `.\scripts\seed.ps1 -Reset` để tạo sạch dữ liệu mẫu (2 buổi × 5 tiết, 6 môn, 10 GV, 8 lớp, 2 tuần học, 1 admin + 10 tài khoản GV). Lưu lại mật khẩu các tài khoản GV được in ra console.
2. Mở 2 terminal:
   - Terminal 1: `.\scripts\dev-backend.ps1` (API tại `http://localhost:8000`)
   - Terminal 2: `.\scripts\dev-frontend.ps1` (Web UI tại `http://localhost:5173`)

## 10 bước trình diễn

1. **Đăng nhập Admin:** Mở `http://localhost:5173`, đăng nhập bằng `admin` và mật khẩu trong `.env` (`SEED_ADMIN_PASSWORD`).
2. **Xem dữ liệu nhà trường:** Vào mục **Quản lý dữ liệu**, xem danh sách 10 giáo viên, 6 môn học (Toán & Văn đánh dấu môn nặng, Tin học cần phòng chuyên biệt), 8 lớp học, phân công giảng dạy và cấu hình khung tiết Sáng/Chiều.
3. **Xếp tự động tuần hiện tại:** Vào **Xếp TKB**, chọn tuần hiện tại, chọn phạm vi **Cả ngày (Sáng + Chiều)** và bấm **Xếp tự động**. Hệ thống CP-SAT giải xong trong dưới 30 giây, sinh đủ 160 tiết không có lỗi cứng.
4. **Kiểm tra xếp tay & chặn trùng GV:** Chọn lớp `6A1`, click một ô tiết, thử đổi sang giáo viên đang có tiết dạy lớp khác ở cùng tiết đó. Hệ thống hiển thị cảnh báo đỏ (lỗi cứng) và khoá nút Lưu; nếu vượt định mức ngày thì hiện cảnh báo vàng (vẫn cho lưu).
5. **Khoá ô & Sao chép tuần:** Click một tiết, bấm **Khoá ô** (hiện nền xám + biểu tượng khoá), hoặc bấm **Sao chép tuần trước** để lấy dữ liệu từ tuần đã xếp sẵn, sau đó mở **Lịch sử** để xem nhật ký thay đổi.
6. **Kiểm tra chính sách bảo vệ xoá (`RESTRICT` / `409`):** Vào **Quản lý dữ liệu → Giáo viên**, thử bấm **Xoá** một GV đang có TKB → hệ thống chặn và báo rõ bảng tham chiếu; bấm **Ngừng hoạt động** để chuyển `is_active = false` an toàn.
7. **Import Excel có kiểm tra lỗi từng dòng:** Vào mục **Excel**, bấm **Tải file mẫu**, thử upload một file có dòng thiếu họ tên và bấm **Kiểm tra trước (Preview)** → hệ thống báo chính xác số dòng lỗi và lý do, không ghi dữ liệu lỗi vào DB.
8. **Export TKB ra Excel:** Ở mục **Excel**, chọn tuần hiện tại và bấm **Xuất theo Lớp** hoặc **Xuất theo Giáo viên** → mở file `.xlsx` tải về bằng Excel để kiểm tra định dạng in.
9. **Đăng nhập Giáo viên & kiểm tra phân quyền:** Đăng xuất, đăng nhập bằng `gv01` (với mật khẩu in ra ở bước chuẩn bị). Kiểm tra lưới TKB (desktop) hoặc dạng danh sách (thu nhỏ trình duyệt như điện thoại), lọc Sáng/Chiều, và xem thẻ **Thống kê** (số buổi/tiết đã dạy đến hôm nay & số tiết còn lại trong tuần). GV01 không thấy menu Admin và không truy cập được lịch của GV khác.
10. **Khai báo lịch bận & chạy kiểm thử tự động:** GV01 gửi một lịch bận mới; chạy `pytest -v -W default` (backend) và `npx vitest run` (frontend) để xác nhận toàn bộ test pass.
