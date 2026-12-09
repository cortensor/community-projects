"""AST-checked & SHA-256 checksum-consistent OpenMinion 0.1 plugin bundle exporter for MinionForge."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
from typing import Any
import zipfile

from minion_forge.safety import (
    inspect_generated_plugin_source,
    inspect_generated_test_source,
)

_SAFE_RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SAFE_SLUG_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_FIXED_ZIP_DATE_TIME = (2026, 1, 1, 0, 0, 0)


class ExportError(ValueError):
    """Base error for plugin bundle export failures."""


class ExportNotFoundError(ExportError):
    """Raised when no saved trace matches the requested run_id."""


class ExportUnavailableError(ExportError):
    """Raised when a run is incomplete, unapproved, or missing required bundle files."""


class ExportSecurityError(ExportError):
    """Raised when validation, path safety, AST allowlist, or checksum verification fails."""


@dataclass(frozen=True)
class PreparedBundleExport:
    run_id: str
    plugin_slug: str
    source: str
    files: dict[str, bytes]
    checksum: str
    verified: bool


def allowed_bundle_filenames(slug: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return (required_filenames, optional_filenames) permitted in an exported plugin bundle."""
    if not _SAFE_SLUG_RE.fullmatch(slug):
        raise ExportSecurityError(f"Invalid plugin slug for export: {slug!r}")
    required = (
        f"{slug}.py",
        f"{slug}.manifest.json",
        "SKILL.md",
        f"test_{slug}.py",
    )
    optional = ("llm_suggested_tests.py.txt",)
    return required, optional


def _validate_run_id(run_id: str) -> str:
    candidate = str(run_id or "")
    if not _SAFE_RUN_ID_RE.fullmatch(candidate) or ".." in candidate:
        raise ExportSecurityError(f"Invalid run_id for export: {run_id!r}")
    return candidate


def _normalize_lf_bytes(text: str) -> bytes:
    return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")


