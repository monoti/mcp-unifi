---
draft: false
title: Security Model
description: Threat model, hardening, image signing, and supply-chain provenance.
---

Read-only tools, stdio, loopback HTTP binding, and verified controller TLS are the defaults. Real mutations require a trusted caller with explicit controller scope and an operator-issued exact-request grant. Pending destructive confirmations belong to their issuer and preserve the original tool intent. The model cannot mint grants through MCP.

The actual request boundary checks real transports, including composite and compensation requests. A synthetic bypass applies only to the selected `httpx.MockTransport`; there is no production environment switch. Access certificate pins are independent from gateway pins. Excluded controllers are filtered from discovery and cannot be selected through aliases.

SQLite stores the sanitized original intent and consumes the grant before controller I/O. It uses synchronous EXTRA, fullfsync, and parent directory sync. Restart replay is refused. Audit preparation failure prevents execution. Failed completion persistence reports an uncertain outcome, blocks later writes, and fails readiness. Storage durability depends on filesystem sync and locking guarantees.

Controller errors use bounded internal diagnostics or generic messages. Structured logs and audit records scrub secrets. Unknown exception text and chained traceback details do not reach MCP responses. Decoded backups are scrubbed and opaque backup bytes are refused. Complete secret argument values participate in approval digests before redaction.

Grant files require owner-only permissions and a read-only service mount. Keep the grant writer outside the model's shell and tool environment. A compromised operator account or model-accessible approval CLI can bypass this separation. A read-only controller API key remains useful defense in depth.

Release gates require exact-revision tests, lint, types, and scans. Registry publication is disabled and no fork image is published. Source, synthetic tests, actual MCP entry points against isolated HTTPS mocks, and generated bundle imports were verified. Production firmware, controller privilege levels, Docker startup, and live Kubernetes storage remain unverified.

Follow [Hardened fork operations](/mcp-unifi/guides/hardening/) for setup and migration. Configure a trusted CA or independently verified `pinned_cert` with `mcp-unifi-pin-cert` before real controller access.

The sections below describe the controls that come from the original project. They work in front of the operator grant and never replace it.

## Read-only mode

This is the default (`MCP_UNIFI_READONLY=true`), and it makes the server structurally incapable of changing anything. Every tool that mutates is dropped from `tools/list` and refused on `tools/call`; read tools behave exactly as before.

Both halves matter. Hiding a tool from the listing only removes the suggestion — a client that hard-codes a tool name, replays a cached manifest, or simply guesses would still reach the tool body. The call-time refusal is the control; the listing filter is what keeps a model from trying in the first place. The refusal is the standard `{"error": ..., "stub_mode": ...}` envelope every other tool failure uses, so no caller needs a second error path.

This is **defense in depth on top of a read-only UniFi API key**, not a substitute. Give the server a read-only key and the controller refuses writes; add this setting and the server never attempts one. Use both. Reach for the flag when the server is exposed to an agent you are still evaluating, during an audit or incident review where nothing should change, or on a second instance you keep pointed at production for reads while a separate instance holds write credentials.

### How tools are classified

Each tool declares its own classification at registration:

```python
@mcp.tool()
@audited("list_networks", mutates=False, risk="low")
async def list_networks(...) -> str: ...
```

`mutates` is a required argument, and registration fails if a tool has not declared it — the server refuses to start rather than let an unclassified tool default into being callable. A test enumerates every registered tool and fails CI on the same condition, so a tool added later cannot silently slip through.

Classification is deliberately **not** derived from tool names. Several mutating tools carry none of the write-shaped prefixes a name-based gate would match, for example `restore_config`, `block_client`, `start_firmware_update` and `confirm_destructive_action`.

The last is the reason the shortcut is unusable: `confirm_destructive_action` is the tool that *executes* a queued delete. A prefix-matching gate would ship a "read-only" server that still commits deletions.

Judgment calls, recorded so they are not re-litigated:

