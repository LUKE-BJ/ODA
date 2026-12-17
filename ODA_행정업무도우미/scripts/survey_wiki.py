"""B. 수요조사 위키 — 회차(survey/wiki/W-YYMMDD-HHMM/) 준비 · 생성.

- prepare <회차>: 고른 원자료(survey/input)를 text/S-XXX.md로 추출한다(원자료는 건드리지 않음 — hy-wiki '원자료 불변').
- build <회차>:   Claude가 쓴 items.json(9개 라벨)으로 위키 문서를 만든다.
                  00_목차 · 건별/ · 국가/ · 부처/ · 분야/ · 통계 · 변경기록. 문서끼리 링크로 잇는다(topic linking).
사용: py -I scripts/survey_wiki.py prepare|build W-261205-1400
"""
import csv
import json
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
SURVEY = ROOT / "survey"
SURVEY_IN = SURVEY / "input"
WIKI = SURVEY / "wiki"
GAP = ("〔원문에 없음〕", "〔근거 없음〕", "확인 불가")
EST = "〔추정"


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def safe(s: str) -> str:
    return (re.sub(r'[\\/:*?"<>|\r\n\t]', "_", str(s)).strip().strip(".") or "미상")[:60]


def clean(v) -> str:
    """판단 라벨에서 〔추정: …〕 같은 꼬리를 뗀 대표값(묶음 기준)."""
    s = re.sub(r"〔[^〕]*〕", "", str(v or "")).strip()
    s = re.sub(r"\s*\(.*\)$", "", s).strip()
    return s or "미상"


def num(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        m = re.search(r"-?\d+(?:\.\d+)?", str(v).replace(",", ""))
        return float(m.group()) if m else None


def fmt(x) -> str:
    return "—" if x is None else (f"{x:,.1f}".rstrip("0").rstrip(".") if isinstance(x, float) else f"{x:,}")


def table(head: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in r) + " |" for r in rows]
    return "\n".join(out)


# ---------- prepare ----------
def sheet_md(path: Path) -> str:
    rows: list[list] = []
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as f:
            rows = list(csv.reader(f))
        parts = [("csv", rows)]
    else:
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        parts = [(ws.title, [[("" if c is None else c) for c in r] for r in ws.iter_rows(values_only=True)]) for ws in wb.worksheets]
    out = []
    for name, rs in parts:
        rs = [r for r in rs if any(str(c).strip() for c in r)][:3000]
        if not rs:
            continue
        w = max(len(r) for r in rs)
        rs = [list(r) + [""] * (w - len(r)) for r in rs]
        out.append(f"## 시트: {name} ({len(rs) - 1}행)\n\n" + table([str(c) for c in rs[0]], rs[1:]))
    return "\n\n".join(out)


