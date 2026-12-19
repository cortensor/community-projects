# 0028. A live run with no model key: the labels reader, and a package that carries its own config

Date: 2026-12-17 · Status: accepted

## Context

A judge or a maintainer who wants to see the tool on a real repository needed a clone, `uv sync` and an Anthropic
key. A one-line `uvx` command could not work: the 1.1.0 wheel packed only `src/followthrough/`, and `config.py` looked
for `config/` and `locales/` two folders above the installed module, so an installed copy stopped with
`FileNotFoundError` on `locales/en.toml`. A live sweep also refused to start without the model reader.

## Decision

1. The wheel carries `config/`, `locales/` and the synthetic sample under `followthrough/_data/`. The build backend
   is Hatchling, whose `force-include` maps folders outside the module into the wheel (`pyproject.toml`); the
   previous backend, `uv_build`, packs the module folder only.
2. `config.py` has two roots. In a checkout both are the repository, as before. When installed, everything written
   (`out/`, `state/`, caches, snapshots) goes to the current folder, and `config/` and `locales/` are read from the
   current folder if it has them, otherwise from the packed copies. Copying `config/` next to the command is how a
   maintainer adapts the rules to another repository.
3. `--reader labels` reads no message and needs no model key. Every thread goes to the same rules as before
   (`sweep.decide_all`): a mapped status label (ADR 0019), a fix in the latest release (ADR 0021) and pull request
   activity (ADR 0026, ADR 0027) decide what they can. An open pull request where a maintainer wrote last, without a
   change request, is `NO_ACTION` with its own reason, `maintainer_wrote_last_unread`, because the message that might
   ask for something was not read. Every other thread is counted as `not_read` in the digest and in
   `metrics.json`, and the digest says so in a note.
4. Plain errors instead of tracebacks: a live sweep without the token variable names it and prints the command; a
   used-up rate limit gives the reset time in UTC and the minutes left, keeps the cache and exits 1; a repository
   with none of the mapped status labels gets a note that the rules follow the CONTRIBUTING guide named in
   `[labels] written_for`.
5. The command in the README, the page and the submission text:
   `GITHUB_TOKEN=$(gh auth token) uvx --from git+https://github.com/aimanmalib/followthrough followthrough sweep --live --repo openminion/openminion --reader labels`.
   Built from source, `uvx` honours `requires-python` and runs Python 3.12. Given a built wheel it picked a newer
   interpreter, so the CI steps that install the wheel pass `--python 3.12`; the tool is tested on 3.12 only.

## Evidence

- Clean `python:3.12-slim` container, an empty working folder, only `GITHUB_TOKEN` set, the package installed by
  `uvx` from the source tree (17 December 2026, 09:48 UTC, followthrough 1.1.0 with this change, openminion 0.1.27):
  exit code 0 in 203 s, 442 open threads, 955 GitHub requests, all `GET`, USD 0.
  Coverage: 279 decided by label, 161 by pull request activity, 2 not read.
- `tests/test_labels_reader.py`: an installed copy (package plus `_data/`, no repository around it) sweeps the
  sample from an empty folder and writes `out/` there; the labels reader needs no key; missing token, used-up rate
  limit and unknown labels end with a sentence. `tests/test_open_prs.py`: on the 125 open pull requests of
  16 December 2026, the labels reader leaves exactly the 19 hand-read pull requests at `maintainer_wrote_last_unread`
  and still finds the 4 change requests.
- CI job `wheel-from-empty-folder` and the Depot gate build the wheel and sweep the sample with it from an empty
  folder.

## Consequences

- The labels reader is weaker than the model reader: it does not see dates agreed in comments, so a labelled thread
  whose action is in `[sweep] read_before` is decided from the label alone. The digest note says no message was read.
- `uv build` now downloads Hatchling at build time. It is not a run-time dependency.
- Rolling back is one revert: the checkout path of `config.py` is unchanged, and `--reader model` still works as
  before.
