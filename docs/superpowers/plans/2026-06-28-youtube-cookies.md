# YouTube 쿠키 인증 + 차단 내성 + 상태 진단 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** YouTube 추출의 봇 차단(429/Video unavailable)을 쿠키 인증으로 근본 해소하고, 남는 일시 차단에 백오프·명확한 메시지로 대응하며, 쿠키 설정 상태를 `/usage`에서 가시화한다.

**Architecture:** 쿠키 로직을 신규 `services/yt_cookies.py`에 모아 `extractor.py`(yt-dlp 옵션·자막 fetch 주입, 차단 에러 변환)와 `routers/settings.py`(상태 카드)가 공유한다. `task_queue.py`의 즉시 재시도에 백오프를 추가한다.

**Tech Stack:** Python 3.13, yt-dlp, FastAPI, Jinja2, aiosqlite, pytest + httpx(ASGITransport). `http.cookiejar.MozillaCookieJar`로 Netscape cookies.txt 처리.

## Global Constraints

- 쿠키 파일 기본 경로 `/data/cookies.txt` (컨테이너; 이미 `./data:/data` 마운트됨). **파일이 없으면 쿠키 비활성** — 추출은 기존대로 진행, 크래시 없음.
- `cookie_status()`는 **YouTube를 호출하지 않는다** — 파일 존재 + 파싱 + 만료 시각만으로 판정.
- 차단 에러 메시지 변환은 시그니처 매칭: `"HTTP Error 429"`, `"Too Many Requests"`, `"Sign in to confirm"`, `"confirm you're not a bot"`. 그 외 에러(예: `"Video unavailable"`)는 원본 그대로 전달.
- 재시도 루프를 extractor에 추가하지 않는다(yt-dlp 내장 `extractor_retries`가 429 백오프 담당, task_queue가 작업 단위 재시도 담당 — 곱셈 방지).
- 테스트는 기존 패턴: 라우트는 `AsyncClient(transport=ASGITransport(app=app))` + `patch("routers.<mod>.<fn>")`. 순수 함수는 직접 호출 + `monkeypatch`.
- Netscape cookies.txt는 `# Netscape HTTP Cookie File` 매직 헤더로 시작해야 `MozillaCookieJar.load`가 수락한다(테스트 픽스처에 포함).

---

### Task 1: `services/yt_cookies.py` + config 상수 + docker-compose env

**Files:**
- Create: `services/yt_cookies.py`
- Modify: `config.py` (상수 3개)
- Modify: `docker-compose.yml` (liby env 1줄)
- Test: `tests/test_yt_cookies.py`

**Interfaces:**
- Produces:
  - `cookies_path() -> str | None`
  - `cookie_opener() -> urllib.request.OpenerDirector | None`
  - `cookie_status() -> dict`  # keys: state, path, configured, exists, mtime_kst, expiry_kst
  - `config.YOUTUBE_COOKIES_FILE: str`, `config.YOUTUBE_RETRY_ATTEMPTS: int`, `config.TASK_RETRY_BACKOFF_SEC: float`

- [ ] **Step 1: 실패 테스트 작성** — `tests/test_yt_cookies.py`

