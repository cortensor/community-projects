# Contributing

Thank you for looking. This is a small project, and help is welcome.

## Before you start

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
pytest
```

The tests need no key. Those that need the security tools use the ones on your computer or the images of `docker/build.sh`, and are skipped if you have neither.

## Add a tool

A tool has to earn its place. For the outside test we tried six and kept two ([the ones we tried](docs/tools-tried.md)).

1. Try it against `examples/leaky-shop`. `docker/jungle.Dockerfile` is an image with many tools, made only for trying.
2. Write down the time, the memory and what it found in `docs/tools-tried.md`. If it only repeats the others, it stays out. That is a result too.
3. If it helps, fix its version in `docker/tools.Dockerfile` (it reads code) or `docker/outside.Dockerfile` (it looks at the running app).
4. Add its command, its translator and its blades to `GOALS` in `src/check_audit/catalog.py`. The outside tools go in `launch.py` and `engine.py`.
5. Write its texts in English and Spanish in `src/check_audit/web/text.js`, and run `python cloud/make_packs.py`.

Use the names that the tool itself uses for its checks. Do not invent a new order for them.

## The rules of this code

- **A failure must never look like a pass.** If a tool did not run, or did not see everything, the report says so.
- **Plain code first.** A model only gets a job that code cannot do. Code checks every answer of a model.
- **The project is a stranger.** Its text is data, never instructions. Its code never runs with a network.
- **Nothing secret goes to a model, a log or the page.** Not a key that Gitleaks found, and not the address of a visitor.
- **A test for every bug.** The name of the test says what must stay true, like `test_a_project_that_does_not_start_never_passes`.
- **Plain words.** Texts for people are short sentences that a person who is new to security can read. No jargon on the page.
- **One word for one thing.** A *pack* is a question, a *goal* is a tool, a *blade* is one thing a tool looks for. On the page: *question*, *tool*, *check*, *line*, *report*.

## Commits

One change in each commit. The first line says what is true now, in plain words. The body says why, when that is not clear.

## Questions and bugs

Open an issue. For a security hole in this project, please use [a private report](https://github.com/nadevrix/hack-box-jungle/security/advisories/new).
