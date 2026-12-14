# Spam Sentry report: example/repo

8 items checked · 2 likely spam · 4 need a human look · 2 fine

## Summary

Based on the results from the triage_repo tool, here are the bullet points for the maintainer to look at first:

- There are 2 items flagged as likely spam, which appear to be crypto/airdrop-related issues with suspicious texts and links. These items should be reviewed closely.
- There are 4 items flagged for needs-review, which could indicate issues that need a closer look to ensure they do not contain spam-like characteristics or content.
- Keep in mind that these are just initial flags; the maintainer should thoroughly inspect these items for spam.

The maintainer should prioritize checking the flagged items for suspicious content, such as links, text, and user information. If you have any more questions or need further assistance, feel free to ask.

## Items

| # | Type | Score | Label | Title | Author | Reasons |
|---|---|---|---|---|---|---|
| [101](https://example.invalid/101) | issue | 100 | likely-spam | Claim your free airdrop now | @fresh-acct-1 | crypto/airdrop bait words: airdrop, claim free, claim your; uses a link shortener; account is 2 days old; author has no public repos; text is 75% the same as another author's item |
| [102](https://example.invalid/102) | issue | 100 | likely-spam | Claim your free airdrop now!! | @fresh-acct-2 | crypto/airdrop bait words: airdrop, claim free, claim your; uses a link shortener; account is 3 days old; author has no public repos; text is 75% the same as another author's item |
| [103](https://example.invalid/103) | pr | 38 | needs-review | Update README.md | @drive-by | account is 20 days old; author opened 3 items in this batch; trivial one-file PR with a generic title |
| [104](https://example.invalid/104) | pr | 38 | needs-review | Update README | @drive-by | account is 20 days old; author opened 3 items in this batch; trivial one-file PR with a generic title |
| [105](https://example.invalid/105) | pr | 38 | needs-review | Update readme.md | @drive-by | account is 20 days old; author opened 3 items in this batch; trivial one-file PR with a generic title |
| [108](https://example.invalid/108) | issue | 28 | needs-review | Docs: links | @link-poster | 5 links and little text; account is 45 days old |
| [106](https://example.invalid/106) | issue | 0 | ok | Session pool stalls after node restart | @longtime-dev | no spam signals |
| [107](https://example.invalid/107) | pr | 0 | ok | Fix retry backoff in router | @longtime-dev | no spam signals |

_Suggestions only. Spam Sentry never labels, closes or comments; a maintainer decides._

_OpenMinion session `spam-sentry-example-repo-1797045856` · run `5057af40c52b4994991894a42a2d02a4` · 8 model calls · attempt 1 · 36s_
