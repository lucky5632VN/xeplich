from collections import defaultdict, deque
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
import math


class LoginRateLimiter:
    """Bộ giới hạn số lần đăng nhập sai trong bộ nhớ (giải pháp tạm, chỉ dùng 1 worker).

    Áp dụng đồng thời 2 ngưỡng trong cửa sổ trượt 15 phút:
    - Tối đa 5 lần sai cho mỗi cặp (IP, username).
    - Tối đa 100 lần sai cho mỗi IP.
    """

    def __init__(
        self,
        *,
        max_pair_attempts: int = 5,
        max_ip_attempts: int = 100,
        window_minutes: int = 15,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.max_pair_attempts = max_pair_attempts
        self.max_ip_attempts = max_ip_attempts
        self.window = timedelta(minutes=window_minutes)
        self._clock: Callable[[], datetime] = clock or (lambda: datetime.now(timezone.utc))
        self._pair_failures: dict[tuple[str, str], deque[datetime]] = defaultdict(deque)
        self._ip_failures: dict[str, deque[datetime]] = defaultdict(deque)

    def set_clock(self, clock: Callable[[], datetime]) -> None:
        """Thay thế hàm lấy thời gian (phục vụ unit/integration test không cần sleep)."""
        self._clock = clock

    def reset(self) -> None:
        """Xoá toàn bộ bộ đếm hiện tại."""
        self._pair_failures.clear()
        self._ip_failures.clear()

    @property
    def pair_key_count(self) -> int:
        return len(self._pair_failures)

    @property
    def ip_key_count(self) -> int:
        return len(self._ip_failures)

    def _prune_deque(self, timestamps: deque[datetime], current_time: datetime) -> None:
        cutoff = current_time - self.window
        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()

    def _cleanup_expired_keys(self, current_time: datetime) -> None:
        """Xoá timestamp hết cửa sổ và xoá các key rỗng để tránh rò rỉ bộ nhớ."""
        for key in list(self._pair_failures.keys()):
            queue = self._pair_failures[key]
            self._prune_deque(queue, current_time)
            if not queue:
                del self._pair_failures[key]

        for ip_key in list(self._ip_failures.keys()):
            queue = self._ip_failures[ip_key]
            self._prune_deque(queue, current_time)
            if not queue:
                del self._ip_failures[ip_key]

    def get_retry_after_seconds(
        self,
        ip: str,
        username: str,
        *,
        now: datetime | None = None,
    ) -> int | None:
        """Trả về số giây cần chờ (Retry-After) nếu đang vượt ngưỡng, hoặc None nếu hợp lệ."""
        current_time = now or self._clock()
        pair_key = (ip, username)
        retry_candidates: list[int] = []

        pair_queue = self._pair_failures.get(pair_key)
        if pair_queue is not None:
            self._prune_deque(pair_queue, current_time)
            if not pair_queue:
                del self._pair_failures[pair_key]
            elif len(pair_queue) >= self.max_pair_attempts:
                remaining = (pair_queue[0] + self.window - current_time).total_seconds()
                retry_candidates.append(max(1, math.ceil(remaining)))

        ip_queue = self._ip_failures.get(ip)
        if ip_queue is not None:
            self._prune_deque(ip_queue, current_time)
            if not ip_queue:
                del self._ip_failures[ip]
            elif len(ip_queue) >= self.max_ip_attempts:
                remaining = (ip_queue[0] + self.window - current_time).total_seconds()
                retry_candidates.append(max(1, math.ceil(remaining)))

        if not retry_candidates:
            return None
        return max(retry_candidates)

    def is_limited(self, ip: str, username: str, *, now: datetime | None = None) -> bool:
        """Kiểm tra xem cặp (IP, username) hoặc IP đã vượt ngưỡng giới hạn hay chưa."""
        return self.get_retry_after_seconds(ip, username, now=now) is not None

    def record_failure(self, ip: str, username: str, *, now: datetime | None = None) -> None:
        """Dọn các key đã hết hạn, rồi ghi nhận một lần đăng nhập thất bại."""
        current_time = now or self._clock()
        self._cleanup_expired_keys(current_time)

        self._pair_failures[(ip, username)].append(current_time)
        self._ip_failures[ip].append(current_time)


login_rate_limiter = LoginRateLimiter()
