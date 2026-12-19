# stripe-payout-doctor

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/aamirtechs/stripe-payout-doctor/blob/main/LICENSE) [![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/aamirtechs/stripe-payout-doctor/issues)

A zero-dependency Python CLI that audits a Stripe payout
reconciliation or balance transaction CSV export offline.
It answers the question every Stripe seller asks at month
end: why does the bank deposit not match revenue? Net
settlement, fees, refunds, disputes and balance adjustments
all sit between the sale and the deposit, and booking the
net deposit understates sales and breaks the 1099-K
tie-out. This tool finds the rows responsible, before they
reach a bookkeeper or a tax return.

It runs on your own machine, in CI, or inside an agency
script, with no account, no API key and no network.
Transaction data never leaves the file.

## Install

Requires Python 3.9 or newer. No dependencies beyond the
standard library.

```bash
pip install stripe-payout-doctor
```

Or run it straight from the source checkout:

```bash
python3 stripe_payout_doctor.py samples/sample.csv
```

## Input

One transaction per row. Required columns: `id`, `type`,
`amount`, `fee`, `net`, `currency`. Optional columns the
checks use when present: `created`, `payout_id`,
`charge_id` (or `source`), `description`, `status`,
`payout_currency`.

Header matching is case-insensitive and accepts the
dashboard payout reconciliation spellings too, for example
`Transaction ID`, `Created (UTC)`, `Gross`,
`Automatic Payout ID` and `Source`.

Amounts are signed as Stripe writes them: charges
positive, refunds, disputes and payouts negative, and the
fee column signed as an amount deducted, so net equals
amount minus fee on every row. A returned refund fee is
therefore a negative fee.

Cents or dollars: dashboard exports write dollars with
decimal points (`100.00`), API balance transactions write
whole cents (`10000`). The tool detects the unit, prints
what it chose and why in every report, and never guesses
silently. `--amount-unit cents` or `--amount-unit dollars`
overrides the detection.

## Usage

```bash
# Audit a payout export (exit 1 if any error is found)
python3 stripe_payout_doctor.py payout-reconciliation.csv

# CI gate: fail on warnings too
python3 stripe_payout_doctor.py export.csv --strict

# Flag fee rates above 4 percent, expect USD payouts
python3 stripe_payout_doctor.py export.csv --min-fee-rate 4 --currency usd

# Machine-readable findings for a fixing spreadsheet
python3 stripe_payout_doctor.py export.csv --format csv --out findings.csv
python3 stripe_payout_doctor.py export.csv --json

# What changed since last week's export
python3 stripe_payout_doctor.py export.csv --diff last-week.csv
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `csv_file` | required | Stripe payout CSV path |
| `--format text\|json\|csv` | `text` | Report format; csv is one finding per row |
| `--json` | off | Shortcut for `--format json` |
| `--check` | off | CI gate: exit 1 when any error is found |
| `--strict` | off | Exit 1 on warnings as well as errors |
| `--fail-on error\|warning\|never` | `error` | Fail level; `--strict` and `--check` override it |
| `--min-fee-rate PERCENT` | `5` | Flag charges whose fee rate is above this percent (`--max-fee-rate` is an alias) |
| `--tolerance-cents CENTS` | `1` | Allowed rounding gap for net and payout checks |
| `--currency CODE` | none | Expected payout currency; rows in another currency are errors |
| `--amount-unit auto\|cents\|dollars` | `auto` | Unit of amount, fee and net |
| `--verbose` | off | Show every finding, not just examples |
| `--max-examples N` | `3` | Example findings per check code in text mode |
| `--out FILE` | stdout | Write the report to a file |
| `--diff OLD_CSV` | off | Compare with an older export by transaction id: added, removed and changed rows (text and json; csv is unchanged) |

Exit codes: 0 clean at the fail level, 1 findings at or
above the fail level, 2 file or usage error (missing
file, or missing id, type, amount, fee, net or currency
columns, so the file is not a Stripe payout export).

## Example

Real output from the bundled messy sample
(`samples/sample.csv`, 16 transactions, amounts in cents):

```text
stripe-payout-doctor 1.0.0
Transactions: 16
Health score: 35/100
Errors: 9  Warnings: 7
Amount unit: cents (auto: all amounts are whole numbers)

Primary currency: USD  Payouts: 3
Gross: 260.00  Fees: 40.78  Refunds: -110.00  Disputes: -30.00  Adjustments: 15.00
Net of rows: 152.22  Payout total: 170.30  Unassigned: 5 row(s), net -22.00
Effective fee rate on charges: 5.30 percent

Per payout (USD):
  po_1 rows 3 gross 150.00 fees 9.70 refunds -20.00 disputes 0.00 net 120.30 payout 120.30 diff 0.00
  po_2 rows 4 gross 170.00 fees 17.82 refunds -40.00 disputes 0.00 net 111.80 payout 100.00 diff 11.80
  po_3 rows 1 gross 20.00 fees 0.88 refunds 0.00 disputes 0.00 net 19.12 payout -50.00 diff 69.12

Per month (USD):
  2026-12 rows 12 gross 260.00 fees 40.78 refunds -110.00 disputes -30.00 net 152.22

Top fixes:
  payout_total_mismatch x2
  high_fee_rate x1
  duplicate_id x1
  duplicate_id_conflict x1
  net_mismatch x1
```

Every finding then prints with its row, the transaction
id, what is wrong, and a fix hint. The sample exits 1.

The other bundled samples:

* `samples/clean.csv`: 8 transactions, 0 errors,
  0 warnings, health 100/100, exit 0. Gross 350.00, fees
  12.47, refunds -20.00, adjustments 15.00, payout total
  332.53 across 2 payouts that both reconcile to the cent.
* `samples/warnings-only.csv`: 4 transactions, 0 errors,
  3 warnings (a 6.50 percent international fee rate,
  plus a refund and a dispute still sitting in the
  balance), health
  85/100, exit 0 by default and exit 1 with `--strict`.

## What it checks

Errors:

* `net_mismatch`: net does not equal amount minus fee,
  beyond `--tolerance-cents` (default 1 cent, so exactly
  one cent off passes and two cents fails).
* `payout_total_mismatch`: a payout deposit does not
  equal the sum of the net of its assigned rows. This is
  the gap that makes the deposit not match revenue.
* `duplicate_id`: the same transaction id appears again,
  the classic merged-export double count.
* `duplicate_id_conflict`: a duplicate id that disagrees
  with the first copy on type, amount or currency, so
  one copy is stale or edited.
* `refund_exceeds_charge`: refunds against one charge
  total more than the charge. Partial refunds are summed,
  so two halves that together pass the charge are caught.
* `negative_payout`: the payout pulls money back from
  the bank instead of depositing it.
* `currency_mismatch`: a row currency differs from its
  payout currency, or from `--currency` when given.
* `multiple_payout_rows`: two payout rows for one payout
  id, which double counts the deposit.
* `missing_id`, `missing_type`, `missing_amount`,
  `missing_net`, `missing_currency`: fields a row cannot
  be reconciled without.
* `invalid_amount`, `invalid_fee`, `invalid_net`:
  currency symbols, thousands separators, comma decimals.
* `bad_row`: more cells than the header, the sign of an
  unquoted comma shifting the columns.

Warnings:

* `high_fee_rate`: a charge fee rate above
  `--min-fee-rate` percent (default 5, exactly at the
  threshold passes). International cards and currency
  conversion are the usual cause.
* `fee_exceeds_amount`: the fee is larger than the
  charge, so the charge nets negative.
* `unassigned_refund`, `unassigned_dispute`: no payout
  assignment, so the money is still sitting in the
  balance and will reduce a future payout.
* `dispute_without_charge`, `refund_without_charge`: no
  charge reference, or the charge is not in this file.
* `fee_without_parent`: a standalone fee row with no
  parent charge, or a parent outside this file.
* `payout_row_missing`: rows point at a payout that has
  no payout row in the file.
* `payout_without_rows`: a payout with no assigned rows,
  so the deposit cannot be split into gross and fees.
* `payout_not_paid`: payout status failed or canceled.
* `charge_nonpositive`, `refund_positive`,
  `dispute_positive`, `fee_row_positive`: sign
  conventions broken. A won dispute comes back as a
  positive adjustment, not a positive dispute.
* `missing_fee`: a blank fee, so net cannot be checked.
  A written 0 is fine and never flagged.
* `unknown_type`, `unknown_status`: values this tool
  does not know, which may be new Stripe types.
* `invalid_currency`: not a three letter code.
* `missing_created`, `invalid_created`: no readable
  date, so the row drops out of the per month summary.

The summary also prints gross, fees, refunds, disputes,
adjustments and net overall, the payout total, the
effective fee rate on charges, unassigned rows and their
net, and per payout and per month breakdowns ready to
hand to a bookkeeper.

## Health score

```text
health = max(0, 100 - (100 * errors + 20 * warnings) // transactions)
```

One error per transaction scores 0. A clean file scores
100. The score is a triage number for comparing exports
over time, not a grade.

## Judgment calls

* Amount unit detection is printed, never silent: any
  decimal point means dollars, all whole numbers mean
  cents, and `--amount-unit` overrides. A dollars export
  of only whole dollars will be read as cents; the
  ratios and checks still hold, but pass
  `--amount-unit dollars` for correct summary amounts.
  Zero-decimal currencies such as JPY are formatted as
  whole units.
* The fee column is signed as an amount deducted, so a
  returned refund fee is negative and net equals amount
  minus fee everywhere. An export that writes returned
  fees as positive will show `net_mismatch` on refunds,
  which is the correct prompt to check the sign.
* Unmatched refunds, disputes and fee parents are
  warnings, not errors: the charge may sit in an earlier
  export window. A refund total past a charge that is in
  the file is an error, because the evidence is complete.
* Unassigned charges are not flagged: pending charges
  legitimately wait for the next payout. Unassigned
  refunds and disputes are flagged because they are the
  rows that surprise people in the next deposit.
* Summary totals cover the primary currency (the most
  common, or `--currency`). Rows in other currencies are
  flagged and excluded from the totals rather than added
  across currencies.
* Fees in the summary are the fee column on charge,
  refund and dispute rows plus standalone fee rows, so a
  Radar or tax fee row is counted once, not twice.
* Optional columns that are absent entirely switch their
  checks off instead of flagging every row: no
  `payout_id` column means no unassigned or payout total
  checks, and likewise for `created`, `status` and
  `charge_id`.
* `--min-fee-rate` takes a percent, so `5` means
  5 percent and `0.05` means 0.05 percent. It is named
  for the minimum rate worth flagging; `--max-fee-rate`
  is accepted as an alias for the same threshold.

## Development

```bash
python3 -m unittest discover -s tests
```

107 tests, zero dependencies. Samples live in
`samples/` and are covered by the test suite, so the
numbers in this README cannot drift silently.

## License

MIT. Copyright (c) 2026 Amir Hussain.
