import json
from pathlib import Path
import unittest
from adapter import verify

class Audit(unittest.TestCase):
    def test_replay(self):
        data = json.loads(Path("qa/replay.json").read_text())
        self.assertEqual(verify(data["trace"]), data)

    def test_extremes(self):
        for v in ("0", "0.000000000000000000000001", "999999999999999999999999"):
            rows = [dict(value=v, unit=u) for u in ("km","mm","km")]
            result = verify(rows)
            self.assertEqual(result["firstBadStep"], None if v == "0" else 1)
            self.assertEqual(result["checks"][2]["original"], v)

    def test_recovery(self):
        result = verify([dict(value=v,unit="g") for v in ("10","1","1","10")])
        self.assertEqual([(c["local"], c["same"]) for c in result["checks"]],
                         [(True,True),(False,False),(True,False),(False,True)])

    def test_invalid(self):
        for item in (None,dict(value="1",unit="g"),dict(value="1e2",unit="L")):
            with self.assertRaises(ValueError):
                verify([dict(value="1",unit="L")]*2+[item])

unittest.main()
