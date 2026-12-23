#!/usr/bin/env python3
"""뉴스 파일 검사 — 올리기 직전에 한 번 더 확인합니다.

뉴스를 모으는 작업은 바깥에서 받은 프로그램(AI 라이브러리)을 쓰기 때문에,
저장소에 쓸 수 있는 권한이 없는 곳에서 따로 돕니다. 그 작업이 만든 파일을
그대로 믿지 않고, 여기서 '정해진 모양의 뉴스 목록'인지 본 뒤에만 올립니다.

  python3 tools/check_news.py <파일이 있는 폴더>

모양이 다르면 까닭을 적고 1로 끝납니다(= 올리지 않음). 파이썬 기본 기능만 씁니다.
기사 주소는 정해 둔 언론사의 https 주소만 통과합니다.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from news import ok_link  # 기사 주소 기준은 모으는 쪽(tools/news.py)과 같은 함수를 씀  # noqa: E402

MAX_ITEMS, MIN_ITEMS = 2000, 8
MAX_BYTES = {"news.json": 6_000_000, "news-lite.json": 3_000_000}
DATE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
TOPIC = re.compile(r"[a-z]{1,12}")
CTRL = re.compile(r"[\x00-\x1f\x7f\u2028\u2029]")
ITEM_KEYS = {"t", "u", "s", "d", "c", "vt", "v", "dd", "x"}
SUB_KEYS = {"t", "u", "s", "d", "dd", "v", "vt"}


class Bad(Exception):
    pass


def need(ok, why):
    if not ok:
        raise Bad(why)


def text(v, lo, hi, name):
    need(isinstance(v, str) and lo <= len(v) <= hi, "%s: 글자 수가 이상해요" % name)
    need(not CTRL.search(v), "%s: 보이지 않는 조종 글자가 있어요" % name)


def small_int(v, name):
    need(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 99, "%s: 숫자가 이상해요" % name)


def item(i, keys, where):
    need(isinstance(i, dict), "%s: 기사 모양이 아니에요" % where)
    need(set(i) <= keys, "%s: 모르는 칸이 있어요 %s" % (where, sorted(set(i) - keys)[:3]))
    text(i.get("t"), 1, 300, where + " 제목")
    text(i.get("s"), 1, 40, where + " 언론사")
    need(ok_link(i.get("u")), "%s: 정해 둔 언론사의 https 주소가 아니에요" % where)
    need(isinstance(i.get("d"), str) and DATE.fullmatch(i["d"]), "%s: 날짜 모양이 달라요" % where)
    for k in ("vt", "v", "dd"):
        if k in i:
            small_int(i[k], "%s %s" % (where, k))


def check(path, lite):
    name = os.path.basename(path)
    need(os.path.isfile(path) and not os.path.islink(path), "%s: 파일이 없어요" % name)
    size = os.path.getsize(path)
    need(0 < size <= MAX_BYTES[name], "%s: 크기가 이상해요 (%d바이트)" % (name, size))
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    need(isinstance(d, dict), name + ": 맨 바깥 모양이 달라요")
    allowed = {"at", "src", "items"} | ({"lite", "n"} if lite else set())
    need(set(d) <= allowed and {"at", "src", "items"} <= set(d), name + ": 맨 바깥 칸이 달라요")
    need(isinstance(d["at"], str) and DATE.fullmatch(d["at"]), name + ": 만든 때 모양이 달라요")
    src = d["src"]
    need(isinstance(src, dict) and len(src) <= 120, name + ": 언론사 목록이 이상해요")
    for k, v in src.items():
        text(k, 1, 40, name + " 언론사 이름")
        need(v in ("o", "x"), name + ": 언론사 상태 값이 달라요")
    items = d["items"]
    need(isinstance(items, list) and MIN_ITEMS <= len(items) <= MAX_ITEMS, "%s: 기사 수가 이상해요 (%s개)" % (name, len(items) if isinstance(items, list) else "?"))
    for n, i in enumerate(items):
        where = "%s %d번째" % (name, n + 1)
        item(i, ITEM_KEYS, where)
        need(isinstance(i.get("c"), str) and TOPIC.fullmatch(i["c"]), where + ": 주제 값이 달라요")
        if "x" in i:
            need(isinstance(i["x"], list) and len(i["x"]) <= 8, where + ": 묶인 기사 수가 이상해요")
            for x in i["x"]:
                item(x, SUB_KEYS, where + " 묶인 기사")
    if lite:
        need(d.get("lite") == 1, name + ": 가벼운 파일 표시가 없어요")
        need(isinstance(d.get("n"), int) and not isinstance(d["n"], bool) and len(items) <= d["n"] <= MAX_ITEMS, name + ": 전체 기사 수가 이상해요")
    return d


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else "."
    try:
        full = check(os.path.join(folder, "news.json"), False)
        lite = check(os.path.join(folder, "news-lite.json"), True)
        need(lite["n"] == len(full["items"]), "두 파일의 기사 수가 서로 달라요")
        need(lite["items"] == full["items"][:len(lite["items"])], "가벼운 파일이 전체 파일의 앞부분과 달라요")
    except Bad as e:
        print("❌ 뉴스 파일을 올리지 않아요 —", e)
        return 1
    except (OSError, ValueError, UnicodeError, RecursionError) as e:
        print("❌ 뉴스 파일을 읽지 못해 올리지 않아요 —", type(e).__name__)
        return 1
    print("✅ 뉴스 파일 검사 통과: 전체 %d개 · 가벼운 파일 %d개" % (len(full["items"]), len(lite["items"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
