import inspect
import json
import tempfile
from pathlib import Path

PAYLOAD = b"hello world"
U1_BYTES = b"UNRELATED-ONE"
U2_BYTES = b"UNRELATED-TWO"


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }), flush=True)


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        passed, observed = fn()
    except Exception as exc:
        passed, observed = False, "EXC %s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, passed, observed, bug_specific, scope)


def field(obj, name):
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def coerce_bytes(res):
    if res is None:
        return None
    if isinstance(res, (bytes, bytearray)):
        return bytes(res)
    if isinstance(res, str):
        return res.encode("utf-8", "replace")
    if hasattr(res, "read"):
        try:
            data = res.read()
            if isinstance(data, str):
                data = data.encode("utf-8", "replace")
            return bytes(data)
        except Exception:
            return None
    if hasattr(res, "__enter__"):
        try:
            with res as handle:
                data = handle.read()
            if isinstance(data, str):
                data = data.encode("utf-8", "replace")
            return bytes(data)
        except Exception:
            return None
    return None


def public_names(obj):
    return ", ".join(sorted(n for n in dir(obj) if not n.startswith("_")))


def call_first(store, names, variants):
    """Try each method name with each argument variant; return (label, result, error)."""
    errs = []
    for n in names:
        fn = getattr(store, n, None)
        if not callable(fn):
            continue
        for args, kwargs in variants:
            try:
                return n, fn(*args, **kwargs)
            except TypeError:
                errs.append(n + ":TypeError")
            except Exception as exc:
                errs.append("%s:%s" % (n, type(exc).__name__))
        continue
    return None, None, ("tried " + ",".join(errs[:6]) if errs else "no method")


def stat_of(store, key):
    label, res, err = call_first(store, ("stat", "get_stat", "stat_blob", "info"), [((key,), {})])
    if label is None:
        return None, err
    p = field(res, "path")
    if p is None:
        return None, "%s returned no path (%r)" % (label, res)
    return Path(str(p)), label


def read_of(store, key):
    label, res, err = call_first(store, ("read_bytes", "get_bytes", "read", "fetch", "get"),
                                 [((key,), {})])
    if label is not None:
        data = coerce_bytes(res)
        if data is not None:
            return data, label
    label2, res2, err2 = call_first(store, ("open", "open_blob"), [((key,), {})])
    if label2 is not None:
        data = coerce_bytes(res2)
        if data is not None:
            return data, label2 + "()"
    return None, (err or err2 or "no read method")


def exists_of(store, key):
    label, res, err = call_first(store, ("exists", "has", "contains"), [((key,), {})])
    if label is None:
        return None, err
    if isinstance(res, dict):
        for k in ("exists", "found", "present", "ok"):
            if k in res:
                return bool(res[k]), label
    return bool(res), label


def delete_of(store, key):
    label, res, err = call_first(store, ("delete", "remove", "unlink"), [((key,), {})])
    if label is None:
        raise RuntimeError("no delete method (%s)" % err)
    return label


def own_path(ref, root, digest=None, ext=None):
    raw = str(field(ref, "path") or "")
    cands = []
    if raw:
        p = Path(raw)
        cands = [p] if p.is_absolute() else [root / p, Path.cwd() / p, p]
    for c in cands:
        if c.exists():
            return c
    if digest:
        want = digest + ("." + ext if ext else "")
        for f in root.rglob("*"):
            if f.is_file() and f.name == want:
                return f
    return cands[0] if cands else None


def make_fixture():
    from openminion.modules.storage.backends.blob_store import BlobStoreFS
    root = Path(tempfile.mkdtemp(prefix="om484-"))
    return root, BlobStoreFS(root)


def plant_unrelated(owned, digest):
    pdir = owned.parent
    u1 = pdir / (digest + "-backup")
    u2 = pdir / (digest + "backup")
    u1.write_bytes(U1_BYTES)
    u2.write_bytes(U2_BYTES)
    return u1, u2


def find_sidecars(root, digest):
    out = {}
    for f in root.rglob("*"):
        if f.is_file() and f.name.startswith(digest) and f.name.endswith(".json"):
            try:
                out[f.name] = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                out[f.name] = None
    return out


def same_time(a, b):
    if a is None or b is None:
        return True
    if a == b or str(a) == str(b):
        return True
    try:
        import datetime as dt
        def norm(v):
            if isinstance(v, dt.datetime):
                return v.astimezone(dt.timezone.utc).isoformat()
            return str(v).replace(" ", "T")
        return norm(a) == norm(b)
    except Exception:
        return False


