"""G0 입력 점검 + 텍스트 추출 + 양식 복사.

- input/수요목록.csv 가 없거나 0건이면, 또는 원본 파일이 없으면 멈춘다(종료 코드 2).
- 원본을 kordoc으로 work/D-XX/00_text.md 로 추출한다(이미 있으면 건너뜀).
- templates/의 양식을 work/D-XX/ 로 복사한다(이미 있으면 덮어쓰지 않음).

사용: py -I scripts\\prepare.py [--force-text]
"""
import csv
import shutil
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
INPUT = ROOT / "input"
LIST = INPUT / "수요목록.csv"
PCP = INPUT / "pcp"
WORK = ROOT / "work"
TEMPLATES = ROOT / "templates"
STAGE_TEMPLATES = ["01_card.md", "02_similar.md", "03_trend.md", "04_impact.md", "05_brief.md"]
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}


def stop(msg: str) -> None:
    print(f"[멈춤] {msg}")
    sys.exit(2)


def load_list() -> list[dict]:
    if not LIST.exists():
        stop(f"{LIST.relative_to(ROOT)} 이 없습니다. ID,파일명,비고 열로 만드세요.")
    with LIST.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing_cols = {"ID", "파일명"} - set(reader.fieldnames or [])
        if missing_cols:
            stop(f"수요목록.csv에 열이 없습니다: {', '.join(sorted(missing_cols))}")
        rows = [r for r in reader if (r.get("ID") or "").strip()]
    if not rows:
        stop("수요목록.csv에 수요가 0건입니다. 0건으로 진행하지 않습니다.")
    ids = [r["ID"].strip() for r in rows]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        stop(f"ID가 중복됩니다: {', '.join(sorted(dup))}")
    absent = [r["파일명"].strip() for r in rows if not (PCP / r["파일명"].strip()).is_file()]
    if absent:
        stop("input/pcp/ 에 원본이 없습니다: " + ", ".join(absent))
    return rows


def extract(src: Path, dst: Path) -> bool:
    if src.suffix.lower() in (".md", ".txt"):  # 이미 텍스트라 그대로 사용
        shutil.copyfile(src, dst)
        return dst.stat().st_size > 0
    exe = shutil.which("kordoc")
    if exe is None:
        print("  [경고] kordoc을 찾지 못해 추출을 건너뜁니다.")
        return False
    cmd = [exe, str(src), "-o", str(dst), "--silent"]
    if src.suffix.lower() in IMAGE_EXT:
        pass  # 이미지는 kordoc이 자동 OCR
    elif src.suffix.lower() == ".pdf":
        cmd.append("--ocr")  # 텍스트층 없는 페이지만 OCR
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
        print(f"  [실패] 추출 실패: {src.name}\n{result.stderr.strip()[:500]}")
        return False
    return True


def main() -> None:
    force_text = "--force-text" in sys.argv
    rows = load_list()
    print(f"G0 통과: 수요 {len(rows)}건")
    failed = []
    for r in rows:
        rid, fname = r["ID"].strip(), r["파일명"].strip()
        d = WORK / rid
        (d / "sources").mkdir(parents=True, exist_ok=True)
        (d / "gates").mkdir(exist_ok=True)
        text = d / "00_text.md"
        if force_text or not text.exists():
            ok = extract(PCP / fname, text)
            print(f"- {rid}: 추출 {'완료' if ok else '실패'} ({fname})")
            if not ok:
                failed.append(rid)
        else:
            print(f"- {rid}: 추출 텍스트 있음")
        for t in STAGE_TEMPLATES:
            out = d / t
            if not out.exists():
                body = (TEMPLATES / t).read_text(encoding="utf-8")
                out.write_text(body.replace("{ID}", rid).replace("{FILE}", fname), encoding="utf-8")
    if failed:
        stop("추출 실패 건이 있습니다: " + ", ".join(failed))


if __name__ == "__main__":
    main()
