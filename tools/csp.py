"""index.html의 보안 정책(CSP)을 다시 계산해서 넣는다. 코드를 고칠 때마다 올리기 전에 실행.

GitHub Pages는 서버 헤더를 못 바꿔서 <meta>로 넣는다.
페이지 안의 스크립트는 내용 지문(sha256)이 맞을 때만 실행되게 해서,
누가 글자나 링크로 몰래 스크립트를 끼워 넣어도 실행되지 않게 한다.
"""
import base64, hashlib, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(ROOT, "index.html")
s = open(P, encoding="utf-8").read()

scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", s, re.S)
hashes = ["'sha256-%s'" % base64.b64encode(hashlib.sha256(x.encode("utf-8")).digest()).decode() for x in scripts]

FB = "https://project-number-one-a6460.firebaseapp.com"
# 바깥 프로그램은 쓰는 것만, 판(버전)까지 정해서 허용
MP = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/"
QR = "https://cdn.jsdelivr.net/npm/qrcode-generator@1.4.4/"
FBJS = "https://www.gstatic.com/firebasejs/10.12.2/"
policy = "; ".join([
    "default-src 'self'",
    "script-src 'self' " + " ".join(hashes) + " " + MP + " " + QR + " " + FBJS + " https://www.google.com/recaptcha/ https://www.gstatic.com/recaptcha/ 'wasm-unsafe-eval'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob: https://sldict.korean.go.kr https://www.gstatic.com/recaptcha/",
    "media-src 'self' blob: https://sldict.korean.go.kr",
    "font-src 'self' data:",
    "connect-src 'self' " + MP + " https://storage.googleapis.com https://sldict.korean.go.kr "
    "https://firestore.googleapis.com https://identitytoolkit.googleapis.com https://securetoken.googleapis.com "
    "https://www.googleapis.com https://firebaseinstallations.googleapis.com "
    "https://content-firebaseappcheck.googleapis.com https://www.google.com/recaptcha/",
    "frame-src " + FB + " https://www.google.com/recaptcha/ https://recaptcha.google.com/recaptcha/",
    "worker-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "upgrade-insecure-requests",
])
new = re.sub(r'<meta http-equiv="Content-Security-Policy" content="[^"]*">',
             '<meta http-equiv="Content-Security-Policy" content="%s">' % policy, s, count=1)
assert new != s or policy in s, "CSP meta 자리를 못 찾음"
open(P, "w", encoding="utf-8").write(new)
print("CSP 갱신: 스크립트", len(scripts), "개 지문")
