from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.email_delivery import send_identity_code


@pytest.mark.parametrize("security", ["starttls", "implicit"])
def test_smtp_requires_tls_before_authentication_and_sends_one_code(monkeypatch, security):
    transport = MagicMock()
    transport.__enter__.return_value = transport
    target = "SMTP" if security == "starttls" else "SMTP_SSL"
    factory = MagicMock(return_value=transport)
    monkeypatch.setattr(f"app.email_delivery.smtplib.{target}", factory)
    settings = Settings(
        smtp_host="relay.example.test", smtp_sender="team@example.test",
        smtp_username="user", smtp_password="synthetic", smtp_security=security,
    )
    send_identity_code(settings, "verify_email", "person@example.test", "synthetic-code")
    names = [entry[0] for entry in transport.method_calls]
    assert names == (["starttls"] if security == "starttls" else []) + ["login", "send_message"]
    assert "synthetic-code" in transport.send_message.call_args.args[0].get_content()
    assert factory.call_args.kwargs["timeout"] == 5


@pytest.mark.parametrize("options", [
    {"recovery_webhook_url": "http://relay.example.test"},
    {"recovery_webhook_url": "https://relay.example.test", "smtp_host": "smtp.example.test",
     "smtp_sender": "team@example.test"},
    {"smtp_host": "smtp.example.test"},
    {"smtp_username": "test"},
])
def test_invalid_delivery_settings_fail_before_startup(options):
    with pytest.raises(ValidationError):
        Settings(**options)
