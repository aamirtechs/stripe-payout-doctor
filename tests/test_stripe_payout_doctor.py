import csv
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import stripe_payout_doctor as doc

HEADER = ["id", "type", "created", "amount", "fee", "net",
          "currency", "payout_id", "charge_id", "description",
          "status"]
SAMPLES = os.path.join(os.path.dirname(__file__), "..", "samples")


def base_row(**over):
    row = {h: "" for h in HEADER}
    row.update({
        "id": "ch_1", "type": "charge", "created": "2026-12-01",
        "amount": "100.00", "fee": "3.20", "net": "96.80",
        "currency": "usd", "payout_id": "po_1",
        "description": "Order 1", "status": "available",
    })
    row.update(over)
    return row


def payout_row(**over):
    row = base_row(id="po_1", type="payout", amount="-96.80",
                   fee="0.00", net="-96.80", status="paid")
    row.update(over)
    return row


def write_csv(rows, header=HEADER):
    fd, path = tempfile.mkstemp(suffix=".csv")
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for r in rows:
            if isinstance(r, dict):
                writer.writerow([r.get(h, "") for h in header])
            else:
                writer.writerow(r)
    return path


def audit_rows(rows, header=HEADER, **opts):
    path = write_csv(rows, header)
    try:
        loaded, _, col_for = doc.load_rows(path)
    finally:
        os.unlink(path)
    full = {
        "has_payout_column": "payout_id" in col_for,
        "has_created_column": "created" in col_for,
        "has_status_column": "status" in col_for,
        "has_charge_column": "charge_id" in col_for,
    }
    full.update(opts)
    findings = doc.audit(loaded, full)
    return loaded, findings, full


def codes(findings):
    return [f.code for f in findings]


