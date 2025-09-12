from __future__ import annotations

import argparse
import os
import json
import sys
import datetime as _dt
import decimal as _dec

from .tools.nl2sql import nl_to_sql
from .tools.sql_exec import execute_readonly
from .tools.schema import build_schema_hint


def _jsonable(v):
    if isinstance(v, (_dt.datetime, _dt.date, _dt.time)):
        return v.isoformat()
    if isinstance(v, _dec.Decimal):
        return str(v)
    if isinstance(v, (bytes, bytearray)):
        return v.decode(errors="replace")
    return v


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m lucymcp.query",
        description="Translate a natural-language question to SQL and execute it (read-only).",
    )
    p.add_argument("question", nargs="?", help="User question, e.g. 'How many customers?'")
    p.add_argument("--schema", help="Schema hint string. If omitted, use --auto-schema to introspect.")
    p.add_argument("--auto-schema", action="store_true", help="Auto-build schema hint from INFORMATION_SCHEMA.")
    p.add_argument("--schemas", help="Comma-separated list of schemas to include when auto-building schema hint (e.g., 'threadwork,SalesLT').")
    p.add_argument("--max-tables", type=int, default=12, help="Max tables to include in auto schema.")
    p.add_argument("--max-columns", type=int, default=8, help="Max columns per table in auto schema.")
    p.add_argument("--json", dest="as_json", action="store_true", help="Emit JSON with sql, columns, rows, rowcount.")
    p.add_argument("--llm", action="store_true", help="Use LLM for translation (may incur provider costs).")
    p.add_argument("--preview", type=int, default=5, help="Max rows to print in text mode preview.")
    args = p.parse_args(argv)

    question = args.question or "How many customers are in this database?"

    schema_hint = args.schema
    if not schema_hint and args.auto_schema:
        try:
            include = [s.strip() for s in (args.schemas or "").split(",") if s.strip()] or None
            schema_hint = build_schema_hint(max_tables=args.max_tables, max_columns=args.max_columns, include_schemas=include)
        except Exception as e:
            print(f"[warn] Failed to build schema hint: {e}", file=sys.stderr)
            schema_hint = None

    try:
        if args.llm:
            # Opt-in: enable LLM translator explicitly
            os.environ["NL2SQL_USE_LLM"] = "1"
            print("[info] LLM translation enabled (may incur provider costs).", file=sys.stderr)
        sql = nl_to_sql(question, schema_hint)
        res = execute_readonly(sql)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    if args.as_json:
        out = {
            "question": question,
            "sql": sql,
            "columns": res.columns,
            "rows": [[_jsonable(v) for v in row] for row in res.rows],
            "rowcount": res.rowcount,
        }
        print(json.dumps(out, indent=2))
    else:
        print(f"Question: {question}")
        if schema_hint:
            print("Schema hint:")
            print(schema_hint)
        print(f"SQL: {sql}")
        print("columns=", res.columns)
        print("rowcount=", res.rowcount)
        print("preview=", res.rows[: args.preview])

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
