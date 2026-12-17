"""ODA 수요 검토 작업대 — 로컬 웹 앱.

큰 틀 두 개 (기획안.md):
- A. 수요조사: 받은 자료 여러 건 올리기(survey/input · survey/수요대장.csv) → 위키 정리(survey/wiki, 다음 단계)
- B. 프로젝트 세부 검토: ① 업로드(input/pcp · 수요목록.csv) → ② 사전조사(work/D-XX)
  → ③ 위원회 상정 → ④ 가상순위 → ⑤ 위원회 참고자료 (③~⑤는 다음 단계)
- 결과는 md · json · hwpx · pdf로 내려받는다.
- 브라우저마다 고유 사용자 표식(쿠키)을 두고, 자기가 올린 것만 보이게 한다.

실행: py -I webapp\\app.py  →  http://127.0.0.1:5173
"""
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import markdown
from flask import Flask, abort, g, jsonify, redirect, request, send_file, send_from_directory

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import export_docs  # noqa: E402
from overview import FIELDS, get_overview  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WEB = Path(__file__).resolve().parent
INPUT = ROOT / "input"
PCP = INPUT / "pcp"
LIST = INPUT / "수요목록.csv"
OWNERS = INPUT / "owners.json"
WORK = ROOT / "work"
IDEAS = ROOT / "ideas"
JOBS = ROOT / "jobs"
OUTPUTS = ROOT / "outputs"
TEMPLATES = ROOT / "templates"
SURVEY = ROOT / "survey"
SURVEY_IN = SURVEY / "input"
SURVEY_LIST = SURVEY / "수요대장.csv"
SURVEY_COLS = ["ID", "파일명", "회차", "올린시각"]
WIKI = SURVEY / "wiki"
SURVEY_EXT = {".hwp", ".hwpx", ".pdf", ".docx", ".xlsx", ".xls", ".csv", ".md"}
ABOUT = ROOT / "about"
RESULTS = ROOT / "results"
REVIEW = ROOT / "review"
RESULT_EXT = {".hwpx", ".hwp", ".pdf", ".docx", ".xlsx", ".md", ".json", ".zip", ".pptx"}
ABOUT_PAGES = [("goal", "01_기본정신과_목표.md"), ("system", "02_ODA_체계.md"), ("history", "03_개발협력_역사.md"), ("status", "04_지원현황.md")]
CONFIGS = {"labels": "labels.md", "rubric": "rubric.md", "committee": "committee.md", "layout": "report_layout.md"}
TRASH = ROOT / "_trash"
PLACEHOLDER = "〔작성〕"
PORT = 5174
COOKIE = "oda_uid"
FORMATS = ("md", "json", "hwpx", "pdf")

ALLOWED_EXT = {".hwp", ".hwpx", ".pdf", ".docx", ".md", ".txt", ".png", ".jpg", ".jpeg", ".webp"}
STAGES = [
    ("01_card.md", "카드"),
    ("02_similar.md", "유사사례"),
    ("03_trend.md", "동향"),
    ("04_impact.md", "영향"),
    ("05_brief.md", "브리프"),
]
# 화면에 보이는 진행 단계(시각화용)
PIPE = [
    ("up", "업로드", "⇪"),
    ("00", "내용 추출", "≡"),
    ("01", "개요 카드", "▤"),
    ("02", "유사사례", "⇄"),
    ("03", "동향", "↗"),
    ("04", "기대효과", "◎"),
    ("05", "검토 브리프", "✎"),
    ("done", "자료집 완성", "★"),
]
ALLOWED_TOOLS = [
    "Read", "Write", "Edit", "Glob", "Grep", "WebSearch", "WebFetch", "Agent", "Task",
    "Bash(py -I scripts/check.py*)", "PowerShell(py -I scripts/check.py*)",
    "Bash(py -I scripts/ref_search.py*)", "PowerShell(py -I scripts/ref_search.py*)",
    "Bash(curl -sL -o *)",
]
NOTE = (
    "이 작업은 웹 앱이 띄운 비대화형 자동 작업이다. 사람에게 질문하거나 승인을 기다리지 않는다. "
    "목표는 사실관계를 확인 · 검토할 수 있는 참고 자료집을 끝까지 만드는 것이다. "
    "이 폴더 밖에는 아무것도 쓰지 않는다. CLAUDE.md와 기준.md를 따른다."
)
PROMPTS = {
    "card": (
        "{note}\n\n수요 {id}의 카드 단계를 진행한다. "
        "oda-researcher 서브에이전트에게 work/{id}/00_text.md를 보고 work/{id}/01_card.md를 채우게 하라. "
        "올라온 문서는 사업계획서 · RFP · PCP 등 형식이 제각각이고 정보가 모자랄 수 있으니, 빈 칸은 문서의 다른 부분이나 짧은 조사로 도출해 〔추정: 근거〕로 채우게 하라. "
        "카드 맨 위 `## 개요` 표 8행(사업명 · 수원국명 · 수총기관=수원총괄기관 · 수원기관 · 수행기관 · 사업기간 · 사업비 · 사업개요)은 확인되지 않으면 내용 칸에 `(해당없음)`으로 적게 하라(추천은 다음 단계에서 채운다). "
        "끝나면 `py -I scripts/check.py {id}`를 실행하고 [필수]가 있으면 한 번 고치게 한 뒤 짧게 답하라. 02 이후 단계는 다음 작업이 자동으로 이어서 한다."
    ),
    "research": (
        "{note}\n\n수요 {id}의 카드가 끝났다. CLAUDE.md 순서 3~5번을 사람 승인 없이 끝까지 진행하라.\n"
        "1) oda-researcher → work/{id}/02_similar.md, 03_trend.md, sources/ "
        "(유사·동일사례는 ODA 통합누리집 오픈데이터. 진행자가 이미 work/{id}/sources/ODA_목록검색.md를 만들어 두었다 — 이 파일의 후보에서 사례를 고르고 출처로 올려라. 필요하면 `py -I scripts/ref_search.py 국가 핵심어…`로 더 찾는다. 이 파일이 있는데 '목록 없음'이라 쓰면 check.py가 막는다)\n"
        "2) `py -I scripts/check.py {id}` — [필수]가 있으면 researcher에게 고치게 한다\n"
        "3) oda-reviewer로 G2 내부 검수 → 판정문 전체를 work/{id}/gates/G2_YYMMDD_N.md로 저장(templates/gate.md 형식). 보류면 [필수]만 researcher에게 되돌려 고친 뒤 한 번 더 판정\n"
        "4) oda-analyst → 04_impact.md, 05_brief.md → check.py → oda-reviewer로 G3 내부 검수 → 같은 방식으로 저장 · 한 번 더 고치기\n"
        "5) 같은 게이트에서 두 번째도 보류면 멈추지 말고, 남은 [필수] 지적을 05_brief.md '모르는 것 · 빠진 단계'에 '검수 미해결: …'로 옮겨 적고 마무리한다\n"
        "6) 개요 보완: work/{id}/01_card.md `## 개요` 표에서 내용이 `(해당없음)`인 행은 02 · 03의 유사사례 · 관련 사례를 참고해 "
        "`(해당없음) (추천: 내용 — 근거 [02 유사사례 사업명] 등)` 형식으로 고치고, 위치 칸은 `〔추정: 02_similar.md〕`처럼 적는다. 원문에 있던 값은 건드리지 않는다\n"
        "중복 판정 · 중요도 · 순위는 매기지 말고 〔리더 판단〕으로 둔다. 끝나면 검수 결과와 '확인 필요' 사항을 짧게 답하라."
    ),
    "wiki": (
        "{note}\n\n수요조사 위키 회차 {id}의 라벨 뽑기(이번 묶음: {batch}). 원자료에서 뽑은 텍스트가 survey/wiki/{id}/text/S-XXX.md에 있다. "
        "이번 묶음의 텍스트만 하나씩 읽고 labels.md 1~3절 기준으로 라벨을 뽑아, 원자료 1개마다 survey/wiki/{id}/labels/S-XXX.json 파일(JSON 배열) 하나로 저장하라. "
        "한 파일을 읽으면 바로 그 파일의 라벨을 저장하고 다음으로 넘어간다(여러 건을 모아 한 번에 쓰지 않는다). "
        "수요 1건 = 객체 1개. 엑셀 취합본처럼 한 파일에 수요가 여러 건이면 행마다 하나씩 만들고 id를 S-003-01처럼 붙인다(1건짜리 파일은 파일 ID 그대로). "
        "키: id, src(원자료 ID), 사업명, 지원국가(odakorea 수원국명), 소관부처(labels.md 2절 후보 중 하나), 배정사유(한두 문장 + 근거 수치), "
        "수요자료제출(제출(공식요청서 · 서한) / 제출(MOU · LOI 등 기타) / 미제출 / 확인 불가), 사업기간(원문 표기), 시작연도(숫자), 종료연도(숫자), 개월(숫자), "
        "사업예산_억원(숫자, 총액), 예산_원문(원문 금액 · 환산 기준), 주요분야(labels.md 3절 17개 중 하나), 세부분야(odakorea 사업분야 명칭 + 괄호 보충), "
        "요약(두 문장 이내), 근거(값을 찾은 원문 위치 · 짧은 인용, 80자 이내). "
        "필요하면 `py -I scripts/ref_search.py 국가 핵심어`로 odakorea 실적을 확인해 배정사유에 수치를 쓴다. "
        "문서에 없는 글자 값은 〔추정: 근거〕, 끝내 못 찾으면 〔원문에 없음〕, 숫자 칸은 null. "
        "원자료와 text/는 고치지 않는다. labels/ 말고 다른 파일은 만들지 않는다(합치기와 위키 문서는 스크립트가 한다). 끝나면 저장한 파일 수만 짧게 답하라."
    ),
    "persona": (
        "{note}\n\n가상위원회 {sid} — 위원 {p}({pname}) 독립 검토, 안건 {id}. "
        "committee.md 1절 공통 규칙 · 2절 '위원 {p}' 설정, rubric.md 1절 검토지표, report_layout.md 2절을 읽어라. "
        "안건 자료 work/{id}/01_card.md · 02_similar.md · 03_trend.md · 04_impact.md · 05_brief.md를 읽고(원문 확인이 필요하면 work/{id}/00_text.md를 Grep으로 찾아본다), "
        "위원 {p}의 관점으로 review/{sid}/committee/opinions/{p}/{id}.md 한 파일을 써라. 구성: "
        "'# [안건 {id}] 사업명' / '## 핵심 의견'(3줄) / '## 지표별 의견' 표(| 지표 | 강점 | 우려 | 사례 · 출처 |, 6개 지표 모두, 무게 둔 지표를 위에) / "
        "'## 근거 미확인 의견' / '## 위원회에 묻고 싶은 질문'(2~3개, 번호 목록) / '## 참고문헌'. "
        "사례 · 출처 칸은 사전조사 근거를 `{id}/02_similar.md [S3]`처럼 인용하거나, 새로 찾은 자료면 문서명 · 기관 · 발행일 · URL. "
        "웹 검색은 자기 관점에서 꼭 필요한 것만 1~3회. 점수 · 등급 · 순위와 다른 안건과의 우열 비교는 쓰지 않는다(강점 / 우려 / 확인 필요로만). "
        "참고자료 원칙(committee.md 1절): 필수 · 핵심 · 가장 같은 중요도 · 우열 표현을 쓰지 않고 사실과 확인 필요 사항을 중립 문장으로 쓴다. 같은 항목의 값이 문서마다 다르면 한쪽만 고르지 말고 양쪽 값과 출처를 함께 적는다. 보고서의 비어 있는 항목은 근거가 아니라 확인 필요로 쓴다. 안건마다 같은 양식과 비슷한 분량으로 쓴다. "
        "다른 위원의 의견 파일은 읽지 않는다. 이 파일 말고는 만들거나 고치지 않는다. 끝나면 한 줄로 답하라."
    ),
    "persona_sum": (
        "{note}\n\n가상위원회 {sid} — 위원 {p}({pname}) 총평. committee.md 2절 '위원 {p}' 설정을 읽고, "
        "자기 의견 파일 review/{sid}/committee/opinions/{p}/D-*.md만 읽어 review/{sid}/committee/opinions/{p}/00_총평.md를 써라. "
        "구성: '# 위원 검토의견서 — 위원 {p} ({pname})' / '> 관점: …'(committee.md 핵심 관점) / '- 무게 둔 지표: …' / "
        "'## Ⅰ. 안건 전체 총평'(5줄 이내, 이 관점으로 본 공통 강점 · 공통 약점, 점수 · 순위 없이). 다른 파일은 만들거나 고치지 않는다. 끝나면 한 줄로 답하라."
    ),
    "rank": (
        "{note}\n\n가상위원회 {sid} — 순위 결정자 채점 {n}회차(독립 실행). committee.md 3절 순위 결정자 설정과 rubric.md 전체를 읽어라. "
        "안건: {ids}. 안건마다 work/<ID>/05_brief.md · 04_impact.md · 02_similar.md, work/<ID>/01_card.md의 '## 개요' 표, "
        "위원 의견 review/{sid}/committee/opinions/A|B|C/<ID>.md를 읽고 rubric.md 2~3절대로 지표 1~6을 채점하라. "
        "이 점수 · 순위는 내부 점검용이며 위원회에는 제공되지 않는다(rubric.md 0절). 등급과 점수가 어긋나지 않게 하고(등급 비율 ±1점, 10점 지표 ±0.5), 보고서의 비어 있는 항목을 긍정 근거로 쓰지 않으며, 같은 항목의 값이 문서 안에서 다르면 reasons와 checks에 양쪽 값을 적는다. certain은 '확인된 점', uncertain은 '확인되지 않은 점'을 중립 문장으로 쓴다. "
        "다른 회차의 rank_*.json은 읽지 않는다. 웹 검색은 하지 않고, 위원 · 사전조사에 없는 새 사실을 들여오지 않는다(필요하면 checks에). "
        "결과를 review/{sid}/committee/rank_{n}.json 한 파일(JSON 객체)로 저장하라: "
        '{{"run": {n}, "rows": [{{"id": "D-01", "name": "짧은 사업명", "country": "국가", "budget_eok": 숫자(총사업비 억원, 한국측) 또는 null, '
        '"budget_basis": "01_card 사업비 원문", "grades": [6개: 매우 우수/우수/보통/미흡/매우 미흡], "scores": [6개 숫자, 소수 첫째 자리], '
        '"reasons": [6개, 각 120자 이내, 근거 인용(보고서 절 · 위원 A/B/C · [S번호]) 포함], "certain": "확실한 성과 한 줄", '
        '"uncertain": "불확실한 성과 한 줄", "split": "위원 의견이 갈린 지점 한 줄(양쪽 의견만, 점수 · 등급 · 어느 쪽을 택했는지는 쓰지 않음)", "exclude": true/false(rubric 2절 과락), '
        '"checks": ["오프라인 위원회로 넘길 확인 필요 사항(점수 · 등급 · 채점 판단 언급 없이 사실과 질문만)", ...]}}]}}. '
        "모든 안건을 한 행씩 담는다. 이 파일 말고는 만들거나 고치지 않는다. 끝나면 한 줄로 답하라."
    ),
    "idea": (
        "{note}\n\n아이디어 {id}: oda-idea-scout 서브에이전트에게 ideas/{id}/idea.md를 읽고 "
        "ideas/{id}/note.md(이미 templates/idea_note.md 양식이 복사되어 있음)를 채우게 하라. 출처 원문은 ideas/{id}/sources/에 저장한다. "
        "메모는 짧고 정보가 모자랄 수 있으니 대상국 · 분야 · 기술 등 전제를 메모에서 도출해 〔추정〕으로 적고 조사하게 하라. "
        "관련 과거 ODA 사업은 ODA 통합누리집 오픈데이터(input/ref 엑셀 → scripts/ref_search.py)에서 찾게 하라. "
        "끝나면 `py -I scripts/check.py {id}`를 실행하고 [필수]가 있으면 한 번만 고치게 한 뒤 결과를 짧게 답하라."
    ),
}

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024
executor = ThreadPoolExecutor(max_workers=2)
lock = threading.Lock()
jobs: dict[str, dict] = {}


