"""Obsidian 문헌 노트 초안 내보내기. liby 자체 vault 출력(services/export.py)과는 별개다."""
import json
import os
import re
import tempfile
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

from services.export import _ts

KST = ZoneInfo("Asia/Seoul")

_MAX_TAGS = 5
_SOURCE_TAG = "liby"
_MAX_TITLE_BYTES = 200  # 접미사와 확장자를 더해도 255바이트를 넘지 않게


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
    """섹션 항목 하나를 렌더링. 글이 없거나 그림 설명뿐인 항목은 빈 리스트."""
    # 그림은 옮기지 않으므로 갤러리 항목(본문 == 그림 설명)은 의미가 없다.
    image = item.get("image")
    if image and item.get("text") == image.get("caption"):
        return []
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


def _safe_title(title: str) -> str:
    """파일명이자 위키링크 대상이 되는 제목. 공백은 유지한다."""
    name = unicodedata.normalize("NFC", title or "")
    name = " ".join(name.split())
    name = re.sub(r'[<>:"/\\|?*\[\]#^\x00-\x1f]', "", name)
    name = name.encode("utf-8")[:_MAX_TITLE_BYTES].decode("utf-8", "ignore")
    return name.strip(". ") or "untitled"


def _claim_path(export_dir: str, stem: str) -> str:
    """아직 없는 이름을 빈 파일로 선점한다. 기존 파일은 절대 열지 않는다."""
    number = 1
    while True:
        suffix = "" if number == 1 else f" ({number})"
        path = os.path.join(export_dir, f"{stem}{suffix}.md")
        try:
            with open(path, "x"):
                return path
        except FileExistsError:
            number += 1


def write_obsidian_note(note: dict, export_dir: str, upgraded: bool = False) -> str:
    """note를 export_dir에 새 파일로 쓰고 경로를 반환. 실패하면 예외."""
    content = render_obsidian_note(note, datetime.now(KST).strftime("%Y-%m-%d"))
    os.makedirs(export_dir, exist_ok=True)
    stem = _safe_title(note.get("title", "")) + (" (상세)" if upgraded else "")
    path = _claim_path(export_dir, stem)
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(suffix=".tmp", dir=export_dir)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.chmod(tmp, 0o644)  # mkstemp 기본 0600이면 동기화 도구가 못 읽을 수 있다
        os.replace(tmp, path)
    except BaseException:
        for leftover in (tmp, path):
            if leftover and os.path.exists(leftover):
                os.unlink(leftover)
        raise
    return path
