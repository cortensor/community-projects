"""Probe an OpenMinion llmctl configuration and verify explicit provider constraints."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.parse import urlsplit

import yaml
from openminion.base.config.env import resolve_environment_config
from openminion.modules.llm import LLMCTL
from openminion.modules.llm.config import load_config

VERSION = "0.1.0"
SDK = version("openminion")
FIELDS = ("temperature", "top_p", "max_output_tokens")
DETAILS = ("provider", "url", "status_code", "upstream_code", "upstream_message",
           "upstream_type", "upstream_param", "request_id")
REQUIREMENT = r"(?P<requirement>(?:must be|only supports)\s+(?P<num>-?\d+(?:\.\d+)?))"
NAMED = re.compile(
    r"(?:(?:Unsupported value|Invalid value)\s*:?\s*)?"
    r"""(?P<quote>['"`]?)(?P<name>[a-z_][a-z0-9_-]*)(?P=quote)\s+"""
    + REQUIREMENT + r"[.!]?", re.I)
SDK_KEY_ENVS = """
    OPENAI_API_KEY ANTHROPIC_API_KEY OPENROUTER_API_KEY GROQ_API_KEY CEREBRAS_API_KEY
    OLLAMA_API_KEY CORTENSOR_API_KEY OPENAI_COMPATIBLE_API_KEY MINIMAX_API_KEY
    MOONSHOT_API_KEY ZAI_API_KEY DEEPSEEK_API_KEY DASHSCOPE_API_KEY GEMINI_API_KEY
    XAI_API_KEY MISTRAL_API_KEY TOGETHER_API_KEY ANTHROPIC_COMPATIBLE_API_KEY
""".split()


def sanitize_url(url, *, reject_userinfo=False):
    try:
        parts = urlsplit(url)
        port = parts.port  # urlsplit defers port validation until access.
    except ValueError:
        return "[invalid url]"
    if (parts.scheme not in ("http", "https") or not parts.hostname
            or re.search(r"\s", url) or parts.netloc.count("@") > 1
            or any("@" in part for part in (parts.path, parts.query, parts.fragment))
            or (reject_userinfo and (parts.username is not None or parts.password is not None))):
        return "[invalid url]"
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    if port is not None:
        host += f":{port}"
    return parts._replace(netloc=host, query="", fragment="").geturl()


def normalize(name):
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).replace("-", "_").lower()


def simple_constraint(text, param):
    # At the SDK's truncation limit a qualifying clause may be missing.
    if len(text) >= 512:
        return None
    text = re.sub(r"^[a-z_]+ request failed with HTTP \d{3}:\s*", "", text.strip(), flags=re.I)
    match = NAMED.fullmatch(text)
    if match:
        return match if normalize(match["name"]) == param else None
    return re.fullmatch(REQUIREMENT + r"[.!]?", text, re.I)


def classify_failure(result):
    diagnosis = dict(parameter=None, observed=None, required=None, retryable=False,
                     remediable=False, basis="")

    def finding(kind, summary):
        return {**diagnosis, "class": kind, "summary": summary}

    if result.get("ok"):
        return finding("ok", "No incompatibility detected.")
    err = result.get("error") or {}
    details = err.get("details") or {}
    status = details.get("status_code")
    code = details.get("upstream_code")
    param = details.get("upstream_param")
    upstream = details.get("upstream_message") or ""
    text = upstream if upstream.strip() else (err.get("message") or "")
    basis = f"HTTP {status}" if status else err.get("code") or "Request failed"
    diagnosis["basis"] = basis
    if (err.get("code") == "AUTH_ERROR" or status in (401, 403)
            or code in ("invalid_api_key", "authentication_error")):
        return finding("auth_error", "The provider denied access.")
    if (err.get("code") in ("TIMEOUT", "TurnTimeoutError", "TimeoutError", "ReadTimeout")
            or status in (408, 504) or "timed out" in text.lower() or "timeout" in text.lower()):
        diagnosis["retryable"] = True
        return finding("timeout", "The request timed out.")
    if param in FIELDS:
        match = simple_constraint(text, param)
        if match and math.isfinite(required := float(match["num"])):
            observed = result.get("generation_defaults", {}).get(param)
            diagnosis.update(parameter=param, observed=observed, required=required,
                             remediable=param in ("temperature", "top_p"),
                             basis=f'{basis} · upstream_param={param} · "{match["requirement"]}"')
            current = f"{param} = {observed}" if observed is not None else f"{param} is unset"
            return finding("parameter_constraint",
                           f"{current}, but the provider requires {param} = {required:g}")
    if status == 404 or code in ("model_not_found", "not_found"):
        return finding("model_not_found", "The requested model or endpoint was not found.")
    if status == 400:
        return finding("unknown_400", "The provider rejected the request.")
    return finding("provider_error", "The provider call failed.")


