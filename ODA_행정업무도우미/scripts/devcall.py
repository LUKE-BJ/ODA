"""웹 앱 API를 '그 자료의 소유자'로 불러 본다 — 사람이 브라우저를 쓰지 않아도 Claude Code · Codex가 같은 방법으로 확인한다.
사용: py -I scripts/devcall.py GET /api/committee
      py -I scripts/devcall.py POST /api/estimate '{"stage":"files","sid":"R-YYMMDD-HHMM"}' --as R-YYMMDD-HHMM
--force: 이미 도는 작업이 있어도 토큰을 쓰는 작업을 시작(기본은 거절)
--as <ID>: 그 ID(D-01 · S-003 · W-… · R-… · C-…)의 소유자 쿠키로 보낸다. 없으면 가장 많은 자료를 가진 소유자.
쿠키 값은 출력하지 않는다. 서버는 127.0.0.1에서만 받는다."""
import json
import sys
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")
a = sys.argv[1:]
if len(a) < 2:
    raise SystemExit(__doc__)
force = "--force" in a
if force:
    a.remove("--force")
who = None
if "--as" in a:
    k = a.index("--as")
    who = a[k + 1]
    del a[k:k + 2]
method, path = a[0].upper(), a[1]
body = a[2].encode("utf-8") if len(a) > 2 else None
owners = json.loads((ROOT / "input" / "owners.json").read_text(encoding="utf-8"))
uid = owners.get(who) if who else (Counter(owners.values()).most_common(1) or [(None, 0)])[0][0]
if not uid:
    raise SystemExit("소유자를 찾지 못했습니다(--as 에 올바른 ID를 주세요).")
HEAVY = ("/run", "/api/research/start", "/api/survey/wiki", "/api/upload")  # 토큰을 쓰는 작업을 시작하는 호출
if method == "POST" and not force and any(h in path for h in HEAVY) and "/files" not in path:
    try:
        h = json.loads(urllib.request.urlopen("http://127.0.0.1:5174/api/health", timeout=10).read().decode("utf-8"))
    except OSError:
        h = {"running_jobs": 0}
    if h.get("running_jobs"):
        raise SystemExit("웹 앱이 이미 작업 %d건을 돌리는 중입니다(토큰 사용 중). 끝난 뒤에 시작하거나, 꼭 필요하면 --force 를 붙이세요. %s"
                         % (h["running_jobs"], json.dumps(h.get("jobs"), ensure_ascii=False)))
req = urllib.request.Request("http://127.0.0.1:5174" + path, data=body, method=method,
                             headers={"Cookie": f"oda_uid={uid}", "Content-Type": "application/json"})
try:
    r = urllib.request.urlopen(req, timeout=60)
    txt = r.read().decode("utf-8")
except urllib.error.HTTPError as e:
    txt = e.read().decode("utf-8")
    print("HTTP", e.code)
try:
    print(json.dumps(json.loads(txt), ensure_ascii=False, indent=1)[:12000])
except ValueError:
    print(txt[:12000])
