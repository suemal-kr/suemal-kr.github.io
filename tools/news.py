#!/usr/bin/env python3
"""장애 관련 뉴스 모으기 (GitHub Actions에서 15분마다 실행)

언론사가 구독하라고 스스로 공개한 RSS에서만 장애 관련 기사를 골라
news.json 에 '제목, 언론사, 날짜, 링크, 주제'만 저장합니다.
기사 본문, 요약, 사진은 저장하지 않습니다 (저작권은 각 언론사에 있음).

구글 뉴스는 쓰지 않습니다. 구글 뉴스 약관은 결과를 혼자 보는 것만 허락하고, 다시 꾸며 보여 주는 것을 막습니다
(https://www.google.com/intl/en_us/terms_google_news.html). 2026-12-23 에 뺐습니다. 다시 넣지 마세요.
기사 페이지를 열어 읽는 일도 하지 않습니다. RSS에 적힌 것만 씁니다.
"""
import html, json, re, sys, os, datetime as dt
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "news.json")
UA = "Mozilla/5.0 (compatible; suemal-kr-news/1.0; +https://suemal-kr.github.io/)"

# 주요 일간지·방송사 (장애 전문 매체는 넣지 않음). 정책브리핑은 GitHub 서버의 접속을 받아 주지 않아 뺌 (2026-12-23).
# 주소가 바뀌거나 닫힌 곳은 그 곳만 건너뛰고(status 'x'), 나머지는 그대로 모음
SOURCES = [
    # (이름, 허용 주소, RSS 후보들, 장애 전문 매체 여부)
    ("조선일보", ("chosun.com",), [
        "https://www.chosun.com/arc/outboundfeeds/rss/category/national/?outputType=xml",
        "https://www.chosun.com/arc/outboundfeeds/rss/category/culture-life/?outputType=xml",
        "https://www.chosun.com/arc/outboundfeeds/rss/category/sports/?outputType=xml",
        "https://www.chosun.com/arc/outboundfeeds/rss/?outputType=xml"], False),
    ("동아일보", ("donga.com",), [
        "https://rss.donga.com/national.xml", "https://rss.donga.com/health.xml",
        "https://rss.donga.com/culture.xml", "https://rss.donga.com/sports.xml",
        "https://rss.donga.com/lifeinfo.xml", "https://rss.donga.com/inmul.xml",
        "https://rss.donga.com/total.xml"], False),
    ("한겨레", ("hani.co.kr",), [
        "https://www.hani.co.kr/rss/society/", "https://www.hani.co.kr/rss/culture/",
        "https://www.hani.co.kr/rss/sports/", "https://www.hani.co.kr/rss/"], False),
    ("경향신문", ("khan.co.kr",), [
        "https://www.khan.co.kr/rss/rssdata/society_news.xml",
        "https://www.khan.co.kr/rss/rssdata/people_news.xml",
        "https://www.khan.co.kr/rss/rssdata/local_news.xml",
        "https://www.khan.co.kr/rss/rssdata/culture_news.xml",
        "https://www.khan.co.kr/rss/rssdata/total_news.xml"], False),
    ("한국경제", ("hankyung.com",), [
        "https://www.hankyung.com/feed/society", "https://www.hankyung.com/feed/life",
        "https://www.hankyung.com/feed/all-news"], False),
    ("매일경제", ("mk.co.kr",), [
        "https://www.mk.co.kr/rss/50400012/", "https://www.mk.co.kr/rss/40300001/",
        "https://www.mk.co.kr/rss/30000001/"], False),
    ("SBS", ("sbs.co.kr",), [
        "https://news.sbs.co.kr/news/SectionRssFeed.do?sectionId=03&plink=RSSREADER",
        "https://news.sbs.co.kr/news/SectionRssFeed.do?sectionId=07&plink=RSSREADER",
        "https://news.sbs.co.kr/news/SectionRssFeed.do?sectionId=08&plink=RSSREADER",
        "https://news.sbs.co.kr/news/newsflashRssFeed.do?plink=RSSREADER"], False),
    ("국민일보", ("kmib.co.kr",), [
        "https://www.kmib.co.kr/rss/data/kmibSocRss.xml",
        "https://www.kmib.co.kr/rss/data/kmibRssAll.xml"], False),
    ("서울신문", ("seoul.co.kr",), [
        "https://www.seoul.co.kr/xml/rss/rss_society.xml"], False),
    ("세계일보", ("segye.com",), [
        "https://www.segye.com/Articles/RSSList/segye_society.xml",
        "https://www.segye.com/Articles/RSSList/segye_recent.xml"], False),
    ("JTBC", ("jtbc.co.kr",), [
        "https://news-ex.jtbc.co.kr/v1/get/rss/section/society",
        "https://news-ex.jtbc.co.kr/v1/get/rss/newsflesh"], False),
    ("MBN", ("mbn.co.kr",), [
        "https://www.mbn.co.kr/rss/society/", "https://www.mbn.co.kr/rss/"], False),
    ("CBS 노컷뉴스", ("nocutnews.co.kr",), [
        "https://rss.nocutnews.co.kr/category/society.xml"], False),
]

