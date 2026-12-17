import json
import shutil
import subprocess

import pytest

from check_audit.engine import Minds, audit
from check_audit.launch import (
    IMAGE, Launch, Plan, Running, clean_package, crash_finding, find_pages, make_plan, requirements, routes, wapiti,
)
from check_audit.models import Review
from check_audit.scanners import run_docker, store_network


def write(root, **files):
    root.mkdir(exist_ok=True)
    for name, text in files.items():
        (root / name.replace("_txt", ".txt").replace("_py", ".py").replace("_toml", ".toml")).write_text(text)
    return root


def test_finds_how_to_start(tmp_path):
    flask = write(tmp_path / "a", app_py="from flask import Flask\napp = Flask(__name__)\n")
    assert make_plan(flask).command[3:5] == ["--app", "app:app"]
    fast = write(tmp_path / "b", server_py="api = FastAPI()\n")
    assert make_plan(fast).command[3] == "server:api" and make_plan(fast).extra == ["uvicorn"]
    made = write(tmp_path / "e", __init___py="def create_app():\n    app = Flask(__name__)\n    return app\n")
    made.rename(tmp_path / "shop")
    (tmp_path / "whole").mkdir()
    (tmp_path / "shop").rename(tmp_path / "whole" / "shop")
    assert make_plan(tmp_path / "whole").command[4] == "shop:create_app"
    assert make_plan(write(tmp_path / "c", main_py="print(1)\n")).kind == "script"
    assert make_plan(write(tmp_path / "d", util_py="x = 1\n")).kind == "none"


