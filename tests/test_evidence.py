"""The evidence rule on three small cases that differ from the main data (PLAN.md)."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))
from model.evidence import evidence  # noqa: E402

CALLS = ["shipment_id", "call_at", "duration_sec"]
SCANS = ["shipment_id", "scan_type", "scan_at"]


def attempts(rows):
    return pd.DataFrame(rows, columns=["attempt_id", "shipment_id", "pincode", "attempt_no", "attempt_date", "status",
                                       "failure_reason", "reported_at"])


def test_remote_hub_with_genuine_failures_is_not_flagged():
    # 40% of first attempts fail, but every failure has a call and a departure scan: nothing is unsupported
    a = attempts([[i, f"S{i}", 1, 1, "2026-12-01", "failed" if i <= 4 else "delivered", "customer_unavailable",
                   "2026-12-01 15:00:00"] for i in range(1, 11)])
    calls = pd.DataFrame([[f"S{i}", "2026-12-01 14:50:00", 35] for i in range(1, 5)], columns=CALLS)
    scans = pd.DataFrame([[f"S{i}", "hub_departure", "2026-12-01 09:00:00"] for i in range(1, 11)], columns=SCANS)
    ev = evidence(a, calls, scans)
    assert len(ev) == 4
    assert (ev.evidence == "supported").all()


def test_call_after_report_and_scan_on_another_day_do_not_count():
    a = attempts([[1, "S1", 1, 1, "2026-12-01", "failed", "address_mismatch", "2026-12-01 19:30:00"]])
    calls = pd.DataFrame([["S1", "2026-12-01 20:10:00", 30]], columns=CALLS)              # after the report
    scans = pd.DataFrame([["S1", "hub_departure", "2026-11-30 09:00:00"],                  # the day before
                          ["S1", "hub_inbound", "2026-12-01 06:00:00"]], columns=SCANS)    # not a departure
    assert evidence(a, calls, scans).evidence.tolist() == ["unsupported"]


def test_ghost_call_without_departure_is_weak_not_unsupported():
    a = attempts([[1, "S1", 1, 1, "2026-12-01", "failed", "customer_unavailable", "2026-12-01 19:00:00"]])
    calls = pd.DataFrame([["S1", "2026-12-01 18:59:00", 2]], columns=CALLS)
    ev = evidence(a, calls, pd.DataFrame(columns=SCANS))
    assert ev.evidence.tolist() == ["weak"]          # the two-signal rule lets it through ...
    assert (ev.evidence != "supported").all()        # ... the either-signal rule flags it
    assert ev.call_sec.tolist() == [2]