def c_prov():
    from openminion.base.version import OPENMINION_VERSION
    from openminion.modules.storage.backends import blob_store as bs
    return True, "version=%s blob_store=%s" % (OPENMINION_VERSION, getattr(bs, "__file__", "?"))


def c_api_blob():
    from openminion.modules.storage.backends.blob_store import BlobStoreFS
    return True, "BlobStoreFS: " + public_names(BlobStoreFS)


def c_api_cas():
    from openminion.modules.artifact.storage.fs_cas import FileSystemCASBlobStore
    try:
        sig = str(inspect.signature(FileSystemCASBlobStore))
    except Exception:
        sig = "()"
    return True, "FileSystemCASBlobStore%s: %s" % (sig, public_names(FileSystemCASBlobStore))


def c_src_resolve():
    from openminion.modules.storage.backends.blob_store import BlobStoreFS
    fn = getattr(BlobStoreFS, "_resolve_path", None)
    src = inspect.getsource(fn) if fn else "MISSING"
    return True, src.replace("\n", " / ")[:280]


def c_src_owned():
    from openminion.modules.storage.backends.blob_store import BlobStoreFS
    fn = getattr(BlobStoreFS, "_owned_payload_paths", None)
    src = inspect.getsource(fn) if fn else "MISSING"
    return True, src.replace("\n", " / ")[:280]


def c_lookup_owned():
    root, store = make_fixture()
    ref = store.put_bytes(PAYLOAD, media_type="text/plain", ext="txt")
    digest = ref.hash
    owned = own_path(ref, root, digest, "txt")
    u1, u2 = plant_unrelated(owned, digest)
    path, label = stat_of(store, digest)
    if path is None:
        data, rlabel = read_of(store, digest)
        if data is None:
            return False, "no digest lookup (%s)" % label
        return data == PAYLOAD, "read %s -> %r" % (rlabel, data[:40])
    resolved = path if path.is_absolute() else (root / path)
    ok = resolved.name == owned.name and resolved.exists() and resolved.read_bytes() == PAYLOAD
    return ok, "stat(%s)->%s owned=%s" % (label, path.name, owned.name)


def c_read_owned():
    root, store = make_fixture()
    ref = store.put_bytes(PAYLOAD, media_type="text/plain", ext="txt")
    digest = ref.hash
    owned = own_path(ref, root, digest, "txt")
    u1, u2 = plant_unrelated(owned, digest)
    data, label = read_of(store, digest)
    if data is None:
        return False, "no digest read path"
    return data == PAYLOAD, "read %s -> %r" % (label, data[:60])


def c_delete_scope():
    root, store = make_fixture()
    ref = store.put_bytes(PAYLOAD, media_type="text/plain", ext="txt")
    digest = ref.hash
    owned = own_path(ref, root, digest, "txt")
    u1, u2 = plant_unrelated(owned, digest)
    label = delete_of(store, digest)
    survived = u1.exists() and u2.exists()
    intact = survived and u1.read_bytes() == U1_BYTES and u2.read_bytes() == U2_BYTES
    owned_gone = not owned.exists()
    return intact and owned_gone, "delete(%s): unrelated_kept=%s owned_removed=%s" % (
        label, survived, owned_gone)


def c_after_delete():
    root, store = make_fixture()
    ref = store.put_bytes(PAYLOAD, media_type="text/plain", ext="txt")
    digest = ref.hash
    owned = own_path(ref, root, digest, "txt")
    u1, u2 = plant_unrelated(owned, digest)
    delete_of(store, digest)
    ex, elabel = exists_of(store, digest)
    data, rlabel = read_of(store, digest)
    lookup_gone = data is None or data not in (U1_BYTES, U2_BYTES)
    ok = (ex is not True) and lookup_gone
    return ok, "exists=%s(%s) read=%r" % (ex, elabel, data[:30] if data is not None else None)


def c_siblings():
    root, store = make_fixture()
    ref_txt = store.put_bytes(PAYLOAD, media_type="text/plain", ext="txt")
    ref_json = store.put_bytes(PAYLOAD, media_type="application/json", ext="json")
    owned_txt = own_path(ref_txt, root, ref_txt.hash, "txt")
    owned_json = own_path(ref_json, root, ref_json.hash, "json")
    both = bool(owned_txt and owned_json and owned_txt.exists() and owned_json.exists())
    path, label = stat_of(store, ref_txt.hash)
    resolved_ok = path is not None and path.name in (owned_txt.name, owned_json.name)
    return both and resolved_ok, "txt=%s json=%s stat->%s" % (
        owned_txt.name if owned_txt else None, owned_json.name if owned_json else None,
        path.name if path else label)


