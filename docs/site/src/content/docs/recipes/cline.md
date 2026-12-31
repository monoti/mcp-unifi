---
draft: false
title: Cline
description: Configure Cline to use mcp-unifi over stdio or Streamable HTTP.
---

This page retains upstream reference material. For this fork, follow [Hardened fork operations](/mcp-unifi/guides/hardening/). Build the checkout locally. No fork image or Registry entry has been published. Read-only, stdio, and verified TLS are the defaults; real writes need external operator grants.

In the editor, open Cline's **MCP Servers** panel, then **Configure**, then **Configure MCP Servers**. That opens `cline_mcp_settings.json`. The Cline CLI keeps it at `~/.cline/data/settings/cline_mcp_settings.json`.

**Tested where:** not run in Cline. The format follows Cline's documentation.

## Your network, read-only (stdio)

```json
{
  "mcpServers": {
    "unifi": {
      "command": "uvx",
      "args": [
        "--from",
        "/absolute/path/to/reviewed/mcp-unifi",
        "mcp-unifi"
      ],
      "env": {
        "MCP_TRANSPORT": "stdio",
        "STUB_MODE": "false",
        "MCP_UNIFI_READONLY": "true",
        "UNIFI_HOST": "192.168.1.1",
        "UNIFI_API_KEY": "<your-local-api-key>"
      }
    }
  }
}
```

The gateway address and API key are yours to fill in: create the key on the gateway under **Settings → Control Plane → Integrations → Create API Key**. The config file is plain text on disk, so keep it private.

- `STUB_MODE=false` makes the server read your gateway. The default, `true`, answers from a simulator with made-up devices. To try it with no gateway, set it to `true` and leave out the host and key.
- `MCP_UNIFI_READONLY=true` hides and refuses every tool that would change your network. It is also the default. Read [Before you allow writes](https://github.com/monoti/mcp-unifi#before-you-allow-writes) before you set it to `false`.
- `uvx` comes from [uv](https://docs.astral.sh/uv/). `--from` points at your reviewed checkout of this fork, because the original project's package does not contain the hardening. For hash-locked dependencies, install it as described in [Hardened fork operations](/mcp-unifi/guides/hardening/) and use the absolute path of `.venv/bin/mcp-unifi` as the command.
- TLS verification is on. A console's self-signed certificate is refused until you record it with `mcp-unifi-pin-cert` and set `UNIFI_PINNED_CERT`, or give the console a certificate your computer trusts.

## A running container (HTTP)

Start the server first. The HTTP transport refuses to start without a bearer token. This runs the simulator, which needs no gateway:

```bash
export MCP_UNIFI_TOKEN=$(openssl rand -hex 32)
docker run -d --rm -p 127.0.0.1:3714:3714 \
  -e MCP_TRANSPORT=streamable-http \
  -e MCP_HOST=0.0.0.0 \
  -e STUB_MODE=true \
  -e MCP_UNIFI_AUTH_TOKENS="$MCP_UNIFI_TOKEN" \
  --name mcp-unifi mcp-unifi:0.37.0
```

For your own gateway, follow the [Docker guide](/mcp-unifi/install/docker/) and set `MCP_UNIFI_READONLY=true`.

```json
{
  "mcpServers": {
    "unifi": {
      "type": "streamableHttp",
      "url": "http://localhost:3714/mcp",
      "headers": {
        "Authorization": "Bearer <your-token>"
      }
    }
  }
}
```

Keep the `type` line. Without it Cline uses the older SSE transport, which this server does not offer.
