import json
from services.export import render_note_markdown, estimate_size
from services.export import render_digest_markdown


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


def test_full_mode_title_with_quote_is_escaped():
    md = render_note_markdown(_base_note(title='He said "hi"'), "full")
    assert 'title: "He said \\"hi\\""' in md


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
