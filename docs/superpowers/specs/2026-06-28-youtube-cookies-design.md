# YouTube 쿠키 인증 + 차단 내성 + 상태 진단

- 작성일: 2026-06-28
- 상태: 설계 승인 대기

## 1. 배경과 목적

liby의 YouTube 추출(`services/extractor.py`, yt-dlp 기반)이 YouTube의 봇 차단/rate-limit으로
실패한다. 증상: `분석 실패: HTTP Error 429: Too Many Requests`, 심하면 존재하는 영상에도
`Video unavailable`. 라이브 검증 결과 모든 player_client에서 차단되어 client 전환으로는 우회 불가 —
**미인증(쿠키 없는) yt-dlp 요청이 근본 원인**이다. 컨테이너 outbound는 가정용 ISP IP인데도 차단된다.

해결: yt-dlp에 **YouTube 쿠키**를 제공해 로그인된 요청으로 차단을 우회하고, 남는 일시적 429에
**백오프 + 명확한 안내 메시지**로 대응하며, 쿠키 설정 상태를 **`/usage`에서 가시화**한다.

## 2. 범위

- 쿠키 인증 (근본 차단)
- 429/차단 내성 (yt-dlp 내장 재시도 + 에러 메시지 변환 + task_queue 백오프)
- 쿠키 상태 진단 (`/usage` 카드)

비목표(YAGNI): 쿠키 자동 갱신/로그인 자동화, 프록시·VPN 통합, 쿠키 업로드 UI(파일은 사용자가
`./data/`에 직접 둔다), 쿠키 유효성의 라이브 검증(YouTube를 찌르지 않는다).

## 3. 아키텍처

쿠키 관련 로직을 신규 `services/yt_cookies.py` 한 곳에 모아 `extractor.py`(주입)와
`routers/settings.py`(상태 표시)가 공유한다. 추출 경로는 그대로 두고, yt-dlp 옵션 구성과
자막 fetch에 쿠키를 끼운다.

```
config.YOUTUBE_COOKIES_FILE ──> services/yt_cookies.py ──┬──> extractor._ydl_opts() / 자막 fetch
                                                          └──> routers/settings.usage_report() ──> usage.html 카드
```

## 4. 컴포넌트

### 4.1 설정 — `config.py`

```python
YOUTUBE_COOKIES_FILE: str = os.getenv("YOUTUBE_COOKIES_FILE", "/data/cookies.txt")
YOUTUBE_RETRY_ATTEMPTS: int = int(os.getenv("YOUTUBE_RETRY_ATTEMPTS", "3"))   # yt-dlp extractor_retries
TASK_RETRY_BACKOFF_SEC: float = float(os.getenv("TASK_RETRY_BACKOFF_SEC", "8"))
```

- 기본 경로는 이미 마운트된 `/data` 안. **파일이 없으면 쿠키 비활성**(기존 동작 유지).

### 4.2 docker-compose.yml (liby 서비스)

- 새 볼륨 마운트 불필요 (`./data:/data` 이미 존재 → 호스트 `./data/cookies.txt` = 컨테이너 `/data/cookies.txt`).
- liby `environment`에 한 줄 추가:
  ```yaml
  YOUTUBE_COOKIES_FILE: ${YOUTUBE_COOKIES_FILE:-/data/cookies.txt}
  ```

### 4.3 신규 모듈 — `services/yt_cookies.py`

```python
def cookies_path() -> str | None
    # config.YOUTUBE_COOKIES_FILE이 설정돼 있고 파일이 실제 존재하면 경로, 아니면 None.

def cookie_opener() -> urllib.request.OpenerDirector | None
    # cookies_path()가 있으면 MozillaCookieJar를 로드한 opener, 없으면 None.
    # 파싱 실패 시 None (raw 요청으로 폴백, 크래시 없음).

def cookie_status() -> dict
    # {state, path, configured, exists, mtime_kst, expiry_kst}
    # state ∈ {"ok","expiring","expired","missing","invalid"}
    # - missing: 파일 없음
    # - invalid: 파싱 불가
    # - expired: .youtube.com 관련 쿠키 중 가장 이른 만료가 now 이전
    # - expiring: 만료가 now+7일 이내
    # - ok: 그 외
    # YouTube를 호출하지 않는다 — 파일 존재 + 파싱 + 만료 시각만으로 판정.
```

