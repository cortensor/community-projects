"""Python-Markdown#1712: a heading with a bare data-toc-label attribute crashes the toc extension."""
import sys

import markdown

try:
    html = markdown.markdown("# Hello {: data-toc-label }", extensions=["toc", "attr_list"])
except TypeError as exc:
    print(f"BUG: TypeError: {exc}")
    sys.exit(1)
if "Hello</h1>" not in html:
    sys.exit(f"unexpected output: {html!r}")
print(f"FIXED: {html}")
