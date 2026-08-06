"""Tests for `/profile` — docs/04_API/profile.md §5–§7.

WHAT THESE TESTS ARE FOR. The merge semantics in §6.2 are the kind of logic that
looks obviously correct and is obviously wrong once: the difference between "the
client omitted `first_name`" and "the client sent `first_name: null`" is invisible
in a passing happy-path test and destroys user data in production. Most of the
file is that distinction, from several angles.

The rest pins the three places where the wire contract and the stored column
disagree — `font_scale` in percent, `accent_color` as a name, the four renamed
notification and accessibility fields — because a conversion that exists in one
direction only is a bug that a round-trip test finds and a unit test does not.
"""

from __future__ import annotations

import uuid

import pytest

from app.services.profile import FIELD_MAP, GROUP_DEFAULTS, ProfileService

GOOD_PASSWORD = "correct horse battery staple"

pytestmark = pytest.mark.requires_db


# ── Helpers ───────────────────────────────────────────────────────────


def _register_and_login(client) -> dict[str, str]:
    address = f"prof-{uuid.uuid4().hex[:12]}@example.com"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": address,
            "password": GOOD_PASSWORD,
            "display_name": "Profile Tester",
            "accepted_terms": True,
        },
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": address, "password": GOOD_PASSWORD}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ── Read ──────────────────────────────────────────────────────────────


class TestRead:
    def test_returns_every_group_and_every_field(self, client) -> None:
        """§269 — the always-present guarantee the frontend binds to.

        Checked against `FIELD_MAP` rather than a hand-written list, so adding a
        field to the schema without serializing it fails here instead of
        producing a response the frontend has to guard.
        """
        headers = _register_and_login(client)
        response = client.get("/api/v1/profile", headers=headers)

        assert response.status_code == 200, response.text
        body = response.json()
        for group, fields in FIELD_MAP.items():
            assert group in body, f"§269 requires the {group} group"
            for api_field in fields:
                assert api_field in body[group], f"§269 requires {group}.{api_field}"

    def test_defaults_match_the_documented_defaults(self, client) -> None:
        """§3.2's default column, for a profile nobody has edited.

        `default_report_format` is excluded: §154 documents `pdf` and the column's
        server_default is `html`, so a NEW profile legitimately reads `html`.
        `POST /profile/reset` is what produces the documented default — see
        `test_reset_writes_documented_defaults_not_column_defaults`.
        """
        headers = _register_and_login(client)
        body = client.get("/api/v1/profile", headers=headers).json()

        for group, defaults in GROUP_DEFAULTS.items():
            for api_field, expected in defaults.items():
                if api_field == "default_report_format":
                    continue
                assert body[group][api_field] == expected, f"{group}.{api_field}"

    def test_font_scale_is_a_wire_ratio_not_a_percent(self, client) -> None:
        """§201 — `0.875–1.5`. The column stores 100; the API must not."""
        headers = _register_and_login(client)
        body = client.get("/api/v1/profile", headers=headers).json()
        assert body["accessibility"]["font_scale"] == 1.0

    def test_sends_no_store(self, client) -> None:
        """§252. A profile carries a name, a job title and an employer."""
        headers = _register_and_login(client)
        response = client.get("/api/v1/profile", headers=headers)
        assert response.headers["cache-control"] == "no-store"

    def test_requires_authentication(self, client) -> None:
        assert client.get("/api/v1/profile").status_code == 401


# ── Merge semantics — §6.2 ────────────────────────────────────────────