만료 판정: Netscape cookies.txt를 `http.cookiejar.MozillaCookieJar`로 로드 →
`.youtube.com` 도메인 쿠키들의 `expires` 최솟값(0/None=세션쿠키는 제외)을 기준.

### 4.4 extractor 적용 — `services/extractor.py`

- 3곳(`_fetch_transcript_sync`, `_fetch_full_sync`, `_fetch_youtube_title_sync`)에 중복된
  `{"skip_download":True,"quiet":True,"no_warnings":True}` 를 헬퍼로 통합:
  ```python
  def _ydl_opts(**extra) -> dict:
      opts = {
          "skip_download": True, "quiet": True, "no_warnings": True,
          "extractor_retries": config.YOUTUBE_RETRY_ATTEMPTS,  # yt-dlp 내장 429 백오프
      }
      cp = cookies_path()
      if cp:
          opts["cookiefile"] = cp
      opts.update(extra)
      return opts
  ```
  - `_fetch_youtube_title_sync`는 `_ydl_opts(extract_flat=True)` 처럼 호출.
- 자막 json3 fetch(현재 `urllib.request.urlopen(req, ...)`, line 88·160): `cookie_opener()`가
  있으면 `opener.open(req, timeout=30)`, 없으면 기존 `urllib.request.urlopen`.
- **에러 변환**: 추출 호출을 감싸 차단 시그니처를 `YouTubeBlockedError`로 변환.
  ```python
  class YouTubeBlockedError(RuntimeError): ...

  _BLOCK_SIGNS = ("HTTP Error 429", "Too Many Requests",
                  "Sign in to confirm", "confirm you're not a bot")

  def _translate_block(e: Exception) -> Exception:
      msg = str(e)
      if any(s in msg for s in _BLOCK_SIGNS):
          hint = "쿠키 미설정" if cookies_path() is None else "쿠키 만료 가능성"
          return YouTubeBlockedError(
              f"YouTube가 요청을 차단/제한했습니다({hint}). "
              f"data/cookies.txt를 설정/갱신하거나 잠시 후 다시 시도하세요.")
      return e
  ```
  `_fetch_full_sync`/`_fetch_transcript_sync`는 `extract_info`/자막 fetch 예외를 `_translate_block`
  통과 후 재던진다. (`_fetch_youtube_title_sync`는 기존대로 모든 예외를 삼켜 None 반환.)
- **재시도 루프는 extractor에 추가하지 않는다** — yt-dlp 내장 `extractor_retries`가 429 백오프를
  담당하고, task_queue가 작업 단위 재시도를 담당한다(곱셈 방지).

### 4.5 task_queue 백오프 — `services/task_queue.py`

- 현재 실패 시 즉시 재큐(지연 0). 재시도 전에 백오프 추가:
  ```python
  if task.attempts < MAX_ATTEMPTS and persisted:
      await asyncio.sleep(config.TASK_RETRY_BACKOFF_SEC)   # 추가
      task.status = "queued"
      ...
  ```
  - 단일 워커라 이 sleep 동안 큐가 잠시 멈추지만, 개인용 도구 규모에서 허용. MAX_ATTEMPTS=2라
    재시도 1회당 한 번만 대기.

### 4.6 상태 진단 — `routers/settings.py` + `usage.html`

