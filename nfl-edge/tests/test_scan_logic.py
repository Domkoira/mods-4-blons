"""Scanner logic that does not need the data pipeline: attribution, thresholds, helpers."""
import numpy as np
import pytest

from edge import market as mk
from edge import scan


def test_qualification_thresholds_unchanged():
    """Guard: the diagnostic work must not weaken the standards."""
    assert scan.MIN_EV == 0.01
    assert scan.VARIANT_PASS_SHARE == 0.90
    assert scan.MIN_INDEPENDENT_OPERATORS >= 2
    assert scan.EXTREME_DISAGREE_SD == 2.5


def test_every_code_has_category_and_rank():
    assert set(scan.PRECEDENCE) == set(scan.CODE_CATEGORY)
    assert set(scan.CODE_CATEGORY.values()) <= set(scan.CATEGORIES)
    assert set(scan.CATEGORIES) == set(scan.CODE_CATEGORY.values())


def test_attribution_none_when_no_failures():
    assert scan.attribute([]) == (None, [])


def test_attribution_precedence():
    reasons = [dict(code="MODEL_FAMILIES_DISAGREE", detail=""), dict(code="NEGATIVE_EV", detail=""),
               dict(code="PRICE_INSUFFICIENT_OPERATORS", detail=""), dict(code="DATA_STARTER_UNCONFIRMED", detail="")]
    p, s = scan.attribute(reasons)
    assert p["code"] == "DATA_STARTER_UNCONFIRMED" and p["category"] == "DATA"
    assert [x["code"] for x in s] == ["NEGATIVE_EV", "MODEL_FAMILIES_DISAGREE", "PRICE_INSUFFICIENT_OPERATORS"]
    assert [x["category"] for x in s] == ["NEGATIVE_EV", "MODEL_AGREEMENT", "PRICE"]


def test_attribution_price_integrity_before_economics():
    p, _ = scan.attribute([dict(code="NEGATIVE_EV", detail=""), dict(code="PRICE_STALE", detail="")])
    assert p["code"] == "PRICE_STALE"


def test_uncertainty_before_robustness_before_agreement():
    p, s = scan.attribute([dict(code="MODEL_FAMILIES_DISAGREE", detail=""), dict(code="NOT_ROBUST_TO_PARAMETERS", detail=""),
                           dict(code="EDGE_WITHIN_MODEL_UNCERTAINTY", detail="")])
    assert [p["category"]] + [x["category"] for x in s] == ["MODEL_UNCERTAINTY", "ROBUSTNESS", "MODEL_AGREEMENT"]


@pytest.mark.parametrize("x", [-487.3, -110.2, -100.4, 104.1, 525.0, 100.0, -250.0])
def test_required_price_rounds_to_stricter_side(x):
    r = scan._am(x)
    assert mk.american_to_decimal(r) >= mk.american_to_decimal(x) - 1e-12
    assert abs(r - x) < 1


def test_ml_implied_margin_roundtrip(mdist):
    for mu in (-9.0, -3.0, 0.0, 2.5, 7.0, 13.0):
        pm = mdist.pmf(mu, 12.7)
        p = pm[mdist.ks > 0].sum() / (1 - pm[mdist.ks == 0].sum())
        assert scan.ml_implied_margin(mdist, p) == pytest.approx(mu, abs=1e-6)


def test_breakeven_delta():
    assert scan.breakeven_delta(lambda d: d - 4.2) == pytest.approx(4.2)
    assert scan.breakeven_delta(lambda d: -1.0) is None


def test_family_specs_are_disjoint_information():
    """G3 compares an EPA-only family with a points-only family: they must not share the signal feature."""
    for market, fams in scan.FAMILIES.items():
        e, p = set(fams["epa"]), set(fams["pts"])
        assert any("epa" in f for f in e) and not any("epa" in f for f in p)
        assert any("pts" in f for f in p) and not any("pts" in f for f in e)


def test_variant_share_tolerance_is_one_failure():
    """13 variants at 90%: 12/13 passes, 11/13 fails (same one-failure tolerance as 10/11 before)."""
    assert 12 / 13 >= scan.VARIANT_PASS_SHARE > 11 / 13


def test_variants_cover_each_hyperparameter():
    """Audit A9: every tuned hyperparameter is perturbed in both directions (or toggled)."""
    p = scan.load_params()
    v = scan.variants(p)
    assert len(v) == 13 and v["base"] == p
    changed = {f for name, vp in v.items() for f in vars(p) if getattr(vp, f) != getattr(p, f)}
    assert changed == set(vars(p))
