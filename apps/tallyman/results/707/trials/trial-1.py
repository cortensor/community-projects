#!/usr/bin/env python3
"""Release acceptance probe for openminion issue #707 / fix PR #818.

The /model setup selection prompt must carry the provider list inside the
overlay prompt (the overlay owns the screen), and the redacted connection
review must be buffered into the confirmation overlay before save/cancel.
"""
from __future__ import annotations

import asyncio
import importlib.metadata
import importlib.util
import inspect
import io
import json
import platform
import re
import sys
import types

SECRET = "sk-probe-secret-0123456789"


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    rec = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed).replace("\n", " | ")[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(rec, ensure_ascii=False), flush=True)


# --------------------------------------------------------------------------- #
# package surface
# --------------------------------------------------------------------------- #
import openminion.cli.interactive.terminal.shell.model_setup as ms
from openminion.services.bootstrap.provider_setup import ProviderSetupMissingCredential
from rich.console import Console


def _discover_presets():
    """Real catalog presets so the menu check is not self-fulfilling."""
    try:
        import openminion.modules.llm.setup_catalog as catalog
    except Exception:
        return (), "catalog-import-failed"
    names = list(getattr(catalog, "__all__", []) or [])
    if not names:
        names = [n for n in dir(catalog) if not n.startswith("_")]
    ordered = [n for n in names if "first" in n or "screen" in n]
    ordered += [n for n in names if n not in ordered]
    for name in ordered:
        obj = getattr(catalog, name, None)
        if not callable(obj):
            continue
        try:
            res = obj()
        except Exception:
            continue
        if isinstance(res, (tuple, list)) and res:
            first = res[0]
            if hasattr(first, "display_label") and hasattr(first, "api_format_label"):
                return tuple(res), name
    return (), "catalog-scan-empty"


PRESETS, PRESET_SOURCE = _discover_presets()


class _FallbackPreset:
    def __init__(self, index):
        self.display_label = "Probe Provider %d" % index
        self.api_format_label = "openai"
        self.preset_id = "probe-%d" % index


if not PRESETS:
    PRESETS = tuple(_FallbackPreset(i) for i in range(1, 4))


# --------------------------------------------------------------------------- #
# fakes
# --------------------------------------------------------------------------- #
class _Preview:
    def __init__(self, **fields):
        self.__dict__.update(fields)

    def __getattr__(self, name):
        return ""


def _attr_for(preset, name):
    value = getattr(preset, name, None) if preset is not None else None
    if value:
        return value
    return "probe"


def _missing_credential(preset):
    attempts = []
    try:
        sig = inspect.signature(ProviderSetupMissingCredential)
        required = [
            n
            for n, p in sig.parameters.items()
            if p.default is inspect.Parameter.empty
            and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
        ]
        attempts.append([_attr_for(preset, n) for n in required])
    except Exception:
        pass
    attempts.append([preset])
    attempts.append([])
    attempts.append([str(_attr_for(preset, "preset_id"))])
    for args in attempts:
        try:
            return ProviderSetupMissingCredential(*args)
        except TypeError:
            continue
    exc = ProviderSetupMissingCredential.__new__(ProviderSetupMissingCredential)
    Exception.__init__(exc, "probe: missing credential")
    for name in (
        "preset_id",
        "preset",
        "display_label",
        "connection_id",
        "credential_env",
        "env_var",
        "provider",
    ):
        try:
            setattr(exc, name, _attr_for(preset, name))
        except Exception:
            pass
    return exc


def _pick(kwargs, names, default=""):
    for name in names:
        if name in kwargs and kwargs[name] not in (None, ""):
            return kwargs[name]
    return default


