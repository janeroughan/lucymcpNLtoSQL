from __future__ import annotations

import json
import os
from lucymcp.tools.sql_exec import execute_readonly
import datetime as _dt
import decimal as _dec
try:
    import pyodbc
except Exception:
    pyodbc = None

if __name__ == "__main__":
    # Simple connection test: asks server time
    try:
        summary = {
            "server": os.getenv("AZURE_SQL_SERVER"),
            "database": os.getenv("AZURE_SQL_DATABASE"),
            "auth": os.getenv("AZURE_SQL_AUTH"),
            "username": os.getenv("AZURE_SQL_USERNAME"),
            "tenant": os.getenv("AZURE_SQL_TENANT_ID"),
        }
        print(json.dumps({"env": summary}, indent=2))
        if pyodbc is not None:
            print(json.dumps({"odbc_version": getattr(pyodbc, '__version__', None), "odbc_drivers": pyodbc.drivers()}, indent=2))
        # If using AzureIdentity, try a direct pyodbc connect with token
        if (
            os.getenv("AZURE_SQL_AUTH") in ("AzureIdentity", "ActiveDirectoryAccessToken")
            and pyodbc is not None
            and os.getenv("SQL_PING_DIRECT") == "1"  # opt-in to direct ODBC diagnostic
        ):
            from azure.identity import InteractiveBrowserCredential, DeviceCodeCredential
            tenant = os.getenv("AZURE_SQL_TENANT_ID")
            login_hint = os.getenv("AZURE_SQL_USERNAME")
            server = os.getenv("AZURE_SQL_SERVER")
            database = os.getenv("AZURE_SQL_DATABASE")
            driver = os.getenv("AZURE_SQL_DRIVER", "ODBC Driver 18 for SQL Server")
            cred = None
            token = None
            try:
                cred = InteractiveBrowserCredential(tenant_id=tenant, login_hint=login_hint)
                token = cred.get_token("https://database.windows.net//.default").token
            except Exception:
                cred = DeviceCodeCredential(tenant_id=tenant, client_id="04b07795-8ddb-461a-bbee-02f9e1bf7b46")
                token = cred.get_token("https://database.windows.net//.default").token
            # Build four variants for diagnostics
            token_le = token.encode("utf-16-le")
            token_utf8 = token.encode("utf-8")
            variants = [
                ("utf16le+NUL", {1256: token_le + b"\x00\x00"}),
                ("utf16le", {1256: token_le}),
                ("utf8", {1256: token_utf8}),
                ("utf8+NUL", {1256: token_utf8 + b"\x00"}),
            ]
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
            print(json.dumps({"odbc_connect": raw}, indent=2))
            for label, attrs in variants:
                try:
                    conn = pyodbc.connect(raw, attrs_before=attrs, timeout=30)
                    with conn.cursor() as cur:
                        cur.execute("SELECT SYSDATETIMEOFFSET();")
                        row = cur.fetchone()
                        print(json.dumps({f"direct_pyodbc_{label}": str(row[0])}, indent=2))
                    conn.close()
                    break
                except Exception as e:
                    print(f"Direct pyodbc test failed ({label}):", repr(e))
        res = execute_readonly("SELECT SYSDATETIMEOFFSET() AS server_time;")
        def _jsonable(v):
            if isinstance(v, (_dt.datetime, _dt.date, _dt.time)):
                return v.isoformat()
            if isinstance(v, _dec.Decimal):
                return str(v)
            if isinstance(v, (bytes, bytearray)):
                return v.decode(errors="replace")
            return v
        rows_json = [[_jsonable(v) for v in row] for row in res.rows]
        print(json.dumps({"columns": res.columns, "rows": rows_json, "rowcount": res.rowcount}, indent=2))
    except Exception as e:
        print("Connection test failed:", str(e))
