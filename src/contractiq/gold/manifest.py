"""Deterministic development split inside the official 408-contract pool.

Rank each training contract by SHA-256 of ``"{seed}:{contract_id}"``.
The first 82 keys, in that rank order, are the development set. The other
326 stay in ``dev_train``. The official 102-contract test set is never an
input to this function.
"""

import hashlib
from dataclasses import dataclass

DEV_SPLIT_SEED = 20261211
DEV_SPLIT_SIZE = 82
PILOT_SIZE = 10


@dataclass(frozen=True)
class SplitAssignment:
    seed: int
    dev: tuple[str, ...]
    dev_train: tuple[str, ...]


def split_rank(contract_id: str, seed: int = DEV_SPLIT_SEED) -> str:
    return hashlib.sha256(f"{seed}:{contract_id}".encode()).hexdigest()


def build_split(
    train_contract_ids: list[str],
    *,
    seed: int = DEV_SPLIT_SEED,
    size: int = DEV_SPLIT_SIZE,
) -> SplitAssignment:
    unique = sorted(set(train_contract_ids))
    if len(unique) != len(train_contract_ids):
        raise ValueError("training contract ids are not unique")
    if len(unique) != 408:
        raise ValueError(f"expected 408 training contracts, found {len(unique)}")
    if not 0 < size < len(unique):
        raise ValueError("development size must sit strictly inside the training pool")
    ranked = tuple(sorted(unique, key=lambda contract_id: (split_rank(contract_id, seed), contract_id)))
    dev = ranked[:size]
    dev_train = ranked[size:]
    if set(dev) & set(dev_train):
        raise ValueError("development and remainder overlap")
    if len(dev_train) != len(unique) - size:
        raise ValueError("remainder size does not match")
    return SplitAssignment(seed=seed, dev=dev, dev_train=dev_train)


def pilot_contract_ids(dev_ids_in_rank_order: list[str], *, size: int = PILOT_SIZE) -> list[str]:
    """Take the first `size` development ids.

    The frozen manifest already stores `dev` in rank order. This slices that
    list. It does not re-roll the ranking and it does not read the test split.
    """
    if len(dev_ids_in_rank_order) != DEV_SPLIT_SIZE:
        raise ValueError(
            f"expected the frozen development list of {DEV_SPLIT_SIZE}, "
            f"found {len(dev_ids_in_rank_order)}"
        )
    if not 0 < size <= len(dev_ids_in_rank_order):
        raise ValueError("pilot size must sit inside the development list")
    return list(dev_ids_in_rank_order[:size])
