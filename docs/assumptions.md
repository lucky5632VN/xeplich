# Giả định và Quyết định Thiết kế (`assumptions.md`)

Tài liệu này ghi lại các giả định và quyết định kỹ thuật đã được thống nhất trong quá trình phát triển hệ thống.

## 1. Cấu hình động — Không hard-code số liệu

- Toàn bộ số giáo viên, số lớp, số môn, số buổi học (`schedule_sessions`), số tiết mỗi buổi (`periods`), khung giờ, và tuần học (`school_weeks`) đều được lưu trong database và cấu hình qua giao diện quản trị.
- Các ngưỡng và tuỳ chọn vận hành toàn cục được lưu trong bảng `system_settings` (dạng `key` / `value` JSON hoặc chuỗi), bao gồm:
  - `active_weekdays`: danh sách các thứ học trong tuần (mặc định `[2, 3, 4, 5, 6, 7]`; có thể bật `8` cho Chủ Nhật).
  - `max_consecutive_periods`: ngưỡng cảnh báo mềm số tiết dạy liên tiếp tối đa trong một buổi của GV.
  - `enable_rooms`: bật/tắt tính năng phòng học.
  - `require_unavailability_approval`: lịch bận do GV khai báo có cần admin duyệt trước khi có hiệu lực hay không.
  - `solver_timeout_seconds`: thời gian chạy tối đa của bộ giải tự động (mặc định 30 giây).

## 2. Quy ước ngày, thứ và tuần học

- **Thứ trong tuần (`weekday`):** Lưu dạng số nguyên:
  - Thứ 2 = `2`, Thứ 3 = `3`, ..., Thứ 7 = `7`, Chủ Nhật = `8`.
  - Chủ Nhật (`8`) chỉ được sử dụng khi bật trong `system_settings`.
- **Tuần học (`school_weeks`):**
  - `start_date` bắt buộc phải là **Thứ 2** (`date.weekday() == 0` theo chuẩn Python). Hàm tính ngày cụ thể trong `app/utils/date_utils.py` kiểm tra điều kiện này và raise `ValueError` nếu vi phạm.
  - Ngày cụ thể của một tiết học được tính bằng: `start_date + timedelta(days=weekday - 2)`.

## 3. Buổi học, Tiết học và Tiết liên tiếp

- Tên model cho buổi học là `ScheduleSession` (bảng `schedule_sessions`) để tránh trùng tên với `sqlalchemy.orm.Session`.
- Tên model cho lớp học là `SchoolClass` (bảng `classes`) để tránh trùng từ khoá `class` của Python.
- Một GV có thể dạy cả buổi sáng và buổi chiều trong cùng một ngày. Tiết 3 sáng và tiết 3 chiều thuộc 2 `period_id` khác nhau nên không xung đột.
- Cảnh báo mềm "GV dạy quá nhiều tiết liên tiếp" chỉ tính trong phạm vi **cùng một buổi** (giữa buổi sáng và buổi chiều có khoảng nghỉ trưa nên không tính là liên tiếp).

## 4. Phòng học (Tuỳ chọn)

- Hệ thống hoạt động đầy đủ khi chưa nhập phòng học nào (`rooms` trống hoặc `room_id` là `NULL`).
- Lớp có thể có `default_room_id`; phân công (`assignments`) có thể có `room_id` riêng cho môn cần phòng chuyên biệt.
- Trong `timetable_entries`, `room_id` là `NULL` nếu không gán phòng.

## 5. Ràng buộc toàn vẹn ở mức Database

### `timetable_entries`
- `UNIQUE (school_week_id, weekday, period_id, teacher_id)`: một GV không thể dạy 2 lớp cùng một tiết trong cùng tuần/thứ.
- `UNIQUE (school_week_id, weekday, period_id, class_id)`: một lớp không thể học 2 môn cùng một tiết trong cùng tuần/thứ.
- **Partial Unique Index cho `room_id`:** `(school_week_id, weekday, period_id, room_id) WHERE room_id IS NOT NULL`, khai báo đồng thời cho cả PostgreSQL (`postgresql_where`) và SQLite (`sqlite_where`). Nhờ đó nhiều tiết không gán phòng (`room_id IS NULL`) vẫn hợp lệ, còn khi đã gán phòng thì không thể trùng phòng.

