import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evidence_desk.config import ProviderSettings, settings_from_env, write_config

WORKDIR = Path(__file__).resolve().parent / ".repro-state"


def echo_config() -> str:
    return str(write_config(ProviderSettings("echo"), WORKDIR))


def print_ids(result) -> None:
    """Print the run/thread IDs the SDK returns on AgentRunResult.

    These are attributes on the result object (result.thread_id /
    result.run_id), not keys inside result.metadata.
    """
    print("thread_id:", getattr(result, "thread_id", None))
    print("run_id:", getattr(result, "run_id", None))


def real_config() -> str:
    settings = settings_from_env()
    if not settings.is_real_model:
        raise SystemExit(
            "Set EVIDENCE_DESK_BASE_URL, EVIDENCE_DESK_MODEL and "
            "EVIDENCE_DESK_API_KEY first (see main README)."
        )
    return str(write_config(settings, WORKDIR))
