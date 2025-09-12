from __future__ import annotations

import os
import sys
import pyodbc  # type: ignore

# Load .env for local dev credentials
try:
    from dotenv import load_dotenv  # type: ignore
    load_dotenv(override=True)
except Exception:
    pass


def _connect():
    server = os.getenv("AZURE_SQL_SERVER")
    database = os.getenv("AZURE_SQL_DATABASE")
    user = os.getenv("AZURE_SQL_USERNAME")
    pwd = os.getenv("AZURE_SQL_PASSWORD")
    driver = os.getenv("AZURE_SQL_DRIVER", "ODBC Driver 18 for SQL Server")
    if not all([server, database, user, pwd]):
        raise RuntimeError("Missing AZURE_SQL_* env vars for SqlPassword auth")
    raw = (
        f"Driver={{{driver}}};Server=tcp:{server},1433;Database={database};Encrypt=yes;TrustServerCertificate=yes;Uid={user};Pwd={pwd}"
    )
    return pyodbc.connect(raw, autocommit=True)


def _upsert_get_id(cur, table: str, id_col: str, match_cols: list[str], values: list):
    where = " AND ".join([f"{c}=?" for c in match_cols])
    cols_insert = ", ".join(match_cols)
    placeholders = ", ".join(["?"] * len(match_cols))
    sql = f"""
    DECLARE @existing INT = (SELECT {id_col} FROM {table} WHERE {where});
    IF @existing IS NOT NULL BEGIN
      SELECT @existing AS id;
    END ELSE BEGIN
      INSERT INTO {table}({cols_insert}) OUTPUT inserted.{id_col} AS id VALUES ({placeholders});
    END
    """
    # We pass the match values twice (for SELECT and for INSERT)
    params = values + values
    cur.execute(sql, params)
    row = cur.fetchone()
    return int(row[0]) if row and row[0] is not None else None


def main():
    conn = _connect()
    cur = conn.cursor()

    # Seed dimension tables
    brand_id = _upsert_get_id(cur, "threadwork.brand", "brand_id", ["name"], ["Acme"])
    line_id = _upsert_get_id(cur, "threadwork.line", "line_id", ["name"], ["Classic"])
    material_id = _upsert_get_id(cur, "threadwork.material", "material_id", ["description"], ["Cotton"])
    length_id = _upsert_get_id(cur, "threadwork.length", "length_id", ["meters"], [100])
    weight_id = _upsert_get_id(cur, "threadwork.weight", "weight_id", ["value"], [30])
    needle_range_id = _upsert_get_id(cur, "threadwork.needle_range", "needle_range_id", ["range"], ["US 1-3"])
    source_id = _upsert_get_id(cur, "threadwork.source", "source_id", ["type", "reference"], ["seed", "demo"])

    colors = [
        ("BLACK", "Black"),
        ("RED", "Red"),
        ("BLUE", "Blue"),
        ("YELLOW", "Yellow"),
        ("SILVER", "Silver"),
    ]
    color_ids = {}
    for code, name in colors:
        # Prefer matching by name; code is also stored
        # Upsert code/name; column_ref left NULL
        # If table requires column_ref, adjust here
        color_id = _upsert_get_id(
            cur,
            "threadwork.color",
            "color_id",
            ["name", "code"],
            [name, code],
        )
        color_ids[name] = color_id

    # Insert threads: create a few rows per color
    def insert_thread(color_name: str):
        cur.execute(
            "INSERT INTO threadwork.thread(brand_id, line_id, color_id, length_id, material_id, weight_id, needle_range_id, source_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            brand_id,
            line_id,
            color_ids[color_name],
            length_id,
            material_id,
            weight_id,
            needle_range_id,
            source_id,
        )

    for name in ["Black", "Red", "Blue", "Yellow", "Black", "Red", "Black", "Silver"]:
        insert_thread(name)

    print("Seed complete.")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"Seed failed: {e}")
        sys.exit(1)
