#!/bin/sh
# The tools that read files, the place where a project is started, and the tools that look at it.
set -e
cd "$(dirname "$0")"
docker build --platform linux/amd64 -t check-tools:0.2.0 -f tools.Dockerfile .
docker build -t check-runner:0.1.0 -f runner.Dockerfile .
docker build --platform linux/amd64 -t check-outside:0.1.0 -f outside.Dockerfile .
docker pull node:24-slim