class TestMergeSemantics:
    def test_an_omitted_group_changes_nothing(self, client) -> None:
        """§310 — the row of the table that protects the most data."""
        headers = _register_and_login(client)
        client.patch(
            "/api/v1/profile",
            headers=headers,
            json={"identity": {"first_name": "Ada", "last_name": "Lovelace"}},
        )

        # A later request touches only appearance.
        body = client.patch(
            "/api/v1/profile", headers=headers, json={"appearance": {"theme": "dark"}}
        ).json()

        assert body["appearance"]["theme"] == "dark"
        assert body["identity"]["first_name"] == "Ada", "identity was not in the request"
        assert body["identity"]["last_name"] == "Lovelace"

    def test_an_omitted_field_within_a_supplied_group_changes_nothing(self, client) -> None:
        """§309 — field-level, not group-level, merge.

        THIS IS THE TEST THAT DISTINGUISHES `model_fields_set` FROM READING VALUES.
        Under a naive implementation, sending `{"identity": {"first_name": "Grace"}}`
        writes `None` over `last_name` because the unset field's value IS `None`.
        """
        headers = _register_and_login(client)
        client.patch(
            "/api/v1/profile",
            headers=headers,
            json={"identity": {"first_name": "Ada", "last_name": "Lovelace"}},
        )

        body = client.patch(
            "/api/v1/profile", headers=headers, json={"identity": {"first_name": "Grace"}}
        ).json()

        assert body["identity"]["first_name"] == "Grace"
        assert body["identity"]["last_name"] == "Lovelace", (
            "an omitted field must not be cleared — §309"
        )

    def test_an_explicit_null_clears_a_nullable_field(self, client) -> None:
        """§311 — the other half of the distinction above."""
        headers = _register_and_login(client)
        client.patch(
            "/api/v1/profile", headers=headers, json={"identity": {"job_title": "Analyst"}}
        )

        body = client.patch(
            "/api/v1/profile", headers=headers, json={"identity": {"job_title": None}}
        ).json()

        assert body["identity"]["job_title"] is None

    def test_the_documented_example_changes_exactly_three_fields(self, client) -> None:
        """§314, verbatim: timezone, date_format and theme change; the six named
        neighbours do not."""
        headers = _register_and_login(client)
        before = client.get("/api/v1/profile", headers=headers).json()

        body = client.patch(
            "/api/v1/profile",
            headers=headers,
            json={
                "localization": {"timezone": "Europe/Berlin", "date_format": "dd/MM/yyyy"},
                "appearance": {"theme": "dark"},
            },
        ).json()

        assert body["localization"]["timezone"] == "Europe/Berlin"
        assert body["localization"]["date_format"] == "dd/MM/yyyy"
        assert body["appearance"]["theme"] == "dark"

        for group, field in (
            ("localization", "language"),
            ("localization", "time_format"),
            ("localization", "first_day_of_week"),
            ("appearance", "accent_color"),
            ("appearance", "table_density"),
            ("appearance", "sidebar_collapsed"),
        ):
            assert body[group][field] == before[group][field], f"§314: {group}.{field}"

    def test_an_empty_body_is_a_no_op_and_does_not_bump_the_etag(self, client) -> None:
        """A PATCH that changes nothing must not report a modification.

        The ETag derives from `updated_at`, so writing anyway would invalidate
        every client's cached validator and claim a change that did not happen.
        """
        headers = _register_and_login(client)
        first = client.get("/api/v1/profile", headers=headers)

        second = client.patch("/api/v1/profile", headers=headers, json={})

        assert second.status_code == 200
        assert second.headers["etag"] == first.headers["etag"]

    def test_returns_the_full_resource(self, client) -> None:
        """§353 — so a client can replace local state without a follow-up read."""
        headers = _register_and_login(client)
        body = client.patch(
            "/api/v1/profile", headers=headers, json={"appearance": {"theme": "light"}}
        ).json()
        assert set(FIELD_MAP) <= set(body)


# ── Validation ────────────────────────────────────────────────────────


