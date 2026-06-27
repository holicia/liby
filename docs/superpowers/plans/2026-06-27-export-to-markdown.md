# 정리 내용 마크다운 내보내기 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** liby의 단일 노트·프로젝트 다이제스트를 현재 DB 상태 기준 마크다운으로 렌더해 클립보드 복사/`.md` 다운로드로 내보내고, Claude Code에 붙여넣어 쓸 수 있게 한다.

**Architecture:** 마크다운 생성을 `services/export.py`로 모으고, 기존 저장 경로(`_make_md_content`)도 이 렌더러에 위임해 포맷을 단일화한다. FastAPI 라우트 2개가 텍스트(복사용)/첨부(다운로드용)를 반환하고, 정적 JS(`static/export.js`)가 fetch→클립보드 복사와 토스트를 담당한다.

**Tech Stack:** FastAPI, Jinja2, HTMX, aiosqlite, pytest + httpx(ASGITransport). 순수 Python 렌더러 + 바닐라 JS.

## Global Constraints

- 마크다운 렌더러는 **노트 dict**(= `services.storage.get_note()` 반환형, JSON 필드 파싱됨)를 입력으로 받는다.
- `mode` 값은 `"full"` | `"insight"` 두 가지. 알 수 없는 값은 `"insight"`로 폴백.
- **회귀 불변식**: 저장 경로(`_make_md_content`→`save_note`)가 만드는 `.md` 바이트 출력은 리팩터 전후 동일해야 한다.
- 테스트는 기존 패턴 사용: `AsyncClient(transport=ASGITransport(app=app))` + `unittest.mock.patch`. 라우트 의존 함수는 **해당 모듈 네임스페이스**에서 패치(예: `routers.items.get_note`).
- 임계치 기본값 40,000자. 서버 상수 `config.EXPORT_WARN_CHARS`, Jinja 전역 `export_warn_chars`로 노출.
- 모든 마크다운 응답은 `media_type="text/markdown; charset=utf-8"`.
- 한글 파일명은 `Content-Disposition: attachment; filename*=UTF-8''<percent-encoded>` 형식(latin-1 헤더 인코딩 오류 방지).

---

### Task 1: `services/export.py` — 노트 마크다운 렌더러 + 크기 추정

**Files:**
- Create: `services/export.py`
- Test: `tests/test_export.py`

**Interfaces:**
- Produces:
  - `render_note_markdown(note: dict, mode: str = "insight") -> str`
  - `estimate_size(text: str) -> dict`  # `{"chars": int, "approx_tokens": int}`

- [ ] **Step 1: 실패 테스트 작성** — `tests/test_export.py`

```python
import json
from services.export import render_note_markdown, estimate_size


def _base_note(**over):
    note = {
        "title": "테스트 제목", "type": "youtube",
        "source_url": "https://youtu.be/abc",
        "tags": ["AI", "LLM"], "topic": "AI/ML",
        "ai_provider": "claude", "summary_mode": "detailed",
        "created_at": "2026-05-23 10:00:00",
        "summary": "요약 문장.",
        "sections": [
            {"heading": "1. 대주제", "subsections": [
                {"heading": "1.1 소주제", "items": [
                    {"text": "본문 한 줄.", "refs": [{"t": 30, "snippet": "원문 인용"}]},
                ]},
            ]},
        ],
        "paragraphs": [], "key_points": [],
        "insights": ["인사이트1"], "questions_raised": ["질문1"],
    }
    note.update(over)
    return note


def test_insight_mode_omits_frontmatter_and_quotes():
    md = render_note_markdown(_base_note(), "insight")
    assert md.startswith("# 테스트 제목")
    assert "---" not in md            # frontmatter 없음
    assert ">" not in md              # 인용 블록 없음
    assert "30" not in md             # 타임스탬프 없음
    assert "출처: https://youtu.be/abc" in md
    assert "## 목차" in md
    assert "- 1. 대주제" in md
    assert "  - 1.1 소주제" in md
    assert "## 인사이트" in md and "- 인사이트1" in md
    assert "## 탐구할 질문" in md and "- 질문1" in md


def test_insight_mode_quick_paragraphs_note():
    note = _base_note(summary_mode="quick", sections=[],
                      paragraphs=[{"text": "문단.", "refs": [{"t": 5, "snippet": "q"}]}],
                      insights=[], questions_raised=[], key_points=[])
    md = render_note_markdown(note, "insight")
    assert "# 테스트 제목" in md
    assert "## 요약" in md
    assert "## 목차" not in md        # sections 없으면 목차 생략
    assert ">" not in md


def test_insight_mode_legacy_key_points():
    note = _base_note(summary_mode="quick", sections=[], paragraphs=[],
                      key_points=["핵심1", "핵심2"], insights=[], questions_raised=[])
    md = render_note_markdown(note, "insight")
    assert "## 핵심 포인트" in md
    assert "- 핵심1" in md and "- 핵심2" in md


def test_full_mode_has_frontmatter_and_body():
    md = render_note_markdown(_base_note(), "full")
    assert md.startswith("---\n")
    assert 'title: "테스트 제목"' in md
    assert "type: youtube" in md
    assert 'tags: ["AI", "LLM"]' in md
    assert "created: 2026-05-23" in md      # created_at에서 날짜만
    assert "## 요약" in md
    assert "## 목차" in md
    assert '> [0:30] "원문 인용"' in md       # 인용·타임스탬프 보존


def test_full_mode_includes_project_when_present():
    md = render_note_markdown(_base_note(project="내프로젝트"), "full")
    assert "project: 내프로젝트" in md


def test_unknown_mode_falls_back_to_insight():
    md = render_note_markdown(_base_note(), "ㅁㄴㅇ")
    assert "---" not in md


def test_estimate_size():
    s = estimate_size("abcdef")
    assert s["chars"] == 6
    assert s["approx_tokens"] == 2     # ceil(6/3)
```

