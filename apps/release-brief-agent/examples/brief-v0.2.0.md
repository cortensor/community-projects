openminion: ## Headline

Version v0.2.0 ships one new API feature, two fixes including a breaking legacy-token removal, plus performance, documentation, and test improvements.

## What changed

**Features**
- Add session export endpoint (api) [a1b2c3d]

**Fixes**
- Drop legacy token format [e4f5a6b] — breaking change
- Retry provider call once on timeout (cli) [9c8d7e6]

**Performance**
- Cache tool registry per run (runtime) [1234567]

**Documentation**
- Clarify provider setup steps [89abcde]

**Tests**
- Cover empty commit list [fedcba9]

## Risk & upgrade notes

Breaking change: the legacy token format has been dropped. Existing clients or users still relying on legacy tokens must migrate to the current token format before upgrading to v0.2.0, since legacy tokens will no longer be accepted. No other breaking changes are included in this release.

## v0.2.0

### ⚠️ Breaking changes

- drop legacy token format

### Features

- (api) add session export endpoint [a1b2c3d]

### Fixes

- drop legacy token format [e4f5a6b]
- (cli) retry provider call once on timeout [9c8d7e6]

### Performance

- (runtime) cache tool registry per run [1234567]

### Documentation

- clarify provider setup steps [89abcde]

### Tests

- cover empty commit list [fedcba9]

