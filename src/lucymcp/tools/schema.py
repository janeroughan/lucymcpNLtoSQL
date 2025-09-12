from __future__ import annotations

from typing import Dict, List, Optional
from .sql_exec import get_engine
from sqlalchemy import text


def build_schema_hint(max_tables: int = 12, max_columns: int = 8, include_schemas: Optional[List[str]] = None) -> str:
    """Return a compact schema hint string from INFORMATION_SCHEMA.

    Example line per table: SalesLT.Customer(CustomerID, FirstName, LastName)
    Limits tables and columns for prompt brevity.
    """
    include = set(s.lower() for s in include_schemas) if include_schemas else None
    sql = (
        "SELECT TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME, ORDINAL_POSITION "
        "FROM INFORMATION_SCHEMA.COLUMNS ORDER BY TABLE_SCHEMA, TABLE_NAME, ORDINAL_POSITION"
    )
    tables: Dict[str, List[str]] = {}
    with get_engine().connect() as conn:
        for schema, table, col, _pos in conn.execute(text(sql)):
            if include and schema.lower() not in include:
                continue
            key = f"{schema}.{table}"
            # Respect max_tables by skipping creation of new tables beyond the limit
            if key not in tables and len(tables) >= max_tables:
                continue
            cols = tables.setdefault(key, [])
            if len(cols) < max_columns:
                cols.append(col)
    lines = [f"{t}({', '.join(cols)})" for t, cols in list(tables.items())[:max_tables]]
    return "\n".join(lines)
