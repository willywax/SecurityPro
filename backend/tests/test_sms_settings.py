"""Offline settings regression tests; no database or provider traffic."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
import db.base  # noqa: F401 -- register all relationship targets

from services.beem import BeemClient, SmsNotConfigured
from services.sms_settings import configured_client, encrypt, public_settings, organization
from routers.sms import SmsSettingsUpdate, update_sms_settings, create_campaign, SmsCampaignCreate
from utils import sms_dispatch


@pytest.fixture(autouse=True)
def encryption_key(monkeypatch):
    monkeypatch.setenv("SMS_SETTINGS_KEY", "offline-test-key")


def test_encrypted_credentials_and_no_secret_response():
    stored = {"enabled": True, "dry_run": False, "sender_id": "OPS",
              "api_key": encrypt("private-api"), "secret_key": encrypt("private-secret")}
    assert "private-api" not in stored["api_key"]
    fallback = BeemClient("environment", "environment", "ENV")
    client = configured_client(stored, fallback)
    assert client._api_key == "private-api"
    assert client._secret_key == "private-secret"
    assert client.sender_id == "OPS" and client.configured and not client.dry_run
    assert fallback.sender_id == "ENV"
    assert "private" not in str(public_settings(client))


@pytest.mark.parametrize("dry_run", [True, False])
def test_disabled_client_never_sends(dry_run):
    client = BeemClient("api", "secret", "OPS", dry_run=dry_run)
    client.enabled = False
    with pytest.raises(SmsNotConfigured):
        asyncio.run(client.send_batch("hello", ["255712345678"]))
    assert client.network_calls == 0


def test_save_preserves_keys_and_requires_admin(monkeypatch):
    async def flow():
        org = SimpleNamespace(sms_settings=None)
        db = SimpleNamespace(commit=AsyncMock())
        lookup = AsyncMock(return_value=org)
        monkeypatch.setattr("routers.sms.organization", lookup)
        client = BeemClient(None, None, None)
        token = {"role": "admin", "org_id": str(uuid4()), "sub": str(uuid4())}
        payload = SmsSettingsUpdate(enabled=True, sender_id="OPS", api_key="key", secret_key="secret")
        result = await update_sms_settings(payload, db, client, token)
        assert result["enabled"] and result["api_key_set"]
        original = dict(org.sms_settings)
        await update_sms_settings(SmsSettingsUpdate(enabled=False, sender_id="OPS"), db, client, token)
        assert org.sms_settings["api_key"] == original["api_key"]
        assert org.sms_settings["secret_key"] == original["secret_key"]
        assert not org.sms_settings["enabled"]
        for role in ("hr", "zone_manager", "guard"):
            with pytest.raises(HTTPException) as exc:
                await update_sms_settings(payload, db, client, {**token, "role": role})
            assert exc.value.status_code == 403
        org.sms_settings = None
        with pytest.raises(HTTPException) as exc:
            await update_sms_settings(SmsSettingsUpdate(enabled=True, sender_id="OPS"), db, client, token)
        assert exc.value.status_code == 400
        assert org.sms_settings is None
    asyncio.run(flow())


def test_disabled_campaign_and_dispatch_do_not_claim(monkeypatch):
    async def flow():
        client = BeemClient("api", "secret", "OPS", dry_run=False)
        client.enabled = False
        monkeypatch.setattr("routers.sms.org_client", AsyncMock(return_value=client))
        token = {"role": "admin", "org_id": str(uuid4()), "sub": str(uuid4())}
        with pytest.raises(HTTPException) as exc:
            await create_campaign(SmsCampaignCreate(message="hello", recipients={}), None, client, token)
        assert exc.value.status_code == 409
        monkeypatch.setattr(sms_dispatch, "org_client", AsyncMock(return_value=client))
        claim = AsyncMock()
        monkeypatch.setattr(sms_dispatch, "_claim", claim)
        monkeypatch.setattr(sms_dispatch, "_expire_stale", AsyncMock())
        monkeypatch.setattr(sms_dispatch, "_finalise", AsyncMock())
        await sms_dispatch.process_campaign(SimpleNamespace(commit=AsyncMock()), uuid4(), uuid4(), client)
        claim.assert_not_awaited()
        assert client.network_calls == 0
    asyncio.run(flow())


def test_organization_query_is_tenant_scoped():
    org_id = uuid4()
    db = SimpleNamespace(execute=AsyncMock(return_value=Mock(scalar_one_or_none=lambda: SimpleNamespace())))
    asyncio.run(organization(db, org_id))
    query = db.execute.call_args.args[0]
    assert org_id in query.compile().params.values()
    assert "organizations.id =" in str(query)
