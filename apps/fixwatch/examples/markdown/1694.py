"""Python-Markdown#1694: text after an unclosed *** is dropped from the output."""
import re
import sys

import markdown

html = markdown.markdown("***Le souffle** : x\n* **Amor Fati** : rectiligne")
text = re.sub(r"<[^>]+>|\*", "", html)
if "Le souffle" not in text or "rectiligne" not in text:
    sys.exit(f"unexpected output: {html!r}")
if "Amor Fati" not in text:
    print(f"BUG: text lost: {html!r}")
    sys.exit(1)
print(f"FIXED: {html!r}")