def probe(path, args, runtime_key):
    try:
        ctl = LLMCTL.from_config(path)
        if runtime_key:
            # A standalone llmctl client only reads process credentials.
            provider, key = runtime_key
            block = ctl.config.providers[provider]
            if not str(getattr(block, "api_key", "") or "").strip():
                block.api_key = key
        client = ctl.client(args.agent)
        resp = client.complete([{"role": "user", "content": args.prompt}],
                               max_output_tokens=args.max_output_tokens)
        result = dict(ok=resp.ok, latency_ms=resp.latency_ms,
                      response_excerpt=resp.output_text or "")
        for field in ("provider", "model"):
            if value := getattr(resp, field, None):
                result[field] = value
        if resp.error:
            err = resp.error
            raw = err.details or {}
            details = {k: raw[k] for k in DETAILS if k in raw and
                       isinstance(raw[k], (str, int, type(None)))}
            if details.get("url"):
                details["url"] = sanitize_url(details["url"])
            result["error"] = dict(code=err.code, message=err.message, details=details)
        return result
    except Exception as exc:
        return dict(ok=False, error=dict(code=type(exc).__name__, message=str(exc), details={}))


def remediate(path, args, diagnosis, runtime_key):
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    param, value = diagnosis["parameter"], diagnosis["required"]
    changed = []

    def change(defaults, prefix):
        changed.append({"path": f"{prefix}.generation_defaults.{param}",
                        "from": defaults.get(param), "to": value})
        defaults[param] = value

    change(data.setdefault("llmctl", {}).setdefault("generation_defaults", {}), "llmctl")
    agent = data["agents"][args.agent].get("generation_defaults", {})
    if agent.get(param) is not None:
        change(agent, f"agents.{args.agent}")
    with TemporaryDirectory() as directory:
        fixed = Path(directory) / "llmctl.fixed.yaml"
        fixed.write_text(yaml.safe_dump(data), encoding="utf-8")
        retry = probe(fixed, args, runtime_key)
    return dict(attempted=True, changed=changed, retry=retry,
                verified=bool(retry["ok"] and retry["response_excerpt"].strip()))


def describe(result):
    if result["ok"]:
        line = f'PASS · {json.dumps(result["response_excerpt"], ensure_ascii=False)}'
    else:
        status = result["error"]["details"].get("status_code")
        line = f"FAIL · HTTP {status}" if status else "FAIL"
    if result.get("latency_ms") is not None:
        line += f' · {result["latency_ms"]} ms'
    return line


def process_credentials(names):
    for key, value in os.environ.items():
        if key.strip() in names and value.strip():
            yield value


def collect_secrets(obj, secrets, provider_env=None):
    names = set(SDK_KEY_ENVS)
    if provider_env:
        names.add(provider_env.strip())
    environments = []

    def remember(value):
        if isinstance(value, str) and len(value.strip()) >= 8:
            secrets.update((value, value.strip()))

    def visit(item):
        if isinstance(item, dict):
            if item.get("api_key") is not None:
                remember(str(item["api_key"]))
            if isinstance(item.get("api_key_env"), str):
                names.add(item["api_key_env"].strip())
            if isinstance(item.get("env"), dict):
                environments.append(item["env"])
            for child in item.values():
                visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)

    visit(obj)
    for env in environments:
        for name, value in env.items():
            name = str(name).strip()
            if name in names or re.search("key|token|secret|password|credential", name, re.I):
                names.add(name)
                remember(str(value))
    for value in process_credentials(names):
        remember(value)