### Chính sách xoá (`ON DELETE RESTRICT`)
- `timetable_entries` (`teacher_id`, `class_id`, `subject_id`): dùng `RESTRICT` để không cho phép xoá GV, lớp học hoặc môn học đang có tiết trong TKB.
- `assignments` (`class_id`, `subject_id`, `teacher_id`) và `class_subject_requirements` (`class_id`, `subject_id`): dùng `RESTRICT` áp dụng cho **mọi phân công và yêu cầu môn học, kể cả khi chưa có TKB (`timetable_entries`)**, nhằm tránh xoá nhầm dữ liệu gốc làm mất phân công hoặc yêu cầu môn học đang thiết lập.
- **Quy trình admin cần thực hiện trước khi xoá một thực thể gốc (Giáo viên / Lớp học / Môn học):**
  1. **Ưu tiên ngừng kích hoạt (soft-deactivate):** Với Giáo viên và Lớp học đã có lịch sử TKB các tuần trước, admin nên chuyển `is_active = false` thay vì xoá cứng để bảo toàn lịch sử TKB và thống kê số tiết đã dạy. Mọi bộ kiểm tra xung đột và bộ xếp tự động phải bỏ qua các thực thể có `is_active = false` khi xếp tuần mới.
  2. **Nếu bắt buộc xoá cứng (nhập nhầm dữ liệu):**
     - Bước 1: Xoá hoặc điều chỉnh các tiết liên quan trong `timetable_entries` (gỡ tiết khỏi TKB của các tuần có tham chiếu).
     - Bước 2: Xoá hoặc chuyển người/lớp/môn khác trong `assignments` (phân công giảng dạy).
     - Bước 3: Xoá yêu cầu môn học tương ứng trong `class_subject_requirements` (nếu xoá Lớp hoặc Môn).
     - Bước 4: Thực hiện xoá Giáo viên / Lớp học / Môn học. Nếu vẫn còn bất kỳ bản ghi nào tham chiếu, database sẽ từ chối (`IntegrityError` / `RESTRICT`).

### Ràng buộc `CHECK` & Index bổ sung
- `weekday BETWEEN 2 AND 8` trên `timetable_entries` và `teacher_unavailability`.
- `users.role IN ('admin', 'teacher')`.
- `teacher_unavailability.status IN ('pending', 'approved', 'rejected')`.
- Các trường định mức/số tiết không âm: `teachers.max_periods_per_week >= 0`, `teachers.max_periods_per_day >= 0`, `class_subject_requirements.periods_per_week >= 0`.
- Index bổ sung cho truy vấn ngược: `teacher_subjects(subject_id)` và `assignments(teacher_id)`.

## 6. Thống kê giáo viên

- Thống kê số buổi và số tiết đã dạy **tính đến hết ngày hôm nay** (`ngày cụ thể của tiết <= today`).
- Hiển thị thêm **số tiết còn lại trong tuần** hiện tại (các tiết có `ngày > today` trong tuần đang xét).
- Ở giai đoạn hiện tại, thống kê tính theo số buổi và số tiết (chưa tính quy đổi theo giờ).

## 7. Bảo mật & Xác thực

- Mật khẩu được băm bằng thuật toán **Argon2** thông qua thư viện `argon2-cffi`. Hiện tại chưa triển khai `check_needs_rehash` tự động cập nhật hash khi đăng nhập; cần bổ sung nếu thay đổi tham số Argon2 trong tương lai.
- Xác thực API sử dụng JWT (Bearer token), đọc `JWT_SECRET` (bắt buộc `>= 32` ký tự, không hard-code) và `JWT_EXPIRE_MINUTES` (mặc định `480` phút = 8 giờ) từ biến môi trường / `.env`. Khi giải mã token bắt buộc phải có đầy đủ các claim `exp`, `sub`, `iat`.
- Khi `username` không tồn tại lúc đăng nhập, hệ thống vẫn chạy `verify_password` một lần với `DUMMY_PASSWORD_HASH` (tạo từ cùng tham số `PasswordHasher` của Argon2 với hash thật) để giảm chênh lệch thời gian phản hồi, đồng thời trả cùng thông báo lỗi và mã HTTP `401` như trường hợp sai mật khẩu.
- `get_current_user` kiểm tra lại trạng thái `is_active` trong database ở mỗi request; tài khoản bị vô hiệu hoá (`is_active = false`) sẽ nhận HTTP `401` ở mọi endpoint (kể cả `/auth/me`).
- **Rate-limit đăng nhập:** Bộ đếm lưu trong bộ nhớ (`LoginRateLimiter`) áp dụng 2 ngưỡng trong cửa sổ trượt 15 phút: 5 lần sai theo cặp `(IP, username)` và 100 lần sai theo `IP` (đăng nhập thành công không reset bộ đếm), vượt ngưỡng trả HTTP `429` kèm header `Retry-After`.
  - **Trade-off NAT trường học:** Nhiều giáo viên dùng chung mạng Wi-Fi/LAN của trường thường chia sẻ cùng 1 IP public (NAT). Ngưỡng theo IP được đặt ở mức 100 lần/15 phút để tránh một số ít người gõ nhầm làm khoá oan toàn bộ giáo viên khác, trong khi ngưỡng 5 lần/15 phút theo `(IP, username)` vẫn chặn hiệu quả việc dò mật khẩu từng tài khoản.
  - Đây là **giải pháp tạm thời, chỉ phù hợp khi chạy 1 worker**; khi triển khai nhiều worker hoặc đa instance cần chuyển sang Redis/store dùng chung.
