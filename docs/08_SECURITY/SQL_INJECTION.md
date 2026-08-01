# InspectWP - SQL Injection Prevention

**Project:** InspectWP  
**Document:** SQL Injection Prevention  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

SQL injection is a solved problem in the sense that the correct technique is unambiguous and universally available. It persists because a codebase provides many ways to be correct and a few ways to be wrong, and the wrong ways look reasonable in isolation.

This document specifies how InspectWP constructs queries, which constructs are prohibited, why the filtering surface is the highest-risk area, and how the property is verified rather than assumed.

Threat: **T4** — cross-tenant access — since a successful injection reads every tenant's findings at once, plus **T7** and **T8**.

---

# 2. Scope

## In Scope

- ORM usage as the default
- Parameterization and what it does and does not cover
- The raw SQL policy
- The filtering, sorting, and pagination surface
- Migrations and administrative queries
- Database role separation as containment
- Verification

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Schema definition | `../03_DATABASE/DATABASE_SCHEMA.md` |
| Filter allowlists | `../04_API/FILTERING_AND_SORTING.md` §4 |
| Parameter validation | `INPUT_VALIDATION.md` §7 |
| Ownership predicates | `AUTHORIZATION.md` §5.4 |
| Connection security | `ENCRYPTION.md` §4.3 |
| Backups | `../10_DEPLOYMENT/BACKUPS.md` |

---

# 3. Threat Model

| # | Attack | Section |
|---|--------|---------|
| H1 | Inject through a filter value | §5, §6 |
| H2 | Inject through a sort field or direction | §6.3 |
| H3 | Inject through a pagination cursor | §6.4 |
| H4 | Inject through a search term | §6.5 |
| H5 | Inject through a path parameter | §6.6 |
| H6 | Inject through scanned content written by a worker | §7 |
| H7 | Inject through a JSON path expression on `evidence` | §7.3 |
| H8 | Inject through a `LIKE` pattern's wildcards | §6.5 |
| H9 | Exploit a raw SQL fragment added for performance | §8 |
| H10 | Exploit a migration script | §9 |
| H11 | Escalate a successful injection into data modification | §10 |

## 3.1 Why the Consequence Is Worse Here

A successful injection against InspectWP does not disclose customer records. It discloses **every tenant's findings and evidence** — a prioritized catalogue of exploitable weaknesses across thousands of third-party websites, including whatever secrets the evidence captured.

`SECURITY_ARCHITECTURE.md` §3.1 records why that asymmetry raises the bar: the people harmed never had a relationship with InspectWP and cannot assess the risk. It is also why §10's role separation matters — containment after a read is the difference between a disclosure and a destruction.

---

# 4. The Default Is the ORM

## 4.1 SQLAlchemy 2.x

`../01_ARCHITECTURE/ARCHITECTURE.md` and `ADR-003` establish SQLAlchemy as the data access layer. All application queries use the ORM or the Core expression language.

```python
stmt = (
    select(FindingInstance)
    .join(ScanSession)
    .join(Website)
    .join(Project)
    .where(Project.owner_id == current_user.id)
    .where(FindingInstance.severity == severity)
    .order_by(FindingInstance.detected_at.desc(), FindingInstance.id.desc())
    .limit(page_size + 1)
)
```

No string contains a value. The comparison operators produce bound parameters, and the driver sends values separately from the statement.

## 4.2 Parameterization Is the Actual Mechanism

Worth being precise, because "use an ORM" is often taken as the control when it is only the delivery.

The driver sends the statement and the values separately. The database parses the statement once, with placeholders, and then binds values into the parsed structure. A value can therefore never change the statement's meaning — a value containing `' OR 1=1--` is compared as a literal string against a column, because by the time it arrives the parse tree is fixed.

**This is why escaping is not the answer.** Escaping tries to make a dangerous value safe within a statement; parameterization keeps the value out of the statement entirely. The first depends on getting every character right for every context and encoding; the second does not depend on characters at all.

## 4.3 What Parameterization Does Not Cover

| Element | Parameterizable | Consequence |
|---------|:---------------:|-------------|
| A value | Yes | Safe |
| A column name | **No** | Must come from a closed set |
| A table name | **No** | Must come from a closed set |
| A sort direction | **No** | Must be an enum |
| An operator | **No** | Must be an enum |
| A `LIMIT` | Yes in PostgreSQL | Safe, and bounded anyway |

This is the whole reason §6's allowlists exist. A column name cannot be a bound parameter — it is part of the statement structure — so if a client can influence it, the only defence is that the value came from a fixed list rather than from the request.

## 4.4 The ORM Is Not Automatically Safe

Two constructs undo it:

```python
# Unsafe — a string fragment with interpolation
session.execute(text(f"SELECT * FROM websites WHERE domain = '{domain}'"))