```python
import time
import pytest
import config
from services import yt_cookies

_HEADER = "# Netscape HTTP Cookie File\n"


def _write_cookies(path, expiry: int):
    # 도메인 \t flag \t path \t secure \t expiry \t name \t value
    path.write_text(
        _HEADER + f".youtube.com\tTRUE\t/\tTRUE\t{expiry}\tLOGIN_INFO\tabc123\n",
        encoding="utf-8",
    )


def test_cookies_path_none_when_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(tmp_path / "nope.txt"))
    assert yt_cookies.cookies_path() is None


def test_cookies_path_returns_path_when_present(monkeypatch, tmp_path):
    p = tmp_path / "cookies.txt"
    _write_cookies(p, int(time.time()) + 99999)
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(p))
    assert yt_cookies.cookies_path() == str(p)


def test_cookie_opener_none_without_file(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(tmp_path / "nope.txt"))
    assert yt_cookies.cookie_opener() is None


def test_cookie_opener_built_when_present(monkeypatch, tmp_path):
    p = tmp_path / "cookies.txt"
    _write_cookies(p, int(time.time()) + 99999)
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(p))
    assert yt_cookies.cookie_opener() is not None


def test_status_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(tmp_path / "nope.txt"))
    s = yt_cookies.cookie_status()
    assert s["state"] == "missing"
    assert s["exists"] is False


def test_status_ok(monkeypatch, tmp_path):
    p = tmp_path / "cookies.txt"
    _write_cookies(p, int(time.time()) + 30 * 86400)
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(p))
    s = yt_cookies.cookie_status()
    assert s["state"] == "ok"
    assert s["expiry_kst"] is not None
    assert s["mtime_kst"] is not None


def test_status_expiring(monkeypatch, tmp_path):
    p = tmp_path / "cookies.txt"
    _write_cookies(p, int(time.time()) + 3 * 86400)
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(p))
    assert yt_cookies.cookie_status()["state"] == "expiring"


def test_status_expired(monkeypatch, tmp_path):
    p = tmp_path / "cookies.txt"
    _write_cookies(p, int(time.time()) - 86400)
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(p))
    assert yt_cookies.cookie_status()["state"] == "expired"


def test_status_invalid(monkeypatch, tmp_path):
    p = tmp_path / "cookies.txt"
    p.write_text("이건 쿠키 파일이 아님\n", encoding="utf-8")  # 매직 헤더 없음
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(p))
    assert yt_cookies.cookie_status()["state"] == "invalid"
```

- [ ] **Step 2: 실패 확인**

Run: `python -m pytest tests/test_yt_cookies.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'services.yt_cookies'`

- [ ] **Step 3a: config 상수 추가** — `config.py`의 `DB_PATH` 줄 아래에

```python
# YouTube 추출 쿠키(차단 우회). 컨테이너는 /data 마운트 안. 파일 없으면 비활성.
YOUTUBE_COOKIES_FILE: str = os.getenv("YOUTUBE_COOKIES_FILE", "/data/cookies.txt")
YOUTUBE_RETRY_ATTEMPTS: int = int(os.getenv("YOUTUBE_RETRY_ATTEMPTS", "3"))
TASK_RETRY_BACKOFF_SEC: float = float(os.getenv("TASK_RETRY_BACKOFF_SEC", "8"))
```

- [ ] **Step 3b: `services/yt_cookies.py` 생성**

```python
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
    except (OSError, http.cookiejar.LoadError):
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
    except (OSError, http.cookiejar.LoadError):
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
```

- [ ] **Step 3c: `docker-compose.yml` — liby `environment:`에 1줄 추가** (`VAULT_PATH: /data/vault` 아래)

```yaml
      YOUTUBE_COOKIES_FILE: ${YOUTUBE_COOKIES_FILE:-/data/cookies.txt}
```

- [ ] **Step 4: 통과 확인**

Run: `python -m pytest tests/test_yt_cookies.py -v`
Expected: PASS (9 passed)

- [ ] **Step 5: 커밋**

```bash
git add services/yt_cookies.py tests/test_yt_cookies.py config.py docker-compose.yml
git commit -m "feat(youtube): 쿠키 로딩·상태 모듈 + config 상수 + compose env"
```

---

### Task 2: extractor 쿠키 주입 + ydl_opts 통합 + 차단 에러 변환

**Files:**
- Modify: `services/extractor.py`
- Test: `tests/test_extractor.py` (추가)

**Interfaces:**
- Consumes: `cookies_path`, `cookie_opener` (Task 1), `config.YOUTUBE_RETRY_ATTEMPTS`
- Produces: `_ydl_opts(**extra) -> dict`, `_urlopen(req, timeout=30)`, `class YouTubeBlockedError(RuntimeError)`, `_translate_block(e) -> Exception`

- [ ] **Step 1: 실패 테스트 작성** — `tests/test_extractor.py` 끝에 추가

