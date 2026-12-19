# Project Status – Hack Box Jungle

**Maintainer:** @nadevrix
**Current Version:** v0.1.0
**Status:** Active, hackathon release

## Current State

- The web page, the waiting line and the terminal command work from end to end.
- Ten tools run by themselves: eight on code and files, two on the running app, plus our own probe.
- It starts Flask, FastAPI, Django, Next.js, Vite and simple Node projects in a closed container.
- Two OpenMinion agents on Cortensor Portal join the repeated warnings: Gemma 4 compares, OSS-20B writes.

## Next Steps

- A server for the kitchen, so that it does not depend on a laptop
- Tools for Go, Rust and PHP
- A virtual machine for each project, instead of a container

## Known Issues

- The AI step depends on how busy Portal is. The report is out before that, and the AI goes on with it for up to eight tries.
- ShellCheck and Trivy obey ignore comments inside a file of the audited project. They have no option to turn that off.
- A JavaScript project writes in a volume that we watch and stop at 3 GB. It is a watch, not a hard cap.
- Projects that need a database, keys or the internet to start do not start here. The report says so.
- Containers share the kernel of the machine. Run it on a computer that holds nothing valuable.
