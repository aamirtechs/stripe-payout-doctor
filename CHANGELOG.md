# Changelog

## 1.0.0 - 2026-12-14

Initial release.

* Offline audit of one Stripe payout reconciliation or
  balance transaction CSV export, one transaction per
  row. Header matching is case-insensitive and accepts
  dashboard spellings such as Transaction ID, Created
  (UTC), Gross, Automatic Payout ID and Source. A file
  missing id, type, amount, fee, net or currency is
  rejected with exit 2.
* Amount unit detection, printed in every report and
  never silent: decimal points mean dollars, whole
  numbers mean cents, `--amount-unit` overrides.
  Zero-decimal currencies such as JPY format as whole
  units.
* Errors: net not equal to amount minus fee beyond the
  tolerance, payout total not equal to the sum of its
  assigned rows, duplicate transaction id, duplicate id
  conflicting on type, amount or currency, refunds
  summing past the original charge, negative payout,
  row currency differing from the payout currency or
  `--currency`, multiple payout rows for one payout,
  missing id, type, amount, net or currency, invalid
  money values, rows with more cells than the header.
* Warnings: fee rate above `--min-fee-rate` percent
  (default 5, exactly at the threshold passes), fee
  larger than the charge, refund or dispute with no
  payout assignment, dispute, refund or fee row with no
  matching charge in the file, payout row missing,
  payout with no assigned rows, failed or canceled
  payout, broken sign conventions, blank fee, unknown
  type or status, invalid currency code, missing or
  unreadable created date.
* Report: transactions, health score (100 minus (100
  times errors plus 20 times warnings) divided by
  transactions, floored at 0), amount unit and how it
  was chosen, gross, fees, refunds, disputes,
  adjustments, net, payout total, effective fee rate on
  charges, unassigned rows and net, per payout and per
  month breakdowns, top five fix codes, findings grouped
  by code with row, transaction, message and fix hint.
* Flags: `--format text|json|csv`, `--json`, `--check`,
  `--strict`, `--fail-on error|warning|never`,
  `--min-fee-rate` (alias `--max-fee-rate`),
  `--tolerance-cents`, `--currency`, `--amount-unit`,
  `--verbose`, `--max-examples`, `--out`. Exit codes
  0 clean at the fail level, 1 findings at or above it,
  2 file or usage error.
* Samples: `samples/clean.csv` (8 transactions, health
  100, exit 0), `samples/warnings-only.csv`
  (4 transactions, 0 errors, 3 warnings, health 85,
  exit 0 by default and 1 with `--strict`),
  `samples/sample.csv` (16 transactions in cents,
  9 errors, 7 warnings, health 35, exit 1).
* Judgment calls: the fee column is signed as an amount
  deducted, so a returned refund fee is negative;
  unmatched refunds, disputes and fee parents are
  warnings because the charge may sit in an earlier
  export; unassigned charges are not flagged but
  unassigned refunds and disputes are; summary totals
  cover the primary currency only; standalone fee rows
  count once in the fees total; absent optional columns
  switch their checks off.
* Zero dependencies, Python 3.9 or newer. 107 tests.
