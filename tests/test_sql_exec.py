from lucymcp.tools.sql_exec import is_select_only


def test_is_select_only_accepts_simple_select():
    assert is_select_only("SELECT 1")


def test_is_select_only_rejects_insert():
    assert not is_select_only("INSERT INTO t VALUES (1)")


def test_is_select_only_rejects_multiple_statements():
    assert not is_select_only("SELECT 1; SELECT 2")


def test_is_select_only_allows_cte():
    sql = """
    WITH x AS (
      SELECT 1 AS a
    )
    SELECT * FROM x
    """
    assert is_select_only(sql)