```python
def test_ydl_opts_includes_retries_and_no_cookie_by_default(monkeypatch):
    import config
    from services import extractor
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", "/no/such/cookies.txt")
    opts = extractor._ydl_opts()
    assert opts["skip_download"] is True
    assert opts["extractor_retries"] == config.YOUTUBE_RETRY_ATTEMPTS
    assert "cookiefile" not in opts


def test_ydl_opts_adds_cookiefile_when_present(monkeypatch, tmp_path):
    import config
    from services import extractor
    p = tmp_path / "cookies.txt"
    p.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(p))
    opts = extractor._ydl_opts(extract_flat=True)
    assert opts["cookiefile"] == str(p)
    assert opts["extract_flat"] is True


def test_translate_block_maps_429_signatures():
    from services.extractor import _translate_block, YouTubeBlockedError
    for msg in ["HTTP Error 429: Too Many Requests",
                "ERROR: [youtube] x: Sign in to confirm you're not a bot"]:
        out = _translate_block(Exception(msg))
        assert isinstance(out, YouTubeBlockedError)
        assert "cookies.txt" in str(out)


def test_translate_block_passes_through_other_errors():
    from services.extractor import _translate_block
    orig = Exception("ERROR: [youtube] x: Video unavailable")
    assert _translate_block(orig) is orig
```

- [ ] **Step 2: 실패 확인**

Run: `python -m pytest tests/test_extractor.py -k "ydl_opts or translate_block" -v`
Expected: FAIL — `AttributeError: module 'services.extractor' has no attribute '_ydl_opts'`

- [ ] **Step 3a: import + 헬퍼 추가** — `services/extractor.py` 상단(`import yt_dlp` 아래)에

```python
import config
from services.yt_cookies import cookies_path, cookie_opener


class YouTubeBlockedError(RuntimeError):
    """YouTube가 rate-limit/봇 차단으로 추출을 막은 경우."""


_BLOCK_SIGNS = ("HTTP Error 429", "Too Many Requests",
                "Sign in to confirm", "confirm you're not a bot")


def _translate_block(e: Exception) -> Exception:
    """차단 시그니처면 YouTubeBlockedError(한국어 안내)로, 아니면 원본 그대로."""
    msg = str(e)
    if any(s in msg for s in _BLOCK_SIGNS):
        hint = "쿠키 미설정" if cookies_path() is None else "쿠키 만료 가능성"
        return YouTubeBlockedError(
            f"YouTube가 요청을 차단/제한했습니다({hint}). "
            f"data/cookies.txt를 설정/갱신하거나 잠시 후 다시 시도하세요."
        )
    return e


def _ydl_opts(**extra) -> dict:
    """공용 yt-dlp 옵션. 쿠키 있으면 cookiefile 주입, 429는 yt-dlp 내장 재시도."""
    opts = {
        "skip_download": True, "quiet": True, "no_warnings": True,
        "extractor_retries": config.YOUTUBE_RETRY_ATTEMPTS,
    }
    cp = cookies_path()
    if cp:
        opts["cookiefile"] = cp
    opts.update(extra)
    return opts


def _urlopen(req, timeout: int = 30):
    """쿠키 opener가 있으면 그것으로, 없으면 기본 urlopen으로 요청."""
    opener = cookie_opener()
    return opener.open(req, timeout=timeout) if opener else urllib.request.urlopen(req, timeout=timeout)
```

- [ ] **Step 3b: `_fetch_transcript_sync` 교체** (현재 66~98행)

```python
def _fetch_transcript_sync(video_id: str) -> str:
    try:
        with yt_dlp.YoutubeDL(_ydl_opts()) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)

        subs = info.get("subtitles", {})
        auto_subs = info.get("automatic_captions", {})

        chosen = None
        for lang in ["ko", "en"]:
            if lang in subs:
                chosen = subs[lang]
                break
            if lang in auto_subs:
                chosen = auto_subs[lang]
                break

        if not chosen:
            raise ValueError(f"트랜스크립트를 찾을 수 없습니다: {video_id}")

        j3 = next((s for s in chosen if s.get("ext") == "json3"), chosen[0])
        req = urllib.request.Request(j3["url"], headers={"User-Agent": "Mozilla/5.0"})
        with _urlopen(req) as resp:
            raw = resp.read().decode("utf-8")
    except ValueError:
        raise
    except Exception as e:
        translated = _translate_block(e)
        if translated is e:
            raise
        raise translated from e

    data = json.loads(raw)
    texts = [
        seg.get("utf8", "").strip()
        for ev in data.get("events", [])
        for seg in ev.get("segs", [])
        if seg.get("utf8", "").strip() not in ("", "\n")
    ]
    return " ".join(texts)
```

- [ ] **Step 3c: `_fetch_full_sync` 교체** (현재 138~170행)

