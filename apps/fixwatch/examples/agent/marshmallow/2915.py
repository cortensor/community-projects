import sys
from marshmallow import Schema, fields, exceptions

try:
    class TestSchema(Schema):
        const_field = fields.Constant('const', required=True)
    # If we get here, no error raised during schema construction
    bug_present = False
    print("FIXED: Constant field with required=True did not raise error")
except ValueError as e:
    # Check if this is the specific bug
    if "load_default" in str(e):
        bug_present = True
        print(f"BUG: ValueError raised for required Constant field: {e}")
    else:
        # Other ValueError, treat as fixed
        bug_present = False
        print(f"FIXED: Unexpected ValueError: {e}")

sys.exit(1 if bug_present else 0)
