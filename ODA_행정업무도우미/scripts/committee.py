"""C④ · C⑤ 가상위원회 집계 — 순위 결정자 3회 채점(rank_N.json) → 가상순위 · 결과서 · 오프라인 위원회 참고자료.

사용: py -I scripts/committee.py aggregate R-YYMMDD-HHMM        (C④: 순위 집계 — result.json · 결과서 md)
      py -I scripts/committee.py files R-YYMMDD-HHMM 기본|심화    (C⑤: 결과파일 만들기)
- 입력: review/<회차>/session.json, committee/rank_*.json, committee/opinions/A|B|C/*.md, work/<ID>/01·05
- 집계 출력: committee/result.json(화면 C④), committee/가상심사결과서.md
- 파일 출력(briefing/): 기본 = 가상심사결과서 · 위원회참고자료(md · hwpx · pdf)
                        심화 = 위에 더해 위원검토의견서(A·B·C)와 안건별 사전조사 보고서 별첨(PDF)
- 규칙(rubric.md 4절): 지표 점수는 채점 회차들의 중앙값, 합계 = 지표 중앙값의 합. 동점은 ④ → ③ → 예산 적은 쪽.
"""
import json
import re
import statistics
from difflib import SequenceMatcher
import sys
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_docs  # noqa: E402
from overview import get_overview  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
REVIEW = ROOT / "review"
IND = ["①차별성(10)", "②예산(10)", "③수원국(20)", "④사업모델(20)", "⑤기대효과(20)", "⑥지속가능성(20)"]
PERSONAS = {"A": "산업계 전문가", "B": "학계 전문가", "C": "연구계 전문가(정부사업 기획 · 운영)"}
BADGE = "AI 가상 검토 · 참고자료 전용 · 최종 판단은 위원회(사람)"
# 위원회에 내보내는 자료에 붙는 고지(윤리 · 보안 · 확증편향 방지). 점수 · 순위는 위원회 제공본에 넣지 않는다.
REF_NOTICE = [
    "> **이 자료는 참고자료입니다.** 사실과 확인이 필요한 사항만 담았으며, 점수 · 순위 · 중요도는 담지 않았습니다.",
    "> 위원 의견은 가상 페르소나(AI)가 만든 것으로 사실이 아닙니다. 사용 여부와 판단은 위원이 정하며, 원문 확인과 최종 판단은 담당자와 위원회가 합니다.",
    "> 사용 기관의 윤리정책을 따르고, 공개자료가 아닌 자료는 기관 보안정책에 따라 마스킹 등 조치 후에만 시스템에 올립니다.",
]
INTERNAL_NOTICE = [
    "> **내부 점검용 — 위원회 · 위원에게 제공하지 않습니다.** AI 가상 점수 · 순위는 시스템의 안정성 점검과 개선에만 씁니다.",
    "> 위원 판단이 점수 · 순위에 쏠리는 확증편향을 막기 위해 위원회 참고자료 묶음에는 이 문서를 넣지 않습니다.",
]


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


def cell(t) -> str:
    return str("" if t is None else t).replace("|", "/").replace("\n", " ").strip()


def fmt(x) -> str:
    return "—" if x is None else (f"{x:.1f}".rstrip("0").rstrip(".") if isinstance(x, float) else str(x))


def section(md: str, head: str) -> str:
    m = re.search(rf"^##\s*{re.escape(head)}[^\n]*\n(.*?)(?=^##\s|\Z)", md, re.S | re.M)
    return m.group(1).strip() if m else ""


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def rank_order(rows, key_total):
    """합계 내림차순, 동점은 ④ → ③ → 예산 적은 쪽."""
    return sorted(rows, key=lambda r: (-key_total(r), -r["_s"][3], -r["_s"][2], r.get("_b") if r.get("_b") is not None else 1e9))


