"""The real openminion CLI, in an isolated home (offline, no provider needed).

These tests are marked ``sdk``: they need ``openminion==0.1.25`` on PATH (or
``RR_OPENMINION``), and they take a couple of seconds per call.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from runbook_router.ledger import Ledger
from runbook_router.sdk import SDKError, SkillSDK, find_openminion

pytestmark = pytest.mark.sdk


def _sdk_or_skip(tmp_path: Path) -> SkillSDK:
    binary = find_openminion()
    if not shutil.which(binary) and not Path(binary).is_file():
        pytest.skip("openminion CLI not installed")
    return SkillSDK(tmp_path / "home")


def test_ingest_admit_and_list_round_trip(tmp_path, document):
    sdk = _sdk_or_skip(tmp_path)
    payload = sdk.ingest(document.path)
    assert payload["skill_id"] == document.skill_id
    assert payload["version_hash"]
    sdk.admit(payload["skill_id"], payload["version_hash"])
    skills = sdk.list_skills()
    assert [skill["skill_id"] for skill in skills] == [document.skill_id]
    assert skills[0]["status"] == "verified"


def test_ingest_leaves_a_draft_until_admitted(tmp_path, document):
    sdk = _sdk_or_skip(tmp_path)
    payload = sdk.ingest(document.path)
    assert sdk.list_skills() == []
    pending = sdk.pending()
    assert pending and pending[0]["version_hash"] == payload["version_hash"]


def test_skill_list_has_no_content_hash(tmp_path, document):
    """Finding F4: the catalog cannot answer "did the file change?" by itself."""

    sdk = _sdk_or_skip(tmp_path)
    payload = sdk.ingest(document.path)
    sdk.admit(payload["skill_id"], payload["version_hash"])
    skill = sdk.list_skills()[0]
    assert "version_hash" in skill
    for field in ("content_sha256", "sha256", "source_path", "path"):
        assert field not in skill


def test_refresh_after_edit_produces_a_new_version(tmp_path, document):
    sdk = _sdk_or_skip(tmp_path)
    first = sdk.ingest(document.path)
    sdk.admit(first["skill_id"], first["version_hash"])

    edited = Path(document.path).read_text(encoding="utf-8").replace(
        "Read the dead-letter queue depth", "Read the dead-letter queue depth twice"
    )
    Path(document.path).write_text(edited, encoding="utf-8")

    second = sdk.ingest(document.path)
    assert second["version_hash"] != first["version_hash"]
    sdk.admit(second["skill_id"], second["version_hash"], expected_active=first["version_hash"])
    assert sdk.list_skills()[0]["version_hash"] == second["version_hash"]
    assert sdk.list_skills()[0]["status"] == "verified"


def test_unknown_skill_raises_sdk_error(tmp_path):
    sdk = _sdk_or_skip(tmp_path)
    with pytest.raises(SDKError):
        sdk.show("definitely-not-a-skill")


def test_ledger_records_what_the_sdk_reports(tmp_path, document):
    sdk = _sdk_or_skip(tmp_path)
    from runbook_router.ingest import ingest_documents

    with Ledger(tmp_path / "ledger.db") as ledger:
        report = ingest_documents([document], sdk=sdk, ledger=ledger)
        assert not report.failures
        row = ledger.active_version(document.skill_id)
    assert row is not None
    assert row.sdk_version == report.results[0].sdk_version


def test_doctor_json_answers(tmp_path):
    sdk = _sdk_or_skip(tmp_path)
    payload = sdk.run("doctor", "--json", check=False)
    assert isinstance(payload, dict)
    assert "ok" in payload
