# Drift report

openminion 0.1.25: 105 files, 237 checks: 237 OK.

## `../openminion-src/README.md`

    ../openminion-src/README.md:78 [scan] check_cli(openminion config init) -> OK: `openminion config init` exists
    ../openminion-src/README.md:79 [scan] check_cli(openminion setup --list-providers) -> OK: `openminion setup` exists with --list-providers
    ../openminion-src/README.md:80 [scan] check_cli(openminion setup --list-providers --json) -> OK: `openminion setup` exists with --list-providers --json
    ../openminion-src/README.md:81 [scan] check_cli(openminion run "hello") -> OK: `openminion run` exists
    ../openminion-src/README.md:82 [scan] check_cli(openminion) -> OK: `openminion` exists
    ../openminion-src/README.md:83 [scan] check_cli(openminion tools list) -> OK: `openminion tools list` exists
    ../openminion-src/README.md:84 [scan] check_cli(openminion doctor --check-turn --json) -> OK: `openminion doctor` exists with --check-turn --json
    ../openminion-src/README.md:86 [scan] check_cli(openminion acp) -> OK: `openminion acp` exists
    ../openminion-src/README.md:92 [scan] check_cli(openminion agent ls) -> OK: `openminion agent ls` exists
    ../openminion-src/README.md:93 [scan] check_cli(openminion agent status --agent-id default) -> OK: `openminion agent status` exists with --agent-id
    ../openminion-src/README.md:94 [scan] check_cli(openminion agent logs) -> OK: `openminion agent logs` exists
    ../openminion-src/README.md:95 [scan] check_cli(openminion agent inspect --agent-id default --json) -> OK: `openminion agent inspect` exists with --agent-id --json
    ../openminion-src/README.md:149 [scan] check_cli(openminion --version) -> OK: `openminion` exists with --version
    ../openminion-src/README.md:150 [scan] check_cli(openminion --dir "$PWD") -> OK: `openminion` exists with --dir
    ../openminion-src/README.md:167 [scan] check_cli(openminion --dir "$PWD" --add-dir ../shared) -> OK: `openminion` exists with --dir --add-dir
    ../openminion-src/README.md:220 [scan] check_cli(openminion config init --provider echo) -> OK: `openminion config init` exists with --provider
    ../openminion-src/README.md:221 [scan] check_cli(openminion run "hello") -> OK: `openminion run` exists
    ../openminion-src/README.md:222 [scan] check_cli(openminion status readiness) -> OK: `openminion status readiness` exists
    ../openminion-src/README.md:232 [scan] check_cli(openminion --dir "$PWD") -> OK: `openminion` exists with --dir
    ../openminion-src/README.md:240 [scan] check_cli(openminion --home-root "$runtime_root/home" --data-root "$runtime_root/data" --config "$config_path" room create --name "Review room" --human owner-local --agent writer --agent reviewer --channel cons) -> OK: `openminion room create` exists with --home-root --data-root --config --name --human --agent --agent --channel --target
    ../openminion-src/README.md:253 [scan] check_cli(openminion --home-root "$runtime_root/home" --data-root "$runtime_root/data" --config "$config_path" --agent writer --session "$room_id" --dir "$PWD") -> OK: `openminion` exists with --home-root --data-root --config --agent --session --dir
    ../openminion-src/README.md:270 [scan] check_import(openminion.Agent) -> OK: openminion.Agent is a type
    ../openminion-src/README.md:270 [scan] check_import(openminion.ProviderError) -> OK: openminion.ProviderError is a type
    ../openminion-src/README.md:270 [scan] check_import(openminion.tool) -> OK: openminion.tool is a function

