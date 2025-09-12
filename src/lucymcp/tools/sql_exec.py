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
from urllib.parse import quote_plus
from dataclasses import dataclass

try:
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import Engine
except Exception as e:  # pragma: no cover
    create_engine = None  # type: ignore
    Engine = None  # type: ignore

# Optional: Azure Identity for AccessToken auth
try:  # pragma: no cover
    from azure.identity import InteractiveBrowserCredential, DeviceCodeCredential
except Exception:
    InteractiveBrowserCredential = None  # type: ignore
    DeviceCodeCredential = None  # type: ignore

# Load .env if present (local dev)
try:  # pragma: no cover
    from dotenv import load_dotenv
    load_dotenv(override=True)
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
    tenant = os.getenv("AZURE_SQL_TENANT_ID")  # optional: GUID or domain
    # Safeguard: if explicit SQL creds are present, force SqlPassword
    if username and password:
        auth = "SqlPassword"
    if not server or not database:
        raise RuntimeError("Missing required env vars: AZURE_SQL_SERVER, AZURE_SQL_DATABASE")
    # URL encode driver spaces
    driver_enc = driver.replace(" ", "+")

    base = f"mssql+pyodbc://@{server}:1433/{database}?driver={driver_enc}&Encrypt=yes&TrustServerCertificate=yes"

    # Azure AD SSO modes (no username/password in URL)
    # ODBC Driver 18 doesn't support 'ActiveDirectoryDefault'. Treat it as Interactive.
    if auth == "ActiveDirectoryDefault":
        auth = "ActiveDirectoryInteractive"
    if auth in ("ActiveDirectoryIntegrated", "ActiveDirectoryInteractive"):
        # Build an explicit ODBC connection string to avoid implicit Integrated Security
        # Example raw: Driver={ODBC Driver 18 for SQL Server};Server=tcp:<server>,1433;Database=<db>;Encrypt=yes;TrustServerCertificate=yes;Authentication=ActiveDirectoryIntegrated;Trusted_Connection=no
        uid_part = ("User Id=" + username + ";") if username else ""
        tenant_part = ("Authority Id=" + tenant + ";") if tenant else ""
        raw = (
            "Driver={" + driver + "};"
            "Server=tcp:" + server + ",1433;"
            "Database=" + database + ";"
            "Encrypt=yes;"
            "TrustServerCertificate=yes;"
            "ApplicationIntent=ReadOnly;"
            "Authentication=" + auth + ";"
            + uid_part + tenant_part +
            "Trusted_Connection=no"
        )
        return "mssql+pyodbc:///?odbc_connect=" + quote_plus(raw)

    # Token-based path handled separately in get_engine (we still return base URL here)
    if auth in ("ActiveDirectoryAccessToken", "AzureIdentity"):
        return base

    # Default: SQL password auth requires username/password
    if not username or not password:
        raise RuntimeError(
            "For SqlPassword auth, set AZURE_SQL_USERNAME and AZURE_SQL_PASSWORD; or set AZURE_SQL_AUTH to ActiveDirectoryIntegrated/ActiveDirectoryInteractive."
        )
    username_enc = quote_plus(username)
    password_enc = quote_plus(password)
    return (
        f"mssql+pyodbc://{username_enc}:{password_enc}@{server}:1433/{database}?driver={driver_enc}&Encrypt=yes&TrustServerCertificate=yes&ApplicationIntent=ReadOnly"
    )


def get_engine():
    if create_engine is None:  # pragma: no cover
        raise RuntimeError("SQLAlchemy is not installed")
    # Peek at auth mode
    auth_mode = os.getenv("AZURE_SQL_AUTH", "SqlPassword")
    # Safeguard: if explicit SQL creds are present, force SqlPassword
    if os.getenv("AZURE_SQL_USERNAME") and os.getenv("AZURE_SQL_PASSWORD"):
        auth_mode = "SqlPassword"
    if auth_mode == "ActiveDirectoryDefault":
        auth_mode = "ActiveDirectoryInteractive"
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
    # AccessToken via Azure Identity
    if auth_mode in ("ActiveDirectoryAccessToken", "AzureIdentity"):
        if InteractiveBrowserCredential is None or DeviceCodeCredential is None:
            raise RuntimeError("azure-identity is required for AzureIdentity/AccessToken auth. Install with: pip install azure-identity")
        tenant = os.getenv("AZURE_SQL_TENANT_ID")
        login_hint = os.getenv("AZURE_SQL_USERNAME")
        server = os.getenv("AZURE_SQL_SERVER")
        database = os.getenv("AZURE_SQL_DATABASE")
        driver = os.getenv("AZURE_SQL_DRIVER", "ODBC Driver 18 for SQL Server")
        if not server or not database:
            raise RuntimeError("Missing required env vars: AZURE_SQL_SERVER, AZURE_SQL_DATABASE")
        # Prefer InteractiveBrowser; fall back to Device Code
        try:
            cred = InteractiveBrowserCredential(tenant_id=tenant, login_hint=login_hint)
            token = cred.get_token("https://database.windows.net//.default").token
        except Exception:
            cred = DeviceCodeCredential(tenant_id=tenant, client_id="04b07795-8ddb-461a-bbee-02f9e1bf7b46")  # Azure CLI client id
            token = cred.get_token("https://database.windows.net//.default").token
        # 1256 = SQL_COPT_SS_ACCESS_TOKEN; expects UTF-16-LE encoded token with null terminator
        token_bytes = token.encode("utf-16-le") + b"\x00\x00"
        attrs_before = {1256: token_bytes}
        # Build minimal ODBC string: no Authentication/User/Password/Integrated Security
        uid_part = ("User Id=" + login_hint + ";") if login_hint else ""
        raw = (
            "Driver={" + driver + "};"
            "Server=tcp:" + server + ",1433;"
            "Database=" + database + ";"
            "Encrypt=yes;"
            "TrustServerCertificate=yes;"
            "ApplicationIntent=ReadOnly;"
            + uid_part +
            ""
        )
        connect_url = "mssql+pyodbc:///?odbc_connect=" + quote_plus(raw)
        return create_engine(connect_url, pool_pre_ping=True, connect_args={"attrs_before": attrs_before})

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
