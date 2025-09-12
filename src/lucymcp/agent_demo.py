from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

from .tools.nl2sql import nl_to_sql
from .tools.sql_exec import execute_readonly
from .tools.schema import build_schema_hint

try:
    from crewai import Agent, Task, Process, Crew  # type: ignore
except Exception as e:
    Agent = None  # type: ignore


def main():
    question = os.getenv("NL2SQL_QUESTION", "How many customers are in this database?")
    schema_hint_env = os.getenv("NL2SQL_SCHEMA")
    schema_hint = schema_hint_env or build_schema_hint()

    if Agent is None:
        # Fallback: run the tool directly
        sql = nl_to_sql(question, schema_hint)
        print("Question:", question)
        print("Schema hint:\n" + schema_hint)
        print("SQL:", sql)
        try:
            res = execute_readonly(sql)
            print("columns=", res.columns)
            print("rowcount=", res.rowcount)
            print("preview=", res.rows[:5])
        except Exception as e:
            print("Execution failed:", str(e))
        return

    # Two-agent flow: translator -> executor
    translator = Agent(
        role="NL2SQL Translator",
        goal="Translate natural language to a single, safe SELECT given schema hints.",
        backstory=(
            "You only produce a single SQL SELECT. Prefer simple queries using provided columns."
        ),
        verbose=True,
        allow_delegation=False,
    )

    executor = Agent(
        role="Read-only SQL Executor",
        goal="Execute only safe SELECT statements against the database and return compact results.",
        backstory=(
            "You have minimum privileges. Reject any non-SELECT. Return a small preview of rows."
        ),
        verbose=True,
        allow_delegation=False,
    )

    def to_sql(q: str, s: Optional[str] = None) -> str:
        return nl_to_sql(q, s)

    def run_select(sql: str) -> str:
        res = execute_readonly(sql)
        # Print a compact preview (up to 5 rows)
        preview_rows = res.rows[:5]
        return f"columns={res.columns}\nrowcount={res.rowcount}\npreview={preview_rows}"

    t1 = Task(
        description=f"Question: {question}\nSchema: {schema_hint}",
        expected_output="A single SQL SELECT statement only.",
        agent=translator,
        tools=[to_sql],
    )

    t2 = Task(
        description="Execute the produced SQL from the previous step and return a compact preview.",
        expected_output="Columns, rowcount, and up to 5 preview rows.",
        agent=executor,
        tools=[run_select],
    )

    crew = Crew(agents=[translator, executor], tasks=[t1, t2], process=Process.sequential)
    result = crew.kickoff()
    print(result)


if __name__ == "__main__":
    main()