_TOK = re.compile(r"[가-힣A-Za-z0-9]{2,}")
_JOSA = re.compile(r"(으로|에서|에게|까지|부터|이다|하는|하고|한다|된다|이며|으며|에는|에도|이라|라는|와의|과의|은|는|이|가|을|를|의|에|도|로|와|과|만)$")
_STOP = set("사업 안건 가능 필요 현재 대한 통해 위한 있는 하는 때문 여부 경우 관련 대해 따라 그러나 또한 하지만 수준 정도 부분 제안서 계획 있으며 있다 없다 않는 같은 모든 확인 미확인 근거 없음 아니면 어떻게 무엇".split())


def _toks(t: str) -> set[str]:
    out = set()
    for w in _TOK.findall(t):
        w = _JOSA.sub("", w)
        if len(w) >= 2 and w not in _STOP:
            out.add(w)
    return out


def _clean(t: str) -> str:
    t = re.sub(r"^[-*\d.)\s]+", "", t.strip())
    t = re.sub(r"\*\*|__|`", "", t)
    return t.strip()


SCORE_WORDS = re.compile(r"채점|등급|점수|감점|가점|\d+점|우수|보통|미흡|과락|절충|택함|채택|rubric|(?<!\d)순위")
SCORE_PHRASES = [re.compile(x) for x in (
    r"(?<=불명)으로\s*지속가능성\s*보수적[^;.]*",
    r"→?\s*(로\s*)?(rubric\s*원칙상?\s*)?우수\s*불가(\([^)]*\))?", r"(으로)?\s*보수적(으로)?[^;.\[]*", r"\((매우 우수|우수|보통|미흡)[^)]*\)")]


def neutral(t: str) -> str:
    """점수 · 등급 · 채점 판단 문구를 지운 뒤, 그래도 남는 구절(; 또는 문장 단위)은 뺀다. 남는 것이 없으면 빈 문자열."""
    t = str(t or "")
    for rx in SCORE_PHRASES:
        t = rx.sub("", t)
    out = []
    for part in re.split(r"\s*[;；]\s*", t):
        keep = " ".join(x for x in re.split(r"(?<=[가-힣\])]\.)\s+", part.strip()) if x and not SCORE_WORDS.search(x))
        if keep:
            out.append(keep)
    return "; ".join(out)


def must_checks(sid: str, i: str, row: dict) -> list[dict]:
    """안건 1건에 대해 실제 위원회에서 구두질의 · 사실확인으로 꼭 짚어야 할 것을 모은다.
    출처: 위원 A·B·C의 '위원회에 묻고 싶은 질문' · '근거 미확인 의견', 순위 결정자의 확인 필요 사항 · 위원 의견이 갈린 지점,
    사전조사 브리프의 '모르는 것 · 빠진 단계'. 비슷한 것은 하나로 묶고, 중요도는 매기지 않고 출처만 병기한다."""
    raw: list[tuple[str, str, str]] = []
    for p in PERSONAS:
        op = opinion(sid, p, i)
        for kind, head in (("질의", "위원회에 묻고 싶은 질문"), ("확인", "근거 미확인 의견")):
            for line in section(op, head).splitlines():
                c = _clean(line)
                if len(c) > 10:
                    raw.append((kind, c, f"위원 {p}"))
    for c in row.get("checks") or []:
        if neutral(_clean(c)):
            raw.append(("확인", neutral(_clean(c)), "가상 종합 검토"))
    if row.get("split") and neutral(_clean(row["split"])):
        raw.append(("쟁점", neutral(_clean(row["split"])), "가상 종합 검토"))
    for line in section(read(WORK / i / "05_brief.md"), "모르는 것 · 빠진 단계").splitlines():
        c = _clean(line)
        if len(c) > 10:
            raw.append(("확인", c, "사전조사"))
    cl: list[dict] = []
    for kind, text, src in raw:
        tk = _toks(text)
        hit = None
        for c in cl:
            sh = len(tk & c["tk"])
            if sh >= 3 and sh / max(1, min(len(tk), len(c["tk"]))) >= 0.34:
                hit = c
                break
        if hit is None:
            cl.append({"kind": kind, "text": text, "srcs": {src}, "tk": set(tk)})
            continue
        hit["srcs"].add(src)
        hit["tk"] |= tk
        if kind == "쟁점" or (kind == "질의" and hit["kind"] == "확인"):
            hit["kind"] = kind if hit["kind"] != "쟁점" else "쟁점"
            if kind == "질의":
                hit["text"] = text  # 묻는 형태가 있으면 그 문장을 대표로
    order = {"쟁점": 0, "질의": 1, "확인": 2}
    out = []
    for c in cl:
        t = c["text"] if len(c["text"]) <= 230 else c["text"][:228].rstrip() + "…"
        out.append({"kind": c["kind"], "text": t, "src": sorted(c["srcs"])})
    out.sort(key=lambda m: order[m["kind"]])  # 유형별로만 묶는다(중요도 순 아님 · 출처 수로 가르지 않음)
    return out[:10]


