# ODA_IDEA_search — ODA 자료 · 아이디어 검토 참고자료 도구

> 함께 보기: 수요조사 정리부터 검토위원회 참고자료까지 만드는 [ODA 행정업무 도우미](ODA_%ED%96%89%EC%A0%95%EC%97%85%EB%AC%B4%EB%8F%84%EC%9A%B0%EB%AF%B8/)

ODA 사업계획서 · RFP · PCP(개념서)를 올리거나 아이디어를 적으면, 내용을 정리하고 관련 자료를 찾아
**사실관계를 확인 · 검토할 수 있는 참고 자료집**을 만들어 주는 로컬 웹 앱입니다.
작업은 [Claude Code](https://claude.com/claude-code)의 서브에이전트 팀이 비대화형으로 끝까지 진행합니다.

> 이 도구의 결과는 검토 보조 자료입니다. 중복 판정 · 중요도 · 우선순위는 매기지 않고 사람의 판단으로 남겨 둡니다.

## 무엇을 만들어 주나

자료 1건마다 아래 순서로 끝까지 자동 진행합니다.

| 단계 | 산출물 | 내용 |
|---|---|---|
| 내용 추출 | `00_text.md` | hwp · hwpx · pdf · docx · 이미지(OCR)를 텍스트로 |
| 개요 카드 | `01_card.md` | 사업명 · 수원국명 · 수총기관(수원총괄기관) · 수원기관 · 수행기관 · 사업기간 · 사업비 · 사업개요 + 상세 항목 |
| 유사 · 동일사례 | `02_similar.md` | ODA 통합누리집 오픈데이터(연도별 ODA 사업목록)를 자동 검색해 같은 점 · 다른 점 정리 |
| 동향 | `03_trend.md` | 대상국 정책 · 수요 · 기술 · 다른 공여기관 · 리스크 |
| 기대효과 · 영향 | `04_impact.md` | OECD DAC 6개 기준(적절성 · 일관성 · 효과성 · 효율성 · 영향 · 지속가능성) |
| 검토 브리프 | `05_brief.md` | 주요 이슈 · 쟁점사항 · 논의 필요사항 · 모르는 것 |
| 내부 검수 | `gates/` | 읽기 전용 검수 에이전트가 출처 대조 · 규칙 점검(G2 · G3) |

- 원문에 없는 개요 칸은 `(해당없음)` 아래에 유사사례 · 관련 사례를 참고한 `(추천: …)`을 붙입니다.
- 모든 사실 문장에 `[S번호]` 출처를 달고, 웹 자료 원문은 `sources/`에 저장합니다. 추정한 값은 `〔추정: 근거〕`로 표시합니다.
- 결과는 **MD · JSON · HWPX · PDF**로 내려받습니다(자료별 · 아이디어별 · 전체 개요 표).
- 아이디어 메모는 주장 확인 · 열린 질문 · 관련 과거 ODA 사업을 정리합니다.

## 필요한 것

- Windows 10/11 (PDF 한글 글꼴로 `C:\Windows\Fonts\malgun.ttf`를 씁니다)
- Python 3.11 이상
- [Claude Code](https://claude.com/claude-code) CLI(`claude`) — 로그인된 상태
- [kordoc](https://www.npmjs.com/package/kordoc) CLI — 문서 텍스트 추출(`npm i -g kordoc`)
- ODA 사업목록 엑셀 — [`input/ref/README.md`](input/ref/README.md)대로 직접 내려받아 넣기

## 바로 열기 (Windows)

1. `start_windows.bat`을 더블클릭합니다. 처음 한 번은 필요한 파이썬 패키지를 설치하고, 프로그램을 켠 뒤 안내 페이지를 엽니다.
2. 안내 페이지(`ODA_IDEA_search.html`)는 프로그램이 켜지면 자동으로 작업 화면(http://127.0.0.1:5173)으로 넘어갑니다.
3. 프로그램이 켜져 있을 때는 `ODA_IDEA_search.html`만 더블클릭해도 바로 열립니다. 검은 창을 닫으면 프로그램이 꺼집니다.

## 설치 · 실행 (직접)

```powershell
py -m pip install -r requirements.txt
claude            # 처음 한 번: /login 으로 로그인 후 종료
py -I webapp\app.py
```

브라우저에서 http://127.0.0.1:5173 을 엽니다.

1. **사업계획서 또는 RFP, PCP 업로드**: 파일을 고르고 '올리고 시작' → 끝까지 자동 진행
2. **아이디어 적기**: 메모를 적고 '관련 내용 찾아보기'
3. 목록에서 항목을 골라 단계별 진행 상황 · 문서 · 작업 로그를 보고, 완성되면 자료집을 내려받습니다.

명령줄로만 쓸 때:

```powershell
py -I scripts\prepare.py                 # input/수요목록.csv의 원본을 추출하고 양식 복사
py -I scripts\ref_search.py 베트남 태양광 # ODA 사업목록 검색
py -I scripts\check.py D-01              # 산출물 규칙 점검
py -I scripts\export_docs.py D-01 pdf out.pdf
```

## 폴더 구조

```
start_windows.bat     더블클릭 실행(패키지 설치 → 서버 켜기 → 안내 페이지 열기)
ODA_IDEA_search.html  안내 · 바로 열기 페이지
.claude/agents/   서브에이전트 정의 (researcher · analyst · reviewer · idea-scout)
CLAUDE.md         작업 규칙 (에이전트가 따르는 순서 · 게이트 · 쓰기 규칙)
기준.md            검색 규칙 · 동향 항목 · DAC 표 · 검수 질문 (초안)
CHANGELOG.md      규칙을 바꾼 기록과 이유
scripts/          prepare · check · ref_search · ref_prepare · overview · export_docs
templates/        단계별 양식
webapp/           Flask 앱(app.py)과 화면(index.html)
input/            pcp/(올린 원본) · ref/(ODA 사업목록 엑셀) · 수요목록.csv
```

실행 중에 생기는 `work/` · `ideas/` · `jobs/` · `outputs/` · `input/owners.json`과 올린 원본은 `.gitignore`로 저장소에서 뺍니다.

## 알아 둘 점

- **로컬 전용**: 127.0.0.1에서만 열립니다. 외부에 공개하는 서버로 쓰도록 만들지 않았습니다.
- **사용자 구분은 브라우저 쿠키 기준**입니다(로그인 아님). 다른 브라우저 · 시크릿 창은 다른 사용자로 보입니다.
- 웹 앱이 띄운 작업은 `claude -p`를 `--permission-mode acceptEdits`와 제한된 도구 목록(`ALLOWED_TOOLS`)으로 실행하며, 이 폴더 밖에는 쓰지 않도록 지시합니다.
- ODA 통합누리집 데이터의 이용 조건은 해당 사이트의 안내를 따르세요.

## 라이선스

[MIT](LICENSE) © 2026 luke_bj — 코드는 자유롭게 쓰고 고칠 수 있으며, 저작권 표시를 남겨 주세요. ODA 통합누리집 데이터는 이 라이선스에 포함되지 않으며 해당 사이트의 이용 조건을 따릅니다.
