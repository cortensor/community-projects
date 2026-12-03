.PHONY: demo demo-offline demo-full test probes lint clean

PY := .venv/bin/python

demo:
	./scripts/demo.sh

demo-offline:
	PYTHONPATH=src:probes $(PY) scripts/demo_offline.py

demo-full:
	./scripts/demo.sh --limit 2

test:
	$(PY) -m pytest -q

probes:
	PYTHONPATH=src:probes $(PY) probes/run_probes.py

triage:
	PYTHONPATH=src $(PY) -m issue_radar.cli triage --snapshot examples/snapshot.json --limit 1

status:
	PYTHONPATH=src $(PY) -m issue_radar.cli status

clean:
	rm -rf var artifacts/trim-* evidence/requests
