# InspectWP - API Testing

**Project:** InspectWP  
**Document:** API Testing  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

The API is the platform's entire external surface. `ADR-018` makes the OpenAPI document a committed contract, and `../04_API/` specifies every endpoint, error code, and response shape.

This document specifies how that contract is verified. Roughly 600 tests — an unusually wide middle band for a pyramid, and deliberately so, because §11's generated sweeps mean the band grows with the endpoint set rather than by anyone remembering to extend it.

`README.md` §3.3 explains the proportion.

---

# 2. Scope

## In Scope

- Test harness and transport
- What every endpoint must assert
- Authentication assertions
- Authorization and cross-tenant assertions
- Validation and error envelope assertions
- Pagination, filtering, and sorting
- Rate limiting and idempotency
- Immutability as absence
- Generated sweeps
- OpenAPI contract validation and the diff gate

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Endpoint definitions | `../04_API/` |
| Business logic | `UNIT_TESTING.md` |
| Dependency behaviour | `INTEGRATION_TESTING.md` |
| Browser-observable properties | `SECURITY_TESTING.md` §7 |
| Latency targets | `PERFORMANCE_TESTING.md` |

---

# 3. What API Tests Verify

## 3.1 The Contract, Not the Logic

`TEST_STRATEGY.md` §3.3's rule applied: a validation rule tested at unit level does not get retested here. What gets asserted instead is that the rejection produces `422` with the envelope in `../04_API/ERROR_HANDLING.md` §4.1 and the correct field name.

Those are different properties. The unit test proves the rule; the API test proves the contract around it.

## 3.2 The Assertion Set Per Endpoint

Every endpoint asserts all of these:

| # | Assertion |
|---|-----------|
| 1 | Unauthenticated → `401 authentication_required` |
| 2 | Wrong role → `403 insufficient_permissions` |
| 3 | Foreign resource → **`404 resource_not_found`** |
| 4 | Invalid payload → `422` with named fields |
| 5 | Valid request → the documented status and shape |
| 6 | Response matches its OpenAPI schema |
| 7 | Documented security headers present |
| 8 | `request_id` present in every response |
| 9 | Undocumented methods → `405` with `Allow` |

## 3.3 Assertions 1–3 and 9 Are Generated

Four of the nine are mechanical and identical in shape across endpoints, so they are derived from the route table rather than written per endpoint — §11.

That leaves the endpoint author writing assertions 4, 5, and the endpoint-specific error codes, which is the part that requires judgement.

---

# 4. Harness

## 4.1 `httpx` With ASGI Transport

```python
@pytest.fixture
async def client(app, db):
    app.dependency_overrides[get_session] = lambda: db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
```

No port binding, no server startup, no readiness wait. The request is dispatched into the application in-process.

## 4.2 Why Not a Live Server

| Approach | Cost |
|----------|------|
| Live `uvicorn` per test session | Startup latency; port conflicts under parallelism; readiness races |
| ASGI transport | None of the above |

The readiness race is the one that matters: a suite that occasionally fails because the server was not listening yet is exactly the flakiness `TEST_STRATEGY.md` §11 treats as a defect.

## 4.3 The Same Client the Application Uses

`httpx` is the application's own outbound HTTP client, so a single transport-stubbing mechanism covers inbound tests and outbound stubs — `TEST_DATA.md` §6.1.

## 4.4 Authentication Fixtures

```python
@pytest.fixture
def as_free_user(client, db):        # returns a client with a valid Bearer token
@pytest.fixture
def as_premium_user(client, db):
@pytest.fixture
def as_admin(client, db):
@pytest.fixture
def as_unverified_user(client, db):
@pytest.fixture
def as_suspended_user(client, db):
@pytest.fixture
def anonymous(client):
```

Tokens are minted through the real issuance path rather than constructed by hand, so a change to claim structure breaks these fixtures immediately instead of leaving tests passing against a token shape the application no longer issues.

---

# 5. Authentication

`../08_SECURITY/AUTHENTICATION.md` §13 and `../08_SECURITY/JWT.md` §12 hold the assertion lists. The API-level subset:

| Assertion |
|-----------|
| No `Authorization` header → `401 authentication_required` |
| A malformed token → `401 invalid_token` |
| A wrong-key signature → `401 invalid_token` |
| A wrong `iss` or `aud` → `401 invalid_token` |
| An expired token → `401 token_expired` |
| A revoked `sid` → `401 token_revoked` |
| A refresh token as a Bearer token → `401 invalid_token` |
| Only the refresh cookie, no header → `401` |
| A suspended account's valid token → rejected on the next request |

