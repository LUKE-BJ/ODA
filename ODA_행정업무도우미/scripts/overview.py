"""01_card.md에서 '개요' 8항목을 뽑는다. 못 찾으면 '(해당없음)'.

항목: 사업명 · 수원국명 · 수총기관 · 수원기관 · 수행기관 · 사업기간 · 사업비 · 사업개요
(수총기관 = 수원총괄기관)
"""
import re
from pathlib import Path

FIELDS = ["사업명", "수원국명", "수총기관", "수원기관", "수행기관", "사업기간", "사업비", "사업개요"]
NONE = "(해당없음)"
ALIASES = {
    "사업명": ["사업명"],
    "수원국명": ["수원국명", "대상국가(지역)"],
    "수총기관": ["수총기관", "수원총괄기관"],
    "수원기관": ["수원기관"],
    "수행기관": ["수행기관", "수행기관(기업)"],
    "사업기간": ["사업기간", "기간"],
    "사업비": ["사업비", "예산"],
    "사업개요": ["사업개요", "사업 내용(한 줄)"],
}


def card_rows(text: str) -> dict:
    rows = {}
    for line in text.splitlines():
        if not line.lstrip().startswith("|") or re.match(r"^\s*\|[\s\-:|]+\|\s*$", line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0] not in rows:
            rows[cells[0]] = cells[1]
    return rows


def empty(v: str) -> bool:
    v = (v or "").strip()
    if "추천" in v:
        return False
    if v.replace(" ", "") in ("(해당없음)", "〔해당없음〕"):
        return True
    return (not v) or "〔작성〕" in v or v.startswith("〔원문에 없음〕") or v.startswith("〔해당 없음〕") or v in ("-", "없음", "해당없음", "해당 없음")


def from_partner(rows: dict, label: str) -> str:
    """'현지 협력기관' 칸에서 '수원기관: …' · '수원총괄기관: …' 조각을 찾는다."""
    v = rows.get("현지 협력기관", "")
    m = re.search(label + r"\s*[:：]\s*([^/;]+)", v)
    return m.group(1).strip() if m else ""


def get_overview(card_text: str) -> dict:
    rows = card_rows(card_text)
    out = {}
    for f in FIELDS:
        val = ""
        for a in ALIASES[f]:
            if a in rows and not empty(rows[a]):
                val = rows[a]
                break
        if not val and f == "수총기관":
            val = from_partner(rows, "수원총괄기관")
        if not val and f == "수원기관":
            val = from_partner(rows, "수원기관")
        out[f] = val if val and not empty(val) else NONE
    return out
