import httpx
import pytest

from ai_dash.delivery import Telegram, flush


@pytest.mark.parametrize(
    ("error_type", "success_attempt"),
    [
        (httpx.ConnectError, 2),
        (httpx.ConnectError, 3),
        (httpx.ConnectTimeout, 2),
        (httpx.ConnectTimeout, 3),
        (httpx.PoolTimeout, 2),
        (httpx.PoolTimeout, 3),
    ],
)
def test_telegram_retries_connect_failures(monkeypatch, error_type, success_attempt):
    calls = []
    delays = []

    def post(*args, **kwargs):
        calls.append(None)
        if len(calls) < success_attempt:
            raise error_type("https://api.telegram.org/botSECRET/sendMessage")
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    monkeypatch.setattr("ai_dash.delivery.httpx.post", post)
    monkeypatch.setattr("ai_dash.delivery.random.uniform", lambda low, high: (low + high) / 2)
    monkeypatch.setattr("ai_dash.delivery.time.sleep", delays.append)

    assert Telegram("SECRET").call("sendMessage", {}) == {"message_id": 1}
    assert len(calls) == success_attempt
    expected_delays = [2.0] if success_attempt == 2 else [2.0, 4.0]
    assert delays == expected_delays


@pytest.mark.parametrize("error_type", [httpx.ConnectError, httpx.ConnectTimeout])
def test_telegram_connect_retries_are_bounded_and_sanitized(monkeypatch, caplog, error_type):
    calls = []
    delays = []

    def post(*args, **kwargs):
        calls.append(None)
        raise error_type("https://api.telegram.org/botSECRET/sendMessage")

    monkeypatch.setattr("ai_dash.delivery.httpx.post", post)
    monkeypatch.setattr("ai_dash.delivery.random.uniform", lambda low, high: (low + high) / 2)
    monkeypatch.setattr("ai_dash.delivery.time.sleep", delays.append)

    with pytest.raises(RuntimeError, match="transport") as exc:
        Telegram("SECRET").call("sendMessage", {})
    assert len(calls) == 3
    assert delays == [2.0, 4.0]
    assert "SECRET" not in str(exc.value)
    assert "SECRET" not in caplog.text


@pytest.mark.parametrize(
    "error_type",
    [
        httpx.ReadTimeout,
        httpx.WriteTimeout,
        httpx.RemoteProtocolError,
        httpx.ReadError,
        httpx.WriteError,
    ],
)
def test_telegram_does_not_retry_after_send_may_have_started(monkeypatch, error_type):
    calls = []
    statuses = []

    class Store:
        def pending(self):
            return [("run", 0, "body", "pending", "@channel")]

        def mark(self, run_id, part, state, message_id=None):
            statuses.append(state)

    def post(*args, **kwargs):
        calls.append(None)
        raise error_type("https://api.telegram.org/botSECRET/sendMessage")

    monkeypatch.setattr("ai_dash.delivery.httpx.post", post)

    with pytest.raises(RuntimeError, match="uncertain") as exc:
        flush(Store(), Telegram("SECRET"), "@channel")
    assert len(calls) == 1
    assert statuses == ["sending"]
    assert "SECRET" not in str(exc.value)


def test_telegram_429_keeps_retry_after_path(monkeypatch):
    responses = iter(
        [
            httpx.Response(
                429,
                json={
                    "ok": False,
                    "error_code": 429,
                    "parameters": {"retry_after": 9},
                },
            ),
            httpx.Response(200, json={"ok": True, "result": {"message_id": 1}}),
        ]
    )
    calls = []
    delays = []

    monkeypatch.setattr(
        "ai_dash.delivery.httpx.post",
        lambda *args, **kwargs: (calls.append(None), next(responses))[1],
    )
    monkeypatch.setattr("ai_dash.delivery.time.sleep", delays.append)

    class Store:
        state = "pending"

        def pending(self):
            return [("run", 0, "body", self.state, "@channel")]

        def mark(self, run_id, part, state, message_id=None):
            self.state = state

    assert flush(Store(), Telegram("SECRET"), "@channel") == 1
    assert len(calls) == 2
    assert delays == [9, 1]
