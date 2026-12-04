"""ODA 수요분석 작업대 — 로컬 웹 앱.

ODA 관련 자료(사업계획서 · RFP · PCP)나 아이디어를 올리면, 내용을 정리하고 관련 자료를 찾아
사실관계를 확인 · 검토할 수 있는 '참고 자료집'을 만든다. 사람 승인 단계 없이 끝까지 자동으로 진행한다.

- 자료를 올리면: input/pcp 저장 → 수요목록.csv 추가 → prepare.py(추출·양식) → 카드 → (자동) 유사사례 · 동향 · 영향 · 브리프 · 내부 검수
- 아이디어를 적으면: ideas/I-XX/idea.md 저장 → 아이디어 정리 작업
- 결과는 md · json · hwpx · pdf로 내려받는다.
- 브라우저마다 고유 사용자 표식(쿠키)을 두고, 자기가 올린 것만 보이게 한다.

실행: py -I webapp\\app.py  →  http://127.0.0.1:5173
"""
import csv
import json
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
from flask import Flask, abort, g, jsonify, request, send_file, send_from_directory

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
PLACEHOLDER = "〔작성〕"
PORT = 5173
COOKIE = "oda_uid"
FORMATS = ("md", "json", "hwpx", "pdf")

ALLOWED_EXT = {".hwp", ".hwpx", ".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp"}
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
    "이 폴더(1.midterm) 밖에는 아무것도 쓰지 않는다(.ai-sync 기록 포함). CLAUDE.md와 기준.md를 따른다."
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
    "idea": (
        "{note}\n\n아이디어 {id}: oda-idea-scout 서브에이전트에게 ideas/{id}/idea.md를 읽고 "
        "ideas/{id}/note.md(이미 templates/idea_note.md 양식이 복사되어 있음)를 채우게 하라. 출처 원문은 ideas/{id}/sources/에 저장한다. "
        "메모는 짧고 정보가 모자랄 수 있으니 대상국 · 분야 · 기술 등 전제를 메모에서 도출해 〔추정〕으로 적고 조사하게 하라. "
        "관련 과거 ODA 사업은 ODA 통합누리집 오픈데이터(input/ref 엑셀 → scripts/ref_search.py)에서 찾게 하라. "
        "끝나면 `py -I scripts/check.py {id}`를 실행하고 [필수]가 있으면 한 번만 고치게 한 뒤 결과를 짧게 답하라."
    ),
}

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024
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


# ---------- 작업 실행 ----------
def describe_tool(block: dict) -> str:
    inp = block.get("input") or {}
    for key in ("description", "file_path", "command", "query", "url", "pattern", "subagent_type"):
        if key in inp:
            return f"▶ {block.get('name')}: {str(inp[key])[:160]}"
    return f"▶ {block.get('name')}"


def run_job(jid: str) -> None:
    job = jobs[jid]
    log_path = JOBS / f"{jid}.log"
    with lock:
        job["status"], job["started"] = "running", now()
        save_jobs()
    exe = shutil.which("claude")
    prompt = PROMPTS[job["kind"]].format(note=NOTE, id=job["target"])
    rc = -1
    with log_path.open("w", encoding="utf-8") as log:
        log.write(f"[{now()}] 시작: {job['kind']} {job['target']}\n")
        log.flush()
        if job["kind"] == "research":
            prep = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "ref_prepare.py"), job["target"]],
                                  cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
            log.write("▶ ODA 사업목록 자동 검색: " + (prep.stdout + prep.stderr).strip() + "\n")
            log.flush()
        if exe is None:
            log.write("claude 명령을 찾지 못했습니다.\n")
        else:
            cmd = [exe, "-p", "--output-format", "stream-json", "--verbose",
                   "--permission-mode", "acceptEdits", "--allowedTools", *ALLOWED_TOOLS]
            proc = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
            proc.stdin.write(prompt)
            proc.stdin.close()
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
                    log.write(f"\n== 결과 ==\n{ev.get('result', '')}\n")
                    if ev.get("is_error"):
                        log.write("(오류로 끝남)\n")
                log.flush()
            rc = proc.wait()
        log.write(f"\n[{now()}] 종료 코드 {rc}\n")
    with lock:
        job["status"] = "done" if rc == 0 else "failed"
        job["ended"], job["returncode"] = now(), rc
        save_jobs()
    if rc == 0 and job.get("then"):
        start_job(job["then"], job["target"])


def start_job(kind: str, target: str, then: str | None = None) -> dict:
    with lock:
        if active_job(target):
            abort(409, f"{target}에 이미 실행 중인 작업이 있습니다.")
        jid = datetime.now().strftime("%y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:4]
        jobs[jid] = {"id": jid, "kind": kind, "target": target, "status": "queued",
                     "created": now(), "then": then}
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
        "overview": get_overview(read(d / "01_card.md")),
        "can_export": is_done(d / "01_card.md"),
        "complete": complete,
        "progress": round(100 * n_done / len(steps)),
        "steps": steps, "checks": checks,
        "docs": [f"work/{rid}/{n}" for n, _ in STAGES if (d / n).exists()]
        + [f"work/{rid}/gates/{x.name}" for x in gates if not x.name.startswith(("G1_", "FINAL_"))]
        + ([f"work/{rid}/00_text.md"] if (d / "00_text.md").exists() else []),
        "job": last,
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
    return send_from_directory(WEB, "index.html")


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
        abort(400, "hwp · hwpx · pdf · docx · png · jpg · webp만 받습니다.")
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
    job = start_job("card", rid, then="research")
    return jsonify({"id": rid, "ok": True, "job": job, "prepare": prep.stdout})


@app.post("/api/demand/<rid>/run")
def run_demand(rid):
    """처음부터(또는 멈춘 곳부터) 끝까지 다시 실행."""
    require_mine(rid)
    if not (WORK / rid).is_dir():
        abort(404)
    if is_done(WORK / rid / "01_card.md"):
        return jsonify(start_job("research", rid))
    return jsonify(start_job("card", rid, then="research"))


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


@app.get("/api/job/<jid>/log")
def job_log(jid):
    if jid not in jobs:
        abort(404)
    require_mine(jobs[jid]["target"])
    text = read(JOBS / f"{jid}.log")
    return jsonify({"job": jobs[jid], "log": text[-20000:]})


@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(409)
def err(e):
    return jsonify({"error": getattr(e, "description", str(e))}), e.code


if __name__ == "__main__":
    load_jobs()
    print(f"ODA 수요분석 작업대: http://127.0.0.1:{PORT}")
    app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True)
