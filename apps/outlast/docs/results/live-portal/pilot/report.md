# long_brief: live, Cortensor Portal, model oss-20b, 2026-12-18

- OpenMinion 0.1.27, lean settings on, provider: the profile's.
- 1 briefs of five agent turns each, run as: plain script, Outlast job.
- A turn may be tried 4 times in the job; the retry loop may use 20 turn attempts for a brief; a turn may take 900 s.
- Every request passed through a counting relay on 127.0.0.1; the numbers of requests are its.

## Briefs

|  | plain script | Outlast job |
| --- | --- | --- |
| briefs run | 1 | 1 |
| briefs finished | 0 | 0 |
| turn attempts | 1 | 12 |
| turns that answered | 0 | 4 |
| model requests | 2 | 21 |
| requests per finished brief | n/a | n/a |
| unfinished briefs ended by | AgentOutputValidationError: 1 | OutputInvalid: 1 |
| seconds per finished brief | n/a | n/a |
| seconds per answered request | p50 77.049, p95 77.049 | p50 89.592, p95 144.994 |

## Requests that failed

|  | plain script | Outlast job |
| --- | --- | --- |
| 429 | 0 | 0 |
| other 4xx | 0 | 0 |
| 5xx | 1 | 9 |
| no response | 0 | 0 |
| requests by kind | entry: 1, freshness_classify: 1 | entry: 12, freshness_classify: 9 |

# The job store's own record (python -m outlast report)

## Jobs

| state | jobs |
| --- | --- |
| DEAD | 1 |

## Steps

| step | jobs | attempts | most for one job | failed attempts by cause |
| --- | --- | --- | --- | --- |
| plan | 1 | 4 | 4 | AgentOutputValidationError: 2, ProviderError: 1 |
| section_1 | 1 | 2 | 2 | ProviderError: 1 |
| section_2 | 1 | 1 | 1 | none |
| section_3 | 1 | 1 | 1 | none |
| check | 1 | 4 | 4 | AgentOutputValidationError: 2, OutputInvalid: 1, ProviderError: 1 |

## Agent turns

- Turns that answered: 4 of 12 (33.3 %)
- Turns that failed, by cause: AgentOutputValidationError: 4, OutputInvalid: 1, ProviderError: 3
- Answers read by the fallback: 1
- Turns a restart from the top would have run again: 13
- Seconds per turn that answered: p50 140.877 s, p95 174.058 s, longest 174.058 s (n = 4)

## Outcomes

- Seconds from accepted to done, on the store's clock: none
- Jobs resting as dead, by cause: OutputInvalid: 1
