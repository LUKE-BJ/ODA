"""ODA KOREA '우리나라 ODA > 주요사례' 목록을 받아 about/cases.json으로 저장한다.

- 목록 화면(GalleryList)에 보이는 사실 정보만 모은다: 제목 · 추진기관 · 사업명 · 위치/대상 · 기간/예산 · 원문 주소.
- 본문은 옮기지 않는다(원문 링크로 연결). 저작권: ODA KOREA(국무조정실 국제개발협력본부).
- 실행: py -I scripts/about_cases.py
"""
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import date
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "about" / "cases.json"
BASE = "https://www.odakorea.go.kr"
LIST = BASE + "/kor/bbs/GalleryList"
VIEW = BASE + "/kor/bbs/GalleryView?bbs_id=kor_110&post_seq="


def fetch(page: int) -> str:
    body = urllib.parse.urlencode({"activeMenuId": "KOR013005", "pageNo": page, "bbs_id": "kor_110"}).encode()
    req = urllib.request.Request(LIST, data=body, headers={"User-Agent": "Mozilla/5.0 (class project)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def text(html: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html))).strip()


def field(t: str, label: str, nxt: str) -> str:
    m = re.search(r"(?:" + label + r")\s*:?\s*(.*?)(?=" + nxt + r"|$)", t)
    v = m.group(1).strip(" :") if m else ""
    v = re.sub(r"^(추진기관|사업명|사업\s*위치\s*/?\s*대상|사업\s*기간\s*/?\s*예산)\s*:\s*", "", v)
    return v[:160]


def parse(html: str) -> list[dict]:
    items = []
    for li in re.findall(r"<li>\s*<a href=\"javascript:FN_OBJECT\.goDetail\('(\d+)'\);\">(.*?)</a>\s*</li>", html, re.S):
        seq, inner = li
        title = text((re.search(r"<b>(.*?)</b>", inner, re.S) or [None, ""])[1])
        body = text((re.search(r"<p>(.*?)</p>", inner, re.S) or [None, ""])[1])
        t = body.replace("사 업 명", "사업명")
        items.append({
            "id": seq,
            "title": title,
            "org": field(t, "추진기관", "사업명"),
            "name": field(t, "사업명", r"사업\s*위치|사업\s*대상|사업\s*기간"),
            "place": field(t, r"사업\s*위치\s*/?\s*대상|사업\s*위치", r"사업\s*기간"),
            "period_budget": field(t, r"사업\s*기간\s*/\s*예산|사업\s*기간", r"사업\s*목적|사업\s*목표|[가-힣 ]{6,}[.!]"),
            "url": VIEW + seq,
        })
    return items


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    seen, rows = set(), []
    for p in range(1, 40):
        got = [i for i in parse(fetch(p)) if i["id"] not in seen]
        if not got:
            break
        for i in got:
            seen.add(i["id"])
        rows += got
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"source": BASE + "/kor/bbs/GalleryList?bbs_id=kor_110",
                               "fetched": date.today().isoformat(), "items": rows},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(rows)}건 저장 → {OUT}")


if __name__ == "__main__":
    main()