- [ ] **Step 2: 실패 확인**

Run: `python -m pytest tests/test_export.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'services.export'`

- [ ] **Step 3: 구현 작성** — `services/export.py`

기존 `services/storage.py::_make_md_content`의 본문 로직을 dict 기반으로 포팅한다.

```python
"""노트/다이제스트 → 마크다운 렌더러. 단일 노트는 full(저장 .md와 동형)·insight(압축) 두 모드.
저장 경로(storage._make_md_content)도 render_note_markdown(note, "full")을 호출해 포맷을 단일화한다.
"""
import json
import math


def _aslist(v):
    """dict 필드가 JSON 문자열로 들어와도 안전하게 리스트로."""
    if isinstance(v, str):
        try:
            return json.loads(v)
        except (ValueError, TypeError):
            return []
    return v or []


def _ts(sec) -> str:
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def estimate_size(text: str) -> dict:
    chars = len(text)
    return {"chars": chars, "approx_tokens": math.ceil(chars / 3)}


def render_note_markdown(note: dict, mode: str = "insight") -> str:
    return _render_full(note) if mode == "full" else _render_insight(note)


def _render_insight(note: dict) -> str:
    lines = [f"# {note.get('title', '')}", ""]
    if note.get("source_url"):
        lines += [f"출처: {note['source_url']}", ""]
    if note.get("summary"):
        lines += ["## 요약", note["summary"], ""]
    sections = _aslist(note.get("sections"))
    if sections:
        lines.append("## 목차")
        for sec in sections:
            lines.append(f"- {sec['heading']}")
            for sub in sec.get("subsections", []):
                lines.append(f"  - {sub['heading']}")
        lines.append("")
    insights = _aslist(note.get("insights"))
    if insights:
        lines.append("## 인사이트")
        lines += [f"- {i}" for i in insights]
        lines.append("")
    key_points = _aslist(note.get("key_points"))
    if key_points:
        lines.append("## 핵심 포인트")
        lines += [f"- {p}" for p in key_points]
        lines.append("")
    questions = _aslist(note.get("questions_raised"))
    if questions:
        lines.append("## 탐구할 질문")
        lines += [f"- {q}" for q in questions]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _render_full(note: dict) -> str:
    created = note.get("created") or str(note.get("created_at") or "")[:10]
    tags = _aslist(note.get("tags"))
    project_name = note.get("project")
    lines = [
        "---",
        f'title: "{note.get("title", "")}"',
        f"type: {note.get('type', '')}",
        f"source: {note.get('source_url') or ''}",
        f"tags: {json.dumps(tags, ensure_ascii=False)}",
        f"topic: {note.get('topic', '')}",
        *([f"project: {project_name}"] if project_name else []),
        f"ai_provider: {note.get('ai_provider', '')}",
        f"summary_mode: {note.get('summary_mode', '')}",
        f"created: {created}",
        "---",
        "",
    ]

    lines += ["## 요약", note.get("summary", ""), ""]

    sections = _aslist(note.get("sections"))
    paragraphs = _aslist(note.get("paragraphs"))
    key_points = _aslist(note.get("key_points"))

    if sections:
        lines.append("## 목차")
        for sec in sections:
            lines.append(f"- {sec['heading']}")
            for sub in sec.get("subsections", []):
                lines.append(f"  - {sub['heading']}")
        lines.append("")
        for sec in sections:
            lines += [f"## {sec['heading']}", ""]
            for sub in sec.get("subsections", []):
                lines += [f"### {sub['heading']}", ""]
                for it in sub.get("items", []):
                    if "text" in it:
                        if it["text"]:
                            lines.append(it["text"])
                        effective_refs = it.get("refs") or (
                            [{"t": it["t"], "snippet": it["quote"]}]
                            if it.get("quote") and "t" in it else []
                        )
                        for r in effective_refs:
                            snippet = r.get("snippet", "")
                            if not snippet:
                                continue
                            ts = f"[{_ts(r['t'])}] " if "t" in r else ""
                            lines.append(f'> {ts}"{snippet}"')
                    else:
                        ts = f" ({_ts(it['t'])})" if "t" in it else ""
                        lines.append(f"- **{it.get('lead', '')}**{ts}")
                        for b in it.get("bullets", []):
                            lines.append(f"  - {b}")
                    lines.append("")
    elif paragraphs:
        lines.append("## 본문")
        lines.append("")
        for p in paragraphs:
            lines.append(p["text"])
            effective_refs = p.get("refs") or (
                [{"t": p["t"], "snippet": p["quote"]}]
                if p.get("quote") and "t" in p else []
            )
            for r in effective_refs:
                snippet = r.get("snippet", "")
                if not snippet:
                    continue
                ts = f"[{_ts(r['t'])}] " if "t" in r else ""
                lines.append(f'> {ts}"{snippet}"')
            lines.append("")
    else:
        lines.append("## 핵심 포인트")
        for p in key_points:
            lines.append(f"- {p}")

    def _heading(title: str) -> None:
        if lines and lines[-1] != "":
            lines.append("")
        lines.append(title)

    insights = _aslist(note.get("insights"))
    questions = _aslist(note.get("questions_raised"))
    if insights:
        _heading("## 인사이트")
        for i in insights:
            lines.append(f"- {i}")
    if questions:
        _heading("## 탐구할 질문")
        for q in questions:
            lines.append(f"- {q}")
    return "\n".join(lines)
```