class _FakeRuntime:
    def __init__(self):
        self.presets = tuple(PRESETS)
        self.build_calls = []
        self.apply_calls = []
        self.unknown_calls = []
        self.current_default = "existing-agent-default"

    def model_setup_presets(self):
        return self.presets

    def build_model_setup(self, *args, **kwargs):
        self.build_calls.append({"args": args, "kwargs": kwargs})
        if len(self.build_calls) == 1:
            # first build attempt: the preset still needs a credential
            raise _missing_credential(self.presets[0] if self.presets else None)
        model = _pick(kwargs, ("model", "model_id"), "probe-model")
        base_url = _pick(kwargs, ("base_url", "url"), "")
        return _Preview(
            display_label="Probe Provider",
            connection_id="probe-connection-1",
            model=model,
            base_url=base_url,
            credential="env:PROBE_API_KEY (redacted)",
            config_path="probe-config.toml",
            preset_id="probe",
        )

    def apply_model_setup(self, result):
        self.apply_calls.append(result)
        return types.SimpleNamespace(
            model="probe-model", connection_id="probe-connection-1"
        )

    def __getattr__(self, name):
        def _unknown(*args, **kwargs):
            self.unknown_calls.append(name)
            return None

        return _unknown


class _FakeOverlay:
    def __init__(self, selection, confirm):
        self.selection_queue = list(selection)
        self.confirm_answer = confirm
        self.prompt_texts = []
        self.confirm_texts = []
        self.secret_flags = []
        self.calls = []

    async def present_prompt_async(self, prompt, *, secret=False):
        self.prompt_texts.append(prompt)
        self.secret_flags.append(bool(secret))
        self.calls.append(("prompt", prompt))
        return self._answer(prompt)

    async def present_confirm_async(self, prompt, *, default=False):
        self.confirm_texts.append(prompt)
        self.calls.append(("confirm", prompt))
        return bool(self.confirm_answer)

    def _answer(self, prompt):
        low = prompt.lower()
        if "number or id" in low:
            if self.selection_queue:
                return self.selection_queue.pop(0)
            return "1"
        if "api key" in low:
            return SECRET
        if "connection id" in low:
            return "probe-connection-1"
        if "base url" in low:
            return ""
        if "model" in low:
            found = re.search(r"\[([^\]]+)\]", prompt)
            return found.group(1) if found else "probe-model"
        return ""

    def __getattr__(self, name):
        async def _unknown(*args, **kwargs):
            self.calls.append((name, args[0] if args else None))
            return None

        return _unknown


def _flow(selection, confirm):
    runtime = _FakeRuntime()
    overlay = _FakeOverlay(selection, confirm)
    buf = io.StringIO()
    console = Console(
        file=buf, width=200, highlight=False, no_color=True, soft_wrap=True
    )
    return runtime, overlay, console, buf


def _run(runtime, overlay, console, timeout=25):
    sig = inspect.signature(ms.handle_model_setup)
    kwargs = {}
    for name, param in sig.parameters.items():
        if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue
        if name == "runtime":
            kwargs[name] = runtime
        elif name == "console":
            kwargs[name] = console
        elif name == "overlay":
            kwargs[name] = overlay
        else:
            kwargs[name] = None
    result = ms.handle_model_setup(**kwargs)
    if inspect.isawaitable(result):

        async def _awaited():
            return await asyncio.wait_for(result, timeout=timeout)

        result = asyncio.run(_awaited())
    return result


def _selection_prompts(overlay):
    return [p for p in overlay.prompt_texts if "number or id" in p.lower()]


def _menu_ok(prompt, presets):
    if not prompt:
        return False, ["no selection prompt"]
    problems = []
    if "Add a model connection" not in prompt:
        problems.append("heading missing")
    if "(%d available)" % len(presets) not in prompt:
        problems.append("count missing")
    for index, preset in enumerate(presets, start=1):
        line = "  %d. %s (%s)" % (index, preset.display_label, preset.api_format_label)
        if line not in prompt:
            problems.append("preset %d missing" % index)
    if not prompt.rstrip().endswith("Connection number or id:"):
        problems.append("trailing prompt text changed")
    return (not problems), problems


