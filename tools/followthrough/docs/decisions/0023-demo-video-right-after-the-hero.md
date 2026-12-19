# 0023. Demo video in its own section right after the hero, with a poster from a live sweep

Date: 2026-12-16 · Status: accepted

Builds on: 0022 (click-to-load player). Changes where the player sits and which image it shows; the loading rule stays.

## Context

ADR 0022 put the player inside the demo section at the end of the page, after the FAQ. A visitor had to scroll past
every other section to find it, and it sat above the "Run it yourself" heading of a different section. Its poster was
the fixture digest screenshot ("Source: synthetic fixture"), under a label that says "Watch a real run": the image
contradicted the words.

## Decision

- When `video_url` is set, the page has a section `#watch` directly after the hero, with its own heading and lede
  (`video_heading`, `video_lede` in both locales) and the player. Nothing sits between the hero and that section.
- The poster is the first screen of the digest of a real live sweep of openminion/openminion (the 15 December 2026
  21:24 UTC sweep). That digest holds thread numbers, dates and counts only, no text from the threads.
  `scripts/poster.py` (host tool) makes it from the sweep's output folder and refuses a fixture sweep or a sweep whose
  start time differs from `video_poster_run` in `config/pages.toml`.
- The caption names the source and shows the start time from `video_poster_run` in a `<time>` element.
- Tests: the section follows the hero; the poster is never one of the fixture screenshots in `[landing.shots]`; the
  start time is on the page in both languages; the poster file has the configured size and fits `[shots.poster] max_kb`.
- The poster image loads with the page (no `loading="lazy"`): the section is now near the top, and WebKit left the
  lazy image blank in full-page captures.

## Consequences

- The video is the second thing a visitor sees. The demo section keeps the commands and the plain video link.
- A newer live sweep or a frame of the video can replace the poster: run `scripts/poster.py` on the new folder after
  changing `video_poster_run`, or point `video_poster` at the frame.
- Undo: `git revert` of this change moves the player back into the demo section.
