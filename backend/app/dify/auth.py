import hashlib
import hmac
import time

from fastapi import HTTPException, Request

SESSION_COOKIE = "yq_agent"
SESSION_TTL_S = 30 * 24 * 3600


def _mac(secret: str, exp: str) -> str:
    return hmac.new(secret.encode("utf-8"), exp.encode("ascii"), hashlib.sha256).hexdigest()


def sign_session(secret: str, now: float) -> str:
    exp = str(int(now) + SESSION_TTL_S)
    return f"{exp}.{_mac(secret, exp)}"


def verify_session(secret: str, token: str | None, now: float) -> bool:
    if not token:
        return False
    exp, sep, mac = token.partition(".")
    if not sep or not exp.isascii() or not exp.isdigit():
        return False
    if not hmac.compare_digest(mac.encode("utf-8"), _mac(secret, exp).encode("ascii")):
        return False
    return now <= int(exp)


class LoginLimiter:
    """Per-IP failure counter: max_fail failures within window_s lock the IP for lock_s."""

    def __init__(self, max_fail: int = 5, window_s: float = 600, lock_s: float = 600):
        self.max_fail = max_fail
        self.window_s = window_s
        self.lock_s = lock_s
        self._fails: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}

    def locked(self, ip: str, now: float) -> bool:
        until = self._locked_until.get(ip)
        if until is None:
            return False
        if now < until:
            return True
        del self._locked_until[ip]
        return False

    def record_failure(self, ip: str, now: float) -> None:
        recent = [t for t in self._fails.get(ip, []) if now - t < self.window_s]
        recent.append(now)
        if len(recent) >= self.max_fail:
            self._locked_until[ip] = now + self.lock_s
            recent = []
        if recent:
            self._fails[ip] = recent
        else:
            self._fails.pop(ip, None)

    def reset(self, ip: str) -> None:
        self._fails.pop(ip, None)
        self._locked_until.pop(ip, None)


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    last = forwarded.split(",")[-1].strip()
    if last:
        return last
    return request.client.host if request.client else "unknown"


def is_https(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "").split(",")[-1].strip().lower()
    return request.url.scheme == "https" or proto == "https"


def require_agent_access(request: Request) -> None:
    state = request.app.state
    if not state.settings.agent_access_code:
        return
    if not verify_session(state.session_secret, request.cookies.get(SESSION_COOKIE), time.time()):
        raise HTTPException(401, "需要访问码")
