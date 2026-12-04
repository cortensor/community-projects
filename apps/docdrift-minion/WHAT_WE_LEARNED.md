# What We Learned

Entry numbers refer to [FINDINGS.md](FINDINGS.md).

- A tool can verify a name. It cannot verify that the page claimed that name.
  The model guessed two names on a correct page, so only the scan fails the
  gate (entry 23).
- Keep your own record of tool calls. A turn's final text can be a fixed
  sentence from the runtime: a denial, or a token-budget stop (entries 12, 21).
- `output_type` did not fit an agent with an approval step. The fixed denial
  sentence fails validation and the exception carries no stats (entry 7).
- Pass your own tools. A plain `Agent` sends about 9,200 tokens to say hello;
  with three tools the same message costs 4,000 (entry 17).
- Count model calls before you pick a plan. One docs page took 16 requests,
  and OpenRouter's free tier allows 50 a day (entry 22).
- OpenMinion's current docs match the package: 237 checks, none missing. The
  gate earns its keep at the next release, and the `v0.0.2` replay shows what
  it catches.
