"""#484 BlobStoreFS loses content-addressability when identical content is stored under two extensions.

Accepted fix: PR #523 (second put of identical content is idempotent, 0.1.17) plus PR #800
(merged 2026-11-20): the maintainer's 0.1.20 acceptance pass found that digest lookup still accepted
any "<digest>*" file, so after delete(digest) an unrelated "<digest>backup" file made exists(digest)
True and open(digest) return the unrelated bytes. The awaiting-release label tracks #800.
Tested: (1) put_bytes(same, ext='txt') then (same, ext='json'): stat(hash) still describes the
first .txt write; (2) add an unrelated <digest>backup file in the shard, delete(hash): exists(hash)
must be False, open(hash) must raise FileNotFoundError, and the unrelated file must survive.
Source: written from the issue text and the maintainer's 0.1.20 comment.
"""
import os
import sys
import traceback

sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))
from pathlib import Path

from openminion.modules.storage.backends.blob_store import BlobStoreFS

store = BlobStoreFS(Path(os.getcwd()) / "blobs")
data = b"identical content\n"
ref_txt = store.put_bytes(data, media_type="text/plain", ext="txt")
ref_json = store.put_bytes(data, media_type="application/json", ext="json")
st = store.stat(ref_txt.hash)
obs = (f"ref_json.path_ext={Path(ref_json.path).suffix} "
       f"stat.path_ext={Path(st['path']).suffix} stat.media_type={st['media_type']}")
if Path(st["path"]) != Path(ref_txt.path) or st["media_type"] != "text/plain":
    print(f"BUG: second put changed the blob: {obs}")
    sys.exit(1)

unrelated = Path(ref_txt.path).parent / f"{ref_txt.hash}backup"
unrelated.write_bytes(b"unrelated")
store.delete(ref_txt.hash)
if not unrelated.exists():
    print("BUG: delete(digest) removed the unrelated <digest>backup file")
    sys.exit(1)
if store.exists(ref_txt.hash):
    print("BUG: after delete, exists(digest) is True via the unrelated <digest>backup file")
    sys.exit(1)
try:
    with store.open(ref_txt.hash) as fh:
        got = fh.read()
    print(f"BUG: after delete, open(digest) still returns bytes {got[:20]!r}")
    sys.exit(1)
except FileNotFoundError:
    pass
print(f"FIXED: {obs}; after delete the digest no longer resolves and <digest>backup is untouched")
sys.exit(0)
