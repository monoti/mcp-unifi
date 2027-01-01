# mcp-unifi

<!-- mcp-name: io.github.monoti/unifi -->

**Safety-first MCP server for self-hosted UniFi. Dry-run previews, JSONL audit log, composite rollback. Network + Protect + Access.**

[![CI](https://github.com/monoti/mcp-unifi/actions/workflows/ci.yml/badge.svg)](https://github.com/monoti/mcp-unifi/actions/workflows/ci.yml)
[![MCP](https://img.shields.io/badge/MCP-stdio%20%2B%20Streamable%20HTTP-brightgreen.svg)](https://modelcontextprotocol.io/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

## Install and operate this fork

Build this checkout. The hardened fork has not published a Docker image, DXT release, or MCP Registry entry. Upstream packages do not contain these changes.

```sh
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements-build.lock -r requirements.lock
.venv/bin/pip install --no-deps --no-build-isolation .
STUB_MODE=true .venv/bin/mcp-unifi
```

The default transport is stdio. Read-only mode and verified controller TLS are enabled by default. Real writes require an exact operator-issued grant, a trusted identity with controller scope, and durable audit and replay storage. A model-supplied confirmation token alone cannot authorize a controller mutation.

Read [Operating the hardened fork](docs/hardening-operations.md) for real-controller setup, external approval commands, filesystem ownership, local Docker/Helm builds, HTTP authentication, and migration requirements. The [finding-to-test map](docs/security-findings.md) records the evidence and its limits.

Client setup: [Claude Desktop](docs/site/src/content/docs/recipes/claude-desktop.md), [Claude Code](docs/site/src/content/docs/recipes/claude-code.md), [Codex](docs/site/src/content/docs/recipes/codex.md), [Cursor](docs/site/src/content/docs/recipes/cursor.md), [Cline](docs/site/src/content/docs/recipes/cline.md), [any other MCP client](docs/site/src/content/docs/recipes/generic.md). Other ways to run it: [uvx or pipx](docs/site/src/content/docs/install/uvx.md), [Docker](docs/site/src/content/docs/install/docker.md), [Helm](docs/site/src/content/docs/install/helm.md), [DXT bundle](docs/site/src/content/docs/install/dxt.md).

Run `.venv/bin/mcp-unifi-check` with your settings to test the connection to a gateway. It sends read requests only and prints a fix under each check that needs one. Something not working? See [Troubleshooting](docs/site/src/content/docs/guides/troubleshooting.md).

mcp-unifi is not published on PyPI. The PyPI package with this name is an unrelated project.

## What it is

An [MCP server](https://modelcontextprotocol.io/) that lets an AI client read and, if you allow it, change a self-hosted UniFi site. It talks to your gateway's local API with a local API key. No Site Manager or cloud account is required.

- **Network** (on by default): devices, clients, VLANs, WLANs, firewall rules and zone policies, switch ports, port forwards, DHCP reservations, routing, event log, alarms, IDS/IPS detections, backup and drift checks.
- **Protect** (opt-in): cameras, motion and smart detections, snapshots, recording settings.
- **Access** (opt-in, read-only): doors, credentials, visitors, badge events.

One server can manage several controllers through the `controller` parameter. The [Tool Manifest](docs/site/src/content/docs/tools/index.md) lists every tool and is generated from the code.

## Supported consoles

The server targets UniFi OS gateways running UniFi Network 9.x or newer. The original project reports runs on real hardware by its maintainer (UCG-Fiber) and by users who reported results from a UDM SE, a UDM Pro and two UDM Pro Max. Other models have no report either way. The [Compatibility page](docs/site/src/content/docs/reference/compatibility.md) separates what was run on hardware from what is covered only by tests, and lists the known limitations. Protect writes, Access and zone policy writes have no recorded run on real hardware. None of those reports covers this fork's changes.

On UniFi Network 11 every site uses the Zone-Based Firewall, so use the `*_firewall_policy` tools; the legacy rule tools refuse to write there. See [UniFi Network 11](docs/site/src/content/docs/guides/network-11.md).

## Before you allow writes

- **Every real write needs an operator grant.** `MCP_UNIFI_READONLY=false` only shows the write tools. The server still refuses each real change until an operator approves that exact call with `mcp-unifi-approve`, outside the agent's reach. Set it up with [Operating the hardened fork](docs/hardening-operations.md#approving-a-real-mutation).
- **A preview token is not approval.** Deletes, `restore_config`, `set_guest_portal`, `set_mdns_services` and `start_firmware_update` wait for `confirm_destructive_action`, but the agent can call that itself.
- **To be asked in the client too, set `MCP_UNIFI_APPROVAL=elicit`.** Every high or critical risk change then also needs your yes through the MCP client, and a client that cannot ask is refused. No client has been confirmed to show that question to a person yet; [ADR 0014](docs/decisions/0014-high-and-critical-changes-are-approved-by-elicitation.md) records what was tested.
- **Preview first.** Every tool that changes configuration accepts `dry_run=True`, which returns the predicted change and writes nothing. Two tools have no preview: `trigger_speedtest` and `confirm_destructive_action`.
- **Multi-step tools try to undo their own steps when one fails.** The undo can fail too, and if a timeout leaves the outcome of a step unknown, nothing is undone. A failure can therefore leave something behind: the answer lists it.
- **Every tool call is written to an audit log** with secrets masked. `mcp-unifi-audit-verify` detects most edits to it, not all; the [audit guide](docs/site/src/content/docs/guides/dry-run-audit.md#check-the-log-for-tampering) lists the gaps.
- **Limit each client** with module-scoped tokens or a [per-client policy file](docs/site/src/content/docs/guides/auth.md#per-client-policy-file) (`MCP_UNIFI_POLICY_FILE`).

The [Security guide](docs/site/src/content/docs/guides/security.md) has the threat model, risk tiers and read-only mode.

## Configuration

All config is read from environment variables (and `.env` when present). The most common:

| Variable | Default | Notes |
|---|---|---|
| `STUB_MODE` | `true` | `true` answers from a simulator with made-up devices. When `false`, real-mode controller config is required. |
| `UNIFI_HOST` | (empty) | Gateway IP or hostname. Required in real mode. |
| `UNIFI_API_KEY` | (empty) | Local API key. Required in real mode. |
| `MCP_UNIFI_READONLY` | `true` | When `true`, mutating tools are hidden and refused. See the [Security guide](docs/site/src/content/docs/guides/security.md#read-only-mode). |
| `MCP_UNIFI_APPROVAL` | `token` | `token` keeps the preview and confirm handshake (ceremony, not consent). `elicit` (opt-in) asks the person before any high or critical risk change and refuses if they do not approve or the client cannot ask. See the [Security guide](docs/site/src/content/docs/guides/security.md#approval-by-the-person). |
| `MCP_UNIFI_MODULES_ENABLED` | `network` | Set to `network,protect,access` to enable all three modules. |
| `MCP_UNIFI_CONTROLLERS_FILE` | (unset) | YAML file with named controllers for multi-site. |
| `MCP_UNIFI_OTEL_ENABLED` | `false` | Optional OpenTelemetry tracing, one span per tool call. Off by default and the SDK is not a dependency. See [Operations](docs/operations.md). |
| `UNIFI_API_KEY_FILE` | (unset) | Read the API key from a file (a Docker or Kubernetes secret mount) instead of `UNIFI_API_KEY`. Wins if both are set. TLS verification defaults to on for both forms. |
| `UNIFI_ACCESS_API_KEY_FILE` | (unset) | File-backed form of `UNIFI_ACCESS_API_KEY`. |
| `UNIFI_OS_PASSWORD_FILE` | (unset) | File-backed form of `UNIFI_OS_PASSWORD`. |
| `MCP_UNIFI_AUTH_TOKEN_FILE` | (unset) | File holding one bearer token (or the full `MCP_UNIFI_AUTH_TOKENS` grammar). Adds to whatever `MCP_UNIFI_AUTH_TOKENS` defines. |
| `MCP_UNIFI_CLIENT_ID` | (unset) | Client name for the bare token in `MCP_UNIFI_AUTH_TOKEN_FILE`. |
| `UNIFI_PINNED_CERT` | (unset) | Path to the console's own certificate (PEM) from `mcp-unifi-pin-cert`. When set, that certificate is the only one the server will accept from this controller. See below. |

Full env var reference and the multi-site YAML schema are in the [Configuration docs](docs/site/src/content/docs/reference/configuration.md).

### File-backed secrets

Every secret has a `_FILE` twin for protected Docker and Kubernetes secret mounts. Inline and file-backed credentials both verify TLS by default. A missing, empty, or unreadable secret file fails startup without exposing its contents. Historical [ADR 0007](docs/decisions/0007-hardening-is-opt-in-unless-the-hole-has-no-legitimate-configuration.md) describes upstream behavior that this fork supersedes.

### Certificate pinning

UniFi consoles present a self-signed certificate whose name list does not include the address you connect to, so a trusted CA or independently verified pin may be needed. `verify_ssl` defaults to on. Pinning closes that gap without a CA: record the console's certificate once, and from then on the server accepts that certificate and nothing else.

```bash
mcp-unifi-pin-cert 192.168.1.1 --out /etc/mcp-unifi/pins/home.pem
# prints the SHA-256 fingerprint; compare it against the console before trusting it
ssh root@192.168.1.1 'openssl x509 -in /data/unifi-core/config/unifi-core.crt -noout -fingerprint -sha256'
# the same fingerprint read on the console itself, over a channel the pin does not depend on
```

Then set `pinned_cert: /etc/mcp-unifi/pins/home.pem` on the controller in the YAML, or `UNIFI_PINNED_CERT` for the single-controller env form. A pinned controller verifies every connection against that certificate and fails closed if the console presents anything else; there is no fallback. If a firmware update regenerates the console certificate, requests fail with a message that names the re-pin command, and you re-run it with `--force` after checking the new fingerprint. The server never fetches and trusts a certificate on its own: the bootstrap is always this explicit command. Pass `--expect-fingerprint` to have it refuse a certificate that does not match what you read off the console. In the container, mount the pin read-only (the compose file shows where).

## Help and contributing

- [Troubleshooting](docs/site/src/content/docs/guides/troubleshooting.md), by error message
- [Upgrade and roll back](docs/site/src/content/docs/guides/migration.md)
- [Report a security problem privately](SECURITY.md)
- [Contributing](CONTRIBUTING.md), including development setup and the release procedure
- [Operating the server](docs/operations.md), [design decisions](docs/decisions/README.md), [changelog](CHANGELOG.md)

## Docs

- [Docs site](docs/site/src/content/docs/index.mdx)
- [Network tool reference](docs/site/src/content/docs/reference/network.md)
- [Protect tool reference](docs/site/src/content/docs/reference/protect.md)
- [Access tool reference](docs/site/src/content/docs/reference/access.md)
- [Multi-site setup](docs/site/src/content/docs/guides/multi-site.md)
- [Access setup](docs/site/src/content/docs/guides/access-setup.md)
- [Dry-run and audit log](docs/site/src/content/docs/guides/dry-run-audit.md)
- [Security model](docs/site/src/content/docs/guides/security.md)

## License

[MIT](LICENSE).