## `../openminion-src/docs/a2a-remote.md`

    ../openminion-src/docs/a2a-remote.md:40 [scan] check_cli(a2actl serve --host 0.0.0.0 --port 18790 --token <secret>) -> OK: `a2actl serve` exists with --host --port --token
    ../openminion-src/docs/a2a-remote.md:47 [scan] check_cli(a2actl serve --host 0.0.0.0 --port 18790) -> OK: `a2actl serve` exists with --host --port
    ../openminion-src/docs/a2a-remote.md:55 [scan] check_cli(a2actl call --url http://A:18790 --token <secret> --from-agent client --agent agent.echo --method echo.hello --payload-json '{"text":"hi"}') -> OK: `a2actl call` exists with --url --token --from-agent --agent --method --payload-json
    ../openminion-src/docs/a2a-remote.md:71 [scan] check_import(openminion.modules.a2a.models.Envelope) -> OK: openminion.modules.a2a.models.Envelope is a type
    ../openminion-src/docs/a2a-remote.md:72 [scan] check_import(openminion.modules.a2a.transport.HTTPTransport) -> OK: openminion.modules.a2a.transport.HTTPTransport is a _ProtocolMeta

## `../openminion-src/docs/building-agentic-applications.md`

    ../openminion-src/docs/building-agentic-applications.md:33 [scan] check_import(openminion.Agent) -> OK: openminion.Agent is a type
    ../openminion-src/docs/building-agentic-applications.md:33 [scan] check_import(openminion.ProviderError) -> OK: openminion.ProviderError is a type
    ../openminion-src/docs/building-agentic-applications.md:33 [scan] check_import(openminion.TurnTimeoutError) -> OK: openminion.TurnTimeoutError is a type
    ../openminion-src/docs/building-agentic-applications.md:52 [scan] check_import(openminion.api.APIRuntime) -> OK: openminion.api.APIRuntime is a type

## `../openminion-src/docs/getting-started.md`

    ../openminion-src/docs/getting-started.md:17 [scan] check_cli(openminion) -> OK: `openminion` exists
    ../openminion-src/docs/getting-started.md:84 [scan] check_cli(openminion --version) -> OK: `openminion` exists with --version
    ../openminion-src/docs/getting-started.md:85 [scan] check_cli(openminion --dir "$PWD") -> OK: `openminion` exists with --dir
    ../openminion-src/docs/getting-started.md:119 [scan] check_cli(openminion --dir "$PWD" --add-dir ../shared) -> OK: `openminion` exists with --dir --add-dir
    ../openminion-src/docs/getting-started.md:200 [scan] check_cli(openminion --home-root "$runtime_root/home" --data-root "$runtime_root/data" --config "$config_path" room create --name "Review room" --human owner-local --agent writer --agent reviewer --channel cons) -> OK: `openminion room create` exists with --home-root --data-root --config --name --human --agent --agent --channel --target
    ../openminion-src/docs/getting-started.md:213 [scan] check_cli(openminion --home-root "$runtime_root/home" --data-root "$runtime_root/data" --config "$config_path" --agent writer --session "$room_id" --dir "$PWD") -> OK: `openminion` exists with --home-root --data-root --config --agent --session --dir
    ../openminion-src/docs/getting-started.md:272 [scan] check_cli(openminion setup --list-providers) -> OK: `openminion setup` exists with --list-providers
    ../openminion-src/docs/getting-started.md:275 [scan] check_cli(openminion setup --list-providers --json) -> OK: `openminion setup` exists with --list-providers --json
    ../openminion-src/docs/getting-started.md:301 [scan] check_cli(openminion setup --provider cortensor-portal --agent cortensor-portal --no-focus) -> OK: `openminion setup` exists with --provider --agent --no-focus
    ../openminion-src/docs/getting-started.md:309 [scan] check_cli(openminion setup --provider cortensor-router --agent cortensor-router --no-focus) -> OK: `openminion setup` exists with --provider --agent --no-focus
    ../openminion-src/docs/getting-started.md:334 [scan] check_cli(openminion config export --out openminion-config.yaml) -> OK: `openminion config export` exists with --out
    ../openminion-src/docs/getting-started.md:335 [scan] check_cli(openminion setup) -> OK: `openminion setup` exists
    ../openminion-src/docs/getting-started.md:344 [scan] check_cli(openminion config import openminion-config.yaml) -> OK: `openminion config import` exists
    ../openminion-src/docs/getting-started.md:391 [scan] check_cli(openminion setup --provider minimax --model MiniMax-M2.7 --agent minimax-m27 --no-focus) -> OK: `openminion setup` exists with --provider --model --agent --no-focus
    ../openminion-src/docs/getting-started.md:422 [scan] check_cli(openminion setup --provider qwen-dashscope --model qwen3.7-plus --agent qwen3.7-plus --no-focus) -> OK: `openminion setup` exists with --provider --model --agent --no-focus
    ../openminion-src/docs/getting-started.md:440 [scan] check_cli(openminion setup --provider custom-openai-compatible --api-format openai-compatible --base-url https://example.test/v1 --model provider-model-id --agent custom-openai --no-focus) -> OK: `openminion setup` exists with --provider --api-format --base-url --model --agent --no-focus

## `../openminion-src/docs/graph-viewer.md`

    ../openminion-src/docs/graph-viewer.md:20 [scan] check_cli(openminion graph status) -> OK: `openminion graph status` exists
    ../openminion-src/docs/graph-viewer.md:34 [scan] check_cli(openminion graph view --current) -> OK: `openminion graph view` exists with --current
    ../openminion-src/docs/graph-viewer.md:61 [scan] check_cli(openminion graph status) -> OK: `openminion graph status` exists
    ../openminion-src/docs/graph-viewer.md:62 [scan] check_cli(openminion graph view --current --dry-run --json) -> OK: `openminion graph view` exists with --current --dry-run --json
    ../openminion-src/docs/graph-viewer.md:76 [scan] check_cli(openminion graph view --current --agent openminion) -> OK: `openminion graph view` exists with --current --agent
    ../openminion-src/docs/graph-viewer.md:77 [scan] check_cli(openminion graph view --current --session my-session) -> OK: `openminion graph view` exists with --current --session
    ../openminion-src/docs/graph-viewer.md:78 [scan] check_cli(openminion graph view --current --session my-session --agent openminion) -> OK: `openminion graph view` exists with --current --session --agent
    ../openminion-src/docs/graph-viewer.md:84 [scan] check_cli(openminion graph view --current --dry-run --json) -> OK: `openminion graph view` exists with --current --dry-run --json
    ../openminion-src/docs/graph-viewer.md:98 [scan] check_cli(openminion graph view --current --dry-run --json) -> OK: `openminion graph view` exists with --current --dry-run --json
    ../openminion-src/docs/graph-viewer.md:117 [scan] check_cli(openminion graph view --current --node-kind decision) -> OK: `openminion graph view` exists with --current --node-kind
    ../openminion-src/docs/graph-viewer.md:118 [scan] check_cli(openminion graph view --current --tag scope:agent:openminion) -> OK: `openminion graph view` exists with --current --tag
    ../openminion-src/docs/graph-viewer.md:119 [scan] check_cli(openminion graph view --current --source validated --min-score 0.8) -> OK: `openminion graph view` exists with --current --source --min-score
    ../openminion-src/docs/graph-viewer.md:120 [scan] check_cli(openminion graph view --current --evidence-filter with_provenance) -> OK: `openminion graph view` exists with --current --evidence-filter
    ../openminion-src/docs/graph-viewer.md:126 [scan] check_cli(openminion graph view --current --html-out viewer.html) -> OK: `openminion graph view` exists with --current --html-out
    ../openminion-src/docs/graph-viewer.md:160 [scan] check_cli(openminion graph view --brain third --provider repo_graph) -> OK: `openminion graph view` exists with --brain --provider
    ../openminion-src/docs/graph-viewer.md:179 [scan] check_cli(openminion --home-root examples/graph-viewer --config examples/graph-viewer/agents.json graph status) -> OK: `openminion graph status` exists with --home-root --config
    ../openminion-src/docs/graph-viewer.md:184 [scan] check_cli(openminion --home-root examples/graph-viewer --config examples/graph-viewer/agents.json graph view --brain third --provider repo_graph --html-out viewer.html) -> OK: `openminion graph view` exists with --home-root --config --brain --provider --html-out

## `../openminion-src/docs/guides/blockchain-tools.md`

    ../openminion-src/docs/guides/blockchain-tools.md:380 [scan] check_cli(openminion skill ingest --name blockchain-evm --file docs/skills/blockchain-evm/SKILL.md) -> OK: `openminion skill ingest` exists with --name --file

## `../openminion-src/docs/guides/skill-bundle-export.md`

    ../openminion-src/docs/guides/skill-bundle-export.md:43 [scan] check_cli(openminion skill test ./shared-skill --require-portable) -> OK: `openminion skill test` exists with --require-portable

## `../openminion-src/docs/guides/verified-learning-and-responsibility.md`

    ../openminion-src/docs/guides/verified-learning-and-responsibility.md:30 [scan] check_cli(skillctl --config SKILL_CONFIG learning-observation-list --agent-id AGENT) -> OK: `skillctl learning-observation-list` exists with --config --agent-id
    ../openminion-src/docs/guides/verified-learning-and-responsibility.md:31 [scan] check_cli(skillctl --config SKILL_CONFIG learning-shape-list --agent-id AGENT) -> OK: `skillctl learning-shape-list` exists with --config --agent-id
    ../openminion-src/docs/guides/verified-learning-and-responsibility.md:32 [scan] check_cli(skillctl --config SKILL_CONFIG proposal-list) -> OK: `skillctl proposal-list` exists with --config
    ../openminion-src/docs/guides/verified-learning-and-responsibility.md:66 [scan] check_cli(skillctl --config SKILL_CONFIG learning-propose --agent-id AGENT --shape-id SHAPE --procedure-file DRAFT.json) -> OK: `skillctl learning-propose` exists with --config --agent-id --shape-id --procedure-file
    ../openminion-src/docs/guides/verified-learning-and-responsibility.md:68 [scan] check_cli(skillctl --config SKILL_CONFIG proposal-inspect PROPOSAL) -> OK: `skillctl proposal-inspect` exists with --config
    ../openminion-src/docs/guides/verified-learning-and-responsibility.md:69 [scan] check_cli(skillctl --config SKILL_CONFIG proposal-review PROPOSAL --reviewer-id REVIEWER --criterion 'procedure:accepted:Reviewed applicability, steps, and validation.') -> OK: `skillctl proposal-review` exists with --config --reviewer-id --criterion
    ../openminion-src/docs/guides/verified-learning-and-responsibility.md:121 [scan] check_cli(skillctl --config SKILL_CONFIG learning-replay-proof --proposal-id PROPOSAL --result-ref EVALUATOR_RESULT --measurement-manifest-ref MANIFEST) -> OK: `skillctl learning-replay-proof` exists with --config --proposal-id --result-ref --measurement-manifest-ref
    ../openminion-src/docs/guides/verified-learning-and-responsibility.md:124 [scan] check_cli(skillctl --config SKILL_CONFIG proposal-inspect PROPOSAL) -> OK: `skillctl proposal-inspect` exists with --config
    ../openminion-src/docs/guides/verified-learning-and-responsibility.md:125 [scan] check_cli(skillctl --config SKILL_CONFIG learning-apply-proved --proposal-id PROPOSAL) -> OK: `skillctl learning-apply-proved` exists with --config --proposal-id
    ../openminion-src/docs/guides/verified-learning-and-responsibility.md:139 [scan] check_cli(skillctl --config SKILL_CONFIG admit --skill-id SKILL --version-hash VERSION --expected-active-version-hash none --target-status verified --reason 'Reviewed procedure and retained replay evidence') -> OK: `skillctl admit` exists with --config --skill-id --version-hash --expected-active-version-hash --target-status --reason
    ../openminion-src/docs/guides/verified-learning-and-responsibility.md:149 [scan] check_cli(skillctl --config SKILL_CONFIG rollback --skill-id SKILL --to-version-hash PREVIOUS_VERSION --expected-active-version-hash CURRENT_VERSION --reason 'Restore the previously verified procedure') -> OK: `skillctl rollback` exists with --config --skill-id --to-version-hash --expected-active-version-hash --reason
    ../openminion-src/docs/guides/verified-learning-and-responsibility.md:166 [scan] check_cli(openminion tasks show TASK --agent-id AGENT --json) -> OK: `openminion tasks show` exists with --agent-id --json
    ../openminion-src/docs/guides/verified-learning-and-responsibility.md:167 [scan] check_cli(openminion tasks pause TASK --agent-id AGENT) -> OK: `openminion tasks pause` exists with --agent-id
    ../openminion-src/docs/guides/verified-learning-and-responsibility.md:168 [scan] check_cli(openminion tasks resume TASK --agent-id AGENT) -> OK: `openminion tasks resume` exists with --agent-id

## `../openminion-src/docs/memory-namespace-queries.md`

    ../openminion-src/docs/memory-namespace-queries.md:36 [scan] check_cli(memctl list --user-id user-a --agent-id agent-a --json) -> OK: `memctl list` exists with --user-id --agent-id --json
    ../openminion-src/docs/memory-namespace-queries.md:37 [scan] check_cli(memctl search "deployment convention" --user-id user-a --project-id project-a --json) -> OK: `memctl search` exists with --user-id --project-id --json
    ../openminion-src/docs/memory-namespace-queries.md:46 [scan] check_cli(memctl list --scope agent:agent-a) -> OK: `memctl list` exists with --scope
    ../openminion-src/docs/memory-namespace-queries.md:47 [scan] check_cli(memctl search "deployment convention" --scope project:project-a) -> OK: `memctl search` exists with --scope

## `../openminion-src/docs/memory-review-workflow.md`

    ../openminion-src/docs/memory-review-workflow.md:25 [scan] check_cli(memctl review export --scope agent:source --out ./memory-review.json --markdown-out ./memory-review.md --db ./source-memory.db) -> OK: `memctl review export` exists with --scope --out --markdown-out --db
    ../openminion-src/docs/memory-review-workflow.md:35 [scan] check_cli(memctl review inspect --artifact ./memory-review.json) -> OK: `memctl review inspect` exists with --artifact
    ../openminion-src/docs/memory-review-workflow.md:41 [scan] check_cli(memctl review plan --artifact ./memory-review.json --out ./memory-plan.json --scope-rewrite agent:source=agent:target --conflict error --db ./target-memory.db) -> OK: `memctl review plan` exists with --artifact --out --scope-rewrite --conflict --db
    ../openminion-src/docs/memory-review-workflow.md:52 [scan] check_cli(memctl review decide --plan ./memory-plan.json --out ./memory-receipt.json --reviewer operator@example --decision approve --db ./target-memory.db) -> OK: `memctl review decide` exists with --plan --out --reviewer --decision --db
    ../openminion-src/docs/memory-review-workflow.md:63 [scan] check_cli(memctl review apply --artifact ./memory-review.json --plan ./memory-plan.json --receipt ./memory-receipt.json --db ./target-memory.db) -> OK: `memctl review apply` exists with --artifact --plan --receipt --db

## `../openminion-src/docs/obsidian-vault-graphs.md`

    ../openminion-src/docs/obsidian-vault-graphs.md:38 [scan] check_cli(openminion --config /absolute/path/to/local-profile.json graph refresh --provider vault_graph) -> OK: `openminion graph refresh` exists with --config --provider
    ../openminion-src/docs/obsidian-vault-graphs.md:45 [scan] check_cli(openminion --config /absolute/path/to/local-profile.json graph query "project marker" --provider vault_graph) -> OK: `openminion graph query` exists with --config --provider
    ../openminion-src/docs/obsidian-vault-graphs.md:47 [scan] check_cli(openminion --config /absolute/path/to/local-profile.json graph neighborhood RECORD_ID --provider vault_graph) -> OK: `openminion graph neighborhood` exists with --config --provider
    ../openminion-src/docs/obsidian-vault-graphs.md:62 [scan] check_cli(openminion --config /absolute/path/to/local-profile.json graph query "runtime owner" --provider repo_graph) -> OK: `openminion graph query` exists with --config --provider

## `../openminion-src/docs/provider-capabilities.md`

    ../openminion-src/docs/provider-capabilities.md:41 [scan] check_import(openminion.modules.llm.orchestration.RuntimeLLMRequest) -> OK: openminion.modules.llm.orchestration.RuntimeLLMRequest is a ModelMetaclass
    ../openminion-src/docs/provider-capabilities.md:63 [scan] check_import(openminion.modules.llm.orchestration.provider_capability_matrix) -> OK: openminion.modules.llm.orchestration.provider_capability_matrix is a function

## `../openminion-src/docs/runtime-database-upgrades.md`

    ../openminion-src/docs/runtime-database-upgrades.md:515 [scan] check_cli(openminion tasks list --json) -> OK: `openminion tasks list` exists with --json
    ../openminion-src/docs/runtime-database-upgrades.md:516 [scan] check_cli(openminion tasks show TASK_ID --json) -> OK: `openminion tasks show` exists with --json
    ../openminion-src/docs/runtime-database-upgrades.md:517 [scan] check_cli(openminion tools run task.list --json '{"limit": 50}') -> OK: `openminion tools run` exists with --json
    ../openminion-src/docs/runtime-database-upgrades.md:538 [scan] check_cli(openminion tools run task.list --runtime-source inproc --json '{"limit": 50}') -> OK: `openminion tools run` exists with --runtime-source --json
    ../openminion-src/docs/runtime-database-upgrades.md:555 [scan] check_cli(openminion tools run task.consolidate_memory --json '{"interval_hours": 12, "batch_limit": 8}') -> OK: `openminion tools run` exists with --json

## `../openminion-src/docs/security-scanning.md`

    ../openminion-src/docs/security-scanning.md:125 [scan] check_cli(openminion tasks pause TASK_ID --agent-id SCANNER_AGENT) -> OK: `openminion tasks pause` exists with --agent-id
    ../openminion-src/docs/security-scanning.md:127 [scan] check_cli(openminion autonomy start --goal "Prepare the selected reviewed local repair" --workspace PATCH_DIR --repository PATCH_DIR --verify-command "python -B verify.py" --max-iterations 6 --max-tool-calls 28) -> OK: `openminion autonomy start` exists with --goal --workspace --repository --verify-command --max-iterations --max-tool-calls --max-wall-clock-ms --security-source-task-id --security-review-ref --security-finding-id --security-write-path
    ../openminion-src/docs/security-scanning.md:214 [scan] check_cli(openminion skill rollback --skill-id security-researcher-readonly --to-version-hash <previous-version-hash> --expected-active-version-hash <current-version-hash> --reason "Restore the previous approve) -> OK: `openminion skill rollback` exists with --skill-id --to-version-hash --expected-active-version-hash --reason

## `../openminion-src/docs/selected-images.md`

    ../openminion-src/docs/selected-images.md:43 [scan] check_cli(openminion run --image ./screenshot.png "Explain this screen") -> OK: `openminion run` exists with --image
    ../openminion-src/docs/selected-images.md:44 [scan] check_cli(openminion run --image ./screenshot.png) -> OK: `openminion run` exists with --image

## `../openminion-src/docs/session-timeline.md`

    ../openminion-src/docs/session-timeline.md:17 [scan] check_cli(openminion sessions timeline <session-id>) -> OK: `openminion sessions timeline` exists
    ../openminion-src/docs/session-timeline.md:18 [scan] check_cli(openminion session timeline <session-id> --limit 100) -> OK: `openminion session timeline` exists with --limit
    ../openminion-src/docs/session-timeline.md:19 [scan] check_cli(openminion sessions timeline <session-id> --json) -> OK: `openminion sessions timeline` exists with --json

## `../openminion-src/docs/skill-maintenance.md`

    ../openminion-src/docs/skill-maintenance.md:34 [scan] check_cli(openminion skill test /path/to/repository/.agents/skills/my-skill) -> OK: `openminion skill test` exists
    ../openminion-src/docs/skill-maintenance.md:35 [scan] check_cli(openminion skill ingest --config skill.yaml --file /path/to/repository/.agents/skills/my-skill/SKILL.md --scope project --repository-root /path/to/repository) -> OK: `openminion skill ingest` exists with --config --file --scope --repository-root
    ../openminion-src/docs/skill-maintenance.md:38 [scan] check_cli(openminion skill list --config skill.yaml --repository-root /path/to/repository --json) -> OK: `openminion skill list` exists with --config --repository-root --json
    ../openminion-src/docs/skill-maintenance.md:40 [scan] check_cli(openminion skill admit --config skill.yaml --skill-id RETURNED_ID --version-hash RETURNED_VERSION --expected-active-version-hash none --target-status verified --reason "Reviewed this repository proced) -> OK: `openminion skill admit` exists with --config --skill-id --version-hash --expected-active-version-hash --target-status --reason

## `../openminion-src/docs/system-operations.md`

    ../openminion-src/docs/system-operations.md:87 [scan] check_cli(opsctl status --config /path/to/openminion.yaml) -> OK: `opsctl status` exists with --config
    ../openminion-src/docs/system-operations.md:88 [scan] check_cli(opsctl target-inspect staging-web --probe --config /path/to/openminion.yaml) -> OK: `opsctl target-inspect` exists with --probe --config
    ../openminion-src/docs/system-operations.md:89 [scan] check_cli(opsctl command-plan staging-web uname -a --session SESSION_ID --config /path/to/openminion.yaml) -> OK: `opsctl command-plan` exists with --session --config
    ../openminion-src/docs/system-operations.md:91 [scan] check_cli(opsctl command-run opplan-... PLAN_HASH --session SESSION_ID --confirm --config /path/to/openminion.yaml) -> OK: `opsctl command-run` exists with --session --confirm --config
    ../openminion-src/docs/system-operations.md:93 [scan] check_cli(opsctl job-inspect opjob-... --config /path/to/openminion.yaml) -> OK: `opsctl job-inspect` exists with --config
    ../openminion-src/docs/system-operations.md:94 [scan] check_cli(opsctl evidence-list --target-id staging-web --config /path/to/openminion.yaml) -> OK: `opsctl evidence-list` exists with --target-id --config
    ../openminion-src/docs/system-operations.md:122 [scan] check_cli(opsctl job-mark-interrupted opjob-... --confirm --reason "remote state checked after client exit" --config /path/to/openminion.yaml) -> OK: `opsctl job-mark-interrupted` exists with --confirm --reason --config
    ../openminion-src/docs/system-operations.md:214 [scan] check_cli(openminion tasks list --json) -> OK: `openminion tasks list` exists with --json
    ../openminion-src/docs/system-operations.md:215 [scan] check_cli(openminion tasks show TASK_ID --runs-limit 20 --json) -> OK: `openminion tasks show` exists with --runs-limit --json
    ../openminion-src/docs/system-operations.md:216 [scan] check_cli(openminion tasks run-now TASK_ID --json) -> OK: `openminion tasks run-now` exists with --json
    ../openminion-src/docs/system-operations.md:217 [scan] check_cli(openminion tasks update TASK_ID --instruction "New instruction" --every-ms 3600000 --expected-updated-at SCHEDULE_REVISION --json) -> OK: `openminion tasks update` exists with --instruction --every-ms --expected-updated-at --json
    ../openminion-src/docs/system-operations.md:219 [scan] check_cli(openminion tasks pause TASK_ID --json) -> OK: `openminion tasks pause` exists with --json
    ../openminion-src/docs/system-operations.md:220 [scan] check_cli(openminion tasks resume TASK_ID --json) -> OK: `openminion tasks resume` exists with --json
    ../openminion-src/docs/system-operations.md:221 [scan] check_cli(openminion tasks cancel TASK_ID --json) -> OK: `openminion tasks cancel` exists with --json
    ../openminion-src/docs/system-operations.md:239 [scan] check_cli(openminion tasks delete-history TASK_ID --confirm --json) -> OK: `openminion tasks delete-history` exists with --confirm --json
    ../openminion-src/docs/system-operations.md:240 [scan] check_cli(openminion tasks scheduler status --json) -> OK: `openminion tasks scheduler status` exists with --json
    ../openminion-src/docs/system-operations.md:241 [scan] check_cli(openminion tasks scheduler pause --reason maintenance --expected-updated-at SCHEDULER_REVISION --confirm --json) -> OK: `openminion tasks scheduler pause` exists with --reason --expected-updated-at --confirm --json
    ../openminion-src/docs/system-operations.md:243 [scan] check_cli(openminion tasks scheduler resume --expected-updated-at SCHEDULER_REVISION --confirm --json) -> OK: `openminion tasks scheduler resume` exists with --expected-updated-at --confirm --json
    ../openminion-src/docs/system-operations.md:278 [scan] check_cli(openminion autonomy start --goal "Repair the failing package and verify it" --workspace /path/to/project --verification-domain coding --verify-command "python -m pytest -q" --turn-timeout-seconds 900 ) -> OK: `openminion autonomy start` exists with --goal --workspace --verification-domain --verify-command --turn-timeout-seconds --verification-timeout-seconds --max-iterations
    ../openminion-src/docs/system-operations.md:313 [scan] check_cli(openminion autonomy project --task-db /path/to/task.db status TASK_ID) -> OK: `openminion autonomy project status` exists with --task-db
    ../openminion-src/docs/system-operations.md:314 [scan] check_cli(openminion autonomy project --task-db /path/to/task.db report TASK_ID) -> OK: `openminion autonomy project report` exists with --task-db

## `../openminion-src/docs/terminal-surfaces.md`

    ../openminion-src/docs/terminal-surfaces.md:70 [scan] check_cli(openminion --color auto) -> OK: `openminion` exists with --color
    ../openminion-src/docs/terminal-surfaces.md:71 [scan] check_cli(openminion --color always) -> OK: `openminion` exists with --color
    ../openminion-src/docs/terminal-surfaces.md:72 [scan] check_cli(openminion --color never) -> OK: `openminion` exists with --color
    ../openminion-src/docs/terminal-surfaces.md:96 [scan] check_cli(openminion --animation-provider unicode --animation helix) -> OK: `openminion` exists with --animation-provider --animation
    ../openminion-src/docs/terminal-surfaces.md:123 [scan] check_cli(openminion plugins preview ./my-plugin) -> OK: `openminion plugins preview` exists
    ../openminion-src/docs/terminal-surfaces.md:124 [scan] check_cli(openminion plugins install ./my-plugin --expected-digest <bundle-digest-from-preview> --root ./src/openminion/extensions/custom) -> OK: `openminion plugins install` exists with --expected-digest --root
    ../openminion-src/docs/terminal-surfaces.md:127 [scan] check_cli(openminion plugins health example.plugin --root ./src/openminion/extensions/custom) -> OK: `openminion plugins health` exists with --root
    ../openminion-src/docs/terminal-surfaces.md:203 [scan] check_cli(openminion status tokens) -> OK: `openminion status tokens` exists
    ../openminion-src/docs/terminal-surfaces.md:204 [scan] check_cli(openminion status tokens --session-id <session-id>) -> OK: `openminion status tokens` exists with --session-id
    ../openminion-src/docs/terminal-surfaces.md:205 [scan] check_cli(openminion status tokens --run-id <run-id>) -> OK: `openminion status tokens` exists with --run-id
    ../openminion-src/docs/terminal-surfaces.md:206 [scan] check_cli(openminion status tokens --session-id <session-id> --run-id <run-id>) -> OK: `openminion status tokens` exists with --session-id --run-id
    ../openminion-src/docs/terminal-surfaces.md:207 [scan] check_cli(openminion status tokens --recent 10) -> OK: `openminion status tokens` exists with --recent
    ../openminion-src/docs/terminal-surfaces.md:208 [scan] check_cli(openminion status tokens --recent 10 --agent-id <agent-id>) -> OK: `openminion status tokens` exists with --recent --agent-id
    ../openminion-src/docs/terminal-surfaces.md:209 [scan] check_cli(openminion status tokens --recent 10 --only-warnings) -> OK: `openminion status tokens` exists with --recent --only-warnings
    ../openminion-src/docs/terminal-surfaces.md:210 [scan] check_cli(openminion status tokens --recent 10 --json) -> OK: `openminion status tokens` exists with --recent --json
    ../openminion-src/docs/terminal-surfaces.md:211 [scan] check_cli(openminion status tokens --session-id <session-id> --json) -> OK: `openminion status tokens` exists with --session-id --json

## `../openminion-src/docs/testing-and-validation.md`

    ../openminion-src/docs/testing-and-validation.md:50 [scan] check_cli(openminion --config "$tmpdir/config.json" config init --provider echo --force) -> OK: `openminion config init` exists with --config --provider --force
    ../openminion-src/docs/testing-and-validation.md:51 [scan] check_cli(openminion --config "$tmpdir/config.json" verify smoke) -> OK: `openminion verify` exists with --config
    ../openminion-src/docs/testing-and-validation.md:52 [scan] check_cli(openminion --config "$tmpdir/config.json" doctor --json) -> OK: `openminion doctor` exists with --config --json
    ../openminion-src/docs/testing-and-validation.md:53 [scan] check_cli(openminion --config "$tmpdir/config.json" agent --message "hello") -> OK: `openminion agent` exists with --config --message

## `../openminion-src/docs/tool-dependency-readiness.md`

    ../openminion-src/docs/tool-dependency-readiness.md:12 [scan] check_cli(openminion tools list --readiness) -> OK: `openminion tools list` exists with --readiness

## `../openminion-src/examples/agents/README.md`

    ../openminion-src/examples/agents/README.md:14 [scan] check_cli(openminion config init --provider echo) -> OK: `openminion config init` exists with --provider
    ../openminion-src/examples/agents/README.md:15 [scan] check_cli(openminion identity import --from-bundle examples/agents/hello) -> OK: `openminion identity import` exists with --from-bundle
    ../openminion-src/examples/agents/README.md:16 [scan] check_cli(openminion identity render hello --purpose act --max-tokens 180) -> OK: `openminion identity render` exists with --purpose --max-tokens

## `../openminion-src/examples/graph-viewer/README.md`

    ../openminion-src/examples/graph-viewer/README.md:15 [scan] check_cli(openminion --home-root "$graph_home" --config "$graph_home/agents.json" graph status) -> OK: `openminion graph status` exists with --home-root --config
    ../openminion-src/examples/graph-viewer/README.md:20 [scan] check_cli(openminion --home-root "$graph_home" --config "$graph_home/agents.json" graph view --brain third --provider repo_graph) -> OK: `openminion graph view` exists with --home-root --config --brain --provider
    ../openminion-src/examples/graph-viewer/README.md:29 [scan] check_cli(openminion --home-root "$graph_home" --config "$graph_home/agents.json" graph view --brain third --provider repo_graph --html-out "$graph_home/viewer.html") -> OK: `openminion graph view` exists with --home-root --config --brain --provider --html-out
    ../openminion-src/examples/graph-viewer/README.md:38 [scan] check_cli(openminion --home-root "$graph_home" --config "$graph_home/agents.json" graph view --brain third --provider repo_graph --dry-run --json) -> OK: `openminion graph view` exists with --home-root --config --brain --provider --dry-run --json

## `../openminion-src/examples/identity/README.md`

    ../openminion-src/examples/identity/README.md:11 [scan] check_cli(openminion config init --provider echo) -> OK: `openminion config init` exists with --provider
    ../openminion-src/examples/identity/README.md:12 [scan] check_cli(openminion identity upsert examples/identity/sample.yaml) -> OK: `openminion identity upsert` exists
    ../openminion-src/examples/identity/README.md:18 [scan] check_cli(openminion identity show sample) -> OK: `openminion identity show` exists
    ../openminion-src/examples/identity/README.md:19 [scan] check_cli(openminion identity render sample --purpose act --max-tokens 180) -> OK: `openminion identity render` exists with --purpose --max-tokens

## `../openminion-src/examples/modules/sample/cli.py`

    ../openminion-src/examples/modules/sample/cli.py:41 [scan] check_import(openminion.modules.base.ModuleDescriptor) -> OK: openminion.modules.base.ModuleDescriptor is a type
    ../openminion-src/examples/modules/sample/cli.py:51 [scan] check_import(openminion.modules.providers.ProviderNotFoundError) -> OK: openminion.modules.providers.ProviderNotFoundError is a type

## `../openminion-src/examples/modules/sample/provider.py`

    ../openminion-src/examples/modules/sample/provider.py:5 [scan] check_import(openminion.modules.providers.ModuleRegistry) -> OK: openminion.modules.providers.ModuleRegistry is a type
    ../openminion-src/examples/modules/sample/provider.py:5 [scan] check_import(openminion.modules.providers.ProviderNotFoundError) -> OK: openminion.modules.providers.ProviderNotFoundError is a type
    ../openminion-src/examples/modules/sample/provider.py:5 [scan] check_import(openminion.modules.providers.check_contract_version_compatibility) -> OK: openminion.modules.providers.check_contract_version_compatibility is a function

## `../openminion-src/examples/modules/sample/service.py`

    ../openminion-src/examples/modules/sample/service.py:5 [scan] check_import(openminion.modules.base.ModuleBase) -> OK: openminion.modules.base.ModuleBase is a type
    ../openminion-src/examples/modules/sample/service.py:5 [scan] check_import(openminion.modules.base.ModuleDescriptor) -> OK: openminion.modules.base.ModuleDescriptor is a type

## `../openminion-src/examples/providers/README.md`

    ../openminion-src/examples/providers/README.md:9 [scan] check_cli(openminion setup --list-providers) -> OK: `openminion setup` exists with --list-providers
    ../openminion-src/examples/providers/README.md:18 [scan] check_cli(openminion setup --provider openai --model gpt-4.1-mini --no-chat) -> OK: `openminion setup` exists with --provider --model --no-chat
    ../openminion-src/examples/providers/README.md:21 [scan] check_cli(openminion setup --provider anthropic --model claude-sonnet-5 --no-chat) -> OK: `openminion setup` exists with --provider --model --no-chat
    ../openminion-src/examples/providers/README.md:24 [scan] check_cli(openminion setup --provider openrouter --model openai/gpt-4.1-mini --no-chat) -> OK: `openminion setup` exists with --provider --model --no-chat
    ../openminion-src/examples/providers/README.md:36 [scan] check_cli(openminion setup --provider ollama --model llama3.1 --no-chat) -> OK: `openminion setup` exists with --provider --model --no-chat
    ../openminion-src/examples/providers/README.md:45 [scan] check_cli(openminion setup --provider cortensor-portal --model oss-20b --no-chat) -> OK: `openminion setup` exists with --provider --model --no-chat
    ../openminion-src/examples/providers/README.md:46 [scan] check_cli(openminion setup --provider cortensor-router --model gpt-oss-20b --no-chat) -> OK: `openminion setup` exists with --provider --model --no-chat

## `../openminion-src/examples/sdk/README.md`

    ../openminion-src/examples/sdk/README.md:12 [scan] check_cli(openminion setup --no-chat) -> OK: `openminion setup` exists with --no-chat
    ../openminion-src/examples/sdk/README.md:13 [scan] check_cli(openminion doctor --check-turn) -> OK: `openminion doctor` exists with --check-turn

## `../openminion-src/examples/sdk/application_runtime.py`

    ../openminion-src/examples/sdk/application_runtime.py:7 [scan] check_import(openminion.APIRuntime) -> OK: openminion.APIRuntime is a type
    ../openminion-src/examples/sdk/application_runtime.py:7 [scan] check_import(openminion.Agent) -> OK: openminion.Agent is a type

## `../openminion-src/examples/sdk/delegation.py`

    ../openminion-src/examples/sdk/delegation.py:8 [scan] check_import(openminion.Agent) -> OK: openminion.Agent is a type
    ../openminion-src/examples/sdk/delegation.py:8 [scan] check_import(openminion.AgentRunResult) -> OK: openminion.AgentRunResult is a type
    ../openminion-src/examples/sdk/delegation.py:8 [scan] check_import(openminion.Handoff) -> OK: openminion.Handoff is a type
    ../openminion-src/examples/sdk/delegation.py:8 [scan] check_import(openminion.subagent) -> OK: openminion.subagent is a function

## `../openminion-src/examples/sdk/error_handling.py`

    ../openminion-src/examples/sdk/error_handling.py:9 [scan] check_import(openminion.Agent) -> OK: openminion.Agent is a type
    ../openminion-src/examples/sdk/error_handling.py:9 [scan] check_import(openminion.AgentOutputValidationError) -> OK: openminion.AgentOutputValidationError is a type
    ../openminion-src/examples/sdk/error_handling.py:9 [scan] check_import(openminion.ProviderError) -> OK: openminion.ProviderError is a type
    ../openminion-src/examples/sdk/error_handling.py:9 [scan] check_import(openminion.TurnTimeoutError) -> OK: openminion.TurnTimeoutError is a type

## `../openminion-src/examples/sdk/provider_switching.py`

    ../openminion-src/examples/sdk/provider_switching.py:7 [scan] check_import(openminion.Agent) -> OK: openminion.Agent is a type
    ../openminion-src/examples/sdk/provider_switching.py:7 [scan] check_import(openminion.ProviderError) -> OK: openminion.ProviderError is a type

## `../openminion-src/examples/sdk/sessions.py`

    ../openminion-src/examples/sdk/sessions.py:7 [scan] check_import(openminion.Agent) -> OK: openminion.Agent is a type

## `../openminion-src/examples/sdk/streaming_progress.py`

    ../openminion-src/examples/sdk/streaming_progress.py:8 [scan] check_import(openminion.Agent) -> OK: openminion.Agent is a type

## `../openminion-src/examples/sdk/structured_output.py`

    ../openminion-src/examples/sdk/structured_output.py:9 [scan] check_import(openminion.Agent) -> OK: openminion.Agent is a type
    ../openminion-src/examples/sdk/structured_output.py:9 [scan] check_import(openminion.AgentOutputValidationError) -> OK: openminion.AgentOutputValidationError is a type
    ../openminion-src/examples/sdk/structured_output.py:9 [scan] check_import(openminion.ProviderError) -> OK: openminion.ProviderError is a type

## `../openminion-src/examples/sdk/submitted_stream.py`

    ../openminion-src/examples/sdk/submitted_stream.py:7 [scan] check_import(openminion.api.APIRuntime) -> OK: openminion.api.APIRuntime is a type
    ../openminion-src/examples/sdk/submitted_stream.py:7 [scan] check_import(openminion.api.TurnChunk) -> OK: openminion.api.TurnChunk is a type
    ../openminion-src/examples/sdk/submitted_stream.py:7 [scan] check_import(openminion.api.TurnResponse) -> OK: openminion.api.TurnResponse is a type

## `../openminion-src/examples/sdk/tool_agent.py`

    ../openminion-src/examples/sdk/tool_agent.py:7 [scan] check_import(openminion.Agent) -> OK: openminion.Agent is a type
    ../openminion-src/examples/sdk/tool_agent.py:7 [scan] check_import(openminion.ProviderError) -> OK: openminion.ProviderError is a type
    ../openminion-src/examples/sdk/tool_agent.py:7 [scan] check_import(openminion.tool) -> OK: openminion.tool is a function

## `../openminion-src/examples/security-researcher-local-lab/README.md`

    ../openminion-src/examples/security-researcher-local-lab/README.md:60 [scan] check_cli(openminion skill ingest --file examples/skills/security-researcher-local-lab/SKILL.md --name security-researcher-local-lab --scope agent --agent-id security-researcher-local-lab --trust trusted_local) -> OK: `openminion skill ingest` exists with --file --name --scope --agent-id --trust
    ../openminion-src/examples/security-researcher-local-lab/README.md:72 [scan] check_cli(openminion skill admit --skill-id security-researcher-local-lab --version-hash <version-hash> --expected-active-version-hash none --target-status verified --reason "Approved synthetic local lab proced) -> OK: `openminion skill admit` exists with --skill-id --version-hash --expected-active-version-hash --target-status --reason
    ../openminion-src/examples/security-researcher-local-lab/README.md:83 [scan] check_cli(openminion identity upsert examples/identity/security-researcher-local-lab.yaml) -> OK: `openminion identity upsert` exists
    ../openminion-src/examples/security-researcher-local-lab/README.md:84 [scan] check_cli(openminion --profile security-researcher-local-lab --no-context) -> OK: `openminion` exists with --profile --no-context

## `../openminion-src/examples/security-researcher-readonly/README.md`

    ../openminion-src/examples/security-researcher-readonly/README.md:14 [scan] check_cli(openminion skill ingest --file examples/skills/security-researcher-readonly/SKILL.md --name security-researcher-readonly --scope agent --agent-id security-researcher-readonly --trust trusted_local) -> OK: `openminion skill ingest` exists with --file --name --scope --agent-id --trust
    ../openminion-src/examples/security-researcher-readonly/README.md:26 [scan] check_cli(openminion skill admit --skill-id security-researcher-readonly --version-hash <version-hash> --expected-active-version-hash none --target-status verified --reason "Approved local readonly security pro) -> OK: `openminion skill admit` exists with --skill-id --version-hash --expected-active-version-hash --target-status --reason
    ../openminion-src/examples/security-researcher-readonly/README.md:37 [scan] check_cli(openminion identity upsert examples/identity/security-researcher-readonly.yaml) -> OK: `openminion identity upsert` exists
    ../openminion-src/examples/security-researcher-readonly/README.md:43 [scan] check_cli(openminion --profile security-researcher-readonly --no-context) -> OK: `openminion` exists with --profile --no-context
    ../openminion-src/examples/security-researcher-readonly/README.md:62 [scan] check_cli(openminion skill rollback --skill-id security-researcher-readonly --to-version-hash <previous-version-hash> --expected-active-version-hash <current-version-hash> --reason "Restore the previous approve) -> OK: `openminion skill rollback` exists with --skill-id --to-version-hash --expected-active-version-hash --reason

## `../openminion-src/examples/security-reviewer-readonly/README.md`

    ../openminion-src/examples/security-reviewer-readonly/README.md:17 [scan] check_cli(openminion skill ingest --file examples/skills/security-reviewer-readonly/SKILL.md --name security-reviewer-readonly --scope agent --agent-id security-reviewer-readonly --trust trusted_local) -> OK: `openminion skill ingest` exists with --file --name --scope --agent-id --trust
    ../openminion-src/examples/security-reviewer-readonly/README.md:21 [scan] check_cli(openminion skill admit --skill-id security-reviewer-readonly --version-hash <version-hash> --expected-active-version-hash none --target-status verified --reason "Approved independent source review") -> OK: `openminion skill admit` exists with --skill-id --version-hash --expected-active-version-hash --target-status --reason
    ../openminion-src/examples/security-reviewer-readonly/README.md:24 [scan] check_cli(openminion identity upsert examples/identity/security-reviewer-readonly.yaml) -> OK: `openminion identity upsert` exists
    ../openminion-src/examples/security-reviewer-readonly/README.md:25 [scan] check_cli(openminion --profile security-reviewer-readonly --no-context) -> OK: `openminion` exists with --profile --no-context
    ../openminion-src/examples/security-reviewer-readonly/README.md:42 [scan] check_cli(artifactctl show <report-ref>) -> OK: `artifactctl show` exists
    ../openminion-src/examples/security-reviewer-readonly/README.md:43 [scan] check_cli(artifactctl view <report-ref> --type json) -> OK: `artifactctl view` exists with --type
    ../openminion-src/examples/security-reviewer-readonly/README.md:44 [scan] check_cli(artifactctl view <evidence-ref> --type json) -> OK: `artifactctl view` exists with --type
    ../openminion-src/examples/security-reviewer-readonly/README.md:148 [scan] check_cli(openminion --config /path/to/config.json autonomy start --agent CODING_AGENT_ID --session security-repair --workspace /path/to/repository --repository /path/to/repository --goal-file /path/to/handoff.) -> OK: `openminion autonomy start` exists with --config --agent --session --workspace --repository --goal-file --verify-command --verification-timeout-seconds --max-iterations --max-tool-calls --max-wall-clock-ms --unattended

## `../openminion-src/examples/starter/README.md`

    ../openminion-src/examples/starter/README.md:21 [scan] check_cli(openminion config init --provider echo) -> OK: `openminion config init` exists with --provider

## `../openminion-src/examples/starter/channel.py`

    ../openminion-src/examples/starter/channel.py:5 [scan] check_import(openminion.base.channel.interface.Channel) -> OK: openminion.base.channel.interface.Channel is a ABCMeta
    ../openminion-src/examples/starter/channel.py:6 [scan] check_import(openminion.base.types.Message) -> OK: openminion.base.types.Message is a type

## `../openminion-src/examples/starter/hello.py`

    ../openminion-src/examples/starter/hello.py:3 [scan] check_import(openminion.base.types.AgentResponse) -> OK: openminion.base.types.AgentResponse is a type
    ../openminion-src/examples/starter/hello.py:3 [scan] check_import(openminion.base.types.Message) -> OK: openminion.base.types.Message is a type
    ../openminion-src/examples/starter/hello.py:4 [scan] check_import(openminion.services.runtime.plugins.Plugin) -> OK: openminion.services.runtime.plugins.Plugin is a type
    ../openminion-src/examples/starter/hello.py:4 [scan] check_import(openminion.services.runtime.plugins.PluginContext) -> OK: openminion.services.runtime.plugins.PluginContext is a type

## `../openminion-src/examples/starter/provider.py`

    ../openminion-src/examples/starter/provider.py:3 [scan] check_import(openminion.modules.llm.providers.base.LLMProvider) -> OK: openminion.modules.llm.providers.base.LLMProvider is a ABCMeta
    ../openminion-src/examples/starter/provider.py:3 [scan] check_import(openminion.modules.llm.providers.base.ProviderRequest) -> OK: openminion.modules.llm.providers.base.ProviderRequest is a type
    ../openminion-src/examples/starter/provider.py:3 [scan] check_import(openminion.modules.llm.providers.base.ProviderResponse) -> OK: openminion.modules.llm.providers.base.ProviderResponse is a type

## `../openminion-src/examples/starter/quickstart.py`

    ../openminion-src/examples/starter/quickstart.py:7 [scan] check_import(openminion.Agent) -> OK: openminion.Agent is a type
    ../openminion-src/examples/starter/quickstart.py:7 [scan] check_import(openminion.__version__) -> OK: openminion.__version__ is a str
    ../openminion-src/examples/starter/quickstart.py:7 [scan] check_import(openminion.tool) -> OK: openminion.tool is a function

## `../openminion-src/examples/starter/tool.py`

    ../openminion-src/examples/starter/tool.py:3 [scan] check_import(openminion.tool) -> OK: openminion.tool is a function

## Run summary

- files_scanned: 105
