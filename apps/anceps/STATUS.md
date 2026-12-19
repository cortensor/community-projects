# Project Status – Anceps

**Maintainer:** @Dominion116  
**Current Version:** v0.1.0  
**Status:** Active (hackathon submission)

---

## ✅ Current State

- The whole loop runs end to end from the terminal and through the live web app, with real Claude models.
- Real runs against the library late-fees spec found one, two and three splits, and the fixes were rechecked by new builders.
- Model-written programs run only in a QuickJS sandbox.
- The spec changes only after the person approves an edit.

## 🔧 Next Steps

- Run builders in the browser instead of on the server.
- Try delegation (`subagent`) and a Cortensor Portal builder.
- Run more specs, and more runs of each, to measure how often a gap shows.

## 🐞 Known Issues

- All three models come from one company and can share a blind spot, so "no splits found" does not prove a spec is clear.
- A fix can open a new gap. One recorded run had a fix that did not hold.
- There is one shared live run a day, so a visitor may find it already taken.
- The checkout demo spec mostly did not split in our runs.
- OpenMinion rough edges we hit are in [docs/WHAT_WE_LEARNED.md](docs/WHAT_WE_LEARNED.md).
