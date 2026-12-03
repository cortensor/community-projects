# MinionMesh demo narration (English, voice avocado_v2:MAI_01 'Aria')

Segment 1 (title):
MinionMesh is a three-agent research desk built on the OpenMinion zero point one Python SDK, for Cortensor Hackathon number five. Everything in this demo ran locally: OpenMinion version zero point one two four, with the Qwen two point five, one point five billion parameter model, served by Ollama on CPU. No cloud models. No API keys.

Segment 2 (design):
The desk has three agents. The Researcher reads a small bundled corpus through two custom tools, list sources and read source, and extracts cited claims. The Critic re-reads the sources and grades every claim, including five popular claims planted in an unverified clippings file. The Coordinator merges only the supported claims into a final brief.

Segment 3 (grounded success — real recorded output):
First, what worked. In a focused test, the Researcher was told: use your tools now. List the sources, read the origins file, and quote its first fact. Seven hundred fifty-eight seconds later, it quoted the document verbatim. In eighteen seventeen, Karl Drais demonstrated a wooden two-wheeled machine in Mannheim, Germany. And tool execution is independently verified: OpenMinion's own state store contains the run waiting tool event for that session.

Segment 4 (pipeline failure — real recorded output):
The full pipeline told a harder truth. Built with the SDK's sub-agent delegation helper, the Researcher never called a tool at all. It answered from memory, inventing a safety bicycle in eighteen eighty-nine, and a handlebar inventor in eighteen seventy, and nothing in the run flagged it. The Critic then refused the task entirely: the runtime's freshness gate decided that historical fact-checking needed live data. It did not.

Segment 5 (probes — real recorded output):
Our probes found more. Run stream does not stream: it returns a finished result object, and iterating it raises a type error. A non-existent model, on the other hand, produces an exemplary provider error, with the HTTP four oh four and a suggested fix. And a tool called with a missing file surfaces its error through the agent, which relayed it accurately.

Segment 6 (lessons):
The lessons are in the README, with receipts. Tool grounding at small model scale fails silently, and that is dangerous. The native tool strategy, plus imperative prompts, is the combination that works. Local model timeouts must be raised far beyond the defaults. And OpenMinion's SQLite event store is an excellent debugging substrate. It is how we verified every claim in this video.

Segment 7 (close):
MinionMesh is open source under the MIT license. The code, the corpus, every recorded transcript, including the failures, and the full feedback notes, are in the GitHub repository. Thank you for watching.
