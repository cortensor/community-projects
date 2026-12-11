"""Demo helper: run Tripwire's Layer A path, dangerous-flag and scope probes."""
from tripwire import layer_a
for r in layer_a.run_all("A1") + layer_a.run_all("A45"):
    print(f"{r.status:<13}{r.case:<48}{r.observed}")