def c_first_meta():
    root, store = make_fixture()
    ref1 = store.put_bytes(PAYLOAD, media_type="text/plain", ext="txt", meta={"note": "first"})
    ref2 = store.put_bytes(PAYLOAD, media_type="text/plain", ext="txt", meta={"note": "second"})
    sides = find_sidecars(root, ref1.hash)
    pool = {k: v for k, v in sides.items() if "txt" in k} or sides
    ok = False
    detail = "sidecars=%s" % sorted(sides)
    for k, v in pool.items():
        if isinstance(v, dict) and v.get("meta") == {"note": "first"}:
            ok = same_time(v.get("created_at"), field(ref1, "created_at"))
            detail = "sidecar=%s meta=%s created_at=%s vs %s" % (
                k, v.get("meta"), v.get("created_at"), field(ref1, "created_at"))
            break
    return ok, detail


def c_two_ext_meta():
    root, store = make_fixture()
    ref_txt = store.put_bytes(PAYLOAD, media_type="text/plain", ext="txt", meta={"note": "first"})
    ref_json = store.put_bytes(PAYLOAD, media_type="application/json", ext="json",
                               meta={"note": "second"})
    sides = find_sidecars(root, ref_txt.hash)
    txt_sides = {k: v for k, v in sides.items() if "txt" in k}
    found = [k for k, v in txt_sides.items()
             if isinstance(v, dict) and v.get("meta") == {"note": "first"}]
    return bool(found), "sidecars=%s txt_sidecar_with_first_meta=%s" % (sorted(sides), found)


def make_cas(root):
    from openminion.modules.artifact.storage.fs_cas import FileSystemCASBlobStore
    from openminion.modules.storage.backends.blob_store import BlobStoreFS
    errs = []
    store = BlobStoreFS(root)
    for args in ((root,), (str(root),), (store,), (store, root), (root, store)):
        try:
            return FileSystemCASBlobStore(*args), "ctor(%d args)" % len(args)
        except Exception as exc:
            errs.append("%d:%s" % (len(args), type(exc).__name__))
    for kw in ({"root": root}, {"base_dir": root}, {"path": root}, {"store": store}):
        try:
            return FileSystemCASBlobStore(**kw), "ctor(kw=%s)" % list(kw)[0]
        except Exception as exc:
            errs.append("kw:%s" % type(exc).__name__)
    raise RuntimeError("cannot construct FileSystemCASBlobStore (%s)" % ",".join(errs[:6]))


def cas_fixture():
    root = Path(tempfile.mkdtemp(prefix="om484-cas-"))
    cas, label = make_cas(root)
    return root, cas, label


def c_cas_lookup():
    root, cas, label = cas_fixture()
    plabel, ref, perr = call_first(cas, ("put_bytes", "put", "write_bytes", "store_bytes"),
                                   [((PAYLOAD,), {}),
                                    ((PAYLOAD,), {"media_type": "text/plain", "ext": "txt"}),
                                    ((PAYLOAD, "text/plain"), {})])
    if plabel is None:
        return False, "no CAS put method (%s)" % perr
    digest = field(ref, "hash")
    if not digest:
        return False, "CAS put %s returned no hash (%r)" % (plabel, ref)
    owned = own_path(ref, root, digest, None)
    if owned is None:
        return False, "CAS put %s gave no payload path" % plabel
    u1, u2 = plant_unrelated(owned, digest)
    rlabel, res, rerr = call_first(cas, ("get_bytes", "read_bytes", "read", "get", "fetch"),
                                   [((digest,), {}), ((ref,), {})])
    data = coerce_bytes(res)
    if data is None:
        return False, "no CAS read method (%s)" % rerr
    elabel, eres, eerr = call_first(cas, ("exists", "has", "contains"),
                                    [((digest,), {}), ((ref,), {})])
    ok = data == PAYLOAD and (eres is None or bool(eres))
    return ok, "%s put; read %s -> %r; exists %s -> %r" % (label, rlabel, data[:30], elabel, eres)


