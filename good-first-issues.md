# Good first issues

Seeded issues for new contributors. File each one on GitHub with
the `good first issue` and `help wanted` labels.

## 1. Add a payout arrival date check

Title: Warn when a payout lands before its rows are available

Description: Payout rows and their assigned transactions
both carry a created date, but nothing checks the order.
Add a warning when a payout row is dated before one of
its assigned rows, which means a row was assigned to the
wrong payout or the dates were edited. Use the existing
parsed dates and skip rows with no readable date.

Difficulty: Easy

Acceptance criteria: a fixture with a payout dated
before an assigned charge warns once and names both
rows; correctly ordered fixtures stay clean; the clean,
warnings-only and sample files report exactly as before;
README and CHANGELOG note the new code; tests cover the
early payout, the same day payout and a missing date.

## 2. Break the summary down by card country or brand

Title: Add a per-description fee rate breakdown

Description: The effective fee rate is one number for
the whole file, but international fees hide inside it.
When a `card_country` or similar column exists in an
export, group charges by it and report gross, fees and
fee rate per group in the text and JSON reports, so a
seller can see which market drives the rate up. Accept
the common header spellings through the existing alias
map.

Difficulty: Easy

Acceptance criteria: a fixture with two countries
reports the exact per-country gross, fees and rate;
files without the column report exactly as before; JSON
gains a `fee_rate_by_country` block only when the column
exists; tests cover the two-country fixture and the
absent column.

## 3. Add a second-file diff mode

Title: Add a diff mode comparing two payout exports

Description: Add a `--diff OLD.csv` flag that compares
two exports by transaction id and reports transactions
added, transactions removed, and transactions whose
amount, fee, net, payout assignment or status changed.
Month-end exports then answer "what changed since last
week" without a spreadsheet VLOOKUP session. The normal
audit of the new file still runs.

Difficulty: Medium

Acceptance criteria: diffing the sample against the
clean file lists the added and removed ids; a changed
net on a shared id is reported with old and new values;
JSON gains a `diff` block; running without `--diff` is
byte-identical to today; tests cover added, removed,
changed and unchanged.

## 4. Warn on stale pending rows

Title: Flag pending rows older than a configurable age

Description: A charge or refund still marked pending
long after its created date usually means a stuck
balance or a status column nobody refreshed. Add a
`--stale-pending-days` flag (default off, suggested
value 14 when set) that warns on pending rows older
than the newest date in the file by more than the
threshold. Using the newest file date keeps the check
deterministic and offline.

Difficulty: Easy

Acceptance criteria: a fixture with an old pending row
warns only when the flag is set; a recent pending row
never warns; rows with no readable date are skipped;
README documents the flag and the code; tests cover the
flag on, flag off and exact threshold age.
