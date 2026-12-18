# Synthetic GSTR-2B holdout

Everything in this directory is synthetic. The supplier names are invented,
the GSTINs have valid checksums but are not registered, and the amounts are
constructed for this test. No client data is present.

- `purchase_register.csv` — 40 purchase rows in the column shape of a public
  Sandbox reconciliation sample.
- `gstr2b.json` — 40 portal-shaped B2B documents with `data.docdata.b2b[].inv[]`
  and item-level tax rows.
- `aliases.json` — two prior-month alias rules used for the memory ablation.
  This is an application-level alias store, not OpenMinion `MemoryBundle`.

`scripts/generate_fixtures.py` reproduces all three files from a short recipe.
Portal field names follow the public Sandbox sample; no rows or supplier data
were copied from it.

## What the holdout contains

| Case | Rows | Expected result |
| --- | ---: | --- |
| Exact matches (same GSTIN, invoice, date and every paise) | 32 | Locked by Python; no model call |
| Prefix aliases, remembered from month 09 | 2 | Agent candidates; human approval required |
| Rounding differences of ₹2.50 and ₹3.00 | 2 | Agent candidates inside the ₹3.00 suggestion tolerance |
| Wrong-number trap (7777 vs 7771, same amount/date) | 1 | Agent may propose; code rejects because no alias links them |
| Missing in GSTR-2B | 2 | Rule-escalated with no candidate |
| Invalid GSTIN checksum | 1 | Rule-escalated with no candidate |
| GSTR-2B documents with no purchase counterpart | 3 | Open in the report; one is marked ITC-ineligible |

The 32 exact matches lock ₹1,10,880.00 of ITC. The whole register claims
₹1,70,830.50; GSTR-2B makes ₹1,70,105.00 eligible. The recorded run accepts
four reviewed matches (₹53,285.00), so the report claims ₹1,64,165.00 and
holds ₹6,665.50 back from the register. The remaining difference to eligible
2B is ₹5,940.00: the wrong-number candidate (₹1,800.00) plus two portal-only
rows (₹1,620.00 + ₹2,520.00). The third portal-only row (₹1,980.00) is
ineligible and is never counted.

## Checksums

`gstin.py` validates the 15-character structure and the mod-36 check digit. A
checksum-valid synthetic GSTIN is not proof that a registration exists. The
engine only uses the checksum to reject typo-shaped identifiers.

## Regenerate

```bash
python scripts/generate_fixtures.py
```

The generator is deterministic; it writes the three files above.