## 5.1 Structural Failures Are Indistinguishable

`../08_SECURITY/JWT.md` §7.4: bad signature, wrong issuer, wrong audience, and wrong type all return `401 invalid_token`.

```python
@pytest.mark.parametrize("token", [
    token_with_wrong_key(), token_with_wrong_iss(),
    token_with_wrong_aud(), token_with_wrong_typ(),
])
async def test_structural_token_failures_are_indistinguishable(client, token):
    r = await client.get("/api/v1/projects", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_token"
```

Asserting they are *identical* rather than merely all-401 is the point: distinguishing them gives an attacker the feedback loop needed to iterate toward a valid forgery.

## 5.2 Login Response Uniformity

`../08_SECURITY/AUTHENTICATION.md` §4.5. Login, password reset request, and resend verification return byte-identical responses regardless of whether the account exists.

```python
async def test_reset_request_is_identical_for_known_and_unknown_email(client):
    known = await client.post("/api/v1/auth/password-reset/request",
                              json={"email": "exists@example.com"})
    unknown = await client.post("/api/v1/auth/password-reset/request",
                                json={"email": "nobody@example.com"})

    assert known.status_code == unknown.status_code
    assert known.json() == unknown.json()
```

Timing uniformity is asserted separately with statistical treatment — `SECURITY_TESTING.md` §4.2.

## 5.3 The Refresh Cookie

| Assertion |
|-----------|
| `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/api/v1/auth` all present |
| No `Domain` attribute |
| Rotated on every refresh |
| Reuse revokes the family and returns `401` |
| Logout clears it |

Cross-site withholding needs a browser — `SECURITY_TESTING.md` §7.4.

## 5.4 Credential Changes Require the Current Password

```python
async def test_password_change_without_current_password_is_rejected(as_free_user):
    r = await as_free_user.patch("/api/v1/users/me/password",
                                 json={"new_password": "a-new-password-12"})
    assert r.status_code == 422
```

`../08_SECURITY/AUTHENTICATION.md` §9 identifies this as the control preventing fifteen minutes of stolen access from becoming permanent account ownership. It lives in the contract precisely so it is a control rather than a UI convention, which makes this the right level to assert it.

---

# 6. Authorization

## 6.1 The Cross-Tenant Sweep

The single most valuable assertion in this document, generated per §11.

```python
@pytest.mark.parametrize("route", tenant_scoped_routes())
async def test_foreign_resource_returns_404(client, two_tenants, route):
    a, b = two_tenants
    r = await call_route(client, route, resource_of(a), token_for(b))
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "resource_not_found"
```

## 6.2 `404` Not `403`, and Asserted as Such

`../08_SECURITY/AUTHORIZATION.md` §8.2. A `403` would confirm existence, so the response for "no such scan" and "someone else's scan" must be identical.

```python
async def test_foreign_and_nonexistent_are_indistinguishable(client, two_tenants):
    a, b = two_tenants
    foreign = await client.get(f"/api/v1/scans/{a.scan.id}", headers=token_for(b))
    absent  = await client.get(f"/api/v1/scans/{uuid4()}", headers=token_for(b))

    assert foreign.status_code == absent.status_code == 404
    assert foreign.json()["error"]["code"] == absent.json()["error"]["code"]
```

## 6.3 The Administrator Assertion

```python
async def test_admin_cannot_read_another_users_finding(as_admin, two_tenants):
    a, _ = two_tenants
    r = await as_admin.get(f"/api/v1/findings/{a.finding.id}")
    assert r.status_code == 404
```

`../08_SECURITY/AUTHORIZATION.md` §11.4 asserts it directly rather than inferring it from the absence of a role branch, because it is the rule most likely to erode — a future contributor adding an administrative debugging capability breaks this test, which is the intended outcome.

## 6.4 Nested Routes Verify the Full Chain

```python
async def test_finding_from_a_foreign_scan_is_not_reachable_via_own_scan(as_free_user, two_tenants):
    own, other = two_tenants
    r = await as_free_user.get(
        f"/api/v1/scans/{own.scan.id}/findings/{other.finding.id}"
    )
    assert r.status_code == 404
```

`../08_SECURITY/AUTHORIZATION.md` §6.3: checking only the outer resource permits a caller who owns scan A to fetch a finding belonging to scan B.

## 6.5 Role and State Gating

