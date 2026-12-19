"""Load config/*.toml and locales/*.toml.

Code reads values from these files; it never stores them. REQUIRED lists the keys each
file must define (dotted paths), so a missing key fails at load time, not mid-sweep.

Two roots (ADR 0028):
- ROOT is where a command writes (out/, state/, caches) and where relative paths given on the command line
  start: the repository in a checkout, the current folder when the package is installed (`uvx`, `pip`).
- CONFIG_DIR and LOCALE_DIR are read: the repository's folders in a checkout; when installed, ./config or
  ./locales if the current folder has them (copy config/ and edit it for another repository), otherwise the
  copies packed in the wheel under followthrough/_data/.
"""

from __future__ import annotations

import tomllib
from importlib import resources
from pathlib import Path
from typing import Any

CONFIG_MARK = Path("config") / "policy.toml"
LOCALE_MARK = Path("locales") / "en.toml"
PACKAGE_DATA = Path(str(resources.files("followthrough") / "_data"))  # filled by the wheel build (pyproject.toml)


def _roots(checkout: Path, cwd: Path, packed: Path) -> tuple[Path, Path, Path]:
    """(ROOT, CONFIG_DIR, LOCALE_DIR) for a checkout at `checkout`, a command run in `cwd` and wheel data in `packed`."""
    if (checkout / CONFIG_MARK).is_file() and (checkout / LOCALE_MARK).is_file():
        return checkout, checkout / "config", checkout / "locales"
    config_dir = cwd / "config" if (cwd / CONFIG_MARK).is_file() else packed / "config"
    locale_dir = cwd / "locales" if (cwd / LOCALE_MARK).is_file() else packed / "locales"
    return cwd, config_dir, locale_dir


ROOT, CONFIG_DIR, LOCALE_DIR = _roots(Path(__file__).resolve().parents[2], Path.cwd(), PACKAGE_DATA)


def data_path(value: str | Path) -> Path:
    """A file to read, such as the sample fixture: under ROOT when it is there, else in the packed data."""
    path = Path(value)
    if path.is_absolute() or (ROOT / path).exists():
        return path if path.is_absolute() else ROOT / path
    return PACKAGE_DATA / path
LANGS = ("en", "ms")
DEFAULT_LANG = "en"

REQUIRED: dict[str, tuple[str, ...]] = {
    "policy": (
        "windows.follow_up_days",
        "windows.after_follow_up_days",
        "windows.maintainer_reply_days",
        "labels.written_for",
        "labels.awaiting_release",
        "labels.status_prefix",
        "labels.waiting_on",
        "waiting_by_action",
        "roles.maintainer_associations",
        "roles.maintainers_extra",
        "guard.quote_max_chars",
        "sweep.fixture",
        "sweep.fixture_states",
        "sweep.output_dir",
        "sweep.progress_every",
        "sweep.skip_model",
        "sweep.read_before",
        "sweep.read_order",
        "digest.list_actions",
        "ledger.path",
        "ledger.expiry_days",
        "ledger.namespace_prefix",
        "github.api_base",
        "github.per_page",
        "github.snapshot_dir",
        "github.etag_cache",
        "github.timeout_s",
        "github.max_pages",
        "github.token_env",
    ),
    "models": (
        "provider",
        "key_env",
        "agents_json",
        "max_concurrency",
        "profiles.reader.model",
        "profiles.drafter.model",
        "profiles.drafter.max_words",
        "fallback",
    ),
    "safety": ("stop_env", "stop_file", "stop_exit_code", "allow_post_repos"),
    "budget": (
        "usd_max_per_sweep",
        "usd_max_total",
        "spend_ledger",
        "chars_per_token_estimate",
        "turn_reserve_usd",
    ),
    "prices": ("models",),
    "pages": ("site_url", "paths", "image", "image_width", "image_height", "image_alt_key", "icon"),
    "prompts": ("reader.instructions", "reader.message", "drafter.instructions", "drafter.message",
                "publisher.instructions", "publisher.message"),
    "drafts": ("actions", "subdir", "date_format", "steps"),
    "ops": ("telemetry.file", "telemetry.stat_keys", "isolated.provider", "isolated.profile", "isolated.host",
            "isolated.command_timeout_s", "isolated.strip_env", "doctor.file", "doctor.message",
            "schedule.file", "schedule.task_name", "schedule.instruction", "schedule.tz",
            "schedule.poll_every_s", "schedule.poll_max", "schedule.pending_states", "schedule.cron_line",
            "agreement.dev_parity", "agreement.max_test_runs", "agreement.max_minutes", "agreement.runs_log",
            "agreement.file", "agreement.private_dir",
            "audit.max_threads", "audit.maintainer_associations", "audit.review_states"),
    "replay": ("dir", "upstream", "forbidden_upstream_hosts", "host", "port", "base_url_env", "placeholder_key", "miss_status", "diff_lines", "diff_width",
               "upstream_timeout_s", "save_errors_below", "never_save", "forward_headers", "drop_keys", "normalize"),
}


class ConfigError(Exception):
    """A config or locale file is missing or incomplete."""


def _read(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigError(t("errors.config_missing_file", path=path.name))
    with path.open("rb") as fh:
        return tomllib.load(fh)


def get(data: dict[str, Any], dotted: str) -> Any:
    """Return data[a][b][c] for "a.b.c"; KeyError if any part is missing."""
    cur: Any = data
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise KeyError(dotted)
        cur = cur[part]
    return cur


def load(name: str, config_dir: Path | None = None) -> dict[str, Any]:
    """Load config/<name>.toml and check every REQUIRED key is present."""
    data = _read((config_dir or CONFIG_DIR) / f"{name}.toml")
    for key in REQUIRED.get(name, ()):
        try:
            get(data, key)
        except KeyError:
            raise ConfigError(t("errors.config_missing_key", file=f"{name}.toml", key=key)) from None
    return data


def load_all(config_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    return {name: load(name, config_dir) for name in REQUIRED}


def _flatten(data: dict[str, Any], prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    for key, val in data.items():
        if isinstance(val, dict):
            out.update(_flatten(val, f"{prefix}{key}."))
        else:
            out[f"{prefix}{key}"] = val
    return out


_LOCALES: dict[str, dict[str, str]] = {}


def strings(lang: str = DEFAULT_LANG, locale_dir: Path | None = None) -> dict[str, str]:
    """All user-facing strings for one language, as flat dotted keys."""
    if lang not in LANGS:
        raise ConfigError(t("errors.locale_unknown", DEFAULT_LANG, lang=lang))
    if locale_dir is not None:
        with (locale_dir / f"{lang}.toml").open("rb") as fh:
            return _flatten(tomllib.load(fh))
    if lang not in _LOCALES:
        with (LOCALE_DIR / f"{lang}.toml").open("rb") as fh:
            _LOCALES[lang] = _flatten(tomllib.load(fh))
    return _LOCALES[lang]


def t(key: str, lang: str = DEFAULT_LANG, /, **fields: Any) -> str:
    """One translated string with {fields} filled in."""
    return strings(lang)[key].format(**fields)
