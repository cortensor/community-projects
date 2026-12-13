---
id: ISSUE-101
title: App crashes on launch after 2.4.0 update (Android 13)
author: user-maya
created: 2026-12-01
---
Since updating to 2.4.0 the app crashes immediately on launch on my Pixel 7
(Android 13). Splash screen shows for ~1 second, then it closes. Clearing
cache did not help. Reinstalling fixes it until the next sync, then the
crash returns. Stack trace mentions a NullPointerException in
SyncManager.restoreState. This is blocking — I cannot access my notes at all.
