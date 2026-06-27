# 정리 내용 마크다운 내보내기 (Export to Markdown)

- 작성일: 2026-06-27
- 상태: 설계 승인 대기

## 1. 목적과 워크플로

사용자는 liby에서 정리된 노트/프로젝트 다이제스트를 **Claude Code에 붙여넣어 컨텍스트로 사용**하려고 한다.
현재는 노트 저장 시점에 디스크에 `.md` 파일이 생성되지만, 그 파일을 직접 찾아 열어야 하고
업그레이드·편집된 내용이 파일에 반영되지 않을 수 있다.

이 기능은 **현재 DB 상태 기준으로 그 자리에서 마크다운을 생성**해
**클립보드 복사** 또는 **`.md` 파일 다운로드**로 받게 한다.

## 2. 범위

대상 단위:
- **단일 노트** (note)
- **프로젝트 다이제스트** (project digest)

대상 아님(YAGNI): 다중 노트 선택 내보내기, 프로젝트 전체 노트 일괄 병합, 토픽/검색 결과 묶음.
(추후 확장 가능하나 이번 범위에서 제외.)

## 3. 핵심 설계 결정

### 3.1 단일 마크다운 렌더러로 통합

기존 `services/storage.py::_make_md_content(source_type, source_url, result: SummaryResult, ...)`는
저장 시점의 `SummaryResult`에 묶여 있다. 내보내기는 **DB 노트 dict**(업그레이드·프로젝트 이동 반영)에서 렌더해야 한다.

`SummaryResult`와 노트 dict의 필드는 거의 1:1로 대응한다(`suggested_topic` ↔ `topic`만 이름 차이).
따라서 **본문 렌더 로직을 dict 기반 공용 함수로 추출**하고, 저장 경로는 `SummaryResult`를 dict로
변환해 같은 함수를 호출한다. → 마크다운 포맷이 한 곳에만 존재(드리프트 방지).

### 3.2 서버 렌더링

마크다운 생성은 전부 서버(Python)에서. 프론트(JS) 조립은 로직 이중화 때문에 배제.
클립보드 복사도 서버가 만든 텍스트를 fetch한 뒤 `navigator.clipboard.writeText`로 처리.

## 4. 모듈 — `services/export.py` (신설)

```python
def render_note_markdown(note: dict, mode: str = "insight") -> str
def render_digest_markdown(project_name: str, digest: dict,
                           note_titles: dict[int, str], mode: str = "insight") -> str
def estimate_size(text: str) -> dict   # {"chars": int, "approx_tokens": int}
```

`note`는 `services.storage.get_note()`가 반환하는 dict(JSON 필드는 이미 파싱됨).
`mode`는 `"full"` | `"insight"`, 알 수 없는 값은 `"insight"`로 폴백.

`estimate_size`: `chars = len(text)`, `approx_tokens = ceil(chars / 3)`
(한국어·영어 혼합 보수적 추정; 정확한 토크나이저는 불필요).

### 4.1 노트 — `full` 모드

기존 `.md`와 **동일한 포맷**:
frontmatter(title/type/source/tags/topic/project?/ai_provider/summary_mode/created)
+ `## 요약` + (`## 목차` + 본문 `## 섹션`/`### 서브` + 인용·타임스탬프) 또는 `## 본문`(paragraphs)
또는 `## 핵심 포인트`(옛 key_points) + `## 인사이트` + `## 탐구할 질문`.

날짜·project 등 frontmatter 값은 **렌더러가 받은 dict에서 읽는다**:
- `created`는 dict의 `created` 키 값을 그대로 출력. 저장 경로(섹션 5)는 이 키에 오늘 날짜를
  넣어 기존 동작을 보존하고, 내보내기 라우트는 노트의 `created_at`을 넣어 실제 생성일을 보여준다.
- `project`는 노트의 project_id로 조회된 이름을 라우트(저장 경로는 `save_note`)에서 dict에 주입.

따라서 **바이트 단위 회귀 보장은 저장 경로(섹션 5)에 한정**되고, 내보내기 full 출력은
같은 포맷이되 created가 실제 생성일이라는 점만 다르다.

### 4.2 노트 — `insight` 모드 (기본)

압축본. frontmatter·인용 블록·타임스탬프 제거:

```
# {title}

출처: {source_url}            ← source_url 있을 때만

## 요약
{summary}

## 목차                       ← sections 있을 때만, 헤딩만(본문 없음)
- {sec.heading}
  - {sub.heading}

## 인사이트                   ← insights 있을 때만
- ...

## 핵심 포인트                ← key_points 있을 때만
- ...

## 탐구할 질문                ← questions_raised 있을 때만
- ...
```

빈 섹션은 헤딩째 생략. 모든 섹션이 비면 최소 제목+요약은 출력.

### 4.3 다이제스트 — `full` / `insight`

`digest_json` 구조: `{title, summary, insights, clusters:[{theme, note_ids, description}]}`.

- **full**: `# {title}` + `## 요약` + `## 인덱스`(클러스터별: `### {theme}` + description + 노트 제목 목록 `- #{id} {title}`) + 미분류 노트 그룹 + `## 핵심 인사이트`.
- **insight**: `# {title}` + `## 요약` + `## 테마`(theme 이름만 `- {theme}`) + `## 핵심 인사이트`. 노트 제목 나열·description 생략.

`note_titles`(id→title)와 미분류 id 계산은 라우트에서 `list_notes_for_digest`로 수행해 넘긴다
(`routers/projects.py::_render_digest_panel`의 기존 로직 재사용).

## 5. 저장 경로 리팩터 (`services/storage.py`)