# Unsafe — an f-string inside a filter
session.query(Website).filter(text(f"domain = '{domain}'"))
```

Both are valid SQLAlchemy. Neither is permitted. §8 covers the policy on `text()`.

---

# 5. Where Client Input Reaches Queries

| Surface | Input | Risk | Control |
|---------|-------|------|---------|
| Path parameters | UUIDs | Low | Typed as `UUID`; a parse failure is `422` |
| Filter values | Typed values | Medium | Parameterized |
| **Filter fields** | Column names | **High** | Allowlist — §6.2 |
| **Sort fields** | Column names | **High** | Allowlist — §6.3 |
| Sort direction | `asc`/`desc` | Medium | Enum |
| Cursors | Opaque | Medium | Integrity-checked, then parameterized |
| Search terms | Free text | Medium | Parameterized, wildcards escaped |
| Date ranges | Timestamps | Low | Typed |
| Page size | Integer | Low | Typed, clamped |

## 5.1 The Field-Name Surfaces Are the Only High-Risk Ones

Everything else is a value, and values are parameterized. The two places a client's string could become part of a statement's structure are the filter field and the sort field.

That narrows the problem usefully: the audit question is not "is every query parameterized" — the ORM handles that — but "can any request influence a column name". `VERIFICATION.md` §14.2 asserts the answer directly.

---

# 6. The Filtering Surface

## 6.1 Fields Come From a Registry, Never From the Request

`../04_API/FILTERING_AND_SORTING.md` §4 defines a per-resource registry:

```python
FINDING_FILTERS: dict[str, FilterSpec] = {
    "severity":      FilterSpec(column=FindingInstance.severity,
                                type=Severity, operators={"eq", "in"}),
    "check_id":      FilterSpec(column=FindingInstance.check_id,
                                type=str, operators={"eq", "in"}),
    "detected_at":   FilterSpec(column=FindingInstance.detected_at,
                                type=datetime, operators={"gte", "lte"}),
    "confidence":    FilterSpec(column=FindingInstance.confidence,
                                type=Confidence, operators={"eq", "in"}),
}
```

The registry maps a request-visible name to an actual ORM column object. A request supplies the **key**; the column comes from the registry.

## 6.2 The Structural Property — H1

The column in the query is a Python object obtained by dictionary lookup. It is not a string, and it never passes through string formatting.

```python
spec = FINDING_FILTERS.get(field)
if spec is None:
    raise ValidationError(field=field, code="unknown_filter_field")
if operator not in spec.operators:
    raise ValidationError(field=field, code="unsupported_operator")
value = spec.type(raw_value)          # type coercion, may raise
stmt = stmt.where(_apply(spec.column, operator, value))
```

**There is no code path in which a request string becomes a column reference.** An unknown key is a `422` before any query construction begins. That is the difference between a validated input and an unreachable one.

## 6.3 Sort Fields — H2

A separate registry, and separate because sortability and filterability are different properties — sorting needs an index to be affordable.

Direction is an enum with two members. `../04_API/FILTERING_AND_SORTING.md` §6 also requires a deterministic tiebreaker on every sort, which is a correctness requirement for keyset pagination and, per `AUTHORIZATION.md` §9.3, has an authorization consequence: a non-unique sort key makes pagination skip or repeat rows.

## 6.4 Cursors — H3

`../04_API/PAGINATION.md` §7.4: a cursor is an opaque, integrity-protected encoding of the last row's sort values.

```
Decode
      │  malformed → 422 invalid_cursor
      ▼
Verify integrity
      │  tampered → 422 invalid_cursor
      ▼
Coerce each component to its declared type
      │  mismatch → 422 invalid_cursor
      ▼