# --------------------------------------------------------------------------- #
# checks
# --------------------------------------------------------------------------- #
def check_c1():
    runtime, overlay, console, buf = _flow(["1"], True)
    _run(runtime, overlay, console)
    confirm = "\n".join(overlay.confirm_texts)
    required = [
        "Review",
        "Connection:",
        "Model:",
        "Base URL:",
        "Credential:",
        "Config:",
        "Current agent default: unchanged",
    ]
    missing = [item for item in required if item not in confirm]
    ok = bool(overlay.confirm_texts) and not missing
    emit(
        "c1",
        "The /model setup confirmation overlay carries the redacted connection review details (connection, model, base url, credential, config, unchanged current default) before the user saves.",
        ok,
        "confirm_overlay=%r missing=%s" % (confirm[:180], missing),
        bug_specific=True,
    )


def check_c2():
    runtime, overlay, console, buf = _flow(["1"], True)
    _run(runtime, overlay, console)
    prompts = _selection_prompts(overlay)
    prompt = prompts[0] if prompts else ""
    ok, problems = _menu_ok(prompt, PRESETS)
    emit(
        "c2",
        "The /model setup selection prompt carries the provider list itself: the heading, every numbered preset and the trailing 'Connection number or id:' text.",
        ok,
        "presets=%d source=%s problems=%s prompt_head=%r"
        % (len(PRESETS), PRESET_SOURCE, problems, prompt[:110]),
    )


def check_c3():
    runtime, overlay, console, buf = _flow(["999", "1"], True)
    _run(runtime, overlay, console)
    prompts = _selection_prompts(overlay)
    same = len(prompts) >= 2 and prompts[0] == prompts[1]
    ok, problems = _menu_ok(prompts[1] if len(prompts) > 1 else "", PRESETS)
    console_out = buf.getvalue()
    emit(
        "c3",
        "A rejected connection number re-prompts with the identical full provider menu instead of a bare prompt.",
        bool(same and ok),
        "selection_prompts=%d identical=%s problems=%s console=%r"
        % (len(prompts), same, problems, console_out[:90]),
    )


def check_c4():
    runtime, overlay, console, buf = _flow(["1"], False)
    _run(runtime, overlay, console)
    console_out = buf.getvalue()
    ok = not runtime.apply_calls and "cancel" in console_out.lower()
    emit(
        "c4",
        "Cancelling the /model setup confirmation saves nothing: no connection is applied and the cancellation is reported.",
        ok,
        "apply_calls=%d console=%r" % (len(runtime.apply_calls), console_out[:150]),
    )


def check_c5():
    runtime, overlay, console, buf = _flow(["1"], True)
    _run(runtime, overlay, console)
    surfaces = list(overlay.prompt_texts) + list(overlay.confirm_texts)
    console_out = buf.getvalue()
    leaked = [s for s in surfaces if SECRET in s]
    leaked.append("console" if SECRET in console_out else "")
    leaked = [item for item in leaked if item]
    key_prompts = [
        (p, s)
        for p, s in zip(overlay.prompt_texts, overlay.secret_flags)
        if "api key" in p.lower()
    ]
    secret_flagged = any(flag for _, flag in key_prompts)
    sent_to_build = any(SECRET in repr(call) for call in runtime.build_calls)
    ok = not leaked and secret_flagged and sent_to_build
    emit(
        "c5",
        "The API key entered during /model setup is requested as a secret and never appears in any overlay prompt or console output.",
        ok,
        "leaked=%s secret_prompt=%s key_reached_build=%s"
        % (leaked, secret_flagged, sent_to_build),
    )