def audit(args, secrets, snapshot, environment):
    path = Path(args.config).expanduser()
    if not path.is_file():
        raise ValueError(f"Config not found: {args.config}")
    original = path.read_bytes()
    digest = hashlib.sha256(original).hexdigest()
    snapshot.write_bytes(original)
    try:
        cfg = load_config(snapshot)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML: {exc.problem}") from None
    except Exception as exc:
        # Validation errors can include the entire input, including inline credentials.
        if hasattr(exc, "errors"):
            issue = exc.errors(include_input=False)[0]
            raise ValueError(f"Invalid config at {issue['loc']}: {issue['msg']}") from None
        raise ValueError(str(exc).splitlines()[0]) from None

    profile = cfg.agents.get(args.agent)
    if not profile:
        raise ValueError(f"Unknown agent: {args.agent}")
    if cfg.llmctl.routing_defaults is not None or profile.routing is not None:
        raise ValueError("Routing is not supported by this diagnostic because it could send "
                         "the request to a different model")
    name = profile.default_provider or cfg.llmctl.default_provider
    provider = cfg.providers.get(name)
    if not provider:
        raise ValueError(f"Unknown provider: {name}")
    url = sanitize_url(provider.base_url or "", reject_userinfo=True)
    if url == "[invalid url]":
        raise ValueError("base_url must be an http(s) URL without embedded credentials")
    if "?" in provider.base_url or "#" in provider.base_url:
        raise ValueError("base_url must not contain a query or fragment")
    model = profile.default_model or cfg.llmctl.default_model
    if not model:
        raise ValueError(f"Missing model: set llmctl.default_model or agents.{args.agent}.default_model")
    env = (provider.api_key_env or "").strip()
    key_present = bool(environment.get(env))
    collect_secrets(cfg.model_dump(), secrets)
    inline = bool(str(getattr(provider, "api_key", "") or "").strip())
    defaults = cfg.llmctl.generation_defaults.model_dump(include=set(FIELDS), exclude_none=True)
    overrides = profile.generation_defaults.model_dump(include=set(FIELDS), exclude_none=True)
    budget = profile.budgets.max_output_tokens
    effective = args.max_output_tokens
    if budget is not None:
        if budget <= 0:
            raise ValueError(f"agents.{args.agent}.budgets.max_output_tokens must be positive")
        effective = min(effective, budget)
    config = dict(path=args.config, sha256=digest, agent=args.agent, provider=name, model=model,
                  effective_max_output_tokens=effective,
                  base_url=url, api_key_env=env,
                  api_key_present=key_present or inline, generation_defaults=defaults)
    if overrides:
        config["agent_generation_defaults"] = overrides
    if env and not config["api_key_present"]:
        raise ValueError(f"provider credential missing: set {env}")
    return config


def check_original(report, *, display):
    config = report["config"]
    fix = report["remediation"]
    try:
        current = Path(config["path"]).expanduser().read_bytes()
        unchanged = hashlib.sha256(current).hexdigest() == config["sha256"]
    except OSError:
        unchanged = False
    if not unchanged:
        report["status"] = "unresolved"
        report["diagnosis"]["warning"] = "configuration changed during diagnosis"
        print("WARNING: Original configuration changed or is unavailable!", file=sys.stderr)
    if fix:
        fix["original_config_unchanged"] = fix.get("original_config_unchanged", True) and unchanged
        fix["verified"] &= unchanged
        if display:
            print("  verified ", "yes" if fix["verified"] else "no")
    if display and unchanged and (not fix or fix["original_config_unchanged"]):
        print(f'\nOriginal configuration unchanged (sha256 {config["sha256"][:12]}).')