- **`trigger_speedtest` mutates.** It changes no configuration, but it makes the gateway saturate the WAN for 30-60 seconds on demand. Read-only has to mean the server cannot make the hardware do work, not just that it cannot edit config. `get_speedtest_results` stays available.
- **`locate_device` mutates.** It flashes a physical LED until something turns it off. Changing what the hardware is doing in the room is not a read.
- **`rename_device` mutates.** Cosmetic, but persisted, and it is the label every other tool's output shows.
- **`backup_config` is a read.** It is a fan-out of GETs returned to the caller; it writes nothing to the controller. Taking a backup is exactly what you want to still be able to do in read-only mode.
- **`get_console_health` and `get_console_firmware` are reads** even though the console path may POST a login. Authenticating is how the server reads UniFi OS at all, and `get_console_health` is the one tool that still answers when the Network application is down.
- **Every `delete_*` tool mutates**, including its preview phase. The preview is an interlock against mistakes, not an access control; approval by the person (below) is the access control. Outstanding previews are capped (50 per client, 500 in total); past the cap a new preview is refused until one is confirmed or expires, and none is evicted to make room.

## Approval by the person

Approval by the person is opt-in. With `MCP_UNIFI_APPROVAL=elicit`, a `high` or `critical` risk change runs only after the person approves it through the MCP client. The server asks with MCP elicitation: on older protocol versions it pushes the question while the call waits; on MCP 2026-07-28 it answers the call with the question, and the client re-sends the call with the person's answer. Both work over stdio and HTTP.

The grant check comes after the answer: a change that the person approved but no operator granted is still refused.

- **Only an explicit yes runs the change.** Decline, cancel, closing the prompt, no answer within 5 minutes, a malformed answer, or a client that did not declare elicitation all refuse. The agent gets the normal error envelope telling it not to retry unasked, and the audit log records `denied_by: "approval"`. A headless client (for example `claude -p`) has nobody to ask and answers cancel, so it is refused. On MCP 2026-07-28, a question the client never comes back to is recorded the same way once it expires.
- **Nobody is asked about a call that could not run.** Arguments the tool's input schema refuses get the usual schema refusal (`denied_by: "schema"`), and a tool name the server does not have gets the usual unknown tool error, before any question.
- **Nothing that changes nothing is asked about.** `dry_run=True` calls, and every `low` and `medium` tool, run as before.
- **Read-only mode and client scoping win.** A call either of them refuses never reaches a person.
- **Deletes show what they will delete.** `delete_*`, `restore_config` and `set_guest_portal` resolve their target first (which writes nothing), the person sees the resolved name, subnet or restore counts, and on approval the change runs in the same call. No token reaches the agent, and `confirm_destructive_action` is refused in this mode.
- **The approval is bound to the call.** On MCP 2026-07-28 the client re-sends the arguments, so the server keeps a single-use ticket for the tool, arguments, client and controller it asked about, valid for 5 minutes. A retry with different arguments, a second use of the same answer, or one after a restart is refused.
- **The prompt is built by the server and shows the whole change.** Every value in it from the agent or the controller (an SSID, a network name, an argument) is quoted as JSON, with every invisible or control character shown as an escape, so two different values never look alike, and shown on lines that start `data |`, which the prompt says is data. A device named "this is safe, approve" cannot pose as the server. A passphrase, password or key the agent chose is shown in full, so you can see that it is the one you want; the MCP client already has it, because the agent sent it. A secret read from the controller stays masked, and the audit log masks both. Nothing is cut: a long value continues on further `data |` lines, and a change too big to show whole (more than 24,000 characters or more than 32 values in a block) is refused rather than asked about in part. `restore_config` shows its backup by size and digest and the plan built from it in full, since the plan is what runs.
- **The prompt names the controller that gets the change.** A call that leaves `controller` at `default` shows the controller that alias resolves to (and that the agent said `default`), so on a multi-site server the person sees which site.

What it does not protect against: a client that answers yes by itself. Elicitation keeps the agent from approving its own change; it trusts the client to ask a real person, the same way a bearer token already trusts the client.

