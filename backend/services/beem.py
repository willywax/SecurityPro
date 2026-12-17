"""Beem Africa SMS client (https://docs.beem.africa, OpenAPI `sms.json`, read 2026-12-16).

- Send:    POST https://apisms.beem.africa/v1/send, HTTP Basic (API key / secret), JSON body
           {source_addr, message, encoding, recipients: [{recipient_id, dest_addr}], schedule_time?}.
           Max 1000 recipients per request (error code 114). Success = HTTP 200, code 100, successful=true,
           response {successful, request_id, code, message, valid, invalid, duplicates, opted_out, total_validated}.
- Balance: GET https://apisms.beem.africa/public/v1/vendors/balance -> {data: {credit_balance}}.
- Encoding: only 0 (GSM) is documented for /v1/send; Unicode text is sent with 0 as well (KI-60, Unverified).

Environment defaults (overridden by organization settings) are never logged:
BEEM_API_KEY, BEEM_SECRET_KEY, BEEM_SENDER_ID, SMS_DRY_RUN (true unless exactly "false").

Retry policy (never re-send something Beem may already have accepted):
- retried: connection errors/timeouts before the request was sent, HTTP 502/503/504;
- not retried: any 4xx, other 5xx, a read/write timeout (outcome unknown), a 200 with code != 100.
"""
import asyncio
import logging
import os
import uuid
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Optional, Sequence

import httpx

logger = logging.getLogger(__name__)

BASE_URL = "https://apisms.beem.africa"
SEND_PATH = "/v1/send"
BALANCE_PATH = "/public/v1/vendors/balance"
BEEM_MAX_RECIPIENTS = 1000
GSM_ENCODING = 0
RETRY_STATUSES = {502, 503, 504}
RETRY_EXCEPTIONS = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)


class SmsNotConfigured(Exception):
    """Live sending requested but credentials or sender ID are missing."""


class BeemUnavailable(Exception):
    """The provider could not be reached or answered with an error (balance only)."""


@dataclass
class BatchResult:
    """Outcome of one provider request (one text, up to 1000 phones)."""
    ok: bool
    phones: Sequence[str]
    request_id: Optional[str] = None
    valid: int = 0
    invalid: int = 0
    error: Optional[str] = None
    http_status: Optional[int] = None
    attempts: int = 0
    dry_run: bool = False
    extra: dict = field(default_factory=dict)


def env_dry_run() -> bool:
    return os.environ.get("SMS_DRY_RUN", "true").strip().lower() != "false"


def env_max_recipients() -> int:
    try:
        return max(1, int(os.environ.get("SMS_MAX_RECIPIENTS", "1000")))
    except ValueError:
        return 1000