Bind as parameters in the keyset predicate
```

A cursor is never partially parsed, never repaired, never treated as a hint. And its decoded components are values, so they are parameterized — the cursor cannot influence which columns the keyset predicate references, because those come from the sort registry.

## 6.5 Search Terms — H4, H8

```python
escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
stmt = stmt.where(Website.domain.ilike(f"%{escaped}%", escape="\\"))
```

The `%` interpolation is into the **parameter value**, not into the statement. `ilike()` produces a bound parameter, so this is safe from injection.

Wildcards are escaped for a different reason — H8. An unescaped `%` makes every search match everything, which is not an injection but is a performance and correctness problem: a search for `%` scans the table.

Search fields are additionally length-bounded per `INPUT_VALIDATION.md` §5.3, because a very long `ILIKE` pattern is expensive regardless of safety.

## 6.6 Path Parameters — H5

Every resource identifier is typed as `UUID` in the route signature. A non-UUID value fails FastAPI's coercion and returns `422` before the handler runs.

`ADR-005`'s UUID choice therefore has a secondary benefit beyond anti-enumeration: the type is narrow enough that a malformed value cannot reach a query at all. An integer identifier would also coerce safely, but a string identifier — a slug, a domain — would not have this property, which is worth remembering if a future resource is addressed by name.

---

# 7. Worker-Written Data — H6

## 7.1 Scanned Content Is Written by the Platform, Not by a Client

Evidence, header values, and extracted text originate from a scanned website and are written by a Celery worker.

They are still untrusted input — the difference is only in the path they arrive by. `INPUT_VALIDATION.md` §8 covers the general treatment.

## 7.2 Workers Use the Same ORM

There is no separate data access layer for the scanner. `../02_SCANNER/RULE_ENGINE.md` §19 persists findings through the same models and the same session management, so worker writes are parameterized identically.

**This is why a single ORM matters more than it appears to.** A second, faster, hand-rolled write path for the scanner — which would be a plausible performance optimization — would be a second place for injection to appear, in the code handling the most hostile input on the platform.

## 7.3 JSONB Access — H7

Evidence is stored as JSONB, per `../03_DATABASE/finding_instances.md`.

| Operation | Rule |
|-----------|------|
| Writing evidence | The whole document is a bound parameter |
| Reading a known key | The path is a literal in code |
| Reading a client-specified key | **Not supported** |
| Filtering on a JSONB path | **Not supported in Phase 1** |

The last two are the control. If a client could specify a JSONB path, that path would be part of the statement structure — the same problem as a column name, in a syntax with more edge cases.

`../04_API/findings.md` §5 filters on scalar columns only. Evidence is returned whole and searched client-side if needed. When Phase 2 considers JSONB filtering, the path must come from an allowlist exactly as a column name does.

---

# 8. Raw SQL — H9

## 8.1 Where It Is Permitted

| Context | Permitted | Requirement |
|---------|:---------:|-------------|
| Application query logic | **No** | — |
| Migrations | Yes | §9 |
| A performance-critical aggregate | By exception | Review + bound parameters only |
| Administrative maintenance scripts | Yes | Not client-facing; reviewed |
| Test fixtures | Yes | No client input involved |

## 8.2 If a Raw Query Is Approved

```python
# Acceptable — named bound parameters, no interpolation
stmt = text("""
    SELECT severity, count(*) AS n
    FROM finding_instances
    WHERE scan_session_id = :scan_id
    GROUP BY severity
""")
rows = await session.execute(stmt, {"scan_id": scan_id})
```

| Rule |
|------|
| Bound parameters only — no f-strings, no `%`, no `.format()`, no concatenation |
| Every identifier is a literal in the statement text |
| A security review under `ADR-019` is required |
| A comment records who approved it and why |
| Ownership predicates are included, exactly as in an ORM query |
| The result is validated as if it came from outside |

## 8.3 The Ownership Requirement Is the One Most Likely to Be Missed

A raw aggregate written for a dashboard is easy to write without the ownership join, because the join is verbose and the query "obviously" runs for the current user.

That produces a query that is injection-safe and returns every tenant's data — a **T4** failure through a control nobody thought was involved. `AUTHORIZATION.md` §5.4's predicate rule applies to raw SQL without exception, and §11 lists it as a review item.

## 8.4 The Approval Requirement Is the Point

`text()` in application query logic requires a documented exception rather than being merely discouraged.

Discouraged constructs get used under deadline pressure. A construct requiring an approval record and a code comment is one someone has to consciously decide to add, and `VERIFICATION.md` §14.3 fails CI on an unannotated occurrence.

---

# 9. Migrations — H10

## 9.1 Alembic, With Raw DDL Where Needed

Migrations legitimately need raw SQL for operations the ORM does not express — index creation with specific options, constraint changes, data backfills.

## 9.2 Rules

| Rule | Reason |
|------|--------|
| No client input, ever | Migrations run at deployment, not per request |
| A backfill uses bound parameters | The values may derive from existing untrusted data |
| Reviewed like application code | A migration runs with elevated privilege |
| Run under a dedicated migration role | §10.2 |
| Never generated from a runtime value | A generated migration is a code-execution path |

## 9.3 Backfills Touch Untrusted Data

A migration that transforms existing evidence is operating on scanned-website content.

`UPDATE ... SET x = <interpolated value from a row>` is injection through the database's own contents, which is a real pattern and an easy one to write. Bound parameters apply to migrations for the same reason they apply everywhere.

---

# 10. Containment Through Role Separation — H11

## 10.1 Roles

`../03_DATABASE/DATABASE_SCHEMA.md` §24 and `../10_DEPLOYMENT/DATABASE.md`:

| Role | Grants | Used By |
|------|--------|---------|
| `inspectwp_app` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` on application tables | API and workers |
| `inspectwp_migrate` | DDL plus the above | Alembic, at deployment only |
| `inspectwp_readonly` | `SELECT` on non-sensitive tables | Reporting, analytics |
| `inspectwp_backup` | `SELECT` on everything | Backup jobs |

