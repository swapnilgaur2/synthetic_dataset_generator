"""
sampler.py
─────────────────────────────────────────────────────────────────────
CONCEPT: Weighted Random Sampling
─────────────────────────────────────────────────────────────────────
What is sampling in this context?
  Every row in our dataset needs values picked from pools:
  a category, a severity, a warehouse, a supplier, etc.
  "Sampling" is the act of picking from those pools.

  But not all picks are equal probability. Severity shouldn't be
  50/50 Low/Critical — it should be 30/40/20/10 as configured.
  That's WEIGHTED sampling.

Key concept — random.choices() vs random.choice():
  random.choice(list)         → picks uniformly (equal probability)
  random.choices(list, k=1)   → picks uniformly, returns a LIST
  random.choices(list, weights=[...], k=1) → picks with weights

  The weights don't need to sum to 1.0 — Python normalises them.
  But we keep ours summing to 1.0 for clarity.

Key concept — why a dedicated Sampler class?
  You could call random.choices() everywhere inline. But then:
  - Every module imports random AND knows about weight lists
  - If you want to swap random for numpy, you change 20 files
  - You can't easily test sampling behaviour in isolation

  Wrapping it in a class means one import, one change point,
  and testable behaviour.

Key concept — seeding:
  random.seed(42) makes ALL subsequent random calls deterministic.
  Same seed → same dataset every run. This is critical for:
  - Reproducibility in ML experiments
  - Debugging (you can reproduce any bug)
  - Version control (dataset doesn't silently change)
─────────────────────────────────────────────────────────────────────
"""

import random
from generator.config_loader import AppConfig


class Sampler:
    """
    Handles all weighted and unweighted random sampling
    for dataset generation.

    Receives AppConfig at init — does not load config itself.
    This is Dependency Injection: the caller controls what
    config is used, making this class testable in isolation.
    """

    def __init__(self, cfg: AppConfig, seed: int = 42):
        # Seed once here. All random calls in this class and
        # any module that imports random after this will be
        # reproducible from this point forward.
        random.seed(seed)
        self.cfg = cfg

        # Pre-extract weight lists once at init rather than
        # re-reading cfg on every call. Micro-optimisation
        # but good habit for hot paths (called 20,000x).
        dist = cfg.distributions

        sev = dist.get("severity", {})
        self._severity_labels   = list(sev.keys())
        self._severity_weights  = list(sev.values())

        eff = dist.get("resolution_effectiveness", {})
        self._effectiveness_labels  = list(eff.keys())
        self._effectiveness_weights = list(eff.values())

    # ── Category ───────────────────────────────────────────────────

    def pick_category(self) -> str:
        """
        Weighted pick from all incident categories.
        Shipment Delay (12%) is more likely than System Outage (3%).
        """
        return random.choices(
            self.cfg.category_names,
            weights=self.cfg.category_weights,
            k=1
        )[0]
        # random.choices returns a list even for k=1.
        # [0] unpacks the single element.

    # ── Severity ───────────────────────────────────────────────────

    def pick_severity(self) -> str:
        """Weighted pick: Low 30%, Medium 40%, High 20%, Critical 10%."""
        return random.choices(
            self._severity_labels,
            weights=self._severity_weights,
            k=1
        )[0]

    # ── Resolution effectiveness ───────────────────────────────────

    def pick_effectiveness(self) -> str:
        """Weighted pick from resolution effectiveness options."""
        return random.choices(
            self._effectiveness_labels,
            weights=self._effectiveness_weights,
            k=1
        )[0]

    # ── Warehouse ──────────────────────────────────────────────────

    def pick_warehouse(self) -> tuple[str, str, str]:
        """
        Uniform pick from all warehouses.
        Returns (warehouse_name, country, region) as a 3-tuple.

        Why a tuple? The caller needs all three values together.
        Returning them as one unit avoids a second lookup call.
        """
        warehouse_name = random.choice(list(self.cfg.warehouses.keys()))
        meta = self.cfg.warehouses[warehouse_name]
        return warehouse_name, meta["country"], meta["region"]

    # ── Supplier ───────────────────────────────────────────────────

    def pick_supplier(self) -> str:
        """Uniform pick from supplier list."""
        return random.choice(self.cfg.suppliers)

    # ── Shipment mode ──────────────────────────────────────────────

    def pick_shipment_mode(self) -> str:
        """Uniform pick from shipment modes."""
        return random.choice(self.cfg.shipment_modes)

    # ── Policy ─────────────────────────────────────────────────────

    def pick_policy(self, category: str) -> str:
        """
        Pick a relevant policy for the given category.
        Returns formatted string: 'POL-001 – Customs Escalation Policy'

        Why format here and not in row_builder?
        Formatting is a concern of what the policy looks like,
        not of how a row is assembled. Single Responsibility Principle:
        each method does one thing.
        """
        policy_ids = self.cfg.get_policies_for_category(category)
        pol_id = random.choice(policy_ids)
        pol_name = self.cfg.policies.get(pol_id, "Unknown Policy")
        return f"{pol_id} – {pol_name}"

    # ── Text pool ──────────────────────────────────────────────────

    def pick_text(self, pool_name: str, category: str) -> str:
        """
        Pick a random entry from a named text pool for a category.

        pool_name: 'descriptions' | 'root_causes' |
                   'resolutions'  | 'corrective_actions'
        category:  display name e.g. 'Customs Issue'

        Returns a single string.
        """
        pool = self.cfg.get_text_pool(pool_name, category)
        return random.choice(pool)

    # ── Ambiguity flag ─────────────────────────────────────────────

    def is_ambiguous(self) -> bool:
        """
        Returns True with probability = ambiguity_rate from config.
        Default: 5% of rows are ambiguous.

        random.random() returns a float in [0.0, 1.0).
        Comparing to a threshold is the canonical way to implement
        a Bernoulli trial (a single yes/no random event).
        """
        rate = self.cfg.distributions.get("ambiguity_rate", 0.05)
        return random.random() < rate