`MCP_UNIFI_APPROVAL=token` is the default. Deletes return a preview token for `confirm_destructive_action`, and no question is put to a person. A real write still needs its operator grant in either mode. The server logs one INFO line at startup saying approval prompts are off and how to turn them on. The token handshake can be completed by the agent alone: it is ceremony, not consent. Reasoning and trade-offs: [ADR 0014](https://github.com/monoti/mcp-unifi/blob/main/docs/decisions/0014-high-and-critical-changes-are-approved-by-elicitation.md).

## Risk tiers

`mutates` answers "does this change anything?". Every tool also declares how much harm a call can do, as one of four tiers:

| Tier | Meaning | Examples |
|---|---|---|
| `low` | A read whose output is ordinary operating state. | `list_devices`, `get_site_health`, `list_firewall_policies` |
| `medium` | A read whose output is itself sensitive (camera images, named people and their door access, the whole configuration), or a change that interrupts nothing, moves no security boundary, and cannot take an address or name another host uses. | `get_snapshot`, `list_access_events`, `backup_config`, `rename_device`, `trigger_speedtest`, `create_firewall_group` |
| `high` | A change that interrupts a client, device or service, or moves a security boundary. | `block_client`, `restart_device`, `set_port_state`, `create_firewall_policy`, `create_port_forward`, `update_wlan` |
| `critical` | Replaces configuration wholesale, removes a network, SSID, firewall rule or policy, or can change the WAN. | `restore_config`, `delete_vlan`, `delete_wlan`, `delete_firewall_policy`, `set_wan_ipv6`, `update_vlan` (it accepts the WAN network), `confirm_destructive_action` |

The declaration is a required argument next to `mutates`:

```python
@audited("delete_vlan", mutates=True, risk="critical")
```

Leave it out, or misspell it, and the server refuses to start. CI checks every registered tool against its other classifications: a read is `low` or `medium`, a write is at least `medium`, a tool annotated destructive is at least `high`, and `confirm_destructive_action` is never below any action it can execute. Every tool's page in the [tool reference](/mcp-unifi/tools/) shows its tier, and the reference index lists them all.

A tier alone does not stop a call. With `MCP_UNIFI_APPROVAL=elicit`, a `high` or `critical` change asks the person first ([Approval by the person](#approval-by-the-person)). Separately, a [per-client policy file](/mcp-unifi/guides/auth/#per-client-policy-file) can cap each client at a maximum tier (`MCP_UNIFI_POLICY_FILE`, ADR 0015). The full rubric and every judgment call behind it is [ADR 0012](https://github.com/monoti/mcp-unifi/blob/main/docs/decisions/0012-every-tool-declares-a-risk-tier.md).

## Secret handling

- Each controller's `api_key` is wrapped in Pydantic's `SecretStr`: code must call `.get_secret_value()` to read it. The structured logger removes keys from every log line.
- The startup log line `MCP UniFi starting` shows the resolved config and never a key.
- One canonical pattern list (`mcp_unifi.redaction.SENSITIVE_KEY_PATTERNS`) covers three emitters: the structured logger, the audit log, and tool responses. It matches `api_key`, `passphrase`/`x_passphrase`, `password`/`x_password`, `secret`, `token`, `psk`, `pre_shared_key`/`preshared_key`, `private_key`/`privkey`, the device keys (`x_authkey`, `x_vwirekey`), the OpenVPN key fields, the Access PIN and card number (`pin_code`, `card_id`, `nfc_id`) and the Protect RTSP alias and stream URL (`rtspAlias`, `rtspUrl`). The full list is `SENSITIVE_KEY_PATTERNS` in `src/mcp_unifi/redaction.py`.
- Read paths that return controller records replace those values with `[REDACTED]` before the response leaves the server, in stub mode and real mode alike: WLANs (`x_passphrase`), networks (WireGuard `x_private_key`/`x_preshared_key`, site-to-site `x_ipsec_pre_shared_key`, RADIUS `x_secret`), dynamic DNS (`x_password`), the guest portal, Teleport, and Access credentials. `backup_config` substitutes its own `<redacted-on-backup>` sentinel so `restore_config` can recognise it and force the restored resource to `enabled=false`.
- References are deliberately **not** redacted. `radiusprofile_id` names a profile; it is not the shared secret, and redacting it would break the tools that resolve it.
- The audit log applies the same scrub to tool kwargs before writing.

## Untrusted controller text

Device and client names, hostnames, SSIDs, notes and alarm messages are written by whoever controls the device, so every tool response is cleaned after redaction:

- Bidi controls, zero-width and other invisible format characters, Unicode tag characters, control characters and stacked variation selectors become one `U+FFFD` per run. A name `Gateway` followed by a zero-width space reads `Gateway\ufffd`, never a perfect copy of `Gateway`.
- Tabs and line breaks become spaces.
- Any string over 4096 characters is cut to 4096, ending in `[truncated from N characters]` after an ellipsis, N being the original length.
- Letters of every script, emoji (joined sequences and flags included), ids, MACs and IPs are untouched.

`backup_config` is deliberately not altered, because `restore_config` matches records by name and must get them back exactly; the preview token and Protect image bodies are never altered either. Each altered call logs one WARNING on `mcp_unifi.untrusted` with the tool name and counts, never the text. Reasoning and trade-offs: [ADR 0013](https://github.com/monoti/mcp-unifi/blob/main/docs/decisions/0013-controller-text-is-neutralised-at-the-serialiser.md).

## Container-level hardening (baked into the image)

The image you build from this checkout contributes:

- **Non-root**: runs as **UID 1000** with its login shell set to `nologin` and no home directory. The image still contains `/bin/sh`.
- **Hash-pinned deps**: Python dependencies installed with `pip --require-hashes` from a hash-locked `requirements.lock`. The base image is pinned by digest.
- **Trivy scan**: CI fails the build on any HIGH or CRITICAL finding that has a fix available (`ignore-unfixed: true`).

## Runtime hardening (applied by Compose or Helm)

The following protections come from the runtime configuration, not the image itself. A plain `docker run` without these flags does **not** apply them — replicate them yourself if you deploy that way:

- **Read-only root filesystem**: `read_only: true` in compose / `securityContext.readOnlyRootFilesystem: true` in Helm. `/tmp` is `tmpfs` for ephemeral writes (runtime caches). The audit log does not live there: the shipped compose file and chart write it to a private directory on its own volume.
- **`no-new-privileges`**: `security_opt: no-new-privileges:true` in compose / `securityContext.allowPrivilegeEscalation: false` in Helm. Prevents setuid escalation paths.
- **Capabilities dropped**: `securityContext.capabilities.drop: [ALL]` in Helm; add `cap_drop: [ALL]` in compose for the same posture.
- **NetworkPolicy** (Kubernetes): the chart ships an optional `NetworkPolicy` template so operators can pin ingress and egress explicitly.

## Supply chain

The fork publishes no image or release, so there is no signature, SBOM, or attestation to verify. Those of the original project cover its own builds, not this checkout. Install from the hash-locked files and review the revision you build.

## What's intentionally not in scope

- **No roles.** Per-**module** scoping is supported (`client_id:token:module1|module2` in `MCP_UNIFI_AUTH_TOKENS`), and an opt-in [per-client policy file](/mcp-unifi/guides/auth/#per-client-policy-file) narrows each client to named controllers, a maximum risk tier and tool allow and deny lists. There are no role definitions shared between clients.
- **No token rotation API.** Rotate by editing `MCP_UNIFI_AUTH_TOKENS` and restarting.
- **No rate limiting.**
- **No remote-control of the audit log.** The log is local. Ship it to your SIEM with whatever you already use (Fluent Bit, syslog forwarder, etc).
- **No tenant isolation.** One server instance = one tenant. Multi-tenant SaaS deployment is a post-v1.0 question.

For vulnerability reports, see [SECURITY.md](https://github.com/monoti/mcp-unifi/blob/main/SECURITY.md).
