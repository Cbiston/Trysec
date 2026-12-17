import importlib.util
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).parents[1]
HARNESS = ROOT / "harness" / "account-session"
spec = importlib.util.spec_from_file_location("account_session_server", HARNESS / "server.py")
server = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = server
spec.loader.exec_module(server)


class FakeResponse:
    status = 200
    headers = {"Content-Type": "application/json", "Request-Id": "req_mock"}

    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body


def test_account_session_request_targets_d_and_only_balances(monkeypatch, tmp_path):
    captured = {}
    body = b'{"id":"as_mock","client_secret":"acs_test_secret"}'

    def fake_require(root, name):
        assert name == "STRIPE_SECRET_KEY"
        return "sk_test_server_only"

    def opener(request):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["pairs"] = server.urllib.parse.parse_qsl(request.data.decode(), keep_blank_values=True)
        return FakeResponse(body)

    monkeypatch.setattr(server.credentials, "require", fake_require)
    monkeypatch.setattr(server, "EVIDENCE_DIR", tmp_path)
    result = server.create_account_session(opener)

    assert captured["url"] == server.ACCOUNT_SESSION_URL
    assert server.ACCOUNT_SESSION_PAIRS == [("account", "acct_example_connected_d"), ("components[balances][enabled]", "true")]
    assert captured["pairs"] == server.ACCOUNT_SESSION_PAIRS
    assert result == {"client_secret": "acs_test_secret"}
    assert captured["headers"]["Content-type"] == "application/x-www-form-urlencoded"
    assert captured["headers"]["Authorization"] == "Bearer sk_test_server_only"


def test_browser_response_and_evidence_boundaries():
    app = (HARNESS / "src" / "app.js").read_text()
    html = (HARNESS / "public" / "index.html").read_text()
    server_text = (HARNESS / "server.py").read_text()

    assert 'return {"client_secret": client_secret}' in server_text
    assert '"client_secret": client_secret' in server_text
    assert "STRIPE_SECRET_KEY" not in app
    assert "STRIPE_SECRET_KEY" not in html
    assert 'console.log(`[account-session] ${message}`)' in app
    assert not re.search(r"console\.log\([^\n]*client_secret", app)
    assert 'create("balances")' in app
    assert "setOnLoaderStart" in app
    assert "setOnLoadError" in app
    assert "appendChild(balances)" in app
    assert "balances.isConnected" in app
    assert "#balances" in html
    assert "min-height" in html
    assert 'create("payments")' not in app
    assert 'create("payouts")' not in app
    assert 'create("account-management")' not in app
    assert 'create("disputes")' not in app
    assert app.count("stripeConnectInstance.create(") == 1
    assert not re.search(r"\b(capture|refund|cancel|confirm|createPayment)\b", app)
    assert "serviceWorker" not in app


def test_full_response_is_preserved_locally_but_not_returned_to_browser(monkeypatch, tmp_path):
    body = b'{"id":"as_mock","client_secret":"acs_test_secret","unusual":{"nested":true}}'

    monkeypatch.setattr(server.credentials, "require", lambda root, name: "sk_test_server_only")
    monkeypatch.setattr(server, "EVIDENCE_DIR", tmp_path)
    result = server.create_account_session(lambda request: FakeResponse(body))

    assert result == {"client_secret": "acs_test_secret"}
    raw_files = list(tmp_path.glob("*.raw"))
    metadata_files = list(tmp_path.glob("*.json"))
    assert len(raw_files) == 1
    assert raw_files[0].read_bytes() == body
    metadata = json.loads(metadata_files[0].read_text())
    assert metadata["status"] == 200
    assert "unusual" not in json.dumps(result)



