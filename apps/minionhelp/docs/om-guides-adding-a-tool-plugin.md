# Adding a Tool Module

Source: https://www.openminion.com/docs/guides/adding-a-tool-plugin/
Fetched: 2026-12-04

Adding a Tool Module
¶
OpenMinion still contains some older "tool plugin" naming, but the current architecture is better understood as a tool-module system. A tool module lives under
tools/
, exports a registrar, and participates in the runtime tool registry and binding manifest system.
Decide what kind of module you are adding
¶
There are two common cases:
A new model-facing capability, such as a brand new tool ID.
A provider-only module that backs an existing tool family, such as another search or browser backend.
This choice matters because model-facing modules need bindings and public tool semantics, while provider-only modules may not expose new tool IDs at all.
Typical module layout
¶
Many current modules follow a structure like this:
tools/<name>/
__init__.py
plugin.py
registrar.py
provider.py        # optional
interfaces.py      # optional
constants.py       # optional
The most important files are:
plugin.py
for the actual implementation/registration logic
registrar.py
for the module registrar and binding manifest
__init__.py
for exporting
REGISTRAR
Step 1: choose stable IDs
¶
Before you write code, decide:
the module ID, such as
file
or
search.tavily
whether it is provider-only
any model-facing tool IDs it should introduce
the runtime tool names it will register
Examples from the current repo:
file
is a model-facing module
search.tavily
is provider-only
Step 2: implement the runtime behavior
¶
In
plugin.py
, register the concrete runtime tools and their handlers.
At this level you are dealing with the executable capability: validation, behavior, and returned payloads.
Keep handlers:
strongly validated
explicit about failure modes
conservative about side effects
structured in what they return
Step 3: add the registrar and manifest
¶
In
registrar.py
, export a registrar that can both:
register the tool implementations
describe the model/runtime binding manifest
That usually looks conceptually like this:
class
MyRegistrar
:
module_id
=
"mytool"
is_provider_only
=
False
def
register
(
self
,
registry
,
ctx
=
None
):
from
.plugin
import
register
as
tool_register
tool_register
(
registry
)
def
get_manifest
(
self
,
ctx
):
return
ToolBindingManifest
(
module_id
=
"mytool"
,
model_tools
=
(
...
),
runtime_bindings
=
(
...
),
)
REGISTRAR
=
MyRegistrar
()
The file tool registrar in the repo is the cleanest example of this pattern.
Step 4: export the registrar
¶
In
__init__.py
, export the module registrar:
from
.registrar
import
REGISTRAR
__all__
=
[
"REGISTRAR"
]
This is what allows the runtime to discover and load the module cleanly.
Step 5: choose whether the module is provider-only
¶
If your module only supplies a backend behind an existing tool family:
set
is_provider_only = True
keep
model_tools
empty in the manifest
expose only the runtime implementation side
The
search_tavily
registrar is a useful example of this pattern.
Step 6: verify from the runtime surface
¶
Do not stop at unit tests. Verify that the runtime actually sees the module.
Useful commands:
openminion
tools
list
openminion
tools
list
--verbose
openminion
tools
schema
<tool-id>
openminion
tools
run
<tool-id>
--json
'{}'
openminion
status
tools
openminion
doctor
If your tool does not appear where you expect, inspect:
import errors in the module
missing
REGISTRAR
export
incorrect manifest bindings
policy or availability rules that hide the tool
Safety guidelines
¶
Tool modules are one of the highest-impact extension points in OpenMinion, so a few rules are worth following:
prefer precise schemas over loose dictionaries
keep tool names stable once exposed to the model
split provider details from model-facing contracts
make destructive actions explicit and inspectable
return structured, machine-usable output
What to reference in the repo
¶
Good source examples include:
src/openminion/tools/file/registrar.py
src/openminion/tools/file/plugin.py
src/openminion/tools/search/providers/tavily/registrar.py
src/openminion/modules/tool/contracts/model_ids.py
Related pages
¶
Tool System
Tool Catalog