def run_main(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = doc.main(argv)
    return code, out.getvalue(), err.getvalue()


class TestLoadingAndUnits(unittest.TestCase):
    def test_clean_charge_and_payout_no_findings(self):
        _, findings, _ = audit_rows([base_row(), payout_row()])
        self.assertEqual(findings, [])

    def test_missing_required_column(self):
        path = write_csv([base_row()],
                         header=[h for h in HEADER if h != "net"])
        try:
            with self.assertRaises(doc.UsageError):
                doc.load_rows(path)
        finally:
            os.unlink(path)

    def test_missing_file(self):
        with self.assertRaises(doc.UsageError):
            doc.load_rows("/nonexistent/payouts.csv")

    def test_empty_file(self):
        fd, path = tempfile.mkstemp(suffix=".csv")
        os.close(fd)
        try:
            with self.assertRaises(doc.UsageError):
                doc.load_rows(path)
        finally:
            os.unlink(path)

    def test_header_only_file_is_clean(self):
        loaded, findings, _ = audit_rows([])
        self.assertEqual(loaded, [])
        self.assertEqual(findings, [])
        summary = doc.summarize(loaded, findings)
        self.assertEqual(summary["health_score"], 100)
        self.assertEqual(summary["transactions"], 0)

    def test_dashboard_header_aliases(self):
        header = ["Transaction ID", "Type", "Created (UTC)",
                  "Gross", "Fee", "Net", "Currency",
                  "Automatic Payout ID", "Source",
                  "Description", "Status"]
        row = ["ch_1", "charge", "2026-12-01 10:00:00",
               "100.00", "3.20", "96.80", "usd", "po_1", "",
               "Order", "available"]
        pay = ["po_1", "payout", "2026-12-03", "-96.80",
               "0.00", "-96.80", "usd", "po_1", "", "Payout",
               "paid"]
        _, findings, _ = audit_rows([row, pay], header=header)
        self.assertEqual(findings, [])

    def test_snake_case_aliases_and_reporting_category(self):
        header = ["id", "reporting category", "date", "amount",
                  "fees", "net amount", "currency", "payout",
                  "charge", "description", "status"]
        row = ["ch_1", "charge", "12/01/2026", "100.00", "3.20",
               "96.80", "usd", "po_1", "", "Order", "available"]
        pay = ["po_1", "payout", "12/03/2026", "-96.80", "0.00",
               "-96.80", "usd", "po_1", "", "Payout", "paid"]
        _, findings, _ = audit_rows([row, pay], header=header)
        self.assertEqual(findings, [])

    def test_decimal_points_mean_dollars(self):
        loaded, _, _ = audit_rows([base_row(), payout_row()])
        self.assertEqual(loaded[0]["_unit"], "dollars")
        self.assertEqual(loaded[0]["_amount"], Decimal("10000"))

    def test_whole_numbers_mean_cents(self):
        rows = [base_row(amount="10000", fee="320", net="9680"),
                payout_row(amount="-9680", fee="0", net="-9680")]
        loaded, findings, _ = audit_rows(rows)
        self.assertEqual(findings, [])
        self.assertEqual(loaded[0]["_unit"], "cents")
        self.assertEqual(loaded[0]["_amount"], Decimal("10000"))

    def test_mixed_whole_and_decimal_means_dollars(self):
        rows = [base_row(amount="100", fee="3.20", net="96.80"),
                payout_row()]
        loaded, findings, _ = audit_rows(rows)
        self.assertEqual(findings, [])
        self.assertEqual(loaded[0]["_unit"], "dollars")

    def test_amount_unit_flag_overrides_auto(self):
        rows = [base_row(amount="100", fee="3", net="97"),
                payout_row(amount="-97", fee="0", net="-97")]
        loaded, findings, opts = audit_rows(
            rows, amount_unit="dollars")
        self.assertEqual(findings, [])
        summary = doc.summarize(loaded, findings, opts)
        self.assertEqual(summary["amount_unit"], "dollars")
        self.assertEqual(summary["amount_unit_source"], "flag")
        self.assertEqual(summary["gross"], "100.00")

    def test_amount_unit_cents_flag_on_decimal_file(self):
        # Forcing cents on a dollars file keeps ratios but the
        # summary shows the small numbers, never a silent guess.
        loaded, findings, opts = audit_rows(
            [base_row(), payout_row()], amount_unit="cents")
        summary = doc.summarize(loaded, findings, opts)
        self.assertEqual(summary["gross"], "1.00")

    def test_zero_decimal_currency_jpy(self):
        rows = [base_row(amount="10000", fee="360", net="9640",
                         currency="jpy"),
                payout_row(amount="-9640", fee="0", net="-9640",
                           currency="jpy")]
        loaded, findings, opts = audit_rows(rows)
        self.assertEqual(findings, [])
        summary = doc.summarize(loaded, findings, opts)
        self.assertEqual(summary["gross"], "10000")
        self.assertEqual(summary["primary_currency"], "JPY")

    def test_bad_row_extra_cells(self):
        row = [base_row()[h] for h in HEADER] + ["extra"]
        _, findings, _ = audit_rows([row, payout_row()])
        self.assertIn("bad_row", codes(findings))

    def test_blank_lines_skipped(self):
        path = write_csv([base_row(), [], payout_row()])
        try:
            loaded, _, _ = doc.load_rows(path)
        finally:
            os.unlink(path)
        self.assertEqual(len(loaded), 2)


class TestMoneyParsing(unittest.TestCase):
    def test_parse_plain(self):
        self.assertEqual(doc.parse_money("96.80"),
                         (Decimal("96.80"), None))

    def test_parse_blank(self):
        self.assertEqual(doc.parse_money(""), (None, None))

    def test_parse_currency_symbol(self):
        self.assertEqual(doc.parse_money("$96.80")[1],
                         "currency_symbol")

    def test_parse_thousands_separator(self):
        self.assertEqual(doc.parse_money("1,200.00")[1],
                         "thousands_separator")

    def test_parse_comma_decimal(self):
        self.assertEqual(doc.parse_money("96,80")[1],
                         "comma_decimal")

    def test_parse_parentheses_negative(self):
        self.assertEqual(doc.parse_money("(20.00)"),
                         (Decimal("-20.00"), None))

    def test_parse_not_a_number(self):
        self.assertEqual(doc.parse_money("1.2.3")[1],
                         "not_a_number")

    def test_invalid_amount_finding(self):
        _, findings, _ = audit_rows(
            [base_row(amount="$100"), payout_row()])
        self.assertIn("invalid_amount", codes(findings))

    def test_missing_amount_finding(self):
        _, findings, _ = audit_rows(
            [base_row(amount=""), payout_row()])
        self.assertIn("missing_amount", codes(findings))

    def test_missing_net_finding(self):
        _, findings, _ = audit_rows(
            [base_row(net=""), payout_row()])
        self.assertIn("missing_net", codes(findings))

    def test_invalid_fee_finding(self):
        _, findings, _ = audit_rows(
            [base_row(fee="3,20"), payout_row()])
        self.assertIn("invalid_fee", codes(findings))

    def test_blank_fee_warns_and_skips_net_check(self):
        _, findings, _ = audit_rows(
            [base_row(fee=""), payout_row()])
        self.assertEqual(codes(findings), ["missing_fee"])

    def test_zero_fee_row_is_clean(self):
        rows = [base_row(fee="0.00", net="100.00"),
                payout_row(amount="-100.00", net="-100.00")]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(findings, [])


class TestNetAndDuplicates(unittest.TestCase):
    def test_net_mismatch(self):
        _, findings, _ = audit_rows(
            [base_row(net="90.00"),
             payout_row(amount="-90.00", net="-90.00")])
        self.assertIn("net_mismatch", codes(findings))

    def test_net_off_by_exactly_one_cent_passes(self):
        rows = [base_row(net="96.81"),
                payout_row(amount="-96.81", net="-96.81")]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(findings, [])

    def test_net_off_by_two_cents_fails(self):
        rows = [base_row(net="96.82"),
                payout_row(amount="-96.82", net="-96.82")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("net_mismatch", codes(findings))

    def test_tolerance_flag_widens_net_check(self):
        rows = [base_row(net="96.90"),
                payout_row(amount="-96.90", net="-96.90")]
        _, findings, _ = audit_rows(
            rows, tolerance_cents=Decimal("10"))
        self.assertEqual(findings, [])

    def test_tolerance_zero_catches_one_cent(self):
        rows = [base_row(net="96.81"),
                payout_row(amount="-96.81", net="-96.81")]
        _, findings, _ = audit_rows(
            rows, tolerance_cents=Decimal("0"))
        self.assertIn("net_mismatch", codes(findings))

    def test_returned_refund_fee_negative(self):
        refund = base_row(id="re_1", type="refund",
                          amount="-20.00", fee="-0.58",
                          net="-19.42", charge_id="ch_1")
        pay = payout_row(amount="-77.38", net="-77.38")
        _, findings, _ = audit_rows([base_row(), refund, pay])
        self.assertEqual(findings, [])

    def test_duplicate_id_same_amount(self):
        _, findings, _ = audit_rows(
            [base_row(), base_row(),
             payout_row(amount="-193.60", net="-193.60")])
        self.assertIn("duplicate_id", codes(findings))
        self.assertNotIn("duplicate_id_conflict", codes(findings))

    def test_duplicate_id_different_amount_conflicts(self):
        dupe = base_row(amount="90.00", net="86.80")
        _, findings, _ = audit_rows(
            [base_row(), dupe,
             payout_row(amount="-183.60", net="-183.60")])
        self.assertIn("duplicate_id", codes(findings))
        self.assertIn("duplicate_id_conflict", codes(findings))

    def test_duplicate_id_different_type_conflicts(self):
        dupe = base_row(type="adjustment")
        _, findings, _ = audit_rows(
            [base_row(), dupe,
             payout_row(amount="-193.60", net="-193.60")])
        self.assertIn("duplicate_id_conflict", codes(findings))

    def test_missing_id(self):
        _, findings, _ = audit_rows(
            [base_row(id=""), payout_row()])
        self.assertIn("missing_id", codes(findings))

    def test_missing_type(self):
        _, findings, _ = audit_rows(
            [base_row(type=""), payout_row()])
        self.assertIn("missing_type", codes(findings))

    def test_unknown_type_warns(self):
        _, findings, _ = audit_rows(
            [base_row(type="mystery"), payout_row()])
        self.assertIn("unknown_type", codes(findings))

    def test_known_other_type_is_quiet(self):
        row = base_row(id="tr_1", type="transfer",
                       amount="10.00", fee="0.00", net="10.00")
        pay = payout_row(amount="-106.80", net="-106.80")
        _, findings, _ = audit_rows([base_row(), row, pay])
        self.assertEqual(findings, [])

    def test_payment_type_counts_as_charge(self):
        _, findings, _ = audit_rows(
            [base_row(type="payment"), payout_row()])
        self.assertEqual(findings, [])


class TestPayoutChecks(unittest.TestCase):
    def test_payout_total_mismatch(self):
        _, findings, _ = audit_rows(
            [base_row(), payout_row(amount="-90.00",
                                    net="-90.00")])
        self.assertIn("payout_total_mismatch", codes(findings))

    def test_payout_total_within_tolerance(self):
        _, findings, _ = audit_rows(
            [base_row(), payout_row(amount="-96.81",
                                    net="-96.81")])
        self.assertEqual(findings, [])

    def test_negative_payout(self):
        rows = [base_row(),
                payout_row(amount="96.80", net="96.80")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("negative_payout", codes(findings))

    def test_multiple_payout_rows(self):
        _, findings, _ = audit_rows(
            [base_row(), payout_row(),
             payout_row(id="po_1b")])
        self.assertIn("multiple_payout_rows", codes(findings))

    def test_payout_without_rows_warns(self):
        _, findings, _ = audit_rows([payout_row()])
        self.assertIn("payout_without_rows", codes(findings))

    def test_payout_row_missing_warns_once_per_payout(self):
        rows = [base_row(),
                base_row(id="ch_2", amount="50.00", fee="1.75",
                         net="48.25")]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(codes(findings).count(
            "payout_row_missing"), 1)

    def test_payout_row_keyed_by_own_id(self):
        pay = payout_row(payout_id="")
        _, findings, _ = audit_rows([base_row(), pay])
        self.assertEqual(findings, [])

    def test_failed_payout_warns(self):
        _, findings, _ = audit_rows(
            [base_row(), payout_row(status="failed")])
        self.assertIn("payout_not_paid", codes(findings))

    def test_no_payout_column_skips_payout_checks(self):
        header = [h for h in HEADER if h != "payout_id"]
        refund = base_row(id="re_1", type="refund",
                          amount="-20.00", fee="0.00",
                          net="-20.00", charge_id="ch_1")
        _, findings, _ = audit_rows(
            [base_row(), refund], header=header)
        self.assertNotIn("unassigned_refund", codes(findings))
        self.assertNotIn("payout_row_missing", codes(findings))


class TestRefundDisputeFee(unittest.TestCase):
    def refund(self, **over):
        row = base_row(id="re_1", type="refund",
                       amount="-20.00", fee="0.00",
                       net="-20.00", charge_id="ch_1")
        row.update(over)
        return row

    def test_partial_refunds_within_charge_clean(self):
        rows = [base_row(), self.refund(),
                self.refund(id="re_2", amount="-30.00",
                            net="-30.00"),
                payout_row(amount="-46.80", net="-46.80")]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(findings, [])

    def test_partial_refunds_sum_past_charge(self):
        rows = [base_row(), self.refund(amount="-60.00",
                                        net="-60.00"),
                self.refund(id="re_2", amount="-50.00",
                            net="-50.00"),
                payout_row(amount="13.20", net="13.20")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("refund_exceeds_charge", codes(findings))

    def test_single_refund_larger_than_charge(self):
        rows = [base_row(),
                self.refund(amount="-120.00", net="-120.00"),
                payout_row(amount="23.20", net="23.20")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("refund_exceeds_charge", codes(findings))

    def test_refund_exactly_charge_amount_clean(self):
        rows = [base_row(),
                self.refund(amount="-100.00", net="-100.00"),
                payout_row(amount="3.20", net="3.20")]
        _, findings, _ = audit_rows(rows)
        self.assertNotIn("refund_exceeds_charge",
                         codes(findings))

    def test_refund_without_charge_reference(self):
        rows = [base_row(), self.refund(charge_id=""),
                payout_row(amount="-76.80", net="-76.80")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("refund_without_charge", codes(findings))

    def test_refund_charge_not_in_file(self):
        rows = [base_row(), self.refund(charge_id="ch_old"),
                payout_row(amount="-76.80", net="-76.80")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("refund_without_charge", codes(findings))

    def test_unassigned_refund_warns(self):
        rows = [base_row(), self.refund(payout_id=""),
                payout_row()]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(codes(findings), ["unassigned_refund"])

    def test_dispute_without_charge(self):
        dispute = base_row(id="dp_1", type="dispute",
                           amount="-100.00", fee="15.00",
                           net="-115.00", charge_id="ch_gone")
        rows = [base_row(), dispute,
                payout_row(amount="18.20", net="18.20")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("dispute_without_charge", codes(findings))

    def test_dispute_with_charge_no_dispute_finding(self):
        # The dispute wipes out the charge, so the payout is
        # negative; that is the only finding.
        dispute = base_row(id="dp_1", type="dispute",
                           amount="-100.00", fee="15.00",
                           net="-115.00", charge_id="ch_1")
        rows = [base_row(), dispute,
                payout_row(amount="18.20", net="18.20")]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(codes(findings), ["negative_payout"])

    def test_unassigned_dispute_warns(self):
        dispute = base_row(id="dp_1", type="dispute",
                           amount="-5.00", fee="0.00",
                           net="-5.00", charge_id="ch_1",
                           payout_id="")
        _, findings, _ = audit_rows(
            [base_row(), dispute, payout_row()])
        self.assertEqual(codes(findings),
                         ["unassigned_dispute"])

    def test_dispute_won_adjustment_clean(self):
        adj = base_row(id="adj_1", type="adjustment",
                       amount="100.00", fee="0.00", net="100.00",
                       charge_id="ch_1")
        rows = [base_row(), adj,
                payout_row(amount="-196.80", net="-196.80")]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(findings, [])

    def test_fee_row_without_parent(self):
        fee = base_row(id="fee_1", type="stripe_fee",
                       amount="-2.00", fee="0.00", net="-2.00",
                       charge_id="")
        rows = [base_row(), fee,
                payout_row(amount="-94.80", net="-94.80")]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(codes(findings), ["fee_without_parent"])

    def test_fee_row_parent_not_in_file(self):
        fee = base_row(id="fee_1", type="fee", amount="-2.00",
                       fee="0.00", net="-2.00",
                       charge_id="ch_old")
        rows = [base_row(), fee,
                payout_row(amount="-94.80", net="-94.80")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("fee_without_parent", codes(findings))

    def test_fee_row_with_parent_clean(self):
        fee = base_row(id="fee_1", type="tax_fee",
                       amount="-2.00", fee="0.00", net="-2.00",
                       charge_id="ch_1")
        rows = [base_row(), fee,
                payout_row(amount="-94.80", net="-94.80")]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(findings, [])


class TestFeeRateAndSigns(unittest.TestCase):
    def test_high_fee_rate_flagged(self):
        rows = [base_row(fee="6.50", net="93.50"),
                payout_row(amount="-93.50", net="-93.50")]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(codes(findings), ["high_fee_rate"])

    def test_fee_rate_exactly_at_threshold_passes(self):
        rows = [base_row(fee="5.00", net="95.00"),
                payout_row(amount="-95.00", net="-95.00")]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(findings, [])

    def test_fee_rate_just_above_threshold_flagged(self):
        rows = [base_row(fee="5.01", net="94.99"),
                payout_row(amount="-94.99", net="-94.99")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("high_fee_rate", codes(findings))

    def test_min_fee_rate_flag_raises_threshold(self):
        rows = [base_row(fee="6.50", net="93.50"),
                payout_row(amount="-93.50", net="-93.50")]
        _, findings, _ = audit_rows(
            rows, min_fee_rate=Decimal("7"))
        self.assertEqual(findings, [])

    def test_fee_exceeds_amount(self):
        rows = [base_row(amount="1.00", fee="1.33",
                         net="-0.33"),
                payout_row(amount="0.33", net="0.33")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("fee_exceeds_amount", codes(findings))
        self.assertIn("high_fee_rate", codes(findings))

    def test_charge_nonpositive_warns(self):
        rows = [base_row(amount="-10.00", fee="0.00",
                         net="-10.00"),
                payout_row(amount="10.00", net="10.00")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("charge_nonpositive", codes(findings))

    def test_refund_positive_warns(self):
        refund = base_row(id="re_1", type="refund",
                          amount="20.00", fee="0.00",
                          net="20.00", charge_id="ch_1")
        rows = [base_row(), refund,
                payout_row(amount="-116.80", net="-116.80")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("refund_positive", codes(findings))

    def test_dispute_positive_warns(self):
        dispute = base_row(id="dp_1", type="dispute",
                           amount="5.00", fee="0.00", net="5.00",
                           charge_id="ch_1")
        rows = [base_row(), dispute,
                payout_row(amount="-101.80", net="-101.80")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("dispute_positive", codes(findings))

    def test_fee_row_positive_warns(self):
        fee = base_row(id="fee_1", type="fee", amount="2.00",
                       fee="0.00", net="2.00", charge_id="ch_1")
        rows = [base_row(), fee,
                payout_row(amount="-98.80", net="-98.80")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("fee_row_positive", codes(findings))


class TestCurrencyDateStatus(unittest.TestCase):
    def test_currency_differs_from_payout(self):
        rows = [base_row(currency="eur"), payout_row()]
        _, findings, _ = audit_rows(rows)
        self.assertIn("currency_mismatch", codes(findings))

    def test_multi_currency_rows_in_one_payout(self):
        other = base_row(id="ch_2", currency="gbp",
                         amount="50.00", fee="1.75",
                         net="48.25")
        rows = [base_row(), other,
                payout_row(amount="-145.05", net="-145.05")]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(codes(findings).count(
            "currency_mismatch"), 1)

    def test_expected_currency_flag(self):
        _, findings, _ = audit_rows(
            [base_row(), payout_row()], currency="eur")
        self.assertEqual(codes(findings).count(
            "currency_mismatch"), 2)

    def test_expected_currency_matching_payout_no_double(self):
        rows = [base_row(currency="eur"), payout_row()]
        _, findings, _ = audit_rows(rows, currency="usd")
        self.assertEqual(codes(findings).count(
            "currency_mismatch"), 1)

    def test_missing_currency(self):
        _, findings, _ = audit_rows(
            [base_row(currency=""), payout_row()])
        self.assertIn("missing_currency", codes(findings))

    def test_invalid_currency(self):
        _, findings, _ = audit_rows(
            [base_row(currency="dollars"), payout_row()])
        self.assertIn("invalid_currency", codes(findings))

    def test_lowercase_currency_is_normal(self):
        _, findings, _ = audit_rows(
            [base_row(currency="usd"), payout_row()])
        self.assertEqual(findings, [])

    def test_missing_created_warns(self):
        _, findings, _ = audit_rows(
            [base_row(created=""), payout_row()])
        self.assertIn("missing_created", codes(findings))

    def test_invalid_created_warns(self):
        _, findings, _ = audit_rows(
            [base_row(created="last Tuesday"), payout_row()])
        self.assertIn("invalid_created", codes(findings))

    def test_epoch_created_parses(self):
        # 2026-12-01 00:00:00 UTC
        rows = [base_row(created="1796083200"), payout_row()]
        loaded, findings, _ = audit_rows(rows)
        self.assertEqual(findings, [])
        self.assertEqual(
            loaded[0]["_created_dt"].strftime("%Y-%m"),
            "2026-12")

    def test_iso_created_with_timezone_parses(self):
        rows = [base_row(created="2026-12-01T10:00:00Z"),
                payout_row()]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(findings, [])

    def test_unknown_status_warns(self):
        _, findings, _ = audit_rows(
            [base_row(status="weird"), payout_row()])
        self.assertIn("unknown_status", codes(findings))

    def test_no_created_column_skips_date_checks(self):
        header = [h for h in HEADER if h != "created"]
        _, findings, _ = audit_rows(
            [base_row(), payout_row()], header=header)
        self.assertEqual(findings, [])


class TestSummary(unittest.TestCase):
    def test_summary_totals_clean_pair(self):
        loaded, findings, opts = audit_rows(
            [base_row(), payout_row()])
        s = doc.summarize(loaded, findings, opts)
        self.assertEqual(s["gross"], "100.00")
        self.assertEqual(s["fees"], "3.20")
        self.assertEqual(s["net"], "96.80")
        self.assertEqual(s["payout_total"], "96.80")
        self.assertEqual(s["effective_fee_rate_percent"],
                         "3.20")
        self.assertEqual(s["health_score"], 100)

    def test_per_payout_breakdown(self):
        loaded, findings, opts = audit_rows(
            [base_row(), payout_row()])
        s = doc.summarize(loaded, findings, opts)
        self.assertEqual(len(s["per_payout"]), 1)
        entry = s["per_payout"][0]
        self.assertEqual(entry["payout_id"], "po_1")
        self.assertEqual(entry["difference"], "0.00")
        self.assertEqual(entry["rows"], 1)

    def test_per_month_breakdown(self):
        nov = base_row(id="ch_0", created="2026-11-15",
                       payout_id="po_0")
        pay0 = payout_row(id="po_0", payout_id="po_0",
                          created="2026-11-17")
        loaded, findings, opts = audit_rows(
            [nov, pay0, base_row(), payout_row()])
        s = doc.summarize(loaded, findings, opts)
        self.assertEqual([m["month"] for m in s["per_month"]],
                         ["2026-11", "2026-12"])
        self.assertEqual(s["per_month"][0]["gross"], "100.00")

    def test_health_score_formula(self):
        rows = [base_row(fee="6.50", net="93.50"),
                payout_row(amount="-93.50", net="-93.50")]
        loaded, findings, opts = audit_rows(rows)
        s = doc.summarize(loaded, findings, opts)
        # 1 warning over 2 rows: 100 - 20 // 2 = 90
        self.assertEqual(s["health_score"], 90)

    def test_unassigned_summary(self):
        refund = base_row(id="re_1", type="refund",
                          amount="-20.00", fee="0.00",
                          net="-20.00", charge_id="ch_1",
                          payout_id="")
        loaded, findings, opts = audit_rows(
            [base_row(), refund, payout_row()])
        s = doc.summarize(loaded, findings, opts)
        self.assertEqual(s["unassigned_rows"], 1)
        self.assertEqual(s["unassigned_net"], "-20.00")

    def test_standalone_fee_counts_in_fees_total(self):
        fee = base_row(id="fee_1", type="stripe_fee",
                       amount="-2.00", fee="0.00", net="-2.00",
                       charge_id="ch_1")
        loaded, findings, opts = audit_rows(
            [base_row(), fee,
             payout_row(amount="-94.80", net="-94.80")])
        s = doc.summarize(loaded, findings, opts)
        self.assertEqual(s["fees"], "5.20")


class TestSamplesAndCli(unittest.TestCase):
    def sample(self, name):
        return os.path.join(SAMPLES, name)

    def test_clean_sample(self):
        code, out, _ = run_main([self.sample("clean.csv")])
        self.assertEqual(code, 0)
        self.assertIn("Transactions: 8", out)
        self.assertIn("Health score: 100/100", out)
        self.assertIn("Errors: 0  Warnings: 0", out)
        self.assertIn("Gross: 350.00", out)
        self.assertIn("Payout total: 332.53", out)

    def test_warnings_only_sample(self):
        code, out, _ = run_main(
            [self.sample("warnings-only.csv")])
        self.assertEqual(code, 0)
        self.assertIn("Transactions: 4", out)
        self.assertIn("Health score: 85/100", out)
        self.assertIn("Errors: 0  Warnings: 3", out)

    def test_warnings_only_strict_fails(self):
        code, _, _ = run_main(
            [self.sample("warnings-only.csv"), "--strict"])
        self.assertEqual(code, 1)

    def test_messy_sample(self):
        code, out, _ = run_main([self.sample("sample.csv")])
        self.assertEqual(code, 1)
        self.assertIn("Transactions: 16", out)
        self.assertIn("Health score: 35/100", out)
        self.assertIn("Errors: 9  Warnings: 7", out)
        self.assertIn("Amount unit: cents", out)

    def test_messy_sample_check_and_fail_on_never(self):
        code, _, _ = run_main(
            [self.sample("sample.csv"), "--check"])
        self.assertEqual(code, 1)
        code, _, _ = run_main(
            [self.sample("sample.csv"), "--fail-on", "never"])
        self.assertEqual(code, 0)
        code, _, _ = run_main(
            [self.sample("warnings-only.csv"),
             "--fail-on", "warning"])
        self.assertEqual(code, 1)

    def test_json_output(self):
        code, out, _ = run_main(
            [self.sample("sample.csv"), "--json"])
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertEqual(data["tool"], "stripe-payout-doctor")
        self.assertEqual(data["summary"]["errors"], 9)
        self.assertEqual(len(data["findings"]), 16)
        self.assertEqual(
            data["summary"]["per_payout"][0]["payout_id"],
            "po_1")

    def test_csv_format_output(self):
        code, out, _ = run_main(
            [self.sample("warnings-only.csv"),
             "--format", "csv"])
        self.assertEqual(code, 0)
        lines = out.strip().splitlines()
        self.assertEqual(
            lines[0],
            "severity,code,row,transaction,message,fix")
        self.assertEqual(len(lines), 4)

    def test_out_file(self):
        fd, path = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        try:
            code, out, _ = run_main(
                [self.sample("clean.csv"), "--out", path])
            self.assertEqual(code, 0)
            self.assertEqual(out, "")
            with open(path, encoding="utf-8") as fh:
                self.assertIn("Health score: 100/100",
                              fh.read())
        finally:
            os.unlink(path)

    def test_missing_file_exit_2(self):
        code, _, err = run_main(["/nonexistent/payouts.csv"])
        self.assertEqual(code, 2)
        self.assertIn("error:", err)

    def test_not_a_stripe_file_exit_2(self):
        path = write_csv([["a", "b"]], header=["x", "y"])
        try:
            code, _, err = run_main([path])
        finally:
            os.unlink(path)
        self.assertEqual(code, 2)
        self.assertIn("missing required column", err)

    def test_currency_flag_via_cli(self):
        code, out, _ = run_main(
            [self.sample("clean.csv"), "--currency", "eur"])
        self.assertEqual(code, 1)
        self.assertIn("currency_mismatch", out)

    def test_min_fee_rate_flag_via_cli(self):
        code, out, _ = run_main(
            [self.sample("warnings-only.csv"),
             "--min-fee-rate", "7"])
        self.assertEqual(code, 0)
        self.assertIn("Warnings: 2", out)

    def test_max_fee_rate_alias(self):
        code, out, _ = run_main(
            [self.sample("warnings-only.csv"),
             "--max-fee-rate", "7"])
        self.assertEqual(code, 0)
        self.assertIn("Warnings: 2", out)

    def test_verbose_shows_all_examples(self):
        code, out, _ = run_main(
            [self.sample("sample.csv"), "--verbose"])
        self.assertEqual(code, 1)
        self.assertNotIn("more (use --verbose)", out)


class TestDiffMode(unittest.TestCase):
    def _files(self, old_rows, new_rows):
        old = write_csv(old_rows)
        new = write_csv(new_rows)
        self.addCleanup(os.unlink, old)
        self.addCleanup(os.unlink, new)
        return old, new

    def test_added_removed_changed_unchanged(self):
        old = [base_row(id="ch_1"), base_row(id="ch_2"),
               base_row(id="ch_3", net="50.00")]
        new = [base_row(id="ch_1"), base_row(id="ch_3", net="48.00"),
               base_row(id="ch_4")]
        result = doc.diff_exports(
            doc.load_rows(write_csv(old))[0],
            doc.load_rows(write_csv(new))[0])
        self.assertEqual(result["added"], ["ch_4"])
        self.assertEqual(result["removed"], ["ch_2"])
        self.assertEqual(result["unchanged"], 1)
        self.assertEqual(result["changed"], [{
            "id": "ch_3",
            "changes": [{"field": "net", "old": "50.00",
                         "new": "48.00"}]}])

    def test_changed_payout_and_status_reported(self):
        old = [base_row(id="ch_1", payout_id="po_1",
                        status="available")]
        new = [base_row(id="ch_1", payout_id="", status="pending")]
        result = doc.diff_exports(
            doc.load_rows(write_csv(old))[0],
            doc.load_rows(write_csv(new))[0])
        fields = [c["field"] for c in result["changed"][0]["changes"]]
        self.assertEqual(fields, ["payout_id", "status"])

    def test_json_gains_diff_block_only_with_flag(self):
        old, new = self._files([base_row(id="ch_1")],
                               [base_row(id="ch_1"),
                                base_row(id="ch_2")])
        code, out, _ = run_main([new, "--json", "--diff", old])
        body = json.loads(out)
        self.assertEqual(body["diff"]["added"], ["ch_2"])
        self.assertEqual(body["diff"]["unchanged"], 1)
        code, out, _ = run_main([new, "--json"])
        self.assertNotIn("diff", json.loads(out))

    def test_text_diff_section_and_missing_old_file(self):
        old, new = self._files([base_row(id="ch_1")],
                               [base_row(id="ch_1", net="10.00")])
        code, out, _ = run_main([new, "--diff", old])
        self.assertIn("Diff against", out)
        self.assertIn("changed  ch_1 net:", out)
        code, _, err = run_main([new, "--diff", "/no/such.csv"])
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)


if __name__ == "__main__":
    unittest.main()
