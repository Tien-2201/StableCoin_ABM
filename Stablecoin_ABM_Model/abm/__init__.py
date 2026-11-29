"""Stablecoin ABM; source data are always read-only."""
import sys

# Dynamic imports from the sibling data project must not create __pycache__ there.
sys.dont_write_bytecode = True

TOKENS = ("DAI", "USDC", "USDT")
