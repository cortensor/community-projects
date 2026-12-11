# Spikes (throwaway investigation code)

Scripts here answer one question each about the released OpenMinion SDK. They are not
part of the `hallmarked` package, are not collected by the test suite, and may be deleted
once their answers are in `RESULTS.md`.

Run a spike from the `hallmarked/` folder in its own environment, so Hallmarked's own
dependencies stay unchanged:

    uv run --no-project --with openminion==0.1.25 --with-editable ./ python spikes/<script>.py

`spikes/scrub.py` masks API keys and tokens; `s3_echo_output_type.py` uses it, and CLI output can be
piped through it (`... | python spikes/scrub.py`). No provider keys were set during these runs.