def checklist_lines(must: list[dict]) -> list[str]:
    if not must:
        return ["- (모인 항목 없음)"]
    return [f"- **[{'구두질의' if m['kind'] == '질의' else '쟁점 확인' if m['kind'] == '쟁점' else '사실확인'}]** {m['text']} _(출처: {' · '.join(m['src'])})_" for m in must]


def aggregate(sid: str) -> dict:
    d = REVIEW / sid
    ses = json.loads(read(d / "session.json"))
    ids = [it["id"] for it in ses["items"]]
    runs = []
    for f in sorted((d / "committee").glob("rank_*.json")):
        try:
            rows = {r["id"]: r for r in json.loads(read(f))["rows"]}
        except (ValueError, KeyError, TypeError):
            print(f"(읽지 못함: {f.name})")
            continue
        if all(i in rows and len(rows[i].get("scores") or []) == 6 for i in ids):
            runs.append(rows)
    if not runs:
        raise SystemExit("채점 결과(rank_*.json)가 없습니다.")
    # 회차별 순위(순위 범위용)
    run_rank = []
    for rows in runs:
        rr = [{"id": i, "_s": [num(x) or 0 for x in rows[i]["scores"]], "_b": num(rows[i].get("budget_eok"))} for i in ids]
        run_rank.append({r["id"]: k for k, r in enumerate(rank_order(rr, lambda r: sum(r["_s"])), 1)})
    out = []
    for i in ids:
        per = [r[i] for r in runs]
        sc = [[num(x) or 0 for x in p["scores"]] for p in per]
        med = [round(statistics.median(c), 1) for c in zip(*sc)]
        totals = [round(sum(s), 1) for s in sc]
        mt = statistics.median(totals)
        rep = per[min(range(len(per)), key=lambda k: abs(totals[k] - mt))]  # 중앙값에 가장 가까운 회차의 이유를 보인다
        budget = next((num(p.get("budget_eok")) for p in per if num(p.get("budget_eok")) is not None), None)
        checks = []
        for p in per:
            for c in p.get("checks") or []:
                # 3회 채점이 같은 점을 조금씩 다르게 적으므로 비슷한 문장은 하나만 남긴다
                if not any(SequenceMatcher(None, c, o).ratio() > 0.5 for o in checks):
                    checks.append(c)
        rk = [rr[i] for rr in run_rank]
        out.append({"id": i, "name": rep.get("name", ""), "country": rep.get("country", ""), "budget": budget,
                    "budget_basis": rep.get("budget_basis", ""), "_s": med, "_b": budget,
                    "scores": med, "total": round(sum(med), 1), "range": f"{fmt(min(totals))}~{fmt(max(totals))}",
                    "rank_range": f"{min(rk)}~{max(rk)}", "grades": rep.get("grades", []), "reasons": rep.get("reasons", []),
                    "certain": rep.get("certain", ""), "uncertain": rep.get("uncertain", ""), "split": rep.get("split", ""),
                    "exclude": any(bool(p.get("exclude")) for p in per), "checks": checks})
    for r in out:
        r["must"] = must_checks(sid, r["id"], r)
        r["pub"] = {**{k: neutral(r.get(k)) for k in ("certain", "uncertain", "split")}, "reasons": [neutral(x) for x in r.get("reasons") or []]}  # 화면 · 게시글에 내보내는 문구
    ordered = rank_order(out, lambda r: r["total"])
    for k, r in enumerate(ordered, 1):
        r["rank"] = k
        r["per100"] = round(r["budget"] / r["total"] * 100, 1) if r["budget"] and r["total"] else None
        r.pop("_s"), r.pop("_b")
    return {"id": sid, "title": ses.get("title", sid), "badge": BADGE, "runs": len(runs),
            "created": datetime.now().strftime("%Y-%m-%d %H:%M"), "rows": ordered}