| Assertion |
|-----------|
| A non-administrator on any `/admin` route → `403` |
| Every route on the administrative router requires the role |
| An unverified user's write → `403 email_not_verified` |
| An unverified user's read → succeeds |
| A scan on an unverified website → `409` |
| A report on a `running` scan → `409` |
| A premium-only capability on a free plan → `402` |

The second is generated by introspecting the administrative router, so a new endpoint added there is covered on registration — `../08_SECURITY/AUTHORIZATION.md` §11.1.

## 6.6 Unverified Reads Succeed, and That Is Asserted

Easy to over-restrict. `../04_API/AUTHENTICATION.md` §12.3's asymmetry — verification gates writes because unverified accounts must not consume resources or direct outbound traffic, while blocking reads would serve no security purpose and make the product appear broken.

Asserting the positive case prevents a later tightening that breaks sign-up.

---

# 7. Immutability as Absence

## 7.1 Asserting a Capability Does Not Exist

`README.md` §8.2 notes this as an unusual test shape.

```python
@pytest.mark.parametrize("method,path", [
    ("PATCH",  "/api/v1/scans/{id}"),
    ("PUT",    "/api/v1/scans/{id}"),
    ("DELETE", "/api/v1/scans/{id}"),
    ("PATCH",  "/api/v1/findings/{id}"),
    ("PUT",    "/api/v1/findings/{id}"),
    ("DELETE", "/api/v1/findings/{id}"),
    ("POST",   "/api/v1/findings"),
    ("PATCH",  "/api/v1/reports/{id}"),
])
async def test_mutation_endpoints_do_not_exist(as_free_user, method, path):
    r = await as_free_user.request(method, path.format(id=own_resource_id))
    assert r.status_code == 405
    assert "Allow" in r.headers
```

`ADR-010` enforces immutability by endpoints that do not exist, and `../08_SECURITY/AUTHORIZATION.md` §7.3 explains why that is stronger than a permission check. This test fails loudly if someone adds one.

## 7.2 The Product Consequence Is Also Asserted

`../05_FRONTEND/COMPONENT_GUIDELINES.md` §11.2 forbids an interface control for an action the contract does not support — hence no "Mark as resolved" anywhere.

`FRONTEND_TESTING.md` §6.4 asserts the interface side. Together they close the loop: the capability does not exist and nothing pretends it does.

---

# 8. Validation and Errors

## 8.1 The Envelope Is Asserted on Every Error

```python
def assert_error_envelope(response, code, category):
    e = response.json()["error"]
    assert e["code"] == code
    assert e["category"] == category
    assert isinstance(e["message"], str) and e["message"]
    assert e["request_id"]
    assert e["timestamp"]
    assert e["documentation_url"]
```

`../04_API/ERROR_HANDLING.md` §4.1. A shared helper rather than repeated assertions, so a contract change updates one place.

## 8.2 Every Documented Error Code Is Reachable

```python
@pytest.mark.parametrize("code", ALL_DOCUMENTED_ERROR_CODES)
async def test_every_documented_error_code_is_producible(client, code):
    assert code in produced_error_codes_this_run
```

A documented code that no test produces is either unreachable — documentation describing something that cannot happen — or untested. Both are worth failing on.

The reverse is asserted too: a produced code absent from `../04_API/ERROR_HANDLING.md` §8 is undocumented.

## 8.3 A `500` Discloses Nothing

```python
async def test_internal_error_returns_a_fixed_body(client, force_exception):
    r = await client.get("/api/v1/projects", headers=auth())

    assert r.status_code == 500
    e = r.json()["error"]
    assert e["code"] == "internal_error"
    assert e["details"] == {}
    body = r.text
    for leak in ("Traceback", "sqlalchemy", "psycopg", "/app/", "SELECT"):
        assert leak not in body
```

`../08_SECURITY/API_SECURITY.md` §10.2. An unhandled database exception frequently contains the connection string, and an HTTP client exception frequently contains request headers.

## 8.4 Validation Errors Never Echo the Submitted Value

```python
async def test_validation_error_does_not_echo_the_input(client):
    payload = {"name": "<script>alert(1)</script>"}
    r = await client.post("/api/v1/projects", json=payload, headers=auth())

    assert r.status_code == 422
    assert "<script>" not in r.text
```

`../08_SECURITY/XSS.md` §7.2: an echoed value is reflected content, and whether it executes depends on how the client renders it. Not echoing removes the dependency on every client's rendering discipline — including a Phase 2 integration nobody controls.

## 8.5 SSRF Rejections Disclose No Address

