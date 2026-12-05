#!/usr/bin/env bash
# Build a small, real git repository with a tagged release and new commits after it.
set -euo pipefail
dir=${1:-/tmp/demo-weather-cli}
rm -rf "$dir" && mkdir -p "$dir" && cd "$dir"
git init -q -b main
git config user.name "Demo Dev" && git config user.email "demo@example.com"
c() { mkdir -p "$(dirname "$1")"; echo "$2" >> "$1"; git add -A; git commit -q -m "$3" ${4:+-m "$4"}; }
c src/cli.py "print('weather')" "Initial weather CLI"
c README.md "# weather-cli" "Add README"
git tag v0.1.0
c src/cache.py "CACHE_TTL = 600" "feat: cache forecast responses for 10 minutes" "Repeated lookups for the same city no longer hit the API."
c src/units.py "UNITS = ('metric', 'imperial')" "feat: add --units flag for imperial output"
c src/cli.py "# handle empty city" "fix: crash when city name is empty" "Closes #12. Empty input now prints a usage hint."
c src/api.py "TIMEOUT = 5" "fix: set a 5 second HTTP timeout"
c src/config.py "# removed WEATHER_KEY" "refactor!: rename WEATHER_KEY env var to WEATHER_API_KEY" "BREAKING CHANGE: the old variable is no longer read."
c docs/usage.md "## Usage" "docs: document --units and caching"
c .github/workflows/ci.yml "on: push" "chore: run tests in CI"
echo "$dir"
