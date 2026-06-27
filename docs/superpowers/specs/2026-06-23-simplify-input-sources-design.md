# 입력 소스 단순화 — YouTube / PDF / Text (2026-06-23)

## 배경 / 목표

현재 입력 소스는 YouTube · PDF · Code · Text · Markdown 5종이다. 이 중
**Code · Text · Markdown** 세 가지는 활용도가 낮다. liby의 핵심은 영상·문서
요약(YouTube, PDF)이며, 나머지는 부가 입력에 가깝다.

목표: 입력 소스를 **YouTube · PDF · Text** 3종으로 축소한다.
- **Text/Markdown 통합**: 둘 다 "텍스트 붙여넣기"이고 AI 처리도 동일한
  `TIER2_PROMPT`를 쓴다(라벨만 다름). Text 하나로 합치고 마크다운 붙여넣기도 Text로 받는다.
- **Code 제거**: GitHub URL fetch(`extract_github_repo`)와 전용 `TIER2_CODE_PROMPT`를
  포함해 완전히 제거한다.

## 결합도 (조사 결과)

- 진입점: `base.html` nav 탭 + 입력 폼(`input_text/markdown/code.html`) + 라우터
  (`text.py`/`markdown.py`/`code.py`, `main.py` 등록).
- Code 전용 의존: `services/extractor.extract_github_repo`, `TIER2_CODE_PROMPT`
  (claude/bridge/openai 3곳의 `source_type=="code"` 분기).
- 디스코드 봇: `bot_core.py`는 비-YouTube 입력을 `text`로 폴백한다.
  **→ 사용자가 디스코드 미사용 확인.** text 경로는 통합 후에도 유지되므로 무관.
- 기존 DB(`liby.db`): youtube 30, text 2, code 1, pdf 2, markdown 0.
- 업그레이드(상세 정리) 경로: 비-YouTube는 `provider.run_tier3(summary)` 기반이라
  `source_type`과 무관. CODE_PROMPT 제거해도 기존 code 노트 재분석은 깨지지 않는다.

## 변경 사항

### 1. UI (`templates/`)
- `base.html` nav 탭 → `[("YouTube","youtube"),("PDF","pdf"),("Text","text")]`.
- `partials/input_text.html` placeholder → "분석할 텍스트나 마크다운을 붙여넣으세요…".
- `partials/input_markdown.html`, `partials/input_code.html` 삭제.

### 2. 라우터 (`routers/`)
- `code.py`, `markdown.py` 삭제.
- `main.py`: 두 라우터 import·`include_router` 제거,
  `/partials/input/{tab}`의 `valid_tabs`에서 `code`·`markdown` 제거.

### 3. AI 레이어 (`services/ai/`)
- `claude.py`: `TIER2_CODE_PROMPT` 정의 삭제 + `source_type=="code"` 분기 제거(항상 `TIER2_PROMPT`).
- `bridge.py`, `openai_provider.py`: 동일 분기 제거 + import에서 `TIER2_CODE_PROMPT` 제거.

### 4. 추출기 (`services/extractor.py`)
- `extract_github_repo` 삭제(code 전용, 외부 참조 없음). `youtube_video_id` 등은 유지.

### 5. 테스트
- `tests/test_routes_markdown.py` 삭제.
- `tests/test_routes_provider_routing.py`(`/api/text`)는 유지.

## 범위 밖
- DB 마이그레이션·기존 노트 삭제 없음(text 2 + code 1 보존, 표시/열람/상세 정리 정상).
- YouTube/PDF 로직 변경 없음.

## 검증
- `pytest` 통과.
- 서버 기동 후 nav 탭이 YouTube/PDF/Text 3종인지, Text 입력이 정상 분석되는지 확인.
