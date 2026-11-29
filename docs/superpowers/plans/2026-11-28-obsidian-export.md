# Obsidian Export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** liby가 요약을 저장할 때 Memobox에 태그와 템플릿을 갖춘 문헌 노트 초안을 자동으로 만든다.

**Architecture:** 새 모듈 `services/obsidian.py`가 렌더링과 파일 쓰기를 맡는다. `services/storage.py`의 `save_note`와 `upgrade_to_detailed`가 DB 커밋 후 이를 호출하므로 라우터는 바꾸지 않는다. Docker는 Memobox 하위 폴더 하나만 `/obsidian`으로 마운트한다.

**Tech Stack:** Python 3 표준 라이브러리, pytest(`asyncio_mode = auto`), Docker Compose v2.

**Spec:** `docs/superpowers/specs/2026-11-28-obsidian-export-design.md`

## Global Constraints

- Memobox의 기존 파일을 수정, 덮어쓰기, 삭제하지 않는다.
- 내보내기 실패가 liby 저장을 실패시키지 않는다. 경고 로그만 남긴다.
- `OBSIDIAN_EXPORT_DIR`이 비어 있으면 기능이 꺼진다(기본값).
- 대상 폴더: `C:\Projects\Memobox\Resources\Zetelkasten\Book\liby\`. 사용자 `.env`의 `OBSIDIAN_HOST_DIR`로만 지정한다.
- 임시 파일(`*.tmp`)에 쓴 뒤 `os.replace`로 교체한다.
- 새 의존성 없음, 추가 AI 호출 없음, Memobox에 git 커밋 없음, 기존 `data/vault` 출력은 바이트 동일.
- 작업 브랜치: `feat/obsidian-export`. `.gitignore`, `docker-compose.yml`, `templates/`의 기존 미커밋 변경과 미추적 파일은 커밋에 섞지 않는다.
- 공개 저장소다. `.githooks/pre-commit`을 우회하지 않는다.

## Review Focus

1. 긴 한글 제목, 금지 문자, NFD 제목: 유효하고 255바이트 이하인 NFC 파일명이 나와야 한다 (Task 2).
2. 여러 줄 요약: callout이 중간에 끊기지 않아야 한다 (Task 1).
3. 그림만 있는 PDF 갤러리 섹션: 빈 제목만 남지 않아야 한다 (Task 1).
4. 대상 폴더를 만들거나 쓸 수 없음: liby 저장은 성공해야 한다 (Task 3).
5. 환경 변수가 설정된 PC에서 테스트 실행: 실제 Memobox에 파일이 생기면 안 된다 (Task 3).

---

### Task 1: 템플릿 렌더링

**Files:**
- Create: `services/obsidian.py`
- Test: `tests/test_obsidian.py`

**Interfaces:**
- Consumes: `services.export._ts(sec) -> str`
- Produces: `clean_tags(tags: list[str]) -> list[str]`, `render_obsidian_note(note: dict, today: str) -> str`. `note`는 `storage.get_note`의 반환 형태(`title, type, source_url, summary, key_points, sections, paragraphs, insights, questions_raised, tags`).

- [ ] **Step 1: 브랜치 생성** — `git switch -c feat/obsidian-export`

- [ ] **Step 2: 실패하는 테스트 작성**

```python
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
```

- [ ] **Step 3: 실패 확인** — `python -m pytest tests/test_obsidian.py -q`, 예상: `ModuleNotFoundError: services.obsidian`

- [ ] **Step 4: `services/obsidian.py` 구현**

- `clean_tags`: 태그마다 `re.sub(r"[^\w/-]", "", tag)` 후 앞뒤 `-/` 제거. 빈 값, 숫자뿐인 값, 대소문자 무시 중복, `liby`를 빼고 앞 5개를 취한 뒤 `liby`를 덧붙인다.
- `render_obsidian_note`: 섹션 순서와 형식은 spec의 `## 템플릿`을 따른다. frontmatter의 `title`, `출처`는 `json.dumps(..., ensure_ascii=False)`. `text` 유형의 출처는 `직접 입력 텍스트`. 인용과 타임스탬프 형식은 `services/export.py`의 `_render_full`과 같게 한다. 텍스트나 lead/bullets가 하나도 없는 subsection과 section은 건너뛴다.

- [ ] **Step 5: 통과 확인** — 같은 명령, 예상: 6 passed

- [ ] **Step 6: 커밋**