# 장애 관련으로 볼 낱말 ('장애' 하나만으로는 '서버 장애' 같은 기사가 섞여서 쓰지 않음)
INCLUDE = re.compile(
    r"장애인|장애아|장애 ?아동|장애 ?학생|장애 ?청소년|장애 ?노인|장애계|장애 ?등급|장애 ?정도|장애 ?예술|"
    r"중증 ?장애|경증 ?장애|발달 ?장애|청각 ?장애|시각 ?장애|지체 ?장애|지적 ?장애|정신 ?장애|뇌병변|자폐|"
    r"(?<![우다고장선교])수어|수화 ?통역|농인|농아|난청|인공와우|휠체어|이동권|저상버스|특별교통수단|(?<![채만득])점자|안내견|"
    r"특수 ?교육|특수 ?학교|통합 ?교육|탈시설|활동 ?지원|(?:장애|재활|이동|청각|시각|복지)[^.]{0,12}보조 ?기기|보조 ?기기 ?(?:지원|센터|교부|대여)|배리어 ?프리|무장애|장애차별|"
    r"장애인차별금지|패럴림픽|장애 ?당사자")
# "｜퍼가기"로 끝나는 제목은 동아일보 공유(퍼가기) 화면이라 옛 기사가 오늘 날짜로 다시 잡힘 → 뺌
EXCLUDE = re.compile(r"[｜|]\s*퍼가기$|귀농인|귀농|무연고자 장례|화면해설방송 (주간 )?편성|화면해설방송 이용 안내|[채만득]점자|원전 기자재")

# 주제: (번호, 낱말)  — 화면에서 번호마다 그림을 붙임. 위에서부터 먼저 맞는 것
TOPICS = [
    ("sport", r"패럴림픽|장애인 ?체육|장애인 ?스포츠|선수|체육회|탁구|반다비|체전|AG|아시안게임|아시아경기|메달|金|우승|연패|월드컵|신기록|펜싱|사격|수영|육상|골프|배드민턴|스키|태권도|축구|사이클|보치아|기능경기|기능올림픽"),
    ("right", r"차별|인권|권리|학대|소송|판결|법원|시위|혐오|참정권|투표|폭력|폭행|성폭행|추행|징역|재판|수갑|체포|사망|숨져|숨진|숨졌|질식|횡령|협박|집유|집행유예|위조|조작"),
    ("sign", r"수어|수화|농인|농아|청각 ?장애|난청|인공와우|보청기|데플림픽"),
    ("see", r"시각 ?장애|점자|안내견|저시력|화면해설"),
    ("mental", r"정신 ?장애|정신 ?질환|조현|우울|정신병원|정신 ?건강|당사자 ?연구"),
    ("dev", r"발달 ?장애|자폐|지적 ?장애|느린 ?학습|최중증"),
    ("body", r"지체 ?장애|뇌병변|척수|뇌성마비|절단|근육장애|장루"),
    ("move", r"무장애|이동권|휠체어|저상버스|특별교통수단|장애인 ?콜택시|엘리베이터|승강기|지하철|교통약자|고속도로"),
    ("house", r"탈시설|거주 ?시설|장애인 ?시설|주거|자립|그룹홈"),
    ("tech", r"AI|인공지능|앱|디지털|접근성|키오스크|로봇|배리어 ?프리|기술|웹툰|게임"),
    ("culture", r"관광|박물관|미술관|미디어|코미디|책마을|\[책|예술|공연|전시|영화|연극|작가|음악|합창|연주|문화|도서관|극장|공모전|개인전"),
    ("family", r"여성|아동|어린이|아이|청소년|부모|엄마|자녀|가족|영유아"),
    ("elder", r"노인|고령|65세"),
    ("job", r"고용|일자리|취업|근로|임금|채용|직업|노동|공공일자리|표준사업장|생산품"),
    ("edu", r"특수 ?교육|특수 ?학교|통합 ?교육|장애 ?학생|교실|학교|교육"),
    ("policy", r"예산|법안|조례|국회|의원|정부|정책|제도|개정|발의|시행|복지부|위원회|공단|개발원"),
    ("care", r"세금|증여|지원금|복지|활동 ?지원|돌봄|연금|수당|의료|재활|병원|건강|주치의"),
]
TOPIC_RE = [(k, re.compile(p)) for k, p in TOPICS]