def result_md(res: dict) -> str:
    L = [f"# 가상 심사 결과서 (내부 점검용 · 제공 금지) — {res['title']} 위원회", f"> {res['badge']}", *INTERNAL_NOTICE,
         "- 심사자: `committee.md` 3절 순위 결정자(산업 · 에너지 ODA 전담 공공기관 사업 선정 평가위원장 유형) · 판단 원칙: 제한된 예산에서의 효율 · 실행 확실성",
         f"- 독립 채점 {res['runs']}회 · 지표 점수 = 회차 중앙값 · 합계 = 지표 중앙값의 합 · 동점은 ④ → ③ → 예산 적은 쪽",
         "", "## Ⅰ. 순위 총괄표", "",
         "| 순위 | 사업명 | 국가 | 예산(억원) | " + " | ".join(IND) + " | 합계(100) | 점수 범위 | 순위 범위 | 비고 |",
         "|" + "---|" * (len(IND) + 8)]
    for r in res["rows"]:
        L.append(f"| {r['rank']} | {r['id']} {cell(r['name'])} | {cell(r['country'])} | {fmt(r['budget'])} | "
                 + " | ".join(fmt(x) for x in r["scores"]) + f" | **{fmt(r['total'])}** | {r['range']} | {r['rank_range']} | {'지원 제외 검토' if r['exclude'] else ''} |")
    L += ["", "## Ⅱ. 예산 효율 참고", "", "예산 한도 없음 — 상정 안건 전부 비교. 순위는 점수로만 정하고 이 표는 참고용.", "",
          "| 순위 | 사업 | 예산(억원) | 100점당 예산(억원) | 예산 근거 |", "|---|---|---|---|---|"]
    for r in res["rows"]:
        L.append(f"| {r['rank']} | {r['id']} {cell(r['name'])} | {fmt(r['budget'])} | {fmt(r['per100'])} | {cell(r['budget_basis'])} |")
    L += ["", "## Ⅲ. 사업별 채점 근거"]
    for r in res["rows"]:
        L += ["", f"### {r['rank']}위 · {r['id']} {r['name']} — {fmt(r['total'])}점 (범위 {r['range']}, 순위 {r['rank_range']})", "",
              "| 지표 | 등급 · 점수 | 판정 이유 · 근거 |", "|---|---|---|"]
        for k, ind in enumerate(IND):
            g = r["grades"][k] if k < len(r["grades"]) else ""
            why = r["reasons"][k] if k < len(r["reasons"]) else ""
            L.append(f"| {ind} | {cell(g)} · {fmt(r['scores'][k])} | {cell(why)} |")
        L += ["", f"- 확실한 성과: {r['certain']}", f"- 불확실한 성과: {r['uncertain']}", f"- 위원 의견이 갈린 지점: {r['split']}"]
    L += ["", "## Ⅳ. 확인 필요 사항 — 구두질의 · 사실확인",
          "", "> 가상 검토만으로는 확정할 수 없어 실제 위원회에서 제안기관에 직접 묻거나 서류로 대조해야 할 것. 중요도는 매기지 않았다."]
    for r in res["rows"]:
        L += ["", f"### {r['id']} {r['name']}", ""] + checklist_lines(r.get("must") or [])
    return "\n".join(L) + "\n"


def opinion(sid: str, p: str, i: str) -> str:
    return read(REVIEW / sid / "committee" / "opinions" / p / f"{i}.md")


def first_lines(t: str, n: int = 3) -> str:
    xs = [re.sub(r"^[-*\d.\s]+", "", x).strip() for x in t.splitlines() if x.strip()]
    return " / ".join(xs[:n])


