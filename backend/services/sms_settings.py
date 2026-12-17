"""Tenant SMS settings. API responses never include stored credentials."""
import base64
import copy
import hashlib
import os

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy import select

from models.organization import Organization


def cipher():
    secret = os.environ.get("SMS_SETTINGS_KEY") or os.environ.get("JWT_SECRET_KEY")
    if not secret:
        raise HTTPException(503, "Set SMS_SETTINGS_KEY or JWT_SECRET_KEY on the server before saving SMS credentials")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def encrypt(value):
    return cipher().encrypt(value.encode()).decode()


def decrypt(value):
    try:
        return cipher().decrypt(value.encode()).decode() if value else ""
    except InvalidToken:
        raise HTTPException(503, "SMS credentials cannot be decrypted; restore the settings encryption key")


async def organization(db, org_id, lock=False):
    query = select(Organization).where(Organization.id == org_id).execution_options(populate_existing=True)
    if lock:
        query = query.with_for_update()
    org = (await db.execute(query)).scalar_one_or_none()
    if org is None:
        raise HTTPException(404, "Organization not found")
    return org


def configured_client(settings, fallback):
    client = copy.copy(fallback)
    client.enabled = True
    if settings is not None:
        client.enabled = settings.get("enabled", False)
        client.dry_run = settings.get("dry_run", False)
        client.sender_id = settings.get("sender_id", "")
        client._api_key = decrypt(settings.get("api_key"))
        client._secret_key = decrypt(settings.get("secret_key"))
    return client


async def org_client(db, org_id, fallback):
    return configured_client((await organization(db, org_id)).sms_settings, fallback)


def public_settings(client):
    return {"enabled": client.enabled, "dry_run": client.dry_run, "configured": client.configured,
            "sender_id": client.sender_id, "api_key_set": bool(client._api_key),
            "secret_key_set": bool(client._secret_key)}
