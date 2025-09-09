# lucymcpNLtoSQL

Multi-root workspace friendly project providing:
- An MCP server exposing a simple NL→SQL tool.
- A read-only SQL execution tool for Azure SQL (SELECT-only, validated).
- A two-agent CrewAI demo: Translator (NL→SQL) -> Executor (read-only SELECT).

## Setup

1) Create Conda env and install deps
```powershell
conda create -n lucymcp python=3.12 -y
conda activate lucymcp
conda env update -f environment.yml --prune
# optional editable install for src-layout
pip install -e .
```

2) (Optional) Set LLM provider keys for better NL→SQL
- OpenAI: set `OPENAI_API_KEY`
- Anthropic: set `ANTHROPIC_API_KEY`

3) Azure SQL (read-only) setup
- Install ODBC Driver 18 (Windows):
	- Download from Microsoft: https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server
	- Choose "Microsoft ODBC Driver 18 for SQL Server" (x64), run the installer (msodbcsql18)
	- After install, open a fresh terminal and verify the driver is visible:
		```powershell
		conda activate lucymcp
		python -c "import pyodbc; print(pyodbc.drivers())"
		```
		You should see 'ODBC Driver 18 for SQL Server' in the list.
- Set environment variables (recommended: use a local .env):
	- `AZURE_SQL_SERVER`   (e.g. `yourserver.database.windows.net`)
	- `AZURE_SQL_DATABASE` (e.g. `yourdb`)
	- For SQL password auth (default): `AZURE_SQL_USERNAME`, `AZURE_SQL_PASSWORD`
	- For Azure AD SSO: set `AZURE_SQL_AUTH` to `ActiveDirectoryIntegrated` (uses your Windows login) or `ActiveDirectoryInteractive` (prompts)
	- Optional: `AZURE_SQL_DRIVER` (default: `ODBC Driver 18 for SQL Server`)
- Ensure the DB user has SELECT-only rights, ideally limited to required views.

Local .env (not committed):
```powershell
Copy-Item .env.example .env
# then edit .env with your secrets
```
The code auto-loads `.env` via python-dotenv.

4) VS Code
- Open multi-root: `C:\Users\Jane\dev\DevProjects.code-workspace`
- Select interpreter `Conda (lucymcp)` for this folder
- Debug: "Debug MCP server (stdio)" or "Run CrewAI demo"

5) Run via CLI
```powershell
# Stdio mode (for MCP-compatible clients)
python -m lucymcp.server

# CrewAI demo agent
python -m lucymcp.agent_demo

# Quick connection test
python .\scripts\sql_ping.py
```

## Notes
- The NL→SQL tool is safe and deterministic by default (template-based). If an LLM key is available, it will use it.
- Edit `src/lucymcp/tools/nl2sql.py` to add schema-awareness or tune prompts.
- Read-only execution lives in `src/lucymcp/tools/sql_exec.py` and is accessible as an MCP tool `sql_select`.
- This project is intended as a starter; extend the tool list and agent behavior as needed.

## Tests
```powershell
pytest -q
```

## Architecture opinion
- Your plan to use two agents makes sense:
	1) Translator agent: convert user’s NL request to a single SELECT using known views/columns.
	2) Executor agent: run only validated SELECT against Azure SQL with minimal privileges.
- MCP server: a good fit to expose both tools (`nl_to_sql_tool`, `sql_select`) to clients like Lucinda.
- Avoid API wrappers unless needed; direct read-only SQL with strict validation is simpler and safer when views are already curated.

Security considerations:
- Enforce SELECT-only (see validation); reject multi-statement and DDL/DML.
- Use a dedicated SQL login with SELECT on a small set of views.
- Log queries and limit result sizes at the client/UI layer.
