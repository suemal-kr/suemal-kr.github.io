#!/usr/bin/env python3
"""장애 관련 뉴스 모으기 (GitHub Actions에서 3시간마다 실행)

각 언론사가 공개한 RSS(구독용 목록)에서 장애 관련 기사만 골라
news.json 에 '제목, 언론사, 날짜, 링크, 주제'만 저장합니다.
기사 본문, 요약, 사진은 저장하지 않습니다 (저작권은 각 언론사에 있음).
"""
import html, json, re, sys, os, datetime as dt
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "news.json")
UA = "Mozilla/5.0 (compatible; suemal-kr-news/1.0; +https://suemal-kr.github.io/)"

# 언론사: (이름, 기사 링크로 허용하는 주소 끝부분, RSS 주소 후보들)
SOURCES = [
    # (이름, 허용 주소, RSS 후보들, 장애 전문 매체 여부)
    ("조선일보", ("chosun.com",), [
        "https://www.chosun.com/arc/outboundfeeds/rss/category/national/?outputType=xml",
        "https://www.chosun.com/arc/outboundfeeds/rss/category/culture-life/?outputType=xml",
        "https://www.chosun.com/arc/outboundfeeds/rss/?outputType=xml"], False),
    ("중앙일보", ("joongang.co.kr", "joins.com"), [
        "https://rss.joins.com/joins_news_list.xml",
        "https://rss.joins.com/joins_life_list.xml"], False),
    ("동아일보", ("donga.com",), [
        "https://rss.donga.com/national.xml", "https://rss.donga.com/health.xml",
        "https://rss.donga.com/lifeinfo.xml", "https://rss.donga.com/inmul.xml",
        "https://rss.donga.com/total.xml"], False),
    ("한겨레", ("hani.co.kr",), [
        "https://www.hani.co.kr/rss/society/", "https://www.hani.co.kr/rss/"], False),
    ("경향신문", ("khan.co.kr",), [
        "https://www.khan.co.kr/rss/rssdata/society_news.xml",
        "https://www.khan.co.kr/rss/rssdata/people_news.xml",
        "https://www.khan.co.kr/rss/rssdata/total_news.xml"], False),
    ("한국경제", ("hankyung.com",), [
        "https://www.hankyung.com/feed/society", "https://www.hankyung.com/feed/all-news"], False),
    ("매일경제", ("mk.co.kr",), [
        "https://www.mk.co.kr/rss/40300001/", "https://www.mk.co.kr/rss/30000001/"], False),
    # 장애 전문 언론과 공공기관
    ("에이블뉴스", ("ablenews.co.kr",), [
        "https://www.ablenews.co.kr/rss/allArticle.xml"]
        + [f"https://www.ablenews.co.kr/rss/S1N{n}.xml" for n in range(1, 16)], True),
    ("비마이너", ("beminor.com",), ["https://www.beminor.com/rss/allArticle.xml"]
        + [f"https://www.beminor.com/rss/S1N{n}.xml" for n in range(1, 16)], True),
    ("더인디고", ("theindigo.co.kr",), ["https://www.theindigo.co.kr/rss/allArticle.xml"], True),
    ("웰페어뉴스", ("welfarenews.net",), ["https://www.welfarenews.net/rss/allArticle.xml"]
        + [f"https://www.welfarenews.net/rss/S1N{n}.xml" for n in range(1, 11)], False),
    ("서울시 복지", ("news.seoul.go.kr",), [
        "https://news.seoul.go.kr/welfare/archives/tag/%ec%9e%a5%ec%95%a0%ec%9d%b8/feed"], True),
]


# 장애 관련으로 볼 낱말 ('장애' 하나만으로는 '서버 장애' 같은 기사가 섞여서 쓰지 않음)
INCLUDE = re.compile(
    r"장애인|장애아|장애 ?아동|장애 ?학생|장애 ?청소년|장애 ?노인|장애계|장애 ?등급|장애 ?정도|장애 ?예술|"
    r"중증 ?장애|경증 ?장애|발달 ?장애|청각 ?장애|시각 ?장애|지체 ?장애|지적 ?장애|정신 ?장애|뇌병변|자폐|"
    r"수어|수화 ?통역|농인|농아|난청|인공와우|휠체어|이동권|저상버스|특별교통수단|점자|안내견|"
    r"특수 ?교육|특수 ?학교|통합 ?교육|탈시설|활동 ?지원|보조 ?기기|배리어 ?프리|무장애|장애차별|"
    r"장애인차별금지|패럴림픽|장애 ?당사자")
EXCLUDE = re.compile(r"귀농인|귀농|무연고자 장례|화면해설방송 (주간 )?편성|화면해설방송 이용 안내")

# 주제: (번호, 낱말)  — 화면에서 번호마다 그림을 붙임. 위에서부터 먼저 맞는 것
TOPICS = [
    ("sign", r"수어|수화|농인|농아|청각 ?장애|난청|인공와우|보청기"),
    ("move", r"이동권|휠체어|저상버스|특별교통수단|장애인 ?콜택시|엘리베이터|전장연|지하철"),
    ("see", r"시각 ?장애|점자|안내견|저시력"),
    ("dev", r"발달 ?장애|자폐|지적 ?장애|느린 ?학습"),
    ("job", r"고용|일자리|취업|근로|임금|채용|직업"),
    ("edu", r"특수 ?교육|특수 ?학교|통합 ?교육|장애 ?학생|교실|학교"),
    ("sport", r"패럴림픽|장애인 ?체육|장애인 ?스포츠|선수"),
    ("right", r"차별|인권|권리|탈시설|소송|판결|법원|시위"),
    ("care", r"세금|증여|지원금|복지|활동 ?지원|돌봄|연금|수당|의료|재활|병원|건강"),
]
TOPIC_RE = [(k, re.compile(p)) for k, p in TOPICS]

MAX_DAYS, MAX_ITEMS = 60, 400


def clean(t):
    t = html.unescape(re.sub(r"<[^>]+>", " ", t or ""))
    return re.sub(r"\s+", " ", t).strip()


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


def topic(text):
    for k, r in TOPIC_RE:
        if r.search(text):
            return k
    return "etc"


def main():
    now = dt.datetime.now(dt.timezone.utc)
    try:
        old = json.load(open(OUT, encoding="utf-8"))
    except Exception:
        old = {"items": []}
    items = {i["u"]: i for i in old.get("items", []) if isinstance(i, dict) and i.get("u") and not EXCLUDE.search(i.get("t", ""))}
    status = {}
    for name, hosts, urls, special in SOURCES:
        got, ok = 0, False
        for url in urls:
            try:
                entries = list(parse(fetch(url)))
            except Exception as e:
                print(f"[{name}] {url} 실패: {type(e).__name__}", file=sys.stderr)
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
                items[link] = {"t": title, "u": link, "s": name, "d": d.strftime("%Y-%m-%dT%H:%M:%SZ"), "c": topic(text)}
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
    out = out[:MAX_ITEMS]
    if out == old.get("items") and status == old.get("src"):
        print("바뀐 것 없음")
        return
    data = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "src": status, "items": out}
    with open(OUT, "w", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, separators=(",", ":"))
    print(f"news.json: {len(out)}개")


if __name__ == "__main__":
    main()
