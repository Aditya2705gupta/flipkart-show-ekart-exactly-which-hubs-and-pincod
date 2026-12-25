"""The evidence rule in pandas, a simple anomaly score, and how both score against the synthetic answer key.

Run: .venv/bin/python model/evidence.py
Writes model/metrics.json, model/hub_notes.json, report/hub_chart.png and the Tableau extracts in tableau/.
The rule here must give the same counts as the `ev` CTE in sql/queries.sql (tests/test_evidence.py checks it).
"""
import json
import sys
from pathlib import Path

import pandas as pd
from sklearn.ensemble import IsolationForest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = Path(__file__).resolve().parent


def evidence(attempts: pd.DataFrame, calls: pd.DataFrame, scans: pd.DataFrame) -> pd.DataFrame:
    """One row per failed first attempt with has_call, has_departure, call_sec, departed_at and the label:
    unsupported (no call and no departure scan that day before the report), weak (one missing) or supported."""
    f = attempts[(attempts.attempt_no == 1) & (attempts.status == "failed")].copy()
    f["reported_at"] = pd.to_datetime(f.reported_at)
    f["day"] = f.reported_at.dt.normalize()

    def before_report(events: pd.DataFrame, at: str) -> pd.DataFrame:
        e = events.merge(f[["attempt_id", "shipment_id", "day", "reported_at"]], on="shipment_id")
        e[at] = pd.to_datetime(e[at])
        return e[(e[at].dt.normalize() == e.day) & (e[at] <= e.reported_at)]

    c = before_report(calls, "call_at").groupby("attempt_id").duration_sec.max().rename("call_sec")
    s = before_report(scans[scans.scan_type == "hub_departure"], "scan_at").groupby("attempt_id").scan_at.max().rename("departed_at")
    f = f.join(c, on="attempt_id").join(s, on="attempt_id")
    f["has_call"], f["has_departure"] = f.call_sec.notna(), f.departed_at.notna()
    f["evidence"] = "weak"
    f.loc[~f.has_call & ~f.has_departure, "evidence"] = "unsupported"
    f.loc[f.has_call & f.has_departure, "evidence"] = "supported"
    return f.drop(columns="day")


def anomaly_score(ev: pd.DataFrame, pincodes: pd.DataFrame) -> pd.Series:
    """IsolationForest on attempt patterns. Higher = more unusual. A v2 review queue, not a verdict."""
    x = ev.merge(pincodes[["pincode", "distance_km"]], on="pincode", how="left")
    mins = (x.reported_at - x.departed_at).dt.total_seconds() / 60
    feats = pd.DataFrame({
        "call_sec": x.call_sec.fillna(0),
        "minutes_out": mins.fillna(-60),          # no departure scan: an impossible value the forest can isolate
        "report_hour": x.reported_at.dt.hour + x.reported_at.dt.minute / 60,
        "distance_km": x.distance_km,
    })
    forest = IsolationForest(n_estimators=200, random_state=42).fit(feats)
    return pd.Series(-forest.score_samples(feats), index=ev.index, name="anomaly")


def _pr(flag: pd.Series, truth: pd.Series) -> dict:
    tp = int((flag & truth).sum())
    return {"flagged": int(flag.sum()), "true_fakes_caught": tp,
            "precision_pct": round(100 * tp / max(flag.sum(), 1), 1),
            "recall_pct": round(100 * tp / max(truth.sum(), 1), 1),
            "genuine_flagged": int((flag & ~truth).sum()),
            "genuine_flagged_pct": round(100 * (flag & ~truth).sum() / max((~truth).sum(), 1), 1)}