- Không lưu thông tin nhạy cảm không cần thiết (số điện thoại, CCCD...) của giáo viên. Không trả về `password_hash` qua bất kỳ API nào.

## 8. Tương thích SQLite & PostgreSQL

- Môi trường phát triển sử dụng SQLite (`sqlite:///./timetable.db`).
- Các model sử dụng kiểu dữ liệu chuẩn của SQLAlchemy 2.0 (`Integer`, `String`, `Boolean`, `Date`, `DateTime`, `Time`, `Text`, `JSON`) để có thể chuyển sang PostgreSQL bằng cách thay đổi `DATABASE_URL` và chạy Alembic migration.
- **Lưu ý kiểm thử migration trên PostgreSQL:** Các migration hiện tại (bao gồm `59694eae905a_add_restrict_fk_checks_and_indexes.py`) và các tên constraint FK trong `batch_alter_table` mới chỉ được kiểm tra thực tế trên SQLite, chưa được kiểm tra trên PostgreSQL. Cần chạy thử `alembic upgrade head` trên một database PostgreSQL trống trước khi chuyển đổi môi trường sang PostgreSQL (vì tên FK tự sinh mặc định của PostgreSQL có thể khác với quy ước đặt tên trong migration khi `drop_constraint`).

## 9. Tiêu chí hoàn thành Bước 1 (Models & Migration đầu tiên)

- Toàn bộ bộ test `pytest` (unit + integration) đều PASS.
- `alembic upgrade head`, `alembic downgrade -1`, `alembic upgrade head`, và `alembic check` chạy thành công trên SQLite.
- Không còn warning nào phát sinh từ `alembic` khi chạy `pytest -v -W default`.

## 10. Kiểm tra G2 (Config, Security, Auth) theo mục 5.9 và mục 11

- Đã đối chiếu và đáp ứng đủ: Argon2 (`argon2-cffi==25.1.0`), `PyJWT==2.15.1`, `JWT_SECRET` bắt buộc `>= 32` ký tự, `JWT_EXPIRE_MINUTES=480`, `decode_access_token` yêu cầu `["exp", "sub", "iat"]` và chặn `alg=none`, `verify_password` bắt `VerificationError` và `InvalidHashError` có log warning, `DUMMY_PASSWORD_HASH` cùng tham số Argon2, sai username/password trả cùng message `401`, `is_active=false` trả `401` ở mọi endpoint kể cả khi đúng mật khẩu, `get_current_user`/`require_admin` đọc lại `is_active` và `role` từ DB mỗi request, rate-limit `5/15 phút` theo `(IP, username)` và `100/15 phút` theo IP kèm `Retry-After` và dọn key rỗng.

## 11. Giả định tạm, cần xác nhận khi áp dụng chính thức tại trường

