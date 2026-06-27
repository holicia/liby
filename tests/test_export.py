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
