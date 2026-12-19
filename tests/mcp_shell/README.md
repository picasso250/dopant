# Qi MCP shell laboratory (Windows only)

This is an actually callable MCP shell tool written in Qi and isolated from the
existing Go production service. DO NOT publish this endpoint on a LAN, a tunnel
or a reverse proxy. It lacks OAuth, TLS, sessions, strong resource quotas and
process-tree control.

## Test

Run after Qi bootstrap:

```powershell
python build.py
python tests/mcp_shell/run.py
python tests/mcp_shell/run.py --go-project "$HOME\projects\tool-mcp"
```

The optional Go case invokes a real `go test ./...` using MCP `tools/call`,
waits for completion through `job_status` and verifies exit code 0.
On Windows it runs PowerShell 7; on Linux the native run is skipped (both PE
and ELF can be cross-compiled).

## Run private server

```powershell
.\build\dopant.exe build -o build\qi-mcp-shell.exe examples\mcp_shell_server.dp
$secret = [guid]::NewGuid().ToString("N")
$dir = Join-Path $env:TEMP ("qi-mcp-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory $dir | Out-Null
.\build\qi-mcp-shell.exe 0 100 $secret $dir (Get-Command pwsh.exe).Source
```

Usage: `mcp_shell_server <port> <response_count> <secret> <job_dir> <pwsh_path>`.
The secret must be at least 24 characters; job directory must exist and not
contain a single quote. Response count is 1..200, for deliberately finite
local test runs. Server listens on 127.0.0.1 and prints
`QI_MCP_SHELL_LISTEN <port>`. Access to POST /mcp requires the secret in an
`X-Qi-Token` header. A browser Origin header or non-loopback Host is rejected.
GET /health is unauthenticated and carries no private data.

MCP protocol versions 2025-11-25 and 2026-07-28 are accepted for this narrow
JSON-RPC subset: initialize, server/discover, tools/list, tools/call.

## Tools

- `shell` starts a PowerShell command without blocking the HTTP loop. Args:
  `{"command":"Write-Output hello", "timeout_ms":15000}`.
  Timeouts are 100..60000 ms. It returns a job_id immediately.
- `job_status` accepts `{"job_id":"qi-1"}` and returns process status,
  exit code, timeout flag, output text previews and Base64 raw output.

A background tick polls and reaps children, and terminates timed-out jobs
even without explicit job_status requests. There are at most 8 live tasks and
32 total tasks per server instance.

The capture implementation writes the raw command into a separate PowerShell
script, then runs a wrapper that redirects stdout and stderr into **separate
files** in job_dir. This avoids putting raw commands through Windows argv
quoting. Result text is an ASCII-only 8192-byte tail preview (non-ASCII
bytes mapped to ?). Full original bytes are also returned as Base64; this
currently reads whole files into memory, so **unbounded output is unsafe**.

Important limitations:

- PowerShell 7 only, no shell/cwd/env selection and no Bash compatibility.
- Timeout kills the direct PowerShell process, NOT its descendant processes.
- Redirection follows PowerShell stream semantics, not necessarily byte-for-
  byte native process pipes for every command.
- No stdout/stderr streaming, output filesize limit, job persistence,
  OAuth/token storage security, audit trail or production-grade cancellation.
- The secret is passed through the process command line, which other local
  processes may be able to inspect.
- HTTP only supports the limited one-request-per-connection subset already
  implemented in lib/http, not all MCP transport features.

This proves a real local MCP shell workflow in Qi, not complete replacement
of the Go tool-mcp service.