- **Giả định tạm, cần xác nhận:** Ngưỡng mặc định trong `system_settings` (`active_weekdays = [2,3,4,5,6,7]`, `max_consecutive_periods = 3`, `enable_rooms = false`, `require_unavailability_approval = false`, `solver_timeout_seconds = 30`) có thể thay đổi trực tiếp qua giao diện admin mà không cần sửa code.
- **Luật cảnh báo quá 2 tiết cùng môn trong ngày (cập nhật G10g):** Bỏ cảnh báo `SUBJECT_CONCENTRATED_IN_ONE_SESSION` (vì thực tế TKB sáng/chiều cho phép học 2 tiết cùng môn trong một buổi); thay bằng cảnh báo mềm `EXCEEDS_2_PERIODS_SAME_SUBJECT_PER_DAY` khi một `(lớp, môn)` có **quá 2 tiết trong cùng một ngày** (tính tổng cả sáng + chiều, nhân `block_size`). *(Thay đổi so với G0–G9: bản trước dùng `SUBJECT_CONCENTRATED_IN_ONE_SESSION`.)*
- **Giả định tạm, cần xác nhận:** Khi `scope` của bộ xếp tự động là `morning` hoặc `afternoon`, hệ thống giữ nguyên các tiết thuộc buổi còn lại và các ô đã khoá (`is_locked = true`).
- **Đợt 3A — Chuẩn tham chiếu TKB số 7:** Giữa `TKB số 7 "CHÍNH THỨC"` và `TKB số 7 "CHỐT (1)"` có **743 ô khác nhau** trên tổng số 1110 ô (cả hai bản đều có 0 xung đột GV). Hệ thống chọn `TKB số 7 "CHÍNH THỨC"` làm chuẩn tham chiếu chính theo yêu cầu.
- **Đợt 3A — Phân công `needs_review` và phạm vi hợp lệ của kết quả xếp:** Có **473** cặp `(lớp, môn)` ổn định (`confident`, 1015 ô — **Nhóm A**) và **64** cặp `needs_review` (95 ô — **Nhóm B**, đổi mã GV giữa các tuần 3–7 hoặc có >1 GV trong cùng tuần như `GDĐP`). Kết quả xếp tự động hiện tại **chỉ hợp lệ về mặt phân công cho Nhóm A**; con số **98.47%** (`1093/1110`) ở lần chạy S4 trước đó bao gồm cả Nhóm B lấy tạm phân công từ TKB tham chiếu và **không được dùng làm bằng chứng cho khả năng học cấu trúc của mô hình**.
- **Đợt 3A-FIX-2 — Kết luận kiểm chứng S4 vs không S4:** Khi **bật S4** (`reference_weight = 5`), tỷ lệ trùng Nhóm A bám theo bất kỳ tham chiếu nào (`TKB 3`: 94.88%, `TKB 4`: 94.88%, `TKB 6`: 95.37%, `TKB 7`: 99.41%) → **Trường hợp (i)**. Khi **tắt S4** (`reference_weight = 0`), mô hình vẫn đạt `OPTIMAL` trong `8.2022s` với `0` lỗi cứng nhưng tỷ lệ trùng Nhóm A chỉ đạt `7.09%–9.06%` → **Trường hợp (iii)** (ràng buộc hiện tại đủ để tìm nghiệm hợp lệ không trùng GV/lớp, chưa đủ để tái tạo cấu trúc đặc thù của TKB thực tế khi không có S4).
- **Đợt 3A — Trọng số chế độ tham chiếu (S4):** `reference_weight` là tham số cấu hình được trên `SolverInput` (mặc định `0` = tắt; khi bật để kiểm chứng S4 dùng `reference_weight = 5` thấp hơn `same_session_penalty = 10`).
- **Đợt 3A — Tên môn và mã GV chưa chuẩn hoá:** Các biến thể (`Toán học CĐ`, `Vật lí CĐ`, `Công nghệ TT`, ...) được giữ nguyên tách biệt với môn gốc; không tự gộp mã GV (liệt kê các cặp nghi trùng ra `teacher_code_suspects.csv` để admin đối chiếu).
- **Đợt 3A — Nguồn 6 file tham chiếu:** `TKB SO 7 - HS (CHOT).pdf` được parse trực tiếp bằng `pdfplumber` qua `grid_parser.py` (37 lớp, 1110 ô, 0 lỗi parse); 5 bản còn lại được trích xuất từ OCR đính kèm qua `ocr_text_to_tables` và kiểm chứng qua `grid_parser.parse_grid_tables` (tất cả đều đạt 37 lớp, 1110 ô, 0 lỗi parse; kiểm chứng ngẫu nhiên `30/30` ô `seed=20261130` khớp 100%).

## 12. Quy tắc nghiệp vụ (Đợt 3B — Rút từ 6 TKB buổi sáng thật)