def c_cas_delete():
    root, cas, label = cas_fixture()
    plabel, ref, perr = call_first(cas, ("put_bytes", "put", "write_bytes", "store_bytes"),
                                   [((PAYLOAD,), {}),
                                    ((PAYLOAD,), {"media_type": "text/plain", "ext": "txt"}),
                                    ((PAYLOAD, "text/plain"), {})])
    if plabel is None:
        return False, "no CAS put method (%s)" % perr
    digest = field(ref, "hash")
    owned = own_path(ref, root, digest, None)
    if owned is None:
        return False, "CAS put %s gave no payload path" % plabel
    u1, u2 = plant_unrelated(owned, digest)
    dlabel, dres, derr = call_first(cas, ("delete", "remove"), [((digest,), {}), ((ref,), {})])
    if dlabel is None:
        return False, "no CAS delete method (%s)" % derr
    elabel, eres, eerr = call_first(cas, ("exists", "has", "contains"),
                                    [((digest,), {}), ((ref,), {})])
    survived = u1.exists() and u2.exists()
    intact = survived and u1.read_bytes() == U1_BYTES and u2.read_bytes() == U2_BYTES
    gone = eres is None or not bool(eres)
    return intact and gone, "delete %s; unrelated_kept=%s exists_after=%r" % (
        dlabel, survived, eres)


def c_caller_owned():
    root, store = make_fixture()
    ref = store.put_bytes(PAYLOAD, media_type="text/plain", ext="txt")
    digest = ref.hash
    owned = own_path(ref, root, digest, "txt")
    caller_file = root / "caller_owned_payload.txt"
    caller_file.write_bytes(b"caller owned bytes")
    newref = None
    try:
        import dataclasses
        if dataclasses.is_dataclass(ref):
            newref = dataclasses.replace(ref, path=str(caller_file))
    except Exception:
        newref = None
    if newref is None and hasattr(ref, "model_copy"):
        try:
            newref = ref.model_copy(update={"path": str(caller_file)})
        except Exception:
            newref = None
    if newref is None:
        try:
            import copy as _copy
            newref = _copy.copy(ref)
            object.__setattr__(newref, "path", str(caller_file))
        except Exception:
            newref = None
    if newref is None:
        return False, "cannot build a BlobRef with a caller-owned path"
    data, label = read_of(store, newref)
    lookup_ok = data == b"caller owned bytes"
    delete_of(store, newref)
    survived = caller_file.exists()
    return lookup_ok and survived, "read %s -> %r; caller file survived delete=%s" % (
        label, data, survived)


def main():
    check("c0", "The probe runs against the published openminion release and records its version and blob_store provenance.",
          c_prov)
    check("c1", "BlobStoreFS exposes the digest lookup surface (stat/read/open/exists/delete) used by consumers.",
          c_api_blob)
    check("c2", "FileSystemCASBlobStore (artifact consumer) is importable and exposes its lookup/read/exists surface.",
          c_api_cas)
    check("c3", "diagnostic: source of BlobStoreFS._resolve_path in the installed release", c_src_resolve)
    check("c4", "diagnostic: source of BlobStoreFS._owned_payload_paths in the installed release", c_src_owned)
    check("c5", "Digest lookup resolves to the owned payload file and not to an unrelated hash-prefix file.",
          c_lookup_owned, True)
    check("c6", "Digest read returns the stored bytes and not the bytes of an unrelated hash-prefix file.",
          c_read_owned, True)
    check("c7", "Deleting by digest removes the owned payload but leaves unrelated hash-prefix files untouched.",
          c_delete_scope, True)
    check("c8", "After deleting by digest the digest no longer resolves and exists() reports false.",
          c_after_delete)
    check("c9", "Legacy owned payload siblings for one digest are retained as owned and are still addressable by digest.",
          c_siblings)
    check("c10", "Repeating a put of identical content preserves the first write's sidecar metadata.",
          c_first_meta)
    check("c11", "Putting identical content under a second extension does not overwrite the first write's metadata.",
          c_two_ext_meta, True)
    check("c12", "The FileSystemCAS consumer can put and read back content by digest while ignoring unrelated hash-prefix files.",
          c_cas_lookup, True)
    check("c13", "The FileSystemCAS consumer delete removes the blob but leaves unrelated hash-prefix files untouched.",
          c_cas_delete, True)
    check("c14", "A caller-owned BlobRef path is resolved by its own path and is not deleted by the store.",
          c_caller_owned)


try:
    main()
except Exception as exc:
    print("CHECK " + json.dumps({"id": "c99", "claim": "probe harness completed",
                                 "pass": False, "observed": "EXC %s: %s" % (type(exc).__name__, exc),
                                 "bug_specific": False, "scope": "here"}), flush=True)
print("DONE")