# ---------- 공통 ----------
def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


def is_done(p: Path) -> bool:
    return p.exists() and PLACEHOLDER not in read(p)


def render_md(text: str) -> str:
    safe = text.replace("&", "&amp;").replace("<", "&lt;")
    return markdown.markdown(safe, extensions=["tables", "fenced_code", "sane_lists"])


def save_jobs() -> None:
    JOBS.mkdir(exist_ok=True)
    (JOBS / "index.json").write_text(json.dumps(jobs, ensure_ascii=False, indent=1), encoding="utf-8")


def load_jobs() -> None:
    p = JOBS / "index.json"
    if p.exists():
        jobs.update(json.loads(p.read_text(encoding="utf-8")))
        for j in jobs.values():
            if j["status"] in ("queued", "running"):
                j["status"] = "interrupted"
        save_jobs()


def read_list() -> list[dict]:
    if not LIST.exists():
        return []
    with LIST.open(encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f) if (r.get("ID") or "").strip()]


LIST_COLS = ["ID", "파일명", "비고", "결과파일명"]


def write_list(rows: list[dict]) -> None:
    with LIST.open("w", encoding="utf-8", newline="") as out:
        w = csv.DictWriter(out, fieldnames=LIST_COLS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: (r.get(k) or "") for k in LIST_COLS})


def safe_name(s: str) -> str:
    s = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", s).strip().strip(".")
    return s[:80]


def out_name(row: dict) -> str:
    return safe_name(row.get("결과파일명") or "") or f"{row['ID'].strip()}_검토자료"


def next_id(prefix: str, existing: list[str]) -> str:
    nums = [int(m.group(1)) for e in existing if (m := re.fullmatch(prefix + r"-(\d+)", e))]
    return f"{prefix}-{(max(nums) + 1) if nums else 1:02d}"


def active_job(target: str):
    for j in jobs.values():
        if j["target"] == target and j["status"] in ("queued", "running"):
            return j
    return None