MAX_DAYS, MAX_ITEMS = 365, 2000
LITE_MIN, LITE_DAYS = 300, 14  # news-lite.json: 처음 화면용 (최근 14일, 적어도 300개)


def clean(t):
    t = html.unescape(re.sub(r"<[^>]+>", " ", t or ""))
    return re.sub(r"\s+", " ", t).strip()


LINK_HOSTS = tuple(sorted({h for src in SOURCES for h in src[1]}))


def ok_link(u):
    """받아도 되는 기사 주소인지 봄: https 이고, 위에 적어 둔 언론사 주소이며,
    빈칸·조종 글자·역빗금이 없고 지나치게 길지 않아야 함.
    올리기 전 검사(tools/check_news.py)도 이 함수를 그대로 써서, 모으는 쪽과 검사하는 쪽의 기준이 늘 같음"""
    if not isinstance(u, str) or len(u) > 1200 or re.search(r"[\s\x00-\x1f\x7f\\]", u):
        return False
    try:
        p = urlparse(u)
    except ValueError:
        return False
    host = p.netloc.lower()
    if p.scheme != "https" or not re.fullmatch(r"[a-z0-9.-]{1,253}", host):
        return False  # '이름@주소' 꼴, 포트가 붙은 꼴, 주소 이름에 다른 글자가 든 꼴은 받지 않음 (눈속임 주소 막기)
    return any(host == h or host.endswith("." + h) for h in LINK_HOSTS)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(3_000_000)


def parse(raw):
    root = ET.fromstring(raw)
    for it in root.iter():
        if it.tag.split("}")[-1] not in ("item", "entry"):
            continue
        f = {}
        for c in it:
            k = c.tag.split("}")[-1]
            if k == "link" and c.get("href"):
                f["link"] = c.get("href")
            elif k == "source" and c.get("url"):
                f["source_url"] = c.get("url")
            elif c.text:
                f.setdefault(k, c.text)
        yield f


def when(f):
    for k in ("pubDate", "date", "published", "updated"):
        v = f.get(k)
        if not v:
            continue
        try:
            d = parsedate_to_datetime(v)
        except Exception:
            try:
                d = dt.datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
            except Exception:
                continue
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone(dt.timedelta(hours=9)))
        return d.astimezone(dt.timezone.utc)
    return None


def topic(text, title=None):
    """주제 고르기: 첫 번째로 맞는 주제 대신, 맞는 낱말이 가장 많은 주제를 고름
    (제목에서 맞으면 2점, 요약에서 맞으면 1점. 같으면 목록에서 위에 있는 주제)"""
    title = text if title is None else title
    rest = text[len(title):] if text.startswith(title) else text
    best, bs = "etc", 0
    for k, r in TOPIC_RE:
        sc = 2 * len({m.group(0) for m in r.finditer(title)}) + len({m.group(0) for m in r.finditer(rest)})
        if sc > bs:
            best, bs = k, sc
    return best

SAME = 0.88  # 이 값보다 비슷하고
OVER = 0.34  # 겹치는 글자 조각도 이만큼 있어야 같은 소식으로 묶음
STOP = re.compile(r"비?장애인?|장애아|중증|\[[^\]]*\]|｜퍼가기|[^\w\s]")


def bigrams(t):
    t = re.sub(r"\s+", "", STOP.sub(" ", t))
    return {t[i:i + 2] for i in range(len(t) - 1)}


