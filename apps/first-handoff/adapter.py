"""Independent replay check and optional OpenMinion conversion run."""
import argparse
import json
import re
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

GROUPS = [
    {"km": 1000, "m": 1, "cm": Fraction(1, 100), "mm": Fraction(1, 1000)},
    {"kg": 1000, "g": 1, "mg": Fraction(1, 1000)},
    {"L": 1, "mL": Fraction(1, 1000)},
]


def quantity(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,24}(?:\.[0-9]{1,24})?", value):
        raise ValueError("Expected a decimal string with up to 24 digits per side")
    return Fraction(value)


def decimal(value):
    with localcontext() as ctx:
        ctx.prec = 64
        text = format(Decimal(value.numerator) / value.denominator, 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


def verify(trace):
    if not isinstance(trace, list) or not 3 <= len(trace) <= 25:
        raise ValueError("Expected 3 to 25 entries")
    checks = []
    first = None
    for i, row in enumerate(trace):
        if not isinstance(row, dict) or not isinstance(row.get("unit"), str):
            raise ValueError("Missing unit")
        unit = row["unit"]
        if i == 0:
            scale = next((group for group in GROUPS if unit in group), {})
        if unit not in scale:
            raise ValueError("Incompatible unit")
        current = quantity(row.get("value")) * scale[unit]
        if i == 0:
            original = previous = current
        if previous != current and first is None:
            first = i
        checks.append(dict(expected=decimal(previous / scale[unit]),
                           original=decimal(original / scale[unit]),
                           local=current == previous, same=current == original))
        previous = current
    return dict(version=1, trace=trace, firstBadStep=first, checks=checks)


def generate(config, profile):
    # Import the SDK only for live runs.
    from openminion import Agent, __version__
    if not __version__.startswith("0.1."):
        raise ValueError("Expected OpenMinion 0.1")
    trace = [dict(value="2.4", unit="m")]
    with Agent(config_path=config, agent_id=profile, model="gemini-3.5-flash-lite", tools=[],
               instructions="Convert the supplied quantity exactly. Return one numeric result enclosed in amount tags.") as agent:
        for unit in ("cm", "mm"):
            prev = trace[-1]
            prompt = f"Convert {prev['value']} {prev['unit']} to {unit}. Give your final numeric answer exactly once enclosed in <amount> and </amount> tags. Use plain decimals without units."
            reply = agent.run(prompt).text.strip()
            reply = re.sub(r"^(?:converter:\s*)?(?:<task_update>.*?</task_update>\s*)?", "", reply, flags=re.S)
            amounts = re.findall(r"<amount>\s*([0-9]+(?:\.[0-9]+)?)\s*</amount>", reply)
            if len(amounts) == 1:
                reply = amounts[0]
            match = re.fullmatch(r"(?:\*\*)?([0-9]+(?:\.[0-9]+)?)(?:\s*" + re.escape(unit) + r")?(?:\*\*)?", reply)
            if not match:
                raise ValueError(f"Unsupported reply format at step {len(trace)}")
            value = match[1]
            quantity(value)
            trace.append(dict(value=value, unit=unit))
    return verify(trace)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", type=Path)
    mode.add_argument("--generate", nargs=2, metavar=("CONFIG", "PROFILE"))
    args = parser.parse_args()
    if args.check:
        data = json.loads(args.check.read_text(encoding="utf8"))
        result = verify(data["trace"])
        for key in ("version", "firstBadStep", "checks"):
            if key in data and json.dumps(data[key], sort_keys=True) != json.dumps(result[key], sort_keys=True):
                raise SystemExit(f"Replay disagrees on {key}")
    else:
        result = generate(*args.generate)
    print(json.dumps(result, indent=2))
