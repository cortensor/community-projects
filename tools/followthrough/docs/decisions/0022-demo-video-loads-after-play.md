# 0022. Demo video on the landing page: a local poster, the player loads only after play

Date: 2026-12-16 · Status: accepted

Builds on: 0017 (landing page built from locale text and config). Nothing in it is replaced.

## Context

The landing page had only a text link for the demo video. Judges asked to see a real model-backed run on the page
itself. A standard YouTube embed loads the player, its scripts and its cookies as soon as the page opens, for every
visitor, including the ones who never watch.

## Decision

- The demo section shows the video as a button: a local poster image in the dark frame of the terminal block, a play
  disc and the length. Only a press on play inserts an `iframe` from the privacy-mode host `youtube-nocookie.com`.
- Everything that may change lives in `config/pages.toml [landing]`: `video_url` (any YouTube address; empty = no
  player and no link), `video_seconds` (0 = no length shown), `video_embed`, `video_poster` and its size. The words are in
  `locales/{en,ms}.toml`: `video_play`, `video_title`, `video_note`.
- `scripts/check_page.py` blocks the video host, checks that no request reaches it before play, presses play and checks
  that the embed address replaced the poster, in Chromium and WebKit, light and dark, at 320 px, iPhone 13 and 1440 px.
- The poster is the digest screenshot until a frame of the video exists; replacing it is a change to `video_poster`.

## Consequences

- No third-party request on page load; the page check proves it on every run.
- One extra click for a visitor who wants to watch. The plain link to the video stays in the demo section.
- Undo: `video_url = ""` hides the player; `git revert` of this change removes it.
