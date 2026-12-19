from dryundo.approvals import ApprovalBridge


def test_timeout_denies():
    bridge = ApprovalBridge(timeout_seconds=0.2)
    assert bridge.wait_for_decision("apply_migration", {"project_id": "p"}, "a1") is False
    assert bridge.snapshot("a1")["decision"] == "deny"


def test_only_apply_migration_can_be_approved():
    bridge = ApprovalBridge(timeout_seconds=1)
    assert bridge.wait_for_decision("inspect_schema", {}, "a2") is False


def test_approve_unblocks():
    import threading

    bridge = ApprovalBridge(timeout_seconds=2)
    result = {}

    def wait():
        result["ok"] = bridge.wait_for_decision(
            "apply_migration", {"migration_id": "m1"}, "a3"
        )

    thread = threading.Thread(target=wait)
    thread.start()
    assert bridge.decide("a3", "approve") is True
    thread.join(timeout=2)
    assert result["ok"] is True
