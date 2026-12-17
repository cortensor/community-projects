# Tools we tried for the outside test

We installed whole tools from the BlackArch repository in an Arch container (`docker/jungle.Dockerfile`) and pointed each one at our own sample, `examples/leaky-shop`, running with no internet. A tool stays only if it tells the owner something useful that the others do not.

| Tool | Time | Peak memory | What it told us about the sample | Decision |
|---|---|---|---|---|
| Wapiti 3.3.7 | 6 s | 137 MB | Text that comes back unclean, pages that break, missing browser protections. Given the addresses of the app, also the command hole in `/ping` | Stays |
| Feroxbuster 2.14.0 | 7 s | 20 MB | `/ping` and `/price`, two pages that nothing links to | Stays. It also gives Wapiti more pages to walk |
| ZAP 2.17.0 | 22 s | 745 MB | Four missing headers, all seen by the others | Out: too heavy for what it added |
| Nuclei 3.11.1 | 44 s | 967 MB | Missing headers and "it is Python" | Out: its templates are for known products, not for a new app |
| Nikto 2.6.1 | 23 s | 69 MB | Missing headers and an old Python, which is ours | Out: repeats the others |
| WhatWeb 0.6.4 | - | - | Never started in the container: the package was missing Ruby parts | Out |

One small sample is not a benchmark. ZAP ran its quick scan only, and Nuclei ran without its intrusive templates.

The two that stayed are installed in a small image of their own (`docker/outside.Dockerfile`, 550 MB) with fixed versions. The Arch image was 1.9 GB and always installs the newest version, so it is only for trying tools.