def diagnose(args, config, redact, snapshot, environment):
    digest = config["sha256"]
    defaults = config["generation_defaults"]
    overrides = config.get("agent_generation_defaults", {})
    env = config["api_key_env"]
    key = environment.get(env)
    runtime_key = None
    if key and not resolve_environment_config().get(env):
        runtime_key = (config["provider"], key)

    def show(label, value="", suffix=""):
        if not args.quiet:
            print(redact(f"{label:<12}{value}".rstrip()) + suffix)

    show(f"MINIONDOCTOR {VERSION} · OpenMinion {SDK}")
    show("Config", args.config, f"  (sha256 {digest[:12]})")
    show("Agent", args.agent)
    show("Provider", f"{config['provider']} · {config['model']} · {config['base_url']}")
    show("Auth", f"{env} = {'set' if key else 'missing'}" if env else
         ("inline key set" if config["api_key_present"] else "no key configured"))
    settings = f"temperature {defaults.get('temperature', 'unset')}"
    if "temperature" in overrides:
        settings += f" · agent temperature {overrides['temperature']}"
    show("Settings", settings)

    baseline = probe(snapshot, args, runtime_key)
    show("")
    show("BASELINE", describe(redact(baseline)))
    if not baseline["ok"]:
        err = baseline["error"]
        show("  error", f"{err['code']} · {err['message']}")
        details = err["details"]
        fields = [prefix + str(details[k]) for k, prefix in
                  (("upstream_code", ""), ("upstream_param", "param="), ("request_id", "request_id="))
                  if details.get(k)]
        if fields:
            show("  upstream", " · ".join(fields))
    observed = {**defaults, **overrides, "max_output_tokens": config["effective_max_output_tokens"]}
    diagnosis = classify_failure({**baseline, "generation_defaults": observed})
    param = diagnosis["parameter"]
    already_set = (diagnosis["class"] == "parameter_constraint" and diagnosis["observed"] is not None
                   and float(diagnosis["observed"]) == diagnosis["required"])
    if already_set:
        diagnosis["remediable"] = False
        diagnosis["summary"] += (f" (the configuration already sets {param} = {diagnosis['required']:g}; "
                                 "the provider still rejected it)")
    fix = None
    status = "ok" if baseline["ok"] else "unresolved"
    if not baseline["ok"]:
        show("\nDIAGNOSIS")
        show("  class", diagnosis["class"])
        show("  finding", diagnosis["summary"])
        show("  basis", diagnosis["basis"])
    if already_set:
        show("  note", f"not auto-remediated: configured {param} already equals the required value")
    elif param == "max_output_tokens":
        show("  note", "not auto-remediated: the probe always passes an explicit max_output_tokens override")
    if diagnosis["remediable"] and not args.no_fix:
        show("\nREMEDIATION (temporary copy)")
        fix = remediate(snapshot, args, diagnosis, runtime_key)
        for edit in fix["changed"]:
            show("  change", f"{edit['path']}: {edit['from']} -> {edit['to']}")
        show("  retry", describe(redact(fix["retry"])))

    for response in [baseline] + ([fix["retry"]] if fix else []):
        if any(response.get(k) and response[k] != config[k] for k in ("provider", "model")):
            diagnosis["warning"] = "SDK response provider or model differs from configuration."
            show("  warning", diagnosis["warning"])
            status = "unresolved"
            if baseline["ok"]:
                diagnosis["summary"] = "The configured provider and model could not be verified."
            if fix:
                fix["verified"] = False
            break
    if baseline["ok"]:
        show(diagnosis["summary"])
    if fix and fix["verified"]:
        status = "remediated"
    report = dict(tool=dict(name="miniondoctor", version=VERSION),
                  generated_at=datetime.now(timezone.utc).isoformat(), openminion_version=SDK,
                  status=status, config=config, baseline=baseline, diagnosis=diagnosis,
                  remediation=fix)
    check_original(report, display=not args.quiet and args.agent_config is None)
    return report


def agent_environment(data):
    runtime_env = {}
    for parent in (data, data.get("system")):
        if not isinstance(parent, dict):
            continue
        runtime = parent.get("runtime", {})
        if not isinstance(runtime, dict) or not isinstance(runtime.get("env", {}), dict):
            raise ValueError("Invalid agent config: expected runtime and runtime.env objects")
        runtime_env.update(runtime.get("env", {}))
    return resolve_environment_config(runtime_env=runtime_env)


