from __future__ import annotations

import json
from lucymcp.tools.sql_exec import execute_readonly

if __name__ == "__main__":
    # Simple connection test: asks server time
    try:
        res = execute_readonly("SELECT SYSDATETIMEOFFSET() AS server_time;")
        print(json.dumps({"columns": res.columns, "rows": res.rows, "rowcount": res.rowcount}, indent=2))
    except Exception as e:
        print("Connection test failed:", str(e))
