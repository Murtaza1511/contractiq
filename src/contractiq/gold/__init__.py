"""CUAD gold labels. Extraction packages must not import this package."""

from contractiq.gold.load import (
    GoldDocument,
    GoldField,
    load_master_clauses,
    load_squad_json,
)
from contractiq.gold.manifest import DEV_SPLIT_SEED, DEV_SPLIT_SIZE, build_split

__all__ = [
    "DEV_SPLIT_SEED",
    "DEV_SPLIT_SIZE",
    "GoldDocument",
    "GoldField",
    "build_split",
    "load_master_clauses",
    "load_squad_json",
]
