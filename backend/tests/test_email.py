"""Tests for transactional email.

WHAT THESE TESTS ARE FOR. Email content is the one place in this system where a
security control is made of words, and words are not type-checked. Three properties
matter and none of them shows up in a "did it send" test:

  * A RESET EMAIL MUST NOT CONFIRM THAT AN ACCOUNT EXISTS. `AUTHENTICATION.md` §9.1
    spends the whole endpoint refusing to disclose that; a message opening "Hello
    Priya" hands it back to anyone with momentary mailbox access.
  * A CONFIRMATION EMAIL EXISTS TO BE NOTICED. §7.3 requires the timestamp and
    source IP "so an unauthorized change is visible to the owner". Without them it
    is decoration.
  * A SUSPENSION NOTICE MUST NOT QUOTE THE INTERNAL NOTE. §10.3 records it for
    administrators, and it may name a complainant.

Plus the transport rules: links come from configuration and never from a request
header, and no header value may carry a line break.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.config.settings import get_settings
from app.core import mailer
from app.core.mailer import EmailDeliveryError, Message
from app.services import email as content

MOMENT = datetime(2026, 8, 6, 14, 32, tzinfo=UTC)


# ── Reset email — AUTHENTICATION.md §9.1 ──────────────────────────────


class TestPasswordResetEmail:
    def test_it_carries_a_working_link_built_from_configuration(self) -> None:
        """NOT FROM THE REQUEST. A reset link assembled from a caller-supplied
        `Host` header is a redirect to an attacker's site carrying a live
        credential — the classic host-header attack on exactly this flow."""
        message = content.password_reset(to="priya@example.com", token="prt_abc123")
        base = get_settings().FRONTEND_BASE_URL.rstrip("/")

        assert f"{base}/reset-password?token=prt_abc123" in message.text
        assert f"{base}/reset-password?token=prt_abc123" in message.html

    def test_it_does_not_name_the_account(self) -> None:
        """§9.1 — THE PROPERTY THE WHOLE FLOW PROTECTS.

        The endpoint refuses to say whether an address is registered. A greeting
        that used the display name would disclose it to anyone who gained momentary
        access to the mailbox — or to whoever the message was forwarded to.
        """
        message = content.password_reset(to="priya@example.com", token="prt_abc")

        for body in (message.text, message.html):
            assert "priya@example.com" not in body
            assert "Hello" not in body
            assert "Hi " not in body

    def test_it_tells_a_reader_who_did_not_request_it_what_to_do(self) -> None:
        """That sentence is the detection control — it is how a user learns that
        someone else is trying to take the account."""
        message = content.password_reset(to="priya@example.com", token="prt_abc")
        assert "did not ask for this" in message.text.lower()

    def test_it_states_the_expiry(self) -> None:
        """A link with no stated lifetime is a link a user tries an hour later and
        reports as broken."""
        message = content.password_reset(to="priya@example.com", token="prt_abc")
        assert "30 minutes" in message.text
        assert "once" in message.text

    def test_the_token_is_url_encoded(self) -> None:
        """`token_urlsafe` output needs no encoding today, which is exactly why a
        link built by concatenation would go unnoticed until the token format
        changed and links started truncating at a `+`."""
        message = content.password_reset(to="a@b.com", token="tok+with/reserved chars")
        assert "tok+with/reserved chars" not in message.text
        assert "%2B" in message.text or "%20" in message.text


# ── Confirmations — users.md §7.3, AUTHENTICATION.md §9.3 ─────────────


class TestConfirmationEmails:
    def test_a_password_change_carries_the_timestamp_and_ip(self) -> None:
        """§7.3 — "so an unauthorized change is visible to the owner". Without
        these two facts the message cannot answer "was that me?"."""
        message = content.password_changed(
            to="priya@example.com", changed_at=MOMENT, ip_address="203.0.113.42"
        )

        assert "203.0.113.42" in message.text
        assert "06 August 2026" in message.text
        assert "14:32 UTC" in message.text

    def test_the_timestamp_is_labelled_utc(self) -> None:
        """Rendering in an unstated zone means a user comparing against their own
        memory is comparing against an unknown offset — which is how a legitimate
        change gets reported as a compromise."""
        message = content.password_changed(to="a@b.com", changed_at=MOMENT, ip_address=None)
        assert "UTC" in message.text

    def test_a_missing_ip_is_said_rather_than_left_blank(self) -> None:
        message = content.password_changed(to="a@b.com", changed_at=MOMENT, ip_address=None)
        assert "unknown address" in message.text

    def test_it_tells_the_user_what_to_do_if_it_was_not_them(self) -> None:
        message = content.password_changed(
            to="a@b.com", changed_at=MOMENT, ip_address="203.0.113.42"
        )
        assert "not you" in message.text.lower()
        assert "reset your password" in message.text.lower()

    def test_reset_and_change_are_different_messages(self) -> None:
        """They describe different events to a reader deciding whether to panic: a
        change was made by someone holding the old password, a reset by someone
        holding this mailbox. Those imply different things about what an attacker
        already has."""
        changed = content.password_changed(to="a@b.com", changed_at=MOMENT, ip_address="1.2.3.4")
        reset = content.password_reset_completed(
            to="a@b.com", completed_at=MOMENT, ip_address="1.2.3.4"
        )

        assert changed.subject != reset.subject
        assert "mailbox" in reset.text.lower(), "the reset notice must name the real risk"

    def test_no_confirmation_contains_a_credential(self) -> None:
        for message in (
            content.password_changed(to="a@b.com", changed_at=MOMENT, ip_address="1.2.3.4"),
            content.password_reset_completed(
                to="a@b.com", completed_at=MOMENT, ip_address="1.2.3.4"
            ),
        ):
            for word in ("token", "prt_", "password:", "Bearer"):
                assert word not in message.text, word


# ── Suspension — users.md §10.4 ───────────────────────────────────────


class TestSuspensionEmail:
    def test_it_carries_the_reason_code(self) -> None:
        message = content.account_suspended(to="a@b.com", reason="terms_violation")
        assert "terms violation" in message.text

    def test_it_says_what_survives(self) -> None:
        """A suspension notice that does not say the data is preserved reads as a
        deletion notice, and the support ticket writes itself."""
        message = content.account_suspended(to="a@b.com", reason="terms_violation")
        assert "preserved" in message.text.lower()


# ── Composition and transport ─────────────────────────────────────────


class TestComposition:
    def test_every_message_has_a_text_and_an_html_body(self) -> None:
        """A missing text/plain alternative is one of the strongest spam signals a
        filter looks at — which for a password-reset mail means the user never
        sees it."""
        messages = [
            content.password_reset(to="a@b.com", token="t"),
            content.password_changed(to="a@b.com", changed_at=MOMENT, ip_address="1.2.3.4"),
            content.password_reset_completed(
                to="a@b.com", completed_at=MOMENT, ip_address="1.2.3.4"
            ),
            content.account_suspended(to="a@b.com", reason="terms_violation"),
        ]
        for message in messages:
            assert message.text.strip()
            assert message.html.strip()
            assert message.subject.strip()

    def test_html_values_are_escaped(self) -> None:
        """The IP and reason reach the HTML body. Neither is user-controlled today,
        which is precisely why an unescaped interpolation would survive review and
        then survive the day one of them becomes user-controlled."""
        message = content.account_suspended(to="a@b.com", reason="<script>alert(1)</script>")
        assert "<script>" not in message.html
        assert "&lt;script&gt;" in message.html

    def test_the_composed_message_is_multipart(self) -> None:
        composed = mailer.build(
            Message(to="a@b.com", subject="S", text="T", html="<p>H</p>"), get_settings()
        )
        assert composed["To"] == "a@b.com"
        assert composed["Subject"] == "S"
        assert composed.is_multipart()
        assert composed["Auto-Submitted"] == "auto-generated"

    def test_a_newline_in_a_header_is_refused(self) -> None:
        """THE HEADER-INJECTION GUARD. A recipient carrying `\\r\\n` appends
        arbitrary headers — `Bcc:` being the obvious one — to a message this system
        composed. Nothing user-controlled reaches a header today; this is here
        because "should never" is not a control.
        """
        with pytest.raises(EmailDeliveryError, match="line break"):
            mailer.build(
                Message(to="a@b.com\nBcc: attacker@evil.com", subject="S", text="T", html="H"),
                get_settings(),
            )

        with pytest.raises(EmailDeliveryError, match="line break"):
            mailer.build(
                Message(to="a@b.com", subject="S\r\nBcc: x@y.z", text="T", html="H"),
                get_settings(),
            )


class TestTransport:
    def test_disabled_email_is_not_sent_and_is_not_an_error(self) -> None:
        """`EMAIL_ENABLED=false` returns `False`. A half-configured mailer that
        raised on every password reset would look like an outage; one that plainly
        is not sending looks like what it is."""
        assert get_settings().EMAIL_ENABLED is False
        assert mailer.send(Message(to="a@b.com", subject="S", text="T", html="H")) is False

    def test_a_transport_failure_raises_rather_than_returning_false(self, monkeypatch) -> None:
        """The two need opposite handling: `False` is the configured state, an
        exception is worth retrying. Collapsing them would make a provider outage
        indistinguishable from email being switched off."""
        settings = get_settings()
        monkeypatch.setattr(settings, "EMAIL_ENABLED", True)
        monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
        # Nothing listens here, so the connection is refused.
        monkeypatch.setattr(settings, "SMTP_PORT", 1)
        monkeypatch.setattr(settings, "SMTP_TIMEOUT_SECONDS", 1)

        with pytest.raises(EmailDeliveryError):
            mailer.send(Message(to="a@b.com", subject="S", text="T", html="H"))

    def test_queueing_never_raises(self, monkeypatch) -> None:
        """A broker outage must not turn "your password was changed" into "your
        password change failed" — the password HAS changed by the time this is
        called, so an exception would report a state the database disagrees with.
        """
        from app.workers.tasks import email as tasks

        def explode(**_kwargs):
            raise RuntimeError("broker is down")

        monkeypatch.setattr(tasks.send_email, "apply_async", explode)
        tasks.queue(Message(to="a@b.com", subject="S", text="T", html="H"))

    def test_the_task_is_routed_to_its_own_queue(self) -> None:
        """A mail task on the scan queue occupies a worker sized for thirty-second
        HTTP work, and makes "is mail flowing" unanswerable from queue depth."""
        from app.workers.celery_app import celery_app
        from app.workers.tasks.email import send_email

        assert send_email.name == "app.workers.tasks.email.send"
        assert celery_app.conf.task_routes["app.workers.tasks.email.*"] == {"queue": "emails"}


# ── The flows that send ───────────────────────────────────────────────


class TestFlowsQueueMail:
    """That the right message is queued at the right moment.

    THE QUEUE IS PATCHED, NOT THE MAILER. Patching `send` would leave the Celery
    call in the path, which needs a broker; patching `queue` captures exactly what
    the flow decided to send, which is the thing under test.
    """

    @pytest.fixture
    def outbox(self, monkeypatch) -> list[Message]:
        sent: list[Message] = []
        monkeypatch.setattr(
            "app.services.auth.email_tasks.queue",
            lambda message, **_kwargs: sent.append(message),
        )
        monkeypatch.setattr(
            "app.services.admin.email_tasks.queue",
            lambda message, **_kwargs: sent.append(message),
        )
        return sent

    @pytest.mark.requires_db
    def test_forgot_password_queues_the_link(self, client, outbox) -> None:
        import uuid

        address = f"mail-{uuid.uuid4().hex[:10]}@example.com"
        client.post(
            "/api/v1/auth/register",
            json={
                "email": address,
                "password": "correct horse battery staple",
                "display_name": "Mail Tester",
                "accepted_terms": True,
            },
        )

        response = client.post("/api/v1/auth/password/forgot", json={"email": address})
        assert response.status_code == 202

        assert len(outbox) == 1
        assert outbox[0].to == address
        assert "reset-password?token=" in outbox[0].text

    @pytest.mark.requires_db
    def test_an_unknown_address_queues_nothing(self, client, outbox) -> None:
        """The response is identical either way (§9.1) — but sending to an address
        with no account would be mail-bombing a stranger."""
        import uuid

        response = client.post(
            "/api/v1/auth/password/forgot",
            json={"email": f"nobody-{uuid.uuid4().hex[:8]}@example.com"},
        )
        assert response.status_code == 202
        assert outbox == []

    @pytest.mark.requires_db
    def test_changing_a_password_queues_the_confirmation(self, client, outbox) -> None:
        import uuid

        address = f"mail-{uuid.uuid4().hex[:10]}@example.com"
        password = "correct horse battery staple"
        client.post(
            "/api/v1/auth/register",
            json={
                "email": address,
                "password": password,
                "display_name": "Mail Tester",
                "accepted_terms": True,
            },
        )
        token = client.post(
            "/api/v1/auth/login", json={"email": address, "password": password}
        ).json()["access_token"]

        response = client.post(
            "/api/v1/users/me/password",
            headers={"Authorization": f"Bearer {token}"},
            json={"current_password": password, "new_password": "a different passphrase 42"},
        )
        assert response.status_code == 200, response.text

        assert len(outbox) == 1
        assert "was changed" in outbox[0].subject
