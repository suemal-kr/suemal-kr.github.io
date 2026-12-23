#!/usr/bin/env python3
"""국립국어원 한국수어사전 '일상생활 수어' 전체 목록 받기 (GitHub Actions에서 주 1회)

정부가 누구나 쓰라고 공개한 오픈API(문화공공데이터광장 · 한국문화정보원 제공)만 씁니다.
  · 사전 누리집(sldict.korean.go.kr) 화면을 긁지 않습니다.
  · 수어 영상 파일을 내려받거나 분석하지 않습니다. 낱말·분류·영상 주소(글자)만 적습니다.
  · 인증키는 저장소 비밀 값(SIGN_KEY)으로만 받고, 기록(log)에 남기지 않습니다.

인증키가 없으면: 아무것도 하지 않고 끝납니다. (python3 tools/signs.py --probe 로 API에 닿는지만 볼 수 있음.
                2026-12-20 GitHub 실행기에서 확인: 닿음 · 키가 없으면 401 Unauthorized)
인증키가 있으면: 전체 목록을 받아 검사한 뒤 signs.json 에 적습니다.
  검사 — 지금 사이트에 있는 낱말의 영상 번호가 받아 온 목록에 충분히 들어 있어야만 저장합니다.
        (받아 온 자료를 잘못 읽었다면 여기서 걸러져, 틀린 자료가 사이트에 올라가지 않습니다.)
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = os.environ.get("SIGN_API") or "https://api.kcisa.kr/openapi/service/rest/meta13/getCTE01701"
KEY = (os.environ.get("SIGN_KEY") or "").strip()
OUT = os.path.join(ROOT, "signs.json")
UA = "Mozilla/5.0 (compatible; suemal-kr-signs/1.0; +https://suemal-kr.github.io/)"
ROWS = 100            # 한 번에 받는 줄 수
MAX_PAGES = 600       # 혹시 끝없이 돌지 않게
MAX_BYTES = 8 << 20   # 한 번 응답 크기 한도
MIN_WORDS = 2000      # 이보다 적으면 덜 받은 것으로 보고 저장하지 않음
MIN_OVERLAP = 0.5     # 사이트에 이미 있는 영상 번호 중 이만큼은 들어 있어야 저장
SRC = "국립국어원 한국수어사전 일상생활 수어 (문화공공데이터광장 오픈API)"
# 영상 주소 꼴: …/multimedia_files/convert/20191004/624421/MOV000244910_700X466.mp4
MOV_RE = re.compile(r"(\d{8}/\d+/MOV\d{6,})")
VIDEO_RE = re.compile(r"\.(?:mp4|webm|m3u8|mov|avi)\b", re.I)
ORIGIN_RE = re.compile(r"origin_no=(\d+)")
# 국립국어원이 정한 일상생활 수어 분류 (2025.4. API에 추가됨)
CATS = ["개념", "경제생활", "교육", "기타", "나라명 및 지명", "동식물", "문화", "사회생활",
        "삶", "식생활", "의생활", "인간", "자연", "정치와 행정", "종교", "주생활"]
CATSET = set(CATS)
NOT_CAT_KEYS = {"title", "alternativeTitle", "subjectKeyword", "description", "subDescription"}


def safe(s):
    """기록에 인증키가 섞여 나가지 않게 가림"""
    s = str(s)
    if KEY:
        for k in {KEY, urllib.parse.quote(KEY, safe=""), urllib.parse.unquote(KEY)}:
            if k:
                s = s.replace(k, "***")
    return s


def get(params, accept="application/json"):
    q = urllib.parse.urlencode(params)
    req = urllib.request.Request(API + "?" + q, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=40) as r:
        body = r.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError("응답이 너무 큼")
        return r.status, r.headers.get("Content-Type", ""), body.decode("utf-8", "replace")


def to_int(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def walk(o):
    yield o
    if isinstance(o, dict):
        for v in o.values():
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v)


def parse(text):
    """응답(XML 또는 JSON)에서 (항목들, 전체 수, 결과 코드, 결과 말) 을 꺼냄"""
    t = text.lstrip("\ufeff \r\n\t")
    items, total, code, msg = [], None, None, None
    if t.startswith("<"):
        if "<!DOCTYPE" in t[:2000] or "<!ENTITY" in t:
            raise ValueError("뜻밖의 XML 선언")
        root = ET.fromstring(t)
        for el in root.iter():
            tag = el.tag.split("}")[-1]
            if tag == "item":
                items.append({c.tag.split("}")[-1]: (c.text or "").strip() for c in el})
            elif tag == "totalCount" and total is None:
                total = to_int(el.text)
            elif tag in ("resultCode", "returnReasonCode") and code is None:
                code = (el.text or "").strip()
            elif tag in ("resultMsg", "returnAuthMsg", "errMsg") and msg is None:
                msg = (el.text or "").strip()
    else:
        d = json.loads(t)
        for o in walk(d):
            if not isinstance(o, dict):
                continue
            if total is None and "totalCount" in o:
                total = to_int(o["totalCount"])
            if code is None and "resultCode" in o:
                code = str(o["resultCode"]).strip()
            if msg is None and "resultMsg" in o:
                msg = str(o["resultMsg"]).strip()
            if not items:
                for k in ("item", "items"):
                    it = o.get(k)
                    if isinstance(it, list) and it and isinstance(it[0], dict):
                        items = it
                        break
                    if k == "item" and isinstance(it, dict) and it:
                        items = [it]   # 한 건뿐이면 목록이 아니라 한 덩어리로 오기도 함
                        break
    return items, total, code, msg


def text_of(v):
    if v is None:
        return ""
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)


def mov_of(vals):
    """한 항목에서 영상 번호(날짜/묶음/MOV…)를 찾음. 영상 칸을 먼저 보고, 없으면 그림 칸."""
    fallback = None
    for v in vals.values():
        if "multimedia_files" not in v:
            continue
        for part in re.split(r"[,\s|;]+", v):
            m = MOV_RE.search(part)
            if not m:
                continue
            if VIDEO_RE.search(part):
                return m.group(1), "v"
            fallback = fallback or m.group(1)
    return (fallback, "i") if fallback else (None, "")


def site_movs():
    try:
        with open(os.path.join(ROOT, "index.html"), encoding="utf-8") as f:
            return set(m.split("/")[-1] for m in MOV_RE.findall(f.read()))
    except OSError:
        return set()


def probe():
    """인증키 없이: API에 닿는지만 확인 (자료는 받지 못함)"""
    lines = ["수어 사전 API 닿는지 확인 · " + dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")]
    for name, accept in (("json", "application/json"), ("기본", "*/*")):
        try:
            st, ct, body = get({"numOfRows": 1, "pageNo": 1, "keyword": ""}, accept)
            lines.append(f"[{name}] 상태 {st} · {ct} · {' '.join(body.split())[:300]}")
        except urllib.error.HTTPError as e:
            b = ""
            try:
                b = " ".join(e.read(600).decode("utf-8", "replace").split())[:300]
            except Exception:
                pass
            lines.append(f"[{name}] HTTP {e.code} {e.reason} · {b}")
        except Exception as e:  # 닿지 않음(막힘·시간 초과 등)
            lines.append(f"[{name}] 실패 {type(e).__name__}: {str(e)[:200]}")
        time.sleep(1)
    print("\n".join(lines))


def collect():
    raw, total, keys = [], None, {}
    for page in range(1, MAX_PAGES + 1):
        last = None
        for attempt in range(3):
            try:
                st, ct, body = get({"serviceKey": urllib.parse.unquote(KEY), "numOfRows": ROWS,
                                    "pageNo": page})
                items, tot, code, msg = parse(body)
                last = None
                break
            except urllib.error.HTTPError as e:
                try:
                    detail = e.read(400).decode("utf-8", "replace")
                except Exception:
                    detail = ""
                last = safe(f"HTTPError {e.code}: {e.reason} · 응답: {detail}")[:400]
                time.sleep(3 * (attempt + 1))
            except Exception as e:
                last = safe(f"{type(e).__name__}: {e}")[:200]
                time.sleep(3 * (attempt + 1))
        if last:
            sys.exit(f"❌ {page}쪽을 받지 못함 — {last}")
        if code and code.strip("0") != "":
            sys.exit(safe(f"❌ API가 거절함 — 코드 {code} · {msg}"))
        if tot is not None:
            total = tot
        if page == 1:
            print(f"1쪽: 상태 {st} · {ct} · 전체 {total} · 이번 쪽 {len(items)}건")
            if items:
                print("칸 이름:", ", ".join(items[0].keys()))
                for it in items[:3]:
                    print("  예:", safe(json.dumps({k: text_of(v)[:90] for k, v in it.items() if v}, ensure_ascii=False)))
        if not items:
            break
        raw.extend(items)
        if total is not None and len(raw) >= total:
            break
        time.sleep(0.3)
    print(f"받은 줄: {len(raw)} / 전체 {total}")

    rows = [{k: text_of(v).strip() for k, v in it.items()} for it in raw]
    for r in rows:
        for k, v in r.items():
            if v:
                keys[k] = keys.get(k, 0) + 1
    # 분류가 든 칸 찾기: 값이 국립국어원 분류 이름인 줄이 가장 많은 칸
    cat_key, best = None, 0
    for k in keys:
        if k in NOT_CAT_KEYS:
            continue
        n = sum(1 for r in rows if r.get(k, "") in CATSET)
        if n > best:
            cat_key, best = k, n
    if rows and best < len(rows) * 0.5:
        cat_key = None
    print(f"분류 칸: {cat_key} ({best}줄)")

    seen, words, src_n, no_mov, no_title = {}, [], {"v": 0, "i": 0}, 0, 0
    for r in rows:
        title = " ".join((r.get("title") or "").split())
        if not title:
            no_title += 1
            continue
        mov, how = mov_of(r)
        if not mov:
            no_mov += 1
            continue
        if mov in seen:
            continue
        src_n[how] += 1
        cat = r.get(cat_key, "") if cat_key else ""
        m = ORIGIN_RE.search(r.get("url", ""))
        seen[mov] = 1
        words.append([title, CATS.index(cat) if cat in CATSET else -1, mov, int(m.group(1)) if m else 0])
    words.sort(key=lambda w: (w[0], w[2]))
    print(f"낱말 {len(words)}개 (영상 칸에서 {src_n['v']} · 그림 칸에서 {src_n['i']}) · 영상 없음 {no_mov} · 이름 없음 {no_title}")
    by = {}
    for w in words:
        by[w[1]] = by.get(w[1], 0) + 1
    print("분류별:", ", ".join(f"{CATS[c] if c >= 0 else '분류 없음'} {n}" for c, n in sorted(by.items())))

    have = site_movs()
    got = set(w[2].split("/")[-1] for w in words)
    overlap = len(have & got) / len(have) if have else 0
    print(f"사이트에 이미 있는 영상 {len(have)}개 중 {len(have & got)}개가 받아 온 목록에 있음 ({overlap:.0%})")
    if len(words) < MIN_WORDS:
        sys.exit(f"❌ 낱말이 {len(words)}개뿐 — 덜 받은 것 같아 저장하지 않음")
    if have and overlap < MIN_OVERLAP:
        sys.exit(f"❌ 겹치는 영상이 {overlap:.0%}뿐 — 자료를 잘못 읽은 것 같아 저장하지 않음")

    data = {"v": 1, "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "src": SRC, "n": len(words), "c": CATS, "w": words}
    new = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    try:   # 낱말이 그대로면 날짜만 바꾸려고 다시 올리지 않음
        with open(OUT, encoding="utf-8") as f:
            old = json.load(f)
        if old.get("w") == words and old.get("c") == CATS:
            print("바뀐 낱말 없음 — 그대로 둠")
            return
    except (OSError, ValueError):
        pass
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(new)
    print(f"✅ signs.json 저장 — {len(words)}개 · {len(new.encode()) // 1024}KB")


if __name__ == "__main__":
    if "--probe" in sys.argv:
        probe()
    elif KEY:
        collect()
    else:
        print("인증키(SIGN_KEY)가 아직 없어요 — 아무것도 바꾸지 않고 끝냅니다.")