def extract(src: Path, dst: Path) -> str:
    if src.suffix.lower() == ".md":  # 이미 글자 파일 — 그대로 옮겨 적음
        dst.write_text(src.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
        return "ok"
    if src.suffix.lower() in (".xlsx", ".xls", ".csv"):
        try:
            dst.write_text(f"# {src.name}\n\n" + sheet_md(src), encoding="utf-8")
            return "ok"
        except Exception as e:  # noqa: BLE001
            return f"실패({e})"
    exe = shutil.which("kordoc")
    if exe is None:
        return "실패(kordoc 없음)"
    cmd = [exe, str(src), "-o", str(dst), "--silent"] + (["--ocr"] if src.suffix.lower() == ".pdf" else [])
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return "ok" if r.returncode == 0 and dst.exists() and dst.stat().st_size else f"실패({r.stderr.strip()[:120]})"


def prepare(d: Path) -> None:
    meta = json.loads((d / "round.json").read_text(encoding="utf-8"))
    (d / "text").mkdir(exist_ok=True)
    for it in meta["items"]:
        src = SURVEY_IN / it["file"]
        dst = d / "text" / f"{it['id']}.md"
        res = "ok" if dst.exists() else (extract(src, dst) if src.exists() else "실패(원자료 없음)")
        print(f"{it['id']} {it['file']}: {res}")


# ---------- build ----------
def link(kind: str, name: str, up: int = 1) -> str:
    return f"[{name}]({'../' * up}{kind}/{quote(safe(name))}.md)"


def empty_dir(p: Path) -> None:
    """폴더는 남기고 안의 .md만 지운다. 원드라이브 동기화 · 탐색기가 잡고 있으면 잠깐 기다려 다시 시도."""
    import time
    p.mkdir(exist_ok=True)
    for f in p.glob("*.md"):
        for wait in (0, 0.5, 1, 2, 4):
            time.sleep(wait)
            try:
                f.unlink(missing_ok=True)
                break
            except PermissionError:
                continue
        else:
            print(f"(지우지 못함 — 덮어씀: {f.name})")


AGRI = ("농림축산식품부", "해양수산부", "산림청")


def norm_labels(x: dict) -> None:
    """묶음마다 달라지는 표기를 labels.md 표기로 맞춘다(가운뎃점 띄어쓰기 · 농림/해양/산림 묶음 후보)."""
    for k in ("주요분야", "수요자료제출", "소관부처"):
        v = x.get(k)
        if isinstance(v, str):
            x[k] = re.sub(r"\s*·\s*", " · ", v.strip())
    m = x.get("소관부처")
    if isinstance(m, str) and m and all(p.strip() in AGRI for p in m.split("/")):
        x["소관부처"] = " / ".join(AGRI)


def merge_labels(d: Path, meta: dict) -> list:
    """labels/S-XXX.json(원자료별)을 회차 순서대로 합쳐 items.json으로 저장. labels/가 없으면 기존 items.json을 쓴다."""
    lab = d / "labels"
    if not lab.exists() or not any(lab.glob("*.json")):
        items = json.loads((d / "items.json").read_text(encoding="utf-8"))
        return items.get("items", []) if isinstance(items, dict) else items
    items, bad = [], []
    for it in meta["items"]:
        f = lab / f"{it['id']}.json"
        if not f.exists():
            bad.append(it["id"])
            continue
        try:
            v = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            bad.append(it["id"])
            continue
        items += [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, dict)]
    for x in items:
        norm_labels(x)
    (d / "items.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"라벨 합치기: {len(items)}건" + (f" · 빠진 원자료 {len(bad)}개({', '.join(bad)})" if bad else ""))
    return items


def build(d: Path) -> None:
    meta = json.loads((d / "round.json").read_text(encoding="utf-8"))
    items = merge_labels(d, meta)
    if isinstance(items, dict):
        items = items.get("items", [])
    if not items:
        raise SystemExit("items.json에 건이 없습니다.")
    for k in ("건별", "국가", "부처", "분야"):
        empty_dir(d / k)
    for it in items:
        it["_국가"], it["_부처"], it["_분야"] = clean(it.get("지원국가")), clean(it.get("소관부처")), clean(it.get("주요분야"))
        it["_예산"] = num(it.get("사업예산_억원"))
        it["_개월"] = num(it.get("개월"))

    # 건별 문서
    for it in items:
        gaps = [k for k in ("지원국가", "소관부처", "사업명", "수요자료제출", "사업기간", "사업예산_억원", "주요분야", "세부분야")
                if any(g in str(it.get(k, "")) for g in GAP) or it.get(k) in (None, "")]
        ests = [k for k, v in it.items() if not k.startswith("_") and EST in str(v)]
        body = [f"# {it['id']} · {it.get('사업명') or '(사업명 미상)'}", "",
                f"> 원자료: `{it.get('src', '')}` (survey/input, 고치지 않음) · 회차 {meta['title']}", "",
                table(["라벨", "값"], [
                    ["지원국가(수원국)", link("국가", it["_국가"]) + (f" — {it['지원국가']}" if clean(it.get('지원국가')) != it.get('지원국가') else "")],
                    ["소관부처", link("부처", it["_부처"])],
                    ["배정사유", it.get("배정사유", "")],
                    ["사업명", it.get("사업명", "")],
                    ["수원국 수요자료 제출", it.get("수요자료제출", "")],
                    ["사업기간", f"{it.get('사업기간', '')} (시작 {it.get('시작연도') or '—'} · 종료 {it.get('종료연도') or '—'} · {fmt(it['_개월'])}개월)"],
                    ["사업예산(억원)", f"{fmt(it['_예산'])}" + (f" · 원문 {it['예산_원문']}" if it.get("예산_원문") else "")],
                    ["주요분야", link("분야", it["_분야"])],
                    ["세부분야", it.get("세부분야", "")],
                ]), ""]
        if it.get("요약"):
            body += ["## 요약", it["요약"], ""]
        if gaps:
            body += [f"> **[근거 공백]** {', '.join(gaps)} — 원문에서 확인하지 못했습니다. 제출기관에 확인이 필요합니다.", ""]
        if ests:
            body += [f"> **[추정 포함]** {', '.join(ests)} — 〔추정: 근거〕로 채운 칸입니다.", ""]
        if it.get("근거"):
            body += ["## 근거(원문 위치 · 인용)", str(it["근거"]), ""]
        body += ["---", "[← 목차](../00_목차.md) · [통계](../통계.md)"]
        (d / "건별" / f"{safe(it['id'])}.md").write_text("\n".join(body), encoding="utf-8")

    def group_doc(kind: str, key: str, title: str, other: list[tuple[str, str]]):
        groups = defaultdict(list)
        for it in items:
            groups[it[key]].append(it)
        for name, its in groups.items():
            bud = sum(i["_예산"] or 0 for i in its)
            lines = [f"# {title}: {name}", "", f"- 건수 **{len(its)}건** · 예산 합계 **{fmt(bud)}억원**", ""]
            for okey, olabel in other:
                c = Counter(i[okey] for i in its)
                lines.append(f"- {olabel}: " + " · ".join(f"{link(dict(_국가='국가', _부처='부처', _분야='분야')[okey], n)} {v}건" for n, v in c.most_common()))
            cols = [(k, n) for k, n in (("_국가", "국가"), ("_부처", "소관부처"), ("_분야", "주요분야")) if k != key]
            lines += ["", table(["ID", "사업명", *[n for _, n in cols], "예산(억원)"],
                                [[f"[{i['id']}](../건별/{safe(i['id'])}.md)", i.get("사업명", ""), *[i[k] for k, _ in cols], fmt(i["_예산"])] for i in its])]
            if kind == "분야":
                sub = defaultdict(list)
                for i in its:
                    sub[clean(i.get("세부분야"))].append(i["id"])
                lines += ["", "## 세부분야"] + [f"### {s}\n" + " · ".join(f"[{x}](../건별/{safe(x)}.md)" for x in ids) for s, ids in sub.items()]
            lines += ["", "---", "[← 목차](../00_목차.md)"]
            (d / kind / f"{safe(name)}.md").write_text("\n".join(lines), encoding="utf-8")
        return groups

    gc = group_doc("국가", "_국가", "국가", [("_분야", "주요분야"), ("_부처", "소관부처")])
    gm = group_doc("부처", "_부처", "소관부처", [("_분야", "주요분야"), ("_국가", "국가")])
    gf = group_doc("분야", "_분야", "주요분야", [("_국가", "국가"), ("_부처", "소관부처")])

    # 통계
    n = len(items)
    buds = [i["_예산"] for i in items if i["_예산"] is not None]
    mons = [i["_개월"] for i in items if i["_개월"] is not None]
    sub_ok = sum(1 for i in items if str(i.get("수요자료제출", "")).startswith("제출"))

    def by(groups):
        return table(["구분", "건수", "예산 합(억원)", "비중"], [[k, len(v), fmt(sum(i["_예산"] or 0 for i in v)), f"{100 * len(v) / n:.0f}%"]
                                                          for k, v in sorted(groups.items(), key=lambda x: -len(x[1]))])

    def cross(a, b):
        ra, cb = sorted({i[a] for i in items}), sorted({i[b] for i in items})
        c = Counter((i[a], i[b]) for i in items)
        return table(["", *cb], [[x, *[c[(x, y)] or "" for y in cb]] for x in ra])

    bands = Counter("미상" if b is None else "10억 미만" if b < 10 else "10~50억" if b < 50 else "50~100억" if b < 100 else "100억 이상" for b in (i["_예산"] for i in items))
    years = Counter(str(i.get("시작연도") or "미상") for i in items)
    stat = [f"# 통계 — {meta['title']}", "",
            table(["건수", "총예산(억원)", "국가 수", "평균 예산(억원)", "평균 기간(개월)", "수원국 자료 제출률"],
                  [[n, fmt(sum(buds)), len(gc), fmt(sum(buds) / len(buds)) if buds else "—", fmt(sum(mons) / len(mons)) if mons else "—", f"{100 * sub_ok / n:.0f}%"]]),
            "", "## 국가별", by(gc), "", "## 소관부처별", by(gm), "", "## 주요분야별", by(gf), "",
            "## 국가 × 주요분야", cross("_국가", "_분야"), "", "## 소관부처 × 주요분야", cross("_부처", "_분야"), "",
            "## 예산 구간", table(["구간", "건수"], [[k, v] for k, v in bands.items()]), "",
            "## 시작연도", table(["연도", "건수"], sorted([[k, v] for k, v in years.items()])), "",
            "## 수원국 수요자료 제출", table(["구분", "건수"], [[k, v] for k, v in Counter(re.sub(r"〔[^〕]*〕", "", str(i.get("수요자료제출") or "")).strip() or "미상" for i in items).most_common()]),
            "", "---", "[← 목차](00_목차.md)"]
    (d / "통계.md").write_text("\n".join(stat), encoding="utf-8")

    toc = [f"# 수요조사 위키 — {meta['title']}", "", f"원자료 {len(meta['items'])}개 파일 → 수요 {n}건 · 만든 시각 {now()}", "",
           "## 건별", *[f"- [{i['id']}](건별/{safe(i['id'])}.md) {i.get('사업명', '')} — {i['_국가']} · {i['_분야']}" for i in items], "",
           "## 국가", " · ".join(f"[{k}](국가/{quote(safe(k))}.md) {len(v)}" for k, v in sorted(gc.items(), key=lambda x: -len(x[1]))), "",
           "## 소관부처", " · ".join(f"[{k}](부처/{quote(safe(k))}.md) {len(v)}" for k, v in sorted(gm.items(), key=lambda x: -len(x[1]))), "",
           "## 주요분야", " · ".join(f"[{k}](분야/{quote(safe(k))}.md) {len(v)}" for k, v in sorted(gf.items(), key=lambda x: -len(x[1]))), "",
           "## 그 밖", "- [통계](통계.md) · [변경기록](변경기록.md)"]
    (d / "00_목차.md").write_text("\n".join(toc), encoding="utf-8")
    log = d / "변경기록.md"
    prev = log.read_text(encoding="utf-8") if log.exists() else "# 변경기록\n"
    log.write_text(prev.rstrip() + f"\n- {now()} 생성: 원자료 {', '.join(x['id'] for x in meta['items'])} → 수요 {n}건 (라벨 기준 labels.md)\n", encoding="utf-8")
    print(f"위키 생성: {n}건 · 국가 {len(gc)} · 부처 {len(gm)} · 분야 {len(gf)}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("prepare", "build"):
        raise SystemExit(__doc__)
    rd = WIKI / sys.argv[2]
    if not (rd / "round.json").exists():
        raise SystemExit(f"회차 없음: {rd}")
    (prepare if sys.argv[1] == "prepare" else build)(rd)