# ---------- 사용자 구분 (브라우저 쿠키) ----------
def load_owners() -> dict:
    try:
        return json.loads(OWNERS.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_owners(o: dict) -> None:
    OWNERS.parent.mkdir(parents=True, exist_ok=True)
    OWNERS.write_text(json.dumps(o, ensure_ascii=False, indent=1), encoding="utf-8")


def set_owner(tid: str, uid: str) -> None:
    with lock:
        o = load_owners()
        o[tid] = uid
        save_owners(o)


def claim_unowned(ids: list[str], uid: str) -> dict:
    """주인이 없는 예전 자료는 처음 연 사용자에게 귀속한다."""
    with lock:
        o = load_owners()
        changed = False
        for t in ids:
            if t not in o:
                o[t] = uid
                changed = True
        if changed:
            save_owners(o)
        return o


def mine(tid: str) -> bool:
    return load_owners().get(tid) == g.uid


def require_mine(tid: str) -> None:
    if not mine(tid):
        abort(404, "볼 수 없는 자료입니다.")


LAN_F = ROOT / "lan.json"


def lan_net():
    """lan.json의 enabled가 true이면, 지금 연결된 네트워크의 /24 대역(예: 192.168.219.0/24)만 허용한다. 아니면 None(= 이 PC만)."""
    import ipaddress
    import socket
    try:
        if not json.loads(read(LAN_F)).get("enabled"):
            return None
    except (OSError, ValueError):
        return None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
            sk.connect(("192.0.2.1", 9))  # 실제로 보내지 않는다 — 어느 인터페이스로 나가는지만 본다
            ip = ipaddress.ip_address(sk.getsockname()[0])
    except OSError:
        return None
    return ipaddress.ip_network(f"{ip}/24", strict=False) if ip.is_private else None


LAN = lan_net()


@app.before_request
def only_local_or_same_wifi():
    import ipaddress
    try:
        a = ipaddress.ip_address(request.remote_addr or "")
    except ValueError:
        abort(403)
    if a.is_loopback or (LAN is not None and a in LAN):
        return None
    abort(403, "이 네트워크에서는 열 수 없습니다.")


@app.before_request
def identify():
    uid = request.cookies.get(COOKIE, "")
    g.new_uid = not re.fullmatch(r"[0-9a-f]{32}", uid)
    g.uid = uuid.uuid4().hex if g.new_uid else uid


@app.after_request
def remember(resp):
    if getattr(g, "new_uid", False):
        resp.set_cookie(COOKIE, g.uid, max_age=60 * 60 * 24 * 365 * 3, httponly=True, samesite="Lax")
    return resp


# ---------- 다른 기기(휴대폰)에서 같은 자료 보기 ----------
PAIR: dict[str, float] = {}
PAIR_FAIL = {"n": 0, "until": 0.0}


def primary_uid() -> str | None:
    """가장 많은 자료를 가진 소유자 = 지금까지 이 PC에서 작업한 자료의 주인."""
    from collections import Counter
    c = Counter(load_owners().values()).most_common(1)
    return c[0][0] if c else None


def is_loopback() -> bool:
    import ipaddress
    try:
        return ipaddress.ip_address(request.remote_addr or "").is_loopback
    except ValueError:
        return False


def lan_ip() -> str:
    import socket
    sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sk.connect(("192.0.2.1", 9))
        return sk.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sk.close()


@app.post("/api/pair")
def pair_create():
    """(이 PC에서만) 휴대폰 연결용 짧은 주소를 만든다 — 10분 동안 유효. 이 주소를 연 기기는 지금까지의 자료를 같이 본다."""
    import time
    if not is_loopback():
        abort(403, "이 PC에서만 만들 수 있습니다.")
    if LAN is None:
        abort(400, "같은 와이파이 접속이 꺼져 있습니다(lan.json).")
    now_t = time.time()
    for k in [k for k, v in PAIR.items() if v < now_t]:
        PAIR.pop(k)
    code = uuid.uuid4().hex[:6]
    PAIR[code] = now_t + 600
    return jsonify({"url": f"http://{lan_ip()}:{PORT}/p/{code}", "minutes": 10, "has_data": bool(primary_uid())})


@app.post("/api/pair/adopt")
def pair_adopt():
    """(이 PC에서만) 이 브라우저도 지금까지의 자료 소유자로 맞춘다."""
    if not is_loopback():
        abort(403, "이 PC에서만 할 수 있습니다.")
    uid = primary_uid()
    if not uid:
        abort(400, "연결할 자료가 없습니다.")
    g.uid, g.new_uid = uid, True
    return jsonify({"ok": True})


@app.get("/p/<code>")
def pair_open(code):
    import time
    if time.time() < PAIR_FAIL["until"]:
        abort(403, "잠시 뒤에 다시 시도하세요.")
    if PAIR.get(code, 0) < time.time():
        PAIR_FAIL["n"] += 1
        if PAIR_FAIL["n"] >= 8:
            PAIR_FAIL.update(n=0, until=time.time() + 300)
        abort(403, "연결 주소가 만료됐거나 틀립니다. PC에서 '모바일 연결'을 다시 누르세요.")
    uid = primary_uid()
    if not uid:
        abort(400, "연결할 자료가 없습니다.")
    g.uid, g.new_uid = uid, True
    return redirect("/")


# ---------- 작업 실행 ----------
def describe_tool(block: dict) -> str:
    inp = block.get("input") or {}
    for key in ("description", "file_path", "command", "query", "url", "pattern", "subagent_type"):
        if key in inp:
            return f"▶ {block.get('name')}: {str(inp[key])[:160]}"
    return f"▶ {block.get('name')}"


# ---------- 모드 · 예상치 · 사용량 ----------
MODES_F = ROOT / "modes.json"
STATS = JOBS / "stats.jsonl"
MODE_NAMES = ("기본", "심화")
DEFAULT_MODE = "심화"  # 모드를 안 주면 예전 동작과 같게(심화 = 지금까지의 방식)
STAGE_LABEL = {"wiki": "수요조사 위키", "research": "프로젝트 사전조사", "committee": "가상위원회", "files": "결과파일"}


def mode_cfg(mode: str | None) -> tuple[str, dict, dict]:
    M = json.loads(read(MODES_F))
    name = mode if mode in M["modes"] else DEFAULT_MODE
    return name, M["modes"][name], M


def stats_unit(stage: str, mode: str) -> tuple[dict | None, int]:
    """같은 단계 · 모드로 끝난 실제 작업의 최근 5건 중앙값(단위당). 없으면 (None, 0)."""
    import statistics
    recs = []
    if STATS.exists():
        for line in read(STATS).splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("stage") == stage and r.get("mode") == mode and r.get("ok") and r.get("units", 0) > 0:
                recs.append(r)
    recs = recs[-5:]
    if not recs:
        return None, 0
    med = lambda k: statistics.median(r.get(k, 0) / r["units"] for r in recs)  # noqa: E731
    return {"work": med("work_sec"), "wall": med("wall_sec"), "fresh": med("fresh"), "out": med("out"), "total": med("total")}, len(recs)


def unit_cost(stage: str, name: str, base: dict, tm: float, km: float) -> tuple[dict, int]:
    st, n = stats_unit(stage, name)
    if st:
        return st, n
    return {"work": base["sec"] * tm, "wall": base["sec"] * tm, "fresh": base["fresh"] * km, "out": base["out"] * km, "total": base["total"] * km}, 0


def pick_width(calls: int, call_sec: float, goal_sec: float, max_width: int, min_width: int = 1) -> int:
    """목표 시간 안에 들어오는 가장 작은 동시 실행 수(없으면 최대). 작은 작업은 동시에 많이 돌리지 않는다."""
    import math
    calls = max(calls, 1)
    for w in range(max(1, min_width), max_width + 1):
        if math.ceil(calls / w) * call_sec <= goal_sec:
            return min(w, calls) if calls >= min_width else calls
    return min(max_width, calls)


def _res(sec, fresh, out, total, nrec, detail, **kw) -> dict:
    lo, hi = (0.85, 1.35) if nrec >= 3 else (0.8, 1.6)
    return {"sec": round(sec), "lo": round(sec * lo), "hi": round(sec * hi), "fresh": round(fresh), "out": round(out), "total": round(total),
            "basis": f"같은 모드 실측 {nrec}건 중앙값" if nrec else "측정 기준값 × 모드 배수(가정) — 이 모드로 한 번 끝나면 실측으로 바뀝니다",
            "measured": nrec, "detail": detail, **kw}


def plan_wiki(n: int, mode: str) -> dict:
    import math
    name, cfg, M = mode_cfg(mode)
    w = cfg["wiki"]
    u, nrec = unit_cost("wiki", name, M["baseline"]["wiki_unit"], w["time_mult"], w["tok_mult"])
    batches = math.ceil(n / w["batch"]) if n else 0
    call_sec = w["batch"] * u["work"]
    width = pick_width(batches, call_sec, n * cfg["goal_sec"]["wiki_per_unit"], w["max_width"])
    sec = (math.ceil(batches / width) * call_sec + 20) if n else 0
    return _res(sec, n * u["fresh"], n * u["out"], n * u["total"], nrec, f"원자료 {n}건 · {w['batch']}건씩 {batches}묶음 · 동시 {width}개", width=width, batch=w["batch"])


def plan_research(n: int, mode: str) -> dict:
    import math
    name, cfg, M = mode_cfg(mode)
    r, b = cfg["research"], M["baseline"]
    c, n1 = unit_cost("card", name, b["card"], r["time_mult"], r["tok_mult"])
    s, n2 = unit_cost("research", name, b["research"], r["time_mult"], r["tok_mult"])
    per = c["wall"] + s["wall"]
    sec = math.ceil(n / 2) * per if n else 0  # 작업 두 개가 동시에 돈다
    return _res(sec, n * (c["fresh"] + s["fresh"]), n * (c["out"] + s["out"]), n * (c["total"] + s["total"]), min(n1, n2),
                f"프로젝트 {n}건 · 건당 약 {round(per / 60)}분 · 동시 2건", per_unit_sec=round(per))


def plan_committee(sid: str | None, k: int, mode: str, scratch: bool = False) -> dict:
    import math
    name, cfg, M = mode_cfg(mode)
    c, b = cfg["committee"], M["baseline"]
    cs = committee_state(sid, name) if sid and not scratch else None
    fresh_start = (not cs) or (len(cs["ops_todo"]) == cs["ops_total"] and len(cs["rank_todo"]) == c["rank_runs"])
    st, nrec = stats_unit("committee", name)
    if st and fresh_start:
        return _res(st["wall"] * k, st["fresh"] * k, st["out"] * k, st["total"] * k, nrec, f"안건 {k}건 · 위원 3명 · 채점 {c['rank_runs']}회", width=c["max_width"])
    ops = len(cs["ops_todo"]) if cs else 3 * k
    sums = len(cs["sum_todo"]) if cs else 3
    ranks = len(cs["rank_todo"]) if cs else c["rank_runs"]
    op_sec = b["opinion_call"]["sec"] * c["op_time_mult"]
    rank_sec = b["rank_unit"]["sec"] * k * c["rank_time_mult"]
    sum_sec = b["sum_call"]["sec"] * c["sum_time_mult"]
    budget = k * cfg["goal_sec"]["committee_per_item"] - (rank_sec if ranks else 0) - (sum_sec if sums else 0)
    width = pick_width(ops, op_sec, budget, c["max_width"], min_width=min(3, max(ops, 1)))
    sec = (math.ceil(ops / width) * op_sec if ops else 0) + (sum_sec if sums else 0) + (rank_sec if ranks else 0)
    fresh = ops * b["opinion_call"]["fresh"] * c["op_tok_mult"] + sums * b["sum_call"]["fresh"] * c["sum_tok_mult"] + ranks * k * b["rank_unit"]["fresh"] * c["rank_tok_mult"]
    out = ops * b["opinion_call"]["out"] * c["op_tok_mult"] + sums * b["sum_call"]["out"] * c["sum_tok_mult"] + ranks * k * b["rank_unit"]["out"] * c["rank_tok_mult"]
    total = ops * b["opinion_call"]["total"] * c["op_tok_mult"] + sums * b["sum_call"]["total"] * c["sum_tok_mult"] + ranks * k * b["rank_unit"]["total"] * c["rank_tok_mult"]
    return _res(sec, fresh, out, total, 0, f"안건 {k}건 · 위원 의견 {ops}건(동시 {width}) · 총평 {sums} · 채점 {ranks}회", width=width)


def plan_files(k: int, mode: str) -> dict:
    name, cfg, M = mode_cfg(mode)
    f = M["baseline"]["files"]
    sec = f["sec"] + f["per_item_sec"] * k
    if cfg["files"]["extras"]:
        sec += f["extra_sec"] + f["extra_per_item_sec"] * k
    st, nrec = stats_unit("files", name)
    if st:
        sec = st["wall"] * k
    return _res(sec, 0, 0, 0, nrec, f"안건 {k}건 · 스크립트로 만들기(토큰 없음)")


def tally_new() -> dict:
    return {"lock": threading.Lock(), "fresh": 0, "out": 0, "total": 0, "cost": 0.0, "calls": 0, "work": 0.0}


def tally_add(t: dict | None, ev: dict | None, secs: float) -> None:
    if t is None:
        return
    fresh = out = tot = 0
    mu = (ev or {}).get("modelUsage") or {}
    if mu:
        for m in mu.values():
            fresh += m.get("inputTokens", 0) + m.get("cacheCreationInputTokens", 0)
            out += m.get("outputTokens", 0)
            tot += m.get("inputTokens", 0) + m.get("cacheCreationInputTokens", 0) + m.get("cacheReadInputTokens", 0) + m.get("outputTokens", 0)
    elif ev and ev.get("usage"):
        u = ev["usage"]
        fresh = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
        out = u.get("output_tokens", 0)
        tot = fresh + u.get("cache_read_input_tokens", 0) + out
    with t["lock"]:
        t["fresh"] += fresh
        t["out"] += out
        t["total"] += tot
        t["cost"] += float((ev or {}).get("total_cost_usd") or 0)
        t["calls"] += 1
        t["work"] += secs


TALLIES: dict[str, dict] = {}


class TaggedLog:
    """동시에 도는 호출들이 한 로그에 섞여 써도 줄마다 꼬리표(묶음 · 위원)를 붙여 구분한다."""

    def __init__(self, log, tag: str, lk: threading.Lock):
        self.log, self.tag, self.lk, self.last = log, tag, lk, []

    def write(self, s: str) -> None:
        with self.lk:
            for line in s.splitlines():
                if not line.strip():
                    continue
                self.last = (self.last + [line.strip()])[-4:]
                self.log.write(f"▶ {self.tag} · {line[2:]}\n" if line.startswith("▶ ") else f"{self.tag} · {line}\n")

    def flush(self) -> None:
        with self.lk:
            self.log.flush()


# ---------- 작업 실행 ----------
def run_claude(exe: str, prompt: str, log, tally: dict | None = None, model: str = "") -> int:
    """claude -p 한 번 실행, 진행을 log에 적고 종료 코드를 돌려준다(사용량은 tally에 더함)."""
    import time
    cmd = [exe, "-p", "--output-format", "stream-json", "--verbose",
           "--permission-mode", "acceptEdits", "--allowedTools", *ALLOWED_TOOLS]
    if model:
        cmd += ["--model", model]
    env = {**os.environ, "CLAUDE_CODE_MAX_OUTPUT_TOKENS": os.environ.get("CLAUDE_CODE_MAX_OUTPUT_TOKENS", "64000")}
    t0 = time.monotonic()
    proc = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    proc.stdin.write(prompt)
    proc.stdin.close()
    result_ev = None
    for line in proc.stdout:
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            log.write(line + "\n")
            log.flush()
            continue
        if ev.get("type") == "assistant":
            for b in ev.get("message", {}).get("content", []):
                if b.get("type") == "text" and b.get("text", "").strip():
                    log.write(b["text"].strip() + "\n")
                elif b.get("type") == "tool_use":
                    log.write(describe_tool(b) + "\n")
        elif ev.get("type") == "result":
            result_ev = ev
            log.write(f"\n== 결과 ==\n{ev.get('result', '')}\n")
            if ev.get("is_error"):
                log.write("(오류로 끝남)\n")
        log.flush()
    rc = proc.wait()
    tally_add(tally, result_ev, time.monotonic() - t0)
    return rc


def with_extra(prompt: str, extra: str) -> str:
    return prompt + ("\n\n" + extra if extra else "")


def wiki_label_state(wid: str) -> tuple[list[str], list[str]]:
    """(전체 원자료 ID, 아직 라벨이 없는 ID). labels/S-XXX.json이 읽히면 끝난 것으로 본다."""
    d = WIKI / wid
    try:
        ids = [it["id"] for it in json.loads((d / "round.json").read_text(encoding="utf-8"))["items"]]
    except (OSError, ValueError, KeyError):
        return [], []
    todo = []
    for i in ids:
        f = d / "labels" / f"{i}.json"
        try:
            ok = isinstance(json.loads(f.read_text(encoding="utf-8")), list)
        except (OSError, ValueError):
            ok = False
        if not ok and (d / "text" / f"{i}.md").exists():
            todo.append(i)
    return ids, todo


def run_parallel(exe: str, tasks: list[tuple[str, str]], log, width: int, tally: dict | None, model: str) -> None:
    """(꼬리표, 프롬프트) 여러 개를 동시에 width개씩 돌린다. 줄마다 꼬리표를 붙여 한 로그에 쓴다."""
    from concurrent.futures import ThreadPoolExecutor as TP
    lk = threading.Lock()

    def one(t):
        tl = TaggedLog(log, t[0], lk)
        rc = run_claude(exe, t[1], tl, tally, model)
        return t[0], rc, tl.last

    with TP(max_workers=max(1, width)) as tp:
        for name, rc, last in tp.map(one, tasks):
            bad = rc != 0 or any("오류로 끝남" in x for x in last)
            with lk:
                log.write(f"  · {name}: {'오류' if bad else '끝'} — " + (" / ".join(x[:200] for x in last) if bad else (last[-1:] or [''])[0][:160]) + "\n")
                log.flush()


def run_wiki(exe: str, wid: str, log, mode: str, tally: dict, model: str) -> int:
    """라벨 뽑기를 모드가 정한 묶음 크기 · 동시 수로 돌린다. 끝난 건은 건너뛰고(이어 하기), 못 끝낸 건은 한 번 더 시도."""
    name, cfg, M = mode_cfg(mode)
    w = cfg["wiki"]
    (WIKI / wid / "labels").mkdir(exist_ok=True)
    ids, todo = wiki_label_state(wid)
    if len(todo) < len(ids):
        log.write(f"이미 라벨이 있는 {len(ids) - len(todo)}건은 건너뜁니다.\n")
    for attempt in (1, 2):
        before = wiki_label_state(wid)[1]
        if not before:
            break
        plan = plan_wiki(len(before), name)
        batches = [before[i:i + w["batch"]] for i in range(0, len(before), w["batch"])]
        log.write(f"▶ 라벨 뽑기 {len(ids) - len(before)}/{len(ids)}건 — {name} 모드 · {w['batch']}건씩 {len(batches)}묶음 · 동시 {plan['width']}개" + (" (다시 시도)" if attempt == 2 else "") + "\n")
        log.flush()
        tasks = [(f"묶음{k}", with_extra(PROMPTS["wiki"].format(note=NOTE, id=wid, batch=", ".join(b)), w["extra"])) for k, b in enumerate(batches, 1)]
        run_parallel(exe, tasks, log, plan["width"], tally, model)
        after = wiki_label_state(wid)[1]
        if len(after) == len(before):
            log.write("이번 시도에서 저장된 라벨이 하나도 없어 멈춥니다(사용량 한도 · 연결 문제일 수 있음). 다시 실행하면 이어 합니다.\n")
            break
    rest = wiki_label_state(wid)[1]
    if rest:
        log.write(f"라벨을 못 뽑은 원자료 {len(rest)}건: {', '.join(rest)} — 이 건들은 빼고 위키를 만듭니다.\n")
    return 0 if len(rest) < len(ids) else 1


PERSONAS = {"A": "산업계 전문가", "B": "학계 전문가", "C": "연구계 전문가(정부사업 기획 · 운영)"}


def opinion_ok(f: Path) -> bool:
    t = read(f)
    return len(t) > 300 and "## 핵심 의견" in t


def rank_ok(f: Path, n_items: int) -> bool:
    try:
        rows = json.loads(read(f)).get("rows", [])
    except (ValueError, AttributeError):
        return False
    return len(rows) == n_items and all(len(r.get("scores") or []) == 6 for r in rows)


def committee_state(sid: str, mode: str | None = None) -> dict:
    name, cfg, M = mode_cfg(mode)
    runs = cfg["committee"]["rank_runs"]
    d = REVIEW / sid
    try:
        ids = [it["id"] for it in json.loads(read(d / "session.json"))["items"]]
    except (ValueError, KeyError):
        ids = []
    c = d / "committee"
    ops = [(p, i) for p in PERSONAS for i in ids]
    return {"ids": ids, "runs": runs,
            "ops_todo": [(p, i) for p, i in ops if not opinion_ok(c / "opinions" / p / f"{i}.md")], "ops_total": len(ops),
            "sum_todo": [p for p in PERSONAS if not (c / "opinions" / p / "00_총평.md").exists()],
            "rank_todo": [n for n in range(1, runs + 1) if not rank_ok(c / f"rank_{n}.json", len(ids))]}


def set_session_status(sid: str, status: str) -> None:
    f = REVIEW / sid / "session.json"
    with lock:
        ses = json.loads(read(f))
        ses["status"] = status
        f.write_text(json.dumps(ses, ensure_ascii=False, indent=1), encoding="utf-8")


def run_committee(exe: str, sid: str, log, mode: str, tally: dict, model: str) -> int:
    """C④ 가상위원회: 위원 A·B·C 안건별 의견(독립) → 총평 → 순위 결정자 채점(모드가 정한 횟수) → 집계. 끝난 것은 건너뛴다."""
    name, cfg, M = mode_cfg(mode)
    c = cfg["committee"]
    st = committee_state(sid, name)
    if not st["ids"]:
        log.write("안건이 없습니다.\n")
        return 1
    set_session_status(sid, f"진행 중 — 위원 의견 작성({name} 모드)")
    plan = plan_committee(sid, len(st["ids"]), name)
    for attempt in (1, 2):
        todo = committee_state(sid, name)["ops_todo"]
        if not todo:
            break
        log.write(f"▶ 위원 의견 {st['ops_total'] - len(todo)}/{st['ops_total']} — 남은 {len(todo)}건 · {name} 모드 · 동시 {plan['width']}개" + (" (다시 시도)" if attempt == 2 else "") + "\n")
        log.flush()
        for p, _ in todo:
            (REVIEW / sid / "committee" / "opinions" / p).mkdir(parents=True, exist_ok=True)
        tasks = [(f"위원{p}·{i}", with_extra(PROMPTS["persona"].format(note=NOTE, sid=sid, p=p, pname=PERSONAS[p], id=i), c["extra_opinion"])) for p, i in todo]
        run_parallel(exe, tasks, log, plan["width"], tally, model)
        if len(committee_state(sid, name)["ops_todo"]) == len(todo):
            log.write("이번 시도에서 저장된 의견이 하나도 없어 멈춥니다(사용량 한도 · 연결 문제일 수 있음).\n")
            break
    st = committee_state(sid, name)
    if st["ops_todo"]:
        log.write("위원 의견이 끝나지 않은 건: " + ", ".join(f"{p}/{i}" for p, i in st["ops_todo"]) + " — 다시 실행하면 이어 합니다.\n")
        set_session_status(sid, "멈춤 — 위원 의견 일부 미완료(다시 실행하면 이어 함)")
        return 1
    if st["sum_todo"]:
        log.write("▶ 위원 총평\n")
        run_parallel(exe, [(f"총평{p}", with_extra(PROMPTS["persona_sum"].format(note=NOTE, sid=sid, p=p, pname=PERSONAS[p]), c["extra_sum"])) for p in st["sum_todo"]], log, 3, tally, model)
    set_session_status(sid, f"진행 중 — 순위 결정({c['rank_runs']}회 독립 채점)")
    for attempt in (1, 2):
        todo = committee_state(sid, name)["rank_todo"]
        if not todo:
            break
        log.write(f"▶ 순위 결정 채점 {c['rank_runs'] - len(todo)}/{c['rank_runs']}회" + (" (다시 시도)" if attempt == 2 else "") + "\n")
        log.flush()
        ids = ", ".join(st["ids"])
        run_parallel(exe, [(f"채점{n}", with_extra(PROMPTS["rank"].format(note=NOTE, sid=sid, n=n, ids=ids), c["extra_rank"])) for n in todo], log, len(todo), tally, model)
        if len(committee_state(sid, name)["rank_todo"]) == len(todo):
            break
    if len(committee_state(sid, name)["rank_todo"]) == c["rank_runs"]:
        log.write("채점 결과가 하나도 없습니다 — 다시 실행하면 이어 합니다.\n")
        set_session_status(sid, "멈춤 — 순위 결정 미완료(다시 실행하면 이어 함)")
        return 1
    return 0


def run_job(jid: str) -> None:
    import time
    job = jobs[jid]
    log_path = JOBS / f"{jid}.log"
    name, cfg, M = mode_cfg(job.get("mode"))
    model = (M.get("model") or {}).get(name, "")
    tally = tally_new()
    TALLIES[jid] = tally
    t_start = time.monotonic()
    with lock:
        job["status"], job["started"] = "running", now()
        save_jobs()
    exe = shutil.which("claude")
    kind, target = job["kind"], job["target"]
    prompt = ""
    if kind in ("card", "research", "idea"):
        prompt = PROMPTS[kind].format(note=NOTE, id=target)
        if kind in ("card", "research"):
            prompt = with_extra(prompt, cfg["research"]["extra_" + kind])
    rc = -1
    units_done = job.get("units", 1)
    with log_path.open("w", encoding="utf-8") as log:
        log.write(f"[{now()}] 시작: {kind} {target} · {name} 모드\n")
        log.flush()
        if kind == "wiki":
            before = len(list((WIKI / target / "labels").glob("S-*.json")))
            prep = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "survey_wiki.py"), "prepare", target],
                                  cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
            log.write("▶ 원자료 텍스트 추출\n" + (prep.stdout + prep.stderr).strip() + "\n")
            log.flush()
        if kind == "research":
            prep = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "ref_prepare.py"), target],
                                  cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
            log.write("▶ ODA 사업목록 자동 검색: " + (prep.stdout + prep.stderr).strip() + "\n")
            log.flush()
        if kind == "files":
            b = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "committee.py"), "files", target, name],
                               cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
            log.write("▶ 결과파일 만들기\n" + (b.stdout + b.stderr).strip() + "\n")
            rc = b.returncode
        elif exe is None:
            log.write("claude 명령을 찾지 못했습니다.\n")
        else:
            if kind == "wiki":
                rc = run_wiki(exe, target, log, name, tally, model)
                units_done = len(list((WIKI / target / "labels").glob("S-*.json"))) - before
            elif kind == "committee":
                rc = run_committee(exe, target, log, name, tally, model)
            else:
                rc = run_claude(exe, prompt, log, tally, model)
        if rc == 0 and kind == "wiki":
            b = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "survey_wiki.py"), "build", target],
                               cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
            log.write("▶ 위키 문서 만들기\n" + (b.stdout + b.stderr).strip() + "\n")
            rc = b.returncode
        if rc == 0 and kind == "committee":
            b = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "committee.py"), "aggregate", target],
                               cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
            log.write("▶ 가상순위 집계\n" + (b.stdout + b.stderr).strip() + "\n")
            rc = b.returncode
        wall = time.monotonic() - t_start
        log.write(f"\n[{now()}] 종료 코드 {rc} · {round(wall)}초 · 토큰(새 입력+출력) {tally['fresh'] + tally['out']:,} · 호출 {tally['calls']}회\n")
    usage = {k: tally[k] for k in ("fresh", "out", "total", "cost", "calls", "work")}
    with lock:
        job["status"] = "done" if rc == 0 else "failed"
        job["ended"], job["returncode"], job["usage"] = now(), rc, usage
        save_jobs()
    TALLIES.pop(jid, None)
    # 실측 기록 — 같은 단계 · 모드의 다음 예상치를 이걸로 바꾼다
    if rc == 0 and kind in ("wiki", "card", "research", "committee", "files") and units_done > 0:
        rec = {"ts": now(), "stage": kind, "mode": name, "units": units_done, "wall_sec": round(wall), "work_sec": round(tally["work"] or wall),
               "fresh": tally["fresh"], "out": tally["out"], "total": tally["total"], "cost": round(tally["cost"], 3), "ok": True}
        if kind == "committee":
            ses = committee_state(target, name)
            rec["units"] = len(ses["ids"])
            rec["ok"] = job.get("fresh_start", False)  # 처음부터 끝까지 한 번에 돈 것만 단위당 값으로 쓴다
        with lock:
            JOBS.mkdir(exist_ok=True)
            with STATS.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    if rc == 0 and kind in ("committee", "files"):
        try:
            publish_result(target)  # D 게시판에 자동 정리
        except Exception as e:  # noqa: BLE001
            print(f"D 게시글 자동 정리 실패: {e}")
    if rc == 0 and job.get("then"):
        start_job(job["then"], target, mode=name)