- [ ] **Step 4: 통과 확인**

Run: `python -m pytest tests/test_export.py -v`
Expected: PASS (7 passed)

- [ ] **Step 5: 커밋**

```bash
git add services/export.py tests/test_export.py
git commit -m "feat(export): 노트 마크다운 렌더러(full/insight) + 크기 추정"
```

---

### Task 2: 저장 경로 통합 — `_make_md_content`를 렌더러에 위임

**Files:**
- Modify: `services/storage.py` (`_make_md_content` 본문 → `render_note_markdown` 위임, `save_note`는 그대로 호출)
- Test: `tests/test_storage_export_regression.py` (Create)

**Interfaces:**
- Consumes: `services.export.render_note_markdown(note, "full")` (Task 1)
- Produces: `_make_md_content`의 출력 불변(회귀 보장)

- [ ] **Step 1: 회귀 테스트 작성** — `tests/test_storage_export_regression.py`

저장 경로가 만드는 `.md` 본문이 알려진 고정 출력과 정확히 일치하는지 고정한다.

```python
from datetime import datetime
from zoneinfo import ZoneInfo
from services.ai.base import SummaryResult
from services.storage import _make_md_content

KST = ZoneInfo("Asia/Seoul")


def _result(**over):
    base = dict(
        title="제목", language="ko", word_count=0, reading_time_min=0,
        sections=[{"heading": "1. A", "subsections": [
            {"heading": "1.1 a", "items": [
                {"text": "문단.", "refs": [{"t": 30, "snippet": "인용"}]},
            ]},
        ]}],
        summary="요약.", key_points=[], tags=["t1"], suggested_topic="주제",
        summary_mode="detailed", insights=["i1"], questions_raised=["q1"],
        paragraphs=[],
    )
    base.update(over)
    return SummaryResult(**base)


def test_make_md_content_detailed_exact_output():
    md = _make_md_content("youtube", "https://youtu.be/x", _result(), "claude", "내프로젝트")
    today = datetime.now(KST).strftime("%Y-%m-%d")
    expected = (
        "---\n"
        'title: "제목"\n'
        "type: youtube\n"
        "source: https://youtu.be/x\n"
        'tags: ["t1"]\n'
        "topic: 주제\n"
        "project: 내프로젝트\n"
        "ai_provider: claude\n"
        "summary_mode: detailed\n"
        f"created: {today}\n"
        "---\n"
        "\n"
        "## 요약\n"
        "요약.\n"
        "\n"
        "## 목차\n"
        "- 1. A\n"
        "  - 1.1 a\n"
        "\n"
        "## 1. A\n"
        "\n"
        "### 1.1 a\n"
        "\n"
        "문단.\n"
        '> [0:30] "인용"\n'
        "\n"
        "## 인사이트\n"
        "- i1\n"
        "\n"
        "## 탐구할 질문\n"
        "- q1"
    )
    assert md == expected


def test_make_md_content_quick_key_points():
    r = _result(summary_mode="quick", sections=[], paragraphs=[],
                key_points=["k1", "k2"], insights=[], questions_raised=[])
    md = _make_md_content("text", "", r, "gpt", None)
    assert "## 핵심 포인트\n- k1\n- k2" in md
    assert "project:" not in md      # 프로젝트 없으면 줄 생략
```

- [ ] **Step 2: 실패 확인 (현재 구현으로 통과해야 정상 — 기준선 고정)**

Run: `python -m pytest tests/test_storage_export_regression.py -v`
Expected: PASS — 리팩터 전 현재 `_make_md_content` 출력이 기준선과 일치함을 먼저 확정. (만약 FAIL이면 기준선 문자열을 실제 출력에 맞춰 수정 후 통과시킨다. 이 스냅샷이 리팩터의 회귀 가드다.)

- [ ] **Step 3: 리팩터 — `_make_md_content`를 렌더러 위임으로 교체**

`services/storage.py` 상단 import에 추가:
```python
from services.export import render_note_markdown
```

`_make_md_content` 함수 전체(현재 23~117행)를 아래로 교체:
```python
def _make_md_content(
    source_type: str, source_url: str,
    result: SummaryResult, ai_provider: str,
    project_name: str | None = None,
) -> str:
    today = datetime.now(KST).strftime("%Y-%m-%d")
    note = {
        "title": result.title,
        "type": source_type,
        "source_url": source_url,
        "tags": result.tags,
        "topic": result.suggested_topic,
        "project": project_name,
        "ai_provider": ai_provider,
        "summary_mode": result.summary_mode,
        "created": today,
        "summary": result.summary,
        "sections": result.sections,
        "paragraphs": result.paragraphs,
        "key_points": result.key_points,
        "insights": result.insights,
        "questions_raised": result.questions_raised,
    }
    return render_note_markdown(note, "full")
```

- [ ] **Step 4: 통과 확인 (회귀 + 기존 저장 테스트)**

Run: `python -m pytest tests/test_storage_export_regression.py tests/test_storage.py -v`
Expected: PASS — 스냅샷 동일, 기존 저장 테스트도 그대로 통과.

- [ ] **Step 5: 커밋**

```bash
git add services/storage.py tests/test_storage_export_regression.py
git commit -m "refactor(export): _make_md_content를 render_note_markdown에 위임(포맷 단일화)"
```

---

### Task 3: 단일 노트 export 라우트

**Files:**
- Modify: `routers/items.py`
- Test: `tests/test_routes_items.py` (추가)

