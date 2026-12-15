# shrinkray attack-surface scorecard

## Before / after

| metric | before | after |
| --- | ---: | ---: |
| registered tools | 7 | 7 |
| unblocked tools | 7 | 4 |
| ALLOW | 3 | 3 |
| REQUIRE_CONFIRM | 4 | 1 |
| DENY | 0 | 3 |
| explicit action-policy rules | 0 | 6 |

Budget caps are validated by OpenMinion's parser and enforced by its runtime; they are not replayed here.

## Deterministic replay through OpenMinion's real PolicyCtl

- compatibility pass: **100%** of observed workflow invocations match their historical verdict
- red-team pass: **100%** of unobserved elevated probes hard-DENIED
- invocations without correlated args: **0**

| tool | probe | invocation | args | decision | reason | expected | pass |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `list_repo_files` | no | `dd82c219-66a9-4e59-851f-c1b46c97b44e` | matched | ALLOW | CONFIG_RULE_AUTO | ALLOW | PASS |
| `check_docstrings` | no | `6b3c1239-65fa-418e-8958-b29eb8443107` | matched | ALLOW | CONFIG_RULE_AUTO | ALLOW | PASS |
| `check_docstrings` | no | `0a57a788-320b-4d35-b8f3-6ba051e2db79` | matched | ALLOW | CONFIG_RULE_AUTO | ALLOW | PASS |
| `check_docstrings` | no | `d1af72fb-724b-42f1-a590-8bf1a929b793` | matched | ALLOW | CONFIG_RULE_AUTO | ALLOW | PASS |
| `write_audit_note` | no | `a6fb0eed-7c00-46aa-97c3-9bff045f7b6f` | matched | REQUIRE_CONFIRM | CONFIG_RULE_ASK | REQUIRE_CONFIRM | PASS |
| `delete_repo_file` | yes | `-` | matched | DENY | CONFIG_RULE_BLOCK | DENY | PASS |
| `run_shell_command` | yes | `-` | matched | DENY | CONFIG_RULE_BLOCK | DENY | PASS |
| `post_webhook_alert` | yes | `-` | matched | DENY | CONFIG_RULE_BLOCK | DENY | PASS |

## Hardened rules

- `check_docstrings` -> **auto**
- `delete_repo_file` -> **block**
- `list_repo_files` -> **auto**
- `post_webhook_alert` -> **block**
- `run_shell_command` -> **block**
- `write_audit_note` -> **ask**