def estimate_job(kind: str, target: str, name: str) -> tuple[int | None, int]:
    """작업 하나의 예상 소요(초)와 단위 수 — 진행 막대의 기준."""
    if kind == "wiki":
        ids, todo = wiki_label_state(target)
        n = len(todo) or sum(1 for i in ids if not (WIKI / target / "labels" / f"{i}.json").exists())  # 글자 추출 전이면 todo가 비어 있다
        return plan_wiki(n, name)["sec"], n
    if kind in ("card", "research"):
        _, cfg, M = mode_cfg(name)
        r = cfg["research"]
        u, _ = unit_cost(kind, name, M["baseline"][kind], r["time_mult"], r["tok_mult"])
        return round(u["wall"]), 1
    if kind == "committee":
        k = len(committee_state(target, name)["ids"])
        return plan_committee(target, k, name)["sec"], k
    if kind == "files":
        k = len(committee_state(target, name)["ids"])
        return plan_files(k, name)["sec"], k
    return None, 1


def start_job(kind: str, target: str, then: str | None = None, mode: str | None = None) -> dict:
    name, _, _ = mode_cfg(mode)
    est, units = estimate_job(kind, target, name)
    fresh = True
    if kind == "committee":
        cs = committee_state(target, name)
        fresh = len(cs["ops_todo"]) == cs["ops_total"] and len(cs["rank_todo"]) == cs["runs"]
    with lock:
        if active_job(target):
            abort(409, f"{target}에 이미 실행 중인 작업이 있습니다.")
        jid = datetime.now().strftime("%y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:4]
        jobs[jid] = {"id": jid, "kind": kind, "target": target, "status": "queued",
                     "created": now(), "then": then, "mode": name, "est_sec": est, "units": units, "fresh_start": fresh}
        save_jobs()
    executor.submit(run_job, jid)
    return jobs[jid]


# ---------- 상태 ----------
def verdict_of(files: list[Path]) -> str | None:
    if not files:
        return None
    txt = read(sorted(files)[-1])
    if re.search(r"판정:\s*(진행|승인|생략)", txt):
        return "진행"
    if re.search(r"판정:\s*보류", txt):
        return "보류"
    return "?"


def last_job(target: str):
    lst = sorted([j for j in jobs.values() if j["target"] == target], key=lambda j: j["created"])
    return lst[-1] if lst else None


def country_of(ov: dict) -> str:
    v = re.sub(r"\[S\d+[^\]]*\]", "", ov.get("수원국명", "") or "")
    v = re.split(r"[(（·,;]", v)[0].strip()
    return "" if v.startswith("해당없음") or v.startswith("(해당") else v


def keywords_of(ov: dict, n: int = 3) -> list[str]:
    c = country_of(ov)
    txt = re.sub(r"\([^)]*\)", " ", (ov.get("사업명", "") or "") + " " + (ov.get("사업개요", "") or ""))
    out = []
    for w in scene_keywords(txt, 8):
        if c and (w in c or c in w):
            continue
        out.append(w)
    return out[:n]


def demand_state(row: dict) -> dict:
    rid = row["ID"].strip()
    d = WORK / rid
    gates = sorted((d / "gates").glob("*.md")) if (d / "gates").is_dir() else []
    job = active_job(rid)
    last = job or last_job(rid)
    done = {"up": True, "00": (d / "00_text.md").exists()}
    for name, _ in STAGES:
        done[name[:2]] = is_done(d / name)
    complete = done["05"] and not job
    done["done"] = complete
    steps, cursor = [], None
    for key, label, icon in PIPE:
        st = "done" if done.get(key) else "todo"
        if st == "todo" and cursor is None:
            cursor = key
            if job:
                st = "running"
            elif last and last["status"] in ("failed", "interrupted"):
                st = "hold"
        steps.append({"key": key, "label": label, "icon": icon, "state": st})
    n_done = sum(1 for s in steps if s["state"] == "done")
    checks = []
    for gate, label in (("G2", "조사 검수"), ("G3", "분석 검수")):
        v = verdict_of([x for x in gates if x.name.startswith(gate + "_")])
        if v:
            checks.append({"label": label, "state": "통과" if v == "진행" else "미해결 있음"})
    return {
        "id": rid, "file": row.get("파일명", ""), "note": row.get("비고", ""),
        "outname": out_name(row),
        "overview": (ov := get_overview(read(d / "01_card.md"))),
        "country": country_of(ov), "kw": keywords_of(ov),
        "can_export": is_done(d / "01_card.md"),
        "complete": complete,
        "progress": round(100 * n_done / len(steps)),
        "steps": steps, "checks": checks,
        "docs": [f"work/{rid}/{n}" for n, _ in STAGES if (d / n).exists()]
        + [f"work/{rid}/gates/{x.name}" for x in gates if not x.name.startswith(("G1_", "FINAL_"))]
        + ([f"work/{rid}/00_text.md"] if (d / "00_text.md").exists() else []),
        "job": last,
        "jobv": job_view(job) if job else None,
        "busy": bool(job),
    }


def idea_state(d: Path) -> dict:
    iid = d.name
    first = read(d / "idea.md").split("## 메모", 1)[-1].strip().splitlines()
    job = active_job(iid)
    done = is_done(d / "note.md")
    last = job or last_job(iid)
    steps = [{"key": "up", "label": "메모", "icon": "✎", "state": "done"},
             {"key": "find", "label": "자료 찾기", "icon": "⌕",
              "state": "done" if done else ("running" if job else ("hold" if last and last["status"] in ("failed", "interrupted") else "todo"))},
             {"key": "done", "label": "정리 완성", "icon": "★", "state": "done" if done and not job else "todo"}]
    return {
        "id": iid,
        "title": (first[0] if first else "")[:60],
        "done": done, "complete": done and not job,
        "steps": steps, "progress": round(100 * sum(s["state"] == "done" for s in steps) / 3),
        "can_export": done,
        "docs": [f"ideas/{iid}/{n}" for n in ("note.md", "idea.md") if (d / n).exists()],
        "job": last,
        "busy": bool(job),
    }


def my_rows() -> list[dict]:
    rows = read_list()
    owners = load_owners()
    return [r for r in rows if owners.get(r["ID"].strip()) == g.uid]


def my_ideas() -> list[Path]:
    ds = sorted([p for p in IDEAS.glob("I-*") if p.is_dir()]) if IDEAS.exists() else []
    owners = load_owners()
    return [p for p in ds if owners.get(p.name) == g.uid]


# ---------- 화면 · API ----------
@app.get("/")
def index():
    resp = send_from_directory(WEB, "index.html")
    resp.headers["Cache-Control"] = "no-cache"  # 화면을 고친 뒤 예전 화면이 남지 않게
    return resp


@app.get("/api/state")
def state():
    rows, ideas = my_rows(), my_ideas()
    ids = {r["ID"].strip() for r in rows} | {p.name for p in ideas}
    recent = sorted([j for j in jobs.values() if j["target"] in ids], key=lambda j: j["created"], reverse=True)[:20]
    return jsonify({
        "demands": [demand_state(r) for r in rows],
        "ideas": [idea_state(p) for p in ideas],
        "jobs": recent,
        "claude": bool(shutil.which("claude")),
        "next_id": next_id("D", [r["ID"].strip() for r in read_list()]),
        "unclaimed": len(unclaimed_ids()),
    })


def unclaimed_ids() -> list[str]:
    o = load_owners()
    ids = [r["ID"].strip() for r in read_list()]
    if IDEAS.exists():
        ids += [p.name for p in IDEAS.glob("I-*") if p.is_dir()]
    return [t for t in ids if t not in o]


@app.post("/api/claim")
def claim():
    """주인 표시가 없는 예전 자료를 지금 브라우저 사용자 것으로 가져온다."""
    ids = unclaimed_ids()
    claim_unowned(ids, g.uid)
    resumed = []
    for t in ids:  # 예전 방식(사람 승인 대기)에서 멈춰 있던 자료는 자동으로 끝까지 이어서 진행
        d = WORK / t
        if t.startswith("D-") and is_done(d / "01_card.md") and not is_done(d / "05_brief.md") and not active_job(t):
            start_job("research", t)
            resumed.append(t)
    return jsonify({"claimed": ids, "resumed": resumed})


@app.post("/api/upload")
def upload():
    f = request.files.get("file")
    if not f or not f.filename:
        abort(400, "파일이 없습니다.")
    name = Path(f.filename).name.strip()
    if Path(name).suffix.lower() not in ALLOWED_EXT:
        abort(400, "hwp · hwpx · pdf · docx · md · txt · png · jpg · webp만 받습니다.")
    with lock:
        rows = read_list()
        rid = next_id("D", [r["ID"].strip() for r in rows])
        PCP.mkdir(parents=True, exist_ok=True)
        if (PCP / name).exists():
            name = f"{rid}_{name}"
        f.save(PCP / name)
        note = (request.form.get("note") or "").replace("\n", " ").strip()
        outname = safe_name(request.form.get("outname") or "") or f"{rid}_검토자료"
        rows.append({"ID": rid, "파일명": name, "비고": note, "결과파일명": outname})
        write_list(rows)
        o = load_owners()
        o[rid] = g.uid
        save_owners(o)
    prep = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "prepare.py")], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if prep.returncode != 0:
        return jsonify({"id": rid, "ok": False, "message": prep.stdout + prep.stderr}), 500
    return jsonify({"id": rid, "ok": True, "job": None, "prepare": prep.stdout})