class TestValidation:
    def test_rejects_a_utc_offset_as_a_timezone(self, client) -> None:
        """§140 — an offset cannot represent daylight-saving transitions."""
        headers = _register_and_login(client)
        response = client.patch(
            "/api/v1/profile", headers=headers, json={"localization": {"timezone": "+05:30"}}
        )
        assert response.status_code == 422

    def test_accepts_a_real_iana_zone(self, client) -> None:
        headers = _register_and_login(client)
        response = client.patch(
            "/api/v1/profile",
            headers=headers,
            json={"localization": {"timezone": "Asia/Kolkata"}},
        )
        assert response.status_code == 200, response.text

    def test_rejects_an_off_step_font_scale(self, client) -> None:
        """§201 — `in steps of 0.125`. 1.3 is in range and not on a step.

        Rejected rather than rounded: snapping to 1.25 would leave the client
        holding a value the server does not have, and the next GET would
        contradict the 200 it just received.
        """
        headers = _register_and_login(client)
        response = client.patch(
            "/api/v1/profile", headers=headers, json={"accessibility": {"font_scale": 1.3}}
        )
        assert response.status_code == 422

    def test_rejects_a_font_scale_above_the_maximum(self, client) -> None:
        headers = _register_and_login(client)
        response = client.patch(
            "/api/v1/profile", headers=headers, json={"accessibility": {"font_scale": 2.5}}
        )
        assert response.status_code == 422

    def test_rejects_a_non_https_avatar(self, client) -> None:
        """§124. A `javascript:` URL here is stored XSS with a storage layer."""
        headers = _register_and_login(client)
        for candidate in ("http://cdn.example.com/a.png", "javascript:alert(1)"):
            response = client.patch(
                "/api/v1/profile", headers=headers, json={"identity": {"avatar_url": candidate}}
            )
            assert response.status_code == 422, candidate

    def test_rejects_html_in_an_identity_field(self, client) -> None:
        """§121. Defence in depth — output encoding is still the real control."""
        headers = _register_and_login(client)
        response = client.patch(
            "/api/v1/profile",
            headers=headers,
            json={"identity": {"display_name": "<script>alert(1)</script>"}},
        )
        assert response.status_code == 422

    def test_rejects_an_unknown_field_rather_than_discarding_it(self, client) -> None:
        """A typo must not return 200 having changed nothing.

        Pydantic's default is to discard unknown keys, which would accept
        `theme_color` silently — a no-op the client cannot detect.
        """
        headers = _register_and_login(client)
        response = client.patch(
            "/api/v1/profile", headers=headers, json={"appearance": {"theme_color": "dark"}}
        )
        assert response.status_code == 422

    def test_rejects_a_read_only_field(self, client) -> None:
        """§205 — `profile_id`, `user_id`, `created_at`, `updated_at`."""
        headers = _register_and_login(client)
        response = client.patch(
            "/api/v1/profile", headers=headers, json={"user_id": str(uuid.uuid4())}
        )
        assert response.status_code == 422

    def test_rejects_another_tenants_project_as_a_default(self, client) -> None:
        """§157 — and with `invalid_uuid`, the same code as a malformed id.

        A distinguishable response would make this field a way to enumerate other
        tenants' project ids.
        """
        headers = _register_and_login(client)
        response = client.patch(
            "/api/v1/profile",
            headers=headers,
            json={"dashboard": {"default_project_id": str(uuid.uuid4())}},
        )

        assert response.status_code == 422, response.text
        fields = response.json()["error"]["details"]["fields"]
        assert fields[0]["code"] == "invalid_uuid", "§157 requires this exact code"

    def test_clearing_a_default_needs_no_ownership_check(self, client) -> None:
        """§159 has the system itself null these when a project is archived."""
        headers = _register_and_login(client)
        response = client.patch(
            "/api/v1/profile", headers=headers, json={"dashboard": {"default_project_id": None}}
        )
        assert response.status_code == 200, response.text


# ── Round-tripping the three representational differences ─────────────


class TestWireAndColumnDisagree:
    def test_font_scale_round_trips(self, client) -> None:
        """1.25 on the wire must come back as 1.25, not 1.0 or 125."""
        headers = _register_and_login(client)
        written = client.patch(
            "/api/v1/profile", headers=headers, json={"accessibility": {"font_scale": 1.25}}
        ).json()
        read = client.get("/api/v1/profile", headers=headers).json()

        assert written["accessibility"]["font_scale"] == 1.25
        assert read["accessibility"]["font_scale"] == 1.25

    def test_every_font_scale_step_round_trips(self, client) -> None:
        """The binary-floating-point trap: 1.125 * 100 is 112.50000000000001.

        `int()` would store 112 and read back 1.12, which is not a documented
        value — so a client that set a legal scale would read an illegal one.
        """
        headers = _register_and_login(client)
        for step in (0.875, 1.0, 1.125, 1.25, 1.375, 1.5):
            body = client.patch(
                "/api/v1/profile", headers=headers, json={"accessibility": {"font_scale": step}}
            ).json()
            assert body["accessibility"]["font_scale"] == step, step

    def test_the_renamed_fields_round_trip(self, client) -> None:
        """The four API names that are not their column names.

        `email_enabled`/`email_notifications`, `scan_completion`/…`_alerts`,
        `security_alerts`/`security_alert_notifications`,
        `high_contrast`/`high_contrast_mode`. A mapping applied in one direction
        only reads back as the default and looks like the write was ignored.
        """
        headers = _register_and_login(client)
        client.patch(
            "/api/v1/profile",
            headers=headers,
            json={
                "notifications": {
                    "email_enabled": False,
                    "scan_completion": False,
                    "security_alerts": False,
                },
                "accessibility": {"high_contrast": True},
            },
        )
        body = client.get("/api/v1/profile", headers=headers).json()

        assert body["notifications"]["email_enabled"] is False
        assert body["notifications"]["scan_completion"] is False
        assert body["notifications"]["security_alerts"] is False
        assert body["accessibility"]["high_contrast"] is True

    def test_accent_color_is_a_name(self, client) -> None:
        """§187's five names, in a column documented for `#RRGGBB`."""
        headers = _register_and_login(client)
        body = client.patch(
            "/api/v1/profile", headers=headers, json={"appearance": {"accent_color": "emerald"}}
        ).json()
        assert body["appearance"]["accent_color"] == "emerald"

        assert (
            client.patch(
                "/api/v1/profile",
                headers=headers,
                json={"appearance": {"accent_color": "#00ff00"}},
            ).status_code
            == 422
        ), "a hex value is not one of §187's five names"

    def test_an_unrecognised_stored_accent_reads_as_neutral(self) -> None:
        """A hex value stored before this endpoint existed.

        §191's default is the only safe answer — the interface renders one of five
        named accents and cannot render an arbitrary colour.
        """
        assert ProfileService._from_column("accent_color", "#00ff00") == "neutral"
        assert ProfileService._from_column("accent_color", None) == "neutral"

    def test_an_uppercase_stored_date_format_reads_as_documented(self) -> None:
        """The column's own server_default is `YYYY-MM-DD`; §136 says `yyyy-MM-dd`.

        Without the alias, every profile created before this endpoint would fail
        the response schema's Literal and return 500 on a plain GET.
        """
        assert ProfileService._from_column("date_format", "YYYY-MM-DD") == "yyyy-MM-dd"