```python
def _fetch_full_sync(video_id: str) -> dict:
    try:
        with yt_dlp.YoutubeDL(_ydl_opts()) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)

        native_chapters = _parse_native_chapters(info.get("chapters"))

        subs = info.get("subtitles", {})
        auto_subs = info.get("automatic_captions", {})
        chosen = None
        for lang in ["ko", "en"]:
            if lang in subs:
                chosen = subs[lang]
                break
            if lang in auto_subs:
                chosen = auto_subs[lang]
                break
        if not chosen:
            raise ValueError(f"트랜스크립트를 찾을 수 없습니다: {video_id}")

        j3 = next((s for s in chosen if s.get("ext") == "json3"), chosen[0])
        req = urllib.request.Request(j3["url"], headers={"User-Agent": "Mozilla/5.0"})
        with _urlopen(req) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except ValueError:
        raise
    except Exception as e:
        translated = _translate_block(e)
        if translated is e:
            raise
        raise translated from e

    segments = _build_segments(data)
    text = " ".join(s["text"] for s in segments)
    return {
        "text": text,
        "video_id": video_id,
        "native_chapters": native_chapters,
        "segments": segments,
    }
```

- [ ] **Step 3d: `_fetch_youtube_title_sync` 옵션 교체** (현재 178~186행)

`opts = {...}` 줄을 `_ydl_opts(extract_flat=True)`로:
```python
def _fetch_youtube_title_sync(url: str) -> str | None:
    """yt-dlp 메타데이터로 영상 제목만 가져온다(빠름). 실패 시 None."""
    try:
        with yt_dlp.YoutubeDL(_ydl_opts(extract_flat=True)) as ydl:
            info = ydl.extract_info(url, download=False, process=False)
        return info.get("title")
    except Exception:
        return None
```

- [ ] **Step 4: 통과 확인 (신규 + 기존 extractor 테스트 회귀)**

Run: `python -m pytest tests/test_extractor.py -v`
Expected: PASS — 신규 4개 + 기존(`test_extract_youtube_returns_text_and_video_id` 포함) 모두. 기존 테스트는 `cookies_path()`가 `/data/cookies.txt` 부재로 None이라 `_urlopen`이 패치된 `urllib.request.urlopen`으로 폴백 → 그대로 통과.

- [ ] **Step 5: 커밋**

```bash
git add services/extractor.py tests/test_extractor.py
git commit -m "feat(youtube): yt-dlp 쿠키 주입 + 옵션 통합 + 429 차단 에러 변환"
```

---

### Task 3: task_queue 재시도 백오프

**Files:**
- Modify: `services/task_queue.py`
- Test: `tests/test_task_queue_persistence.py` (픽스처 1줄 + 테스트 1개 추가)

**Interfaces:**
- Consumes: `config.TASK_RETRY_BACKOFF_SEC` (Task 1)
- Produces: `async def _retry_backoff(attempts: int) -> None`

- [ ] **Step 1: 실패 테스트 작성 + 픽스처 보정** — `tests/test_task_queue_persistence.py`

`_isolated` 픽스처(13~20행)의 `tq._reset_for_tests()` 직전에 백오프 0 주입 추가:
```python
    monkeypatch.setattr("config.DB_PATH", db_path)
    monkeypatch.setattr("config.TASK_RETRY_BACKOFF_SEC", 0)   # 추가: 워커 테스트 속도 보존
    tq._reset_for_tests()
```

파일 끝에 백오프 단위 테스트 추가:
```python
@pytest.mark.asyncio
async def test_retry_backoff_sleeps_configured_seconds(monkeypatch):
    monkeypatch.setattr("config.TASK_RETRY_BACKOFF_SEC", 3.5)
    slept = []

    async def fake_sleep(d):
        slept.append(d)

    monkeypatch.setattr(tq.asyncio, "sleep", fake_sleep)
    await tq._retry_backoff(1)
    assert slept == [3.5]
```

- [ ] **Step 2: 실패 확인**

Run: `python -m pytest tests/test_task_queue_persistence.py::test_retry_backoff_sleeps_configured_seconds -v`
Expected: FAIL — `AttributeError: module 'services.task_queue' has no attribute '_retry_backoff'`

- [ ] **Step 3a: `_retry_backoff` 헬퍼 추가** — `services/task_queue.py`의 `run_worker` 정의 위에

