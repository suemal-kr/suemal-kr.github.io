"""지킴이 — 사이트 보안·최적화를 자동으로 점검하고, 스스로 고칠 수 있는 것은 고친다.

GitHub가 매일 새벽 한 번, 그리고 사이트 파일이 바뀔 때마다 실행한다.
결과는 guard.json 에 적고, 사이트 첫 화면 '자동 지킴이' 칸에 보여 준다.

스스로 고치는 것
  · 보안 정책(CSP) 지문이 안 맞으면 다시 계산해서 넣음
  · security.txt 유효 기간이 석 달 안으로 남으면 1년 연장
  · 복지 자료(wf.json)에 빈칸이 끼어 커졌으면 다시 압축
스스로 고치지 않고 알리기만 하는 것
  · 바깥 프로그램(Firebase 등)의 새 판·알려진 취약점 — 판을 바꾸면 사이트가 깨질 수 있어 사람이 확인해야 함

사용:  python3 tools/guard.py          (전체: 인터넷으로 취약점·새 판도 확인)
       python3 tools/guard.py --local  (올리기 전 검사: 인터넷 없이, 문제 있으면 실패로 끝남)
"""
import base64, datetime, gzip, hashlib, json, os, re, subprocess, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCAL = "--local" in sys.argv
KST = datetime.timezone(datetime.timedelta(hours=9))
NOW = datetime.datetime.now(KST)
TEXT_EXT = (".html", ".js", ".json", ".py", ".yml", ".yaml", ".sh", ".txt", ".rules", ".webmanifest", ".md")
# 누구나 봐도 되는 Firebase 웹 키(브라우저용, 규칙과 허용 도메인으로 보호). 이것 말고 다른 키가 보이면 경고.
PUBLIC_KEY_SHA = "70b74bdecc201e95"  # sha256 앞 16자 — 키 자체를 여기 또 적지 않으려고 지문만 둠

checks, fixed = [], []


def rd(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as f:
        return f.read()


def wr(p, s):
    with open(os.path.join(ROOT, p), "w", encoding="utf-8") as f:
        f.write(s)


def add(key, name, state, note=""):
    """state: ok(통과) / fix(스스로 고침) / warn(확인 권장) / fail(문제) / skip(이번엔 확인 못 함)"""
    checks.append({"k": key, "n": name, "s": state, "t": note})


def get_json(url, data=None, timeout=20):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", "User-Agent": "suemal-guard"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def files():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
    return [f for f in out if f and f.endswith(TEXT_EXT)]


html = rd("index.html")
sw = rd("sw.js")

# ── 1. 보안 정책(CSP) 지문 ─────────────────────────────────────────────
def csp_of(s):
    m = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]*)">', s)
    return m.group(1) if m else ""


def want_hashes(s):
    sc = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script[^>]*>", s, re.S | re.I)
    return ["'sha256-%s'" % base64.b64encode(hashlib.sha256(x.encode("utf-8")).digest()).decode() for x in sc]


csp = csp_of(html)
if not csp:
    add("csp", "보안 정책(CSP)", "fail", "보안 정책 줄이 없어요")
else:
    miss = [h for h in want_hashes(html) if h not in csp]
    if miss:
        subprocess.run([sys.executable, os.path.join(ROOT, "tools", "csp.py")], check=True, capture_output=True)
        html = rd("index.html"); csp = csp_of(html)
        if [h for h in want_hashes(html) if h not in csp]:
            add("csp", "보안 정책(CSP)", "fail", "스크립트 지문이 안 맞고 자동으로도 못 고쳤어요")
        else:
            add("csp", "보안 정책(CSP)", "fix", "스크립트 지문이 안 맞아 다시 계산해 넣었어요"); fixed.append("index.html")
    else:
        add("csp", "보안 정책(CSP)", "ok", "허락한 스크립트만 실행돼요")

