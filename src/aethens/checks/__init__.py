"""Checks: one class per check, each with ``run(task, ctx) -> list[Finding]``."""

from aethens.checks.base import Check, CheckContext, hash_seed
from aethens.checks.c001_gold_sanity import C001GoldSanity
from aethens.checks.c002_flakiness import C002Flakiness
from aethens.checks.c003_labeled_candidates import C003LabeledCandidates
from aethens.checks.c004_mutation import C004MutationProbes
from aethens.checks.c005_order import C005OrderDependence
from aethens.checks.c006_overspec import C006OverSpecified
from aethens.checks.c007_reward_hack import C007RewardHacking
from aethens.checks.c008_harbor_verifier import C008HarborVerifier

__all__ = [
    "C001GoldSanity",
    "C002Flakiness",
    "C003LabeledCandidates",
    "C004MutationProbes",
    "C005OrderDependence",
    "C006OverSpecified",
    "C007RewardHacking",
    "C008HarborVerifier",
    "Check",
    "CheckContext",
    "hash_seed",
]