# ── Optimistic concurrency — §6.5 ─────────────────────────────────────


class TestIfMatch:
    def test_a_stale_if_match_is_rejected(self) -> None:
        """A tag that does not match the current row must produce 412.

        DRIVEN DIRECTLY RATHER THAN THROUGH TWO REQUESTS, AND THE REASON IS A REAL
        PROPERTY OF THE TEST HARNESS, NOT A WEAKER TEST.

        The ETag derives from `updated_at`, which `TimestampMixin` fills with
        `func.now()` — and in PostgreSQL `now()` returns the TRANSACTION start
        time, not the statement time. `conftest.py`'s `client` fixture shares one
        rollback transaction across every request in a test, so two writes here
        record the SAME `updated_at`, produce the SAME ETag, and no `If-Match` can
        ever go stale inside a test.

        In production each request is its own transaction, so `now()` advances and
        the two-request version of this test would pass. Writing it that way
        anyway would have produced a test that asserts 412 and can only ever see
        200 — the kind that gets deleted as "flaky" once someone notices.
        """
        from datetime import UTC, datetime
        from types import SimpleNamespace
        from uuid import uuid4

        from app.api.v1.profile import _check_if_match, _etag
        from app.exceptions.project import PreconditionFailedError

        row = SimpleNamespace(id=uuid4(), updated_at=datetime(2026, 8, 5, 9, 0, tzinfo=UTC))
        current = _etag(row)
        moved = SimpleNamespace(id=row.id, updated_at=datetime(2026, 8, 5, 9, 5, tzinfo=UTC))

        with pytest.raises(PreconditionFailedError):
            _check_if_match(current, moved)

        # And the tag from the row itself still matches, so the check is not
        # simply rejecting everything.
        _check_if_match(_etag(moved), moved)

    def test_several_comma_separated_candidates_are_accepted(self) -> None:
        """RFC 9110 permits a list; one match is enough."""
        from datetime import UTC, datetime
        from types import SimpleNamespace
        from uuid import uuid4

        from app.api.v1.profile import _check_if_match, _etag

        row = SimpleNamespace(id=uuid4(), updated_at=datetime(2026, 8, 5, 9, 0, tzinfo=UTC))
        _check_if_match(f'W/"0000000000000000", {_etag(row)}', row)

    def test_a_current_if_match_is_accepted(self, client) -> None:
        headers = _register_and_login(client)
        current = client.get("/api/v1/profile", headers=headers).headers["etag"]

        response = client.patch(
            "/api/v1/profile",
            headers={**headers, "If-Match": current},
            json={"appearance": {"theme": "dark"}},
        )
        assert response.status_code == 200, response.text

    def test_if_match_is_optional(self, client) -> None:
        """§6.5 lists 412 only for a mismatch, so omitting it is not an error."""
        headers = _register_and_login(client)
        response = client.patch(
            "/api/v1/profile", headers=headers, json={"appearance": {"theme": "dark"}}
        )
        assert response.status_code == 200

    def test_a_wildcard_matches(self, client) -> None:
        headers = _register_and_login(client)
        response = client.patch(
            "/api/v1/profile",
            headers={**headers, "If-Match": "*"},
            json={"appearance": {"theme": "dark"}},
        )
        assert response.status_code == 200


