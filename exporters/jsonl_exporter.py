"""
exporters/jsonl_exporter.py
─────────────────────────────────────────────────────────────────────
CONCEPT: JSONL for Vector Databases and RAG Pipelines
─────────────────────────────────────────────────────────────────────
Why JSONL specifically (not JSON)?
  JSON puts all records in one array. To read record 10,000 you
  must load the entire file into memory first.

  JSONL (JSON Lines) puts one JSON object per line. This means:
  - You can stream records one line at a time (memory efficient)
  - You can use Unix tools: grep, head, wc -l work on JSONL
  - ChromaDB, Pinecone, and LangChain loaders all accept JSONL
  - You can append new records without rewriting the whole file

Structure of each JSONL record:
  {
    "id": "INC-000001",
    "text": "Shipment delayed due to...",   ← what gets embedded
    "metadata": { all other fields }        ← what gets stored/filtered
  }

  The 'text' field is what your sentence transformer will embed.
  The 'metadata' is what your vector DB will store for filtering
  and retrieval alongside the embedding.
─────────────────────────────────────────────────────────────────────
"""

import json
from pathlib import Path
import pandas as pd


def export_jsonl(df: pd.DataFrame, output_path: str | Path) -> Path:
    """
    Write DataFrame to JSONL format optimised for vector DB ingestion.

    Each line is a self-contained JSON document with:
      id:       incident_id (unique identifier for the vector)
      text:     the incident_description (the field to embed)
      metadata: all remaining fields as a nested dict
    """
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with open(path, "w", encoding="utf-8") as f:
        for _, row in df.iterrows():
            record = {
                "id":   row["incident_id"],
                "text": row["incident_description"],
                "metadata": {
                    "incident_category":        row["incident_category"],
                    "severity":                 row["severity"],
                    "warehouse":                row["warehouse"],
                    "region":                   row["region"],
                    "country":                  row["country"],
                    "shipment_mode":            row["shipment_mode"],
                    "supplier_name":            row["supplier_name"],
                    "root_cause":               row["root_cause"],
                    "resolution_summary":       row["resolution_summary"],
                    "corrective_action":        row["corrective_action"],
                    "resolution_effectiveness": row["resolution_effectiveness"],
                    "policy_reference":         row["policy_reference"],
                    "created_date":             row["created_date"],
                    "resolved_date":            row["resolved_date"],
                }
            }
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    return path