def prepare_agent_config(original, directory, agent, secrets, provider_env=None):
    data = json.loads(original)
    if not isinstance(data, dict) or not isinstance(data.get("agents"), dict):
        raise ValueError("Invalid agent config: expected an agents object")
    if not isinstance(data["agents"].get(agent), dict):
        raise ValueError(f"Unknown agent in agent config: {agent}")
    collect_secrets(data, secrets, provider_env)
    runtime = data.setdefault("runtime", {})
    if not isinstance(runtime, dict):
        raise ValueError("Invalid agent config: expected a runtime object")
    system = data.get("system")
    override = system.get("runtime") if isinstance(system, dict) else None
    for section in (runtime, override):
        if isinstance(section, dict):
            section.update(memory_root_path="", session_archive_root_path="")
    identity = data.setdefault("identity", {})
    if not isinstance(identity, dict):
        raise ValueError("Invalid agent config: expected an identity object")
    identity.update(db_path="", bundle_root="", root="")
    if "self_improvement" in data:
        notes = data["self_improvement"]
        if not isinstance(notes, dict):
            raise ValueError("Invalid agent config: expected a self_improvement object")
        notes["notes_path"] = ""
    storage = data.setdefault("storage", {})
    if not isinstance(storage, dict):
        raise ValueError("Invalid agent config: expected a storage object")
    environment = agent_environment(data)
    backend = environment.get("OPENMINION_STORAGE_BACKEND") or storage.get("backend", "sqlite")
    if backend != "sqlite":
        raise ValueError("agent mode supports only the sqlite storage backend")
    if environment.get("OPENMINION_STORAGE_POSTGRES_URL") or storage.get("postgres_url"):
        raise ValueError("agent mode supports only sqlite storage; storage.postgres_url is set")
    home = Path(directory).resolve() / ".openminion"
    state = home / "state"
    state.mkdir(parents=True)
    storage.update(backend="sqlite", postgres_url="", path=str(state / "openminion.db"))
    target = home / "agents.json"
    target.write_text(json.dumps(data), encoding="utf-8")
    return target


@contextmanager
def agent_roots(data_root):
    identity = data_root / "identity"
    roots = {"OPENMINION_HOME": str(data_root.parent), "OPENMINION_DATA_ROOT": str(data_root),
             "OPENMINION_IDENTITY_ROOT": str(identity),
             "OPENMINION_IDENTITY_DB": str(identity / "identity.db")}
    previous = {k: v for k, v in os.environ.items() if k.strip() in roots}
    try:
        for key in previous:
            del os.environ[key]
        os.environ.update(roots)
        yield
    finally:
        for key in list(os.environ):
            if key.strip() in roots:
                del os.environ[key]
        os.environ.update(previous)


def interpret_turn(result, report):
    state = getattr(result, "run_state", None)
    reply = (getattr(result, "text", None) or "").strip()
    return dict(ok=bool(report and state == "completed" and reply), run_state=state,
                reply_excerpt=reply, session_id=getattr(result, "session_id", None))


def run_agent(args, secrets, redact, snapshot):
    source = Path(args.agent_config).expanduser()
    if not source.is_file():
        raise ValueError(f"Agent config not found: {source}")
    from openminion import Agent, tool

    original = source.read_bytes()
    digest = hashlib.sha256(original).hexdigest()
    data = json.loads(original)
    if not isinstance(data, dict):
        raise ValueError("Invalid agent config: expected an object")
    environment = agent_environment(data)
    config = audit(args, secrets, snapshot, environment)
    allowed = Path(args.config).expanduser().resolve()
    report = None

    @tool(name="miniondoctor_probe",
          description="Probe an OpenMinion llmctl YAML config: run one SDK call, classify the failure, "
                      "retry with a temporary minimal fix, and return the redacted JSON report.",
          min_scope="READ_ONLY", idempotent=True)
    def miniondoctor_probe(config_path: str) -> str:
        """Return the MinionDoctor JSON report (redacted) for one llmctl YAML path."""
        nonlocal report
        if Path(config_path).resolve() != allowed:
            raise ValueError("Tool path must match --config")
        if report is None:
            report = diagnose(args, config, redact, snapshot, environment)
        return json.dumps(redact(report), allow_nan=False)

    message = (f"Call miniondoctor_probe once with config_path={json.dumps(str(allowed))}. "
               "Reply in one line with the diagnosis class, any change and whether the retry passed.")
    if args.turn_prompt:
        message += " " + args.turn_prompt
    with TemporaryDirectory() as directory:
        temp_config = prepare_agent_config(original, directory, args.agent, secrets, config["api_key_env"])
        try:
            with agent_roots(temp_config.parent), Agent(
                instructions="Use miniondoctor_probe to diagnose the supplied configuration.",
                config_path=str(temp_config), agent_id=args.agent, tools=[miniondoctor_probe],
            ) as agent:
                result = agent.run(message, timeout_seconds=240)
        except Exception as exc:
            print(f"Agent reply failed ({type(exc).__name__}).", file=sys.stderr)
            result = None
        finally:
            if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
                raise ValueError("WARNING: Original agent config changed during turn!")
            print(f"Original agent config unchanged (sha256 {digest[:12]}).")

    if report is not None:
        check_original(report, display=True)
    raw = getattr(result, "raw", None) or {}
    turn = interpret_turn(result, report)
    display = redact(turn)
    print("\nAGENT")
    print("  turn     ", "PASS" if turn["ok"] else "FAIL")
    print("  run_state", display["run_state"])
    print("  agent    ", redact(args.agent))
    print("  reply    ", display["reply_excerpt"])
    for info in (getattr(result, "metadata", None), raw, getattr(result, "stats", None)):
        if isinstance(info, dict):
            calls = info.get("tool_calls", info.get("tool_call_count"))
            if isinstance(calls, (list, int)):
                turn["tool_calls"] = len(calls) if isinstance(calls, list) else calls
                print("  tool_calls", turn["tool_calls"])
                break
    if report is None:
        print("No miniondoctor_probe report returned.", file=sys.stderr)
        return None
    report["agent_turn"] = turn
    return report


