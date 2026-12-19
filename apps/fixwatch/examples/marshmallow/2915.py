"""marshmallow#2915: Constant(..., required=True) raises ValueError."""
import sys

from marshmallow import fields

try:
    field = fields.Constant("const", required=True)
except ValueError as exc:
    print(f"BUG: ValueError: {exc}")
    sys.exit(1)
print(f"FIXED: required={field.required}")
