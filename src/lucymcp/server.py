from __future__ import annotations

import asyncio
from mcp.server.fastmcp import FastMCP  # type: ignore
import sys
from .tools.nl2sql import nl_to_sql
from .tools.sql_exec import execute_readonly

mcp = FastMCP("lucy-nl2sql")

@mcp.tool()
def nl_to_sql_tool(question: str, schema_hint: str | None = None) -> str:
    """Translate natural-language question into SQL.

    Args:
      question: The user question.
      schema_hint: Optional schema description (tables/columns).
    Returns:
      SQL string.
    """
    return nl_to_sql(question=question, schema_hint=schema_hint)


@mcp.tool()
def sql_select(sql: str) -> dict:
    """Execute a single read-only SELECT against Azure SQL.

    Args:
      sql: A single SELECT statement. DDL/DML will be rejected.
    Returns:
      JSON with columns, rows, and rowcount.
    """
    res = execute_readonly(sql)
    return {"columns": res.columns, "rows": res.rows, "rowcount": res.rowcount}

if __name__ == "__main__":
    # Run over stdio for MCP clients
  print("[lucy-nl2sql] MCP server starting on stdio. Waiting for client...", file=sys.stderr, flush=True)
  mcp.run()
