# long_brief: live, Cortensor Portal, model gemma4, 2026-12-19

- OpenMinion 0.1.27, lean settings on, provider: the profile's.
- 1 briefs of five agent turns each, run as: plain script, Outlast job.
- A turn may be tried 4 times in the job; the retry loop may use 20 turn attempts for a brief; a turn may take 900 s.
- Every request passed through a counting relay on 127.0.0.1; the numbers of requests are its.
- Paced to the provider's request allowance: at most 95 requests in any 2 hours and 950 in any 7 days. The run did not have to wait for room.

## Briefs

|  | plain script | Outlast job |
| --- | --- | --- |
| briefs run | 1 | 1 |
| briefs finished | 0 | 0 |
| turn attempts | 1 | 4 |
| turns that answered | 0 | 0 |
| model requests | 1 | 4 |
| requests per finished brief | n/a | n/a |
| unfinished briefs ended by | ProviderError: 1 | ProviderError: 1 |
| seconds per finished brief | n/a | n/a |
| seconds per answered request | n/a | n/a |

## Requests that failed

|  | plain script | Outlast job |
| --- | --- | --- |
| 429 | 0 | 0 |
| other 4xx | 0 | 0 |
| 5xx | 1 | 4 |
| no response | 0 | 0 |
| requests by kind | entry: 1 | entry: 4 |
| failed requests by kind | entry: 1 | entry: 4 |

# The job store's own record (python -m outlast report)

Times in this part are the store's own: waiting for the allowance is in them.

## Jobs

| state | jobs |
| --- | --- |
| DEAD | 1 |

## Steps

| step | jobs | attempts | most for one job | failed attempts by cause |
| --- | --- | --- | --- | --- |
| plan | 1 | 4 | 4 | ProviderError: 4 |

## Agent turns

- Turns that answered: 0 of 4 (0.0 %)
- Turns that failed, by cause: ProviderError: 4
- Answers read by the fallback: 0
- Turns a restart from the top would have run again: 0
- Seconds per turn that answered: none

## Outcomes

- Seconds from accepted to done, on the store's clock: none
- Jobs resting as dead, by cause: ProviderError: 1