def check_report_path(output, args):
    try:
        mode = output.stat(follow_symlinks=False).st_mode
    except FileNotFoundError:
        return
    if stat.S_ISLNK(mode):
        raise ValueError("Report path must not be a symlink")
    if not stat.S_ISREG(mode):
        raise ValueError("Report path must be a regular file")
    for source in (args.config, args.agent_config):
        if source:
            path = Path(source).expanduser()
            if output.resolve() == path.resolve() or output.samefile(path):
                raise ValueError("Report path must differ from config")


def main():
    parser = argparse.ArgumentParser(prog="miniondoctor")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    commands = parser.add_subparsers(required=True)
    cmd = commands.add_parser("diagnose")
    agent = commands.add_parser("agent")
    for sub in (cmd, agent):
        sub.add_argument("--config", required=True, help="llmctl YAML file")
        sub.add_argument("--agent", default="openminion")
        sub.add_argument("--json", metavar="PATH", help="write a redacted report")
    cmd.add_argument("--prompt", default="Reply with exactly: PONG")
    cmd.add_argument("--max-output-tokens", type=int, default=64)
    cmd.add_argument("--no-fix", action="store_true", help="skip the temporary retry")
    cmd.add_argument("--quiet", action="store_true", help="only print final status")
    cmd.set_defaults(agent_config=None)
    agent.add_argument("--agent-config", required=True, help="OpenMinion agents.json")
    agent.add_argument("--prompt", dest="turn_prompt", metavar="TEXT", help="append to agent instructions")
    agent.set_defaults(prompt="Reply with exactly: PONG", max_output_tokens=64, no_fix=False, quiet=False)
    args = parser.parse_args()
    secrets = set()

    def redact(value, field=None):
        if isinstance(value, dict):
            return {k: redact(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [redact(item) for item in value]
        if isinstance(value, str) and field not in ("status", "sha256"):
            for secret in sorted(secrets, key=len, reverse=True):
                value = value.replace(secret, "[REDACTED]")
            if field in ("response_excerpt", "reply_excerpt"):
                return value[:200]
        return value

    try:
        if args.max_output_tokens < 1:
            raise ValueError("--max-output-tokens must be positive")
        output = Path(args.json).expanduser() if args.json else None
        if output:
            check_report_path(output, args)
        with TemporaryDirectory() as directory:
            snapshot = Path(directory) / "config.snapshot.yaml"
            if args.agent_config is not None:
                report = run_agent(args, secrets, redact, snapshot)
                if report is None:
                    return 1
            else:
                environment = resolve_environment_config()
                config = audit(args, secrets, snapshot, environment)
                report = diagnose(args, config, redact, snapshot, environment)
        if output:
            serialized = json.dumps(redact(report), ensure_ascii=False, indent=2, allow_nan=False)
            temp = NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False)
            try:
                with temp:
                    temp.write(serialized + "\n")
                check_report_path(output, args)
                os.replace(temp.name, output)
            except BaseException:
                Path(temp.name).unlink(missing_ok=True)
                raise
            if not args.quiet:
                print(redact(f"Report written: {args.json} (secrets redacted)"))
        if args.quiet:
            print(report["status"])
        turn_failed = "agent_turn" in report and not report["agent_turn"]["ok"]
        return int(turn_failed or report["status"] == "unresolved")
    except Exception as exc:
        message = redact(str(exc))
        print("miniondoctor:", " ".join(message.splitlines()), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
