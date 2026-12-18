import inspect
import json

from openminion.base.version import OPENMINION_VERSION
from openminion.modules.storage.backends import blob_store as bs
from openminion.modules.storage.backends.blob_store import BlobStoreFS


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(passed),
        "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
        "scope": scope}), flush=True)


def src_of(obj):
    if obj is None:
        return "MISSING"
    try:
        return inspect.getsource(obj)
    except Exception as e:
        return "ERR %s" % e


def emit_src(cid, obj, label):
    s = src_of(obj).replace("\n", " / ").replace("    ", " ")
    emit(cid, "source of %s" % label, True, "%s :: %s" % (label, s), False)


emit("d0", "diagnostic: version and module provenance", True,
     "ver=%s file=%s" % (OPENMINION_VERSION, bs.__file__), False)

emit_src("d1", getattr(bs, "_is_sha256_hash", None), "_is_sha256_hash")
emit_src("d2", getattr(BlobStoreFS, "_resolve_path", None), "_resolve_path")
emit_src("d3", getattr(BlobStoreFS, "_owned_payload_paths", None), "_owned_payload_paths")
emit_src("d4", getattr(BlobStoreFS, "delete", None), "delete")
emit_src("d5", getattr(BlobStoreFS, "_meta_path", None), "_meta_path")
emit_src("d6", getattr(BlobStoreFS, "_target_path", None), "_target_path")
emit_src("d7", getattr(BlobStoreFS, "_owned_payload_groups", None), "_owned_payload_groups")
emit_src("d8", getattr(BlobStoreFS, "put_bytes", None), "put_bytes")
print("DONE")