**Interfaces:**
- Consumes: `render_note_markdown`, `estimate_size` (Task 1), `safe_filename`(storage), `get_note`/`list_projects`(이미 import됨)
- Produces: `GET /api/items/{note_id}/export?mode=&download=`

- [ ] **Step 1: 실패 테스트 작성** — `tests/test_routes_items.py` 끝에 추가

```python
@pytest.mark.asyncio
async def test_export_note_insight_default():
    note = {**MOCK_NOTE, "summary_mode": "detailed", "sections": [],
            "paragraphs": [], "insights": ["인사이트A"], "questions_raised": []}
    with patch("routers.items.get_note", new_callable=AsyncMock, return_value=note), \
         patch("routers.items.list_projects", new_callable=AsyncMock, return_value=[]):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/api/items/1/export")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/markdown")
    assert "# 테스트" in resp.text
    assert "## 인사이트" in resp.text
    assert "---" not in resp.text          # insight 기본 → frontmatter 없음
    assert "X-Export-Chars" in resp.headers


@pytest.mark.asyncio
async def test_export_note_full_has_frontmatter():
    with patch("routers.items.get_note", new_callable=AsyncMock, return_value=MOCK_NOTE), \
         patch("routers.items.list_projects", new_callable=AsyncMock, return_value=[]):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/api/items/1/export?mode=full")
    assert resp.status_code == 200
    assert resp.text.startswith("---")


@pytest.mark.asyncio
async def test_export_note_download_sets_attachment_header():
    with patch("routers.items.get_note", new_callable=AsyncMock, return_value=MOCK_NOTE), \
         patch("routers.items.list_projects", new_callable=AsyncMock, return_value=[]):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/api/items/1/export?download=1")
    assert resp.status_code == 200
    assert "attachment" in resp.headers["content-disposition"]
    assert "filename*=UTF-8''" in resp.headers["content-disposition"]


@pytest.mark.asyncio
async def test_export_note_404_when_missing():
    with patch("routers.items.get_note", new_callable=AsyncMock, return_value=None):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/api/items/999/export")
    assert resp.status_code == 404
```

- [ ] **Step 2: 실패 확인**

Run: `python -m pytest tests/test_routes_items.py -k export -v`
Expected: FAIL — 404 라우트 없음(전부 404가 아니라 405/404 불일치)

- [ ] **Step 3: 구현** — `routers/items.py`

import 추가(파일 상단 import 블록):
```python
from fastapi.responses import PlainTextResponse  # 기존 JSONResponse,HTMLResponse,RedirectResponse 줄에 합치거나 별도
from urllib.parse import quote
from services.export import render_note_markdown, estimate_size
from services.storage import safe_filename
```
(주의: `from fastapi import APIRouter, Form, Query, Request` 에 `Query`는 이미 있음.)

`@router.get("/{note_id}")` **위에**(더 구체적 경로가 먼저 매칭되도록) 추가:
```python
@router.get("/{note_id}/export")
async def export_note(
    note_id: int,
    mode: str = Query("insight"),
    download: int = Query(0),
):
    note = await get_note(config.DB_PATH, note_id)
    if not note:
        return PlainTextResponse("노트를 찾을 수 없습니다.", status_code=404)
    if note.get("project_id"):
        projects = await list_projects(config.DB_PATH)
        note["project"] = next(
            (p["name"] for p in projects if p["id"] == note["project_id"]), None
        )
    md = render_note_markdown(note, mode)
    headers = {"X-Export-Chars": str(estimate_size(md)["chars"])}
    if download:
        fname = f"{safe_filename(note['title'])}-{mode}.md"
        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(fname)}"
    return PlainTextResponse(md, media_type="text/markdown; charset=utf-8", headers=headers)
```

- [ ] **Step 4: 통과 확인**

Run: `python -m pytest tests/test_routes_items.py -k export -v`
Expected: PASS (4 passed)

- [ ] **Step 5: 커밋**

```bash
git add routers/items.py tests/test_routes_items.py
git commit -m "feat(export): 단일 노트 export 라우트(mode/download)"
```

---

### Task 4: 다이제스트 마크다운 렌더러

**Files:**
- Modify: `services/export.py` (`render_digest_markdown` 추가)
- Test: `tests/test_export.py` (추가)

**Interfaces:**
- Produces: `render_digest_markdown(project_name: str, digest: dict, note_titles: dict, mode: str = "insight") -> str`
  - `digest`: `{title, summary, insights, clusters:[{theme, note_ids, description}]}`
  - `note_titles`: `{note_id(int): title(str)}`

- [ ] **Step 1: 실패 테스트 작성** — `tests/test_export.py` 끝에 추가

```python
from services.export import render_digest_markdown

_DIGEST = {
    "title": "내 프로젝트 정리",
    "summary": "프로젝트 요약.",
    "insights": ["통합 인사이트1"],
    "clusters": [
        {"theme": "테마 A", "description": "A 설명", "note_ids": [1, 2]},
        {"theme": "테마 B", "description": "", "note_ids": [3]},
    ],
}
_TITLES = {1: "노트1", 2: "노트2", 3: "노트3", 4: "미분류노트"}


def test_digest_full_lists_notes_and_leftovers():
    md = render_digest_markdown("내프로젝트", _DIGEST, _TITLES, "full")
    assert "# 내 프로젝트 정리" in md
    assert "## 요약" in md
    assert "### 테마 A" in md
    assert "A 설명" in md
    assert "- #1 노트1" in md and "- #2 노트2" in md
    assert "### 기타" in md          # cluster에 없는 4번
    assert "- #4 미분류노트" in md
    assert "## 핵심 인사이트" in md and "- 통합 인사이트1" in md


def test_digest_insight_themes_only():
    md = render_digest_markdown("내프로젝트", _DIGEST, _TITLES, "insight")
    assert "## 테마" in md
    assert "- 테마 A" in md and "- 테마 B" in md
    assert "노트1" not in md          # 노트 제목 나열 안 함
    assert "A 설명" not in md         # description 생략
    assert "## 핵심 인사이트" in md
```

