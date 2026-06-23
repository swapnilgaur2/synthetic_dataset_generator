"""
row_builder.py
─────────────────────────────────────────────────────────────────────
CONCEPT: Single Row Construction — The Core of the Generator
─────────────────────────────────────────────────────────────────────
This module's job is simple to state but central to everything:
given a row index, produce one complete incident record as a dict.

Key concept — dict as a data record:
  We return each row as a plain Python dict where keys are column
  names and values are the field values. pandas can directly
  convert a list of dicts into a DataFrame:
      pd.DataFrame([row1_dict, row2_dict, ...])
  This is the most readable and debuggable pattern for building
  tabular data programmatically.

Key concept — ambiguous rows:
  ~5% of rows are intentionally incomplete. They simulate real
  enterprise data where an incident was logged but not yet
  investigated. These rows have generic root cause, resolution,
  and corrective action text. This is important for RAG because
  a retrieval system should learn that some records are
  genuinely uninformative.

Key concept — Single Responsibility:
  row_builder does NOT sample, does NOT generate dates, does NOT
  apply noise. It calls Sampler and DateEngine for those concerns.
  Its only job is to orchestrate those calls and assemble the dict.
  This makes each module independently testable.
─────────────────────────────────────────────────────────────────────
"""

from generator.config_loader import AppConfig
from generator.sampler import Sampler
from generator.date_engine import DateEngine


# Ambiguous fallback text — used for ~5% of rows
_AMBIGUOUS_DESCRIPTION = [
    "Customer reported delivery issue. Investigation pending.",
    "Unexpected shipment exception observed. Root cause under review.",
    "Issue reported by warehouse team. Details awaited.",
    "Incident flagged by operations. Status: under investigation.",
    "Anomaly detected in shipment data. Team reviewing.",
    "Complaint received. Root cause not yet determined.",
    "Operational issue identified. Priority assessment in progress.",
    "Escalation raised by regional manager. Details unclear.",
    "Incident report submitted. Initial review underway.",
    "Freight exception logged in system. Cause unknown.",
    "Unusual pattern flagged by analytics system.",
    "Stakeholder complaint registered. Follow-up scheduled.",
    "Service failure reported. Documentation incomplete.",
    "Supply chain disruption noted. Specifics unclear.",
    "Issue severity to be determined. Initial triage underway.",
]

_AMBIGUOUS_ROOT_CAUSE   = "Root cause under investigation."
_AMBIGUOUS_RESOLUTION   = "Resolution pending. Investigation in progress."
_AMBIGUOUS_CORRECTIVE   = "Corrective action to be determined post-investigation."
_AMBIGUOUS_POLICY       = "POL-073 – Root Cause Analysis Policy"


class RowBuilder:
    """
    Constructs one incident row at a time.
    Orchestrates Sampler and DateEngine to assemble a complete record.
    """

    def __init__(self, cfg: AppConfig, sampler: Sampler, date_engine: DateEngine):
        self.cfg         = cfg
        self.sampler     = sampler
        self.date_engine = date_engine

    def build(self, index: int) -> dict:
        """
        Build and return one complete incident record as a dict.

        Args:
            index: zero-based row index, used to generate incident_id

        Returns:
            dict with all 16 columns populated
        """
        # Incident ID: zero-padded 7-digit number
        # zfill(7) pads with leading zeros: 1 → '000001'
        incident_id = f"INC-{str(index + 1).zfill(7)}"

        # Decide category first — everything else depends on it
        category = self.sampler.pick_category()
        severity = self.sampler.pick_severity()

        # Decide ambiguity AFTER category so category metadata
        # (warehouse, region, country) is still realistic even
        # for ambiguous rows
        ambiguous = self.sampler.is_ambiguous()

        if ambiguous:
            import random
            description      = random.choice(_AMBIGUOUS_DESCRIPTION)
            root_cause       = _AMBIGUOUS_ROOT_CAUSE
            resolution       = _AMBIGUOUS_RESOLUTION
            corrective       = _AMBIGUOUS_CORRECTIVE
            policy_reference = _AMBIGUOUS_POLICY
        else:
            description      = self.sampler.pick_text("descriptions", category)
            root_cause       = self.sampler.pick_text("root_causes", category)
            resolution       = self.sampler.pick_text("resolutions", category)
            corrective       = self.sampler.pick_text("corrective_actions", category)
            policy_reference = self.sampler.pick_policy(category)

        warehouse, country, region = self.sampler.pick_warehouse()
        shipment_mode  = self.sampler.pick_shipment_mode()
        supplier       = self.sampler.pick_supplier()
        effectiveness  = self.sampler.pick_effectiveness()
        created, resolved = self.date_engine.pick_date_pair(severity)

        # Return as ordered dict — column order matches the spec
        return {
            "incident_id":              incident_id,
            "incident_description":     description,
            "incident_category":        category,
            "severity":                 severity,
            "warehouse":                warehouse,
            "region":                   region,
            "country":                  country,
            "shipment_mode":            shipment_mode,
            "supplier_name":            supplier,
            "root_cause":               root_cause,
            "resolution_summary":       resolution,
            "corrective_action":        corrective,
            "resolution_effectiveness": effectiveness,
            "policy_reference":         policy_reference,
            "created_date":             created,
            "resolved_date":            resolved,
        }