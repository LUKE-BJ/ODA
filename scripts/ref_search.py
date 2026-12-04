"""ODA 통합누리집 사업목록 엑셀(input/ref/*.xlsx)에서 유사·동일사례 후보 찾기.

사용: py -I scripts/ref_search.py 국가 [핵심어 ...] [--any] [--max 40]
- 국가: '수원국' 칸에 들어 있는 글자(예: 몽골, 베트남). 전체를 보려면 '*'.
- 핵심어: 사업명(한글·영문) · 사업분야 · 사업설명에서 찾는다. 하나 이상 일치하면 잡고, 많이 일치한 사업을 먼저(그다음 지출액순) 보여 준다.
- 엑셀은 사업 × 보고년도 행이라, 같은 (자료제출기관, 사업명) 행을 한 사업으로 묶어 연도 범위와 지출액 합계를 보여 준다.
- 처음 한 번 엑셀을 읽어 input/ref/.cache_<파일명>.csv 를 만들고 이후엔 그 캐시를 쓴다(엑셀이 바뀌면 다시 만든다).
- 출력 첫 줄에 파일 · 조건 · 찾은 사업 수를 적는다(검색 기록용).
"""
import csv
import sys
from collections import OrderedDict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
REF = Path(__file__).resolve().parent.parent / "input" / "ref"
COLS = ["사업번호", "보고년도", "자료제출기관", "수원국", "사업실시기관명", "사업명(한글)", "사업명(영문)",
        "사업분야", "원조유형", "사업개시(예정)일", "사업완공(예정)일", "사업설명", "지출액"]


def norm(h):
    return str(h or "").split("\n")[0].replace("[백만달러]", "").strip()


def build_cache(xlsx: Path, cache: Path):
    import openpyxl
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    head = [norm(h) for h in next(rows)]
    idx = {c: head.index(c) for c in COLS if c in head}
    with cache.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLS)
        for r in rows:
            w.writerow(["" if c not in idx or r[idx[c]] is None else str(r[idx[c]]) for c in COLS])


def load(xlsx: Path):
    cache = REF / f".cache_{xlsx.stem}.csv"
    if not cache.exists() or cache.stat().st_mtime < xlsx.stat().st_mtime:
        print(f"(처음 실행: {xlsx.name}을 읽어 캐시를 만듭니다. 1~2분 걸릴 수 있어요)")
        build_cache(xlsx, cache)
    with cache.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main():
    args = sys.argv[1:]
    limit = 40
    if "--max" in args:
        k = args.index("--max")
        limit = int(args[k + 1])
        del args[k:k + 2]
    args = [a for a in args if a != "--any"]
    if not args:
        print("사용: py -I scripts/ref_search.py 국가 [핵심어 ...]")
        sys.exit(2)
    country, keys = args[0], args[1:]
    files = sorted(p for p in REF.glob("*.xlsx") if not p.name.startswith("~$"))
    if not files:
        print("[멈춤] input/ref/ 에 사업목록 엑셀이 없습니다. 지어내지 말고 '목록 없음'으로 기록하세요.")
        sys.exit(2)
    for xlsx in files:
        rows = load(xlsx)
        groups: "OrderedDict[tuple, dict]" = OrderedDict()
        for r in rows:
            if country != "*" and country not in r["수원국"]:
                continue
            text = " ".join(r[c] for c in ("사업명(한글)", "사업명(영문)", "사업분야", "사업설명"))
            hit = {k for k in keys if k.lower() in text.lower()}
            if keys and not hit:
                continue
            key = (r["자료제출기관"], r["사업명(한글)"])
            g = groups.setdefault(key, {"r": r, "years": set(), "ids": set(), "spend": 0.0, "hit": set()})
            g["hit"] |= hit
            g["years"].add(r["보고년도"])
            g["ids"].add(r["사업번호"])
            try:
                g["spend"] += float(r["지출액"] or 0)
            except ValueError:
                pass
        print(f"# 파일: {xlsx.name} · 수원국 '{country}' · 핵심어 {keys or '(없음)'} · 찾은 사업 {len(groups)}개(행 묶음 기준)")
        ranked = sorted(groups.values(), key=lambda g: (-len(g["hit"]), -g["spend"]))
        for g in ranked[:limit]:
            r, ys = g["r"], sorted(y for y in g["years"] if y)
            yr = f"{ys[0]}~{ys[-1]}" if ys else "?"
            desc = (r["사업설명"] or "").replace("\n", " ")[:90]
            print(f"- ({len(g['hit'])}/{len(keys)}개 일치: {', '.join(sorted(g['hit']))}) [{r['자료제출기관']}] {r['사업명(한글)']} | 수원국 {r['수원국']} | 분야 {r['사업분야']} | "
                  f"실시 {r['사업실시기관명']} | 보고 {yr} | 지출 합계 {g['spend']:.2f}백만달러 | "
                  f"사업번호 {', '.join(sorted(g['ids'])[:3])}{' 외' if len(g['ids']) > 3 else ''} | {desc}")
        if len(ranked) > limit:
            print(f"... {len(ranked) - limit}개 더 있음(--max로 늘리거나 핵심어를 좁히세요)")
        if not groups:
            print("찾은 사업 없음 — 핵심어를 넓히거나 수원국 표기를 바꿔 다시 찾으세요.")


if __name__ == "__main__":
    main()