SAME_BI = 0.6  # AI 없이도 제목 글자 조각이 이만큼 겹치면 같은 소식


def group_simple(items):
    B = [bigrams(i["t"]) for i in items]
    ts = [dt.datetime.strptime(i["d"], "%Y-%m-%dT%H:%M:%SZ") for i in items]
    used, out = [False] * len(items), []
    for a in range(len(items)):
        if used[a]:
            continue
        used[a] = True
        rep = {k: v for k, v in items[a].items() if k not in ("x", "ai")}
        grp = []
        for b in range(a + 1, len(items)):
            if used[b] or abs((ts[a] - ts[b]).total_seconds()) > 2 * 86400:
                continue
            if len(B[a] & B[b]) / (len(B[a] | B[b]) or 1) >= SAME_BI:
                used[b] = True
                grp.append({k: items[b][k] for k in ("t", "u", "s", "d", "dd", "v") if k in items[b]})
        if grp:
            rep["x"] = grp[:8]
        out.append(rep)
    return out


def ai_enrich(items):
    """AI(다국어 문장 임베딩)와 겹치는 낱말로 같은 소식을 묶기.
    AI를 못 쓰면 그대로 돌려줌 (뉴스 모으기는 멈추지 않음)."""
    try:
        import numpy as np
        from fastembed import TextEmbedding
    except Exception as e:
        print(f"AI 건너뜀 (설치 안 됨): {type(e).__name__}")
        return group_simple(items)
    try:
        model = None
        for name in ("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", "intfloat/multilingual-e5-small"):
            try:
                model = TextEmbedding(model_name=name, cache_dir=os.environ.get("FASTEMBED_CACHE"))
                print(f"AI 모델: {name}")
                break
            except Exception as e:
                print(f"AI 모델 실패 {name}: {type(e).__name__}")
        if model is None or len(items) < 2:
            return items
        V = np.array(list(model.embed([re.sub(r"\s+", " ", STOP.sub(" ", i["t"])).strip() or i["t"] for i in items])), dtype=np.float32)
        B = [bigrams(i["t"]) for i in items]
        V /= np.linalg.norm(V, axis=1, keepdims=True) + 1e-9
        S = V @ V.T
        n = len(items)
        iu = np.triu_indices(n, 1)
        sv = S[iu]
        print("AI 비슷함 분포:", {t: int((sv >= t).sum()) for t in (0.8, 0.85, 0.9, 0.95)})
        ts = [dt.datetime.strptime(i["d"], "%Y-%m-%dT%H:%M:%SZ") for i in items]
        used, out = [False] * n, []
        for a in range(n):  # 최신 기사부터 대표로
            if used[a]:
                continue
            used[a] = True
            rep = {k: v for k, v in items[a].items() if k not in ("x", "ai")}
            grp = []
            for b in range(a + 1, n):
                if used[b] or abs((ts[a] - ts[b]).total_seconds()) > 2 * 86400:
                    continue
                jac = len(B[a] & B[b]) / (len(B[a] | B[b]) or 1)
                # AI가 아주 비슷하다고 보고 글자도 꽤 겹치거나, 글자가 아주 많이 겹치면 같은 소식
                if not ((S[a, b] >= SAME and jac >= OVER) or (S[a, b] >= 0.8 and jac >= SAME_BI)):
                    continue
                used[b] = True
                if rep["c"] == "etc" and items[b]["c"] != "etc":
                    rep["c"] = items[b]["c"]
                grp.append({k: items[b][k] for k in ("t", "u", "s", "d", "dd", "v") if k in items[b]})
            if grp:
                rep["x"] = grp[:8]
            rep["_i"] = a
            out.append(rep)
        moved = 0  # AI 주제 분류는 정확도가 낮아 끔 (장애 기사 제목이 서로 너무 비슷함). 주제는 키워드로 나눔
        for r in out:
            r.pop("_i", None)
        print(f"AI: 같은 소식 묶음 {sum(1 for r in out if r.get('x'))}개 (기사 {n}→{len(out)}), 기타→주제 {moved}개")
        return out
    except Exception as e:
        print(f"AI 실패, 글자 조각으로만 묶음: {type(e).__name__}: {e}")
        return group_simple(items)


