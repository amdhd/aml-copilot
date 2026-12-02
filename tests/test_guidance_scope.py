"""Virtual-asset red flags are retrieved only for cases that touch Bitcoin.

Needs Postgres with the guidance corpus loaded and the local embedder, so it
skips where either is missing (CI's database has no corpus)."""

import psycopg
import pytest

from agent.nodes.retrieve_guidance import VIRTUAL_ASSETS, retrieve_guidance
from db import DSN
from tests.pg import requires_db


def _corpus_loaded() -> bool:
    try:
        with psycopg.connect(DSN, connect_timeout=2) as conn:
            return conn.execute("SELECT count(*) FROM guidance WHERE source = %s",
                                (VIRTUAL_ASSETS,)).fetchone()[0] > 0
    except psycopg.Error:
        return False


pytestmark = [requires_db,
              pytest.mark.skipif(not _corpus_loaded(), reason="no guidance corpus")]


def sources(typology, currency):
    evidence = {"alert:1": {"kind": "alert", "payment_format": "Wire",
                            "currency": currency}}
    out = retrieve_guidance({"evidence": evidence, "typology": typology})["evidence"]
    return [v["source"] for v in out.values() if v["kind"] == "guidance"]


@pytest.mark.parametrize("typology", ["rapid_movement", "layering"])
def test_a_fiat_case_gets_no_virtual_asset_red_flags(typology):
    # Before scoping, a fiat Wire case took 2 of 4 (rapid_movement), 1 (layering).
    got = sources(typology, "US Dollar")
    assert len(got) == 4 and VIRTUAL_ASSETS not in got


def test_a_bitcoin_case_still_gets_them():
    assert VIRTUAL_ASSETS in sources("rapid_movement", "Bitcoin")


def test_bitcoin_anywhere_in_the_bundle_counts():
    evidence = {"alert:1": {"kind": "alert", "payment_format": "Wire",
                            "currency": "US Dollar"},
                "txn:2": {"kind": "transaction", "currency": "Bitcoin"}}
    out = retrieve_guidance({"evidence": evidence, "typology": "rapid_movement"})
    assert VIRTUAL_ASSETS in [v["source"] for v in out["evidence"].values()
                              if v["kind"] == "guidance"]
