"""Can the model see that two tools say the same thing? Usage: join.py CONFIG MODEL [boxes]

With "boxes" it gets what the tools really said about examples/leaky-shop, from the code and from outside.
"""

import sys
import time

from check_audit.models import Finding
from check_audit.notebook import _ask_same, pile

ROWS = [
    ("Trivy", "DS-0001", 1, "':latest' tag used. Specify a tag in the 'FROM' statement for image 'python'"),
    ("Trivy", "DS-0002", 1, "Image user should not be 'root'. Specify at least 1 USER command in Dockerfile with non-root user as argument"),
    ("Trivy", "DS-0021", 2, "'apt-get' missing '-y' to avoid manual input. '-y' flag is missed: 'apt-get install curl'"),
    ("Trivy", "DS-0029", 2, "'apt-get' missing '--no-install-recommends'. '--no-install-recommends' flag is missed"),
    ("Hadolint", "DL3007", 1, "Using latest is prone to errors if the image will ever update. Pin the version explicitly to a release tag"),
    ("Hadolint", "DL3008", 2, "Pin versions in apt get install. Instead of `apt-get install <package>` use `apt-get install <package>=<version>`"),
    ("Hadolint", "DL3015", 2, "Avoid additional packages by specifying `--no-install-recommends`"),
    ("Hadolint", "DL3014", 2, "Use the `-y` switch to avoid manual input `apt-get -y install <package>`"),
    ("Hadolint", "DL3045", 3, "`COPY` to a relative destination without `WORKDIR` set."),
    ("Hadolint", "DL3025", 4, "Use arguments JSON notation for CMD and ENTRYPOINT arguments"),
]
RIGHT = {frozenset({"DS-0001", "DL3007"}), frozenset({"DS-0021", "DL3014"}), frozenset({"DS-0029", "DL3015"})}

BOXES = [
    ("Bandit", "B602", "app.py", 29, "subprocess call with shell=True identified, security issue."),
    ("Bandit", "B501", "app.py", 34, "Call to requests with verify=False disabling SSL certificate checks, security issue."),
    ("Bandit", "B113", "app.py", 34, "Call to requests without timeout"),
    ("Jungle probe", "reflected-html", "/search?q=mark", 1, "'q' is put in the page without cleaning it"),
    ("Jungle probe", "crash-total", "/total?items=mark", 1, "An odd value in 'items' crashes the page"),
    ("Jungle probe", "crash-price", "/price", 1, "This page crashes when opened plainly"),
    ("Jungle probe", "no-csp", "/", 1, "Missing protection: Content-Security-Policy. The browser gets no rule about which scripts may run."),
    ("Jungle probe", "no-nosniff", "/", 1, "Missing protection: X-Content-Type-Options. The browser may guess the type of a file and run it."),
    ("Wapiti", "xss", "/search", 1, "Reflected Cross Site Scripting (in 'q'): Reflected Cross Site Scripting vulnerability found via injection in the parameter q"),
    ("Wapiti", "command", "/ping", 1, "Command execution (in 'host'): Command execution via injection in the parameter host"),
    ("Wapiti", "error-total", "/total", 1, "Internal Server Error (in 'items'): The server responded with a 500 HTTP error code"),
    ("Wapiti", "error-price", "/price", 1, "Internal Server Error: The server responded with a 500 HTTP error code"),
    ("Wapiti", "csp", "/", 1, "Content Security Policy Configuration: CSP is not set"),
    ("Wapiti", "frames", "/", 1, "Clickjacking Protection: X-Frame-Options is not set"),
    ("Wapiti", "mime", "/", 1, "MIME Type Confusion: X-Content-Type-Options is not set"),
]
if "boxes" in sys.argv:
    RIGHT = {frozenset(p) for p in [
        ("B602", "command"), ("reflected-html", "xss"), ("crash-total", "error-total"),
        ("crash-price", "error-price"), ("no-csp", "csp"), ("no-nosniff", "mime"),
    ]}
    found = [Finding(id="", tool=t, rule=r, title=m, file=f, line=n, tool_severity="medium", goal=t) for t, r, f, n, m in BOXES]
else:
    found = [
        Finding(id="", tool=t, rule=r, title=m, file="Dockerfile", line=n, tool_severity="medium", goal=t)
        for t, r, n, m in ROWS
    ]
items = pile(found)
names = {i.number: i.finding.rule for i in items}
started = time.time()
answer = _ask_same(items, sys.argv[1])
if answer is None:
    print(f"{sys.argv[2]}: nobody answered in {round(time.time() - started)} s")
    raise SystemExit(1)
got = {frozenset(names[n] for n in group) for group, _ in answer}
print(f"{sys.argv[2]}: {len(got & RIGHT)} of {len(RIGHT)} pairs joined, {len(got - RIGHT)} wrong, {round(time.time() - started)} s")
for group in sorted(map(sorted, got)):
    print("   ", group, "" if frozenset(group) in RIGHT else "<- wrong")
for numbers, line in answer:
    print("   ", sorted(numbers), line)
