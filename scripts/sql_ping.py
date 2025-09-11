from __future__ import annotations

import json
import os
from lucymcp.tools.sql_exec import execute_readonly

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
        res = execute_readonly("SELECT SYSDATETIMEOFFSET() AS server_time;")
        print(json.dumps({"columns": res.columns, "rows": res.rows, "rowcount": res.rowcount}, indent=2))
    except Exception as e:
        print("Connection test failed:", str(e))
