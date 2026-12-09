# Installation

Source: https://www.openminion.com/docs/getting-started/installation/
Fetched: 2026-12-04

Installation
¶
Install the
0.1.25
public-preview package for normal CLI and Python SDK use.
Use a source install to contribute or test changes that have not been released.
Requirements
¶
Python
3.11
or newer
pipx
,
uv
, or
pip
A Unix-like shell is the most common setup in current examples
Install from PyPI
¶
Install OpenMinion as an isolated command-line app:
pipx
install
openminion
Or, with
uv
:
uv
tool
install
openminion
Installing into an existing Python environment is also supported:
python3.11
-m
pip
install
openminion
Install from source
¶
Use this path when contributing to OpenMinion or testing unreleased changes:
git
clone
https://github.com/OpenMinion/openminion.git
cd
openminion
python3.11
-m
venv
.venv
source
.venv/bin/activate
python
-m
pip
install
-e
.
For a reproducible application environment, pin the published release:
python
-m
pip
install
"openminion==0.1.25"
Release
0.1.25
includes decorated callable tools, isolated
Agent
sessions,
config and profile selection, structured output, public provider failures,
per-run timeout, approval and cancellation controls, typed submitted-turn
streaming, handoffs, and bounded subagents. See the
Python SDK Quickstart
for a complete program.
Both paths install the main entrypoints:
openminion
openminiond
module CLIs such as
brainctl
,
memctl
,
sessctl
,
contextctl
, and
policyctl
Optional extras
¶
Some tool families need extra dependencies. For example, fetch/scraping integrations may require optional extras, and browser automation requires Playwright plus browser installation.
Install optional extras with the package name. For example:
python
-m
pip
install
"openminion[fetch-scrapling]"
The optional animation-provider integration is part of the public preview
line. Install the released extra with:
python
-m
pip
install
"openminion[animations]"
For sibling-package development, install both repositories in editable mode:
python
-m
pip
install
-e
./unicode-animatio
python
-m
pip
install
-e
"./openminion[animations]"
For other editable extras, use the equivalent
python -m pip install -e
".[fetch-scrapling]"
command from the OpenMinion repository root.
If you plan to use browser automation:
python
-m
pip
install
playwright
playwright
install
Verify the install
¶
Start with the basic command surface:
openminion
--help
openminion
version
Then check the first-run surface:
openminion
setup
--help
You can also run a deeper environment check:
openminion
doctor
doctor
is useful once you have configured a real provider or optional tool dependencies.
If you want an explicit zero-secret demo before configuring a real provider:
openminion
--demo
At this point, success looks like:
openminion --help
works
openminion version
reports the installed package version
openminion setup --help
works
openminion --demo
works as an explicit demo path, or
openminion setup
can guide you into a real provider setup
bare
openminion
starts the canonical interactive terminal
Optional: keep runtime data with a workspace
¶
OpenMinion normally manages its own data paths. For an isolated project or a
reproducible development workspace, you can pin them explicitly:
export
OPENMINION_HOME
=
"
$PWD
"
export
OPENMINION_DATA_ROOT
=
"
$OPENMINION_HOME
/.openminion"
That keeps config, DBs, logs, and generated runtime artifacts under one predictable location.
What to do next
¶
After installation, continue with the path that matches your goal:
Quickstart
for one successful local run
Desktop App
for the public graphical workspace and its development-build boundaries
Python SDK Quickstart
to embed the Python runtime
Using OpenMinion
for the operator/user path
Building OpenMinion
for the contributor path