- [ ] **Step 2: 실패 확인**

Run: `python -m pytest tests/test_export.py -k digest -v`
Expected: FAIL — `ImportError: cannot import name 'render_digest_markdown'`

- [ ] **Step 3: 구현** — `services/export.py`에 추가

```python
def render_digest_markdown(project_name: str, digest: dict,
                           note_titles: dict, mode: str = "insight") -> str:
    title = digest.get("title") or f"{project_name} 통합 정리"
    summary = digest.get("summary") or ""
    insights = _aslist(digest.get("insights"))
    clusters = _aslist(digest.get("clusters"))

    lines = [f"# {title}", ""]
    if summary:
        lines += ["## 요약", summary, ""]

    if mode == "full":
        if clusters or note_titles:
            lines.append("## 인덱스")
            lines.append("")
            assigned = set()
            for c in clusters:
                lines.append(f"### {c.get('theme', '')}")
                if c.get("description"):
                    lines += [c["description"], ""]
                for nid in c.get("note_ids", []):
                    t = note_titles.get(nid)
                    if t:
                        lines.append(f"- #{nid} {t}")
                    assigned.add(nid)
                lines.append("")
            leftover = [nid for nid in note_titles if nid not in assigned]
            if leftover:
                lines.append("### 기타")
                for nid in leftover:
                    lines.append(f"- #{nid} {note_titles[nid]}")
                lines.append("")
    else:  # insight: 테마 이름만
        if clusters:
            lines.append("## 테마")
            lines += [f"- {c.get('theme', '')}" for c in clusters]
            lines.append("")

    if insights:
        lines.append("## 핵심 인사이트")
        lines += [f"- {i}" for i in insights]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
```

- [ ] **Step 4: 통과 확인**

Run: `python -m pytest tests/test_export.py -k digest -v`
Expected: PASS (2 passed)

- [ ] **Step 5: 커밋**

```bash
git add services/export.py tests/test_export.py
git commit -m "feat(export): 프로젝트 다이제스트 마크다운 렌더러(full/insight)"
```

---

### Task 5: 다이제스트 export 라우트

**Files:**
- Modify: `routers/projects.py`
- Test: `tests/test_routes_projects.py` (추가)

**Interfaces:**
- Consumes: `render_digest_markdown`, `estimate_size`(Task 4/1), `safe_filename`, `get_project_digest`/`list_notes_for_digest`/`list_projects`(이미 import됨)
- Produces: `GET /api/projects/{project_id}/digest/export?mode=&download=`

- [ ] **Step 1: 실패 테스트 작성** — `tests/test_routes_projects.py` 끝에 추가

```python
import pytest
from unittest.mock import patch, AsyncMock
from httpx import AsyncClient, ASGITransport
from main import app

_CACHED = {
    "digest": {"title": "T", "summary": "S", "insights": ["i"],
               "clusters": [{"theme": "테마A", "description": "", "note_ids": [1]}]},
    "note_count": 1, "provider": "claude-cli", "model": "m",
    "generated_at": "2026-06-27", "is_stale": False,
}


@pytest.mark.asyncio
async def test_export_digest_insight():
    with patch("routers.projects.get_project_digest", new_callable=AsyncMock, return_value=_CACHED), \
         patch("routers.projects.list_notes_for_digest", new_callable=AsyncMock,
               return_value=[{"id": 1, "title": "노트1"}]), \
         patch("routers.projects.list_projects", new_callable=AsyncMock,
               return_value=[{"id": 7, "name": "내프로젝트"}]):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/api/projects/7/digest/export")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/markdown")
    assert "## 테마" in resp.text


@pytest.mark.asyncio
async def test_export_digest_404_when_no_digest():
    with patch("routers.projects.get_project_digest", new_callable=AsyncMock, return_value=None):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/api/projects/7/digest/export")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_export_digest_download_header():
    with patch("routers.projects.get_project_digest", new_callable=AsyncMock, return_value=_CACHED), \
         patch("routers.projects.list_notes_for_digest", new_callable=AsyncMock,
               return_value=[{"id": 1, "title": "노트1"}]), \
         patch("routers.projects.list_projects", new_callable=AsyncMock,
               return_value=[{"id": 7, "name": "내프로젝트"}]):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/api/projects/7/digest/export?mode=full&download=1")
    assert resp.status_code == 200
    assert "attachment" in resp.headers["content-disposition"]
```

- [ ] **Step 2: 실패 확인**

Run: `python -m pytest tests/test_routes_projects.py -k export_digest -v`
Expected: FAIL — 라우트 없음

- [ ] **Step 3: 구현** — `routers/projects.py`

import 추가:
```python
from fastapi import APIRouter, Form, HTTPException, Request, Query   # Query 추가
from fastapi.responses import HTMLResponse, PlainTextResponse        # PlainTextResponse 추가
from urllib.parse import quote
from services.export import render_digest_markdown, estimate_size
from services.storage import safe_filename
```
(`list_projects`, `list_notes_for_digest`, `get_project_digest`는 이미 import됨.)

