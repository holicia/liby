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
        f"title: {json.dumps(note.get('title', ''), ensure_ascii=False)}",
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
    # 후행 개행 없음 — 저장 경로(.md)와 바이트 동일성 유지 (tests/test_storage_export_regression.py)
    return "\n".join(lines)