def main() -> dict:
    a = pd.read_csv(DATA / "attempts.csv")
    pins = pd.read_csv(DATA / "pincodes.csv")
    ev = evidence(a, pd.read_csv(DATA / "calls.csv"), pd.read_csv(DATA / "scans.csv"))
    ev = ev.merge(pd.read_csv(OUT / "truth.csv"), on="attempt_id").merge(pins[["pincode", "hub_id"]], on="pincode")
    truth = ev.is_fake == 1
    ev["anomaly"] = anomaly_score(ev, pins).values

    # v2 idea: the rule lets some attempts through (a ghost call, or a scan but no call). Rank those by the
    # anomaly score and review the top 25: how many are fakes, against the base rate among them?
    passed = ev[ev.evidence != "unsupported"]
    top = passed.nlargest(25, "anomaly")

    # hub ranking: raw failure rate (today's view) vs the unsupported rate, against the true fake rate per hub
    firsts = a[a.attempt_no == 1].merge(pins[["pincode", "hub_id"]], on="pincode").groupby("hub_id").size()
    hub = ev.groupby("hub_id").agg(failed=("attempt_id", "size"), fakes=("is_fake", "sum"),
                                   unsupported=("evidence", lambda s: (s == "unsupported").sum()))
    hub["failed_rate"] = hub.failed / firsts
    hub["unsupported_rate"] = hub.unsupported / hub.failed
    hub["fake_rate"] = hub.fakes / hub.failed
    true_top2 = set(hub.fake_rate.nlargest(2).index)

    m = {
        "failed_first_attempts": len(ev),
        "true_fakes": int(truth.sum()),
        "rule_both_missing": _pr(ev.evidence == "unsupported", truth),
        "rule_either_missing": _pr(ev.evidence != "supported", truth),
        "anomaly_review_top25": {"reviewed": len(top), "fakes_found": int(top.is_fake.sum()),
                                 "base_rate_pct": round(100 * passed.is_fake.mean(), 1)},
        "hub_rank_corr_with_true_fake_rate": {
            "raw_failure_rate": round(hub.failed_rate.corr(hub.fake_rate, method="spearman"), 2),
            "unsupported_rate": round(hub.unsupported_rate.corr(hub.fake_rate, method="spearman"), 2)},
        "true_top2_hubs": sorted(true_top2),
        "top2_by_raw_failure_rate": sorted(hub.failed_rate.nlargest(2).index),
        "top2_by_unsupported_rate": sorted(hub.unsupported_rate.nlargest(2).index),
    }
    (OUT / "metrics.json").write_text(json.dumps(m, indent=2) + "\n")
    return m


def outputs() -> None:
    """Tableau extracts, the README chart and the hub notes, all from the SQL on Neon."""
    sys.path.insert(0, str(ROOT))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from helpers import run

    tab = ROOT / "tableau"
    views = {n: run(n) for n in ["hub_ranking", "pincode_drilldown", "hub_weekly_trend", "flagged_attempts", "region_summary"]}
    for n in ["hub_ranking", "pincode_drilldown", "hub_weekly_trend", "flagged_attempts"]:
        views[n].to_csv(tab / f"{n}.csv", index=False)

    h = views["hub_ranking"].sort_values("unsupported_pct")
    region = float(views["region_summary"].unsupported_pct[0])
    fig, ax = plt.subplots(figsize=(7.5, 4.2), dpi=150)
    colors = ["#2874f0" if r <= 2 else "#b8c2cc" for r in h.rank_unsupported]
    ax.barh(h.hub_name, h.unsupported_pct, color=colors, height=.62)
    ax.axvline(region, color="#445564", lw=1, ls=(0, (3, 3)))
    ax.text(region + .6, -.9, f"region {region:.1f}%", fontsize=8, color="#445564", va="bottom")
    for y, (v, f) in enumerate(zip(h.unsupported_pct, h.failed_pct)):
        ax.text(v + .6, y, f"{v:.1f}%   (failed {f:.1f}%)", va="center", fontsize=8, color="#0a1317",
                bbox={"facecolor": "white", "edgecolor": "none", "pad": 1})
    ax.set_xlabel("Failed first attempts with no call and no hub-departure scan (%)", fontsize=9)
    ax.set_xlim(0, max(h.unsupported_pct) * 1.45)
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(labelsize=8)
    ax.set_title("Unsupported failed first attempts by hub (synthetic data)", fontsize=10, loc="left")
    fig.tight_layout()
    fig.savefig(ROOT / "report" / "hub_chart.png")
    plt.close(fig)

    # one short note per hub for the weekly review: a template filled from the SQL (no LLM runs offline)
    pins = views["pincode_drilldown"]
    notes = {}
    for r in views["hub_ranking"].itertuples():
        top = pins[(pins.hub_id == r.hub_id) & (pins.unsupported > 0)].nsmallest(2, "rank_in_hub")
        where = " and ".join(f"pincode {p.pincode} ({p.distance_km:g} km out, {p.unsupported} unsupported)" for p in top.itertuples())
        if r.unsupported_pct >= 2 * region:
            notes[r.hub_id] = (f"Audit this week. {r.unsupported} of {r.failed} failed first attempts "
                               f"({r.unsupported_pct:.1f}%) had no call and no departure scan, against {region:.1f}% "
                               f"for the region. Start with {where}.")
        elif r.unsupported_pct >= region:
            notes[r.hub_id] = (f"Watch. {r.unsupported_pct:.1f}% unsupported, a little above the region's "
                               f"{region:.1f}%. Top pincodes: {where or 'none'}.")
        else:
            notes[r.hub_id] = (f"No action. {r.unsupported_pct:.1f}% unsupported, below the region's {region:.1f}%"
                               + (f"; its {r.failed_pct:.1f}% failure rate is backed by calls and scans." if r.rank_failed <= 3 else "."))
    (OUT / "hub_notes.json").write_text(json.dumps(notes, indent=2) + "\n")


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
    outputs()
    print("wrote model/metrics.json, model/hub_notes.json, report/hub_chart.png, tableau/*.csv")