# ── 2. 정책이 느슨해지지 않았는지 ──────────────────────────────────────
if csp:
    d = dict((p.strip().split(" ", 1) + [""])[:2] for p in csp.split(";") if p.strip())
    bad = []
    if "'unsafe-eval'" in csp: bad.append("unsafe-eval 허용")
    if "'unsafe-inline'" in d.get("script-src", ""): bad.append("스크립트 unsafe-inline 허용")
    if d.get("object-src", "") != "'none'": bad.append("object-src 열림")
    if d.get("base-uri", "") != "'none'": bad.append("base-uri 열림")
    if d.get("default-src", "") != "'self'": bad.append("default-src 열림")
    if re.search(r"(^|\s)(\*|https:|http:)(\s|$)", " ".join(d.values())): bad.append("아무 주소나 허용")
    add("strict", "정책 느슨함 검사", "fail" if bad else "ok", ", ".join(bad) or "위험한 허용이 없어요")

# ── 3. 끼워 넣기 쉬운 코드 모양 ───────────────────────────────────────
body = re.sub(r"<script\b[^>]*>.*?</script[^>]*>", "", html, flags=re.S | re.I)
bad = []
if re.search(r"<[^>]+\son[a-z]+\s*=", body): bad.append("태그 안 on… 실행 코드")
if re.search(r"javascript\s*:", html, re.I): bad.append("javascript: 주소")
if re.search(r"\beval\s*\(|new Function\s*\(|document\.write\s*\(", html): bad.append("eval/Function/document.write")
add("inject", "코드 끼워 넣기 통로", "fail" if bad else "ok", ", ".join(bad) or "막혀 있어요")

# ── 4. 바깥 링크·주소 ─────────────────────────────────────────────────
tags = re.findall(r'<a\b[^>]*target=\\?"_blank\\?"[^>]*>', html)
no = [t for t in tags if "noopener" not in t]
plain = sorted(set(u for u in re.findall(r"http://[^\s\"'<>)`]+", html + sw) if "www.w3.org" not in u))
bad = []
if no: bad.append("새 창 링크 %d개에 noopener 없음" % len(no))
if plain: bad.append("암호화 안 된 http 주소 %d개" % len(plain))
add("links", "바깥 링크 안전", "fail" if bad else "ok", ", ".join(bad) or "새 창 링크 %d개 모두 안전" % len(tags))

# ── 5. 바깥 프로그램은 판(버전)까지 정해 두었는지 ──────────────────────
LIBS = {}
for name, ver in re.findall(r"cdn\.jsdelivr\.net/npm/((?:@[\w.-]+/)?[\w.-]+)@(\d+\.\d+\.\d+)", html + sw):
    LIBS.setdefault(name, set()).add(ver)
for ver in re.findall(r"gstatic\.com/firebasejs/(\d+\.\d+\.\d+)", html + sw):
    LIBS.setdefault("firebase", set()).add(ver)
loose = re.findall(r"cdn\.jsdelivr\.net/npm/(?:@[\w.-]+/)?[\w.-]+(?:@(?:latest|\d+|\d+\.\d+))?/", html + sw)
loose = [u for u in loose if not re.search(r"@\d+\.\d+\.\d+/", u)]
multi = [n for n, v in LIBS.items() if len(v) > 1]
bad = []
if loose: bad.append("판을 안 정한 주소 %d개" % len(loose))
if multi: bad.append("판이 섞임: " + ", ".join(multi))
add("pin", "바깥 프로그램 판 고정", "fail" if bad else "ok",
    ", ".join(bad) or " · ".join("%s %s" % (n, sorted(v)[0]) for n, v in sorted(LIBS.items())))