```bash
git add services/obsidian.py tests/test_obsidian.py docs/superpowers/specs/2026-11-28-obsidian-export-design.md docs/superpowers/plans/2026-11-28-obsidian-export.md
git commit -m "feat(obsidian): 문헌 노트 템플릿 렌더링"
```

---

### Task 2: 덮어쓰지 않는 파일 쓰기

**Files:**
- Modify: `services/obsidian.py`
- Test: `tests/test_obsidian.py`

**Interfaces:**
- Consumes: Task 1의 `render_obsidian_note`
- Produces: `write_obsidian_note(note: dict, export_dir: str, upgraded: bool = False) -> str` (생성한 파일의 경로 반환, 실패 시 예외). `Date`는 KST 오늘.

- [ ] **Step 1: 실패하는 테스트 작성** (기존 파일에 추가)

```python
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
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_obsidian.py -q`, 예상: `ImportError: write_obsidian_note`

- [ ] **Step 3: `write_obsidian_note` 구현**

- 파일명: NFC 정규화, 금지 문자와 제어 문자 제거, 공백은 하나로 합쳐 유지, 앞뒤 공백과 점 제거. 제목 부분은 UTF-8 200바이트에서 글자 경계로 자른다.
- 이름 선점: `open(path, "x")`가 `FileExistsError`면 다음 번호를 시도한다. 선점한 뒤 `tempfile.mkstemp(suffix=".tmp", dir=export_dir)`에 UTF-8로 쓰고 `os.replace`한다. `mkstemp`는 권한이 0600이므로 교체 전에 `os.chmod(tmp, 0o644)`.
- 실패하면 임시 파일과 선점한 빈 파일을 지우고 예외를 다시 던진다.

- [ ] **Step 4: 통과 확인** — 같은 명령, 예상: 9 passed

- [ ] **Step 5: 커밋**

```bash
git add services/obsidian.py tests/test_obsidian.py
git commit -m "feat(obsidian): 덮어쓰지 않는 원자적 파일 쓰기"
```

---

### Task 3: 저장과 상세 분석에 연결

**Files:**
- Modify: `config.py` (`VAULT_PATH` 아래), `services/storage.py` (`save_note`, `upgrade_to_detailed`), `tests/conftest.py`
- Test: `tests/test_obsidian.py`

**Interfaces:**
- Consumes: Task 2의 `write_obsidian_note`, `storage.get_note(db_path, note_id) -> dict | None`
- Produces: `config.OBSIDIAN_EXPORT_DIR: str` (환경 변수, 기본 `""`), `storage._export_to_obsidian(db_path: str, note_id: int, upgraded: bool = False) -> None` (예외를 던지지 않음)

- [ ] **Step 1: `tests/conftest.py`에 autouse fixture 추가**

```python
@pytest.fixture(autouse=True)
def _disable_obsidian_export(monkeypatch):
    """개발 PC의 환경 변수 때문에 테스트가 실제 vault에 쓰지 않게 한다."""
    monkeypatch.setattr(config, "OBSIDIAN_EXPORT_DIR", "", raising=False)
```

- [ ] **Step 2: 실패하는 테스트 작성** (`tests/test_obsidian.py`에 추가, `db_path`는 conftest fixture)

```python
import config
from services.ai.base import SummaryResult
from services.storage import save_note, upgrade_to_detailed, delete_note, get_note


def make_result(**over):
    kw = dict(title="노트", language="ko", word_count=1, reading_time_min=1, sections=[],
              summary="요약", key_points=["핵심"], tags=["AI"], suggested_topic="",
              summary_mode="quick", cost_usd=0.0, models_used=["m"])
    kw.update(over)
    return SummaryResult(**kw)


async def _save(db_path, tmp_path):
    return await save_note(db_path, str(tmp_path / "vault"), "youtube",
                           "https://youtu.be/abc", make_result(), "claude-cli")


async def test_disabled_by_default(db_path, tmp_path):
    await _save(db_path, tmp_path)
    assert [p for p in tmp_path.rglob("*.md") if "vault" not in p.parts] == []


async def test_save_upgrade_delete(db_path, tmp_path, monkeypatch):
    out = tmp_path / "obsidian"
    monkeypatch.setattr(config, "OBSIDIAN_EXPORT_DIR", str(out))
    note_id = await _save(db_path, tmp_path)
    original = (out / "노트.md").read_text(encoding="utf-8")
    await upgrade_to_detailed(db_path, note_id, make_result(
        summary_mode="detailed", insights=["새 인사이트"]))
    assert (out / "노트.md").read_text(encoding="utf-8") == original
    assert "새 인사이트" in (out / "노트 (상세).md").read_text(encoding="utf-8")
    await delete_note(db_path, note_id)
    assert sorted(p.name for p in out.iterdir()) == ["노트 (상세).md", "노트.md"]


async def test_export_failure_does_not_fail_save(db_path, tmp_path, monkeypatch, caplog):
    blocker = tmp_path / "blocker"
    blocker.write_text("폴더가 아님", encoding="utf-8")
    monkeypatch.setattr(config, "OBSIDIAN_EXPORT_DIR", str(blocker))
    note_id = await _save(db_path, tmp_path)
    assert (await get_note(db_path, note_id))["title"] == "노트"
    assert "Obsidian" in caplog.text
```

