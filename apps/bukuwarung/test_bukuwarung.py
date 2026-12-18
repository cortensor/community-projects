"""Offline tests: no model, no key, no network. Run: python3 -m unittest -v"""
import unittest

from bukuwarung import (
    entries_from_model_json,
    extract_json,
    parse_note_deterministic,
    report,
)


class DeterministicParser(unittest.TestCase):
    def test_sale_priced_from_book(self):
        r = parse_note_deterministic("jual kopi 3, mie goreng 2")
        self.assertEqual([(e.name, e.qty, e.amount) for e in r.entries],
                         [("kopi", 3, 9000), ("mie goreng", 2, 24000)])
        self.assertEqual(r.rejected, [])

    def test_number_words(self):
        r = parse_note_deterministic("gorengan lima")
        self.assertEqual(r.entries[0].amount, 5000)

    def test_debt_and_payment(self):
        r = parse_note_deterministic("utang Budi 5000, bayar Sari 10000")
        self.assertEqual([(e.kind, e.name, e.amount) for e in r.entries],
                         [("debt", "Budi", 5000), ("payment", "Sari", 10000)])

    def test_unknown_item_rejected_not_guessed(self):
        r = parse_note_deterministic("jual pizza 1")
        self.assertEqual(r.entries, [])
        self.assertEqual(len(r.rejected), 1)

    def test_garbage_segment_rejected(self):
        r = parse_note_deterministic("halo apa kabar")
        self.assertEqual(r.entries, [])
        self.assertEqual(len(r.rejected), 1)


class ModelOutputValidation(unittest.TestCase):
    def test_extract_json_from_wrapped_reply(self):
        text = 'openminion: respond(answer="{"entries": []}", freshness="local_only")'
        # The inner JSON is not valid inside the quoted wrapper; extractor
        # must not crash and must return None or a dict, never raise.
        self.assertIn(extract_json(text), (None, {"entries": []}))

    def test_extract_json_with_prose(self):
        payload = extract_json('Here you go: {"entries": [{"kind": "sale", "name": "kopi", "qty": 2}]} done')
        self.assertEqual(payload["entries"][0]["qty"], 2)

    def test_model_cannot_set_price(self):
        # Even if the model sends its own amount for a sale, the price book wins.
        r = entries_from_model_json({"entries": [
            {"kind": "sale", "name": "kopi", "qty": 2, "amount": 999999}]})
        self.assertEqual(r.entries[0].amount, 6000)

    def test_model_invented_item_rejected(self):
        r = entries_from_model_json({"entries": [
            {"kind": "sale", "name": "pizza", "qty": 1}]})
        self.assertEqual(r.entries, [])
        self.assertEqual(len(r.rejected), 1)

    def test_nya_suffix_normalized(self):
        r = entries_from_model_json({"entries": [
            {"kind": "sale", "name": "kopinya", "qty": 3},
            {"kind": "sale", "name": "mie gorengnya", "qty": 2}]})
        self.assertEqual([(e.name, e.amount) for e in r.entries],
                         [("kopi", 9000), ("mie goreng", 24000)])

    def test_bad_debt_rejected(self):
        r = entries_from_model_json({"entries": [
            {"kind": "debt", "name": "Budi", "amount": -5}]})
        self.assertEqual(r.entries, [])


class Report(unittest.TestCase):
    def test_totals_and_outstanding_debt(self):
        ledger = [
            {"kind": "sale", "name": "kopi", "qty": 3, "amount": 9000},
            {"kind": "debt", "name": "Budi", "qty": 1, "amount": 5000},
            {"kind": "payment", "name": "Budi", "qty": 1, "amount": 2000},
        ]
        text = report(ledger)
        self.assertIn("Rp9.000", text)
        self.assertIn("Budi", text)
        self.assertIn("Rp3.000", text)


if __name__ == "__main__":
    unittest.main()
