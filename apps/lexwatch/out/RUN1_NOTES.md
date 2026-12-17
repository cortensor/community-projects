# lexwatch run 1 (17 Dec 2026): what the agent decided and what we checked by hand

20 flags, 9 verdicts queued, 10 refusals (F12), 1 provider error.

| Guide / step | Agent verdict | Checked by hand | Right? |
|---|---|---|---|
| titulo-eleitor / titulo-suspenso-e-direitos-politicos | outdated | Guide says CF art. 15 has 5 cases. EC 142, published 3 Dec 2026 (after the guide was consulted on 29 Nov), added inciso III-A. The snapshot shows "(Incluído pela Emenda Constitucional nº 142, de 2026)". | **yes, real outdated guide** |
| renda-autonomo / limite-de-faturamento-do-mei | outdated | LC 238/2026 sets the MEI limit at R$ 140.000, but its art. 10, I says that change applies **from 1 Jan 2028**. Today the limit is still R$ 81.000, so the guide is right now. | **no**: it should be "upcoming" |
| aviso-previo, cnh-vencida 268-A, nome-sujo, pensao-alimenticia, titulo-eleitor x2 | still_correct | the amendments touched other incisos or paragraphs | yes |
| carteira-trabalho-digital | check | The guide cites CLT arts. 428 and 433 but links only Lei 11.788/2008, the act that changed art. 428. Art. 433 came from Lei 11.180/2005 and has no link. | yes: one citation, two sources, one link |

What run 1 taught us: the `amending_act` tool returned only the opening of the act, so the model never saw the
vacatio legis clause. The tool now returns `effective_from`, parsed from the act's own "entra em vigor / produz
efeitos" article, and the agent has a fourth verdict, `upcoming`.

# Run 2 (same 20 flags, retries on refusal, effective dates on)

| Measure | Run 1 | Run 2 |
|---|---|---|
| Flags with a verdict | 9 of 20 | 16 of 20 |
| Runs that needed a retry | n/a | 9 of 20 (2 needed one retry, 7 needed two) |
| Flags still refused after 3 tries | n/a | 4 |
| MEI limit (LC 238, effects from 2028) | outdated (wrong) | **upcoming (right)** |

Three new problems, all fixed before run 3:
1. The agent queued `still_correct` for CLT art. 433 although `article_found` was false. That is a verdict without
   evidence. `queue_review` now refuses any verdict but `check` when the article was not found.
2. It wrote a step id with a typo (`...ainda-pefe-exame-medico`). `queue_review` now rejects ids not in the citation list.
3. Some refusals came after tool calls, so a retry re-queued the same verdict (2 duplicates). Retries now happen
   only when the refusal comes before any tool call.

# Runs 3 and 4 (only the flags that still had no verdict)

- Run 3 retried nothing, because OpenMinion's run metadata returns counters as strings (`tool_calls_count: "0"`), so
  `not "0"` was False. lexwatch now converts the counters with `int()` first.
- In run 4 the guard worked as intended. For CLT art. 433, which is not on the linked page, the agent first tried
  `still_correct`. `queue_review` refused it, and the agent queued `check` instead.
- Run 4 then hit the Gemini free-tier limit (HTTP 429) on the last 3 flags. Run 5 waits 8 minutes and paces 30 s.

# Final state, 17 Dec (out/final_verdicts.json)

19 guide steps behind the 20 flags. The cnh-vencida step cites arts. 147 and 159, so it raised two flags.

| Verdict | Steps |
|---|---|
| outdated | 1: titulo-eleitor / titulo-suspenso (EC 142/2026, checked by hand) |
| upcoming | 1: renda-autonomo / MEI limit (LC 238/2026, effects from 1 Jan 2028) |
| check | 2: carteira-trabalho-digital (art. 433 not on the linked page), licenca-paternidade (art. 392-D not on the linked page) |
| still_correct | 15 |

Runs 5 and 6 failed on the Gemini free-tier limit: 500 requests per day per model on Flash-Lite, then 429s on
Flash, and Gemma 4 returned 503 (high demand). Repeating the run 6 times to debug the agent used up the day's quota.
One clean pass costs about 150 calls. lexwatch no longer retries when the provider is rate limited.