def briefing_md(res: dict, sid: str, extras: bool = False) -> str:
    rows = {r["id"]: r for r in res["rows"]}
    ses = json.loads(read(REVIEW / sid / "session.json"))
    L = [f"# 오프라인 위원회 참고자료 — {res['title']} 위원회", f"> {BADGE}", *REF_NOTICE, f"- 안건 {len(ses['items'])}건(안건 번호순 · 우열 아님) · 만든 날 {res['created']}", "",
         "## 1. 안건 총괄표", "", "| 안건 | 사업명 | 국가 | 사업기간 | 사업비 | 한 줄 요약 |", "|---|---|---|---|---|---|"]
    for it in ses["items"]:
        i = it["id"]
        ov = get_overview(read(WORK / i / "01_card.md"))
        one = first_lines(section(read(WORK / i / "05_brief.md"), "사업 한 줄"), 2)
        L.append(f"| {i} | {cell(ov['사업명'])} | {cell(ov['수원국명'])} | {cell(ov['사업기간'])} | {cell(ov['사업비'])} | {cell(one)} |")
    L += ["", "## 2. 안건별 검토 요약"]
    for it in ses["items"]:
        i = it["id"]
        br = read(WORK / i / "05_brief.md")
        L += ["", f"### {i} {rows[i]['name'] if i in rows else ''}", ""]
        for h in ("사업 한 줄", "주요 이슈", "논의 필요사항"):
            body = section(br, h)
            if body:
                L += [f"**{h}**", "", body, ""]
    L += ["", "## 3. 관점별 주요 의견 비교", "", "> 가상 페르소나(AI)의 의견이며 사실이 아닙니다. 같은 양식으로 안건마다 같은 분량만 옮겼습니다.", "", "| 안건 | 위원 A (산업계) | 위원 B (학계) | 위원 C (연구계) |", "|---|---|---|---|"]
    for it in ses["items"]:
        i = it["id"]
        L.append(f"| {i} | " + " | ".join(cell(first_lines(section(opinion(sid, p, i), "핵심 의견"), 3)) for p in PERSONAS) + " |")
    L += ["", "## 4. 확인 필요 사항 — 구두질의 · 사실확인",
          "", "> 위원 A · B · C의 질문 · 근거 미확인 의견, 가상 검토의 확인 사항, 사전조사의 빠진 단계를 안건별로 묶었다. 중요도는 매기지 않았고 출처만 적었다. 원문에서 값이 서로 다르면 한쪽만 고르지 않고 양쪽을 함께 적는다."]
    for it in ses["items"]:
        i = it["id"]
        L += ["", f"**{i} {rows[i]['name'] if i in rows else ''}**", ""] + checklist_lines(rows.get(i, {}).get("must") or [])
    L += ["", "## 별첨. 안건별 사전조사 보고서", "", ("별첨 파일(R-…_별첨_D-XX_사전조사.pdf)로 함께 제공한다." if extras else "C② 프로젝트별 화면에서 안건마다 HWPX · PDF로 내려받는다(이 묶음에는 넣지 않음). 심화 모드로 결과파일을 만들면 별첨 PDF가 함께 들어간다.")]
    return "\n".join(L) + "\n"


def opinions_md(sid: str, p: str, ids: list[str]) -> str:
    c = REVIEW / sid / "committee" / "opinions" / p
    head = read(c / "00_총평.md") or f"# 위원 검토의견서 — 위원 {p} ({PERSONAS[p]})"
    parts = [head.strip(), "", *REF_NOTICE, "", "## Ⅱ. 안건별 의견"]
    try:
        musts = {r["id"]: r.get("must") or [] for r in json.loads(read(REVIEW / sid / "committee" / "result.json"))["rows"]}
    except (ValueError, KeyError):
        musts = {}
    for i in ids:
        t = opinion(sid, p, i).strip()
        parts += ["", re.sub(r"^# ", "### ", re.sub(r"^## ", "#### ", t, flags=re.M), flags=re.M)]
        if musts.get(i):
            parts += ["", f"#### 확인 필요 사항 ({i} · 위원 3인 · 가상 검토 종합)", ""] + checklist_lines(musts[i])
    return "\n".join(parts) + "\n"