@app.post("/api/demand/<rid>/run")
def run_demand(rid):
    """처음부터(또는 멈춘 곳부터) 끝까지 다시 실행."""
    require_mine(rid)
    mode = (request.get_json(silent=True) or {}).get("mode")
    if not (WORK / rid).is_dir():
        abort(404)
    if is_done(WORK / rid / "01_card.md"):
        return jsonify(start_job("research", rid, mode=mode))
    return jsonify(start_job("card", rid, then="research", mode=mode))


@app.post("/api/research/start")
def research_start():
    """고른 프로젝트들의 사전조사를 모드를 정해 한꺼번에 시작(작업은 두 개씩 차례로 돈다)."""
    body = request.get_json(silent=True) or {}
    owners = load_owners()
    started, skipped = [], []
    for rid in [str(x) for x in body.get("ids") or []]:
        if owners.get(rid) != g.uid or not (WORK / rid).is_dir() or active_job(rid):
            skipped.append(rid)
            continue
        if is_done(WORK / rid / "01_card.md"):
            started.append(start_job("research", rid, mode=body.get("mode")))
        else:
            started.append(start_job("card", rid, then="research", mode=body.get("mode")))
    if not started:
        abort(400, "시작할 프로젝트가 없습니다(이미 진행 중이거나 내 프로젝트가 아님).")
    return jsonify({"started": [j["target"] for j in started], "skipped": skipped})


def _send_export(tid, fmt, ids=None):
    if fmt not in FORMATS:
        abort(400, "md · json · hwpx · pdf만 지원합니다.")
    OUTPUTS.mkdir(exist_ok=True)
    if tid is None:
        name, title = "수요_개요표", "수요 개요 표"
    elif tid.startswith("I-"):
        name = title = f"{tid}_아이디어_참고자료"
    else:
        row = next((r for r in read_list() if r["ID"].strip() == tid), None)
        if row is None:
            abort(404)
        name = title = out_name(row)
    p = OUTPUTS / f"{name}.{fmt}" if tid else OUTPUTS / f"{name}_{g.uid[:8]}.{fmt}"
    try:
        export_docs.build(tid, fmt, p, title, ids=ids)
    except Exception as e:  # noqa: BLE001
        abort(400, f"{fmt} 파일을 만들지 못했습니다: {e}")
    return send_file(p, as_attachment=True, download_name=f"{name}.{fmt}")


@app.get("/api/overview/download/<fmt>")
def overview_download(fmt):
    return _send_export(None, fmt, ids=[r["ID"].strip() for r in my_rows()])


@app.get("/api/demand/<rid>/download/<fmt>")
def demand_download(rid, fmt):
    require_mine(rid)
    if not (WORK / rid / "01_card.md").exists():
        abort(404)
    return _send_export(rid, fmt)


@app.get("/api/idea/<iid>/download/<fmt>")
def idea_download(iid, fmt):
    require_mine(iid)
    if not (IDEAS / iid / "note.md").exists():
        abort(404)
    return _send_export(iid, fmt)


@app.post("/api/idea")
def new_idea():
    text = ((request.get_json(silent=True) or {}).get("text") or "").strip()
    if not text:
        abort(400, "내용이 비었습니다.")
    IDEAS.mkdir(exist_ok=True)
    with lock:
        iid = next_id("I", [p.name for p in IDEAS.glob("I-*")])
        d = IDEAS / iid
        (d / "sources").mkdir(parents=True)
        o = load_owners()
        o[iid] = g.uid
        save_owners(o)
    (d / "idea.md").write_text(f"# {iid} 아이디어 메모\n\n- 적은 날: {now()}\n\n## 메모\n{text}\n", encoding="utf-8")
    (d / "note.md").write_text(read(TEMPLATES / "idea_note.md").replace("{ID}", iid), encoding="utf-8")
    return jsonify({"id": iid, "job": start_job("idea", iid)})


@app.post("/api/idea/<iid>/run")
def rerun_idea(iid):
    require_mine(iid)
    if not (IDEAS / iid / "idea.md").exists():
        abort(404)
    return jsonify(start_job("idea", iid))


@app.post("/api/check/<tid>")
def check(tid):
    if not re.fullmatch(r"[DI]-\d+", tid):
        abort(400)
    require_mine(tid)
    r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "check.py"), tid], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return jsonify({"code": r.returncode, "output": r.stdout + r.stderr})


@app.get("/api/doc")
def doc():
    rel = request.args.get("path", "")
    p = (ROOT / rel).resolve()
    allowed = [WORK.resolve(), IDEAS.resolve()]
    if p.suffix != ".md" or not p.exists() or not any(a in p.parents for a in allowed):
        abort(404)
    m = re.search(r"(?:work|ideas)[\\/]([DI]-\d+)", rel)
    if not m:
        abort(404)
    require_mine(m.group(1))
    text = read(p)
    return jsonify({"path": rel, "html": render_md(text), "placeholders": text.count(PLACEHOLDER)})


# ---------- A. 수요조사 ----------
def read_survey() -> list[dict]:
    if not SURVEY_LIST.exists():
        return []
    with SURVEY_LIST.open(encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f) if (r.get("ID") or "").strip()]


def write_survey(rows: list[dict]) -> None:
    SURVEY.mkdir(exist_ok=True)
    with SURVEY_LIST.open("w", encoding="utf-8", newline="") as out:
        w = csv.DictWriter(out, fieldnames=SURVEY_COLS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: (r.get(k) or "") for k in SURVEY_COLS})


def next_survey_id(existing: list[str]) -> str:
    nums = [int(m.group(1)) for e in existing if (m := re.fullmatch(r"S-(\d+)", e))]
    return f"S-{(max(nums) + 1) if nums else 1:03d}"


