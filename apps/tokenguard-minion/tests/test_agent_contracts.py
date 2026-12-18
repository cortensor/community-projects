"""SDK-contract regressions for openminion==0.1.21 (offline, no network).

1. The runtime invokes approval callbacks with FOUR positional arguments
   (tool_name, args, approval_id, policy_facts) — see
   openminion.modules.brain.adapters.tool.policy_authorization
   .invoke_inline_approval_callback. TokenGuard's publisher callback must
   accept that call in every mode; with a 3-parameter signature the runtime
   turned every gated save_brief into a POLICY_DENIED error envelope, so
   the default --auto-approve ask flow never prompted and never saved.
2. With no agents.json configured, the SDK raises ConfigManagerError from
   deep inside the first Agent run. The CLI must report that as a clean
   exit-1 with setup hints (the documented provider-failure code), not a
   traceback.
"""

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tokenguard.agent import make_approval_callback

POLICY_FACTS = {"tool_name": "save_brief", "reason_code": "confirmation_required"}


class TestApprovalCallbackContract(unittest.TestCase):
    def test_runtime_invoker_yes_and_no(self):
        try:
            from openminion.modules.brain.adapters.tool.policy_authorization import (
                invoke_inline_approval_callback,
            )
        except ImportError:
            self.skipTest("runtime approval invoker not importable in this SDK build")
        yes = invoke_inline_approval_callback(
            make_approval_callback("yes"),
            policy_ctl=None,
            tool_name="save_brief",
            args={"filename": "brief-x.md", "content": "..."},
            approval_id="test-yes",
        )
        no = invoke_inline_approval_callback(
            make_approval_callback("no"),
            policy_ctl=None,
            tool_name="save_brief",
            args={"filename": "brief-x.md", "content": "..."},
            approval_id="test-no",
        )
        self.assertTrue(yes)
        self.assertFalse(no)

    def test_four_arg_call_ask_mode_prompts(self):
        cb = make_approval_callback("ask")
        with mock.patch("builtins.input", return_value="y"):
            self.assertTrue(cb("save_brief", {"filename": "b.md"}, "id-1", POLICY_FACTS))
        with mock.patch("builtins.input", return_value="n"):
            self.assertFalse(cb("save_brief", {"filename": "b.md"}, "id-2", POLICY_FACTS))
        with mock.patch("builtins.input", side_effect=EOFError):
            self.assertFalse(cb("save_brief", {"filename": "b.md"}, "id-3", POLICY_FACTS))

    def test_unexpected_tool_denied_in_all_modes(self):
        for mode in ("yes", "no", "ask"):
            cb = make_approval_callback(mode)
            self.assertFalse(cb("some_other_tool", {}, "id-x", POLICY_FACTS))


class TestCliConfigError(unittest.TestCase):
    def test_missing_config_exits_1_with_setup_hint(self):
        try:
            from openminion.base.config.manager import ConfigManagerError
        except ImportError:
            self.skipTest("ConfigManagerError not importable in this SDK build")
        from tokenguard import cli

        argv = ["cli.py", "bsc", "0x55d398326f99059fF775485246999027B3197955", "--auto-approve", "yes"]
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"TOKENGUARD_OUT_DIR": tmp}), \
                mock.patch.object(sys, "argv", argv), \
                mock.patch.object(
                    cli, "run_check",
                    side_effect=ConfigManagerError("config file not found: x/.openminion/agents.json"),
                ), \
                redirect_stderr(stderr):
            code = cli.main()
        self.assertEqual(code, 1)
        self.assertIn("no OpenMinion agent configured", stderr.getvalue())
        self.assertIn("openminion setup", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
