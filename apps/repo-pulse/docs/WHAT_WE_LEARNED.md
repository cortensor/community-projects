# What we learned
- Echo provider proves config/storage/runtime but cannot prove tool selection; docs say this, behavior matched.
- Free hosted OpenAI-compatible endpoint via setup --base-url failed at run time:
  PROVIDER_ERROR InvalidURL: Invalid port: ':1]' (proxy/IPv6 parsing in provider layer).
  Deterministic layer is unaffected because metrics never depend on the model.
- GitHub issues endpoint mixes PRs; filter on "pull_request" key or counts lie.
- pushed_at can look ancient on repos whose default branch is quiet while PRs merge;
  report it as one signal, never the verdict.
