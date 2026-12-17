# Release pin check: gonka-ai/gonka@aa3c763ab814 downloading gonka-ai/wasmvm@v2.2.10-gonka.1

**Verdict: FAIL**. 3 release assets, 3 used here, 2 of them pinned; 8 download sites, 4 without a checksum check. Release immutable: False. Files scanned: 200.

| Asset | SHA-256 (GitHub digest) | Pinned in |
|---|---|---|
| `libwasmvmstatic_darwin.a` | `8278b026293a...` | **not pinned** |
| `libwasmvm_muslc.aarch64.a` | `07dfa9bcd829...` | scripts/fetch-libwasmvm.sh |
| `libwasmvm_muslc.x86_64.a` | `2939be2ccee1...` | scripts/fetch-libwasmvm.sh |

## Download sites without a checksum check

- `inference-chain/Makefile:53`: `@curl -L -o /tmp/wasmvm-static/libwasmvm.a $(WASMVM_STATIC_DARWIN_URL)`
- `inference-chain/Makefile:261`: `curl -L -o /lib/wasmvm-static/libwasmvm_muslc.x86_64.a $(WASMVM_STATIC_LINUX_X64_URL) && \`
- `inference-chain/Makefile:278`: `curl -L -o /lib/wasmvm-static/libwasmvm_muslc.aarch64.a $(WASMVM_STATIC_LINUX_ARM64_URL) && \`
- `inference-chain/Makefile:297`: `curl -L -o /tmp/wasmvm-static-$(OS)-$(ARCH)/libwasmvm.a $(WASMVM_STATIC_DARWIN_URL); \`

## Suggested fixes (model-written)

- Pin the SHA-256 of libwasmvmstatic_darwin.a in scripts/fetch-libwasmvm.sh
- Run sha256sum -c after the curl at inference-chain/Makefile:53
- Run sha256sum -c after the curl at inference-chain/Makefile:261
- Run sha256sum -c after the curl at inference-chain/Makefile:278
- inference-chain/Makefile:297 downloads without a checksum check (added by the checker: missing from the model's list)
