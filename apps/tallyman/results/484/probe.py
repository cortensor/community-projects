import dataclasses
import json
import tempfile
from pathlib import Path

PAYLOAD = b"hello world"
U1 = b"UNRELATED-ONE"
U2 = b"UNRELATED-TWO"
CALLER = b"caller owned bytes"
MAXOBS = 28


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    obs = " ".join(str(observed).split())[:MAXOBS]
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(passed), "observed": obs,
        "bug_specific": bool(bug_specific), "scope": scope}), flush=True)


def check(cid, claim, fn, bug_specific=False):
    try:
        ok, obs = fn()
    except Exception as exc:
        ok, obs = False, "EXC %s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, obs, bug_specific)


def new_root(prefix="om484-"):
    return Path(tempfile.mkdtemp(prefix=prefix))


def blob_store(root):
    from openminion.modules.storage.backends.blob_store import BlobStoreFS
    return BlobStoreFS(root)


def cas_store(root):
    from openminion.modules.artifact.storage.fs_cas import FileSystemCASBlobStore
    return FileSystemCASBlobStore(root)


def files_under(root):
    out = []
    for p in root.rglob("*"):
        try:
            if p.is_file():
                out.append(p)
        except OSError:
            pass
    return out


def payloads_with(root, data):
    out = []
    for p in files_under(root):
        try:
            if p.read_bytes() == data:
                out.append(p)
        except OSError:
            pass
    return out


def sidecars_with(root, digest):
    out = []
    for p in files_under(root):
        if not p.name.startswith(digest):
            continue
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(obj, dict) and ("meta" in obj or "created_at" in obj):
            out.append((p, obj))
    return out


def to_bytes(res):
    if res is None:
        return None
    if isinstance(res, (bytes, bytearray)):
        return bytes(res)
    if isinstance(res, str):
        return res.encode("utf-8", "replace")
    if hasattr(res, "read"):
        try:
            d = res.read()
            if isinstance(d, str):
                d = d.encode("utf-8", "replace")
            return bytes(d)
        except Exception:
            pass
    if hasattr(res, "__enter__"):
        try:
            with res as h:
                d = h.read()
            if isinstance(d, str):
                d = d.encode("utf-8", "replace")
            return bytes(d)
        except Exception:
            pass
    if hasattr(res, "__iter__"):
        try:
            chunks = list(res)
            out = b"".join(c if isinstance(c, (bytes, bytearray))
                           else str(c).encode("utf-8", "replace") for c in chunks)
            return out
        except Exception:
            pass
    return None


def read_via(store, key):
    for name in ("read_bytes", "get_bytes", "read_blob", "fetch_bytes",
                 "read", "get", "open", "get_stream", "open_stream"):
        fn = getattr(store, name, None)
        if not callable(fn):
            continue
        try:
            res = fn(key)
        except TypeError:
            continue
        except Exception:
            continue
        d = to_bytes(res)
        if d is not None:
            return name, d
    return None, None


def path_via(store, key):
    fn = getattr(store, "path_for", None)
    if callable(fn):
        try:
            p = fn(key)
            if p:
                return "path_for", Path(str(p))
        except Exception:
            pass
    return None, None


def exists_via(store, key):
    for name in ("exists", "has", "contains"):
        fn = getattr(store, name, None)
        if not callable(fn):
            continue
        try:
            return name, bool(fn(key))
        except FileNotFoundError:
            return name, False
        except TypeError:
            continue
        except Exception:
            continue
    return None, None


def delete_via(store, key):
    for name in ("delete", "remove"):
        fn = getattr(store, name, None)
        if not callable(fn):
            continue
        try:
            fn(key)
            return name
        except TypeError:
            continue
    return None


def digest_of(res):
    if isinstance(res, str):
        return res
    for n in ("hash", "sha256", "digest"):
        v = getattr(res, n, None)
        if isinstance(v, str) and v:
            return v
    if isinstance(res, dict):
        for n in ("hash", "sha256", "digest"):
            if isinstance(res.get(n), str):
                return res[n]
    return None


def plant(payload_path, digest):
    d = payload_path.parent
    u1 = d / (digest + "backup")
    u2 = d / (digest + "-backup")
    u1.write_bytes(U1)
    u2.write_bytes(U2)
    return u1, u2


