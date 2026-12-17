"""Offline config observations. Run with --strict to fail on differences."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from openminion import OpenMinionConfig as Config
from openminion.base.config.io import load_config, save_config
from openminion.modules.context.knowledge.config import resolve_knowledge_graphs_config

if not __debug__:
    sys.exit("Controls require assertions enabled.")


def base(**fields):
    return dict(runtime={}, agents={"default": {"name": "Reviewer"}}, **fields)


def exports(cfg):
    for mode in (False, True):
        payload = cfg.to_dict(persistence=mode)
        yield f"persistence={mode}", Config.from_dict(payload), "vector" in payload
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "config.json")
        save_config(cfg, config_path=path)
        yield "save/load", load_config(config_path=path), None


def check_name(cfg):
    assert cfg.agents["default"].name == "Reviewer"


custom = dict(
    enabled=True,
    provider="example",
    model="demo-model",
    dimension=768,
    sync_batch_size=8,
    search_k=17,
)
defaults = Config.from_dict(base()).vector


def fields(cfg):
    check_name(cfg)
    return {k: getattr(cfg.vector, k) for k in custom}


print("#1236 defaults", fields(Config.from_dict(base())))
differences = 0
for case, values in [
    ("omitted", None),
    ("explicit defaults", fields(Config.from_dict(base()))),
    ("all", custom),
    *((k, {k: v}) for k, v in custom.items()),
]:
    cfg = Config.from_dict(base() if values is None else base(vector=values))
    expected = fields(cfg)
    assert all(expected[k] == v for k, v in (values or {}).items())
    for route, restored, present in exports(cfg):
        actual = fields(restored)
        changed = [k for k in custom if expected[k] != actual[k]]
        if case in ("omitted", "explicit defaults"):
            assert present is not True and not changed
        if changed:
            differences += 1
        print(case, route, "changed", changed, "defaults", restored.vector == defaults)


def settings(cfg):
    check_name(cfg)
    p = resolve_knowledge_graphs_config(cfg).second_brain.providers["issues"]
    return p.retrieval.max_results, p.tags


print("#1237")
for mode in (False, True):
    for target in ("input", "export"):
        for field in ("mapping", "list"):
            provider = {"retrieval": {"max_results": 5}, "tags": ["document_graph"]}
            source = base(
                knowledge_graphs={"second_brain": {"providers": {"issues": provider}}}
            )
            a, b = Config.from_dict(source), Config.from_dict(source)
            original = (5, ("document_graph",))
            assert settings(a) == settings(b) == original
            snapshot = a.to_dict(persistence=mode)
            assert settings(Config.from_dict(snapshot)) == original
            payload = source if target == "input" else snapshot
            payload["agents"]["default"]["name"] = "Other"
            row = payload["knowledge_graphs"]["second_brain"]["providers"]["issues"]
            if field == "mapping":
                row["retrieval"]["max_results"] = 17
            else:
                row["tags"].append("code_graph")
            fresh = Config.from_dict(a.to_dict(persistence=mode))
            results = [settings(item) for item in (a, b, fresh)]
            if results != [original] * 3:
                differences += 1
            print("persistence", mode, target, field, "a/b/reparsed", results)

print("Cases with differences:", differences)
if "--strict" in sys.argv and differences:
    sys.exit(1)
