# Run the MCP server over stdio (for compatible clients)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
python -m lucymcp.server
