.PHONY: demo demo-offline demo-gate demo-full test probes lint clean dashboard

PY := .venv/bin/python

demo:
	./scripts/demo.sh

demo-offline:
	PYTHONPATH=src:probes $(PY) scripts/demo_offline.py

demo-gate:
	PYTHONPATH=src:probes $(PY) scripts/demo_gate.py

dashboard:
	PYTHONPATH=src $(PY) -m issue_radar.cli dashboard --repo openminion/openminion --out docs/index.html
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
