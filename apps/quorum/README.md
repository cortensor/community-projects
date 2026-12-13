# Quorum

Weekly `openminion/openminion` issue digest agent built on OpenMinion 0.1 + Cortensor (`/delegate` + `/validate`).
Each digest claim is consensus-gated; split votes retry once, then stop at an approval gate; every call can be replayed offline.

- Code: https://github.com/Tharun2075/quorum
- Demo: pending, added before deadline
- License: MIT

## Quick start

```bash
git clone https://github.com/Tharun2075/quorum && cd quorum
./scripts/verify.sh   # venv, 45 tests, offline replay of recorded call 7
```

The repo also documents four `openminion==0.1.26` SDK findings with patches and tests (see `BUILDING_BLOCKS_TESTED.md`).
