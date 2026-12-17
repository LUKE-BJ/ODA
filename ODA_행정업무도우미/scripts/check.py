"""산출물 점검. [필수]가 하나라도 있으면 종료 코드 1, 입력 문제는 2.

점검 내용
- 〔작성〕 칸이 남았는가
- 카드 행마다 원문 위치(p.N / N쪽) 또는 〔원문에 없음〕이 있는가
- 02~04 표 행마다 [S번호] 또는 〔근거 없음〕·〔원문에 없음〕·〔리더 판단〕·〔해당 없음〕이 있는가
- 본문에 쓴 [S번호]가 '## 출처'에 정의되었는가, 정의된 파일이 sources/에 있는가
- 브리프의 이슈·쟁점 줄에 근거 위치가 있는가
- 같은 게이트에서 보류가 두 번 이상인가

사용: py -I scripts\\check.py [D-01 D-02 ...]
"""
import csv
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
LIST = ROOT / "input" / "수요목록.csv"
WORK = ROOT / "work"
IDEAS = ROOT / "ideas"

PLACEHOLDER = "〔작성〕"
MARKERS = ("〔근거 없음〕", "〔원문에 없음〕", "〔리더 판단〕", "〔해당 없음〕")
SRC_TAG = re.compile(r"\[S(\d+)\]")
SRC_DEF = re.compile(r"^\s*-\s*\[S(\d+)\]")
FILE_REF = re.compile(r"파일:\s*`?([^`\s]+)`?")  # 경로를 백틱으로 감싸 적어도 인식
LOCATION = re.compile(r"p\.\s*\d+|\d+\s*쪽")
STAGES = ["01_card.md", "02_similar.md", "03_trend.md", "04_impact.md", "05_brief.md"]
SOURCED_STAGES = {"02_similar.md", "03_trend.md", "04_impact.md", "note.md"}


def table_data_rows(lines):
    """(줄번호, 줄) — 머리행·구분행을 뺀 표 데이터 행."""
    out = []
    for i, line in enumerate(lines):
        if not line.lstrip().startswith("|"):
            continue
        if re.match(r"^\s*\|[\s\-:|]+\|\s*$", line):
            continue
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if re.match(r"^\s*\|[\s\-:|]+\|\s*$", nxt):
            continue  # 머리행
        out.append((i + 1, line))
    return out


def source_section(lines):
    for i, line in enumerate(lines):
        if line.strip().startswith("## 출처"):
            return i
    return None


def check_file(rid: str, d: Path, name: str, issues: list):
    p = d / name
    text = p.read_text(encoding="utf-8")
    lines = text.splitlines()

    def add(level, msg):
        issues.append((level, f"{rid}/{name}: {msg}"))

    n_ph = text.count(PLACEHOLDER)
    if n_ph:
        add("필수", f"미작성 칸 {n_ph}개 (〔작성〕)")

    if name == "01_card.md":
        for ln, row in table_data_rows(lines):
            if PLACEHOLDER in row:
                continue
            if not (LOCATION.search(row) or "〔원문에 없음〕" in row or "〔추정" in row):
                add("필수", f"{ln}줄 원문 위치 없음")

    if name == "01_card.md":
        for f in ("사업명", "수원국명", "수총기관", "수원기관", "수행기관", "사업기간", "사업비", "사업개요"):
            if not re.search(r"^\|\s*" + f + r"\s*\|", text, re.M):
                add("필수", f"개요 표에 '{f}' 행이 없음")

    if name == "02_similar.md":
        has_list = any((ROOT / "input" / "ref").glob("*.xlsx"))
        if has_list:
            if "ODA_목록검색" not in text:
                add("필수", "input/ref 사업목록 검색 결과(sources/ODA_목록검색.md)를 쓰지 않음 — 출처에 올리고 사례를 거기서 골라야 함")
            if re.search(r"(목록 없음|목록 파일[^|]{0,12}없|엑셀[^|]{0,12}없|README\.md만)", text):
                add("필수", "input/ref에 사업목록 엑셀이 있는데 '목록 없음'이라고 적었음")
            if not (d / "sources" / "ODA_목록검색.md").exists():
                add("필수", "sources/ODA_목록검색.md가 없음 — py -I scripts/ref_prepare.py 를 먼저 실행")

    if name in SOURCED_STAGES:
        for ln, row in table_data_rows(lines):
            if PLACEHOLDER in row:
                continue
            if not (SRC_TAG.search(row) or any(m in row for m in MARKERS)):
                add("필수", f"{ln}줄 출처 없음")

    if name in SOURCED_STAGES:
        sec = source_section(lines)
        body = lines if sec is None else lines[:sec]
        used = {m for line in body for m in SRC_TAG.findall(line)}
        defined = {}
        if sec is not None:
            for line in lines[sec + 1:]:
                m = SRC_DEF.match(line)
                if m:
                    defined[m.group(1)] = line
        if used and sec is None:
            add("필수", "'## 출처' 절이 없음")
        for s in sorted(used - defined.keys(), key=int):
            add("필수", f"[S{s}] 출처 정의 없음")
        for s in sorted(defined.keys() - used, key=int):
            if PLACEHOLDER not in defined[s]:
                add("권고", f"[S{s}] 정의했지만 본문에서 쓰지 않음")
        for s, line in defined.items():
            if PLACEHOLDER in line:
                continue
            fm = FILE_REF.search(line)
            if not fm:
                add("권고", f"[S{s}] 원문 파일 없음 — 인용 대조 불가")
            elif not (d / fm.group(1)).exists():
                add("필수", f"[S{s}] 파일 없음: {fm.group(1)}")

    if name == "05_brief.md":
        section = None
        for ln, line in enumerate(lines, 1):
            if line.startswith("## "):
                section = line[3:].strip()
                continue
            if section == "주요 이슈" and re.match(r"^\s*\d+\.", line) and PLACEHOLDER not in line:
                if not re.search(r"\(.+\)\s*$", line):
                    add("권고", f"{ln}줄 이슈에 근거 위치 없음")
        for ln, row in table_data_rows(lines):
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            if PLACEHOLDER in row or len(cells) < 4:
                continue
            if not cells[3] or not cells[1] or not cells[2]:
                add("필수", f"{ln}줄 쟁점에 한쪽 근거 또는 근거 위치가 비었음")


