# What we learned

1. **Make the effective policy visible.** In 0.1.27 a typo such as `yolo` becomes `auto`. A builder reviewing only the parsed config misses the mistake. Validate the original field and distinguish invalid input from an omitted default. [#1189](https://github.com/openminion/openminion/issues/1189)
2. **Surface tool receipts even when finalization fails.** Our multi-tool run stopped on an unavailable closure judgment. Return a machine-readable list of completed calls and grant IDs with the failure so applications can verify a write before offering a retry.
3. **Resolve only exposed tool parameters.** Python 3.14 evaluated a return annotation that the tool schema ignores. The proposed fix uses `annotationlib.Format.FORWARDREF` to preserve unresolved references. [#1188](https://github.com/openminion/openminion/issues/1188)
4. **Offer a smaller embedded startup profile.** A fresh echo run created two memory stores. Delay unused stores until first access and document which backend owns each migration. For a developer running repeated checks, startup cost is paid on every CLI invocation.

[Evidence and test boundaries](BUILDING_BLOCKS_TESTED.md)