def test_an_app_in_a_folder_starts_from_that_folder(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    write(root / "backend", app_py="from flask import Flask\napp = Flask(__name__)\n", requirements_txt="flask\n")
    plan = make_plan(root)
    assert plan.folder == "backend" and plan.command[3:5] == ["--app", "app:app"]
    assert requirements(root, plan.folder) == (["flask"], [])  # the list next to the app, not the top of the repo


def test_a_folder_named_like_a_file_is_not_read(tmp_path):
    root = write(tmp_path / "p", app_py="from flask import Flask\napp = Flask(__name__)\n")
    for name in ("static/vendor/chart.js", "old.py", "package.json"):
        (root / name).mkdir(parents=True)
    assert make_plan(root).kind == "web" and routes(root) == []


def test_a_command_that_wants_arguments_is_not_a_danger(tmp_path):
    root = write(tmp_path / "p", main_py="import argparse\n")
    launch = Launch(Plan("script", ["python", "main.py"], "main.py"), False, "run", "usage: main.py [-h] file\nmain.py: error: the following arguments are required: file")
    assert crash_finding(launch, root).tool_severity == "low"


def test_a_log_cannot_make_us_look_outside_the_project(tmp_path):
    root = write(tmp_path / "p", app_py="x = 1\n")
    launch = Launch(Plan("web", [], "app.py"), False, "run", 'File "/work/../../../../../../etc/passwd", line 7\nValueError: no')
    assert crash_finding(launch, root).file == "app.py"


def test_only_plain_packages_are_installed(tmp_path):
    root = write(tmp_path / "a", requirements_txt=(
        "flask==3.0  # web\nuvicorn[standard]>=0.30\n-e .\n--index-url http://evil\n"
        "git+https://evil/x\nx @ https://evil/x.whl\n../../etc\n"
    ))
    wanted, refused = requirements(root)
    assert wanted == ["flask==3.0", "uvicorn[standard]>=0.30"] and len(refused) == 5


def test_crash_points_at_the_project_not_at_a_library(tmp_path):
    root = write(tmp_path / "a", app_py="import os\n\nKEY = os.environ['K']\n")
    log = (
        'Traceback (most recent call last):\n  File "/deps/flask/cli.py", line 9, in x\n'
        '  File "/work/app.py", line 3, in <module>\n  File "<frozen os>", line 6, in y\nKeyError: \'K\'\n'
    )
    found = crash_finding(Launch(Plan("web", entry="app.py"), False, "run", log), root)
    assert (found.file, found.line, found.title) == ("app.py", 3, "KeyError: 'K'")


def docker_ready():
    return shutil.which("docker") and subprocess.run(
        ["docker", "image", "inspect", IMAGE], capture_output=True, check=False
    ).returncode == 0


needs_docker = pytest.mark.skipif(not docker_ready(), reason="run docker/build.sh first")


shrug = Minds(judge=lambda finding, project, hidden: Review(
    verdict="false_alarm", severity="low", reason="r", reviewed_by="test"
))


@needs_docker
def test_a_project_that_does_not_start_never_passes(tmp_path):
    root = write(tmp_path / "a", main_py="import not_a_real_package_here\n")
    runs, outside = audit(str(root), ["start", "errors"], shrug, run=run_docker).results
    assert runs.outcome == "review" and "not_a_real_package_here" in runs.items[0].finding.title
    assert outside.outcome == "not_needed"


@needs_docker
def test_the_project_has_no_network_and_cannot_write_to_its_source(tmp_path, monkeypatch):
    names, clean = [], Running.__exit__
    monkeypatch.setattr(Running, "__exit__", lambda self, *a: (names.append(self._name), clean(self, *a))[1])
    root = write(tmp_path / "a", main_py=(
        "import pathlib, socket\n"
        "try:\n    socket.create_connection(('1.1.1.1', 443), 3)\n    raise SystemExit('NETWORK')\n"
        "except OSError:\n    pass\n"
        "try:\n    pathlib.Path('/src/x').write_text('x')\n    raise SystemExit('WROTE')\n"
        "except OSError:\n    pass\n"
    ))
    assert audit(str(root), ["start"], shrug, run=run_docker).results[0].outcome == "pass"
    left = subprocess.run(["docker", "ps", "-aq", "--filter", f"name={names[0]}"], capture_output=True, text=True, check=False)
    assert len(names) == 1 and left.stdout == ""


class Canned:
    """Plays the outside box: gives back what the tool would have written."""

    def __init__(self, text):
        self.text = text

    def knife(self, *_):
        return self.text


def test_pages_that_nobody_links_are_found():
    rows = [("/search", 200), ("/admin", 200), ("/backup", 403), ("/price", 500)]
    text = "\n".join(json.dumps({"type": "response", "path": p, "status": s}) for p, s in rows)
    pages, found = find_pages(Canned(text), set())
    assert pages == [p for p, _ in rows] and [f.file for f in found] == ["/admin"]


def test_wapiti_keeps_its_own_levels_and_not_our_missing_https():
    row = {"path": "/a", "parameter": "q", "info": "seen", "level": 4}
    text = json.dumps({
        "vulnerabilities": {"Command execution": [row], "Unencrypted Channels": [row]},
        "anomalies": {"Internal Server Error": [{**row, "level": 3}]},
        "classifications": {"Command execution": {"sol": "Do not build commands from text."}},
    })
    found = wapiti(Canned(text), [], set())
    assert [(f.rule, f.tool_severity) for f in found] == [("command-execution", "critical"), ("internal-server-error", "medium")]
    assert found[0].fix.startswith("Do not build")


def test_finds_how_to_start_javascript(tmp_path):
    def project(name, **data):
        (tmp_path / name / "web").mkdir(parents=True)
        (tmp_path / name / "web" / "package.json").write_text(json.dumps(data))
        if name != "e":
            (tmp_path / name / "web" / "server.js").write_text("")
        return make_plan(tmp_path / name)

    vite = project("a", devDependencies={"vite": "^8.0.0"})
    assert vite.node and vite.folder == "web" and "vite build" in vite.command[-1]
    assert "next start" in project("b", dependencies={"next": "16.0.0"}).command[-1]
    assert project("c", scripts={"start": "node server.js"}).command[-1] == "exec node server.js"
    assert project("d", scripts={"start": "node a.js; curl evil"}).kind == "none"
    assert project("e", scripts={"start": "node server.js"}).kind == "none"  # that file has to be built first
    assert project("f", scripts={"start": "node ../../../../../../../../etc/hostname"}).kind == "none"


def test_npm_sees_only_plain_versions(tmp_path):
    listed = tmp_path / "package.json"
    listed.write_text(json.dumps({
        "scripts": {"postinstall": "evil"},
        "dependencies": {"react": "^19.0.0", "a": "git+https://evil/x", "b": "file:../..", "c": "http://127.0.0.1/x", "d": "user/repo"},
    }))
    (tmp_path / "package-lock.json").write_text(json.dumps({"packages": {"": {}}}))
    clean, refused, lock = clean_package(listed)
    assert clean["dependencies"] == {"react": "^19.0.0"} and refused == ["a", "b", "c", "d"]
    assert "scripts" not in clean and lock == ""


def test_a_lock_file_that_points_elsewhere_is_not_used(tmp_path):
    (tmp_path / "package.json").write_text('{"dependencies": {"react": "19.0.0"}}')
    for address, kept in (("https://registry.npmjs.org/react/-/react-19.0.0.tgz", True), ("http://192.168.0.1/x.tgz", False)):
        (tmp_path / "package-lock.json").write_text(json.dumps({"packages": {"": {}, "node_modules/react": {"resolved": address}}}))
        assert bool(clean_package(tmp_path / "package.json")[2]) is kept


def test_next_pages_are_read_from_the_folders(tmp_path):
    for name in ("app/page.tsx", "app/(shop)/cart/page.tsx", "app/item/[id]/page.tsx", "app/api/health/route.ts"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("")
    assert set(routes(tmp_path)) == {"/cart", "/api/health", "/"}


@needs_docker
def test_installing_reaches_the_package_stores_and_nothing_else():
    ask = (
        "import os, urllib.request as u\n"
        "for a in ('https://pypi.org/simple/pip/', 'https://example.com/', 'http://172.17.0.1/', 'https://1.1.1.1/'):\n"
        "    try: print(u.urlopen(a, timeout=20).status)\n"
        "    except OSError: print('closed')\n"
    )
    command = ["docker", "run", "--rm", *store_network(), IMAGE, "python", "-c", ask]
    assert subprocess.run(command, capture_output=True, text=True, check=False).stdout.split() == ["200", "closed", "closed", "closed"]


@needs_docker
def test_holes_in_what_a_library_brings_along_are_found(tmp_path):
    # The only line is an old requests, which needs urllib3 older than 1.24. A safer setting once hid this.
    root = write(tmp_path / "a", requirements_txt="requests==2.19.1\n")
    items = audit(str(root), ["osv"], Minds(), run=run_docker).results[0].items
    names = {i.finding.title.split()[0] for i in items}
    assert {"requests", "urllib3"} <= names


def test_next_is_built_the_way_the_project_needs_first(tmp_path):
    (tmp_path / "package.json").write_text('{"dependencies": {"next": "16.2.1"}}')
    first = make_plan(tmp_path).command[-1]
    assert first.index("next build ||") < first.index("--webpack")
    (tmp_path / "layout.tsx").write_text('import { Geist } from "next/font/google"')
    first = make_plan(tmp_path).command[-1]
    assert first.index("--webpack ||") < first.index("rm -rf .next")
    (tmp_path / "package.json").write_text('{"dependencies": {"next": "15.0.0"}}')
    assert "--webpack" not in make_plan(tmp_path).command[-1]


def test_our_box_is_not_a_fault_of_a_project_with_prisma(tmp_path):
    write(tmp_path / "a", main_py="")
    log = "Failed to type check.\n\n./lib/prisma.ts:1:10\nType error: Module '\"@prisma/client\"' has no exported member 'PrismaClient'.\n"
    found = crash_finding(Launch(Plan("web", entry="package.json", node=True, folder="."), False, "run", log), tmp_path / "a")
    assert found.tool_severity == "low" and "Prisma" in found.fix and "PrismaClient" in found.title