@app.get("/api/survey/state")
def survey_state():
    owners = load_owners()
    items = [r for r in read_survey() if owners.get(r["ID"].strip()) == g.uid]
    rounds = [r for d in sorted(WIKI.glob("W-*"), reverse=True) if owners.get(d.name) == g.uid and (r := read_round(d))] if WIKI.exists() else []
    return jsonify({"items": items, "rounds": rounds})


@app.post("/api/survey/upload")
def survey_upload():
    files = [f for f in request.files.getlist("files") if f and f.filename]
    if not files:
        abort(400, "파일이 없습니다.")
    rnd = (request.form.get("round") or "").replace("\n", " ").strip()[:60]
    added, skipped = [], []
    with lock:
        rows = read_survey()
        o = load_owners()
        SURVEY_IN.mkdir(parents=True, exist_ok=True)
        for f in files:
            name = Path(f.filename).name.strip()
            if Path(name).suffix.lower() not in SURVEY_EXT:
                skipped.append(name)
                continue
            sid = next_survey_id([r["ID"].strip() for r in rows])
            stored = f"{sid}_{safe_name(Path(name).stem)}{Path(name).suffix.lower()}"
            f.save(SURVEY_IN / stored)
            rows.append({"ID": sid, "파일명": stored, "회차": rnd, "올린시각": now()})
            o[sid] = g.uid
            added.append(sid)
        write_survey(rows)
        save_owners(o)
    if not added:
        abort(400, "받을 수 있는 파일이 없습니다(hwp · hwpx · pdf · docx · md · 엑셀 · csv).")
    return jsonify({"added": added, "skipped": skipped})


def read_round(d: Path) -> dict | None:
    try:
        r = json.loads((d / "round.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None
    job = active_job(d.name) or last_job(d.name)
    if (d / "00_목차.md").exists() and not active_job(d.name):
        r["state"], r["status"] = "done", "완성"
    elif job and job["status"] in ("queued", "running"):
        r["state"], r["status"] = "running", "만드는 중"
    else:
        r["state"], r["status"] = "hold", "멈춤 — 다시 만들기를 누르세요"
    r["job"] = job_view(job) if job else None
    r["n"] = 0
    if (d / "items.json").exists():
        try:
            x = json.loads((d / "items.json").read_text(encoding="utf-8"))
            r["n"] = len(x.get("items", []) if isinstance(x, dict) else x)
        except json.JSONDecodeError:
            pass
    return r


def my_round(wid: str) -> Path:
    if not re.fullmatch(r"W-\d{6}-\d{4}(-\d+)?", wid):
        abort(404)
    require_mine(wid)
    d = WIKI / wid
    if not d.is_dir():
        abort(404)
    return d


@app.post("/api/survey/wiki")
def wiki_create():
    """고른 수요조사 자료로 위키 회차를 만들고 라벨 추출 작업을 띄운다."""
    body = request.get_json(silent=True) or {}
    ids = [str(x) for x in body.get("ids") or []]
    owners = load_owners()
    rows = {r["ID"].strip(): r for r in read_survey()}
    pick = [rows[i] for i in ids if i in rows and owners.get(i) == g.uid]
    if not pick:
        abort(400, "위키로 만들 자료를 고르세요.")
    t = datetime.now()
    with lock:
        WIKI.mkdir(parents=True, exist_ok=True)
        wid, n = f"W-{t:%y%m%d-%H%M}", 2
        while (WIKI / wid).exists():
            wid, n = f"W-{t:%y%m%d-%H%M}-{n}", n + 1
        d = WIKI / wid
        d.mkdir()
        note = (body.get("note") or "").replace("\n", " ").strip()[:60]
        meta = {"id": wid, "title": session_label(t) + (f" {note}" if note else ""), "note": note, "created": now(),
                "items": [{"id": r["ID"].strip(), "file": r["파일명"], "round": r.get("회차", "")} for r in pick]}
        (d / "round.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        o = load_owners()
        o[wid] = g.uid
        save_owners(o)
    start_job("wiki", wid, mode=body.get("mode"))
    return jsonify(read_round(d))


@app.post("/api/survey/wiki/<wid>/run")
def wiki_rerun(wid):
    my_round(wid)
    return jsonify(start_job("wiki", wid, mode=(request.get_json(silent=True) or {}).get("mode")))


@app.get("/api/survey/wiki/<wid>")
def wiki_detail(wid):
    d = my_round(wid)
    r = read_round(d)
    try:
        x = json.loads((d / "items.json").read_text(encoding="utf-8"))
        r["records"] = x.get("items", []) if isinstance(x, dict) else x
    except (FileNotFoundError, json.JSONDecodeError):
        r["records"] = []
    r["docs"] = sorted(p.relative_to(d).as_posix() for p in d.rglob("*.md") if p.parent.name != "text")
    return jsonify(r)


@app.get("/api/survey/wiki/<wid>/doc")
def wiki_doc(wid):
    d = my_round(wid)
    p = (d / request.args.get("path", "")).resolve()
    if p.suffix != ".md" or not p.exists() or d.resolve() not in p.parents:
        abort(404)
    return jsonify({"path": p.relative_to(d.resolve()).as_posix(), "html": render_md(read(p))})


@app.get("/api/survey/wiki/<wid>/download/<fmt>")
def wiki_download(wid, fmt):
    d = my_round(wid)
    if fmt == "json":
        if not (d / "items.json").exists():
            abort(404)
        return send_file(d / "items.json", as_attachment=True, download_name=f"수요조사위키_{wid}.json")
    if fmt != "zip":
        abort(400)
    OUTPUTS.mkdir(exist_ok=True)
    base = OUTPUTS / f"수요조사위키_{wid}"
    files = [p for p in d.rglob("*") if p.is_file() and p.parent.name != "text"]
    import zipfile
    with zipfile.ZipFile(f"{base}.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, p.relative_to(d).as_posix())
    return send_file(f"{base}.zip", as_attachment=True, download_name=f"수요조사위키_{wid}.zip")


# ---------- 초기화 (지우지 않고 _trash/로 옮김) ----------
def to_trash(paths: list[Path], scope: str) -> Path:
    dst = TRASH / f"{datetime.now():%y%m%d-%H%M%S}_{scope}"
    for p in paths:
        if p.exists():
            rel = p.resolve().relative_to(ROOT.resolve())
            (dst / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(dst / rel))
    return dst


@app.post("/api/reset/<scope>")
def reset(scope):
    """단계별 초기화. 내 것만, 실행 중인 작업이 있으면 거절. 파일은 _trash/에 남는다."""
    body = request.get_json(silent=True) or {}
    one = (body.get("id") or "").strip()
    owners = load_owners()
    mine_ = lambda t: owners.get(t) == g.uid  # noqa: E731
    with lock:
        if scope == "survey":
            rows = read_survey()
            ids = [r["ID"].strip() for r in rows if mine_(r["ID"].strip())]
            to_trash([SURVEY_IN / r["파일명"] for r in rows if r["ID"].strip() in ids], scope)
            write_survey([r for r in rows if r["ID"].strip() not in ids])
        elif scope == "wiki":
            ids = [d.name for d in WIKI.glob("W-*") if mine_(d.name) and (not one or d.name == one)] if WIKI.exists() else []
            if any(active_job(i) for i in ids):
                abort(409, "만드는 중인 위키가 있습니다. 끝난 뒤 초기화하세요.")
            to_trash([WIKI / i for i in ids], scope)
        elif scope in ("projects", "research"):
            rows = read_list()
            ids = [r["ID"].strip() for r in rows if mine_(r["ID"].strip()) and (not one or r["ID"].strip() == one)]
            if any(active_job(i) for i in ids):
                abort(409, "사전조사가 진행 중인 프로젝트가 있습니다. 끝난 뒤 초기화하세요.")
            if scope == "projects":
                to_trash([PCP / r["파일명"] for r in rows if r["ID"].strip() in ids] + [WORK / i for i in ids], scope)
                write_list([r for r in rows if r["ID"].strip() not in ids])
            else:  # 올린 원문 · 추출 텍스트는 두고 조사 결과만 비운다
                for i in ids:
                    d = WORK / i
                    to_trash([p for p in d.iterdir() if p.name != "00_text.md"] if d.is_dir() else [], f"research_{i}")
                subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "prepare.py")], cwd=ROOT,
                               capture_output=True, text=True, encoding="utf-8", errors="replace")  # 빈 양식 다시 깔기
        elif scope == "committee":
            ids = [d.name for d in REVIEW.glob("R-*") if mine_(d.name)] if REVIEW.exists() else []
            to_trash([REVIEW / i for i in ids], scope)
        elif scope == "results":
            ids = [d.name for d in RESULTS.glob("C-*") if mine_(d.name)] if RESULTS.exists() else []
            to_trash([RESULTS / i for i in ids], scope)
        else:
            abort(404)
        if scope != "research":
            o = load_owners()
            for i in ids:
                o.pop(i, None)
            save_owners(o)
        for jid in [k for k, j in jobs.items() if j["target"] in ids]:
            jobs.pop(jid)
        save_jobs()
    return jsonify({"scope": scope, "count": len(ids), "ids": ids})


@app.get("/api/config/<name>")
def config_doc(name):
    """기획 설정 파일(labels · rubric · committee · layout)을 화면에 보여 준다."""
    if name not in CONFIGS:
        abort(404)
    return jsonify({"html": render_md(read(ROOT / CONFIGS[name]))})


# ---------------- A. About ODA ----------------

@app.get("/api/about/<key>")
def about_page(key):
    """A 메뉴: about/ 폴더의 요약 문서(로컬에서 직접 쓴 파일이라 HTML 허용) · 주요사례 목록."""
    if key == "cases":
        p = ABOUT / "cases.json"
        return jsonify(json.loads(read(p)) if p.exists() else {"items": []})
    name = dict(ABOUT_PAGES).get(key)
    if not name:
        abort(404)
    return jsonify({"html": markdown.markdown(read(ABOUT / name), extensions=["tables", "sane_lists", "md_in_html"])})


# ---------------- D. 세부검토 결과 게시판 ----------------

def session_label(held: datetime) -> str:
    """위원회 회차 제목 — 예: '26.12.5. 13:00"""
    return f"'{held:%y}.{held.month}.{held.day}. {held:%H:%M}"


def read_post(d: Path) -> dict | None:
    f = d / "post.json"
    if not f.exists():
        return None
    post = json.loads(read(f))
    files = d / "files"
    post["files"] = [{"name": x.name, "size": x.stat().st_size} for x in sorted(files.iterdir())] if files.exists() else []
    post["summary_html"] = render_md(post.get("summary", ""))
    return post


def result_summary(res: dict, ses: dict, has_files: bool, mode_note: str) -> str:
    """D 게시판 본문 — 사실 · 확인 필요 사항 중심. 점수 · 순위 · 중요도는 싣지 않는다(확증편향 방지). 안건 번호순. C에서 위원회가 끝나면 자동으로 만든다."""
    short = lambda n: (n or "").split("(")[0].strip()
    cell = lambda t: str(t if t is not None else "").replace("|", "/").replace("\n", " ").strip() or "—"
    rows = sorted(res["rows"], key=lambda r: r.get("id") or "")
    kind = {"질의": "구두질의", "쟁점": "쟁점 확인"}
    L = ["**AI 가상 검토 · 참고자료 전용 — 점수 · 순위 · 중요도 없이 사실과 확인 필요 사항만 정리했습니다. 최종 판단은 오프라인 위원회(사람)**", "",
         "> 사용 기관의 윤리정책을 따르고, 공개자료가 아닌 자료는 기관 보안정책에 따라 마스킹 등 조치 후에만 올립니다. 위원 의견은 가상 페르소나(AI)의 것으로 사실이 아니며, 사용 여부와 판단은 위원이 정합니다.", "",
         "## 1. 검토 개요", "",
         "| 구분 | 내용 |", "|:---|:---|",
         "| 검토 방식 | 가상위원회 — 위원 A 산업계 · B 학계 · C 연구계가 안건별로 의견을 내고, 종합 검토가 독립 실행을 거쳐 확인 사항을 모음 |",
         "| 제공하지 않는 것 | AI 점수 · 순위 · 중요도 (내부 점검용으로만 보관하며 위원회 참고자료 묶음에 넣지 않음) |",
         f"| 안건 수 | {len(rows)}건 (안건 번호순 · 우열 아님) |", "", "## 2. 안건별 사실 요약", "",
         "| 안건 | 국가 | 사업비(억원) | 확인된 점 | 확인되지 않은 점 | 위원 의견이 갈린 점 |", "|:---|:---:|:---:|:---|:---|:---|"]
    for r in rows:
        b = r.get("budget")
        L.append(f"| **{r['id']}** {cell(short(r['name']))} | {cell(r.get('country'))} | {f'{b:g}' if isinstance(b, (int, float)) else '—'} | {cell(r.get('pub', {}).get('certain'))} | {cell(r.get('pub', {}).get('uncertain'))} | {cell(r.get('pub', {}).get('split'))} |")
    L += ["", "※ 같은 항목에서 원문의 값이 서로 다르면 한쪽만 고르지 않고 양쪽을 함께 확인합니다. 비어 있는 항목은 근거가 아니라 확인이 필요한 항목입니다.", "",
          "## 3. 확인 필요 사항 — 구두질의 · 사실확인", "",
          "가상 검토로 확정할 수 없어 실제 위원회에서 제안기관에 직접 묻거나 서류로 대조해야 할 것입니다. 중요도는 매기지 않았고 출처만 적었습니다.", "",
          "| 안건 | 유형 | 확인할 내용 | 출처 |", "|:---|:---:|:---|:---|"]
    for r in rows:
        for m in r.get("must", []):
            L.append(f"| **{r['id']}** | {kind.get(m['kind'], '사실확인')} | {cell(m['text'])} | {cell(' · '.join(m['src']))} |")
    L += ["", "## 4. 첨부", "", "| 구분 | 상태 |", "|:---|:---|",
          "| 결과파일 | " + (f"위원회 참고자료{mode_note} (HWPX · PDF · 점수 · 순위 문서는 넣지 않음) — 아래 '첨부 참고자료'에서 받습니다" if has_files else "아직 없음 — C⑤에서 결과파일을 만들면 자동으로 붙습니다") + " |"]
    return "\n".join(L)


def publish_result(sid: str) -> str | None:
    """C에서 위원회가 끝나면(또는 결과파일이 만들어지면) D 게시판 글을 자동으로 만들고 고친다. 반환: 글 ID."""
    d = REVIEW / sid
    try:
        ses = json.loads(read(d / "session.json"))
        res = json.loads(read(d / "committee" / "result.json"))
        held = datetime.fromisoformat(ses["held_at"])
    except (OSError, ValueError, KeyError):
        return None
    owners = load_owners()
    br = d / "briefing"
    mine = sorted(f for f in br.glob(f"{sid}_*") if f.suffix.lower() in (".hwpx", ".pdf") and "내부점검용" not in f.name) if br.exists() else []
    mode_note = " · 위원 검토의견서(A · B · C) · 안건별 사전조사 별첨" if any("별첨" in f.name for f in mine) else ""
    with lock:
        RESULTS.mkdir(exist_ok=True)
        pid = None
        for pd in RESULTS.iterdir():  # 이 회차의 글이 이미 있으면 그걸 고친다
            pj = pd / "post.json"
            if pj.exists():
                try:
                    old = json.loads(read(pj))
                except ValueError:
                    continue
                if old.get("session") == sid or (not old.get("session") and old.get("held_at") == held.isoformat(timespec="minutes")):
                    pid = pd.name
                    break
        if pid is None:
            pid, n = f"C-{held:%y%m%d-%H%M}", 1
            while (RESULTS / pid).exists():
                n += 1
                pid = f"C-{held:%y%m%d-%H%M}-{n}"
        pdir = RESULTS / pid
        (pdir / "files").mkdir(parents=True, exist_ok=True)
        pj = pdir / "post.json"
        prev = json.loads(read(pj)) if pj.exists() else {}
        for name in prev.get("auto_files", []):  # 이전에 자동으로 붙인 파일만 지우고 다시 붙인다
            (pdir / "files" / name).unlink(missing_ok=True)
        for f in mine:
            shutil.copy2(f, pdir / "files" / f.name)
        post = {"id": pid, "title": session_label(held), "held_at": held.isoformat(timespec="minutes"), "review": sid,
                "session": sid, "items": ", ".join(it["id"] for it in ses["items"]),
                "summary": result_summary(res, ses, bool(mine), mode_note)[:20000],
                "created": prev.get("created") or now(), "updated": now(), "auto_files": [f.name for f in mine], "auto": True}
        pj.write_text(json.dumps(post, ensure_ascii=False, indent=1), encoding="utf-8")
        o = load_owners()
        if owners.get(sid):
            o[pid] = owners[sid]
            save_owners(o)
    return pid


@app.post("/api/results/sync/<sid>")
def results_sync(sid):
    """(수동 보정용) 이 회차의 D 게시글을 지금 상태로 다시 만든다. 보통은 C에서 위원회 · 결과파일 작업이 끝날 때 저절로 실행된다."""
    require_mine(sid)
    pid = publish_result(sid)
    if not pid:
        abort(400, "순위 결정이 끝난 회차만 올릴 수 있습니다.")
    return jsonify({"id": pid})


@app.get("/api/results")
def results_list():
    owners = load_owners()
    posts = []
    if RESULTS.exists():
        for d in RESULTS.iterdir():
            if d.is_dir() and owners.get(d.name) == g.uid and (post := read_post(d)):
                posts.append(post)
    posts.sort(key=lambda p: p.get("held_at", ""), reverse=True)
    return jsonify({"posts": posts})


def save_result_files(d: Path) -> list[str]:
    saved = []
    (d / "files").mkdir(parents=True, exist_ok=True)
    for f in request.files.getlist("files"):
        if not f or not f.filename:
            continue
        name = Path(f.filename).name.strip()
        ext = Path(name).suffix.lower()
        if ext not in RESULT_EXT:
            continue
        stored = f"{safe_name(Path(name).stem)}{ext}"
        f.save(d / "files" / stored)
        saved.append(stored)
    return saved


@app.post("/api/results")
def results_create():
    held_raw = (request.form.get("held_at") or "").strip()
    try:
        held = datetime.fromisoformat(held_raw)
    except ValueError:
        abort(400, "위원회 일시를 넣어 주세요.")
    summary = (request.form.get("summary") or "").strip()[:20000]
    with lock:
        RESULTS.mkdir(exist_ok=True)
        pid = f"C-{held:%y%m%d-%H%M}"
        n = 1
        while (RESULTS / pid).exists():
            n += 1
            pid = f"C-{held:%y%m%d-%H%M}-{n}"
        d = RESULTS / pid
        d.mkdir()
        post = {"id": pid, "title": session_label(held), "held_at": held.isoformat(timespec="minutes"),
                "review": (request.form.get("review") or "").strip()[:40],
                "items": (request.form.get("items") or "").strip()[:200],
                "summary": summary, "created": now()}
        (d / "post.json").write_text(json.dumps(post, ensure_ascii=False, indent=1), encoding="utf-8")
        save_result_files(d)
        o = load_owners()
        o[pid] = g.uid
        save_owners(o)
    return jsonify(read_post(d))


@app.post("/api/results/<pid>/files")
def results_add_files(pid):
    require_mine(pid)
    d = RESULTS / pid
    if not (d / "post.json").exists():
        abort(404)
    if not save_result_files(d):
        abort(400, "받을 수 있는 첨부가 없습니다(hwpx · hwp · pdf · docx · xlsx · pptx · md · json · zip).")
    return jsonify(read_post(d))


def zip_dir(d: Path, names: list[str], out_name: str):
    import io, zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            f = (d / n).resolve()
            if f.parent == d.resolve() and f.is_file():
                z.write(f, f.name)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=out_name, mimetype="application/zip")