def _locate_trace(resolved_runs: Path, run_id: str) -> dict[str, Any]:
    direct_trace = resolved_runs / f"{run_id}_trace.json"
    if direct_trace.is_symlink():
        raise ExportSecurityError(f"Refusing symlink trace file: {direct_trace.name}")
    if direct_trace.exists() and direct_trace.is_file():
        resolved_direct = direct_trace.resolve()
        if not resolved_direct.is_relative_to(resolved_runs):
            raise ExportSecurityError(f"Trace path escapes runs_dir: {direct_trace.name}")
        try:
            data = json.loads(resolved_direct.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ExportUnavailableError(f"Unreadable trace file for run_id={run_id!r}: {exc}") from exc
        if isinstance(data, dict) and str(data.get("run_id") or "") == run_id:
            return data

    sortable_candidates: list[tuple[float, Path]] = []
    for path in list(resolved_runs.glob("*_trace.json")) + list(resolved_runs.glob("sample_trace*.json")):
        if path.is_symlink():
            continue
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        sortable_candidates.append((mtime, path))
    sortable_candidates.sort(key=lambda item: item[0], reverse=True)

    for _, path in sortable_candidates:
        try:
            resolved_path = path.resolve()
        except OSError:
            continue
        if not resolved_path.is_relative_to(resolved_runs) or not resolved_path.is_file():
            continue
        try:
            data = json.loads(resolved_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and str(data.get("run_id") or "") == run_id:
            return data

    raise ExportNotFoundError(f"No saved trace found for run_id={run_id!r}")


def _read_disk_bundle_texts(
    *,
    resolved_runs: Path,
    run_id: str,
    slug: str,
    allowed: tuple[str, ...],
    required: tuple[str, ...],
) -> tuple[dict[str, str], bytes] | None:
    gen_root = resolved_runs / "generated_plugins"
    run_root = gen_root / run_id
    candidate_dir = run_root / slug
    for ancestor in (gen_root, run_root, candidate_dir):
        if ancestor.is_symlink():
            raise ExportSecurityError(f"Refusing symlink in bundle path: {ancestor.name}")

    if not (candidate_dir.exists() and candidate_dir.is_dir()):
        return None

    resolved_candidate = candidate_dir.resolve()
    if not resolved_candidate.is_relative_to(resolved_runs):
        raise ExportSecurityError(f"Bundle directory escapes runs_dir: {candidate_dir}")

    raw_texts: dict[str, str] = {}
    raw_py_bytes: bytes | None = None
    py_filename = f"{slug}.py"
    for filename in allowed:
        entry_path = candidate_dir / filename
        if entry_path.is_symlink():
            raise ExportSecurityError(f"Refusing symlink bundle file: {filename}")
        if not entry_path.exists():
            continue
        resolved_entry = entry_path.resolve()
        if not resolved_entry.is_relative_to(resolved_candidate) or not resolved_entry.is_file():
            raise ExportSecurityError(f"Invalid or escaping bundle file: {filename}")
        try:
            data_bytes = resolved_entry.read_bytes()
            text = data_bytes.decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ExportSecurityError(f"Invalid UTF-8 or unreadable bundle file '{filename}': {exc}") from exc
        raw_texts[filename] = text
        if filename == py_filename:
            raw_py_bytes = data_bytes

    missing = [name for name in required if name not in raw_texts]
    if missing:
        raise ExportUnavailableError(
            f"Disk bundle for run_id={run_id!r} is missing required files: {', '.join(missing)}"
        )
    if raw_py_bytes is None:
        raise ExportUnavailableError(f"Disk bundle for run_id={run_id!r} is missing {py_filename}")
    return raw_texts, raw_py_bytes


def prepare_plugin_export(*, runs_dir: Path, run_id: str) -> PreparedBundleExport:
    """Load, verify (AST allowlist + manifest + sha256), and normalize a forged bundle for export."""
    safe_run_id = _validate_run_id(run_id)
    resolved_runs = runs_dir.resolve()
    if not resolved_runs.exists() or not resolved_runs.is_dir():
        raise ExportNotFoundError(f"Runs directory does not exist: {resolved_runs}")

    trace = _locate_trace(resolved_runs, safe_run_id)
    if trace.get("status") != "completed" or trace.get("approved") is not True:
        raise ExportUnavailableError(
            f"Run {safe_run_id!r} is not exportable (status={trace.get('status')!r}, approved={trace.get('approved')!r})"
        )

    slug = str(trace.get("plugin_slug") or "")
    required, optional = allowed_bundle_filenames(slug)
    allowed = required + optional

    disk_loaded = _read_disk_bundle_texts(
        resolved_runs=resolved_runs,
        run_id=safe_run_id,
        slug=slug,
        allowed=allowed,
        required=required,
    )
    if disk_loaded is not None:
        raw_texts, raw_py_bytes = disk_loaded
        source = "disk_bundle"
    else:
        gen_files = trace.get("generated_files")
        if not isinstance(gen_files, dict):
            raise ExportUnavailableError(f"Run {safe_run_id!r} has no generated_files snapshot to export")
        raw_texts = {
            name: val
            for name in allowed
            if isinstance((val := gen_files.get(name)), str)
        }
        missing = [name for name in required if name not in raw_texts]
        if missing:
            raise ExportUnavailableError(
                f"Trace snapshot for run_id={safe_run_id!r} is missing required files: {', '.join(missing)}"
            )
        raw_py_bytes = None
        source = "trace_snapshot"

    py_filename = f"{slug}.py"
    test_filename = f"test_{slug}.py"
    manifest_filename = f"{slug}.manifest.json"

    plugin_safety = inspect_generated_plugin_source(raw_texts[py_filename], plugin_slug=slug)
    if not plugin_safety.get("safe"):
        raise ExportSecurityError(
            f"Export blocked by plugin AST allowlist: {'; '.join(plugin_safety.get('errors', []))}"
        )

    test_safety = inspect_generated_test_source(raw_texts[test_filename], plugin_slug=slug)
    if not test_safety.get("safe"):
        raise ExportSecurityError(
            f"Export blocked by test AST allowlist: {'; '.join(test_safety.get('errors', []))}"
        )

    try:
        manifest = json.loads(raw_texts[manifest_filename])
    except json.JSONDecodeError as exc:
        raise ExportSecurityError(f"Invalid manifest JSON for {slug!r}: {exc}") from exc

    if not isinstance(manifest, dict):
        raise ExportSecurityError("Manifest JSON must be an object")
    if manifest.get("id") != slug:
        raise ExportSecurityError(f"Manifest id mismatch: expected {slug!r}, got {manifest.get('id')!r}")
    if str(manifest.get("contract_version")) != "1":
        raise ExportSecurityError(
            f"Unsupported manifest contract_version: {manifest.get('contract_version')!r}"
        )
    provenance = manifest.get("provenance")
    if not isinstance(provenance, dict):
        raise ExportSecurityError("Manifest missing provenance metadata")
    recorded_checksum = str(provenance.get("checksum") or "")
    if not recorded_checksum.startswith("sha256:"):
        raise ExportSecurityError("Manifest provenance.checksum must start with 'sha256:'")

    if source == "disk_bundle":
        assert raw_py_bytes is not None
        actual_sha = f"sha256:{hashlib.sha256(raw_py_bytes).hexdigest()}"
        if recorded_checksum != actual_sha:
            raise ExportSecurityError(
                f"Disk bundle checksum mismatch for {py_filename}: manifest={recorded_checksum}, actual={actual_sha}"
            )
    else:
        lf_text = raw_texts[py_filename].replace("\r\n", "\n").replace("\r", "\n")
        crlf_text = lf_text.replace("\n", "\r\n")
        lf_sha = f"sha256:{hashlib.sha256(lf_text.encode('utf-8')).hexdigest()}"
        crlf_sha = f"sha256:{hashlib.sha256(crlf_text.encode('utf-8')).hexdigest()}"
        if recorded_checksum not in {lf_sha, crlf_sha}:
            raise ExportSecurityError(
                f"Trace snapshot checksum mismatch for {py_filename}: manifest={recorded_checksum}"
            )

    normalized_files: dict[str, bytes] = {}
    for filename in sorted(raw_texts):
        if filename == manifest_filename:
            continue
        normalized_files[filename] = _normalize_lf_bytes(raw_texts[filename])

    export_checksum = f"sha256:{hashlib.sha256(normalized_files[py_filename]).hexdigest()}"
    provenance["checksum"] = export_checksum
    verified = bool(provenance.get("verified", False))
    normalized_files[manifest_filename] = (
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    ).encode("utf-8")

    ordered_files = {name: normalized_files[name] for name in sorted(normalized_files)}
    return PreparedBundleExport(
        run_id=safe_run_id,
        plugin_slug=slug,
        source=source,
        files=ordered_files,
        checksum=export_checksum,
        verified=verified,
    )


def build_bundle_zip_bytes(prepared: PreparedBundleExport) -> bytes:
    """Serialize a prepared plugin bundle into a zip-slip-safe deterministic zip archive."""
    required, optional = allowed_bundle_filenames(prepared.plugin_slug)
    allowed_set = set(required + optional)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for filename, data in sorted(prepared.files.items()):
            if filename not in allowed_set:
                raise ExportSecurityError(f"Refusing non-allowlisted archive member: {filename!r}")
            arcname = f"{prepared.plugin_slug}/{filename}"
            if (
                arcname.startswith("/")
                or "\\" in arcname
                or ":" in arcname
                or ".." in PurePosixPath(arcname).parts
                or PurePosixPath(arcname).parts != (prepared.plugin_slug, filename)
            ):
                raise ExportSecurityError(f"Unsafe archive member path: {arcname!r}")
            info = zipfile.ZipInfo(filename=arcname, date_time=_FIXED_ZIP_DATE_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)
    return buf.getvalue()


def export_plugin_bundle(*, runs_dir: Path, run_id: str, out_path: Path) -> dict[str, Any]:
    """Export an AST-checked, checksum-consistent OpenMinion plugin bundle as a .zip archive or clean directory."""
    prepared = prepare_plugin_export(runs_dir=runs_dir, run_id=run_id)
    if out_path.is_symlink():
        raise ExportSecurityError(f"Refusing symlink export destination: {out_path}")

    if out_path.suffix.lower() == ".zip":
        if out_path.parent.is_symlink():
            raise ExportSecurityError(f"Refusing symlink export parent directory: {out_path.parent}")
        resolved_out = out_path.resolve()
        resolved_out.parent.mkdir(parents=True, exist_ok=True)
        zip_bytes = build_bundle_zip_bytes(prepared)
        resolved_out.write_bytes(zip_bytes)
        members = [f"{prepared.plugin_slug}/{name}" for name in sorted(prepared.files)]
        return {
            "ok": True,
            "format": "zip",
            "run_id": prepared.run_id,
            "plugin_slug": prepared.plugin_slug,
            "source": prepared.source,
            "checksum": prepared.checksum,
            "verified": prepared.verified,
            "output_path": str(resolved_out),
            "archive_members": members,
            "size_bytes": len(zip_bytes),
        }

    out_root = out_path.resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    bundle_dest = out_root / prepared.plugin_slug
    if bundle_dest.is_symlink():
        raise ExportSecurityError(f"Refusing symlink destination bundle directory: {bundle_dest}")
    resolved_bundle = bundle_dest.resolve()
    if not resolved_bundle.is_relative_to(out_root):
        raise ExportSecurityError(f"Destination bundle directory escapes output root: {bundle_dest}")
    if bundle_dest.exists():
        if not bundle_dest.is_dir():
            raise ExportSecurityError(f"Export destination exists and is not a directory: {bundle_dest}")
        existing = sorted(p.name for p in bundle_dest.iterdir())
        if existing:
            raise ExportSecurityError(
                f"Refusing to export into non-empty directory '{bundle_dest.name}' "
                f"(existing entries: {existing}); choose an empty --out directory or .zip path."
            )
    resolved_bundle.mkdir(parents=True, exist_ok=True)

    written_files: list[str] = []
    for filename, content in sorted(prepared.files.items()):
        target = resolved_bundle / filename
        if target.is_symlink():
            raise ExportSecurityError(f"Refusing symlink destination file: {target}")
        resolved_target = target.resolve()
        if not resolved_target.is_relative_to(resolved_bundle):
            raise ExportSecurityError(f"Destination file escapes bundle directory: {target}")
        resolved_target.write_bytes(content)
        written_files.append(str(resolved_target))

    return {
        "ok": True,
        "format": "dir",
        "run_id": prepared.run_id,
        "plugin_slug": prepared.plugin_slug,
        "source": prepared.source,
        "checksum": prepared.checksum,
        "verified": prepared.verified,
        "output_path": str(out_root),
        "bundle_dir": str(resolved_bundle),
        "files": written_files,
    }