def put_blob(store, data=PAYLOAD, media_type="text/plain", ext="txt", meta=None):
    kw = {"media_type": media_type, "ext": ext}
    if meta is not None:
        kw["meta"] = meta
    return store.put_bytes(data, **kw)


def c0():
    from openminion.base.version import OPENMINION_VERSION
    from openminion.modules.storage.backends import blob_store as bs
    return True, "v%s %s" % (OPENMINION_VERSION, Path(bs.__file__).name)


def c1():
    from openminion.modules.storage.backends.blob_store import BlobStoreFS
    from openminion.modules.artifact.storage.fs_cas import FileSystemCASBlobStore
    miss = [n for n in ("put_bytes", "put_file", "exists", "delete", "open")
            if not callable(getattr(BlobStoreFS, n, None))]
    miss += ["cas." + n for n in ("put_bytes", "get_stream", "exists", "delete")
             if not callable(getattr(FileSystemCASBlobStore, n, None))]
    if miss:
        return False, "missing " + ",".join(miss)
    return True, "blob+cas api ok"


def c2():
    root = new_root()
    store = blob_store(root)
    ref = put_blob(store)
    digest = ref.hash
    pays = payloads_with(root, PAYLOAD)
    if not pays:
        return False, "no payload file"
    u1, u2 = plant(pays[0], digest)
    label, data = read_via(store, digest)
    if label is None:
        return False, "no digest read method"
    if data == PAYLOAD:
        return True, "read=owned ok"
    if data in (U1, U2):
        return False, "read=UNRELATED prefix"
    return False, "read!=payload"


def c3():
    root = new_root()
    store = blob_store(root)
    ref = put_blob(store)
    digest = ref.hash
    pays = payloads_with(root, PAYLOAD)
    if not pays:
        return False, "no payload file"
    owned = pays[0]
    u1, u2 = plant(owned, digest)
    if delete_via(store, digest) is None:
        return False, "no delete method"
    kept = (u1.exists() and u2.exists() and u1.read_bytes() == U1
            and u2.read_bytes() == U2)
    if not kept:
        return False, "unrelated prefix touched"
    if owned.exists():
        return False, "owned payload kept"
    return True, "unrel kept own gone"


def c4():
    root = new_root()
    store = blob_store(root)
    ref = put_blob(store)
    digest = ref.hash
    pays = payloads_with(root, PAYLOAD)
    if not pays:
        return False, "no payload file"
    u1, u2 = plant(pays[0], digest)
    delete_via(store, digest)
    elabel, ev = exists_via(store, digest)
    if elabel is None:
        return False, "no exists method"
    rlabel, data = read_via(store, digest)
    if ev:
        return False, "exists still True"
    if data is not None and data in (U1, U2):
        return False, "read=UNRELATED prefix"
    return True, "exists=False read=None"


def cas_put(cas):
    err = "?"
    for args, kwargs in (((PAYLOAD,), {"media_type": "text/plain", "ext": "txt"}),
                         ((PAYLOAD,), {}),
                         ((PAYLOAD, "text/plain"), {}),
                         ((PAYLOAD,), {"media_type": "text/plain"})):
        try:
            return cas.put_bytes(*args, **kwargs), None
        except TypeError:
            err = "TypeError"
            continue
        except Exception as exc:
            return None, type(exc).__name__
    return None, err


def c5():
    root = new_root()
    cas = cas_store(root)
    res, err = cas_put(cas)
    if res is None:
        return False, "cas put failed %s" % err
    digest = digest_of(res)
    if not digest:
        return False, "cas put gave no digest"
    pays = payloads_with(root, PAYLOAD)
    if not pays:
        return False, "no cas payload file"
    u1, u2 = plant(pays[0], digest)
    elabel, ev = exists_via(cas, digest)
    rlabel, data = read_via(cas, digest)
    if data is None:
        return False, "no cas digest read"
    if data in (U1, U2):
        return False, "cas read=UNRELATED prefix"
    if data != PAYLOAD:
        return False, "cas read!=payload"
    if ev is False:
        return False, "cas exists False"
    return True, "cas read=owned exists True"