### Quy tắc được chấp nhận (100% tuân thủ trên cả 6 tham chiếu, đã đưa vào mô hình)
1. **Phân công nhiều GV cho cùng `(lớp, môn)` trong tuần:** Thống kê 6 tuần cho thấy `GDĐP` có nhiều hơn 1 GV dạy cùng lớp trong cùng tuần (`TKB 3`: 1 lớp; `TKB 7`: 11 lớp); `TN-HN` có 1 lớp ở `TKB 5`. Đã bổ sung bảng `assignment_teacher_splits` và hỗ trợ `SolverAssignment.periods_per_week` trong `cpsat.py`.
2. **`Q1_max_2_per_day` (0 vi phạm / 6 file):** Mỗi `(lớp, môn)` tối đa 2 tiết/ngày (`enforce_max_2_same_subject_per_day=True`).
3. **`Q1_max_2_consecutive_same_subj` (0 vi phạm / 6 file):** Không có quá 2 tiết liên tiếp cùng môn.
4. **`Q2_GDTC_not_p5` (0 vi phạm / 6 file):** Môn `GDTC` không bao giờ xếp ở tiết 5 (`forbidden_subject_periods`).
5. **`Q3_teacher_max_5_per_day` (0 vi phạm / 6 file):** GV dạy tối đa 5 tiết/ngày buổi sáng.
6. **`Q3_teacher_max_30_per_week` (0 vi phạm / 6 file):** GV dạy tối đa 30 tiết/tuần buổi sáng.
7. **`Q4_saturday_is_school_day` (0 vi phạm / 6 file):** Thứ 7 học bình thường (185 ô/tuần).
8. **`Q5_class_5_periods_per_day` & `Q5_class_no_gaps` (0 vi phạm / 6 file):** Mỗi lớp học kín 5 tiết/ngày, không có tiết trống buổi sáng.

### Quy tắc ở trạng thái `cần_xác_nhận` (chưa đưa vào mô hình)
- `Q1_double_must_be_consecutive` (vi phạm: `[6, 0, 7, 0, 2, 1]`): 2 tiết cùng môn trong ngày có bắt buộc phải xếp liền nhau không?
- `Q2_GDQP_not_p5` (vi phạm: `[8, 11, 11, 10, 12, 10]`): `GDQP` vẫn xuất hiện ở tiết 5 — có cần hạn chế như `GDTC` không?
- `Q2_GDTC_not_p1` (vi phạm: `[20, 21, 19, 22, 22, 23]`): `GDTC` có được xếp tiết 1 không?
- `Q3_teacher_max_4_per_day` (vi phạm: `[1, 0, 1, 0, 0, 0]`, ngoại lệ chỉ ở `TKB 3` & `5` do `TN-HN` Thứ 2 Tiết 1): GV có giới hạn tối đa 4 tiết/ngày buổi sáng không?
- `Q3_teacher_max_1_gap` (vi phạm: `[1, 0, 0, 0, 0, 0]`): Có cần giới hạn tối đa 1 tiết trống/ngày cho GV không?

### Định nghĩa chính thức & đo lường `max_consecutive` (Đợt 4-FIX & Đợt 4-CLOSE)
- **Trạng thái mặc định (A7):** Giữ **mặc định tắt** (chờ nhà trường xác nhận nếu muốn bật ngưỡng cứng/mềm `3` hoặc `4`; không thay đổi giá trị mặc định trong `system_settings`).
- **Đối tượng:** GV (không phải lớp). Một GV được tính "liên tiếp" khi dạy các tiết kế tiếp nhau trong cùng một buổi, không xét giữa các buổi.
- **Tiết trống:** Không tính là liên tiếp; bất kỳ tiết trống nào trong khoảng đều cắt chuỗi.
- **Trùng lớp:** Nếu GV dạy nhiều lớp trong cùng một tiết (ngoại lệ **A2**), chỉ tính là **1 tiết** (`slot_active`).
- **Kết quả đo lại trên 6 tham chiếu theo định nghĩa mới:**
  - `max_consecutive = 3`: **0/6 tuần** đạt (số lần `(GV, ngày)` vượt ngưỡng: `[50, 46, 54, 51, 48, 51]`).
  - `max_consecutive = 4`: **4/6 tuần** đạt (vi phạm: `[1, 0, 1, 0, 0, 0]`, chỉ ở `TKB 3` và `TKB 5`).
  - `max_consecutive = 5`: **6/6 tuần** đạt (`[0, 0, 0, 0, 0, 0]`) — **lưu ý:** `k = 5` không có ý nghĩa kiểm chứng vì mỗi buổi sáng chỉ có tối đa 5 tiết, nên **không dùng `k = 5` làm bằng chứng**. Phù hợp **A7**, hệ thống giữ mặc định tắt.
  - **Test kiểm chứng định nghĩa:** `test_max_consecutive_3_in_session_triggers_warning`, `test_max_consecutive_broken_by_gap_no_warning`, `test_max_consecutive_across_lunch_not_counted`, `test_max_consecutive_a2_multi_class_same_slot_counted_once` (`backend/tests/unit/test_dot4_fix_consecutive_and_a2.py`).

