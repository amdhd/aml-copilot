"""Node 1's history is investigation time: both sides of the alert, up to
INVESTIGATION_WINDOW after it. Needs Postgres, like test_alerts.py; the GNN
half of node 1 is stubbed, since this tests which transactions the SQL keeps."""

import random
from datetime import datetime, timedelta

import psycopg
import pytest

from agent.nodes import gather_context as node
from db import ALERTS_SCHEMA, DSN, TXN_SCHEMA
from tests.pg import requires_db

pytestmark = requires_db

ALERT_TS = datetime(2022, 9, 5, 12, 0)
# name -> offset from the alert. Accounts are random so real rows never match.
OFFSETS = {
    "month_before": -timedelta(days=30),
    "minute_before": -timedelta(minutes=1),
    "same_minute": timedelta(0),
    "day_after": timedelta(days=1),
    "last_day_in_window": node.INVESTIGATION_WINDOW,
    "past_window": node.INVESTIGATION_WINDOW + timedelta(minutes=1),
}


@pytest.fixture
def case(monkeypatch):
    monkeypatch.setattr(node, "_gnn", lambda: (None, None))
    monkeypatch.setattr(node, "_check_node", lambda *a: None)
    monkeypatch.setattr(node, "explain_transaction", lambda *a: {
        "neighbours": [], "weights": [], "is_self": [], "risk_score": 0.9,
        "subgraph_size": 1})

    base = random.randrange(9 * 10**9, 10**10 - 100)
    src, dst = f"T-{base}A", f"T-{base}B"
    ids = {name: base + 1 + i for i, name in enumerate(OFFSETS)}
    with psycopg.connect(DSN, autocommit=True) as conn:
        conn.execute(ALERTS_SCHEMA)
        conn.execute(TXN_SCHEMA)
        conn.execute("INSERT INTO alerts VALUES (%s, %s, %s, %s, 1, 'Euro', 'ACH',"
                     " 0.9, 'test', 0)", (base, ALERT_TS, src, dst))
        conn.execute("INSERT INTO transactions VALUES (%s, %s, %s, %s, 1, 'Euro',"
                     " 'ACH', 0)", (base, ALERT_TS, src, dst))
        for name, offset in OFFSETS.items():
            conn.execute("INSERT INTO transactions VALUES (%s, %s, %s, 'X', 1,"
                         " 'Euro', 'ACH', 0)", (ids[name], ALERT_TS + offset, src))
    yield base, ids
    with psycopg.connect(DSN, autocommit=True) as conn:
        conn.execute("DELETE FROM alerts WHERE txn_id = %s", (base,))
        conn.execute("DELETE FROM transactions WHERE txn_id BETWEEN %s AND %s",
                     (base, base + len(OFFSETS)))


def history(alert_id):
    evidence = node.gather_context({"alert_id": alert_id})["evidence"]
    return [v["txn_id"] for k, v in evidence.items() if k.startswith("txn:")]


def test_history_spans_both_sides_of_the_alert_up_to_the_window(case):
    alert_id, ids = case
    kept = set(history(alert_id))
    assert kept == {ids[n] for n in OFFSETS if n != "past_window"}


def test_the_alerted_transaction_is_not_its_own_history(case):
    alert_id, _ = case
    assert alert_id not in history(alert_id)


def test_nearest_in_time_comes_first_so_the_limit_keeps_the_alerts_surroundings(
        case, monkeypatch):
    alert_id, ids = case
    monkeypatch.setattr(node, "HISTORY_LIMIT", 3)
    assert history(alert_id) == [ids["same_minute"], ids["minute_before"],
                                 ids["day_after"]]