def main():
    now = dt.datetime.now(dt.timezone.utc)
    try:
        old = json.load(open(OUT, encoding="utf-8"))
    except Exception:
        old = {"items": []}
    names = {src[0] for src in SOURCES}
    items = {}
    for i in old.get("items", []):  # 지난번에 묶었던 기사도 다시 풀어서 새로 묶음
        if not isinstance(i, dict):
            continue
        for m in [i] + [x for x in (i.get("x") or []) if isinstance(x, dict)]:
            if m.get("u") and ok_link(m["u"]) and m.get("s") in names and m.get("t") and m.get("d") and not EXCLUDE.search(m["t"]):
                items.setdefault(m["u"], {k: m[k] for k in ("t", "u", "s", "d", "dd", "v", "vt") if k in m})
    for i in items.values():  # 주제 목록이 바뀌어도 예전 기사를 새 주제로 다시 나눔
        i["c"] = topic(i.get("t", ""))
    status = {}
    for name, hosts, urls, special in SOURCES:
        got, ok = 0, False
        for url in urls:
            try:
                entries = list(parse(fetch(url)))
            except Exception as e:
                print(f"[{name}] {url} 실패: {type(e).__name__} {getattr(e, 'code', '')}", file=sys.stderr)
                continue
            ok = True
            for f in entries:
                title = clean(f.get("title"))[:200]
                link = (f.get("link") or f.get("guid") or "").strip()
                desc = clean(f.get("description") or f.get("summary") or "")[:600]
                p = urlparse(link)
                if p.scheme != "https" and p.scheme != "http":
                    continue
                host = (p.hostname or "").lower()
                if not any(host == h or host.endswith("." + h) for h in hosts):
                    continue
                q = "&".join(x for x in p.query.split("&") if x and not x.startswith("utm_"))
                link = "https://" + host + (p.path or "/") + (("?" + q) if q else "")
                if not ok_link(link):
                    continue
                text = title + " " + desc
                # 제목에 장애 낱말이 있거나, 요약에 서로 다른 장애 낱말이 2개 이상일 때만 (곁가지 기사 빼기)
                if not title or EXCLUDE.search(title):
                    continue
                if not special and not INCLUDE.search(title) and len({m.group(0).replace(" ", "") for m in INCLUDE.finditer(desc)}) < 2:
                    continue
                d = when(f) or now
                if d > now:
                    d = now
                if link not in items:
                    got += 1
                items[link] = {"t": title, "u": link, "s": name, "d": d.strftime("%Y-%m-%dT%H:%M:%SZ"), "c": topic(text, title)}
        status[name] = "o" if ok else "x"
        print(f"[{name}] {'새 기사 ' + str(got) + '개' if ok else 'RSS를 읽지 못함'}")

    cut = (now - dt.timedelta(days=MAX_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    keep = sorted((i for i in items.values() if i["d"] >= cut), key=lambda i: i["d"], reverse=True)
    # 같은 제목은 하나만 (여러 언론사가 같은 통신 기사를 실을 때)
    seen, out = set(), []
    for i in keep:
        k = re.sub(r"\W", "", i["t"])
        if k in seen:
            continue
        seen.add(k)
        out.append(i)
    out = ai_enrich(out)[:MAX_ITEMS]
    if out == old.get("items") and status == old.get("src"):
        print("바뀐 것 없음")
        return
    # 기사 목록이 그대로면 파일을 건드리지 않음 (쓸데없는 올리기를 막음)
    if old.get("items") == out and old.get("src") == status:
        print(f"news.json: 바뀐 것 없음 ({len(out)}개)")
        return
    data = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "src": status, "items": out}
    with open(OUT, "w", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, separators=(",", ":"))
    write_lite(data)
    print(f"news.json: {len(out)}개")


def write_lite(data):
    """신문 탭을 처음 열 때 받는 가벼운 파일. 전체는 찾기·더 보기 때만 받음"""
    items = data["items"]
    cut = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=LITE_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    k = max(LITE_MIN, sum(1 for i in items if i["d"] >= cut))
    lite = {"at": data["at"], "src": data["src"], "lite": 1, "n": len(items), "items": items[:k]}
    with open(os.path.join(os.path.dirname(OUT), "news-lite.json"), "w", encoding="utf-8") as fp:
        json.dump(lite, fp, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