```python
async def test_blocked_url_response_contains_no_ip_address(client, stub_resolver):
    stub_resolver.set("internal.example.com", ["10.0.0.5"])
    r = await client.post("/api/v1/websites",
                          json={"url": "https://internal.example.com/"}, headers=auth())

    assert r.status_code == 422
    assert r.json()["error"]["details"]["fields"][0]["code"] == "blocked_url_target"
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", r.text)
```

`../08_SECURITY/API_SECURITY.md` §10.5: returning the resolved address turns website registration into an internal DNS resolver.

## 8.6 All Field Errors Are Returned Together

`../04_API/ERROR_HANDLING.md` and `../05_FRONTEND/FORMS.md` §7: the field array maps directly onto form fields, so returning only the first failure would produce five round trips and interact badly with rate limiting.

## 8.7 Bounds

| Assertion |
|-----------|
| A 257 KiB body → rejected |
| A 40-level nested body → rejected |
| A `text/plain` body → `415` |
| A `multipart/form-data` body → `415` on **every** endpoint |
| A 9 KiB token → rejected before parsing |
| `page_size=10000` → 100 items |

The multipart assertion runs against every endpoint rather than a sample, because `../08_SECURITY/CSRF.md` §6.1 depends on it: rejecting form encodings is what closes the no-script CSRF path, and a single exception would reopen it.

---

# 9. Pagination, Filtering, Sorting

## 9.1 Cursor Pagination

`ADR-016` and `../04_API/PAGINATION.md`.

| Assertion |
|-----------|
| A first page returns items and a `next_cursor` |
| Following the cursor returns the next set with no overlap |
| A final page returns `next_cursor: null` |
| Rows inserted mid-iteration do not duplicate or skip existing rows |
| A tampered cursor → `422 invalid_cursor` |
| A cursor from another user's listing → rejected |
| Every listing includes a deterministic tiebreaker |
| `page_size` above the maximum clamps to 100 |

## 9.2 The Append-Only Property Is Why Cursors Exist

```python
async def test_new_rows_do_not_disturb_an_in_progress_iteration(as_free_user, db):
    page1 = await as_free_user.get("/api/v1/findings?page_size=10")

    await create_findings(db, count=5)     # append-only data grows mid-iteration

    page2 = await as_free_user.get(
        f"/api/v1/findings?page_size=10&cursor={cursor_of(page1)}"
    )

    assert not ids(page1) & ids(page2)
```

`ADR-016` rejects offset pagination because append-only immutable scans cause duplicated and skipped rows. This test is the property that motivated the decision.

## 9.3 Filters Narrow, Never Widen

```python
@given(filters=filter_combinations())
async def test_no_filter_combination_returns_a_foreign_row(as_free_user, two_tenants, filters):
    r = await as_free_user.get(f"/api/v1/findings?{urlencode(filters)}")
    assert all(f["id"] in own_finding_ids for f in r.json()["data"])
```

Property-based rather than enumerated. `../08_SECURITY/AUTHORIZATION.md` §9.1's invariant is a property, and enumerating combinations tests the ones someone imagined.

## 9.4 Allowlists

| Assertion |
|-----------|
| A non-allowlisted filter field → `422` |
| A non-allowlisted sort field → `422` |
| An unsupported operator for a valid field → `422` |
| A wrong-typed filter value → `422` |
| Every filterable field in the OpenAPI document exists in the registry |
| Every sortable field has a supporting index |

The last two link the contract to the implementation. `../08_SECURITY/SQL_INJECTION.md` §13.2 makes the argument: derive the assertion from the artifact clients actually consume, so the API cannot advertise a filter implemented outside the allowlist.

---

# 10. Rate Limiting and Idempotency

## 10.1 Rate Limiting

| Assertion |
|-----------|
| Limit headers present on **successful** responses |
| Exceeding a limit → `429` with `Retry-After` |
| Authenticated callers bucket by user, not IP |
| A spoofed `X-Forwarded-For` does not change the bucket |
| A login `429` does not indicate which counter fired |
| A queued scan returns `202`, never `429` |

## 10.2 The Trusted Proxy Assertion

```python
async def test_spoofed_forwarded_for_does_not_change_the_bucket(client):
    for i in range(15):
        r = await client.get("/api/v1/knowledge-base",
                             headers={"X-Forwarded-For": f"203.0.113.{i}"})
    assert r.status_code == 429
```

