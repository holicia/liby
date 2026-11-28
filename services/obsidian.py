"""Obsidian 문헌 노트 초안 내보내기. liby 자체 vault 출력(services/export.py)과는 별개다."""
import json
import re

from services.export import _ts

_MAX_TAGS = 5
_SOURCE_TAG = "liby"


def clean_tags(tags: list[str]) -> list[str]:
    """Obsidian에서 쓸 수 있는 태그로 정리해 앞 5개 + 'liby'를 반환."""
    out: list[str] = []
    seen = {_SOURCE_TAG}
    for tag in tags or []:
        cleaned = re.sub(r"[^\w/-]", "", str(tag)).strip("-/")
        if not cleaned or cleaned.isdigit() or cleaned.lower() in seen:
            continue
        seen.add(cleaned.lower())
        out.append(cleaned)
    return out[:_MAX_TAGS] + [_SOURCE_TAG]


def _quote_lines(entry: dict) -> list[str]:
    refs = entry.get("refs") or (
        [{"t": entry["t"], "snippet": entry["quote"]}]
        if entry.get("quote") and "t" in entry else []
    )
    lines = []
    for ref in refs:
        snippet = ref.get("snippet", "")
        if not snippet:
            continue
        ts = f"[{_ts(ref['t'])}] " if "t" in ref else ""
        lines.append(f'> {ts}"{snippet}"')
    return lines


def _item_lines(item: dict) -> list[str]:
    """섹션 항목 하나를 렌더링. 글이 없는 항목(그림만 있는 항목)은 빈 리스트."""
    if "text" in item:
        lines = ([item["text"]] if item["text"] else []) + _quote_lines(item)
    elif item.get("lead") or item.get("bullets"):
        ts = f" ({_ts(item['t'])})" if "t" in item else ""
        lines = [f"- **{item.get('lead', '')}**{ts}"]
        lines += [f"  - {b}" for b in item.get("bullets", [])]
    else:
        lines = []
    return lines + [""] if lines else []


def _detail_lines(note: dict) -> list[str]:
    lines: list[str] = []
    for section in note.get("sections") or []:
        section_lines: list[str] = []
        for sub in section.get("subsections", []):
            body = [line for item in sub.get("items", []) for line in _item_lines(item)]
            if body:
                section_lines += [f"#### {sub['heading']}", ""] + body
        if section_lines:
            lines += [f"### {section['heading']}", ""] + section_lines
    if lines or note.get("sections"):
        return lines
    for paragraph in note.get("paragraphs") or []:
        lines += [paragraph["text"], *_quote_lines(paragraph), ""]
    return lines


def render_obsidian_note(note: dict, today: str) -> str:
    # text 노트의 source_url은 본문 앞부분이라 출처로 쓸 수 없다.
    source = "직접 입력 텍스트" if note.get("type") == "text" else (note.get("source_url") or "")
    lines = [
        "---",
        f"title: {json.dumps(note.get('title', ''), ensure_ascii=False)}",
        "Note_Category: Literature",
        f"Date: {today}",
        f"tags: [{', '.join(clean_tags(note.get('tags')))}]",
        f"출처: {json.dumps(source, ensure_ascii=False)}",
        "---",
        "",
        ">[!메모]",
        *[f"> {line}" for line in (note.get("summary") or "").splitlines()],
        "",
    ]
    if note.get("key_points"):
        lines += ["## 핵심", *[f"- {p}" for p in note["key_points"]], ""]
    details = _detail_lines(note)
    if details:
        lines += ["## 상세 내용", *details]
    for heading, key in (("## 인사이트", "insights"), ("## 탐구할 질문", "questions_raised")):
        if note.get(key):
            lines += [heading, *[f"- {v}" for v in note[key]], ""]
    lines += ["## 내 생각", "- ", "", "### 출처", f"- {source}", "", "### 연결 (이유)", "- ", ""]
    return "\n".join(lines)