- `_make_md_content`의 본문 생성 부분을 `services/export.py::render_note_markdown(note_dict, "full")` 호출로 대체.
- `save_note`는 `SummaryResult` + `source_type/source_url/ai_provider/proj_name`을 노트 dict로 변환 후 렌더러 호출.
  - 매핑: `suggested_topic`→`topic`, `created_at`→저장 시 오늘 날짜(기존 동작 유지).
- **회귀 보장**: 리팩터 전후 `_make_md_content` 출력이 바이트 단위로 동일해야 한다(테스트로 고정).

## 6. 라우트

### 6.1 단일 노트 — `routers/items.py`

```
GET /api/items/{note_id}/export?mode=insight|full&download=0|1
```
- 노트 조회 → 없으면 404.
- `download=1`: `Content-Disposition: attachment; filename="{safe_title}-{mode}.md"` 첨부.
- `download=0`: 인라인 `PlainTextResponse(media_type="text/markdown; charset=utf-8")`.
- 응답 헤더에 `X-Export-Chars`(estimate_size) 포함 → 프론트가 임계치 판단에 사용 가능(또는 본문 길이로 직접 판단).

### 6.2 다이제스트 — `routers/projects.py`

```
GET /api/projects/{project_id}/digest/export?mode=insight|full&download=0|1
```
- 다이제스트 없으면 404(프론트는 버튼을 다이제스트 존재 시에만 노출).
- 그 외 단일 노트와 동일한 응답 규약.

## 7. 프론트엔드 UI

### 7.1 공통 — `base.html` 전역 `<script>`에 헬퍼 추가

```js
function showToast(msg)            // 화면 하단 고정 토스트(2~3초 자동 소멸). 기존 토스트 없음 → 신설.
async function copyExport(url, warnChars)
  // url(download=0) fetch → text → navigator.clipboard.writeText
  // 실패(비 HTTPS 등) 시 textarea+execCommand 폴백, 그래도 실패면 "파일 다운로드 이용" 토스트
  // text.length > warnChars 이면 "용량이 큽니다(N자) — 파일 저장을 권장합니다" 토스트(복사는 수행)
```

`warnChars` 기본값은 `config.EXPORT_WARN_CHARS`를 템플릿에서 주입(아래 8 참조).

### 7.2 배치

- **단일 노트**: `partials/note_detail_modal.html` + `read.html`에
  `[📋 복사] [⬇ .md]` 버튼 + 모드 토글(압축/전체, 기본 압축).
  - 토글 상태는 버튼 data-attribute로 관리, 클릭 시 url의 `mode` 파라미터 결정.
- **다이제스트**: `partials/project_digest.html`의 `cached` 블록 헤더에 동일 버튼(복사/다운로드 + 토글).
- 복사 버튼 → `copyExport()`; 다운로드 버튼 → `download=1` URL로 이동(앵커/`window.location`).

## 8. 설정 — `config.py`

```python
EXPORT_WARN_CHARS: int = int(os.getenv("EXPORT_WARN_CHARS", "40000"))
```
- 기본 40,000자 ≈ 단일 붙여넣기로 무난한 양(대략 1.3만 토큰 내외).
- 단일 노트·다이제스트는 대개 이 아래라 안전망 성격. 초과 시 복사는 되지만 파일 저장을 권장.

## 9. 에러 처리

- 노트/다이제스트 없음 → 404.
- 다이제스트 미생성 프로젝트 → 내보내기 버튼 자체를 렌더 안 함(`cached` 있을 때만).
- `navigator.clipboard` 미지원/거부 → execCommand 폴백 → 그래도 실패 시 다운로드 안내 토스트.
- 빈 노트 필드 → 해당 섹션 생략, 크래시 없음.

## 10. 테스트

`tests/test_export.py`:
- `render_note_markdown`:
  - sections 노트(신규 text/refs 스키마) — full/insight 각각.
  - paragraphs 노트(quick) — full/insight.
  - 옛 key_points 노트 — full/insight.
  - insight 모드: frontmatter·`>` 인용·타임스탬프가 없는지 단언; 목차 헤딩이 있는지 단언.
- `render_digest_markdown`: full(인덱스·노트 제목 포함) / insight(테마만) 분기.
- `estimate_size`: 길이·토큰 추정.

`tests/test_storage.py`(또는 신규):
- **회귀**: 리팩터 후 `_make_md_content`(=save 경로) 출력이 기존 고정 스냅샷과 동일.

`tests/test_routes_items.py` / `test_routes_projects.py`:
- `export` 200 + 본문, `download=1` 시 `Content-Disposition` 헤더, 404, `mode` 분기.

## 11. 변경 파일 요약

신규:
- `services/export.py`
- `tests/test_export.py`

수정:
- `services/storage.py` — `_make_md_content` → 공용 렌더러 위임, `save_note` dict 변환.
- `routers/items.py` — `export` 라우트.
- `routers/projects.py` — `digest/export` 라우트.
- `config.py` — `EXPORT_WARN_CHARS`.
- `templates/base.html` — `showToast` / `copyExport` 헬퍼.
- `templates/partials/note_detail_modal.html`, `templates/read.html`,
  `templates/partials/project_digest.html` — 버튼·토글.
- 관련 테스트 파일.

## 12. 비목표 (Non-goals)

- 다중 노트/토픽/검색결과 일괄 내보내기.
- PDF 그림의 export 포함(insight는 텍스트만; full은 기존 `.md`와 동일하게 그림 경로 문자열만 유지).
- 클립보드 외 외부 연동(공유 링크 등).