### Quyết định đã chốt từ nhà trường (Đợt 4 — A1–A12, kèm mã test)
- **A1.** Phân công `(lớp, môn, tuần)` có thể thay đổi bất kỳ lúc nào; riêng môn `TN-HN` GV có thể thay đổi mọi lúc. — *Test:* `test_A1_weekly_assignment_isolated_between_weeks`.
- **A2.** Được phép một GV dạy đồng thời nhiều lớp **chỉ khi** môn có `allow_multi_class_same_slot = true` (hoặc ghi đè theo tuần qua `school_week_rules` `allow_multi_class_same_slot_overrides`) **và** ở đúng ô `(Thứ 2, tiết 1)`, dùng chung hàm `is_a2_multi_class_allowed`. — *Test:* `test_A2_multi_class_allowed_only_mon_p1_and_with_flag`, `test_A2_weekly_override_via_school_week_rules_and_two_path_parity`, `test_A2_solver_and_conflict_checker_identical_decisions`.
- **A3.** Hoạt động ngoài trời toàn trường không do bộ giải quyết định; thêm sau qua `school_events` (`block_auto=true`), rồi chạy `repair`. — *Test:* `test_A3_blocking_event_and_repair_only_moves_affected`.
- **A4.** Môn có `auto_schedule = false` (`GDTC`, `GDQP` — *chờ xác nhận*) không do bộ giải đặt; admin xếp tay và khoá trước khi chạy; thiếu sẽ báo `"thiếu tiết xếp tay"`. — *Test:* `test_A4_non_auto_subject_requires_manual_lock`.
- **A5.** Không có quy tắc phân bố tiết môn trong tuần; chỉ yêu cầu tổng số tiết `(lớp, môn, tuần)` được đáp ứng. — *Test:* `test_A5_no_distribution_rule_3_periods_same_day_valid`.
- **A6.** Số tiết `(lớp, môn, tuần)` cấu hình theo khối/lớp/tuần qua `school_week_class_requirements`, có thao tác sao chép từ tuần trước. — *Test:* `test_A6_copy_requirements_from_previous_week`.
- **A7.** Không có giới hạn tiết liên tiếp cứng; cấu hình theo GV và tuần (`teacher_week_rules`), mặc định tắt. — *Test:* `test_A7_teacher_week_rule_consecutive_off_by_default`.
- **A8.** Một `(lớp, môn, tuần)` có thể có nhiều GV (`school_week_assignments`), mỗi GV có `periods_quota` (hoặc `NULL` = không giới hạn). — *Test:* `test_A8_multi_teacher_quotas_2_and_3_for_5_periods`.
- **A9.** Lưới buổi sáng có thể có ô trống (`allow_empty_morning_slots=true`), chỉ yêu cầu tổng yêu cầu ≤ sức chứa. — *Test:* `test_A9_empty_slots_allowed_and_over_capacity_rejected`.
- **A10.** Buổi chiều là danh sách `afternoon_requests` theo tuần, đặt vào ô trống buổi chiều (hỗ trợ `block_size = 2`), tính tổng tiết ngày cả sáng lẫn chiều. — *Test:* `test_A10_afternoon_block_2_and_separate_makeup_extra`.
- **A11.** *(Chờ nhà trường xác nhận — xem `docs/blockers.md` mục 6)* Định mức và miễn giảm GV chưa xác định; dùng giá trị demo.
- **A12.** *(Chờ nhà trường xác nhận — xem `docs/blockers.md` mục 6)* "2 môn năng khiếu/phụ" được hiểu là `GDTC` và `GDQP`.


