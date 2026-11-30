"""Memory of scenario-specific external discounts, in price-loss units."""
import numpy as np


def confidence_components(prices, balances, initial_balances, initial_prices, cfg, access=1., delay=0,
                          *, historical, reference):
    # Preserve the existing diagnostic series and their scales in exports.
    # None of these four series feeds the trust update.
    peg = np.clip((np.abs(prices - 1) - cfg.recovery_tolerance) / .05, 0., 1.)
    shares = balances / balances.sum()
    initial_shares = initial_balances / initial_balances.sum()
    inventory = np.clip((shares - initial_shares) / .25, 0., 1.)
    liquidity = float(np.clip(1 - (balances @ initial_prices) / (initial_balances @ initial_prices), 0., 1.))
    external = float(np.clip(max(1 - access, delay / 24.), 0., 1.))
    target = np.clip(reference / historical, 0., 1.)
    return dict(target=target, peg=peg, inventory=inventory, liquidity=liquidity, external=external)


def update_confidence(current, target, half_life_hours):
    """Apply a bounded, symmetric hourly update without a recovery gate."""
    weight = -np.expm1(-np.log(2.) / half_life_hours)
    return np.clip(current + weight * (target - current), 0., 1.)


def assessed_peg_risk(spot_risk, confidence):
    """Use the larger of spot and remembered risk without adding them."""
    return spot_risk if confidence is None else np.maximum(spot_risk, 1. - confidence)


def confidence_columns(confidence, components, tokens):
    columns = dict(confidence_liquidity_stress=components["liquidity"], confidence_external_stress=components["external"])
    for k, token in enumerate(tokens):
        columns.update({f"confidence_{token}": float(confidence[k]),
                        f"confidence_target_{token}": float(components["target"][k]),
                        f"confidence_peg_stress_{token}": float(components["peg"][k]),
                        f"confidence_inventory_stress_{token}": float(components["inventory"][k])})
    return columns