- `usage_report`에서 `cookie_status()` 호출 → 템플릿 컨텍스트에 `cookie_status` 추가.
- `usage.html` 상단(헤더 아래)에 카드 1개:
  - `ok`/`expiring`: `✅ YouTube 쿠키 설정됨 — 만료 {expiry_kst}` (expiring이면 주황 `⚠️ 곧 만료`)
  - `expired`: `⛔ 쿠키 만료 — 브라우저에서 다시 export 필요`
  - `missing`: `⚠️ YouTube 쿠키 미설정 — 차단 위험. data/cookies.txt 추가`
  - `invalid`: `⚠️ 쿠키 파일을 읽을 수 없음 — 형식 확인(Netscape cookies.txt)`

## 5. 운영 — 쿠키 export 방법 (구현 후 사용자 안내)

1. 브라우저에서 youtube.com 로그인.
2. "Get cookies.txt LOCALLY" 같은 확장으로 youtube.com 쿠키를 Netscape 형식으로 export.
   (쿠키 회전으로 무효화되는 것을 피하려면 시크릿 창에서 로그인→export→창 닫기 권장.)
3. 파일을 `C:\Projects\liby\data\cookies.txt`로 저장.
4. liby 컨테이너 재시작 불필요(파일은 런타임에 읽음) — 다만 이미 떠 있던 프로세스가 경로를
   캐시하지 않으므로 다음 분석부터 적용. (환경변수 기본 경로라 재시작도 무해.)

## 6. 테스트

`tests/test_yt_cookies.py`:
- `cookies_path`: 파일 없음 → None; tmp 파일 존재 → 경로 (monkeypatch `config.YOUTUBE_COOKIES_FILE`).
- `cookie_status`: missing(파일 없음) / ok(만료 먼 미래) / expired(과거) / expiring(now+3일) / invalid(쓰레기 내용) 각각.

`tests/test_extractor.py` (기존 파일에 추가):
- `_ydl_opts`: 쿠키 있을 때 `cookiefile` 포함·`extractor_retries` 포함; 쿠키 없을 때 `cookiefile` 키 없음.
- `_translate_block`: 429/"Sign in to confirm" 메시지 → `YouTubeBlockedError`(한국어·cookies.txt 언급);
  일반 메시지("Video unavailable") → 원본 예외 그대로.

`tests/test_task_queue_persistence.py` (또는 신규): 실패한 persisted task가 재큐 전에
`asyncio.sleep(TASK_RETRY_BACKOFF_SEC)`를 호출하는지 (sleep 패치로 호출 인자 검증).

`tests/test_routes_*`: `/api/settings/usage`가 `cookie_status`를 렌더(상태 문자열 노출) — `cookie_status` 패치.

## 7. 변경 파일 요약

신규:
- `services/yt_cookies.py`
- `tests/test_yt_cookies.py`

수정:
- `config.py` — 3개 상수.
- `docker-compose.yml` — liby env 1줄.
- `services/extractor.py` — `_ydl_opts` 통합, 쿠키 주입, `YouTubeBlockedError`/`_translate_block`.
- `services/task_queue.py` — 재시도 전 백오프 sleep.
- `routers/settings.py` — `cookie_status` 전달.
- `templates/usage.html` — 상태 카드.
- 관련 테스트.

## 8. 리스크 / 주의

- **쿠키 회전**: YouTube가 쿠키를 자주 갱신해 export본이 며칠 만에 무효화될 수 있다. 상태 카드의
  만료 표시가 1차 신호지만, 라이브 무효화는 감지 못 한다(차단 메시지로 사용자가 인지).
- **차단 지속**: 쿠키를 넣어도 IP가 강하게 차단된 상태면 한동안 실패할 수 있다(식는 시간 필요).
  메시지가 이를 안내한다.
- 쿠키 파일은 비밀(세션). `data/`는 이미 `.gitignore`(line 27)에 포함되어 미추적이므로
  `data/cookies.txt`는 자동으로 커밋에서 제외된다 — 추가 조치 불필요.
