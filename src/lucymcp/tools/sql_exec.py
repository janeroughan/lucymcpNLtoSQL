"""Read-only SQL execution against Azure SQL.

- Enforces SELECT-only queries (rejects DDL/DML).
- Uses SQLAlchemy + pyodbc connection.
- Connection is configured via environment variables.

Env vars:
    AZURE_SQL_SERVER   : e.g. yourserver.database.windows.net
    AZURE_SQL_DATABASE : e.g. yourdb
    AZURE_SQL_USERNAME : e.g. user@yourtenant
    AZURE_SQL_PASSWORD : password
    AZURE_SQL_DRIVER   : optional, default "ODBC Driver 18 for SQL Server"

Notes:
- Requires the ODBC driver installed on Windows. See README for setup.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List
from dataclasses import dataclass

try:
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import Engine
except Exception as e:  # pragma: no cover
    create_engine = None  # type: ignore
    Engine = None  # type: ignore

# Load .env if present (local dev)
try:  # pragma: no cover
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

# Optional: pyodbc for driver checks
try:  # pragma: no cover
    import pyodbc  # type: ignore
except Exception:
    pyodbc = None  # type: ignore


@dataclass
class QueryResult:
    columns: List[str]
    rows: List[List[Any]]
    rowcount: int


_SELECT_ONLY = re.compile(r"^\s*select\b", re.IGNORECASE | re.DOTALL)


def is_select_only(sql: str) -> bool:
    """Return True if SQL appears to be a single SELECT statement.

    - Disallows semicolons used to chain statements (except trailing whitespace/semicolon).
    - Disallows with leading "WITH" CTEs? We allow CTEs as they are part of SELECT.
    - Disallows keywords like INSERT, UPDATE, DELETE, MERGE, DROP, ALTER, CREATE.
    """
    s = sql.strip().rstrip(";").strip()
    if not s:
        return False

    # no multiple statements
    if ";" in s:
        return False

    # Block common DML/DDL
    banned = r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|EXEC|EXECUTE|GRANT|REVOKE)\b"
    if re.search(banned, s, flags=re.IGNORECASE):
        return False

    # Allow WITH ... SELECT and plain SELECT
    if re.match(r"^(WITH\b.*)?SELECT\b", s, flags=re.IGNORECASE | re.DOTALL):
        return True
    return False


def _build_connection_string() -> str:
    server = os.getenv("AZURE_SQL_SERVER")
    database = os.getenv("AZURE_SQL_DATABASE")
    username = os.getenv("AZURE_SQL_USERNAME")
    password = os.getenv("AZURE_SQL_PASSWORD")
    driver = os.getenv("AZURE_SQL_DRIVER", "ODBC Driver 18 for SQL Server")
    auth = os.getenv("AZURE_SQL_AUTH", "SqlPassword")
    if not server or not database:
        raise RuntimeError("Missing required env vars: AZURE_SQL_SERVER, AZURE_SQL_DATABASE")
    # URL encode driver spaces
    driver_enc = driver.replace(" ", "+")

    base = f"mssql+pyodbc://@{server}:1433/{database}?driver={driver_enc}&Encrypt=yes&TrustServerCertificate=yes"

    # Azure AD SSO modes (no username/password in URL)
    if auth in ("ActiveDirectoryIntegrated", "ActiveDirectoryInteractive"):
        return base + f"&Authentication={auth}"

    # Default: SQL password auth requires username/password
    if not username or not password:
        raise RuntimeError(
            "For SqlPassword auth, set AZURE_SQL_USERNAME and AZURE_SQL_PASSWORD; or set AZURE_SQL_AUTH to ActiveDirectoryIntegrated/ActiveDirectoryInteractive."
        )
    return (
        f"mssql+pyodbc://{username}:{password}@{server}:1433/{database}?driver={driver_enc}&Encrypt=yes&TrustServerCertificate=yes"
    )


def get_engine():
    if create_engine is None:  # pragma: no cover
        raise RuntimeError("SQLAlchemy is not installed")
    conn_str = _build_connection_string()
    # Proactive check: ensure the requested ODBC driver is installed
    if pyodbc is not None:
        try:
            # Extract driver from query string
            # ...driver=ODBC+Driver+18+for+SQL+Server...
            m = re.search(r"driver=([^&]+)", conn_str, flags=re.IGNORECASE)
            if m:
                desired = m.group(1).replace("+", " ")
                installed = set(pyodbc.drivers())
                if desired not in installed:
                    raise RuntimeError(
                        f"ODBC driver '{desired}' not found. Installed: {sorted(installed)}. Install 'ODBC Driver 18 for SQL Server' and retry."
                    )
        except Exception as e:
            # If the check itself fails, continue; connection will error with details
            pass
    engine = create_engine(conn_str, pool_pre_ping=True)
    return engine


def execute_readonly(sql: str, params: Dict[str, Any] | None = None) -> QueryResult:
    if not is_select_only(sql):
        raise ValueError("Only a single SELECT statement is allowed.")
    engine = get_engine()
    with engine.connect() as conn:
        res = conn.execute(text(sql), params or {})
        rows = [list(r) for r in res.fetchall()]
        cols = list(res.keys())
    return QueryResult(columns=cols, rows=rows, rowcount=len(rows))
