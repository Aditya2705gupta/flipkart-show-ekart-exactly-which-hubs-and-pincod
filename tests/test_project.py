import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from generate_dataset import generate  # noqa: E402
from helpers import load, queries, run  # noqa: E402


def test_data_reproduces():
    assert generate().read_text() == generate().read_text()


def test_queries_are_named():
    assert queries(), "sql/queries.sql has no '-- name:' queries"


@pytest.mark.skipif(not os.environ.get("DATABASE_URL") and not (Path(__file__).parent.parent / ".env").exists(),
                    reason="needs DATABASE_URL (Neon)")
def test_every_query_runs_on_neon():
    generate()
    load()
    for name in queries():
        assert len(run(name)), f"{name} returned no rows"


def test_sql_and_python_rule_agree_and_guardrail_holds():
    # runs after test_every_query_runs_on_neon, which loaded this data
    import json

    import pandas as pd
    from model.evidence import evidence, main
    d = Path(__file__).parent.parent / "data"
    ev = evidence(pd.read_csv(d / "attempts.csv"), pd.read_csv(d / "calls.csv"), pd.read_csv(d / "scans.csv"))
    s = run("region_summary").iloc[0]
    assert (ev.evidence == "unsupported").sum() == s.unsupported
    assert (ev.evidence == "weak").sum() == s.weak
    m = main()
    assert m["rule_both_missing"]["genuine_flagged_pct"] < 1, "v1 must not flag genuine failures"
    assert m["top2_by_unsupported_rate"] == m["true_top2_hubs"]
    assert json.loads((Path(__file__).parent.parent / "model" / "metrics.json").read_text()) == m
