import sys
import markdown

md_text = "# Hello {: data-toc-label }"

try:
    html_output = markdown.markdown(md_text, extensions=["toc", "attr_list"])
    bug_present = False
except TypeError as e:
    # Catch the expected TypeError caused by 'unescape' with NoneType
    if "expected string or bytes-like object" in str(e) and "NoneType" in str(e):
        bug_present = True
    else:
        raise

if bug_present:
    print("BUG: TypeError due to unescape on NoneType")
    sys.exit(1)
else:
    # Check if the output is as expected after the fix
    if html_output.strip() == '<h1 id="hello">Hello</h1>':
        print("FIXED: HTML output rendered without exception")
        sys.exit(0)
    else:
        print(f"Unexpected output, please verify manually: {html_output}")
        sys.exit(1)
