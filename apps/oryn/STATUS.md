# Status

Active. Built for Cortensor Hackathon #5.

## Known issues

- One rule per run, on top-level fields of a flat JSON array. Nested JSON, aggregates and two conditions at once are out of scope.
- The free Groq tier allows one or two interpretations a minute.
- Not tested on Cortensor Portal: no Portal key was available.
- Upstream findings [openminion#1164](https://github.com/openminion/openminion/issues/1164) and [#1165](https://github.com/openminion/openminion/issues/1165) are confirmed by a maintainer; fixes are on hold upstream.

## Roadmap

- Wire rule suites into CI: baseline from the main deployment, current from a preview.
- Save a confirmed rule to a suite from the web app.
- Portal as the default hosted model once tool calls are confirmed there.