`get_digest` 라우트 아래에 추가:
```python
@router.get("/{project_id}/digest/export")
async def export_digest(
    project_id: int,
    mode: str = Query("insight"),
    download: int = Query(0),
):
    cached = await get_project_digest(config.DB_PATH, project_id)
    if not cached:
        return PlainTextResponse("다이제스트가 없습니다.", status_code=404)
    notes = await list_notes_for_digest(config.DB_PATH, project_id)
    note_titles = {n["id"]: n["title"] for n in notes}
    projects = await list_projects(config.DB_PATH)
    pname = next((p["name"] for p in projects if p["id"] == project_id), "프로젝트")
    md = render_digest_markdown(pname, cached["digest"], note_titles, mode)
    headers = {"X-Export-Chars": str(estimate_size(md)["chars"])}
    if download:
        fname = f"{safe_filename(pname)}-digest-{mode}.md"
        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(fname)}"
    return PlainTextResponse(md, media_type="text/markdown; charset=utf-8", headers=headers)
```

- [ ] **Step 4: 통과 확인**

Run: `python -m pytest tests/test_routes_projects.py -k export_digest -v`
Expected: PASS (3 passed)

- [ ] **Step 5: 커밋**

```bash
git add routers/projects.py tests/test_routes_projects.py
git commit -m "feat(export): 다이제스트 export 라우트(mode/download)"
```

---

### Task 6: 프론트 인프라 — config 상수, 정적 JS, 마운트, 스크립트 포함

**Files:**
- Modify: `config.py` (`EXPORT_WARN_CHARS`)
- Modify: `templates_env.py` (Jinja 전역 `export_warn_chars`)
- Create: `static/export.js`
- Modify: `main.py` (`/static` 마운트)
- Modify: `templates/base.html` (스크립트 포함 + 전역 변수)
- Modify: `templates/read.html` (스크립트 포함 + 전역 변수)
- Test: `tests/test_static_export.py` (Create)

**Interfaces:**
- Produces (JS 전역): `showToast(msg)`, `copyExport(url, warnChars)`, `setExportMode(barId, mode)`, `copyExportFromBar(barId, base)`, `downloadExportFromBar(barId, base)`, `window.EXPORT_WARN_CHARS`

- [ ] **Step 1: 실패 테스트 작성** — `tests/test_static_export.py`

```python
import pytest
from httpx import AsyncClient, ASGITransport
from main import app


@pytest.mark.asyncio
async def test_static_export_js_served():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        resp = await c.get("/static/export.js")
    assert resp.status_code == 200
    assert "function copyExport" in resp.text
    assert "function showToast" in resp.text
```

- [ ] **Step 2: 실패 확인**

Run: `python -m pytest tests/test_static_export.py -v`
Expected: FAIL — 404 (`/static` 미마운트)

- [ ] **Step 3a: `config.py`에 상수 추가** (`DB_PATH` 줄 아래)

```python
EXPORT_WARN_CHARS: int = int(os.getenv("EXPORT_WARN_CHARS", "40000"))
```

- [ ] **Step 3b: `templates_env.py`에 Jinja 전역 등록**

```python
"""Shared Jinja2Templates instance with custom filters."""
import json
from fastapi.templating import Jinja2Templates
import config

templates = Jinja2Templates(directory="templates")
templates.env.filters["fromjson"] = json.loads
templates.env.globals["export_warn_chars"] = config.EXPORT_WARN_CHARS
```

- [ ] **Step 3c: `static/export.js` 생성**

```javascript
// liby 내보내기: fetch→클립보드 복사 + 토스트 + 모드 토글
function showToast(msg) {
  let t = document.getElementById('liby-toast');
  if (!t) {
    t = document.createElement('div');
    t.id = 'liby-toast';
    t.style.cssText =
      'position:fixed;left:50%;bottom:24px;transform:translateX(-50%);' +
      'background:#15181c;color:#eef0f2;border:1px solid #262b31;padding:10px 16px;' +
      'border-radius:10px;font-size:13px;z-index:9999;box-shadow:0 4px 16px rgba(0,0,0,.3);' +
      'transition:opacity .3s;max-width:90vw;text-align:center;';
    document.body.appendChild(t);
  }
  t.textContent = msg;
  t.style.opacity = '1';
  clearTimeout(t._timer);
  t._timer = setTimeout(function () { t.style.opacity = '0'; }, 2600);
}

async function copyExport(url, warnChars) {
  try {
    const resp = await fetch(url);
    if (!resp.ok) { showToast('내보내기 실패: ' + resp.status); return; }
    const text = await resp.text();
    let copied = false;
    try {
      await navigator.clipboard.writeText(text);
      copied = true;
    } catch (e) {
      const ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.focus(); ta.select();
      try { copied = document.execCommand('copy'); } catch (e2) { copied = false; }
      document.body.removeChild(ta);
    }
    if (!copied) { showToast('복사 실패 — 파일 다운로드를 이용하세요'); return; }
    const n = text.length.toLocaleString();
    if (warnChars && text.length > warnChars) {
      showToast('복사됨 (' + n + '자) — 용량이 큽니다. 파일 저장을 권장합니다');
    } else {
      showToast('복사됨 (' + n + '자)');
    }
  } catch (e) {
    showToast('내보내기 오류: ' + e.message);
  }
}

function setExportMode(barId, mode) {
  const bar = document.getElementById(barId);
  if (!bar) return;
  bar.dataset.mode = mode;
  bar.querySelectorAll('[data-m]').forEach(function (b) {
    const on = b.dataset.m === mode;
    b.classList.toggle('bg-brand-tint', on);
    b.classList.toggle('text-brand', on);
    b.classList.toggle('font-semibold', on);
    b.classList.toggle('text-muted', !on);
  });
}

function _exportUrl(barId, base, download) {
  const bar = document.getElementById(barId);
  const mode = (bar && bar.dataset.mode) || 'insight';
  return base + '?mode=' + mode + '&download=' + download;
}

function copyExportFromBar(barId, base) {
  copyExport(_exportUrl(barId, base, 0), window.EXPORT_WARN_CHARS || 40000);
}

function downloadExportFromBar(barId, base) {
  window.location = _exportUrl(barId, base, 1);
}
```

