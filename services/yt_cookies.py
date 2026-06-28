"""YouTube 쿠키(Netscape cookies.txt) 로딩·상태. extractor가 yt-dlp/자막 fetch에 주입하고,
settings 라우트가 /usage 상태 카드에 쓴다. 파일이 없으면 모두 비활성(None/missing)."""
import http.cookiejar
import os
import time
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

import config

KST = ZoneInfo("Asia/Seoul")


def cookies_path() -> str | None:
    """설정된 쿠키 파일이 실제 존재하면 경로, 아니면 None."""
    p = config.YOUTUBE_COOKIES_FILE
    return p if p and os.path.isfile(p) else None


def _load_jar(path: str) -> http.cookiejar.MozillaCookieJar:
    jar = http.cookiejar.MozillaCookieJar(path)
    jar.load(ignore_discard=True, ignore_expires=True)
    return jar


def cookie_opener() -> urllib.request.OpenerDirector | None:
    """쿠키가 있으면 cookiejar를 단 urllib opener, 없거나 파싱 실패면 None."""
    p = cookies_path()
    if not p:
        return None
    try:
        jar = _load_jar(p)
    except (OSError, http.cookiejar.LoadError, UnicodeDecodeError):
        return None
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def cookie_status() -> dict:
    """파일 존재 + 파싱 + .youtube.com 쿠키 최소 만료로 상태 판정. YouTube 미호출.
    state ∈ {ok, expiring, expired, missing, invalid}."""
    p = config.YOUTUBE_COOKIES_FILE
    base = {"path": p, "configured": bool(p), "exists": False,
            "mtime_kst": None, "expiry_kst": None}
    if not p or not os.path.isfile(p):
        return {**base, "state": "missing"}
    try:
        jar = _load_jar(p)
    except (OSError, http.cookiejar.LoadError, UnicodeDecodeError):
        return {**base, "exists": True, "state": "invalid"}
    mtime_kst = datetime.fromtimestamp(os.path.getmtime(p), KST).strftime("%Y-%m-%d %H:%M")
    expiries = [c.expires for c in jar
                if c.expires and "youtube.com" in (c.domain or "")]
    if not expiries:  # 세션 쿠키만 — 만료 정보 없음
        return {**base, "exists": True, "mtime_kst": mtime_kst, "state": "ok"}
    earliest = min(expiries)
    now = time.time()
    expiry_kst = datetime.fromtimestamp(earliest, KST).strftime("%Y-%m-%d")
    if earliest < now:
        state = "expired"
    elif earliest < now + 7 * 86400:
        state = "expiring"
    else:
        state = "ok"
    return {**base, "exists": True, "mtime_kst": mtime_kst,
            "expiry_kst": expiry_kst, "state": state}
