---
draft: false
title: Docker
description: Run mcp-unifi as a long-running container with Streamable HTTP transport.
---

Build the reviewed fork locally. No fork image has been published.

```sh
docker build -t mcp-unifi:0.37.0 .
```

Use the repository Compose configuration for loopback HTTP, authenticated access, a read-only root filesystem, and dedicated audit storage. Review protected credential mounts and service UID ownership before startup. See [Hardened fork operations](/mcp-unifi/guides/hardening/) for the storage contract and migration instructions. Docker runtime startup was not verified in this hardening task.

## Verify

Open an MCP session to confirm that the server is up and accepts your token:

```bash
curl -sS -X POST http://localhost:3714/mcp \
  -H "Authorization: Bearer $MCP_UNIFI_TOKEN" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"1"}}}'
```

The answer names the server (`"serverInfo":{"name":"UniFi"`). A `401` means the token is wrong.

## Check the connection

`mcp-unifi-check` reads the same settings as the server, sends read requests only, and prints one line per check with the fix under each one that needs it. It never prints the key and exits `1` when a check failed.

```bash
docker exec <container> python -m mcp_unifi.cli.check
```

`/health` says only that the process is up. It never contacts the gateway, so a wrong API key still looks healthy.
