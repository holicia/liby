import asyncio
import json
import re
import urllib.request
import fitz
import yt_dlp
import config
from services.yt_cookies import cookies_path, cookie_opener


class YouTubeBlockedError(RuntimeError):
    """YouTube가 rate-limit/봇 차단으로 추출을 막은 경우."""


_BLOCK_SIGNS = ("HTTP Error 429", "Too Many Requests", "confirm you're not a bot")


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
        "extractor_retries": config.YOUTUBE_RETRY_ATTEMPTS,  # yt-dlp 기본(3)과 동일 — 429 내장 재시도 명시용
        # 자막만 필요 — 영상 포맷이 없거나(YouTube 포맷 게이팅) 선택 실패해도
        # extract_info가 죽지 않고 subtitles/automatic_captions를 반환하게 한다.
        "ignore_no_formats_error": True,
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


def _extract_video_id(url: str) -> str:
    patterns = [
        r"v=([a-zA-Z0-9_-]{11})",
        r"youtu\.be/([a-zA-Z0-9_-]{11})",
        r"shorts/([a-zA-Z0-9_-]{11})",
        r"live/([a-zA-Z0-9_-]{11})",
        r"embed/([a-zA-Z0-9_-]{11})",
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    raise ValueError(f"YouTube ID를 추출할 수 없습니다: {url}")


def youtube_video_id(url: str) -> str | None:
    """source_url에서 video_id 추출, 실패 시 None (모달 임베드 판단용)."""
    try:
        return _extract_video_id(url)
    except ValueError:
        return None


def _parse_native_chapters(chapters: list | None) -> list[dict] | None:
    """yt-dlp info['chapters'] → [{t, label}]. 없으면 None."""
    if not chapters:
        return None
    out = []
    for c in chapters:
        start = c.get("start_time")
        if start is None:
            continue
        title = (c.get("title") or "").strip()
        out.append({"t": int(start), "label": title or "챕터"})
    return out or None


def _build_segments(json3_data: dict) -> list[dict]:
    """json3 자막 → [{t: 초, text}] 타임스탬프 세그먼트."""
    segments = []
    for ev in json3_data.get("events", []):
        text = "".join(seg.get("utf8", "") for seg in ev.get("segs", [])).strip()
        if not text:  # strip 후 빈 문자열(자막 사이 개행 이벤트 등) 제외
            continue
        segments.append({"t": int(ev.get("tStartMs", 0) // 1000), "text": text})
    return segments


def segments_to_transcript(segments: list[dict]) -> str:
    """[{t,text}] → '[m:ss] text' 줄 단위 문자열 (AI 챕터 입력용)."""
    lines = []
    for s in segments:
        m, sec = divmod(int(s["t"]), 60)
        lines.append(f"[{m}:{sec:02d}] {s['text']}")
    return "\n".join(lines)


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


def chunk_text(text: str, max_chars: int = 10000) -> list[str]:
    """Split text into chunks while preserving paragraph boundaries."""
    if len(text) <= max_chars:
        return [text]

    chunks = []
    paragraphs = text.split("\n\n")

    current = ""
    for p in paragraphs:
        # If adding this paragraph would exceed max_chars, flush current and start new
        test_len = len(current) + (len("\n\n") if current else 0) + len(p)
        if test_len > max_chars:
            if current:
                chunks.append(current.strip())
            current = p
        else:
            current += ("\n\n" + p) if current else p

    if current.strip():
        chunks.append(current.strip())

    # If we still have only one chunk but it's too long, split it by character limit
    if len(chunks) == 1 and len(chunks[0]) > max_chars:
        chunk = chunks[0]
        chunks = [chunk[i:i+max_chars] for i in range(0, len(chunk), max_chars)]

    return chunks if chunks else [text[i:i+max_chars] for i in range(0, len(text), max_chars)]


async def extract_youtube(url: str) -> tuple[str, str]:
    video_id = _extract_video_id(url)
    # yt-dlp는 동기 라이브러리이므로 executor로 실행해 이벤트 루프를 블록하지 않음
    text = await asyncio.get_event_loop().run_in_executor(None, _fetch_transcript_sync, video_id)
    return text, video_id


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


async def extract_youtube_full(url: str) -> dict:
    video_id = _extract_video_id(url)
    return await asyncio.get_running_loop().run_in_executor(None, _fetch_full_sync, video_id)


def _fetch_youtube_title_sync(url: str) -> str | None:
    """yt-dlp 메타데이터로 영상 제목만 가져온다(빠름). 실패 시 None."""
    try:
        with yt_dlp.YoutubeDL(_ydl_opts(extract_flat=True)) as ydl:
            info = ydl.extract_info(url, download=False, process=False)
        return info.get("title")
    except Exception:
        return None


async def youtube_title(url: str) -> str | None:
    return await asyncio.get_running_loop().run_in_executor(None, _fetch_youtube_title_sync, url)


async def extract_pdf(file_path: str) -> str:
    """Extract text from PDF file."""
    text = ""
    with fitz.open(file_path) as doc:
        for page in doc:
            text += page.get_text()
    return text


def _chunk_range_hint(chunk: str) -> str:
    """chunk text의 첫·마지막 줄에서 [m:ss] 타임스탬프를 추출해 \"[12:30] ~ [25:45]\" 형식 hint 반환.
    타임스탬프 없으면 빈 문자열."""
    if not chunk:
        return ""
    lines = chunk.split("\n")
    pattern = re.compile(r'^\[(\d{1,2}:\d{2}(?::\d{2})?)\]')
    first = next((m.group(1) for line in lines if (m := pattern.match(line))), None)
    last = next((m.group(1) for line in reversed(lines) if (m := pattern.match(line))), None)
    if not first or not last:
        return ""
    return f"[{first}] ~ [{last}]"


def _chunk_for_llm(text: str, max_chars: int = 12000) -> list[str]:
    """text를 줄(\n) 단위로 묶어 max_chars 한도 안의 chunk list 반환.
    빈 text는 []. 한 줄이 max_chars보다 길면 그 줄 단독 chunk(잘리지 않음).
    합쳐도 개행을 손실 없이 원본 text 복원 가능."""
    if not text:
        return []
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for line in text.split("\n"):
        line_size = len(line) + 1
        if current and current_len + line_size > max_chars:
            chunks.append("\n".join(current))
            current = []
            current_len = 0
        current.append(line)
        current_len += line_size
    if current:
        chunks.append("\n".join(current))
    return chunks
