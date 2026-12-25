from pathlib import Path
from typing import Any

import pandas as pd

from app.reporting.safety import is_formula_like


def generate_csv_report(
    *,
    output_path: Path,
    columns: list[dict[str, str]],
    rows: list[dict[str, Any]],
    template_config: dict[str, Any] | None = None,
) -> Path:
    """Generate a CSV report using pandas."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    col_names = [c["name"] for c in columns]
    col_mappings: dict[str, str] = (template_config or {}).get("column_mappings") or {}

    safe_rows = [{k: f"'{v}" if is_formula_like(v) else v for k, v in row.items()} for row in rows]
    df = pd.DataFrame(safe_rows, columns=col_names)
    if col_mappings:
        df = df.rename(columns=col_mappings)
    df.columns = [f"'{c}" if is_formula_like(c) else c for c in df.columns]
    df.to_csv(output_path, index=False)
    return output_path