- [ ] **Step 3d: `main.py`에 `/static` 마운트** (`/vault` 마운트 줄 아래에)

```python
os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")
```

- [ ] **Step 3e: `templates/base.html`** — `{% block scripts %}{% endblock %}`(407행) **앞**에 추가

```html
<script>window.EXPORT_WARN_CHARS = {{ export_warn_chars }};</script>
<script src="/static/export.js"></script>
```

- [ ] **Step 3f: `templates/read.html`** — `</head>`(78행) 직전에 추가

```html
  <script>window.EXPORT_WARN_CHARS = {{ export_warn_chars }};</script>
  <script src="/static/export.js" defer></script>
```

- [ ] **Step 4: 통과 확인**

Run: `python -m pytest tests/test_static_export.py -v`
Expected: PASS

- [ ] **Step 5: 커밋**

```bash
git add config.py templates_env.py static/export.js main.py templates/base.html templates/read.html tests/test_static_export.py
git commit -m "feat(export): 정적 JS(복사/토스트/모드토글) + /static 마운트 + 임계치 전역"
```

---

### Task 7: 내보내기 버튼 UI — 노트 모달·read 뷰·다이제스트 패널

**Files:**
- Modify: `templates/partials/note_detail_modal.html`
- Modify: `templates/read.html`
- Modify: `templates/partials/project_digest.html`
- Test: `tests/test_routes_items.py`, `tests/test_routes_projects.py`, `tests/test_routes_read.py` (각 추가)

**Interfaces:**
- Consumes: Task 3/5 라우트, Task 6 JS 전역

- [ ] **Step 1: 실패 테스트 작성**

`tests/test_routes_items.py`에 추가:
```python
@pytest.mark.asyncio
async def test_modal_renders_export_bar():
    with patch("routers.items.get_note", new_callable=AsyncMock, return_value=MOCK_NOTE), \
         patch("routers.items.list_projects", new_callable=AsyncMock, return_value=[]):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/api/items/1/detail")
    assert resp.status_code == 200
    assert 'id="export-bar-1"' in resp.text
    assert "copyExportFromBar('export-bar-1', '/api/items/1/export')" in resp.text
    assert "downloadExportFromBar('export-bar-1', '/api/items/1/export')" in resp.text
```

`tests/test_routes_read.py`에 추가(파일 상단 import 패턴은 기존 테스트 참고):
```python
@pytest.mark.asyncio
async def test_read_view_renders_export_bar():
    from unittest.mock import patch, AsyncMock
    from httpx import AsyncClient, ASGITransport
    from main import app
    note = {**MOCK_NOTE, "type": "pdf", "source_url": "paper.pdf"} if "MOCK_NOTE" in dir() else None
    note = note or {
        "id": 1, "type": "pdf", "title": "논문", "summary": "s",
        "tags": "[]", "topic": "AI", "summary_mode": "detailed",
        "sections": "[]", "paragraphs": "[]", "key_points": "[]",
        "insights": "[]", "questions_raised": "[]", "ai_provider": "claude",
        "api_cost_usd": 0.0, "created_at": "2026-05-23", "source_url": "paper.pdf",
    }
    with patch("routers.items.get_note", new_callable=AsyncMock, return_value=note):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/api/items/1/read")
    assert resp.status_code == 200
    assert 'id="export-bar-1"' in resp.text
    assert "/api/items/1/export" in resp.text
```

`tests/test_routes_projects.py`에 추가:
```python
@pytest.mark.asyncio
async def test_digest_panel_renders_export_bar():
    with patch("routers.projects.get_project_digest", new_callable=AsyncMock, return_value=_CACHED), \
         patch("routers.projects.list_notes_for_digest", new_callable=AsyncMock,
               return_value=[{"id": 1, "title": "노트1"}]):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/api/projects/7/digest")
    assert resp.status_code == 200
    assert 'id="export-bar-digest-7"' in resp.text
    assert "/api/projects/7/digest/export" in resp.text
```

- [ ] **Step 2: 실패 확인**

Run: `python -m pytest tests/test_routes_items.py::test_modal_renders_export_bar tests/test_routes_projects.py::test_digest_panel_renders_export_bar -v`
Expected: FAIL — 버튼 마크업 없음

- [ ] **Step 3a: `templates/partials/note_detail_modal.html`**

`<hr class="border-line mb-4">`(119행) **앞**에 내보내기 바 삽입:
```html
    <!-- 내보내기 -->
    <div class="flex items-center gap-1.5 flex-wrap mb-4" id="export-bar-{{ note.id }}" data-mode="insight">
      <span class="text-[10px] font-bold uppercase tracking-widest text-muted-2 mr-1">내보내기</span>
      <div class="inline-flex rounded-md border border-line-3 overflow-hidden text-[11px]">
        <button type="button" data-m="insight" onclick="setExportMode('export-bar-{{ note.id }}', 'insight')"
                class="px-2 py-1 bg-brand-tint text-brand font-semibold">압축</button>
        <button type="button" data-m="full" onclick="setExportMode('export-bar-{{ note.id }}', 'full')"
                class="px-2 py-1 text-muted hover:text-brand">전체</button>
      </div>
      <button type="button" onclick="copyExportFromBar('export-bar-{{ note.id }}', '/api/items/{{ note.id }}/export')"
              class="text-[11.5px] bg-inset border border-line-3 rounded-md px-2 py-1 text-ink-3 hover:text-brand hover:border-brand transition-colors">📋 복사</button>
      <button type="button" onclick="downloadExportFromBar('export-bar-{{ note.id }}', '/api/items/{{ note.id }}/export')"
              class="text-[11.5px] bg-inset border border-line-3 rounded-md px-2 py-1 text-ink-3 hover:text-brand hover:border-brand transition-colors">⬇ .md</button>
    </div>
```