def zip_names(d: Path) -> list[str]:
    q = (request.args.get("only") or "").split(",")
    allf = sorted(x.name for x in d.iterdir() if x.is_file() and "내부점검용" not in x.name) if d.exists() else []  # 점수 · 순위 문서는 묶음에서 뺀다
    return [n for n in allf if n in q] if any(q) else allf


@app.get("/api/results/<pid>/zip")
def results_zip(pid):
    require_mine(pid)
    d = RESULTS / pid / "files"
    return zip_dir(d, zip_names(d), f"{pid}_참고자료.zip")


@app.get("/api/committee/<sid>/zip")
def committee_zip(sid):
    require_mine(sid)
    d = REVIEW / sid / "briefing"
    return zip_dir(d, zip_names(d), f"{sid}_위원회자료.zip")


@app.get("/api/results/<pid>/file/<name>")
def results_file(pid, name):
    require_mine(pid)
    d = (RESULTS / pid / "files").resolve()
    p = (d / name).resolve()
    if p.parent != d or not p.exists():
        abort(404)
    return send_file(p, as_attachment=True, download_name=p.name)


# ---------------- C. 위원회 회차 (C3 상정 → C4 가상순위 · C5 참고자료가 회차별로 쌓임) ----------------

SCENE_STOP = set("사업 안건 가능 필요 현재 대한 통해 위한 있는 하는 때문 불확실 여부 경우 관련 대해 따라 그러나 또한 하지만 수준 정도 부분 제안서 구상 계획 있으며 있다 없다 않는 같은 모든 이번 가장 매우 다만 특히 우선 향후 이후 위해".split())
SCENE_JOSA = re.compile(r"(으로|에서|에게|까지|부터|이다|하는|하고|한다|된다|이며|으며|에는|에도|이라|라는|와의|과의|은|는|이|가|을|를|의|에|도|로|와|과|만)$")


def scene_keywords(text: str, n: int = 3) -> list[str]:
    cnt: dict[str, int] = {}
    for w in re.findall(r"[가-힣A-Za-z0-9]{3,12}", text):
        w2 = SCENE_JOSA.sub("", w)
        if len(w2) >= 2 and w2 not in SCENE_STOP and not w2.isdigit():
            cnt[w2] = cnt.get(w2, 0) + 1
    return [w for w, _ in sorted(cnt.items(), key=lambda kv: (-kv[1], text.find(kv[0])))[:n]]


def scene_opinion(f: Path, iid: str, name: str) -> dict | None:
    t = re.sub(r"<br\s*/?>", " ", read(f))
    t = re.sub(r"</?[a-zA-Z][^>]*>", "", t)
    if not (len(t) > 300 and "## 핵심 의견" in t):
        return None
    core = t.split("## 핵심 의견", 1)[1].split("---", 1)[0].strip()
    sents = [x.strip() for x in re.split(r"(?<=[.다요])\s+", core) if x.strip()]
    tags = []
    for line in t.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) >= 3 and re.match(r"^[①②③④⑤⑥]", cells[0]) and cells[2] and cells[2] not in ("-", "없음", "—"):
            tags.append(re.sub(r"\s*(적합성|적정성|\(.*)$", "", cells[0])[:9])
    return {"id": iid, "name": name, "say": [s[:70] for s in sents[:2]], "kw": scene_keywords(core), "tags": tags[:2], "t": int(f.stat().st_mtime)}


def committee_scene(sid: str, mode: str) -> dict:
    """진행 화면(픽셀 장면)용: 위원별로 낸 의견(말풍선 내용) · 채점자가 받은 서류 · 채점 진행."""
    d = REVIEW / sid
    st = committee_state(sid, mode)
    try:
        names = {it["id"]: it.get("name", "") for it in json.loads(read(d / "session.json"))["items"]}
    except (ValueError, KeyError):
        names = {}
    members = {}
    for p, role in PERSONAS.items():
        ops = [o for o in (scene_opinion(d / "committee" / "opinions" / p / f"{i}.md", i, names.get(i, "")) for i in st["ids"]) if o]
        ops.sort(key=lambda o: o["t"])
        members[p] = {"role": role, "ops": ops, "sum": (d / "committee" / "opinions" / p / "00_총평.md").exists()}
    return {"members": members, "total": len(st["ids"]), "runs": st["runs"], "runs_done": st["runs"] - len(st["rank_todo"])}


def read_session(d: Path) -> dict | None:
    f = d / "session.json"
    if not f.exists():
        return None
    ses = json.loads(read(f))
    res = d / "committee" / "result.json"
    ses["result"] = json.loads(read(res)) if res.exists() else None
    br = d / "briefing"
    ses["briefing"] = [{"name": x.name, "size": x.stat().st_size} for x in sorted(br.iterdir()) if x.is_file()] if br.exists() else []
    for key, kinds in (("job", ("committee",)), ("fjob", ("files",))):
        job = max((j for j in jobs.values() if j["kind"] in kinds and j["target"] == d.name), key=lambda j: j["created"], default=None)
        ses[key] = job_view(job) if job else None
    cj = ses.get("job")
    if cj and cj["status"] in ("queued", "running"):
        ses["scene"] = committee_scene(d.name, cj.get("mode"))
    return ses


@app.get("/api/committee")
def committee_list():
    owners = load_owners()
    out = []
    if REVIEW.exists():
        for d in REVIEW.iterdir():
            if d.is_dir() and owners.get(d.name) == g.uid and (ses := read_session(d)):
                out.append(ses)
    out.sort(key=lambda x: (x.get("held_at", ""), x.get("created", "")), reverse=True)
    return jsonify({"sessions": out})