## 10.2 What the Application Role Cannot Do

| Denied | Consequence of the Denial |
|--------|--------------------------|
| DDL | An injection cannot create a table or a function |
| `UPDATE`/`DELETE` on `audit_events` | **T10** — an injection cannot erase its own traces |
| Superuser | No `COPY TO PROGRAM`, no extension loading |
| Reading other databases | Blast radius is one database |
| `pg_read_file` and similar | No filesystem access via SQL |

## 10.3 Least Privilege Is What Bounds a Successful Injection

If every prevention above failed, the role separation determines the difference between a bad day and a catastrophe.

An injection under `inspectwp_app` can read application data — serious, and **T4**. The same injection under a superuser role can write files, load extensions, execute shell commands via `COPY TO PROGRAM`, and delete the audit trail. The gap between those two outcomes is entirely a `GRANT` that was never issued.

`AUDIT_LOGGING.md` §8.2's requirement that the application role lack `UPDATE` and `DELETE` on audit tables is the most valuable single entry, because it means the record of an intrusion survives the intrusion.

## 10.4 Connection Security

`ENCRYPTION.md` §4.3: TLS required, certificate verified, credentials from configuration, and the database not reachable from outside the internal network per `../10_DEPLOYMENT/ARCHITECTURE.md`.

Not injection prevention, and it bounds what an attacker who obtains credentials can do with them.

---

# 11. Review Checklist

Applied to any change touching data access, per `ADR-019`:

| Item |
|------|
| Every query uses the ORM or Core expression language |
| No f-string, `%`, `.format()`, or `+` appears in any statement |
| Every column reference comes from code or a registry, not from a request |
| Every new filterable field is added to the registry with a type and operators |
| Every new sortable field is added to the sort registry and has an index |
| Ownership is a predicate on every tenant-scoped query, including raw ones |
| Ownership is applied before filters and before pagination |
| Any `text()` carries an approval comment and uses only bound parameters |
| `LIKE`/`ILIKE` patterns escape `%`, `_`, and `\` |
| Search inputs are length-bounded |
| No JSONB path derives from a request |
| Migration backfills use bound parameters |
| No new grant has been added to the application role |

---

# 12. Rules

| Rule | Threat |
|------|--------|
| All application queries use the ORM or Core expression language | H1–H8 |
| Values are always bound parameters; escaping is never the technique | H1 |
| No statement is built by string formatting or concatenation | H1, H9 |
| Column and table names come from code or a closed registry | H1, H2 |
| Filter fields are registry-resolved; an unknown key is `422` | H1 |
| Sort fields have a separate registry and require an index | H2 |
| Sort direction is an enum | H2 |
| Every sort carries a deterministic tiebreaker | H2, T4 |
| Tampered cursors are rejected, never reinterpreted | H3 |
| `LIKE`/`ILIKE` wildcards are escaped | H8 |
| Search inputs are length-bounded | Availability |
| Path parameters are typed `UUID` | H5 |
| Workers use the same ORM; there is no second write path | H6 |
| Client-specified JSONB paths are not supported | H7 |
| `text()` in application logic requires a documented approval | H9 |
| Raw queries include the ownership predicate | T4 |
| Migrations never incorporate client input | H10 |
| Migration backfills use bound parameters | H10 |
| Each component runs under a least-privilege database role | H11 |
| The application role has no DDL and no superuser rights | H11 |
| The application role cannot `UPDATE` or `DELETE` audit records | T10 |

---

# 13. Verification

| Assertion | Type |
|-----------|------|
| The injection corpus in every filter value returns correct results or `422`, never an error or extra rows | Automated |
| An unknown filter field returns `422` | Automated |
| An unknown sort field returns `422` | Automated |
| An unsupported operator returns `422` | Automated |
| A sort direction other than `asc`/`desc` returns `422` | Automated |
| A tampered cursor returns `422` | Automated |
| A search term containing `%` and `_` matches literally | Automated |
| A search term containing `'; DROP TABLE` matches literally and returns no rows | Automated |
| A non-UUID path parameter returns `422` | Automated |
| Evidence containing SQL metacharacters round-trips byte-identically | Automated |
| No source file contains an f-string inside `text()` | Automated, static analysis |
| No source file interpolates into a query string | Automated, static analysis |
| Every `text()` occurrence carries an approval comment | Automated, CI gate |
| Every filterable field in the OpenAPI document exists in the registry | Automated |
| Every sortable field has a supporting index | Automated, `EXPLAIN` |
| The application role cannot execute DDL | Automated, integration |
| The application role cannot `UPDATE` or `DELETE` an audit record | Automated, integration |
| The application role is not a superuser | Automated, integration |
| Every tenant-scoped query includes the ownership predicate | Automated, query-log inspection |