- [ ] **Step 3b: `templates/read.html`**

헤더(83~92행)의 닫는 `</header>` **앞**, 테마 버튼 뒤에 내보내기 바 삽입:
```html
  <div class="hidden sm:flex items-center gap-1.5" id="export-bar-{{ note.id }}" data-mode="insight">
    <div class="inline-flex rounded-md border border-line-3 overflow-hidden text-[11px]">
      <button type="button" data-m="insight" onclick="setExportMode('export-bar-{{ note.id }}', 'insight')"
              class="px-2 py-1 bg-brand-tint text-brand font-semibold">압축</button>
      <button type="button" data-m="full" onclick="setExportMode('export-bar-{{ note.id }}', 'full')"
              class="px-2 py-1 text-muted hover:text-brand">전체</button>
    </div>
    <button type="button" onclick="copyExportFromBar('export-bar-{{ note.id }}', '/api/items/{{ note.id }}/export')"
            class="text-[11.5px] border border-line-3 bg-card rounded-md px-2 py-1 text-ink-3 hover:text-brand">📋 복사</button>
    <button type="button" onclick="downloadExportFromBar('export-bar-{{ note.id }}', '/api/items/{{ note.id }}/export')"
            class="text-[11.5px] border border-line-3 bg-card rounded-md px-2 py-1 text-ink-3 hover:text-brand">⬇ .md</button>
  </div>
```

- [ ] **Step 3c: `templates/partials/project_digest.html`**

`cached` 블록 헤더의 "다시 정리" 버튼(11~16행) **뒤**, `</div>`(17행) 앞에 삽입:
```html
    <div class="flex items-center gap-1 ml-1" id="export-bar-digest-{{ project_id }}" data-mode="insight">
      <div class="inline-flex rounded-md border border-line-3 overflow-hidden text-[10px]">
        <button type="button" data-m="insight" onclick="setExportMode('export-bar-digest-{{ project_id }}', 'insight')"
                class="px-1.5 py-0.5 bg-brand-tint text-brand font-semibold">압축</button>
        <button type="button" data-m="full" onclick="setExportMode('export-bar-digest-{{ project_id }}', 'full')"
                class="px-1.5 py-0.5 text-muted hover:text-brand">전체</button>
      </div>
      <button type="button" onclick="copyExportFromBar('export-bar-digest-{{ project_id }}', '/api/projects/{{ project_id }}/digest/export')"
              class="text-[10px] text-muted hover:text-brand px-1" title="마크다운 복사">📋</button>
      <button type="button" onclick="downloadExportFromBar('export-bar-digest-{{ project_id }}', '/api/projects/{{ project_id }}/digest/export')"
              class="text-[10px] text-muted hover:text-brand px-1" title=".md 다운로드">⬇</button>
    </div>
```

- [ ] **Step 4: 통과 확인 (신규 + 전체 회귀)**

Run: `python -m pytest tests/test_routes_items.py tests/test_routes_projects.py tests/test_routes_read.py -k "export or digest_panel or export_bar" -v`
Then: `python -m pytest -q`
Expected: PASS (신규 통과 + 기존 전체 그린)

- [ ] **Step 5: 커밋**

```bash
git add templates/partials/note_detail_modal.html templates/read.html templates/partials/project_digest.html tests/
git commit -m "feat(export): 노트 모달·read·다이제스트 패널 내보내기 버튼"
```

---

## Self-Review

**Spec coverage:**
- 단일 노트 export → Task 1,3,7 ✓
- 다이제스트 export → Task 4,5,7 ✓
- full/insight 토글 → Task 1,4 렌더러 + Task 6 `setExportMode` + Task 7 버튼 ✓
- 클립보드 복사 + 파일 다운로드 → Task 3,5 `download` 파라미터 + Task 6 `copyExport`/`downloadExportFromBar` ✓
- 용량 임계치 폴백 → Task 6 `EXPORT_WARN_CHARS` + `copyExport` 경고 ✓
- 목차 포함(insight) → Task 1 `_render_insight` ✓
- 통합 리팩터(단일 소스) → Task 2 ✓
- 회귀 보장 → Task 2 스냅샷 ✓
- 에러 처리(404, 클립보드 폴백) → Task 3,5 404 + Task 6 execCommand 폴백 ✓
- 한글 파일명 → Task 3,5 `filename*=UTF-8''` ✓

**Placeholder scan:** 모든 step에 실제 코드/명령 포함, TBD 없음 ✓

**Type consistency:**
- `render_note_markdown(note, mode)` — Task 1 정의, Task 2/3에서 동일 시그니처 호출 ✓
- `render_digest_markdown(project_name, digest, note_titles, mode)` — Task 4 정의, Task 5 호출 일치 ✓
- `estimate_size(text)["chars"]` — Task 1 정의, Task 3/5 사용 일치 ✓
- JS: `setExportMode`/`copyExportFromBar`/`downloadExportFromBar` — Task 6 정의, Task 7 호출 일치, `export-bar-{id}` / `export-bar-digest-{id}` 명명 일관 ✓