class BeemClient:
    def __init__(
        self,
        api_key: Optional[str],
        secret_key: Optional[str],
        sender_id: Optional[str],
        dry_run: bool = True,
        *,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        base_url: str = BASE_URL,
        max_batch: int = BEEM_MAX_RECIPIENTS,
        retries: int = 2,
        backoff_seconds: float = 0.5,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self._api_key = api_key or ""
        self._secret_key = secret_key or ""
        self.sender_id = sender_id or ""
        self.dry_run = dry_run
        self.enabled = True
        self._transport = transport
        self._base_url = base_url
        self.max_batch = max(1, min(max_batch, BEEM_MAX_RECIPIENTS))
        self._retries = retries
        self._backoff = backoff_seconds
        self._sleep = sleep
        self.network_calls = 0  # incremented per HTTP attempt (tests assert dry-run keeps it at 0)

    @classmethod
    def from_env(cls) -> "BeemClient":
        return cls(
            os.environ.get("BEEM_API_KEY"),
            os.environ.get("BEEM_SECRET_KEY"),
            os.environ.get("BEEM_SENDER_ID"),
            dry_run=env_dry_run(),
            max_batch=min(BEEM_MAX_RECIPIENTS, env_max_recipients()),
        )

    @property
    def configured(self) -> bool:
        return self.dry_run or bool(self._api_key and self._secret_key and self.sender_id)

    def ensure_configured(self) -> None:
        if not self.configured:
            raise SmsNotConfigured("SMS is not configured (BEEM_API_KEY, BEEM_SECRET_KEY, BEEM_SENDER_ID)")

    def _http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            auth=(self._api_key, self._secret_key),
            timeout=httpx.Timeout(10.0, connect=5.0),
            transport=self._transport,
        )

    def build_payload(self, text: str, phones: Sequence[str]) -> dict:
        return {
            "source_addr": self.sender_id or "DRYRUN",
            "message": text,
            "encoding": GSM_ENCODING,
            "schedule_time": "",
            "recipients": [{"recipient_id": i, "dest_addr": p} for i, p in enumerate(phones, start=1)],
        }

    async def send(self, text: str, phones: Sequence[str]) -> list:
        """Send one text to many phones, split into provider-sized batches. One BatchResult per batch."""
        return [await self.send_batch(text, phones[i:i + self.max_batch])
                for i in range(0, len(phones), self.max_batch)]

    async def send_batch(self, text: str, phones: Sequence[str]) -> BatchResult:
        if not self.enabled:
            raise SmsNotConfigured("SMS sending is disabled in Settings")
        if len(phones) > self.max_batch:
            raise ValueError("batch larger than the provider maximum")
        payload = self.build_payload(text, phones)
        if self.dry_run:
            return BatchResult(ok=True, phones=phones, request_id=f"dryrun-{uuid.uuid4().hex[:12]}",
                               valid=len(phones), dry_run=True)
        self.ensure_configured()

        attempt = 0
        async with self._http() as http:
            while True:
                attempt += 1
                self.network_calls += 1
                try:
                    response = await http.post(SEND_PATH, json=payload)
                except RETRY_EXCEPTIONS as exc:
                    if attempt <= self._retries:
                        await self._sleep(self._backoff * attempt)
                        continue
                    return BatchResult(ok=False, phones=phones, attempts=attempt,
                                       error=f"Provider unreachable ({type(exc).__name__})")
                except httpx.TimeoutException as exc:
                    # Read/write timeout: Beem may have accepted the batch. Never retried (duplicate risk).
                    return BatchResult(ok=False, phones=phones, attempts=attempt,
                                       error=f"Provider timeout, outcome unknown ({type(exc).__name__}); not retried")
                except httpx.HTTPError as exc:
                    return BatchResult(ok=False, phones=phones, attempts=attempt,
                                       error=f"Provider request failed ({type(exc).__name__})")

                if response.status_code in RETRY_STATUSES and attempt <= self._retries:
                    await self._sleep(self._backoff * attempt)
                    continue
                return self._parse_send(response, phones, attempt)

    @staticmethod
    def _parse_send(response: httpx.Response, phones: Sequence[str], attempts: int) -> BatchResult:
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        code = body.get("code")
        if response.status_code == 200 and body.get("successful") is True and code in (100, "100"):
            return BatchResult(
                ok=True, phones=phones, request_id=str(body.get("request_id")) if body.get("request_id") is not None else None,
                valid=int(body.get("valid") or 0), invalid=int(body.get("invalid") or 0),
                http_status=200, attempts=attempts,
            )
        message = body.get("message") or body.get("error") or response.reason_phrase or "error"
        detail = f"HTTP {response.status_code}" + (f" code {code}" if code is not None else "") + f": {message}"
        return BatchResult(ok=False, phones=phones, error=detail[:500], http_status=response.status_code,
                           attempts=attempts)

    async def get_balance(self) -> dict:
        if self.dry_run:
            return {"credit_balance": None, "dry_run": True}
        self.ensure_configured()
        try:
            async with self._http() as http:
                self.network_calls += 1
                response = await http.get(BALANCE_PATH)
        except httpx.HTTPError as exc:
            raise BeemUnavailable(f"Provider unreachable ({type(exc).__name__})") from exc
        if response.status_code != 200:
            raise BeemUnavailable(f"Provider answered HTTP {response.status_code}")
        try:
            data = response.json().get("data") or {}
        except (ValueError, AttributeError) as exc:
            raise BeemUnavailable("Provider returned an unreadable balance") from exc
        return {"credit_balance": data.get("credit_balance"), "dry_run": False}


def get_beem_client() -> BeemClient:
    """FastAPI dependency; tests override it with a client on httpx.MockTransport."""
    return BeemClient.from_env()