```python
async def _retry_backoff(attempts: int) -> None:
    """자동 재시도 전 대기. 429/일시 차단이 즉시 재시도로 또 막히는 것을 방지."""
    await asyncio.sleep(config.TASK_RETRY_BACKOFF_SEC)
```

(`import config`가 이미 task_queue.py 상단에 있는지 확인 — 없으면 추가.)

- [ ] **Step 3b: 워커 재시도 분기에 백오프 호출** — `run_worker`의 재시도 블록(현재 158~165행)

`task.status = "queued"` 위에 `await _retry_backoff(task.attempts)` 삽입:
```python
            if task.attempts < MAX_ATTEMPTS and persisted:
                # 자동 재시도 — 백오프 후 다시 큐에 넣음. attempts는 보존(다음 진입 시 +1).
                await _retry_backoff(task.attempts)
                task.status = "queued"
                task.progress = "재시도 대기 중..."
                if persisted:
                    await _save_task(task)
                await _queue.put((task, None))
            else:
                task.status = "error"
```

- [ ] **Step 4: 통과 확인 (신규 + 기존 워커 테스트 회귀)**

Run: `python -m pytest tests/test_task_queue_persistence.py -v`
Expected: PASS — 신규 백오프 테스트 + 기존(`test_worker_retries_once_on_failure` 등) 모두. 기존 워커 테스트는 픽스처가 백오프 0으로 두어 즉시 진행.

- [ ] **Step 5: 커밋**

```bash
git add services/task_queue.py tests/test_task_queue_persistence.py
git commit -m "feat(queue): 자동 재시도 전 백오프(429 즉시 재시도 방지)"
```

---

### Task 4: 쿠키 상태 카드 — /usage

**Files:**
- Modify: `routers/settings.py`
- Modify: `templates/usage.html`
- Test: `tests/test_routes_partials.py` (추가)

**Interfaces:**
- Consumes: `cookie_status` (Task 1)
- Produces: `/api/settings/usage` 응답에 쿠키 상태 카드 렌더

- [ ] **Step 1: 실패 테스트 작성** — `tests/test_routes_partials.py` 끝에 추가

`patch`, `AsyncClient`, `ASGITransport`, `config`, `app`는 파일 상단에 이미 import돼 있으므로 재import하지 않는다. `init_db`만 지역 import.

```python
@pytest.mark.asyncio
async def test_usage_renders_cookie_status_missing(monkeypatch, tmp_path):
    from models import init_db
    db = str(tmp_path / "u.db")
    await init_db(db)
    monkeypatch.setattr(config, "DB_PATH", db)
    missing = {"state": "missing", "path": "/data/cookies.txt", "configured": True,
               "exists": False, "mtime_kst": None, "expiry_kst": None}
    with patch("routers.settings.cookie_status", return_value=missing):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/api/settings/usage")
    assert resp.status_code == 200
    assert "YouTube 쿠키" in resp.text
    assert "미설정" in resp.text


@pytest.mark.asyncio
async def test_usage_renders_cookie_status_ok(monkeypatch, tmp_path):
    from models import init_db
    db = str(tmp_path / "u2.db")
    await init_db(db)
    monkeypatch.setattr(config, "DB_PATH", db)
    ok = {"state": "ok", "path": "/data/cookies.txt", "configured": True,
          "exists": True, "mtime_kst": "2026-06-28 10:00", "expiry_kst": "2026-12-31"}
    with patch("routers.settings.cookie_status", return_value=ok):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/api/settings/usage")
    assert resp.status_code == 200
    assert "2026-12-31" in resp.text   # 만료일 표시
```

- [ ] **Step 2: 실패 확인**

Run: `python -m pytest tests/test_routes_partials.py -k cookie_status -v`
Expected: FAIL — `AttributeError: <module 'routers.settings'> does not have the attribute 'cookie_status'` (patch 대상 없음)

- [ ] **Step 3a: `routers/settings.py` — import + 컨텍스트 전달**

파일 상단 import에 추가:
```python
from services.yt_cookies import cookie_status
```

`usage_report`의 `return templates.TemplateResponse(...)` 컨텍스트 dict에 `cookie_status` 추가 (마지막 `"monthly_max": monthly_max,` 뒤):
```python
            "monthly_max": monthly_max,
            "cookie_status": cookie_status(),
```

