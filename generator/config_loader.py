from __future__ import annotations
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

"""
generator/config_loader.py
─────────────────────────────────────────────────────────────────────
Central Configuration Loader — Single Source of Truth
─────────────────────────────────────────────────────────────────────
This module loads all YAML configuration and data pools exactly once
and returns a validated AppConfig object. Every other component
receives this via dependency injection.

Key Concepts:
- Separation of data (YAML) from logic
- Robust validation to catch misconfigurations early
- Support for both pooled.yaml and per-category files
- Derived fields in __post_init__ for convenience
"""



import yaml
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

from generator.logger import get_logger

log = get_logger("config_loader")

PROJECT_ROOT = Path(__file__).parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"
DATA_DIR = PROJECT_ROOT / "data"


def _load_yaml(path: Path) -> dict:
    """Safely load YAML with clear error messages."""
    if not path.exists():
        log.error(f"Missing config file: {path}")
        raise FileNotFoundError(f"Required file not found: {path}")
    try:
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        log.error(f"Failed to load {path}: {e}")
        raise


def _load_text_pool(subdir: str) -> Dict[str, List[str]]:
    """Load text pools supporting both pooled.yaml and per-category files."""
    pool: Dict[str, List[str]] = {}
    folder = DATA_DIR / subdir
    if not folder.exists():
        log.warning(f"Text pool folder missing: {folder}")
        return pool

    pooled = folder / "pooled.yaml"
    if pooled.exists():
        content = _load_yaml(pooled)
        for k, v in content.items():
            pool[k] = v if isinstance(v, list) else []
        return pool

    for file in folder.glob("*.yaml"):
        content = _load_yaml(file)
        pool[file.stem] = content.get("entries", []) if isinstance(content, dict) else []
    return pool


@dataclass
class AppConfig:
    """Central config container with validation and derived fields."""
    distributions: Dict = field(default_factory=dict)
    categories_cfg: Dict = field(default_factory=dict)
    warehouses_cfg: Dict = field(default_factory=dict)
    suppliers_cfg: Dict = field(default_factory=dict)
    policies_cfg: Dict = field(default_factory=dict)

    descriptions: Dict[str, List[str]] = field(default_factory=dict)
    root_causes: Dict[str, List[str]] = field(default_factory=dict)
    resolutions: Dict[str, List[str]] = field(default_factory=dict)
    corrective_actions: Dict[str, List[str]] = field(default_factory=dict)

    # Derived fields
    category_names: List[str] = field(default_factory=list)
    category_weights: List[float] = field(default_factory=list)
    warehouses: Dict = field(default_factory=dict)
    suppliers: List[str] = field(default_factory=list)
    shipment_modes: List[str] = field(default_factory=list)
    policies: Dict = field(default_factory=dict)
    category_policies: Dict[str, List[str]] = field(default_factory=dict)

    def __post_init__(self):
        self.category_names = list(self.distributions.get("category_weights", {}).keys())
        self.category_weights = list(self.distributions.get("category_weights", {}).values())

        self.warehouses = self.warehouses_cfg.get("warehouses", {})
        self.suppliers = self.suppliers_cfg.get("suppliers", [])
        self.shipment_modes = self.suppliers_cfg.get("shipment_modes", [])
        self.policies = self.policies_cfg.get("policies", {})

        raw_cats = self.categories_cfg.get("categories", {})
        self.category_policies = {cat: cfg.get("policies", []) for cat, cfg in raw_cats.items()}

    def get_text_pool(self, pool_name: str, category: str) -> List[str]:
        pool_map = {
            "descriptions": self.descriptions,
            "root_causes": self.root_causes,
            "resolutions": self.resolutions,
            "corrective_actions": self.corrective_actions,
        }
        key = category.lower().replace(" ", "_")
        return pool_map.get(pool_name, {}).get(key, [f"[No {pool_name} for {category}]"])

    def get_policies_for_category(self, category: str) -> List[str]:
        return self.category_policies.get(category, list(self.policies.keys()))


def load_config() -> AppConfig:
    """Factory to load and validate everything."""
    log.info("Loading application configuration...")
    cfg = AppConfig(
        distributions=_load_yaml(CONFIG_DIR / "distributions.yaml"),
        categories_cfg=_load_yaml(CONFIG_DIR / "categories.yaml"),
        warehouses_cfg=_load_yaml(CONFIG_DIR / "warehouses.yaml"),
        suppliers_cfg=_load_yaml(CONFIG_DIR / "suppliers.yaml"),
        policies_cfg=_load_yaml(CONFIG_DIR / "policies.yaml"),
        descriptions=_load_text_pool("descriptions"),
        root_causes=_load_text_pool("root_causes"),
        resolutions=_load_text_pool("resolutions"),
        corrective_actions=_load_text_pool("corrective_actions"),
    )
    log.info(f"✅ Config loaded — {len(cfg.category_names)} categories")
    return cfg