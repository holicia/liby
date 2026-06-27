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
