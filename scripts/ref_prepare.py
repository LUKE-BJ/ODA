"""수요 카드의 '유사사례 검색용 핵심어'로 ODA 사업목록 엑셀을 자동 검색해 sources/ODA_목록검색.md 로 저장.

사용: py -I scripts/ref_prepare.py D-01
- 연구원이 검색을 빼먹거나 '목록 없음'이라고 잘못 쓰는 일을 막기 위해, 조사 단계 시작 전에 진행자(웹 앱)가 먼저 돌린다.
- 국가: 카드 '대상국가(지역)'의 첫 단어(몽골 등) 또는 '수원국명'. 핵심어: 카드 '## 유사사례 검색용 핵심어' 줄마다 한 번씩 + 전체 합집합 한 번.
"""
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent


def country_of(card: str) -> str:
    for label in ("수원국명", "대상국가(지역)"):
        m = re.search(r"^\|\s*" + re.escape(label) + r"\s*\|\s*([^|]+)\|", card, re.M)
        if m:
            w = re.split(r"[,，、/·(（\s]", m.group(1).strip())[0]
            if w and "〔" not in w and "해당" not in w:
                return w
    return "*"


def keyword_lines(card: str, country: str = "") -> list[list[str]]:
    sec = card.split("## 유사사례 검색용 핵심어", 1)
    if len(sec) < 2:
        return []
    out = []
    for ln in sec[1].splitlines():
        if ln.startswith("#"):
            break
        if ln.strip().startswith("-"):
            ws = [w.strip() for w in re.split(r"[·,/、\s]+", ln.strip().lstrip("-").strip()) if w.strip()]
            ws = [w for w in ws if "〔" not in w and len(w) > 1 and w != country]
            if ws:
                out.append(ws)
    return out


def run(country, keys):
    r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "ref_search.py"), country, *keys, "--max", "30" if len(keys) > 6 else "15"],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout + r.stderr).strip()


def main():
    rid = sys.argv[1]
    d = ROOT / "work" / rid
    card = (d / "01_card.md").read_text(encoding="utf-8") if (d / "01_card.md").exists() else ""
    if not list((ROOT / "input" / "ref").glob("*.xlsx")):
        print("[멈춤] input/ref 에 사업목록 엑셀이 없습니다.")
        sys.exit(2)
    country = country_of(card)
    lines = keyword_lines(card, country)
    union = sorted({w for ln in lines for w in ln})
    queries = [union] + [ln for ln in lines if ln != union]
    (d / "sources").mkdir(parents=True, exist_ok=True)
    out = [f"# ODA 사업목록 자동 검색 기록 ({rid})", "",
           f"- 실행: {datetime.now():%Y-%m-%d %H:%M} · 도구: scripts/ref_search.py · 수원국 조건 '{country}'",
           "- 자료: input/ref/ODA_사업목록_2010-2025.xlsx (ODA 통합누리집 오픈데이터, 연도별 ODA 사업목록)",
           "- 같은 사업의 연도별 행은 묶여 있고, 지출 합계는 보고된 연도 지출액의 합(백만달러)이다.", ""]
    for i, q in enumerate(queries, 1):
        code, text = run(country, q)
        out += [f"## 검색 {i}: {' / '.join(q)}", "", "```", text, "```", ""]
    (d / "sources" / "ODA_목록검색.md").write_text("\n".join(out), encoding="utf-8")
    print(f"저장: work/{rid}/sources/ODA_목록검색.md · 검색 {len(queries)}회 · 수원국 '{country}'")


if __name__ == "__main__":
    main()
