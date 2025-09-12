"""NL→SQL tool.

- If OPENAI_API_KEY/ANTHROPIC_API_KEY is set, attempts LLM-backed generation.
- Otherwise uses a tiny rule/template-based fallback for demos.
"""
from __future__ import annotations

import os
from typing import Optional, List
import re

try:
    import sqlglot
except Exception:  # optional
    sqlglot = None

LLM_PROVIDER = None
try:
    import openai  # type: ignore
    # Prefer Azure OpenAI if Azure env is present
    if os.getenv("AZURE_OPENAI_ENDPOINT") and os.getenv("AZURE_OPENAI_API_KEY"):
        LLM_PROVIDER = "azure-openai"
    elif os.getenv("OPENAI_API_KEY"):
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
    # LLM usage is opt-in via NL2SQL_LLM or NL2SQL_USE_LLM env vars
    use_llm = os.getenv("NL2SQL_LLM") == "1" or os.getenv("NL2SQL_USE_LLM") == "1"
    # If an LLM is configured and enabled, attempt a simple prompt.
    if use_llm and LLM_PROVIDER == "azure-openai":
        try:
            endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")  # e.g., https://my-resource.openai.azure.com
            api_key = os.getenv("AZURE_OPENAI_API_KEY")
            api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-08-01-preview")
            deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT", os.getenv("OPENAI_MODEL", "gpt-4o-mini"))
            if endpoint and api_key:
                client = openai.OpenAI(
                    base_url=f"{endpoint}/openai/deployments/{deployment}",
                    api_key=api_key,
                    default_query={"api-version": api_version},
                    default_headers={"api-key": api_key},
                )
                sys_prompt = (
                    "You translate natural language to SQL only. Return SQL only without prose."
                )
                user_prompt = f"Schema (may be partial):\n{schema_hint}\n\nQuestion: {question}\nSQL:"
                resp = client.responses.create(
                    model=deployment,
                    input=[
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                )
                sql = resp.output_text.strip()
                return _to_tsql(sql)
        except Exception:
            pass
    if use_llm and LLM_PROVIDER == "openai":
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

    if use_llm and LLM_PROVIDER == "anthropic":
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

    # Fallback: lightweight heuristics using schema hints
    q = (question or "").lower()

    def _tables_from_hint(hint: Optional[str]) -> List[str]:
        out: List[str] = []
        if not hint:
            return out
        for line in hint.splitlines():
            line = line.strip()
            if not line or "(" not in line:
                continue
            t = line.split("(", 1)[0].strip()
            # Expect Schema.Table; keep as-is
            out.append(t)
        return out

    def _pick_table(candidates: List[str], keyword: str) -> Optional[str]:
        # Prefer tables from preferred schemas and match keyword against TABLE NAME only
        pref_env = os.getenv("NL2SQL_PREFERRED_SCHEMAS", "")
        preferred = [s.strip().lower() for s in pref_env.split(",") if s.strip()]
        def split_schema(t: str):
            if "." in t:
                return t.split(".", 1)[0].lower(), t.split(".", 1)[1].lower()
            return "", t.lower()
        def matches(name: str, key: str) -> bool:
            name_l = name.lower()
            key_l = key.lower()
            if key_l in name_l:
                return True
            # basic plural/singular handling
            if key_l.endswith("s") and key_l[:-1] in name_l:
                return True
            if (key_l + "s") in name_l:
                return True
            return False
        if not candidates:
            return None
        if preferred:
            scoped = [t for t in candidates if split_schema(t)[0] in preferred]
            for t in scoped:
                _, name = split_schema(t)
                if matches(name, keyword):
                    return t
            if scoped:
                return scoped[0]
        for t in candidates:
            _, name = split_schema(t)
            if matches(name, keyword):
                return t
        return candidates[0]

    tables = _tables_from_hint(schema_hint)

    # Color/colour counts
    if (("how many" in q or "count" in q) and ("color" in q or "colour" in q)):
        # If question mentions threads, prefer thread schema join
        if ("thread" in q or "threads" in q):
            t_thread = _pick_table(tables, "thread") or "threadwork.thread"
            t_color = _pick_table(tables, "color") or "threadwork.color"
            return (
                f"SELECT c.name AS color, COUNT(*) AS thread_count "
                f"FROM {t_thread} t JOIN {t_color} c ON t.color_id = c.color_id "
                f"GROUP BY c.name ORDER BY thread_count DESC;"
            )
        # Otherwise, fallback to product color grouping
        t = _pick_table(tables, "product") or "SalesLT.Product"
        return f"SELECT Color, COUNT(*) AS item_count FROM {t} WHERE Color IS NOT NULL GROUP BY Color ORDER BY item_count DESC;"

    # How many customers ... -> COUNT(*) from Customer-like table
    if ("how many" in q or "count" in q) and ("customer" in q or "customers" in q):
        t = _pick_table(tables, "customer") or "SalesLT.Customer"
        return f"SELECT COUNT(*) AS customer_count FROM {t};"

    # Orders count
    if "count" in q and "orders" in q:
        t = _pick_table(tables, "order") or "SalesLT.SalesOrderDetail"
        return f"SELECT COUNT(*) AS order_count FROM {t};"

    # List products
    if ("list" in q or "show" in q) and "product" in q:
        t = _pick_table(tables, "product") or "SalesLT.Product"
        return f"SELECT TOP (100) * FROM {t};"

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
