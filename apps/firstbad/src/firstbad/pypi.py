"""Read a package's release history from PyPI."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion, Version

PYPI_JSON = "https://pypi.org/pypi/{name}/json"


class PackageNotFound(Exception):
    pass


@dataclass(frozen=True)
class Release:
    version: str
    upload_time: str
    requires_python: str | None
    yanked: bool

    def python_ok(self, python: tuple[int, int, int] | None = None) -> bool:
        if not self.requires_python:
            return True
        major, minor, micro = python or sys.version_info[:3]
        try:
            return f"{major}.{minor}.{micro}" in SpecifierSet(self.requires_python)
        except InvalidSpecifier:
            return True


def fetch_project(name: str, timeout: float = 30) -> dict:
    url = PYPI_JSON.format(name=name)
    request = urllib.request.Request(url, headers={"User-Agent": "firstbad"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise PackageNotFound(f"{name} is not on PyPI") from exc
        raise


def releases_from_json(
    data: dict, *, include_pre: bool = False, include_yanked: bool = False
) -> list[Release]:
    """Return releases sorted by version (PEP 440), oldest first.

    Releases with no files are skipped. Pre-releases and yanked releases are
    skipped unless asked for.
    """
    out: list[tuple[Version, Release]] = []
    for raw, files in (data.get("releases") or {}).items():
        if not files:
            continue
        try:
            parsed = Version(raw)
        except InvalidVersion:
            continue
        if parsed.is_prerelease and not include_pre:
            continue
        yanked = all(f.get("yanked") for f in files)
        if yanked and not include_yanked:
            continue
        upload = min(f.get("upload_time_iso_8601") or f.get("upload_time") or "" for f in files)
        requires = next((f.get("requires_python") for f in files if f.get("requires_python")), None)
        out.append((parsed, Release(raw, upload, requires, yanked)))
    out.sort(key=lambda pair: pair[0])
    return [release for _, release in out]


def select_range(
    releases: list[Release], first: str | None = None, last: str | None = None
) -> list[Release]:
    """Keep releases between first and last (inclusive), compared as versions."""
    lo = Version(first) if first else None
    hi = Version(last) if last else None
    kept = []
    for release in releases:
        v = Version(release.version)
        if lo is not None and v < lo:
            continue
        if hi is not None and v > hi:
            continue
        kept.append(release)
    return kept


def project_urls(data: dict) -> dict[str, str]:
    info = data.get("info") or {}
    urls = dict(info.get("project_urls") or {})
    if info.get("home_page"):
        urls.setdefault("Homepage", info["home_page"])
    return urls
