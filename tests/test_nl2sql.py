from lucymcp.tools.nl2sql import nl_to_sql

def test_basic():
    assert "SELECT" in nl_to_sql("count orders"), "Should return a SQL statement"