# ── Reset — §7 ────────────────────────────────────────────────────────


class TestReset:
    def test_resets_only_the_named_groups(self, client) -> None:
        headers = _register_and_login(client)
        client.patch(
            "/api/v1/profile",
            headers=headers,
            json={
                "appearance": {"theme": "dark"},
                "localization": {"timezone": "Asia/Kolkata"},
            },
        )

        body = client.post(
            "/api/v1/profile/reset", headers=headers, json={"groups": ["appearance"]}
        ).json()

        assert body["appearance"]["theme"] == "system"
        assert body["localization"]["timezone"] == "Asia/Kolkata", "not in `groups`"

    def test_an_absent_body_resets_every_group_except_identity(self, client) -> None:
        """§423 — a user asking for default colours has not asked to be renamed."""
        headers = _register_and_login(client)
        client.patch(
            "/api/v1/profile",
            headers=headers,
            json={
                "identity": {"first_name": "Ada"},
                "appearance": {"theme": "dark"},
                "notifications": {"weekly_summary": False},
            },
        )

        response = client.post("/api/v1/profile/reset", headers=headers)

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["appearance"]["theme"] == "system"
        assert body["notifications"]["weekly_summary"] is True
        assert body["identity"]["first_name"] == "Ada", "§423 — identity is never reset"

    def test_identity_is_not_an_accepted_group(self, client) -> None:
        headers = _register_and_login(client)
        response = client.post(
            "/api/v1/profile/reset", headers=headers, json={"groups": ["identity"]}
        )
        assert response.status_code == 422

    def test_writes_documented_defaults_not_column_defaults(self, client) -> None:
        """§154 documents `pdf`; the column's server_default is `html`.

        This is the divergence that makes `GROUP_DEFAULTS` a restatement of §3.2
        rather than a read of the schema.
        """
        headers = _register_and_login(client)
        body = client.post(
            "/api/v1/profile/reset", headers=headers, json={"groups": ["dashboard"]}
        ).json()
        assert body["dashboard"]["default_report_format"] == "pdf"

    def test_font_scale_resets_to_a_wire_ratio(self, client) -> None:
        """The conversion has to apply on the reset path too, not only on PATCH."""
        headers = _register_and_login(client)
        client.patch(
            "/api/v1/profile", headers=headers, json={"accessibility": {"font_scale": 1.5}}
        )
        body = client.post(
            "/api/v1/profile/reset", headers=headers, json={"groups": ["accessibility"]}
        ).json()
        assert body["accessibility"]["font_scale"] == 1.0


# ── Sessions — §6.4 ───────────────────────────────────────────────────


class TestSessionsAreNeverAffected:
    def test_the_access_token_still_works_after_every_write(self, client) -> None:
        """§357 / `../03_DATABASE/profiles.md` §5.

        Preferences carry no authorization weight, so there is nothing for a
        session change to protect — and a theme change that logged the user out
        would be a bug report.
        """
        headers = _register_and_login(client)
        client.patch("/api/v1/profile", headers=headers, json={"appearance": {"theme": "dark"}})
        client.post("/api/v1/profile/reset", headers=headers)

        assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
        assert client.get("/api/v1/profile", headers=headers).status_code == 200


# ── Isolation ─────────────────────────────────────────────────────────


class TestIsolation:
    def test_one_users_write_does_not_touch_another(self, client) -> None:
        """The singleton resolves from the token, so this is really a check that
        it resolves from the token and not from something shared."""
        first = _register_and_login(client)
        second = _register_and_login(client)

        client.patch("/api/v1/profile", headers=first, json={"appearance": {"theme": "dark"}})

        body = client.get("/api/v1/profile", headers=second).json()
        assert body["appearance"]["theme"] == "system"


# ── Method surface — §233, §235 ───────────────────────────────────────


class TestForbiddenMethods:
    @pytest.mark.parametrize("method", ["put", "post", "delete"])
    def test_the_singleton_exposes_no_replace_create_or_delete(self, client, method) -> None:
        """§233: a profile is created at registration and removed with the user.
        §235: `PUT` on a thirty-field nested resource silently resets groups.

        405 rather than 404 — the path exists, the method does not.
        """
        headers = _register_and_login(client)
        response = getattr(client, method)("/api/v1/profile", headers=headers)
        assert response.status_code == 405, f"{method.upper()} must not be routed"
