# ODA 행정업무 도우미 — 정부지원사업 행정업무 도우미 (우리나라 ODA 사업 중심으로)

수요조사 자료를 올리면 **목록 · 위키 · 현황 그래프**로 정리하고, 검토할 사업을 골라 **사전조사 → 가상 검토위원회 → 위원회 참고자료**까지 만들어 주는 로컬 웹 앱입니다.
작업은 [Claude Code](https://claude.com/claude-code)의 서브에이전트 팀이 비대화형으로 진행합니다.

> **이 도구의 결과는 참고자료입니다.** 위원회에는 사실과 확인 필요 사항만 제공하고, **AI 점수 · 순위는 내부 점검용으로만 두며 위원회에 제공하지 않습니다**(확증편향 방지). 원문 확인과 최종 판단은 담당자와 위원회가 합니다.

## 메뉴

| 메뉴 | 내용 |
|---|---|
| A. About ODA | ODA 기본 틀(기본정신과 목표 · 체계 · 개발협력 역사 · 지원현황 · 주요사례)을 ODA KOREA 공개 자료 요약과 원문 링크로 정리 |
| B. 수요조사 정리 | 여러 건을 한 번에 올려 위키로 정리(라벨 9개), 국가 · 부처 · 분야 관계 그래프와 현황 수치 |
| C. 프로젝트별 세부 검토 | ① 업로드 → ② 사전조사(6개 분야) → ③ 위원회 상정 → ④ 위원회 검토내용 → ⑤ 위원회 참고자료 |
| D. 세부검토 결과 | 회차별 결과 게시(사실 요약 · 확인 필요 사항 · 참고자료 파일) |

## 사용 원칙

- **참고자료 전용**: 위원회 제공본에는 점수 · 순위 · 중요도를 싣지 않습니다. 점수 · 순위가 담긴 결과서는 `…_내부점검용(제공금지)` 파일로 따로 만들어지고 내려받기 묶음에서 빠집니다.
- **중립 표현**: 확인 필요 사항은 중요도 표시 없이 유형과 출처만 적고, 원문의 값이 서로 다르면 양쪽을 함께 적습니다. 보고서의 빈 항목은 근거가 아니라 확인 필요로 다룹니다.
- **윤리 · 보안**: 사용 기관의 윤리정책을 반드시 따르고, 공개자료가 아닌 자료는 기관 보안정책에 따라 마스킹 등 조치 후에만 올립니다. 허용 범위는 기관의 윤리 · 감사 담당에게 사전에 확인하세요.
- 세부 규칙은 [`committee.md`](committee.md) 1절, [`rubric.md`](rubric.md) 0절.

## 필요한 것

- Windows 10/11 (PDF 한글 글꼴로 `C:\Windows\Fonts\malgun.ttf`를 씁니다)
- Python 3.11 이상
- [Claude Code](https://claude.com/claude-code) CLI(`claude`) — 로그인된 상태
- [kordoc](https://www.npmjs.com/package/kordoc) CLI — 문서 텍스트 추출(`npm i -g kordoc`)
- ODA 사업목록 엑셀 — [`input/ref/README.md`](input/ref/README.md)대로 직접 내려받아 넣기

## 실행

```powershell
py -m pip install -r requirements.txt
claude            # 처음 한 번: /login 으로 로그인 후 종료
py -I webapp\app.py
```

브라우저에서 http://127.0.0.1:5174 을 엽니다. `start_windows.bat`을 더블클릭해도 같은 일을 합니다.

## 설정 파일

고치면 프로그램에 반영됩니다: [`labels.md`](labels.md)(수요조사 라벨) · [`rubric.md`](rubric.md)(검토지표) · [`committee.md`](committee.md)(가상 위원 설정과 참고자료 원칙) · [`report_layout.md`](report_layout.md)(보고서 형식) · [`modes.json`](modes.json)(기본 · 심화 모드).

## 폴더 구조

```
webapp/        Flask 앱(app.py)과 화면(index.html)
scripts/       prepare · check · ref_search · committee · export_docs · survey_wiki …
templates/     사전조사 단계별 양식
.claude/agents 서브에이전트 정의 (researcher · analyst · reviewer · idea-scout)
about/         A 메뉴 내용(ODA KOREA 공개 자료 요약 · 주요사례 목록)
input/ survey/ 올린 자료가 놓이는 자리(저장소에는 비어 있음)
CLAUDE.md      에이전트 작업 규칙 · 기준.md 검색 규칙과 검수 질문
```

실행 중 생기는 `work/` · `review/` · `results/` · `jobs/` · `outputs/` · 올린 원본은 `.gitignore`로 저장소에서 뺍니다.

## 알아 둘 점

- **로컬 전용**: 기본은 127.0.0.1에서만 열립니다(`lan.json`의 `enabled`가 false). 로그인이 없으므로 같은 와이파이에 여는 것은 믿을 수 있는 네트워크에서만 하세요.
- **사용자 구분은 브라우저 쿠키 기준**입니다(로그인 아님).
- 웹 앱이 띄운 작업은 `claude -p`를 `--permission-mode acceptEdits`와 제한된 도구 목록으로 실행하며, 이 폴더 밖에는 쓰지 않도록 지시합니다.
- `about/`의 내용은 ODA KOREA 공개 자료의 요약이며 저작권은 ODA KOREA에 있습니다. 이용 조건은 해당 사이트의 안내를 따르세요.
- 수요조사 · 사업 자료와 작업 결과물은 저장소에 포함되어 있지 않습니다.

## 라이선스

[MIT](LICENSE) © 2026 The project authors — 코드는 자유롭게 쓰고 고칠 수 있으며, 저작권 표시를 남겨 주세요. ODA 통합누리집 데이터는 이 라이선스 대상이 아닙니다.