`../08_SECURITY/API_SECURITY.md` §12.4: a misconfigured trusted set produces no error and no symptom. Rotating a spoofed value must not reset the counter — if it does, every per-IP control is bypassable at zero cost.

## 10.3 Queued Is `202`, Not `429`

`../08_SECURITY/RATE_LIMITING.md` §10.4. A scan queued behind the per-domain limit succeeded — the work is scheduled. `429` would be inaccurate and would invite a retry, which is what queueing exists to avoid.

## 10.4 Idempotency

| Assertion |
|-----------|
| A repeated key returns the original response |
| A repeated key with a changed body → `409 idempotency_key_reuse` |
| Another user's key is not visible |
| A repeated scan request does not produce two scans |

The last is the one that matters beyond correctness: `../08_SECURITY/API_SECURITY.md` §9.2 notes that duplication here means additional outbound requests to a website InspectWP does not own.

---

# 11. Generated Sweeps

## 11.1 Enumerated From the Application

```python
def tenant_scoped_routes():
    routes = []
    for route in app.routes:
        classification = classify(route)
        if classification is Classification.UNKNOWN:
            pytest.fail(f"Unclassified route: {route.path} — decide and annotate")
        if classification is Classification.TENANT_SCOPED:
            routes.append(route)
    return routes
```

## 11.2 An Unclassified Route Fails the Build

The detail that makes the sweep durable. A new route must be annotated as tenant-scoped, public, administrative, or authentication.

`../08_SECURITY/VERIFICATION.md` §8.2: an unclassifiable route is one nobody has decided about, and failing the build forces the decision at authoring time rather than discovering it in an audit.

## 11.3 What Is Generated

| Sweep | Asserts |
|-------|---------|
| Unauthenticated | `401` on every non-public route |
| Cross-tenant | `404` on every tenant-scoped route |
| Administrative | `403` for non-administrators on every administrative route |
| Method | `405` for every undocumented method |
| Headers | The documented set on every response |
| `request_id` | Present on every response |
| Cache control | `no-store` on every authenticated response |
| Schema conformance | Every response validates against its OpenAPI schema |

## 11.4 Generated Sweeps Are the Only Model That Survives Growth

`README.md` §7.2. Hand-written per-endpoint security tests cover the endpoints someone thought of; the endpoint set grows and that set does not.

Eight properties, asserted across every route, maintained by nobody. That is where the 600-test count comes from, and why it is not a maintenance burden.

---

# 12. OpenAPI Validation

## 12.1 Responses Validate Against Their Schema

```python
async def test_response_matches_its_declared_schema(client, route, response):
    schema = openapi_schema_for(route, response.status_code)
    jsonschema.validate(response.json(), schema)
```

Applied in the generated sweep, so every response in the suite is schema-checked as a side effect of whatever else the test asserted.

A response that drifts from its declared schema is a broken contract even when the endpoint works — clients generated from the document would fail.

## 12.2 The Contract Diff Gate

`ADR-018`, `../04_API/openapi.md` §9, and `TEST_STRATEGY.md` §7.4.

```
Generate the OpenAPI document from the application
      │
      ▼
Diff against the committed baseline
      │
      ▼
Any breaking change?                  ../04_API/VERSIONING.md §7
      │
      ├── no  ──► update the baseline · pass
      │
      └── yes ──► fail unless an approved version decision is recorded
```

| Breaking |
|----------|
| A removed endpoint, field, or enum value |
| A narrowed type |
| A new required request field |
| A changed status code |
| A changed error code |

## 12.3 Every Route Is Documented

```python
def test_every_route_appears_in_the_openapi_document():
    for route in app.routes:
        if is_api_route(route):
            assert route.path in openapi_paths, f"Undocumented: {route.path}"
```

`ADR-018`'s CI check. An endpoint that exists in code and not in `../04_API/` is an undocumented public surface, which contradicts `ADR-020`'s documentation-first principle at the level where it matters most.

## 12.4 The Reverse Is Also Asserted

A path documented in `../04_API/` with no implementing route is documentation describing something that does not exist.

Both directions matter, and the same bidirectional discipline appears in `../08_SECURITY/AUDIT_LOGGING.md` §13.1 for the event catalogue.

---

# 13. Rules