## 13.1 Static Analysis Is the Load-Bearing Check

The corpus tests confirm the current surface is safe. Static analysis is what keeps it safe as the codebase grows.

A CI check that fails on an interpolated query string catches the mistake at authoring time, in the pull request, when the author still has the context. A test suite catches it only if someone wrote a test for the new endpoint — which is exactly the case where the mistake is most likely.

## 13.2 The Registry Check Closes the Documentation Gap

Asserting that every filterable field in the generated OpenAPI document exists in the registry means the API cannot advertise a filter that was implemented outside the allowlist.

`ADR-018`'s contract-diff gate provides the same discipline for endpoints. The pattern generalizes: derive the assertion from the artifact clients actually consume.

---

# 14. Summary

SQL injection prevention here rests on parameterization rather than escaping, and the distinction matters. Escaping tries to make a dangerous value safe inside a statement, which requires getting every character right for every context and encoding. Parameterization keeps the value out of the statement entirely — the database parses once with placeholders, so a value arriving later cannot change a parse tree that is already fixed. The ORM is the delivery mechanism for that, not the control itself, and it is not automatically safe: `text()` with an f-string is valid SQLAlchemy and would undo all of it.

The useful narrowing is that only two surfaces carry real risk. Everything a client sends is a value, and values are parameterized — but a **column name cannot be a bound parameter**, because it is part of the statement's structure. So the audit question is not "is every query parameterized" but "can any request influence a column name", and the answer is no because filter and sort fields resolve through a registry that maps a request-visible key to an actual ORM column object. A request supplies the key; the column comes from code. An unknown key is a `422` before query construction begins, which makes the input unreachable rather than merely validated.

Two things are easy to get wrong in ways that pass an injection test. A raw aggregate written for a dashboard is easy to write without the ownership join, producing a query that is injection-safe and returns every tenant's data — a cross-tenant failure through a control nobody thought was involved. And a migration backfill that interpolates a value read from an existing row is injecting through the database's own contents, which is a real pattern given that the rows in question contain scanned-website content.

Two structural decisions do more than they appear to. Workers use the same ORM as the API, so there is no second, hand-rolled write path in the code handling the most hostile input on the platform — a plausible performance optimization that would have created a second injection surface. And client-specified JSONB paths are simply not supported, because a path is statement structure in a syntax with more edge cases than a column name.

Finally, role separation is what bounds the outcome if every prevention fails. An injection under the application role reads application data, which is serious. The same injection under a superuser writes files, loads extensions, executes shell commands, and deletes the audit trail. The gap between those outcomes is entirely a `GRANT` that was never issued — and the single most valuable entry is that the application role cannot modify audit records, which means the record of an intrusion survives the intrusion.

---

# 15. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `INPUT_VALIDATION.md`
- `AUTHORIZATION.md`
- `API_SECURITY.md`
- `ENCRYPTION.md`
- `AUDIT_LOGGING.md`
- `VERIFICATION.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../03_DATABASE/finding_instances.md`
- `../04_API/FILTERING_AND_SORTING.md`
- `../04_API/PAGINATION.md`
- `../04_API/findings.md`
- `../10_DEPLOYMENT/DATABASE.md`
- `../10_DEPLOYMENT/ARCHITECTURE.md`
- `../10_DEPLOYMENT/BACKUPS.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial SQL Injection Prevention specification |
