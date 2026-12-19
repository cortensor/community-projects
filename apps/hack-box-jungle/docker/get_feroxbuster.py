"""Download feroxbuster and refuse it if it is not the file we tested."""

import hashlib
import io
import tarfile
import urllib.request

URL = "https://github.com/epi052/feroxbuster/releases/download/v2.14.0/x86_64-linux-feroxbuster.tar.gz"
SHA256 = "3ab2cefdb03af090bcf11c4b82bd85a7e8a2b4439237ac06993568eade28ee96"

data = urllib.request.urlopen(URL, timeout=120).read()
if hashlib.sha256(data).hexdigest() != SHA256:
    raise SystemExit("feroxbuster is not the file we expected")
tarfile.open(fileobj=io.BytesIO(data)).extract("feroxbuster", "/usr/local/bin", filter="data")