- [ ] **Step 3b: `templates/usage.html` — 상태 카드** (`<header>...</header>` 닫힘 뒤, 본문 시작 부분에)

```html
{% if cookie_status %}
{% set cs = cookie_status %}
<div class="max-w-5xl mx-auto px-5 pt-4">
  <div class="rounded-xl border px-4 py-3 text-[13px] flex items-center gap-2
    {% if cs.state in ['missing','expired','invalid'] %}border-red-300 bg-red-50 text-red-700 dark:border-red-800 dark:bg-red-900/20 dark:text-red-400
    {% elif cs.state == 'expiring' %}border-yellow-300 bg-yellow-50 text-yellow-700 dark:border-yellow-800 dark:bg-yellow-900/20 dark:text-yellow-400
    {% else %}border-line-3 bg-card text-ink-3{% endif %}">
    <span class="font-semibold">YouTube 쿠키</span>
    {% if cs.state == 'ok' %}
      <span>✅ 설정됨 — 만료 {{ cs.expiry_kst or '세션' }} (수정 {{ cs.mtime_kst }})</span>
    {% elif cs.state == 'expiring' %}
      <span>⚠️ 곧 만료 — {{ cs.expiry_kst }}. 차단 전에 다시 export 권장</span>
    {% elif cs.state == 'expired' %}
      <span>⛔ 만료됨 — 브라우저에서 cookies.txt를 다시 export 하세요</span>
    {% elif cs.state == 'invalid' %}
      <span>⚠️ 파일을 읽을 수 없음 — Netscape cookies.txt 형식 확인</span>
    {% else %}
      <span>⚠️ 미설정 — 차단 위험. data/cookies.txt를 추가하면 YouTube 차단을 줄입니다</span>
    {% endif %}
  </div>
</div>
{% endif %}
```

- [ ] **Step 4: 통과 확인 (신규 + 전체 회귀)**

Run: `python -m pytest tests/test_routes_partials.py -k cookie_status -v`
Then: `python -m pytest -q`
Expected: PASS (신규 2개 + 전체 그린)

- [ ] **Step 5: 커밋**

```bash
git add routers/settings.py templates/usage.html tests/test_routes_partials.py
git commit -m "feat(usage): YouTube 쿠키 상태 카드(설정/만료/미설정 표시)"
```

---

## Self-Review

**Spec coverage:**
- 쿠키 설정(config/compose/경로) → Task 1 ✓
- extractor 쿠키 주입 + ydl_opts 통합 + 자막 fetch 쿠키 → Task 2 ✓
- 429 내장 재시도 + 에러 변환 → Task 2 (`extractor_retries`, `_translate_block`) ✓
- task_queue 백오프 → Task 3 ✓
- 쿠키 상태 진단(/usage) → Task 4 ✓
- 파일 없으면 비활성·크래시 없음 → Task 1 `cookies_path`/`cookie_opener` None 분기 + Task 2 `_ydl_opts` cookiefile 생략 ✓
- YouTube 미호출 상태판정 → Task 1 `cookie_status` ✓

**Placeholder scan:** 모든 step에 실제 코드/명령, TBD 없음 ✓

**Type consistency:**
- `cookies_path`/`cookie_opener`/`cookie_status` — Task 1 정의, Task 2/4에서 동일 사용 ✓
- `_ydl_opts`/`_urlopen`/`_translate_block`/`YouTubeBlockedError` — Task 2 정의·자기 참조 일관 ✓
- `_retry_backoff` — Task 3 정의·호출 일치, `config.TASK_RETRY_BACKOFF_SEC` Task 1에서 정의 ✓
- `cookie_status` dict 키(state/expiry_kst/mtime_kst) — Task 1 반환과 Task 4 템플릿 사용 일치 ✓

**주의(실행자용):** Task 2의 기존 테스트 회귀는 `config.YOUTUBE_COOKIES_FILE` 기본값 `/data/cookies.txt`가 테스트 호스트에 없어 쿠키 비활성으로 떨어지는 것에 의존한다. 만약 호스트에 `/data/cookies.txt`가 실제 존재하는 환경이면 해당 테스트에서 `monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", "/no/such")`로 명시 비활성화할 것.
