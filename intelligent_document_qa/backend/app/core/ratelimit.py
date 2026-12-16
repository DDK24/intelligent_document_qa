"""登录失败限流与请求频率限制（进程内、内存实现，适用于单机部署）。"""
import threading
import time


class FailureLimiter:
    def __init__(self, max_failures: int, window_seconds: int):
        self.max_failures = max_failures
        self.window = window_seconds
        self._data: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> list[float]:
        items = [t for t in self._data.get(key, []) if now - t < self.window]
        if items:
            self._data[key] = items
        else:
            self._data.pop(key, None)
        return items

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._prune(key, time.monotonic())) >= self.max_failures

    def retry_after(self, key: str) -> int:
        with self._lock:
            now = time.monotonic()
            items = self._prune(key, now)
            if len(items) < self.max_failures:
                return 0
            return max(1, int(self.window - (now - items[0])))

    def record_failure(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._prune(key, now)
            self._data.setdefault(key, []).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._data.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


class RequestLimiter:
    """滑动窗口请求频率限制：窗口内超过 max_requests 次即拒绝。

    用于会触发真实外部调用（计费）的接口，例如健康检查的强制刷新。
    """

    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window = window_seconds
        self._data: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            items = [t for t in self._data.get(key, []) if now - t < self.window]
            if len(items) >= self.max_requests:
                self._data[key] = items
                return False
            items.append(now)
            self._data[key] = items
            return True

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