def check_gates(rid: str, d: Path, issues: list):
    g = d / "gates"
    if not g.is_dir():
        return
    holds = {}
    for f in g.glob("G*.md"):
        gate = f.name.split("_")[0]
        if re.search(r"판정:\s*보류", f.read_text(encoding="utf-8")):
            holds[gate] = holds.get(gate, 0) + 1
    for gate, n in holds.items():
        if n >= 2:
            issues.append(("권고", f"{rid}/gates: {gate} 보류 {n}회 — 미해결 지적은 브리프 '모르는 것'에 옮겨 적었는지 확인"))


def check_ideas(targets):
    """아이디어 정리(ideas/I-XX/note.md) 점검."""
    issues = []
    for iid in targets:
        d = IDEAS / iid
        if not (d / "idea.md").exists():
            issues.append(("필수", f"{iid}: idea.md 없음"))
            continue
        if not (d / "note.md").exists():
            issues.append(("필수", f"{iid}: note.md 아직 없음"))
            continue
        check_file(iid, d, "note.md", issues)
    return issues


def report(issues, n):
    must = [m for lv, m in issues if lv == "필수"]
    adv = [m for lv, m in issues if lv == "권고"]
    for m in must:
        print(f"[필수] {m}")
    for m in adv:
        print(f"[권고] {m}")
    print(f"\n대상 {n}건 · [필수] {len(must)} · [권고] {len(adv)}")
    sys.exit(1 if must else 0)


def main():
    idea_targets = [a for a in sys.argv[1:] if a.startswith("I-")]
    if idea_targets:
        if len(idea_targets) != len(sys.argv[1:]):
            print("[멈춤] D-와 I-를 한 번에 섞어 점검하지 않습니다.")
            sys.exit(2)
        report(check_ideas(idea_targets), len(idea_targets))
    if not LIST.exists():
        print("[멈춤] input/수요목록.csv 없음")
        sys.exit(2)
    with LIST.open(encoding="utf-8-sig", newline="") as f:
        ids = [r["ID"].strip() for r in csv.DictReader(f) if (r.get("ID") or "").strip()]
    if not ids:
        print("[멈춤] 수요목록.csv에 수요가 0건입니다.")
        sys.exit(2)
    targets = sys.argv[1:] or ids
    unknown = [t for t in targets if t not in ids]
    if unknown:
        print("[멈춤] 목록에 없는 ID: " + ", ".join(unknown))
        sys.exit(2)

    issues = []
    for rid in targets:
        d = WORK / rid
        if not d.is_dir():
            issues.append(("필수", f"{rid}: work/{rid} 폴더 없음 — prepare.py 먼저"))
            continue
        if not (d / "00_text.md").exists():
            issues.append(("필수", f"{rid}: 00_text.md 없음 — 추출 안 됨"))
        progress = []
        for name in STAGES:
            if (d / name).exists():
                check_file(rid, d, name, issues)
                if PLACEHOLDER not in (d / name).read_text(encoding="utf-8"):
                    progress.append(name[:2])
        check_gates(rid, d, issues)
        print(f"- {rid}: 작성 완료 단계 {', '.join(progress) or '없음'}")
    report(issues, len(targets))


if __name__ == "__main__":
    main()
