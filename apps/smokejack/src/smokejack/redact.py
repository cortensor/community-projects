"""Strip secrets, home paths, hostnames and IPs from text before it is written to a report."""

from __future__ import annotations

import os
import re
import socket
from collections.abc import Iterable
from pathlib import Path

_KEY_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),  # OpenAI / OpenRouter / Anthropic style
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),  # GitHub tokens
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),  # Google API keys
    re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}"),  # Slack
    re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),  # JWT
]
_BEARER = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=\-]{12,}")
_ASSIGNED_SECRET = re.compile(
    r"""(?ix)
    (\b[\w.\-]*(?:api[_\-]?key|token|secret|passw(?:or)?d|authorization)[\w.\-]*\b
     ["']?\s*[=:]\s*["']?)
    ([^\s"',;}\]]{6,})
    """
)
_IPV4 = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
_IPV6 = re.compile(r"\b(?:[0-9A-Fa-f]{1,4}:){4,7}[0-9A-Fa-f]{1,4}\b")
_EMAIL = re.compile(r"\b[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+\b")
_OTHER_HOME = re.compile(r"(?:/home|/Users)/[^/\s\"'`:]+")
_TEMP_HOME = re.compile(r"/[^\s\"'`]*?/smokejack-(?:step|diag)-\w+(?:/home)?")
_SECRET_ENV_NAME = re.compile(r"(?i)(key|token|secret|passw)")
_KEEP_IPS = {"127.0.0.1", "0.0.0.0", "255.255.255.255"}


def _secret_values_from_env(extra: Iterable[str] = ()) -> list[str]:
    values = {v for v in extra if v and len(v) >= 8}
    for name, value in os.environ.items():
        if _SECRET_ENV_NAME.search(name) and value and len(value) >= 8:
            values.add(value)
    # longest first so a value that contains another is replaced whole
    return sorted(values, key=len, reverse=True)


class Redactor:
    """Collects what to hide once, then applies it to many strings.

    ``path_aliases`` maps absolute directories to a short placeholder, for example
    the target repo to ``<repo>`` and a temp OPENMINION_HOME to ``<home>``.
    """

    def __init__(
        self,
        *,
        path_aliases: dict[str, str] | None = None,
        extra_secrets: Iterable[str] = (),
        extra_hostnames: Iterable[str] = (),
    ) -> None:
        self.path_aliases = {
            str(Path(k)).rstrip("/"): v for k, v in (path_aliases or {}).items() if k
        }
        self.secrets = _secret_values_from_env(extra_secrets)
        names = {socket.gethostname(), socket.getfqdn(), *extra_hostnames}
        self.hostnames = sorted(
            {n for n in names if n and n not in {"localhost"} and len(n) >= 3},
            key=len,
            reverse=True,
        )
        self.home = str(Path.home()).rstrip("/")
        self.user = os.environ.get("USER") or os.environ.get("LOGNAME") or ""

    def __call__(self, text: str) -> str:
        return self.redact(text)

    def redact(self, text: str) -> str:
        if not text:
            return text
        for secret in self.secrets:
            text = text.replace(secret, "<redacted-secret>")
        for pattern in _KEY_PATTERNS:
            text = pattern.sub("<redacted-key>", text)
        text = _BEARER.sub(r"\1 <redacted-token>", text)
        text = _ASSIGNED_SECRET.sub(
            lambda m: m.group(1) + ("<redacted>" if not m.group(2).startswith("<") else m.group(2)),
            text,
        )
        text = _TEMP_HOME.sub("<tmp-home>", text)
        # most specific path aliases first
        for src in sorted(self.path_aliases, key=len, reverse=True):
            text = text.replace(src, self.path_aliases[src])
        if self.home and self.home != "/":
            text = text.replace(self.home, "~")
        text = _OTHER_HOME.sub("~", text)
        for host in self.hostnames:
            text = re.sub(rf"(?<![\w.\-]){re.escape(host)}(?![\w\-])", "<host>", text)
        text = _EMAIL.sub("<email>", text)
        text = _IPV6.sub("<ip>", text)
        text = _IPV4.sub(self._ipv4, text)
        return text

    @staticmethod
    def _ipv4(match: re.Match[str]) -> str:
        value = match.group(0)
        if value in _KEEP_IPS:
            return value
        return "<ip>"

    def redact_obj(self, obj):
        """Redact every string inside nested dict/list/tuple structures."""
        if isinstance(obj, str):
            return self.redact(obj)
        if isinstance(obj, dict):
            return {self.redact_obj(k) if isinstance(k, str) else k: self.redact_obj(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [self.redact_obj(v) for v in obj]
        return obj
