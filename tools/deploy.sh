#!/bin/bash
# 배포: 원격(뉴스 자동 갱신) 먼저 받기 → CSP 지문 갱신 → 문법 검사 → 올리기
set -e
cd "$(dirname "$0")/.."
G="git -c user.name=suemal-kr -c user.email=suemal-kr@users.noreply.github.com"
git fetch -q origin main
python3 tools/csp.py
python3 - <<'P'
s=open('index.html').read();i=s.index('<script type="module">')+22;j=s.index('</script>',i);open('/tmp/m.mjs','w').write(s[i:j])
P
node --check /tmp/m.mjs
git add -A
$G commit -qm "${1:-업데이트}" || true
$G rebase -q origin/main
git push -q origin main:main
git push -q -f origin main:gh-pages
git ls-remote origin | head -3
