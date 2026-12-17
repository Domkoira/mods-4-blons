"""Funnel arithmetic used in reports: marginal, sequential and sole-blocker counts."""
import pandas as pd

from edge.report import funnel_tables, GATE_NAMES


def cand(fails, primary=None):
    g = {k: k not in fails for k in GATE_NAMES}
    p = None if primary is None else dict(code=primary, category=primary.split("_")[0], detail="")
    return dict(gates=g, primary_reason=p, secondary_reasons=[])


def test_funnel_counts():
    c = pd.DataFrame([cand([]), cand(["G4_positive_ev"], "NEGATIVE_EV"),
                      cand(["G4_positive_ev", "G1_price"], "PRICE_STALE"), cand(["G2_data"], "DATA_PBP_NOT_CURRENT")])
    ft = funnel_tables(c)
    assert ft["n"] == 4
    assert ft["marginal"]["G4_positive_ev"] == 2 and ft["marginal"]["G1_price"] == 3
    assert ft["sole_blocker"]["G4_positive_ev"] == 1        # the 2-failure candidate is not counted
    assert ft["sole_blocker"]["G2_data"] == 1 and ft["sole_blocker"]["G1_price"] == 0
    seq = dict(ft["sequential"])
    assert seq["G2_data"] == 3 and seq["G1_price"] == 2 and seq["G4_positive_ev"] == 1 and seq["G6_adversarial"] == 1
    assert ft["primary"]["QUALIFIED"] == 1
