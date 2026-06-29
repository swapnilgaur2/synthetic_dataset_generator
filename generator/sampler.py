"""
generator/sampler.py
─────────────────────────────────────────────────────────────────────
Weighted Random Sampling Engine — Core Randomness Layer
─────────────────────────────────────────────────────────────────────
This class handles ALL random choices in the dataset generation pipeline.
It respects configured weights, supports reproducibility through seeding,
and is designed for high performance and testability.

Key Design Decisions:
- Instance-specific Random object (no global state pollution)
- Pre-computed weight lists for speed (called millions of times)
- Clear separation between weighted and uniform sampling
- Defensive programming: validation + graceful fallbacks
"""

import random
from typing import Tuple, List

from generator.config_loader import AppConfig


class Sampler:
    """
    Central sampler for all dataset generation randomness.

    Uses dependency injection (receives AppConfig) and per-instance
    random number generator for perfect reproducibility and isolation.
    """

    def __init__(self, cfg: AppConfig, seed: int = 42):
        """
        Initialize sampler with configuration and random seed.

        Args:
            cfg: Fully loaded AppConfig
            seed: Integer seed for deterministic behavior
        """
        self.cfg = cfg
        self.seed = seed

        # Instance-specific RNG — avoids polluting global random state
        self.rng = random.Random(seed)

        # Pre-compute distributions once (hot path optimization)
        dist = cfg.distributions

        # Severity
        sev = dist.get("severity", {})
        self._severity_labels: List[str] = list(sev.keys())
        self._severity_weights: List[float] = list(sev.values())

        # Resolution effectiveness
        eff = dist.get("resolution_effectiveness", {})
        self._effectiveness_labels: List[str] = list(eff.keys())
        self._effectiveness_weights: List[float] = list(eff.values())

        self._validate_weights()

    def _validate_weights(self):
        """Ensure weight configurations are valid."""
        if not self._severity_labels or len(self._severity_labels) != len(self._severity_weights):
            raise ValueError("Invalid severity distribution in config")
        if sum(self._severity_weights) == 0:
            raise ValueError("All severity weights are zero")

    # ── Category Sampling ─────────────────────────────────────────────

    def pick_category(self) -> str:
        """Weighted random selection of incident category."""
        if not self.cfg.category_names:
            raise ValueError("No categories configured")
        
        return self.rng.choices(
            self.cfg.category_names,
            weights=self.cfg.category_weights,
            k=1
        )[0]

    # ── Severity & Effectiveness ─────────────────────────────────────

    def pick_severity(self) -> str:
        """Weighted pick from severity levels."""
        return self.rng.choices(
            self._severity_labels,
            weights=self._severity_weights,
            k=1
        )[0]

    def pick_effectiveness(self) -> str:
        """Weighted pick from resolution effectiveness options."""
        return self.rng.choices(
            self._effectiveness_labels,
            weights=self._effectiveness_weights,
            k=1
        )[0]

    # ── Location & Entity Sampling ───────────────────────────────────

    def pick_warehouse(self) -> Tuple[str, str, str]:
        """
        Uniform pick from warehouses.
        Returns (warehouse_name, country, region) tuple.
        """
        if not self.cfg.warehouses:
            raise ValueError("No warehouses configured")
        
        warehouse_name = self.rng.choice(list(self.cfg.warehouses.keys()))
        meta = self.cfg.warehouses[warehouse_name]
        return warehouse_name, meta.get("country", "Unknown"), meta.get("region", "Unknown")

    def pick_supplier(self) -> str:
        """Uniform pick from suppliers."""
        if not self.cfg.suppliers:
            return "Unknown Supplier"
        return self.rng.choice(self.cfg.suppliers)

    def pick_shipment_mode(self) -> str:
        """Uniform pick from shipment modes."""
        if not self.cfg.shipment_modes:
            return "Unknown"
        return self.rng.choice(self.cfg.shipment_modes)

    # ── Policy & Text ─────────────────────────────────────────────────

    def pick_policy(self, category: str) -> str:
        """Pick and format a policy relevant to the category."""
        policy_ids = self.cfg.get_policies_for_category(category)
        if not policy_ids:
            return "POL-000 – No Policy Defined"
        
        pol_id = self.rng.choice(policy_ids)
        pol_name = self.cfg.policies.get(pol_id, "Unknown Policy")
        return f"{pol_id} – {pol_name}"

    def pick_text(self, pool_name: str, category: str) -> str:
        """
        Pick random text from a named pool for the given category.
        
        pool_name: 'descriptions', 'root_causes', 'resolutions', or 'corrective_actions'
        """
        pool = self.cfg.get_text_pool(pool_name, category)
        if not pool:
            return f"[No {pool_name} available for {category}]"
        return self.rng.choice(pool)

    # ── Ambiguity ─────────────────────────────────────────────────────

    def is_ambiguous(self) -> bool:
        """
        Bernoulli trial for ambiguous rows (~5% by default).
        These rows simulate real-world incomplete incident reports.
        """
        rate = self.cfg.distributions.get("ambiguity_rate", 0.05)
        return self.rng.random() < rate


# For quick testing
if __name__ == "__main__":
    from generator.config_loader import load_config
    cfg = load_config()
    sampler = Sampler(cfg, seed=42)
    
    print("Sample picks:")
    print("Category:", sampler.pick_category())
    print("Severity:", sampler.pick_severity())
    print("Warehouse:", sampler.pick_warehouse())
    print("Is ambiguous:", sampler.is_ambiguous())