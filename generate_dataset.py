"""Synthetic Ekart last-mile data for one region: 12 hubs, 6 weeks of delivery attempts, calls, hub scans and
support contacts. Fixed seed, so it reproduces exactly. Synthetic, not Flipkart data.

Shaped to public facts in RESEARCH.md:
- ~60% of Big Billion Days 2026 buyers came from Tier 2+ cities (tamtam.ai account plan, clickpost.ai), so
  ~60% of shipments here go to Tier 2+ pincodes.
- The review "My package sat 16 km away for over a week with false 'Pincode-Address mismatch' and fake
  'Delivery Unsuccessful' updates, without a single call" (mwm.ai), so faked attempts rise with distance from
  the hub and carry those two reasons.
Every rate below (failure, faking, calls, support contacts) is my assumption.
"""
import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path

SEED = 42
ROOT = Path(__file__).parent
DATA = ROOT / "data"
TRUTH = ROOT / "model" / "truth.csv"   # the answer key: never loaded into the database
START = date(2026, 11, 9)              # a Monday; 6 weeks to 20 Dec 2026
DAYS = 42
GENERATED_AT = "2026-12-21T00:00:00+00:00"

# hub_id, tier, share of shipments, genuine failure rate, fake rate (per first attempt, before distance)
HUBS = [
    ("H01", "Metro", .21, .08, .006), ("H02", "Metro", .19, .07, .008), ("H03", "Tier 3", .05, .10, .150),
    ("H04", "Tier 2", .08, .09, .010), ("H05", "Tier 2", .07, .08, .012), ("H06", "Tier 2", .07, .10, .015),
    ("H07", "Tier 3", .05, .11, .010), ("H08", "Tier 2", .08, .09, .085), ("H09", "Tier 2", .06, .09, .008),
    ("H10", "Tier 3", .04, .11, .020), ("H11", "Tier 3", .05, .21, .008), ("H12", "Tier 2", .05, .09, .012),
]
FAKE_REASONS = [("customer_unavailable", .6), ("address_mismatch", .3), ("door_locked", .1)]
REAL_REASONS = [("customer_unavailable", .45), ("customer_refused", .2), ("cod_not_ready", .15),
                ("address_mismatch", .15), ("door_locked", .05)]


def _pick(rng, pairs):
    return rng.choices([p for p, _ in pairs], weights=[w for _, w in pairs])[0]


def _ts(d: date, hour: float) -> str:
    return (datetime(d.year, d.month, d.day) + timedelta(minutes=round(hour * 60))).isoformat(sep=" ")


def _write(name: str, header: list[str], rows: list) -> Path:
    path = DATA / f"{name}.csv"
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return path


def generate(shipments: int = 9000) -> Path:
    rng = random.Random(SEED)
    DATA.mkdir(exist_ok=True)
    TRUTH.parent.mkdir(exist_ok=True)

    hubs, pins = [], []
    for n, (hub, tier, *_rest) in enumerate(HUBS):
        hubs.append([hub, f"Hub {hub[1:]}", tier, GENERATED_AT])
        for k in range(10):   # 10 pincodes per hub; the last few sit far out (the "16 km away" case)
            far = k >= 7
            km = round(rng.uniform(11, 19) if far else rng.uniform(1, 10), 1)
            pins.append([f"99{n + 1:02d}{k + 1:02d}", hub, tier, km])
    hub_of = {h[0]: h for h in HUBS}
    pins_by_hub = {h[0]: [p for p in pins if p[1] == h[0]] for h in HUBS}

    attempts, calls, scans, contacts, truth = [], [], [], [], []
    aid = 0
    for s in range(1, shipments + 1):
        ship = f"S{s:05d}"
        hub = rng.choices([h[0] for h in HUBS], weights=[h[2] for h in HUBS])[0]
        _, _, _, genuine, fake = hub_of[hub]
        pin = rng.choice(pins_by_hub[hub])
        km = pin[3]
        d = START + timedelta(days=rng.randrange(DAYS))
        scans.append([ship, "hub_inbound", _ts(d - timedelta(days=1), rng.uniform(20, 23.5))])

        p_fake = min(.6, fake * (.3 + km / 8))
        roll = rng.random()
        outcome = "fake" if roll < p_fake else "fail" if roll < p_fake + genuine else "delivered"
        aid += 1
        depart = rng.uniform(8.5, 10.5)
        if outcome == "delivered":
            report = rng.uniform(depart + .5, 19)
            attempts.append([aid, ship, pin[0], 1, d.isoformat(), "delivered", "", _ts(d, report)])
            scans.append([ship, "hub_departure", _ts(d, depart)])
            if rng.random() < .7:
                calls.append([ship, _ts(d, report - rng.uniform(.05, .4)), rng.randint(20, 90)])
            continue

        if outcome == "fail":   # a real failed attempt: the rider left the hub and nearly always called
            reason = _pick(rng, REAL_REASONS)
            report = rng.uniform(depart + .7, 19)
            if rng.random() < .98:
                scans.append([ship, "hub_departure", _ts(d, depart)])
            if rng.random() < .92:
                calls.append([ship, _ts(d, report - rng.uniform(.03, .3)), rng.randint(18, 75)])
            contact_p, gap = .12, [1, 1, 2]
        else:                   # a faked attempt: marked failed at the end of the shift
            reason = _pick(rng, FAKE_REASONS)
            report = rng.uniform(18.5, 20.5)
            if rng.random() < .25:   # left the hub, never reached the door
                scans.append([ship, "hub_departure", _ts(d, depart)])
            r = rng.random()
            if r < .12:              # a 1-4 second "ghost" call just before the report
                calls.append([ship, _ts(d, report - rng.uniform(.0, .05)), rng.randint(1, 4)])
            elif r < .20:            # a call only after the report: does not count as evidence
                calls.append([ship, _ts(d, report + rng.uniform(.1, 1)), rng.randint(10, 40)])
            contact_p, gap = .45, [1, 2, 3]
        attempts.append([aid, ship, pin[0], 1, d.isoformat(), "failed", reason, _ts(d, report)])
        truth.append([aid, int(outcome == "fake")])
        if rng.random() < contact_p:
            contacts.append([ship, _ts(d + timedelta(days=1), rng.uniform(9, 21))])

        # re-attempts until delivered (at most 3 attempts in total)
        nd = d
        for n in (2, 3):
            nd = nd + timedelta(days=rng.choice(gap))
            aid += 1
            ok = n == 3 or rng.random() < .85
            dep = rng.uniform(8.5, 10.5)
            scans.append([ship, "hub_departure", _ts(nd, dep)])
            attempts.append([aid, ship, pin[0], n, nd.isoformat(), "delivered" if ok else "failed",
                             "" if ok else "customer_unavailable", _ts(nd, rng.uniform(dep + .5, 19))])
            if ok:
                break

    _write("hubs", ["hub_id", "hub_name", "tier", "fetched_at"], hubs)
    _write("pincodes", ["pincode", "hub_id", "tier", "distance_km"], pins)
    _write("calls", ["shipment_id", "call_at", "duration_sec"], calls)
    _write("scans", ["shipment_id", "scan_type", "scan_at"], scans)
    _write("support_contacts", ["shipment_id", "contact_at"], contacts)
    with TRUTH.open("w", newline="") as f:
        csv.writer(f).writerows([["attempt_id", "is_fake"], *truth])
    return _write("attempts", ["attempt_id", "shipment_id", "pincode", "attempt_no", "attempt_date", "status",
                               "failure_reason", "reported_at"], attempts)


if __name__ == "__main__":
    print(f"wrote {generate()}")