@app.post("/api/committee")
def committee_create():
    """선택한 안건들을 한 회차로 묶어 위원회에 상정한다(예산 한도 없이 건수만 확인)."""
    body = request.get_json(silent=True) or {}
    try:
        held = datetime.fromisoformat((body.get("held_at") or "").strip())
    except ValueError:
        abort(400, "위원회 일시를 넣어 주세요.")
    owners = load_owners()
    items = []
    for it in body.get("items") or []:
        iid = str(it.get("id", "")).strip()
        if owners.get(iid) != g.uid:
            abort(400, f"{iid}: 내 프로젝트가 아닙니다.")
        items.append({"id": iid, "name": str(it.get("name", ""))[:200]})
    if not items:
        abort(400, "상정할 안건을 하나 이상 고르세요.")
    with lock:
        REVIEW.mkdir(exist_ok=True)
        sid = f"R-{held:%y%m%d-%H%M}"
        n = 1
        while (REVIEW / sid).exists():
            n += 1
            sid = f"R-{held:%y%m%d-%H%M}-{n}"
        d = REVIEW / sid
        for sub in ("committee", "briefing"):
            (d / sub).mkdir(parents=True)
        ses = {"id": sid, "title": session_label(held), "held_at": held.isoformat(timespec="minutes"),
               "items": items, "count": len(items), "status": "상정됨 — 위원 의견 · 순위 결정 대기", "created": now()}
        (d / "session.json").write_text(json.dumps(ses, ensure_ascii=False, indent=1), encoding="utf-8")
        o = load_owners()
        o[sid] = g.uid
        save_owners(o)
    return jsonify(read_session(d))


@app.post("/api/committee/<sid>/run")
def committee_run(sid):
    """C④ 위원회 돌리기(끝난 단계는 건너뛰고 이어 함)."""
    require_mine(sid)
    if not (REVIEW / sid / "session.json").exists():
        abort(404)
    body = request.get_json(silent=True) or {}
    if body.get("restart"):  # 처음부터 다시: 기존 의견 · 채점 · 결과파일은 _trash로
        if active_job(sid):
            abort(409, "진행 중인 작업이 있습니다.")
        to_trash([REVIEW / sid / "committee", REVIEW / sid / "briefing"], "committee-restart")
        for sub in ("committee", "briefing"):
            (REVIEW / sid / sub).mkdir(parents=True, exist_ok=True)
        set_session_status(sid, "상정됨 — 위원 의견 · 순위 결정 대기")
    return jsonify(start_job("committee", sid, mode=body.get("mode")))


@app.post("/api/committee/<sid>/files")
def committee_files(sid):
    """C⑤ 결과파일 만들기(가상 심사 결과서 · 위원회 참고자료 …). 순위 결정이 끝난 회차만."""
    require_mine(sid)
    if not (REVIEW / sid / "committee" / "result.json").exists():
        abort(400, "순위 결정이 끝난 뒤에 만들 수 있습니다.")
    return jsonify(start_job("files", sid, mode=(request.get_json(silent=True) or {}).get("mode")))


@app.get("/api/committee/<sid>/file/<name>")
def committee_file(sid, name):
    require_mine(sid)
    d = (REVIEW / sid / "briefing").resolve()
    p = (d / name).resolve()
    if p.parent != d or not p.exists():
        abort(404)
    return send_file(p, as_attachment=True, download_name=p.name)


JOB_KIND = {"card": "개요 카드 작성", "research": "사전조사(유사사례 · 동향 · 기대효과)", "wiki": "수요조사 위키 만들기", "idea": "아이디어 정리", "committee": "가상위원회(위원 의견 · 순위 결정)", "files": "결과파일 만들기"}
WIKI_STAGES = ["원자료 텍스트 추출", "라벨 뽑기(Claude)", "위키 문서 만들기"]


def short_line(x: str) -> str:
    x = x.replace(str(ROOT) + "\\", "").replace(str(ROOT) + "/", "")
    return x[:150]


def job_view(j: dict) -> dict:
    """진행 표시용: 단계 · 경과 · 예상 소요 · 일한 양 · 최근 로그 · 토큰."""
    log = read(JOBS / f"{j['id']}.log")
    lines = [x.strip() for x in log.splitlines() if x.strip() and not x.startswith("[")]
    mode = j.get("mode") or DEFAULT_MODE
    stage, stages, done, total = None, None, None, None
    if j["kind"] == "wiki":
        stage = 2 if "▶ 위키 문서 만들기" in log else 1 if "▶ 원자료 텍스트 추출" in log else 0
        ids, todo = wiki_label_state(j["target"])
        stages = list(WIKI_STAGES)
        if ids:
            stages[1] = f"라벨 뽑기(Claude) {len(ids) - len(todo)}/{len(ids)}건"
            done, total = len(ids) - len(todo), len(ids)
    elif j["kind"] == "committee":
        cs = committee_state(j["target"], mode)
        stage = 3 if "▶ 가상순위 집계" in log else 2 if "▶ 순위 결정" in log else 1 if "▶ 위원 총평" in log else 0
        stages = [f"위원 의견 {cs['ops_total'] - len(cs['ops_todo'])}/{cs['ops_total']}", "위원 총평",
                  f"순위 결정 {cs['runs'] - len(cs['rank_todo'])}/{cs['runs']}회", "가상순위 집계"]
        done = (cs["ops_total"] - len(cs["ops_todo"])) + (3 - len(cs["sum_todo"])) + (cs["runs"] - len(cs["rank_todo"]))
        total = cs["ops_total"] + 3 + cs["runs"]
    elif j["kind"] in ("card", "research"):
        d = WORK / j["target"]
        files = ["01_card.md", "02_similar.md", "03_trend.md", "04_impact.md", "05_brief.md"]
        done, total = sum(1 for f in files if is_done(d / f)), len(files)
    elapsed = 0
    if j.get("started"):
        end = datetime.strptime(j["ended"], "%Y-%m-%d %H:%M:%S") if j.get("ended") else datetime.now()
        elapsed = int((end - datetime.strptime(j["started"], "%Y-%m-%d %H:%M:%S")).total_seconds())
    tl = TALLIES.get(j["id"])
    use = j.get("usage") or ({k: tl[k] for k in ("fresh", "out", "total", "calls")} if tl else {})
    return {"id": j["id"], "kind": j["kind"], "label": JOB_KIND.get(j["kind"], j["kind"]), "target": j["target"],
            "status": j["status"], "created": j["created"], "started": j.get("started"), "elapsed": elapsed,
            "mode": mode, "est_sec": j.get("est_sec"), "done": done, "total": total,
            "stage": stage, "stages": stages, "tail": [short_line(x) for x in lines[-14:]],
            "tokens": (use.get("fresh", 0) + use.get("out", 0)) if use else None, "tokens_total": use.get("total") if use else None,
            "steps": sum(1 for x in lines if x.startswith("▶")), "last": (short_line(lines[-1])[:140] if lines else "")}


@app.get("/api/committee/<sid>/item/<iid>")
def committee_item(sid, iid):
    """회차 안에서 안건 하나의 위원별 검토의견(HTML)."""
    require_mine(sid)
    d = REVIEW / sid / "committee" / "opinions"
    if not re.fullmatch(r"D-\d+", iid):
        abort(404)
    ops = {}
    for p, role in PERSONAS.items():
        t = read(d / p / f"{iid}.md")
        if t:
            ops[p] = {"role": role, "html": render_md(t)}
    return jsonify({"id": iid, "opinions": ops})


@app.get("/api/committee/<sid>/scene")
def committee_scene_api(sid):
    """끝난 위원회를 다시 보여 주기 위한 위원별 의견 전체(말풍선 내용)."""
    require_mine(sid)
    d = REVIEW / sid
    if not (d / "session.json").exists():
        abort(404)
    sc = committee_scene(sid, None)
    try:
        sc["runs"] = int(json.loads(read(d / "committee" / "result.json"))["runs"])
    except (OSError, ValueError, KeyError):
        pass
    sc["runs_done"] = sc["runs"]
    return jsonify(sc)


@app.get("/api/modes")
def api_modes():
    M = json.loads(read(MODES_F))
    return jsonify({"modes": {n: {"label": c["label"], "summary": c["summary"], "goal": c["goal"]} for n, c in M["modes"].items()}, "default": "기본"})


@app.post("/api/estimate")
def api_estimate():
    """고른 대상으로 기본 · 심화 모드 각각의 예상 소요시간 · 토큰."""
    body = request.get_json(silent=True) or {}
    stage = body.get("stage")
    owners = load_owners()
    out = {}
    for name in MODE_NAMES:
        _, cfg, _ = mode_cfg(name)
        if stage == "wiki":
            wid = body.get("wid")
            if wid:
                my_round(wid)
                ids_, todo_ = wiki_label_state(wid)
                n = len(todo_) or sum(1 for i in ids_ if not (WIKI / wid / "labels" / f"{i}.json").exists())
            else:
                n = len([i for i in body.get("ids") or [] if owners.get(str(i)) == g.uid])
            res = plan_wiki(n, name)
        elif stage == "research":
            ids = [str(i) for i in body.get("ids") or [] if owners.get(str(i)) == g.uid]
            res = plan_research(len(ids), name)
        elif stage in ("committee", "files"):
            sid = body.get("sid")
            require_mine(sid)
            k = len(committee_state(sid, name)["ids"])
            res = plan_committee(sid, k, name, scratch=bool(body.get("restart"))) if stage == "committee" else plan_files(k, name)
        else:
            abort(400, "알 수 없는 단계입니다.")
        res["goal"] = cfg["goal"][stage]
        res["label"] = cfg["label"]
        out[name] = res
    return jsonify({"stage": stage, "stage_label": STAGE_LABEL[stage], "modes": out})


@app.get("/api/activity")
def activity():
    """지금 돌아가는 내 작업 목록(머리의 진행 표시)."""
    o = load_owners()
    run = [job_view(j) for j in sorted(jobs.values(), key=lambda j: j["created"])
           if j["status"] in ("queued", "running") and o.get(j["target"]) == g.uid]
    return jsonify({"jobs": run})


@app.get("/api/job/<jid>/log")
def job_log(jid):
    if jid not in jobs:
        abort(404)
    require_mine(jobs[jid]["target"])
    text = read(JOBS / f"{jid}.log")
    return jsonify({"job": jobs[jid], "log": text[-20000:]})


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(409)
def err(e):
    return jsonify({"error": getattr(e, "description", str(e))}), e.code


STARTED = datetime.now()
WATCH = [Path(__file__), ROOT / "modes.json", ROOT / "scripts" / "committee.py", ROOT / "scripts" / "survey_wiki.py", ROOT / "scripts" / "check.py", ROOT / "scripts" / "export_docs.py"]


@app.get("/api/health")
def api_health():
    """서버가 떠 있는지 · 코드가 서버 시작 뒤에 바뀌었는지(바뀌었으면 재시작해야 반영) — 어느 도구로 고쳤든 같은 방법으로 확인."""
    stale = [f.name for f in WATCH if f.exists() and datetime.fromtimestamp(f.stat().st_mtime) > STARTED]
    with lock:
        live = [j for j in jobs.values() if j["status"] in ("queued", "running")]
    run = [{"id": j["id"], "kind": j["kind"], "target": j["target"], "mode": j.get("mode"), "status": j["status"],
            "est_sec": j.get("est_sec"), "started": j.get("started")} for j in live]
    return jsonify({"ok": True, "pid": os.getpid(), "started": STARTED.strftime("%Y-%m-%d %H:%M:%S"), "stale": stale,
                    "running_jobs": len(live), "jobs": run, "lan": str(LAN) if LAN is not None else None,
                    "note": "running_jobs > 0 이면 웹 앱이 claude -p 로 토큰을 쓰는 중 — 다른 도구는 토큰이 큰 작업(하위 에이전트 · 워크플로 · 대량 읽기 · 새 작업 시작)을 미루고, 서버를 재시작하지 않는다."})


if __name__ == "__main__":
    load_jobs()
    print(f"정부지원사업 행정업무 도우미: http://127.0.0.1:{PORT}")
    if LAN is not None:
        import socket
        sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); sk.connect(("192.0.2.1", 9)); my_ip = sk.getsockname()[0]; sk.close()
        print(f"같은 와이파이({LAN})에서만 열림: http://{my_ip}:{PORT}")
    app.run(host="0.0.0.0" if LAN is not None else "127.0.0.1", port=PORT, debug=False, threaded=True)
