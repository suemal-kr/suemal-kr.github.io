#!/bin/bash
# 사이트(gh-pages)의 파일 몇 개만 바꿔 올리기. 쓰는 법: site.sh <새 파일 폴더> <파일...>
# 앞 기록이 없는 커밋 하나로 올림. 그 사이 새 판이 올라왔으면 그 판을 받아 그 위에 다시 얹음(새 화면을 옛 화면으로 되돌리지 않게).
set -e
SRC=$(cd "$1" && pwd); shift
cd "$(dirname "$0")/../site"
FIRST=$(git rev-parse HEAD)
for try in 1 2 3 4 5; do
  git fetch -q --depth 1 origin gh-pages
  BASE=$(git rev-parse FETCH_HEAD)
  git reset -q --hard "$BASE"
  for f in "$@"; do
    # 그 사이 사람이 이 파일을 새로 올렸으면 건드리지 않음 (자동으로 모은 파일은 늘 새것으로)
    case "$f" in news*.json|signs.json|guard.json) ;; *) [ "$(git rev-parse "$FIRST:$f")" = "$(git rev-parse "$BASE:$f")" ] || continue;; esac
    cp "$SRC/$f" "$f"; git add -f -- "$f"
  done
  git diff --cached --quiet && { echo "바뀐 것 없음"; exit 0; }
  C=$(git -c user.name=suemal-kr -c user.email=suemal-kr@users.noreply.github.com commit-tree "$(git write-tree)" -m "자동 갱신: $*")
  git push -q --force-with-lease=gh-pages:"$BASE" origin "$C":refs/heads/gh-pages && { echo "올림: $C"; exit 0; }
  sleep $((try * 3))
done
echo "다섯 번 해도 올리지 못함"; exit 1
