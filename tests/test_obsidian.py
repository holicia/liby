from services.obsidian import clean_tags, render_obsidian_note


def make_note(**over):
    note = {
        "title": '블로그 "글감" 발굴', "type": "youtube",
        "source_url": "https://youtu.be/abc", "summary": "첫 줄\n둘째 줄",
        "key_points": ["핵심1"], "tags": ["블로그 운영"], "paragraphs": [],
        "insights": [], "questions_raised": [],
        "sections": [{"heading": "1. A", "subsections": [{"heading": "1.1 B", "items": [
            {"text": "본문", "t": 65, "quote": "인용"},
            {"lead": "요점", "bullets": ["세부"]},
        ]}]}],
    }
    note.update(over)
    return note


def test_clean_tags():
    tags = ["블로그 운영", "블로그운영", "2026", "C++", "#AI", "liby", "a/b", "여섯", "일곱"]
    assert clean_tags(tags) == ["블로그운영", "C", "AI", "a/b", "여섯", "liby"]
    assert clean_tags([]) == ["liby"]


def test_render_template():
    md = render_obsidian_note(make_note(), "2026-11-28")
    assert md.startswith(
        '---\ntitle: "블로그 \\"글감\\" 발굴"\nNote_Category: Literature\n'
        'Date: 2026-11-28\ntags: [블로그운영, liby]\n출처: "https://youtu.be/abc"\n---\n')
    assert ">[!메모]\n> 첫 줄\n> 둘째 줄\n" in md
    for part in ("## 핵심\n- 핵심1", "## 상세 내용", "### 1. A", "#### 1.1 B",
                 "본문", '> [1:05] "인용"', "- **요점**", "  - 세부"):
        assert part in md
    order = ["## 핵심", "## 상세 내용", "## 내 생각\n- \n", "### 출처\n- https://youtu.be/abc",
             "### 연결 (이유)\n- "]
    assert [md.index(p) for p in order] == sorted(md.index(p) for p in order)


def test_empty_sections_are_omitted():
    md = render_obsidian_note(make_note(key_points=[], sections=[]), "2026-11-28")
    for part in ("## 핵심", "## 상세 내용", "## 인사이트", "## 탐구할 질문"):
        assert part not in md
    assert "## 내 생각" in md and "### 연결 (이유)" in md


def test_paragraphs_used_when_no_sections():
    md = render_obsidian_note(
        make_note(sections=[], paragraphs=[{"text": "문단"}], insights=["i"],
                  questions_raised=["q"]), "2026-11-28")
    assert "## 상세 내용\n" in md and "문단" in md
    assert "## 인사이트\n- i" in md and "## 탐구할 질문\n- q" in md


def test_image_only_section_is_skipped():
    gallery = {"heading": "그림 모음", "subsections": [
        {"heading": "Figures", "items": [{"image": {"file": "s/fig1.png"}}]}]}
    md = render_obsidian_note(make_note(sections=[gallery]), "2026-11-28")
    assert "그림 모음" not in md and "Figures" not in md and "## 상세 내용" not in md


def test_text_note_has_no_url_source():
    md = render_obsidian_note(
        make_note(type="text", source_url="붙여넣은 본문 앞부분\n둘째"), "2026-11-28")
    assert '출처: "직접 입력 텍스트"' in md
    assert "붙여넣은 본문 앞부분" not in md


import os
import unicodedata
from services.obsidian import write_obsidian_note


def test_write_never_overwrites(tmp_path):
    first = write_obsidian_note(make_note(title="제목"), str(tmp_path / "new"))
    with open(first, "w", encoding="utf-8") as f:
        f.write("직접 다듬은 내용")
    second = write_obsidian_note(make_note(title="제목"), str(tmp_path / "new"))
    third = write_obsidian_note(make_note(title="제목"), str(tmp_path / "new"))
    assert [os.path.basename(p) for p in (first, second, third)] == [
        "제목.md", "제목 (2).md", "제목 (3).md"]
    with open(first, encoding="utf-8") as f:
        assert f.read() == "직접 다듬은 내용"
    assert not list((tmp_path / "new").glob("*.tmp"))


def test_upgraded_filename(tmp_path):
    path = write_obsidian_note(make_note(title="제목"), str(tmp_path), upgraded=True)
    assert os.path.basename(path) == "제목 (상세).md"


def test_filename_is_safe(tmp_path):
    title = unicodedata.normalize("NFD", 'a<b>:"/\\|?*[c]#^ 끝.')
    name = os.path.basename(write_obsidian_note(make_note(title=title), str(tmp_path)))
    assert not set(name) & set('<>:"/\\|?*[]#^')
    assert unicodedata.is_normalized("NFC", name) and name.endswith("끝.md")

    long_name = os.path.basename(
        write_obsidian_note(make_note(title="가" * 200), str(tmp_path), upgraded=True))
    assert len(long_name.encode("utf-8")) <= 255 and long_name.endswith(" (상세).md")

    empty = os.path.basename(write_obsidian_note(make_note(title="///"), str(tmp_path)))
    assert empty == "untitled.md"
