"""
config_loader.py
─────────────────────────────────────────────────────────────────────
CONCEPT: Configuration Loading and Centralisation
─────────────────────────────────────────────────────────────────────
Why does this module exist?
  Every other module in this project needs data: warehouse names,
  supplier lists, policy mappings, probability weights, text pools.
  Without a dedicated loader, every module would independently open
  and parse YAML files, scatter file path logic everywhere, and
  duplicate error handling.

  config_loader.py is the single point of truth for reading
  configuration. Every other module imports from here.

Key concept — @dataclass:
  A dataclass is a Python class that automatically generates
  __init__, __repr__, and __eq__ based on the fields you declare.
  Instead of writing:
      class Config:
          def __init__(self, warehouses, suppliers, ...):
              self.warehouses = warehouses
  you write:
      @dataclass
      class Config:
          warehouses: dict
          suppliers: list
  Cleaner, less error-prone, and self-documenting.

Key concept — pathlib.Path:
  pathlib gives you object-oriented file path manipulation.
  Instead of  os.path.join(base, 'config', 'policies.yaml')
  you write   base / 'config' / 'policies.yaml'
  Cleaner, cross-platform (Windows vs Linux), and avoids string bugs.

Key concept — dataclass field post_init:
  __post_init__ runs automatically after __init__ completes.
  We use it to derive computed fields (like category_names)
  from already-loaded data, without the caller needing to pass them.
─────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import yaml
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# ── Path resolution ────────────────────────────────────────────────
# __file__ is the path of THIS script.
# .parent gives the directory it lives in (generator/).
# .parent again gives the project root.
PROJECT_ROOT = Path(__file__).parent.parent
CONFIG_DIR   = PROJECT_ROOT / "config"
DATA_DIR     = PROJECT_ROOT / "data"


def _load_yaml(path: Path) -> dict:
    """Read a YAML file and return its parsed content as a dict."""
    with open(path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _load_text_pool(subdir: str) -> dict[str, list[str]]:
    """
    Load text pool data from data/<subdir>/.

    Supports two layouts:
      1. One file per category: customs_issue.yaml, shipment_delay.yaml, ...
         Each file has: {entries: [...]}
      2. One pooled file: pooled.yaml
         Contains: {customs_issue: [...], shipment_delay: [...], ...}

    Pooled layout takes priority if pooled.yaml exists in the folder.
    """
    pool: dict[str, list[str]] = {}
    folder = DATA_DIR / subdir

    pooled_file = folder / "pooled.yaml"
    if pooled_file.exists():
        content = _load_yaml(pooled_file)
        if content is None:
            print(f"WARNING: {pooled_file} is empty or invalid — skipping.")
            return pool
        for key, entries in content.items():
            pool[key] = entries or []
        return pool

    # Fallback: one file per category
    for yaml_file in sorted(folder.glob("*.yaml")):
        content = _load_yaml(yaml_file)
        if content is None:
            print(f"WARNING: {yaml_file} is empty or invalid — skipping.")
            pool[yaml_file.stem] = []
            continue
        pool[yaml_file.stem] = content.get("entries", [])
    return pool

def _category_to_key(category: str) -> str:
    """
    Convert a display category name to a file key.
    'Customs Issue' → 'customs_issue'
    'System Outage' → 'system_outage'
    """
    return category.lower().replace(" ", "_")


@dataclass
class AppConfig:
    """
    Central configuration object.
    Holds all loaded data and config in one place.
    Every generator module receives an instance of this.

    CONCEPT — Dependency Injection:
    Rather than each module loading its own config, we load once
    at startup and inject the same AppConfig object everywhere.
    This makes testing easy (swap in a mock config) and ensures
    there's only one parsing step.
    """
    # Raw YAML data
    distributions:  dict = field(default_factory=dict)
    categories_cfg:  dict = field(default_factory=dict)
    warehouses_cfg:  dict = field(default_factory=dict)
    suppliers_cfg:   dict = field(default_factory=dict)
    policies_cfg:    dict = field(default_factory=dict)

    # Text pools loaded from data/
    descriptions:        dict[str, list[str]] = field(default_factory=dict)
    root_causes:         dict[str, list[str]] = field(default_factory=dict)
    resolutions:         dict[str, list[str]] = field(default_factory=dict)
    corrective_actions:  dict[str, list[str]] = field(default_factory=dict)

    # Derived / convenience fields (populated in __post_init__)
    category_names:   list[str] = field(default_factory=list)
    category_weights: list[float] = field(default_factory=list)
    warehouses:       dict[str, dict] = field(default_factory=dict)
    suppliers:        list[str] = field(default_factory=list)
    shipment_modes:   list[str] = field(default_factory=list)
    policies:         dict[str, str] = field(default_factory=dict)
    category_policies: dict[str, list[str]] = field(default_factory=dict)

    def __post_init__(self):
        """Derive convenience attributes from raw config."""
        # Ordered list of category names and matching weights
        cw = self.distributions.get("category_weights", {})
        self.category_names   = list(cw.keys())
        self.category_weights = list(cw.values())

        # Flat warehouse dict: name → {country, region}
        self.warehouses     = self.warehouses_cfg.get("warehouses", {})
        self.suppliers      = self.suppliers_cfg.get("suppliers", [])
        self.shipment_modes = self.suppliers_cfg.get("shipment_modes", [])
        self.policies       = self.policies_cfg.get("policies", {})

        # Category → list of applicable policy IDs
        raw_cats = self.categories_cfg.get("categories", {})
        self.category_policies = {
            cat: cfg.get("policies", [])
            for cat, cfg in raw_cats.items()
        }

    def get_text_pool(self, pool_name: str, category: str) -> list[str]:
        """
        Retrieve text pool entries for a given category.

        Args:
            pool_name: one of 'descriptions', 'root_causes',
                       'resolutions', 'corrective_actions'
            category:  display name, e.g. 'Customs Issue'

        Returns:
            List of strings, or a fallback single-item list.
        """
        pool_map = {
            "descriptions":       self.descriptions,
            "root_causes":        self.root_causes,
            "resolutions":        self.resolutions,
            "corrective_actions": self.corrective_actions,
        }
        pool = pool_map.get(pool_name, {})
        key  = _category_to_key(category)
        return pool.get(key, [f"[No {pool_name} data for {category}]"])

    def get_policies_for_category(self, category: str) -> list[str]:
        """Return list of policy IDs applicable to a given category."""
        return self.category_policies.get(category, list(self.policies.keys()))


def load_config() -> AppConfig:
    """
    Top-level factory function. Call once at application startup.

    Returns:
        Fully populated AppConfig instance.

    CONCEPT — Factory Function:
    A factory function creates and returns an object. Callers don't
    need to know the construction details — they just call
    load_config() and get a ready-to-use AppConfig.
    """
    return AppConfig(
        distributions  = _load_yaml(CONFIG_DIR / "distributions.yaml"),
        categories_cfg = _load_yaml(CONFIG_DIR / "categories.yaml"),
        warehouses_cfg = _load_yaml(CONFIG_DIR / "warehouses.yaml"),
        suppliers_cfg  = _load_yaml(CONFIG_DIR / "suppliers.yaml"),
        policies_cfg   = _load_yaml(CONFIG_DIR / "policies.yaml"),
        descriptions       = _load_text_pool("descriptions"),
        root_causes        = _load_text_pool("root_causes"),
        resolutions        = _load_text_pool("resolutions"),
        corrective_actions = _load_text_pool("corrective_actions"),
    )
