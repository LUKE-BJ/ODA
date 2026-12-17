# 정부지원사업 행정업무 도우미 (우리나라 ODA 사업 중심으로) — 작업 규칙

기획: `기획안.md` · 라벨 `labels.md` · 평가표 `rubric.md` · 위원 `committee.md` · 보고서 `report_layout.md`.
웹 앱: `py -I webapp\app.py` → http://127.0.0.1:5174 (A. About ODA / B. 수요조사 정리 / C. 프로젝트별 세부 검토 / D. 세부검토 결과). A 주요사례 갱신: `py -I scripts\about_cases.py`. A 본문은 `about/*.md` 요약(원문 복제 금지 · 원문 링크 유지).
B 위키: 목록에서 고른 자료 → 웹 작업 'wiki'(Claude가 10건씩 묶어 `survey/wiki/W-…/labels/S-XXX.json` 작성, 끝난 건은 건너뜀) → `py -I scripts\survey_wiki.py build W-…`가 문서 생성. 초기화 버튼은 `_trash/`로 옮긴다(삭제 아님).

## C ② 사전조사 — 현재 엔진

수요(PCP) 1건마다 카드 → 유사·동일사례 → 동향조사 → 영향력 분석 → 한 장 브리프를 만든다.
기준은 `기준.md`를 따른다. 승인 절차는 없다. 기준을 바꾸면 `CHANGELOG.md`에 이유와 함께 적는다.
(다음 단계에서 `report_layout.md` 1장의 6개 분야 조사 · 보고서 형식으로 바꾼다.)

| 역할 | 하는 일 | 입력 | 산출물 | 막아 둔 일 |
|---|---|---|---|---|
| 진행자(본 대화) | 순서 진행 · 서브에이전트 호출 · 판정서 저장 · 스크립트 실행 | 전부 | `gates/` 저장 | 본문을 직접 고쳐 게이트 통과시키기 |
| oda-researcher | 카드 · 유사·동일사례 · 동향조사 | `00_text.md`, `input/ref/`, 웹 | `01`~`03`, `sources/` | 중복 판정 · 중요도 |
| oda-analyst | 영향력 분석 · 브리프 | `01`~`03`, `sources/` | `04`, `05` | 새 사실 추가 · 순위 |
| oda-reviewer | 게이트 판정 (읽기 전용) | 판정 대상 파일 + `sources/` + `기준.md` | 판정문(진행자가 저장) | 파일 수정 |

역할 사이에는 위 표의 입력 파일만 넘긴다. 대화 요약을 넘기지 않는다.

1. `py -I scripts\prepare.py` — 입력 점검(G0). 목록 0건 · 원본 없음이면 멈춘다.
2. oda-researcher → `01_card.md` (끝나면 바로 다음 단계)
3. oda-researcher → `02_similar.md`, `03_trend.md` (+ `sources/`) → `py -I scripts\check.py D-XX` → **G2 (oda-reviewer)**
4. oda-analyst → `04_impact.md`, `05_brief.md` → `check.py` → **G3 (oda-reviewer)**
5. 개요 보완: `01_card.md` `## 개요`에서 `(해당없음)`인 칸은 02 · 03을 참고해 `(해당없음) (추천: 내용 — 근거)`로 채운다.

- 판정서는 `work/D-XX/gates/G2_YYMMDD_N.md` 형식(`templates/gate.md`). 보류면 [필수]만 되돌려 고친다. 같은 게이트 두 번째 보류는 남은 [필수]를 `05_brief.md` '모르는 것 · 빠진 단계'에 '검수 미해결: …'로 적고 마무리.
- 같은 국가×분야 동향은 먼저 만든 파일을 재사용한다.

## 웹 앱 작업

- 웹 앱이 띄운 작업은 비대화형(`claude -p`)이라 사람에게 물을 수 없다. 막히면 멈추고 이유를 남긴다. 이 폴더 밖에는 쓰지 않는다.
- 브라우저마다 고유 사용자 표식(쿠키)으로 자기가 올린 자료만 보인다(`input/owners.json`).

## 쓰기 규칙

- 모든 사실 문장 · 표 행에 `[S번호]`를 붙이고 각 파일 끝 `## 출처`에 정의한다(`- [S1] 제목 · 기관 · 발행일 · URL · 파일: sources/S1_짧은이름.pdf`).
- 인용은 원문 글자 그대로. 빈 칸은 도출해서 채우고 `〔추정: 근거〕`, 근거를 못 찾을 때만 `〔원문에 없음〕` · `〔근거 없음〕`.
- 유사·동일사례는 ODA 통합누리집 오픈데이터(`input/ref` 엑셀 → `py -I scripts/ref_search.py`).
- 수치에는 기준연도와 성격(공식통계 · 측정 · 추정 · 업체 자가보고 · 전문가 판단). 제안서 기대효과는 언제나 **업체 자가보고**.