# ── 6. 비밀 열쇠가 올라가지 않았는지 ──────────────────────────────────
PAT = [("개인 키", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), ("GitHub 토큰", r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
       ("서비스 계정", r'"private_key"\s*:'), ("AWS 키", r"\bAKIA[0-9A-Z]{16}\b"),
       ("API 비밀 키", r"\bsk-[A-Za-z0-9_\-]{24,}")]
leak = []
for f in files():
    if f == "tools/guard.py": continue
    try: t = rd(f)
    except Exception: continue
    for nm, p in PAT:
        if re.search(p, t): leak.append("%s(%s)" % (nm, f))
    for k in set(re.findall(r"AIza[0-9A-Za-z_\-]{35}", t)):
        if hashlib.sha256(k.encode()).hexdigest()[:16] != PUBLIC_KEY_SHA: leak.append("모르는 Google 키(%s)" % f)
add("secret", "비밀 열쇠 노출", "fail" if leak else "ok", ", ".join(sorted(set(leak))[:4]) or "올라간 비밀 열쇠가 없어요")

# ── 7. 데이터베이스 규칙 ──────────────────────────────────────────────
try:
    rules = re.sub(r"//.*", "", rd("tools/firestore.rules"))
    opened = re.findall(r"allow\s+[a-z, ]+;", rules)
    for m in re.finditer(r"allow\s+([a-z, ]+):\s*if\s+true\s*;", rules):
        where = re.findall(r"match\s+(/\S+)", rules[:m.start()])[-1:]  # 이 규칙이 속한 자리
        # 점검 모드 스위치(/cfg)는 점검 화면을 보여 주려고 누구나 '읽기'만 가능 — 일부러 열어 둔 것
        if not (where == ["/cfg/{id}"] and m.group(1).strip() in ("read", "get")):
            opened.append(m.group(0))
    add("rules", "데이터베이스 규칙", "fail" if opened else "ok",
        "누구나 읽고 쓸 수 있는 규칙 %d개" % len(opened) if opened else "로그인·본인 확인 없이는 내 기록을 못 읽고 못 써요")
except FileNotFoundError:
    add("rules", "데이터베이스 규칙", "skip", "화면을 새로 올릴 때마다 따로 검사해요")

# ── 7-2. AI 수집 로봇 막기: robots.txt 와 학습 금지 표시가 그대로 있는지 ─────
AI_BOTS = ["GPTBot", "ClaudeBot", "Google-Extended", "Applebot-Extended", "CCBot", "Bytespider",
           "meta-externalagent", "PerplexityBot", "Amazonbot"]
try:
    blocked = set()
    for grp in re.split(r"(?m)^\s*$", rd("robots.txt")):   # 빈 줄로 나뉜 묶음마다
        body = re.sub(r"#.*", "", grp)
        if re.search(r"(?im)^Disallow:\s*/\s*$", body):
            blocked |= {a.strip().lower() for a in re.findall(r"(?im)^User-agent:\s*(.+?)\s*$", body)}
    bad = []
    miss = [b for b in AI_BOTS if b.lower() not in blocked]
    if miss: bad.append("안 막힌 로봇: " + ", ".join(miss))
    if "*" in blocked: bad.append("검색 엔진까지 막혀 있음")
    if 'name="robots" content="noai' not in html or 'name="tdm-reservation" content="1"' not in html:
        bad.append("학습 금지 표시가 빠짐")
    add("ai", "AI 수집 로봇 막기", "fail" if bad else "ok",
        ", ".join(bad) or "AI 수집 로봇 %d종 출입 금지 · AI 학습 금지 표시 (지키지 않는 로봇까지 막지는 못해요)" % len(blocked))
except FileNotFoundError:
    add("ai", "AI 수집 로봇 막기", "fail", "robots.txt 가 없어요")

# ── 7-4. 나눈 웹들: 웹마다 잠금, 보안 정책, 무게, 처리방침이 그대로인지 (webs.json 은 웹 명부가 적은 목록) ─────
try:
    W, bad = json.loads(rd("webs.json"))["webs"], []
    for w in W:
        d, n = os.path.join(ROOT, w["id"]), w["n"]
        have = lambda f: os.path.exists(os.path.join(d, f))
        if not have("index.html"): bad.append(n + ": 첫 쪽이 없음"); continue
        page = rd(w["id"] + "/index.html"); p = csp_of(page)
        if "default-src 'none'" not in p or "'unsafe-eval'" in p or re.search(r"(^|[\s;])(\*|https:|http:)([\s;]|$)", p): bad.append(n + ": 보안 정책이 느슨함")
        if [h for h in want_hashes(page) if h not in p]: bad.append(n + ": 스크립트 지문이 안 맞음")
        if "<title>%s</title>" % n not in page: bad.append(n + ": 이름이 다름")
        if w["state"] == "lock":
            b = open(os.path.join(d, "app.bin"), "rb").read() if have("app.bin") else b""
            if have("app.js") or len(b) < 2000 or len(set(b[:4096])) < 200: bad.append(n + ": 잠겨 있지 않음")   # 잘 잠근 파일은 온갖 바이트가 고르게 섞여 있음
        elif w["state"] == "open" and not have("app.js"): bad.append(n + ": 프로그램이 없음")
        k = (os.path.getsize(os.path.join(d, "app.bin")) if have("app.bin") else 0) / 1024   # 받는 양: 잠근 파일은 이미 압축되어 있고, 열린 판은 압축해 봄
        if have("app.js"): k += len(gzip.compress((page + rd(w["id"] + "/app.js")).encode("utf-8"), 9)) / 1024
        if k > w["max"][0]: bad.append("%s: %dKB, 한도 %dKB" % (n, k, w["max"][0]))
        if not have("privacy.html") or not have("rights.html"): bad.append(n + ": 처리방침이나 권리 쪽이 없음")
        if not re.search(r"""["'`]%s/["'`]""" % w["id"], sw): bad.append(n + ": 인터넷이 끊기면 열리지 않음")   # 사이트에 올라간 것은 줄인 판이라, 이름이 아니라 주소로 찾음
    lock = sum(w["state"] == "lock" for w in W)
    add("webs", "나눈 웹", "fail" if bad else "ok", ", ".join(bad[:4]) or "웹 %d개 모두 정한 대로예요 (잠긴 것 %d개)" % (len(W), lock))
    # 사람이 다시 확인해야 하는 자료: 때가 되면 알리고, 한 달이 넘게 지나면 문제로 봄 (그때부터는 새 판도 올라가지 않음)
    F = [(n, (NOW.date() - datetime.date.fromisoformat(d)).days, d) for w in W for n, d in w.get("fresh", [])]
    old = ["%s: 다시 확인할 때가 %s" % (n, "됐어요" if k < 1 else "%d일 지났어요" % k) for n, k, d in F if k >= 0]
    if F:
        n, k, d = max(F, key=lambda x: x[1])
        add("fresh", "다시 확인할 자료", "fail" if k > 30 else "warn" if old else "ok", ", ".join(old) or "다음은 %d월 %d일에 '%s'" % (int(d[5:7]), int(d[8:]), n))
except FileNotFoundError:
    add("webs", "나눈 웹", "skip", "웹 목록이 없어요")

# ── 7-3. 자동 작업: 바깥에서 받은 프로그램은 '쓰기 권한이 없는 작업'에서만 돌리는지 ─────
# (pip·npx 로 받은 프로그램이 나쁜 것으로 바뀌어도, 저장소와 사이트를 고칠 열쇠를 쥘 수 없게)
OUTSIDE = re.compile(r"\b(?:pip3?|python3? -m pip) install\b|\bnpx\b|\bnpm (?:i|install|ci|exec)\b|\b(?:curl|wget)\b[^\n|]*\|\s*(?:ba)?sh\b")


def wf_jobs(text):
    """자동 작업 파일에서 {작업 이름: 그 작업의 글} 을 뽑음 (들여쓰기 2칸 기준)"""
    body = text.partition("\njobs:\n")[2]
    jobs, cur = {}, None
    for ln in body.split("\n"):
        m = re.match(r"  ([A-Za-z0-9_-]+):\s*$", ln)
        if m:
            cur = m.group(1); jobs[cur] = ""
        elif cur:
            jobs[cur] += ln + "\n"
    return jobs


def wf_problems(text):
    """바깥 프로그램을 받는 작업마다: 권한을 따로 적었고 쓰기가 없는지, 열쇠를 남기지 않는지, 비밀 값을 쓰지 않는지"""
    out = []
    for name, body in wf_jobs(text).items():
        body = re.sub(r"(?m)\s+#.*$", "", body)   # 설명 글은 빼고 봄
        if not OUTSIDE.search(body):
            continue
        perms = re.search(r"(?m)^    permissions:(.*(?:\n      .*)*)", body)
        if not perms:
            out.append(name + ": 권한을 따로 적지 않음")
        elif "write" in perms.group(1):
            out.append(name + ": 쓰기 권한이 있음")
        if "actions/checkout" in body and not re.search(r"persist-credentials:\s*false", body):
            out.append(name + ": 저장소 열쇠를 작업 폴더에 남김")
        if re.search(r"secrets\.|github\.token|GITHUB_TOKEN", body):
            out.append(name + ": 비밀 값을 씀")
    return out


wfdir = os.path.join(ROOT, ".github", "workflows")
if os.path.isdir(wfdir):
    bad, seen = [], 0
    for fn in sorted(os.listdir(wfdir)):
        if fn.endswith((".yml", ".yaml")):
            t = rd(".github/workflows/" + fn)
            seen += len(wf_jobs(t))
            bad += ["%s %s" % (fn, x) for x in wf_problems(t)]
    add("wf", "자동 작업 권한 나누기", "fail" if bad else "ok",
        " / ".join(bad)[:300] or "자동 작업 %d개 확인 · 바깥에서 받은 프로그램은 쓰기 권한 없는 곳에서만 돌아요" % seen)

# ── 8. 취약점 신고 안내(security.txt) — 기한이 다가오면 스스로 연장 ───
ST = ".well-known/security.txt"
try:
    st = rd(ST)
    m = re.search(r"^Expires:\s*(\S+)", st, re.M)
    exp = datetime.datetime.fromisoformat(m.group(1).replace("Z", "+00:00")) if m else None
    if not exp or (exp - NOW).days < 90:
        new = (NOW + datetime.timedelta(days=365)).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT00:00:00Z")
        st = re.sub(r"^Expires:.*$", "Expires: " + new, st, flags=re.M) if m else st.rstrip() + "\nExpires: " + new + "\n"
        wr(ST, st); fixed.append(ST)
        add("sectxt", "취약점 신고 안내", "fix", "유효 기간을 1년 늘렸어요")
    else:
        add("sectxt", "취약점 신고 안내", "ok", "%s까지 유효" % exp.strftime("%Y-%m-%d"))
except FileNotFoundError:
    add("sectxt", "취약점 신고 안내", "warn", "security.txt 가 없어요")

# ── 9. 바깥 프로그램의 알려진 취약점·새 판 (인터넷 필요) ───────────────
libs_out = []
if LOCAL:
    add("vuln", "알려진 취약점", "skip", "올리기 전 검사에서는 건너뜀")
else:
    vul, err = [], 0
    for name, vs in sorted(LIBS.items()):
        ver = sorted(vs)[0]; item = {"n": name, "v": ver}
        try:
            r = get_json("https://api.osv.dev/v1/query", {"package": {"name": name, "ecosystem": "npm"}, "version": ver})
            ids = [v.get("id", "") for v in r.get("vulns", [])]
            item["vuln"] = len(ids)
            if ids: vul.append("%s %s: %s" % (name, ver, ", ".join(ids[:3])))
        except Exception:
            err += 1
        try:
            item["latest"] = get_json("https://registry.npmjs.org/%s/latest" % name.replace("/", "%2F")).get("version", "")
        except Exception:
            pass
        libs_out.append(item)
    if vul: add("vuln", "알려진 취약점", "fail", " / ".join(vul))
    elif err == len(LIBS) and LIBS: add("vuln", "알려진 취약점", "skip", "취약점 목록에 연결하지 못했어요")
    else: add("vuln", "알려진 취약점", "ok", "쓰는 프로그램 %d개에 알려진 취약점이 없어요" % len(LIBS))
    old = ["%s %s→%s" % (i["n"], i["v"], i["latest"]) for i in libs_out
           if i.get("latest") and i["latest"].split(".")[0] != i["v"].split(".")[0]]
    add("fresh", "프로그램 새 판", "warn" if old else "ok",
        ("큰 새 판이 나왔어요: " + ", ".join(old)) if old else "크게 뒤처진 프로그램이 없어요")

# ── 10. 최적화: 크기 재기 + 스스로 압축 ───────────────────────────────
def gz(p):
    with open(os.path.join(ROOT, p), "rb") as f:
        return len(gzip.compress(f.read(), 6))


try:
    raw = rd("wf.json"); packed = json.dumps(json.loads(raw), ensure_ascii=False, separators=(",", ":"))
    if len(packed) < len(raw) - 64:
        wr("wf.json", packed); fixed.append("wf.json")
except Exception:
    pass
def gz_site():
    """사이트에는 주석·빈칸을 뺀 판(tools/build.py)이 올라가므로, 그 판의 무게를 잼. 만들 수 없으면 원본 무게."""
    try:
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import build
        return len(gzip.compress(build.build(rd("index.html")).encode("utf-8"), 6))
    except Exception:
        return gz("index.html")


size = {"page": gz_site(), "news": gz("news-lite.json") if os.path.exists(os.path.join(ROOT, "news-lite.json")) else 0,
        "wf": gz("wf.json") if os.path.exists(os.path.join(ROOT, "wf.json")) else 0}
first = size["page"] + size["news"]
LIMIT = 280_000
add("size", "첫 화면 무게", "warn" if first > LIMIT else "ok",
    "처음 받는 양 %dKB (기준 %dKB%s)" % (first // 1024, LIMIT // 1024, " 넘음" if first > LIMIT else " 이하"))

# ── 11. 실제 속도 점수 (GitHub에서 Lighthouse로 잰 값이 있으면 읽음) ───
perf = None
LH = os.environ.get("LH_JSON", "")


def _num(v, lo, hi):
    """속도 측정 결과는 바깥 프로그램(Lighthouse)이 따로 떨어진 작업에서 만든 파일이라, 숫자이고 범위 안일 때만 믿음"""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi else None


if LH and os.path.isfile(LH) and not os.path.islink(LH) and os.path.getsize(LH) < 12_000_000:
    try:
        lh = json.load(open(LH, encoding="utf-8"))
        cat = lh.get("categories") or {}; au = lh.get("audits") or {}
        perf = {k: round((_num((cat.get(src) or {}).get("score"), 0, 1) or 0) * 100)
                for k, src in (("speed", "performance"), ("a11y", "accessibility"), ("best", "best-practices"), ("seo", "seo")) if src in cat}
        # 다음에 무엇을 고칠지 알 수 있게, 느린 까닭과 감점 항목도 적어 둠
        for k, a in (("fcp", "first-contentful-paint"), ("lcp", "largest-contentful-paint"), ("tbt", "total-blocking-time"), ("cls", "cumulative-layout-shift")):
            v = _num((au.get(a) or {}).get("numericValue"), 0, 600000)
            if v is not None: perf[k] = round(v, 3 if k == "cls" else 0)
        for k, c in (("bestWhy", "best-practices"), ("a11yWhy", "accessibility")):
            ids = [r.get("id") for r in (cat.get(c) or {}).get("auditRefs", []) if isinstance(r, dict) and r.get("weight")]
            perf[k] = [i for i in ids if isinstance(i, str) and re.fullmatch(r"[a-z0-9-]{1,60}", i)
                       and _num((au.get(i) or {}).get("score"), 0, 1) is not None and au[i]["score"] < 0.9][:8]
        try:  # 글자와 바탕 색 차이가 모자란 곳(있으면 3곳까지)
            perf["contrast"] = [str(i.get("node", {}).get("snippet", ""))[:90] for i in au.get("color-contrast", {}).get("details", {}).get("items", [])[:3]]
        except Exception:
            pass
        try:  # 느린 까닭 찾기용: 가장 큰 그림(LCP)이 무엇인지, 어디서 오래 붙잡는지, 무엇이 무거운지 (숫자·짧은 글만, 화면에는 안 씀)
            def _txt(v, n=60): return re.sub(r"[^\w .,:/#()\[\]=%+\-가-힣]", "", str(v))[:n]
            def _items(k): return [i for i in (((au.get(k) or {}).get("details") or {}).get("items") or []) if isinstance(i, dict)]
            dg = {}
            m0 = (_items("metrics") or [{}])[0]
            dg["m"] = {k: round(v) for k, v in ((k, _num(m0.get(src), 0, 600000)) for k, src in (
                ("fcpSeen", "observedFirstContentfulPaint"), ("lcpSeen", "observedLargestContentfulPaint"), ("dclSeen", "observedDomContentLoaded"),
                ("si", "speedIndex"), ("tti", "interactive"))) if v is not None}
            lc = _items("largest-contentful-paint-element")
            if lc:
                nd = ((lc[0].get("items") or [{}])[0].get("node") or {})
                dg["lcpEl"] = _txt(nd.get("selector"), 70); dg["lcpTxt"] = _txt(nd.get("nodeLabel"), 40)
                if len(lc) > 1: dg["lcpPh"] = {_txt(i.get("phase"), 14): round(_num(i.get("timing"), 0, 600000) or 0) for i in (lc[1].get("items") or [])[:4] if isinstance(i, dict)}
            dg["main"] = {_txt(i.get("groupLabel") or i.get("group"), 24): round(_num(i.get("duration"), 0, 600000) or 0) for i in _items("mainthread-work-breakdown")[:6]}
            dg["long"] = [[round(_num(i.get("startTime"), 0, 600000) or 0), round(_num(i.get("duration"), 0, 600000) or 0)] for i in _items("long-tasks")[:8]]
            dg["net"] = [[_txt(str(i.get("url", "")).split("?")[0][-34:], 34), round((_num(i.get("transferSize"), 0, 1e9) or 0) / 1024), round(_num(i.get("networkRequestTime"), 0, 600000) or 0), round(_num(i.get("networkEndTime"), 0, 600000) or 0)]
                         for i in sorted(_items("network-requests"), key=lambda i: -(_num(i.get("transferSize"), 0, 1e9) or 0))[:7]]
            # 화면 뒤에서 난 오류와 브라우저 경고: 무엇인지 알아야 고치므로 짧게 적어 둠 (열쇠와 주소 뒤 물음표 부분은 지움)
            def _clean(v, n): return _txt(re.sub(r"AIza[\w-]+", "(열쇠)", re.sub(r"\?[^\s)\"']*", "", str(v))), n)
            dg["err"] = [[_txt(i.get("source"), 12), _clean(i.get("description"), 150),
                          _clean(i.get("url") or ((i.get("sourceLocation") or {}).get("url") if isinstance(i.get("sourceLocation"), dict) else ""), 60)] for i in _items("errors-in-console")[:5]]
            dg["iss"] = [_clean(i.get("issueType"), 50) for i in _items("inspector-issues")[:5]]
            perf["diag"] = dg
        except Exception:
            pass
        low = [n for k, n in (("a11y", "접근성"), ("best", "권장 사항")) if perf.get(k, 100) < 85]
        add("speed", "속도·접근성 측정", "warn" if low else "ok",
            "속도 %s · 접근성 %s · 권장 사항 %s" % (perf.get("speed", "-"), perf.get("a11y", "-"), perf.get("best", "-")))
    except Exception:
        add("speed", "속도·접근성 측정", "skip", "이번에는 재지 못했어요")
elif not LOCAL:
    add("speed", "속도·접근성 측정", "skip", "이번에는 재지 못했어요")

# ── 12. 베낀 저장소 찾기 ───────────────────────────────────────────────
# GitHub 안에 우리 사이트를 통째로 복사(포크)했거나, 우리만 쓰는 글자(점자기 서비스 번호, 저장 이름)가 든 남의 저장소가 있는지 봄.
# 결과에는 개수만 적음 (남의 저장소 이름은 적지 않음). 다른 곳에 올린 사본은 찾지 못함
if not LOCAL:
    from urllib.parse import quote
    me = "suemal-kr"
    head = {"Accept": "application/vnd.github+json", "User-Agent": "suemal-guard"}
    if os.environ.get("GH_TOKEN"):           # 열쇠 없이 물으면 GitHub 가 자주 거절해서 늘 건너뛰게 됨
        head["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]

    def _gh(u):
        with urllib.request.urlopen(urllib.request.Request("https://api.github.com/" + u, headers=head), timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    hits, okf, okc = set(), False, 0          # 포크와 코드 찾기를 따로: 하나가 안 돼도 다른 하나는 알려 줌
    try:
        hits |= {str(r.get("full_name", "")) for r in _gh("repos/%s/%s.github.io/forks?per_page=100" % (me, me)) if isinstance(r, dict)}
        okf = True
    except Exception as e:
        print("  포크 확인 실패:", getattr(e, "code", type(e).__name__))
    for q in ("7b1d0001-5a3e-4c8e-9b6e-2f6d6f647531", "sueo-brat"):
        try:
            hits |= {str((i.get("repository") or {}).get("full_name", "")) for i in _gh("search/code?per_page=30&q=" + quote('"%s" -user:%s' % (q, me))).get("items", []) if isinstance(i, dict)}
            okc += 1
        except Exception as e:
            print("  코드 찾기 실패:", getattr(e, "code", type(e).__name__))
    k = len({h for h in hits if h and not h.lower().startswith(me + "/")})
    if k:
        add("copy", "베낀 저장소 찾기", "warn", "GitHub 에서 우리 코드가 든 다른 저장소 %d곳을 찾았어요. GitHub 에서 우리 저장소의 Forks 와 코드 검색을 봐 주세요" % k)
    elif okf and okc == 2:
        add("copy", "베낀 저장소 찾기", "ok", "GitHub 에서 우리 사이트를 베낀 저장소를 찾지 못했어요")
    elif okf or okc:
        add("copy", "베낀 저장소 찾기", "ok", "우리 저장소를 복사해 간 곳은 없어요. 코드 찾기는 이번에 못 했어요" if okf else "코드 찾기에서는 나오지 않았어요. 복사해 간 곳은 이번에 못 봤어요")
    else:
        add("copy", "베낀 저장소 찾기", "skip", "이번에는 확인하지 못했어요")

# ── 결과 ─────────────────────────────────────────────────────────────
n = {s: sum(1 for c in checks if c["s"] == s) for s in ("ok", "fix", "warn", "fail", "skip")}
out = {"at": NOW.strftime("%Y-%m-%dT%H:%M:%S+09:00"), "ok": n["fail"] == 0, "n": n, "checks": checks,
       "libs": libs_out, "size": size, "perf": perf, "fixed": sorted(set(fixed))}
for c in checks:
    print({"ok": "✅", "fix": "🔧", "warn": "⚠️", "fail": "❌", "skip": "⏭"}[c["s"]], c["n"], "—", c["t"])
if LOCAL:
    sys.exit(1 if n["fail"] else 0)
# 이전 결과에서 못 잰 값은 이어 씀(속도·새 판)
try:
    prev = json.loads(rd("guard.json"))
    if out["perf"] is None: out["perf"] = prev.get("perf")
    if not out["libs"]: out["libs"] = prev.get("libs", [])
except Exception:
    pass
wr("guard.json", json.dumps(out, ensure_ascii=False, separators=(",", ":")))
print("자동으로 고친 파일:", out["fixed"] or "없음")
if os.environ.get("GITHUB_OUTPUT"):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        f.write("fail=%d\nwarn=%d\n" % (n["fail"], n["warn"]))
        f.write("summary=%s\n" % " / ".join("%s: %s" % (c["n"], c["t"]) for c in checks if c["s"] in ("fail", "warn"))[:900])