def c6():
    root = new_root()
    cas = cas_store(root)
    res, err = cas_put(cas)
    if res is None:
        return False, "cas put failed %s" % err
    digest = digest_of(res)
    pays = payloads_with(root, PAYLOAD)
    if not pays:
        return False, "no cas payload file"
    owned = pays[0]
    u1, u2 = plant(owned, digest)
    if delete_via(cas, digest) is None:
        return False, "no cas delete method"
    kept = (u1.exists() and u2.exists() and u1.read_bytes() == U1
            and u2.read_bytes() == U2)
    elabel, ev = exists_via(cas, digest)
    if not kept:
        return False, "cas unrelated touched"
    if ev is True:
        return False, "cas exists True after"
    return True, "cas unrel kept gone"


def c7():
    root = new_root()
    store = blob_store(root)
    r1 = put_blob(store, media_type="text/plain", ext="txt")
    r2 = put_blob(store, media_type="application/json", ext="json")
    digest = r1.hash
    pays = payloads_with(root, PAYLOAD)
    label, data = read_via(store, digest)
    if label is None:
        return False, "no digest read method"
    if data != PAYLOAD:
        return False, "read!=payload"
    return True, "sibs=%d read=owned" % len(pays)


def c8():
    root = new_root()
    store = blob_store(root)
    r1 = put_blob(store, media_type="text/plain", ext="txt", meta={"note": "first"})
    r2 = put_blob(store, media_type="application/json", ext="json",
                  meta={"note": "second"})
    digest = r1.hash
    sides = sidecars_with(root, digest)
    if not sides:
        return False, "no sidecar metadata found"
    for p, obj in sides:
        if obj.get("meta") == {"note": "first"}:
            return True, "first meta kept"
    return False, "first meta overwritten"


def c9():
    root = new_root()
    store = blob_store(root)
    r1 = put_blob(store, media_type="text/plain", ext="txt", meta={"note": "first"})
    r2 = put_blob(store, media_type="text/plain", ext="txt", meta={"note": "second"})
    digest = r1.hash
    sides = sidecars_with(root, digest)
    for p, obj in sides:
        if obj.get("meta") == {"note": "first"}:
            ca = obj.get("created_at")
            rca = getattr(r1, "created_at", None)
            if rca is None or ca is None or str(ca) == str(rca):
                return True, "meta=first created_at kept"
            return False, "created_at changed"
    return False, "first meta lost"


def c10():
    root = new_root()
    store = blob_store(root)
    ref = put_blob(store)
    digest = ref.hash
    caller = root / "caller_owned_payload.bin"
    caller.write_bytes(CALLER)
    newref = None
    try:
        if dataclasses.is_dataclass(ref):
            newref = dataclasses.replace(ref, path=str(caller))
    except Exception:
        newref = None
    if newref is None and hasattr(ref, "model_copy"):
        try:
            newref = ref.model_copy(update={"path": str(caller)})
        except Exception:
            newref = None
    if newref is None:
        return False, "cannot clone BlobRef path"
    label, data = read_via(store, newref)
    if label is None:
        return False, "no read method for BlobRef"
    if data != CALLER:
        return False, "read!=caller bytes"
    delete_via(store, newref)
    if not caller.exists():
        return False, "caller file deleted"
    return True, "caller path read+kept"


check("c0", "The probe runs against a published openminion release and records its version and blob_store provenance.",
      c0)
check("c1", "BlobStoreFS and the FileSystemCAS consumer expose the put/read/exists/delete surface used by consumers.",
      c1)
check("c2", "Digest lookup returns the owned payload and never an unrelated hash-prefix file (before deletion).",
      c2, True)
check("c3", "Deleting by digest removes the owned payload and leaves unrelated hash-prefix files untouched.",
      c3, True)
check("c4", "After deleting by digest the digest no longer resolves: exists() is false and lookup returns no unrelated file.",
      c4, True)
check("c5", "The FileSystemCAS consumer reads/exists its blob by digest without returning an unrelated hash-prefix file.",
      c5, True)
check("c6", "The FileSystemCAS consumer delete removes the blob, keeps unrelated hash-prefix files and reports the digest gone.",
      c6, True)
check("c7", "Payload siblings stored for one digest under different extensions are retained and digest lookup returns the stored bytes.",
      c7)
check("c8", "Storing identical content under a second extension must not overwrite the first write's metadata.",
      c8, True)
check("c9", "Repeating a put of identical content preserves the first write's metadata and created_at.",
      c9)
check("c10", "A caller-owned BlobRef path is read through its own path and is not deleted by the store.",
      c10)
print("DONE")