| Rule |
|------|
| API tests assert the contract, not the logic |
| Nine assertions per endpoint; four are generated |
| `httpx` with ASGI transport; no live server |
| Auth fixtures mint tokens through the real issuance path |
| Structural token failures are asserted **identical**, not merely all-401 |
| Existence-disclosing endpoints are asserted byte-identical |
| Refresh cookie attributes are asserted, all four plus no `Domain` |
| Credential changes are asserted to require the current password |
| Foreign resources return `404`, asserted indistinguishable from absent |
| Administrators are asserted to receive `404` for foreign resources |
| Nested routes are asserted to verify the full ownership chain |
| Unverified **reads** are asserted to succeed |
| Mutation endpoints on immutable resources are asserted to return `405` |
| The error envelope is asserted via one shared helper |
| Every documented error code is asserted reachable, and every produced code documented |
| A `500` is asserted to leak no internals |
| Validation errors are asserted not to echo the input |
| SSRF rejections are asserted to contain no IP address |
| Multipart rejection is asserted on **every** endpoint |
| Cursor stability under concurrent inserts is asserted |
| Filter safety is asserted with property-based tests |
| Filterable fields in OpenAPI are asserted to exist in the registry |
| Sortable fields are asserted to have an index |
| A spoofed `X-Forwarded-For` is asserted not to change the bucket |
| Queued scans are asserted to return `202` |
| Sweeps are generated from the route table |
| **An unclassified route fails the build** |
| Every response is schema-validated |
| The OpenAPI diff gate blocks unapproved breaking changes |
| Route and documentation parity is asserted in both directions |

---

# 14. Summary

The API is the whole external surface, so this band of the pyramid is unusually wide — and it is affordable because two thirds of the per-endpoint work is generated rather than written. Four of the nine mandatory assertions per endpoint are mechanical and identical in shape, so they are derived from the route table, leaving the author to write only the parts requiring judgement.

The generated sweep's most important detail is not what it asserts but what it refuses: **an unclassified route fails the build**. A new endpoint must be annotated as tenant-scoped, public, administrative, or authentication, which forces the security decision at authoring time rather than surfacing it in an audit months later. That is what makes the sweep durable as the surface grows, and it is why hand-written per-endpoint security tests are the wrong model — they cover the endpoints someone thought of, and the endpoint set keeps growing.

Several assertions are stronger than they first appear. Structural token failures are asserted **identical** rather than merely all returning `401`, because distinguishing a bad signature from a wrong audience hands an attacker the feedback loop needed to iterate toward a forgery. Foreign resources are asserted indistinguishable from non-existent ones, not just both `404`. And multipart rejection is asserted on *every* endpoint rather than a sample, because the no-script CSRF defence depends on it and one exception reopens the path.

Two test shapes are unusual and correct. Asserting `405` on `PATCH /findings/{id}` tests for the **absence** of a capability — immutability is enforced by endpoints that do not exist, which is stronger than a permission check, and this fails loudly if someone adds one. And asserting that unverified users can still *read* prevents a later well-intentioned tightening from breaking sign-up, since the verification gate exists to stop resource consumption and outbound traffic, not to hide data from the person who just created it.

The pagination test that motivates the whole design inserts rows mid-iteration and asserts no duplication or skipping. That is precisely why offset pagination was rejected for append-only immutable scan data, and it is the property no unit test can express.

Finally, three assertions link the contract to the implementation in both directions: every route appears in the OpenAPI document and every documented path has a route; every documented error code is reachable and every produced code is documented; every filterable field advertised in OpenAPI exists in the allowlist registry. Deriving assertions from the artifact clients actually consume is what stops the API from advertising something implemented outside its own rules.

---

# 15. Related Documents

- `README.md`
- `TEST_STRATEGY.md`
- `TEST_DATA.md`
- `UNIT_TESTING.md`
- `INTEGRATION_TESTING.md`
- `FRONTEND_TESTING.md`
- `SECURITY_TESTING.md`
- `PERFORMANCE_TESTING.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/PAGINATION.md`
- `../04_API/FILTERING_AND_SORTING.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/VERSIONING.md`
- `../04_API/openapi.md`
- `../05_FRONTEND/FORMS.md`
- `../05_FRONTEND/COMPONENT_GUIDELINES.md`
- `../08_SECURITY/AUTHENTICATION.md`
- `../08_SECURITY/AUTHORIZATION.md`
- `../08_SECURITY/JWT.md`
- `../08_SECURITY/API_SECURITY.md`
- `../08_SECURITY/RATE_LIMITING.md`
- `../08_SECURITY/CSRF.md`
- `../08_SECURITY/SQL_INJECTION.md`
- `../08_SECURITY/XSS.md`
- `../08_SECURITY/AUDIT_LOGGING.md`
- `../08_SECURITY/VERIFICATION.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial API Testing specification |