def export(md: str, base: Path, title: str) -> list[str]:
    """md를 그대로 두고 같은 이름의 hwpx · pdf를 만든다(export_docs의 표 · 제목 서식 재사용)."""
    base.with_suffix(".md").write_text(md, encoding="utf-8")
    blocks = [("title", title)] + [b for b in export_docs.parse_md(md) if not (b[0] == "h" and b[1] == 1)]
    export_docs.blocks_of = lambda g, t: blocks
    made = [base.with_suffix(".md").name]
    for ext, fn in (("pdf", export_docs.build_pdf), ("hwpx", export_docs.build_hwpx)):
        try:
            import contextlib
            import io
            import logging
            logging.disable(logging.WARNING)  # hwpx 라이브러리의 fallback 경고를 로그에서 뺀다
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                fn({"kind": "report"}, base.with_suffix("." + ext), title)
            made.append(base.with_suffix("." + ext).name)
        except Exception as e:  # noqa: BLE001
            print(f"({ext} 만들기 실패: {base.name} — {e})")
    return made


def cmd_aggregate(sid: str) -> None:
    """C④: 채점 결과를 모아 가상순위(result.json)와 결과서 md를 만든다."""
    d = REVIEW / sid
    res = aggregate(sid)
    (d / "committee" / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "committee" / "가상심사결과서.md").write_text(result_md(res), encoding="utf-8")
    f = d / "session.json"
    ses = json.loads(read(f))
    ses["status"] = f"내부 점검 집계 완료({res['runs']}회 독립 실행) — 결과파일 만들기 대기"
    f.write_text(json.dumps(ses, ensure_ascii=False, indent=1), encoding="utf-8")
    print("가상순위: " + " · ".join(f"{r['rank']}위 {r['id']} {fmt(r['total'])}" for r in res["rows"]))


def cmd_files(sid: str, mode: str) -> None:
    """C⑤: 결과파일 만들기. 기본 = 결과서 · 참고자료, 심화 = + 위원 검토의견서 · 안건별 사전조사 별첨."""
    d = REVIEW / sid
    res = json.loads(read(d / "committee" / "result.json"))
    modes = json.loads(read(ROOT / "modes.json"))["modes"]
    extras = bool(modes.get(mode, modes["심화"])["files"]["extras"])
    br = d / "briefing"
    br.mkdir(exist_ok=True)
    for old in br.glob(f"{sid}_*"):  # 이 스크립트가 만든 것만 지우고 다시 만든다
        old.unlink(missing_ok=True)
    made = export(result_md(res), br / f"{sid}_가상심사결과서_내부점검용(제공금지)", f"가상 심사 결과서(내부 점검용 · 제공 금지) — {res['title']} 위원회")
    made += export(briefing_md(res, sid, extras), br / f"{sid}_위원회참고자료", f"오프라인 위원회 참고자료 — {res['title']} 위원회")
    if extras:
        ids = sorted(r["id"] for r in res["rows"])
        for p in PERSONAS:
            made += export(opinions_md(sid, p, ids), br / f"{sid}_위원검토의견서_{p}", f"위원 검토의견서 — 위원 {p} ({PERSONAS[p]})")
        for i in ids:
            try:
                out = br / f"{sid}_별첨_{i}_사전조사.pdf"
                export_docs.build(i, "pdf", out, f"{i} 사전조사 보고서")
                made.append(out.name)
            except Exception as e:  # noqa: BLE001
                print(f"({i} 별첨 만들기 실패: {e})")
    f = d / "session.json"
    ses = json.loads(read(f))
    ses["status"] = f"완료 — 결과파일 {len(made)}개({mode} 모드)"
    f.write_text(json.dumps(ses, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"결과파일 {len(made)}개({mode} 모드): {', '.join(made)}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 2 and a[0] == "aggregate" and (REVIEW / a[1] / "session.json").exists():
        cmd_aggregate(a[1])
    elif len(a) >= 2 and a[0] == "files" and (REVIEW / a[1] / "committee" / "result.json").exists():
        cmd_files(a[1], a[2] if len(a) > 2 else "심화")
    else:
        raise SystemExit(__doc__)
