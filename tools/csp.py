"""index.html의 보안 정책(CSP)을 다시 계산해서 넣는다. 코드를 고칠 때마다 올리기 전에 실행.

GitHub Pages는 서버 헤더를 못 바꿔서 <meta>로 넣는다.
페이지 안의 스크립트는 내용 지문(sha256)이 맞을 때만 실행되게 해서,
누가 글자나 링크로 몰래 스크립트를 끼워 넣어도 실행되지 않게 한다.
"""
import base64, hashlib, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "index.html")
s = open(P, encoding="utf-8").read()

# 떼어 둔 프로그램 파일(dev.js 등)을 부르는 주소 끝에 내용 지문을 붙임: 파일이 바뀌면 주소도 바뀌어 옛 판이 섞이지 않게
def _part(m):
    f = os.path.join(ROOT, m.group(1))
    return m.group(0) if not os.path.exists(f) else './%s?v=%s' % (m.group(1), hashlib.sha256(open(f, "rb").read()).hexdigest()[:8])
s0 = s
s = re.sub(r'\./([\w-]+\.js)\?v=[0-9a-f]+', _part, s)
s = re.sub(r'url\((fonts/[\w-]+\.woff2)\?v=[0-9a-f]+\)', lambda m: 'url(%s?v=%s)' % (m.group(1), hashlib.sha256(open(os.path.join(ROOT, m.group(1)), 'rb').read()).hexdigest()[:8]), s)
# 끝 태그는 </script > 처럼 빈칸이 끼거나 대문자여도 잡음 (브라우저가 그렇게 읽기 때문)
scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script[^>]*>", s, re.S | re.I)
hashes = ["'sha256-%s'" % base64.b64encode(hashlib.sha256(x.encode("utf-8")).digest()).decode() for x in scripts]

FB = "https://project-number-one-a6460.firebaseapp.com"
# 바깥 프로그램은 쓰는 것만, 판(버전)까지 정해서 허용
MP = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@1.5.0/"
QR = "https://cdn.jsdelivr.net/npm/qrcode-generator@2.0.4/"
FBJS = "https://www.gstatic.com/firebasejs/13.5.1/"
policy = "; ".join([
    "default-src 'self'",
    "script-src 'self' " + " ".join(hashes) + " " + MP + " " + QR + " " + FBJS + " https://www.google.com/recaptcha/ https://www.gstatic.com/recaptcha/ 'wasm-unsafe-eval'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob: https://sldict.korean.go.kr https://www.gstatic.com/recaptcha/",
    "media-src 'self' blob: https://sldict.korean.go.kr",
    "font-src 'self'",
    "connect-src 'self' " + MP + " https://storage.googleapis.com/mediapipe-models/ "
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
assert new != s0 or policy in s, "CSP meta 자리를 못 찾음"
open(P, "w", encoding="utf-8").write(new)
print("CSP 갱신: 스크립트", len(scripts), "개 지문")
