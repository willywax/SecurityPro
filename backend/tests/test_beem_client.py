"""Offline Beem client tests: every request goes to httpx.MockTransport, never the network."""
import asyncio
import json

import httpx
import pytest

from services.beem import BeemClient, BeemUnavailable, SmsNotConfigured


async def _no_sleep(_seconds):
    return None


def make_client(handler, **kwargs):
    calls = []

    def recording(request):
        calls.append(request)
        return handler(request, len(calls))

    client = BeemClient("key", "secret", "OPSYS", dry_run=False, transport=httpx.MockTransport(recording),
                        sleep=_no_sleep, **kwargs)
    return client, calls


def ok_response(request, _n):
    body = json.loads(request.content)
    return httpx.Response(200, json={
        "successful": True, "request_id": "req-1", "code": 100, "message": "Message Submitted Successfully",
        "valid": len(body["recipients"]), "invalid": 0, "duplicates": 0, "opted_out": 0,
        "total_validated": len(body["recipients"]),
    })


def run(coro):
    return asyncio.run(coro)


def test_payload_and_auth_match_beem_docs():
    client, calls = make_client(ok_response)
    [result] = run(client.send("Hello", ["255712345678", "255754000000"]))
    assert result.ok and result.request_id == "req-1" and result.valid == 2
    request = calls[0]
    assert request.method == "POST" and request.url.path == "/v1/send"
    assert request.headers["authorization"].startswith("Basic ")
    body = json.loads(request.content)
    assert body == {
        "source_addr": "OPSYS", "message": "Hello", "encoding": 0, "schedule_time": "",
        "recipients": [{"recipient_id": 1, "dest_addr": "255712345678"},
                       {"recipient_id": 2, "dest_addr": "255754000000"}],
    }


def test_dry_run_sends_nothing():
    def explode(request, _n):
        raise AssertionError("network call in dry-run")

    client = BeemClient(None, None, None, dry_run=True, transport=httpx.MockTransport(lambda r: explode(r, 0)))
    results = run(client.send("Hi", ["255712345678"] * 3))
    assert len(results) == 1 and results[0].ok and results[0].dry_run
    assert results[0].request_id.startswith("dryrun-")
    assert client.network_calls == 0
    assert run(client.get_balance()) == {"credit_balance": None, "dry_run": True}
    assert client.network_calls == 0


def test_batches_split_at_provider_maximum():
    client, calls = make_client(ok_response, max_batch=1000)
    phones = [f"2557{i:08d}" for i in range(2500)]
    results = run(client.send("Hi", phones))
    assert [len(json.loads(c.content)["recipients"]) for c in calls] == [1000, 1000, 500]
    assert all(r.ok for r in results)
    assert json.loads(calls[1].content)["recipients"][0]["recipient_id"] == 1  # ids restart per request


def test_4xx_is_not_retried():
    client, calls = make_client(lambda r, n: httpx.Response(400, json={"code": 111, "message": "Invalid Sender ID"}))
    [result] = run(client.send("Hi", ["255712345678"]))
    assert not result.ok and len(calls) == 1
    assert "111" in result.error and "Invalid Sender ID" in result.error
    assert "secret" not in result.error and "key" not in result.error


def test_401_is_not_retried():
    client, calls = make_client(lambda r, n: httpx.Response(401, json={"code": 120, "message": "Invalid Authentication Parameters"}))
    [result] = run(client.send("Hi", ["255712345678"]))
    assert not result.ok and len(calls) == 1 and result.http_status == 401


def test_503_is_retried_then_succeeds():
    client, calls = make_client(lambda r, n: httpx.Response(503) if n < 3 else ok_response(r, n))
    [result] = run(client.send("Hi", ["255712345678"]))
    assert result.ok and len(calls) == 3


def test_5xx_gives_up_after_retries():
    client, calls = make_client(lambda r, n: httpx.Response(502), retries=2)
    [result] = run(client.send("Hi", ["255712345678"]))
    assert not result.ok and len(calls) == 3 and "502" in result.error


def test_connect_timeout_is_retried():
    def handler(request, n):
        if n == 1:
            raise httpx.ConnectTimeout("connect", request=request)
        return ok_response(request, n)

    client, calls = make_client(handler)
    [result] = run(client.send("Hi", ["255712345678"]))
    assert result.ok and len(calls) == 2


def test_read_timeout_is_not_retried():
    def handler(request, n):
        raise httpx.ReadTimeout("read", request=request)

    client, calls = make_client(handler)
    [result] = run(client.send("Hi", ["255712345678"]))
    assert not result.ok and len(calls) == 1 and "outcome unknown" in result.error


def test_200_with_error_code_is_failure():
    client, calls = make_client(lambda r, n: httpx.Response(200, json={"successful": False, "code": 102, "message": "Insufficient balance"}))
    [result] = run(client.send("Hi", ["255712345678"]))
    assert not result.ok and "102" in result.error and len(calls) == 1


def test_live_mode_without_credentials_refuses():
    client = BeemClient(None, None, None, dry_run=False)
    assert not client.configured
    with pytest.raises(SmsNotConfigured):
        run(client.send("Hi", ["255712345678"]))


def test_balance_reads_credit_balance():
    client, calls = make_client(lambda r, n: httpx.Response(200, json={"data": {"credit_balance": 1234.5}}))
    assert run(client.get_balance()) == {"credit_balance": 1234.5, "dry_run": False}
    assert calls[0].url.path == "/public/v1/vendors/balance"


def test_balance_error_raises():
    client, _ = make_client(lambda r, n: httpx.Response(401, json={"code": 120}))
    with pytest.raises(BeemUnavailable):
        run(client.get_balance())


def test_env_dry_run_default(monkeypatch):
    from services.beem import env_dry_run, env_max_recipients
    monkeypatch.delenv("SMS_DRY_RUN", raising=False)
    assert env_dry_run() is True
    for value, expected in [("false", False), ("FALSE", False), ("0", True), ("no", True), ("true", True)]:
        monkeypatch.setenv("SMS_DRY_RUN", value)
        assert env_dry_run() is expected
    monkeypatch.delenv("SMS_MAX_RECIPIENTS", raising=False)
    assert env_max_recipients() == 1000
    monkeypatch.setenv("SMS_MAX_RECIPIENTS", "abc")
    assert env_max_recipients() == 1000
