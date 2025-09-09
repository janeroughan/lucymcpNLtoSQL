"""NL→SQL tool.

- If OPENAI_API_KEY/ANTHROPIC_API_KEY is set, attempts LLM-backed generation.
- Otherwise uses a tiny rule/template-based fallback for demos.
"""
from __future__ import annotations

import os
from typing import Optional
import re

try:
    import sqlglot
except Exception:  # optional
    sqlglot = None

LLM_PROVIDER = None
try:
    import openai  # type: ignore
    if os.getenv("OPENAI_API_KEY"):
        LLM_PROVIDER = "openai"
except Exception:
    pass

try:
    import anthropic  # type: ignore
    if not LLM_PROVIDER and os.getenv("ANTHROPIC_API_KEY"):
        LLM_PROVIDER = "anthropic"
except Exception:
    pass


def nl_to_sql(question: str, schema_hint: Optional[str] = None) -> str:
    """Convert a natural-language question into SQL.

    Args:
        question: The user question, e.g. "top 10 customers by revenue".
        schema_hint: Optional text describing tables/columns.

    Returns:
        A SQL string.
    """
    # If an LLM is configured, attempt a simple prompt.
    if LLM_PROVIDER == "openai":
        try:
            client = openai.OpenAI()
            sys_prompt = (
                "You translate natural language to SQL only. Return SQL only without prose."
            )
            user_prompt = f"Schema (may be partial):\n{schema_hint}\n\nQuestion: {question}\nSQL:"
            resp = client.responses.create(
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                input=[
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            sql = resp.output_text.strip()
            return _to_tsql(sql)
        except Exception:
            pass

    if LLM_PROVIDER == "anthropic":
        try:
            client = anthropic.Anthropic()
            sys_prompt = (
                "You translate natural language to SQL only. Return SQL only without prose."
            )
            user_prompt = f"Schema (may be partial):\n{schema_hint}\n\nQuestion: {question}\nSQL:"
            msg = client.messages.create(
                model=os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest"),
                max_tokens=512,
                system=sys_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            )
            sql = (msg.content[0].text if msg.content else "").strip()
            return _to_tsql(sql)
        except Exception:
            pass

    # Fallback: toy mapping for demos without LLMs
    q = question.lower()
    if "top" in q and "customer" in q and "revenue" in q:
        return "SELECT TOP (10) customer_id, SUM(amount) AS revenue FROM orders GROUP BY customer_id ORDER BY revenue DESC;"
    if "count" in q and "orders" in q:
        return "SELECT COUNT(*) FROM orders;"
    if "list" in q and "products" in q:
        return "SELECT TOP (100) product_id, name, price FROM products;"
    # Generic safe default
    return "SELECT 1;"


def _to_tsql(sql: str) -> str:
    """Attempt to convert generic SQL to T-SQL for Azure SQL.

    Uses sqlglot if available; otherwise a minimal LIMIT->TOP rewrite for simple cases.
    """
    s = (sql or "").strip()
    if not s:
        return s
    # Try sqlglot first
    if sqlglot is not None:
        try:
            out = sqlglot.transpile(s, write="tsql")
            if out:
                return out[0]
        except Exception:
            pass
    # Fallback: naive LIMIT N -> TOP (N)
    m = re.search(r"\bLIMIT\s+(\d+)\s*;?$", s, flags=re.IGNORECASE)
    if m:
        n = m.group(1)
        s_no_limit = re.sub(r"\bLIMIT\s+\d+\s*;?$", "", s, flags=re.IGNORECASE).strip()
        s_no_limit = s_no_limit.rstrip(";")
        # inject TOP after SELECT
        s_top = re.sub(r"^\s*SELECT\b", f"SELECT TOP ({n})", s_no_limit, flags=re.IGNORECASE)
        return s_top + ";"
    return s
