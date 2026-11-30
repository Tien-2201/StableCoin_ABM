"""Calculated confidence proxy shared by all severities, not observed sentiment."""
import numpy as np


def confidence_components(prices, balances, initial_balances, initial_prices, cfg, access=1., delay=0):
    peg = np.clip((np.abs(prices - 1) - cfg.recovery_tolerance) / cfg.confidence_depeg_scale, 0., 1.)
    shares = balances / balances.sum()
    initial_shares = initial_balances / initial_balances.sum()
    inventory = np.clip((shares - initial_shares) / cfg.confidence_inventory_scale, 0., 1.)
    liquidity = float(np.clip(1 - (balances @ initial_prices) / (initial_balances @ initial_prices), 0., 1.))
    external = float(np.clip(max(1 - access, delay / cfg.confidence_settlement_scale_hours), 0., 1.))
    target = np.clip(1 - cfg.confidence_price_weight * peg - cfg.confidence_inventory_weight * inventory
                     - cfg.confidence_liquidity_weight * liquidity - cfg.confidence_external_weight * external, 0., 1.)
    return dict(target=target, peg=peg, inventory=inventory, liquidity=liquidity, external=external)


def update_confidence(current, target, scenario):
    tau = np.where(target < current, scenario.confidence_fall_hours, scenario.confidence_recovery_hours)
    return np.clip(current + (target - current) * (-np.expm1(-1. / tau)), 0., 1.)


def confidence_columns(confidence, components, tokens):
    columns = dict(confidence_liquidity_stress=components["liquidity"], confidence_external_stress=components["external"])
    for k, token in enumerate(tokens):
        columns.update({f"confidence_{token}": float(confidence[k]),
                        f"confidence_target_{token}": float(components["target"][k]),
                        f"confidence_peg_stress_{token}": float(components["peg"][k]),
                        f"confidence_inventory_stress_{token}": float(components["inventory"][k])})
    return columns