def check_c6():
    runtime, overlay, console, buf = _flow(["1"], True)
    _run(runtime, overlay, console)
    switches = [
        name
        for name in runtime.unknown_calls
        if "default" in name or "switch" in name or "activate" in name
    ]
    ok = (
        len(runtime.apply_calls) == 1
        and runtime.current_default == "existing-agent-default"
        and not switches
    )
    emit(
        "c6",
        "A confirmed /model setup applies exactly one new connection and leaves the current agent default unchanged.",
        ok,
        "apply_calls=%d current_default=%r default_switch_calls=%s"
        % (len(runtime.apply_calls), runtime.current_default, switches),
    )


def check_c7():
    from openminion.cli.interactive.terminal.overlays import TerminalOverlayPresenter

    src = inspect.getsource(TerminalOverlayPresenter.present_permission_picker_async)
    numbered = (
        "enumerate(" in src
        or "menu" in src.lower()
        or bool(re.search(r"\{\w+\}\.\s", src))
    )
    emit(
        "c7",
        "The sibling permission picker still builds its numbered menu into the overlay prompt (permission neighbour preserved).",
        bool(numbered),
        "source_head=%r" % src[:160],
    )


def check_c8():
    version = importlib.metadata.version("openminion")
    src = inspect.getsource(ms)
    markers = [
        "_save_confirm_prompt",
        "Connection number or id",
        "Current agent default: unchanged",
    ]
    present = [m for m in markers if m in src]
    ok = version.startswith("0.1.24") and len(present) == len(markers)
    emit(
        "c8",
        "The installed openminion package is the fixing release and its installed model_setup module carries the delivered fix.",
        ok,
        "installed_version=%s delivered_markers=%s" % (version, present),
    )


def check_c9():
    ptk = importlib.util.find_spec("prompt_toolkit") is not None
    info = "os=%s release=%s python=%s TERM=%s WT_SESSION=%s prompt_toolkit=%s" % (
        platform.system(),
        platform.release(),
        sys.version.split()[0],
        os.environ.get("TERM"),
        "yes" if os.environ.get("WT_SESSION") else "no",
        "yes" if ptk else "no",
    )
    emit(
        "c9",
        "The installed terminal/platform binding used by the overlay renderer is recorded for the acceptance report.",
        bool(ptk and platform.system()),
        info,
    )


def check_c10():
    first = _flow(["1"], True)
    _run(*first[:3])
    second = _flow(["1"], True)
    _run(*second[:3])
    p1 = _selection_prompts(first[1])
    p2 = _selection_prompts(second[1])
    ok1, problems1 = _menu_ok(p1[0] if p1 else "", PRESETS)
    ok2, problems2 = _menu_ok(p2[0] if p2 else "", PRESETS)
    same = bool(p1) and bool(p2) and p1[0] == p2[0]
    emit(
        "c10",
        "A repeated /model setup invocation presents the same complete provider menu (replay neighbour preserved).",
        bool(ok1 and ok2 and same),
        "run1=%s run2=%s identical=%s" % (problems1, problems2, same),
    )


def check_c11():
    runtime, overlay, console, buf = _flow(["1"], True)
    _run(runtime, overlay, console)
    confirm = "\n".join(overlay.confirm_texts)
    ok = bool(confirm) and "save" in confirm.lower()
    emit(
        "c11",
        "The confirmation overlay still asks the explicit save question after showing the review details.",
        ok,
        "confirm_overlay=%r" % confirm[:180],
    )


def main():
    checks = [
        check_c1,
        check_c2,
        check_c3,
        check_c4,
        check_c5,
        check_c6,
        check_c7,
        check_c8,
        check_c9,
        check_c10,
        check_c11,
    ]
    for check in checks:
        try:
            check()
        except Exception as exc:  # noqa: BLE001 - probe must keep going
            emit(
                check.__name__.replace("check_", "c"),
                "probe check %s" % check.__name__,
                False,
                "exception: %s: %s" % (type(exc).__name__, exc),
            )
    print("DONE", flush=True)


import os  # noqa: E402  (kept after helpers for readability)

main()
