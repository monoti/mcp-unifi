---
draft: false
title: Helm
description: Kubernetes deployment via the published Helm chart.
---

Build the local fork image and make that exact image available to the target cluster. Render the local chart before deployment.

```sh
helm lint charts/mcp-unifi
helm template unifi charts/mcp-unifi --set unifi.stubMode=true
```

The chart defaults to read-only tools, verified controller TLS, bearer authentication, and audit-aware readiness. Configure credentials through an existing protected Secret. Writable mode requires a persistent audit claim, a read-only approval claim, explicit controller scopes, and one replica. Provision persistent claims for the service UID without fsGroup rewriting. See [Hardened fork operations](/mcp-unifi/guides/hardening/) for ownership and grant requirements. Live cluster startup and persistent volume behavior remain unverified.

## Verify

Open an MCP session to confirm that the server is up and accepts your token:

```bash
kubectl port-forward svc/unifi-mcp-unifi 3714:3714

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
kubectl exec deploy/unifi-mcp-unifi -- python -m mcp_unifi.cli.check
```

## Several controllers, Access, and other settings

The `unifi.*` values cover one controller on the Network module. Set everything else through `extraEnv`, `extraEnvFrom`, `extraVolumes`, and `extraVolumeMounts`, which are empty by default. The root filesystem is read-only, so mount any file the server must read. Do not use `extraEnv` for a variable that the chart already sets from its own values.

### Multiple controllers

Put the controllers YAML in a Secret, mount it, and point `MCP_UNIFI_CONTROLLERS_FILE` at it. The file format is in the [Multi-Site Setup guide](/mcp-unifi/guides/multi-site/).

```yaml
extraEnv:
  - name: MCP_UNIFI_CONTROLLERS_FILE
    value: /etc/mcp-unifi/controllers/controllers.yaml

extraVolumes:
  - name: controllers
    secret:
      secretName: unifi-controllers

extraVolumeMounts:
  - name: controllers
    mountPath: /etc/mcp-unifi/controllers
    readOnly: true
```