- [ ] **Step 3: 실패 확인** — `python -m pytest tests/test_obsidian.py -q`, 예상: `test_save_upgrade_delete`와 실패 로그 테스트가 FAIL

- [ ] **Step 4: 구현**

`_export_to_obsidian`: 설정이 비어 있으면 즉시 반환. 아니면 `get_note`로 읽어 `write_obsidian_note`를 호출하고, 모든 `Exception`을 `logger.warning("Obsidian 내보내기 실패 ...", exc_info=True)`로 처리한다. `save_note`는 커밋 후 `lastrowid`로, `upgrade_to_detailed`는 커밋 후 `upgraded=True`로 호출한다. 두 호출 모두 DB 연결 블록 밖에 둔다.

- [ ] **Step 5: 전체 테스트** — `python -m pytest -q`, 예상: 342 passed (기존 330 + 12)

- [ ] **Step 6: 커밋**

```bash
git add config.py services/storage.py tests/conftest.py tests/test_obsidian.py
git commit -m "feat(obsidian): 요약 저장·상세 분석 시 자동 내보내기"
```

---

### Task 4: Docker 설정, 문서, 실제 확인

**Files:**
- Modify: `docker-compose.yml` (liby 서비스), `.env.example` (`저장 경로` 아래), `README.md`, `README.ko.md`
- 로컬 전용, 커밋 안 함: `.env`

**Interfaces:**
- Consumes: Task 3의 `OBSIDIAN_EXPORT_DIR`
- Produces: 사용자 설정 키 `OBSIDIAN_HOST_DIR`

- [ ] **Step 1: compose 수정**

liby의 `environment`에 `OBSIDIAN_EXPORT_DIR: ${OBSIDIAN_HOST_DIR:+/obsidian}`, `volumes`에 `- ${OBSIDIAN_HOST_DIR:-./data/obsidian}:/obsidian`.

- [ ] **Step 2: 문서** — `.env.example`에 빈 `OBSIDIAN_HOST_DIR=`와 설명(비우면 꺼짐, 폴더 절대 경로)을 넣고, 두 README의 설정 설명에 같은 내용 한 줄을 추가한다. 예시 경로에 개인 경로를 쓰지 않는다.

- [ ] **Step 3: 설정 해석 확인**

`docker compose config liby`를 `OBSIDIAN_HOST_DIR` 없이 한 번, 있이 한 번 실행한다. 예상: 없으면 `OBSIDIAN_EXPORT_DIR: ""`, 있으면 `/obsidian`이고 볼륨 source가 지정 경로. 출력에 비밀값이 포함되므로 `OBSIDIAN` 관련 줄만 본다.

- [ ] **Step 4: 커밋** — `docker-compose.yml`에는 기존 미커밋 변경(bridge의 `swing_stock` 마운트)이 있다. liby 서비스 hunk만 `git apply --cached`로 올리고 `git diff --cached docker-compose.yml`에 `swing_stock`이 없는지 확인한다.

```bash
git add .env.example README.md README.ko.md
git commit -m "feat(obsidian): Docker 마운트와 설정 문서"
```

- [ ] **Step 5: 실제 확인 (사용자에게 먼저 확인)** — 실행 중인 컨테이너를 재생성하고 실제 Memobox에 파일을 만든다.

1. `.env`에 `OBSIDIAN_HOST_DIR=C:\Projects\Memobox\Resources\Zetelkasten\Book\liby` 추가
2. `docker compose --profile bridge up -d --build liby`
3. liby에서 짧은 텍스트 1건 요약
4. 예상: 위 폴더에 `.md` 1개, frontmatter가 YAML로 파싱되고 Obsidian에서 속성과 태그가 보임. `docker compose logs liby`에 `Obsidian` 경고 없음

분석이 실패하면 bridge 로그인 만료(401)부터 확인한다.
