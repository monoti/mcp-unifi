"""Operator grants against tools and modes that arrived with the original project's updates."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastmcp import Client, FastMCP

from mcp_unifi.authority import initialize_journal
from mcp_unifi.cli.approve import create_grant
from mcp_unifi.config import ControllerConfig, Settings
from mcp_unifi.modules.network import firmware
from mcp_unifi.server import build_server
from tests.test_approval import APPROVE, DECLINE, Person

pytestmark = pytest.mark.grant_boundary

BASE = "https://gateway.test:443/proxy/network/api/s/default"
MAC = "f4:e2:c6:00:00:02"


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("MCP_UNIFI_STDIO_PRINCIPAL", "alice")
    tmp_path.chmod(0o700)
    grants = tmp_path / "grants"
    grants.mkdir(mode=0o700)
    journal = tmp_path / "journal.sqlite"
    initialize_journal(journal)
    return Settings(
        stub_mode=False,
        readonly=False,
        controllers=[ControllerConfig(name="home", host="gateway.test", api_key="synthetic")],
        controller_scopes={"alice": ["home"]},
        approval_dir=grants,
        mutation_journal=journal,
    )


async def _approve(settings: Settings, tool: str, arguments: dict[str, Any]) -> None:
    await create_grant(
        settings,
        identity="alice",
        controller="home",
        tool_name=tool,
        arguments=arguments,
        ttl=300,
    )


def _outcomes(settings: Settings) -> list[str]:
    assert settings.mutation_journal is not None
    with closing(sqlite3.connect(settings.mutation_journal)) as connection:
        return [row[0] for row in connection.execute("SELECT outcome FROM attempts")]


async def _call(server: FastMCP, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    result = await server.call_tool(tool, arguments)
    parsed: dict[str, Any] = json.loads(result.content[0].text)  # type: ignore[union-attr]
    return parsed


def _mock_clients() -> None:
    respx.get(f"{BASE}/list/user").mock(
        return_value=httpx.Response(200, json={"data": [{"_id": "u1", "mac": MAC, "name": "old"}]})
    )


@respx.mock
async def test_a_tool_that_takes_a_list_of_models_needs_its_exact_grant(settings: Settings) -> None:
    _mock_clients()
    write = respx.put(f"{BASE}/rest/user/u1").mock(
        return_value=httpx.Response(200, json={"data": [{"_id": "u1"}]})
    )
    server = build_server(settings)
    await _approve(settings, "update_clients", {"updates": [{"mac": MAC, "name": "new"}]})

    other = await _call(server, "update_clients", {"updates": [{"mac": MAC, "name": "other"}]})
    assert "No exact" in json.dumps(other)
    assert not write.called

    result = await _call(server, "update_clients", {"updates": [{"mac": MAC, "name": "new"}]})
    assert result["updated"] == 1
    assert write.call_count == 1
    assert _outcomes(settings) == ["success"]


@respx.mock
async def test_a_write_that_times_out_is_journaled_as_uncertain(settings: Settings) -> None:
    """The tool answers with an error, but the controller may have applied the change."""
    _mock_clients()
    respx.put(f"{BASE}/rest/user/u1").mock(side_effect=httpx.ReadTimeout("synthetic"))
    server = build_server(settings)
    await _approve(settings, "update_clients", {"updates": [{"mac": MAC, "name": "new"}]})
    result = await _call(server, "update_clients", {"updates": [{"mac": MAC, "name": "new"}]})
    assert "outcome is unknown" in json.dumps(result)
    assert _outcomes(settings) == ["uncertain"]


@respx.mock
async def test_a_confirmed_delete_that_times_out_is_journaled_as_uncertain(
    settings: Settings,
) -> None:
    respx.get(f"{BASE}/rest/portforward").mock(
        return_value=httpx.Response(200, json={"data": [{"_id": "p1", "name": "web"}]})
    )
    respx.delete(f"{BASE}/rest/portforward/p1").mock(side_effect=httpx.ReadTimeout("synthetic"))
    server = build_server(settings)
    await _approve(settings, "delete_port_forward", {"forward_id": "p1"})
    preview = await _call(server, "delete_port_forward", {"forward_id": "p1"})
    result = await _call(server, "confirm_destructive_action", {"token": preview["token"]})
    assert "outcome is unknown" in result["error"]
    assert _outcomes(settings) == ["uncertain"]


@respx.mock
async def test_a_refused_write_is_journaled_as_an_error(settings: Settings) -> None:
    """The control for the two above: a 4xx means the controller changed nothing."""
    _mock_clients()
    respx.put(f"{BASE}/rest/user/u1").mock(return_value=httpx.Response(400, json={}))
    server = build_server(settings)
    await _approve(settings, "update_clients", {"updates": [{"mac": MAC, "name": "new"}]})
    await _call(server, "update_clients", {"updates": [{"mac": MAC, "name": "new"}]})
    assert _outcomes(settings) == ["error"]


@respx.mock
async def test_a_persons_yes_does_not_replace_the_grant(settings: Settings) -> None:
    respx.get(f"{BASE}/rest/portforward").mock(
        return_value=httpx.Response(200, json={"data": [{"_id": "p1", "name": "web"}]})
    )
    deleted = respx.delete(f"{BASE}/rest/portforward/p1").mock(
        return_value=httpx.Response(200, json={"data": []})
    )
    server = build_server(settings.model_copy(update={"approval": "elicit"}))

    async def delete(person: Person) -> str:
        async with Client(server, elicitation_handler=person) as client:
            result = await client.call_tool(
                "delete_port_forward", {"forward_id": "p1"}, raise_on_error=False
            )
        return str(result.content[0].text)  # type: ignore[union-attr]

    assert "No exact" in await delete(Person(APPROVE))
    assert not deleted.called

    await _approve(settings, "delete_port_forward", {"forward_id": "p1"})
    await delete(Person(DECLINE))
    assert not deleted.called
    assert _outcomes(settings) == []  # declined, so the grant is still unused

    assert json.loads(await delete(Person(APPROVE)))["deleted"] is True
    assert deleted.call_count == 1
    assert _outcomes(settings) == ["success"]


@respx.mock
async def test_a_firmware_job_runs_every_device_under_one_grant(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(firmware, "POLL_SECONDS", 0.0)
    firmware.reset_firmware_jobs()
    devices = [
        {
            "_id": f"d{i}",
            "mac": f"f4:e2:c6:00:00:0{i}",
            "name": f"AP {i}",
            "type": "uap",
            "adopted": True,
            "state": 1,
            "version": "1.0",
            "upgradable": True,
            "upgrade_to_firmware": "2.0",
        }
        for i in (1, 2)
    ]
    respx.get(f"{BASE}/stat/device").mock(
        side_effect=lambda _r: httpx.Response(200, json={"data": devices})
    )

    def upgrade(request: httpx.Request) -> httpx.Response:
        mac = json.loads(request.content)["mac"]
        for device in devices:
            if device["mac"] == mac:
                device.update(version="2.0", upgradable=False)
        return httpx.Response(200, json={"data": [{"_id": "ok"}]})

    commands = respx.post(f"{BASE}/cmd/devmgr").mock(side_effect=upgrade)
    server = build_server(settings)

    async def start() -> dict[str, Any]:
        preview = await _call(server, "start_firmware_update", {})
        return await _call(server, "confirm_destructive_action", {"token": preview["token"]})

    try:
        assert "No exact" in (await start())["error"]
        assert not commands.called

        await _approve(settings, "start_firmware_update", {})
        started = await start()
        assert started["started"] is True
        for _ in range(200):
            status = await _call(
                server, "get_firmware_update_status", {"job_id": started["job_id"]}
            )
            if status["status"] not in ("running", "pending"):
                break
            await asyncio.sleep(0.01)
        assert status["status"] == "succeeded", status
        assert commands.call_count == 2
        assert _outcomes(settings) == ["success"]
    finally:
        firmware.reset_firmware_jobs()
