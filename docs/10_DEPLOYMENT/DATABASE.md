# InspectWP - Database Deployment

**Project:** InspectWP  
**Document:** PostgreSQL Deployment and Operations  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

PostgreSQL holds everything that matters: users, projects, websites, scan sessions, findings with their evidence, reports, and the audit trail. `ARCHITECTURE.md` §9.2 names it as one of three single points of failure, and `SCALING.md` §8 names it as the component that binds first.

This document specifies its deployment, connection pooling, migration procedure, maintenance, tuning, and upgrade path.

Two properties from elsewhere are enforced here rather than merely assumed. `../08_SECURITY/SQL_INJECTION.md` §10 specifies four database roles whose separation is the containment for a successful injection — §4 creates them, and the most valuable single line is that the application role cannot modify audit records. And `../09_TESTING/INTEGRATION_TESTING.md` §5.4 asserts specific queries use specific indexes, which only holds if the tuning in §8 makes those plans the planner's choice.

---

# 2. Scope

## In Scope

- Deployment configuration
- Role separation and privileges
- Migration procedure, including destructive changes
- Connection pooling
- Maintenance: vacuum, analyze, reindex
- Performance tuning
- Monitoring queries
- Major version upgrades

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Schema definition | `../03_DATABASE/` |
| Backup and restore | `BACKUPS.md` |
| Service composition | `DOCKER_COMPOSE.md` §6.14 |
| Query construction safety | `../08_SECURITY/SQL_INJECTION.md` |
| Query benchmarks | `../09_TESTING/PERFORMANCE_TESTING.md` §6 |

---

# 3. Deployment

## 3.1 Configuration

| Property | Value |
|----------|-------|
| Version | PostgreSQL 16 |
| Image | `postgres:16-alpine`, pinned by digest |
| Data volume | `pgdata`, host-encrypted |
| Configuration | A mounted file, version-controlled |
| Network | `data` only, `internal: true` |
| Published ports | **None** in production |
| Data checksums | Enabled at initialization |
| TLS | Required, with certificate verification |

## 3.2 Not Reachable From Outside the Data Network

`DOCKER_COMPOSE.md` §6.2. No published port, and the `data` network has no external route.

`../08_SECURITY/ENCRYPTION.md` §4.3 additionally requires `sslmode=verify-full` on every connection — so even within the network, a connection is authenticated rather than merely encrypted. `require` would accept any certificate, which stops passive interception and not an active one.

## 3.3 Data Checksums Cannot Be Enabled Later

`--data-checksums` at `initdb` time, per `DOCKER_COMPOSE.md` §6.15.

Enabling it later requires recreating the cluster. It detects silent page-level corruption, and the failure it guards against is the one where corruption propagates into every retained backup before anyone notices — which `BACKUPS.md` §9's restore verification would only catch after the fact.

## 3.4 Configuration Lives in a Mounted File

Not command-line flags. `postgresql.conf` is version-controlled, reviewable, and diffable.

A tuning change made by flag is invisible in a code review and lost on a container recreation.

---

# 4. Roles

## 4.1 Four Roles

`../08_SECURITY/SQL_INJECTION.md` §10.1 and `../03_DATABASE/DATABASE_SCHEMA.md` §24.

| Role | Grants | Used By |
|------|--------|---------|
| `inspectwp_app` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` on application tables | API, workers |
| `inspectwp_migrate` | DDL plus the above | Alembic, at deployment only |
| `inspectwp_readonly` | `SELECT` on non-sensitive tables | Analytics |
| `inspectwp_backup` | `SELECT` on everything, plus replication | Backup jobs |

## 4.2 Creation

```sql
-- Application role — no DDL, no superuser
CREATE ROLE inspectwp_app LOGIN PASSWORD :'app_password';
GRANT CONNECT ON DATABASE inspectwp TO inspectwp_app;
GRANT USAGE ON SCHEMA public TO inspectwp_app;
GRANT SELECT, INSERT, UPDATE, DELETE
  ON ALL TABLES IN SCHEMA public TO inspectwp_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO inspectwp_app;

-- Audit tables: append-only for the application
REVOKE UPDATE, DELETE ON audit_events FROM inspectwp_app;

-- Future tables inherit the same grants
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO inspectwp_app;

-- Migration role — DDL, used only by the one-shot migrate service
CREATE ROLE inspectwp_migrate LOGIN PASSWORD :'migrate_password';
GRANT ALL PRIVILEGES ON DATABASE inspectwp TO inspectwp_migrate;
GRANT ALL PRIVILEGES ON SCHEMA public TO inspectwp_migrate;
```

## 4.3 The `REVOKE` on `audit_events` Is the Most Valuable Line

`../08_SECURITY/SQL_INJECTION.md` §10.2 and `../08_SECURITY/AUDIT_LOGGING.md` §8.2.

An application with no `UPDATE` or `DELETE` on `audit_events` cannot modify an audit record through any bug, any injection, or any well-intentioned refactor. The capability does not exist in the credential the application holds.

That is stronger than the hash chaining in `../08_SECURITY/AUDIT_LOGGING.md` §8.3: chaining *detects* tampering, while the missing grant *prevents* it. Detection is what remains if the database itself is compromised, which is the narrower case chaining exists for.

`../09_TESTING/INTEGRATION_TESTING.md` §5.9 asserts both revocations directly.

## 4.4 Default Privileges Cover Future Tables

Without `ALTER DEFAULT PRIVILEGES`, a table created by a later migration has no grants for `inspectwp_app` — the application fails on first access to it.

The likely reaction to that failure is a hurried `GRANT ALL`, which would restore DDL to the application role. Setting default privileges once avoids the situation.

**A new audit table needs its own explicit `REVOKE`.** Default privileges grant `UPDATE` and `DELETE`, so a future audit table inherits them. `DATABASE.md`'s migration checklist in §5.5 includes it, and `PRODUCTION_CHECKLIST.md` §3 verifies it.

## 4.5 The Application Role Is Not a Superuser

`../08_SECURITY/SQL_INJECTION.md` §10.2's blast-radius argument: an injection under `inspectwp_app` reads application data, which is serious. The same injection under a superuser writes files, loads extensions, executes shell commands via `COPY TO PROGRAM`, and deletes the audit trail.

The gap between those outcomes is entirely a grant that was never issued.

## 4.6 `inspectwp_readonly` Excludes Sensitive Tables

No access to `users`, `auth_sessions`, or `finding_instances.evidence`.

`../08_SECURITY/AUTHORIZATION.md` §4.2 denies administrators access to tenant findings, and an analytics role with `SELECT` on everything would be a way around that — a reporting query joining findings to users reconstructs exactly what the direct-access rule prevents.

---

# 5. Migrations

## 5.1 Alembic, Under the Migration Role

`DOCKER_COMPOSE.md` §6.7's one-shot `migrate` service, connecting as `inspectwp_migrate`.

## 5.2 The Sequence

```
Deployment begins
      │
      ▼
migrate service starts · connects as inspectwp_migrate
      │
      ▼
alembic upgrade head
      │
      ├── non-zero exit ──► deployment STOPS · ARCHITECTURE.md §10.1
      │
      ▼ exit 0
api · workers · frontend start
```

## 5.3 Migrations Run Before the Application Restarts

`ARCHITECTURE.md` §10.1. Additive migrations are backward-compatible, so the previous version continues working against the new schema during the rolling restart.

Starting the API against an un-migrated schema produces errors that look like application defects and are considerably harder to diagnose than a clear migration failure.

## 5.4 Only Additive Migrations in a Rollback-Eligible Release

`RELEASE_PROCESS.md` §8's constraint.

| Additive | Destructive |
|----------|-------------|
| Add a nullable column | Drop a column |
| Add a table | Drop a table |
| Add an index | Rename a column |
| Add a constraint that existing data satisfies | Narrow a type |
| Add an enum value | Remove an enum value |
| Widen a type | Add a `NOT NULL` without a default |

A rollback across a destructive migration is a data-loss event, because the previous application version expects a column the migration removed.

## 5.5 The Migration Checklist

| Item |
|------|
| Tested forward on a production-sized dataset |
| Tested backward — a working `downgrade` |
| Tested forward again — idempotent |
| Index creation uses `CONCURRENTLY` — §5.7 |
| No table lock exceeding 1 second on production data volumes |
| A backfill uses bound parameters — `../08_SECURITY/SQL_INJECTION.md` §9.3 |
| A new audit table has explicit `REVOKE UPDATE, DELETE` |
| Model and migration parity asserted — `../09_TESTING/INTEGRATION_TESTING.md` §5.5 |
| Destructive changes follow the two-phase sequence in §7 |

## 5.6 Production-Sized Testing Is Not Optional

`../09_TESTING/TEST_STRATEGY.md` §7.5 makes it a release gate.

A migration that is instant on a hundred rows can lock a table for minutes on a million. A table lock during a deployment is an outage, and it is discovered at exactly the wrong moment.

## 5.7 Index Creation Uses `CONCURRENTLY`

```python
def upgrade() -> None:
    op.create_index(
        "ix_finding_instances_scan_severity_id",
        "finding_instances",
        ["scan_session_id", "severity", "id"],
        postgresql_concurrently=True,
    )
```

A plain `CREATE INDEX` takes an `ACCESS EXCLUSIVE`-adjacent lock that blocks writes for the duration. On `finding_instances` — the largest table — that is a write outage.

`CONCURRENTLY` is slower and does not block. It requires the migration to run outside a transaction, so Alembic needs `autocommit_block()`.

**A `CONCURRENTLY` index creation can fail and leave an invalid index.** `INVALID` indexes are not used by the planner and must be dropped and recreated. §9.4's monitoring query detects them, because an invalid index silently removes the performance property that `../09_TESTING/INTEGRATION_TESTING.md` §5.4 asserts.

## 5.8 Model and Migration Parity Is Asserted

`../09_TESTING/INTEGRATION_TESTING.md` §5.5.

A developer who changes a model without generating a migration produces code that works locally — SQLAlchemy created the table — and fails on deploy. A single test prevents a recurring class of deployment failure.

---

# 6. Connection Pooling

## 6.1 Application-Side Pooling

SQLAlchemy's pool, sized per replica.

| Setting | Value | Reasoning |
|---------|------:|-----------|
| `pool_size` | 10 | Per API replica |
| `max_overflow` | 5 | Burst capacity |
| `pool_timeout` | 10 s | Queue rather than error |
| `pool_recycle` | 1800 s | Below any idle timeout |
| `pool_pre_ping` | `true` | Detect a stale connection |

## 6.2 Total Connections Are Bounded Below `max_connections`

```
api        3 replicas × (10 + 5)   = 45
worker-scan 2 workers × (5 + 3)    = 16
worker-report 1 × (3 + 2)          =  5
worker-beat 1 × (2 + 1)            =  3
migrate    transient               =  2
backup     transient               =  2
readonly   occasional              =  5
                                   ───
                                     78
max_connections                     = 100
```

Twenty-two connections of headroom. Exceeding `max_connections` produces connection refusals that appear as application errors with no obvious cause — and the failure arrives during peak load, when a burst pushes every pool to `max_overflow` simultaneously.

## 6.3 `pool_timeout` Queues Rather Than Erroring

`../09_TESTING/LOAD_TESTING.md` §9.1 asserts that pool saturation queues rather than producing an error, and that exhaustion produces `503` rather than a hung request.

Ten seconds is long enough to absorb a burst and short enough that a genuinely exhausted pool surfaces as an error rather than an indefinite hang.

## 6.4 `pool_pre_ping` Costs a Round Trip and Prevents a Class of Error

A connection idle across a PostgreSQL restart is stale. Without pre-ping, the first query on it fails with a confusing error rather than the pool transparently replacing it.

The round trip is sub-millisecond on the `data` network, and the alternative is intermittent errors after every database restart.

## 6.5 No External Connection Pooler in Phase 1

PgBouncer would allow more application replicas per database connection.

| Consideration | Assessment |
|--------------|-----------|
| Current connection count | 78 of 100 — adequate headroom |
| Additional component to operate | Real cost |
| Transaction pooling breaks `SELECT ... FOR UPDATE` semantics? | No, in transaction mode — but it breaks session state |
| Prepared statement handling | Requires care with SQLAlchemy |

`SCALING.md` §8.3 introduces PgBouncer when replica count makes connections the binding constraint. Adding it now would be complexity without benefit — and transaction-mode pooling interacts subtly with the row locks in `../04_API/RATE_LIMITING.md` §7.4, which is a reason to defer it deliberately rather than casually.

---

# 7. Destructive Changes

## 7.1 The Two-Phase Sequence

A column cannot be dropped in the same release that stops using it, because during a rolling restart both versions run simultaneously.

```
Release N
      │  Application stops reading and writing the column.
      │  The column remains in the schema.
      │  Rollback to N-1 is safe — the column is still there.
      ▼
Release N+1
      │  Migration drops the column.
      │  Rollback to N is safe — N did not use it.
      ▼
Done
```

## 7.2 Why One Phase Fails

During a rolling restart within a single release, old replicas still reference the dropped column. Requests routed to them fail.

`ARCHITECTURE.md` §10.2 replaces one replica at a time precisely so there is no simultaneous-cutover moment — which means there is always an interval where both versions are live.

## 7.3 Renames Are Two Additive Steps

A rename is a drop plus an add. So:

```
Release N    · add the new column · write to both · read from the old
Release N+1  · read from the new · still write to both
Release N+2  · stop writing the old
Release N+3  · drop the old
```

Four releases for a rename. That is the cost of zero-downtime deployment, and it is why `../03_DATABASE/DATABASE_SCHEMA.md`'s naming decisions matter — a name chosen carefully once avoids this entirely.

## 7.4 Check Identifiers Are Never Renamed

`../09_TESTING/REGRESSION_TESTING.md` §5.4 makes it a rule rather than a cost.

`finding_instances` stores check identifiers on historical findings, and `../02_SCANNER/SCANNER_CATALOG.md` §12 maps them to knowledge base entries. Renaming would orphan every historical finding, which is not a migration problem but a data-integrity one.

## 7.5 Adding `NOT NULL` Requires Three Steps

```
① Add the column as nullable, with a default for new rows
② Backfill existing rows in batches — §7.6
③ Add the NOT NULL constraint, now satisfied by all rows
```

Adding `NOT NULL` directly requires a full table scan under a lock. On `finding_instances` that is a write outage.

## 7.6 Backfills Run in Batches

```python
while True:
    updated = op.get_bind().execute(sa.text("""
        UPDATE finding_instances SET new_column = :value
        WHERE id IN (
            SELECT id FROM finding_instances
            WHERE new_column IS NULL LIMIT 5000
        )
    """), {"value": default_value}).rowcount
    if updated == 0:
        break
```

A single `UPDATE` over millions of rows holds locks and generates a large WAL burst — which can stall replication and fill the archive.

Batched updates keep each transaction short. Note the bound parameter: `../08_SECURITY/SQL_INJECTION.md` §9.3 requires it, because a backfill operates on data that originated from scanned websites.

---

# 8. Tuning

## 8.1 Configuration for 8 GB Allocated

| Setting | Value | Reasoning |
|---------|-------|-----------|
| `shared_buffers` | `2GB` | 25% of allocated memory |
| `effective_cache_size` | `6GB` | 75% — a planner hint, not an allocation |
| `work_mem` | `32MB` | Per sort or hash node |
| `maintenance_work_mem` | `512MB` | Vacuum and index builds |
| `max_connections` | `100` | §6.2 |
| `random_page_cost` | `1.1` | SSD storage |
| `effective_io_concurrency` | `200` | SSD |
| `wal_compression` | `on` | Smaller WAL, cheaper archiving |
| `checkpoint_completion_target` | `0.9` | Spread checkpoint I/O |
| `max_wal_size` | `4GB` | Fewer checkpoints |
| `default_statistics_target` | `100` | Planner accuracy |
| `log_min_duration_statement` | `500ms` | Slow query logging |
| `log_lock_waits` | `on` | Contention diagnosis |
| `log_checkpoints` | `on` | I/O diagnosis |
| `track_io_timing` | `on` | Required by `pg_stat_statements` |

## 8.2 `work_mem` Is Per Node, Not Per Query

The setting most often misunderstood and the easiest way to exhaust memory.

A single query with three sort nodes across five parallel workers can allocate `15 × work_mem`. At 32 MB that is 480 MB for one query.

Thirty-two megabytes is conservative for an 8 GB allocation. Raising it to speed up one reporting query risks memory exhaustion under concurrency, and `../09_TESTING/PERFORMANCE_TESTING.md` §6 measures whether the indexes make large sorts unnecessary in the first place — which is the better fix.

## 8.3 `random_page_cost` at 1.1 Is What Makes Index Plans Win

The default of 4.0 assumes spinning disks, where a random read costs four times a sequential one. On SSD the ratio is close to 1.

With the default, the planner over-estimates index scan cost and chooses sequential scans on medium-sized tables. `../09_TESTING/INTEGRATION_TESTING.md` §5.4 asserts specific queries use specific indexes, and that assertion would fail — or worse, pass in a small test dataset and fail in production where the table is large enough for the planner to reconsider.

This single setting is the most likely cause of a query that is fast in testing and slow in production.

## 8.4 `log_min_duration_statement` at 500 ms

`../09_TESTING/PERFORMANCE_TESTING.md` §4's slowest database target is the score aggregation at 50 ms p95. Anything over 500 ms is an outlier worth seeing.

Logging every statement would produce unusable volume and would itself become a performance problem.

## 8.5 `log_lock_waits` Diagnoses the Quota Lock

`../04_API/RATE_LIMITING.md` §7.4's row lock on quota counters is deliberate contention.

`../09_TESTING/LOAD_TESTING.md` §9.2 measures whether it stays bounded — a correct lock that serializes a hundred concurrent requests is correct and unusable. `log_lock_waits` is how the production version of that question is answered.

## 8.6 `pg_stat_statements` Is Enabled

```
shared_preload_libraries = 'pg_stat_statements'
pg_stat_statements.max = 5000
pg_stat_statements.track = top
```

`OBSERVABILITY.md` §6 uses it for query-level metrics. Without it, "the database is slow" cannot be attributed to a specific query.

---

# 9. Maintenance

## 9.1 Autovacuum Tuned for Append-Heavy Tables

`ADR-010`'s immutability means `finding_instances` and `scan_sessions` are append-only. They accumulate rows and generate few dead tuples.

```
autovacuum_vacuum_scale_factor = 0.1
autovacuum_analyze_scale_factor = 0.05
autovacuum_vacuum_cost_limit = 1000
```

## 9.2 `analyze` Matters More Than `vacuum` Here

An append-only table has little to vacuum and its statistics go stale quickly — every insert shifts the distribution of `detected_at` and the row count.

Stale statistics make the planner choose badly, and `../09_TESTING/PERFORMANCE_TESTING.md` §5.3's plan recording is how a planner regression is distinguished from a data-volume one. Hence the lower `analyze` scale factor: statistics refresh at 5% growth rather than 10%.

## 9.3 Transaction ID Wraparound Is Monitored

An append-only workload with long-lived transactions can approach wraparound, which triggers an emergency vacuum that blocks writes.

```sql
SELECT datname, age(datfrozenxid) AS xid_age
FROM pg_database ORDER BY xid_age DESC;
```

`MONITORING.md` §7 alerts above 1 billion. It is a slow-developing condition with an abrupt and severe consequence, which is exactly the profile requiring proactive monitoring rather than reactive response.

## 9.4 Invalid Indexes Are Detected

```sql
SELECT indexrelid::regclass AS index_name, indrelid::regclass AS table_name
FROM pg_index WHERE NOT indisvalid;
```

§5.7's `CONCURRENTLY` failure mode. An invalid index is ignored by the planner, so the query that depended on it silently reverts to a sequential scan.

Checked after every deployment containing an index migration, and by `MONITORING.md` §7 continuously.

## 9.5 Index Bloat Is Reviewed Quarterly

Append-only tables with UUID primary keys produce random insertion points, which fragments B-tree indexes over time.

`REINDEX CONCURRENTLY` rebuilds without blocking. Quarterly rather than continuously, because the effect develops slowly and the operation is not free.

**This is a cost of `ADR-005`'s UUID choice**, and it is worth naming: sequential integers would insert at the right edge of the index and bloat less. The anti-enumeration benefit is judged worth a quarterly maintenance operation.

## 9.6 Long-Running Queries Are Terminated

```
statement_timeout = 30s              # application role
idle_in_transaction_session_timeout = 60s
```

A query held open indefinitely blocks vacuum, holds locks, and contributes to wraparound risk.

The migration role is exempt from `statement_timeout`, because a legitimate migration can exceed thirty seconds. That exemption is scoped to the role rather than set globally.

---

# 10. Major Version Upgrades

## 10.1 A Planned Window, Not Zero-Downtime

`README.md` §2.5 lists it among the honest exceptions to the zero-downtime claim.

`pg_upgrade` with `--link` completes in minutes for a database of this size, and it requires PostgreSQL to be stopped. Logical replication could achieve near-zero downtime at substantially more operational complexity, and it is not justified at this scale.

## 10.2 The Procedure

```
① Announce the window
② Verify a fresh backup and a successful test restore     BACKUPS.md §8
③ Stop the application — keep PostgreSQL running
④ Take a final backup
⑤ Stop PostgreSQL
⑥ pg_upgrade --link --check   (dry run)
⑦ pg_upgrade --link
⑧ Start the new PostgreSQL
⑨ ANALYZE the entire database                             §10.4
⑩ Verify: row counts · index validity · a sample query plan
⑪ Start the application
⑫ Elevated monitoring for 24 hours
⑬ Remove the old data directory after 7 days              §10.5
```

## 10.3 A Test Restore Precedes the Upgrade

Step ② is not a formality. `pg_upgrade --link` modifies the old data directory in place, so a failure mid-upgrade can leave neither cluster usable.

The backup is the only recovery path, and `BACKUPS.md` §9's argument applies: a backup that has never been restored is a hypothesis.

## 10.4 `ANALYZE` After Upgrade Is Mandatory

`pg_upgrade` does not carry statistics forward. A freshly upgraded cluster has none, so the planner guesses.

Skipping step ⑨ produces a database that is dramatically slower immediately after an upgrade — which reads as an upgrade regression and is actually missing statistics.

## 10.5 The Old Data Directory Is Retained for Seven Days

`--link` uses hard links, so the old directory is not a usable independent copy — but its metadata assists diagnosis if a problem surfaces days later.

Deleting it immediately removes that. Seven days covers the period in which a subtle issue would emerge.

## 10.6 Minor Upgrades Are Routine

A minor version — 16.3 to 16.4 — requires only a restart. `DOCKER_COMPOSE.md`'s digest-pinned image is updated and the container recreated.

Applied within thirty days of release, and within seven days for a security release. `PRODUCTION_CHECKLIST.md` §3 tracks it.

---

# 11. Monitoring Queries

`MONITORING.md` §7 and `OBSERVABILITY.md` §6 consume these.

| Signal | Query Basis | Alert |
|--------|-------------|-------|
| Connection utilization | `pg_stat_activity` count vs `max_connections` | >80% |
| Longest transaction | `max(now() - xact_start)` | >5 min |
| Cache hit ratio | `pg_statio_user_tables` | <95% |
| Slowest queries | `pg_stat_statements` by mean time | Trend |
| Table bloat | `pg_stat_user_tables` dead tuples | >20% |
| Index bloat | `pgstattuple` | Quarterly review |
| Invalid indexes | `pg_index` where not `indisvalid` | Any |
| Transaction ID age | `age(datfrozenxid)` | >1e9 |
| Replication lag | `pg_stat_replication` | >30 s, if a replica exists |
| Lock waits | `pg_locks` not granted | >10 s |
| Database size growth | `pg_database_size` | Trend |
| Failed connections | `pg_stat_database.xact_rollback` | Spike |
| WAL archive lag | Archive directory age | >5 min |

## 11.1 Cache Hit Ratio Below 95% Means `shared_buffers` Is Too Small

Or the working set has outgrown memory, which is the same signal with a different remedy.

`SCALING.md` §8 uses it as the primary indicator that PostgreSQL needs more memory — the first vertical scaling step, and the one that binds before CPU.

## 11.2 WAL Archive Lag Is a Backup Signal, Not a Database One

`BACKUPS.md` §5's point-in-time recovery depends on continuous WAL archiving.

Archive lag means the recovery point objective is not being met — the fifteen-minute RPO in `BACKUPS.md` §7 silently becomes whatever the lag is. The database keeps working, which is what makes this a signal worth alerting on rather than one that announces itself.

---

# 12. Rules

| Rule |
|------|
| PostgreSQL 16, image pinned by digest |
| Not reachable outside the `data` network; no published port in production |
| Every connection uses `sslmode=verify-full` |
| `--data-checksums` enabled at initialization |
| Configuration is a version-controlled mounted file |
| Four roles with separated privileges |
| The application role has no DDL and is not a superuser |
| `UPDATE` and `DELETE` on `audit_events` are revoked from the application role |
| Default privileges cover future tables; new audit tables need explicit revocation |
| The read-only role excludes users, sessions, and evidence |
| Migrations run under the migration role, as a one-shot, before the application starts |
| A failed migration stops the deployment |
| Rollback-eligible releases contain only additive migrations |
| Migrations are tested forward, backward, and forward again on production-sized data |
| Index creation uses `CONCURRENTLY` |
| Invalid indexes are detected after every index migration |
| Destructive changes use the two-phase sequence |
| Renames take four releases; check identifiers are never renamed |
| `NOT NULL` additions take three steps |
| Backfills run in batches with bound parameters |
| Total pool connections stay well below `max_connections` |
| `pool_timeout` queues; exhaustion produces `503` |
| `random_page_cost` is set for SSD |
| `work_mem` is conservative because it is per node |
| `pg_stat_statements` is enabled |
| `analyze` scale factor is lower than `vacuum` for append-only tables |
| Transaction ID age and invalid indexes are monitored continuously |
| Index bloat is reviewed quarterly |
| `statement_timeout` applies to the application role, not the migration role |
| A major upgrade is a planned window preceded by a verified test restore |
| `ANALYZE` runs after every major upgrade |
| Minor upgrades within 30 days, or 7 for a security release |

---

# 13. Summary

The database deployment is where two properties specified elsewhere become real. The four-role separation is the containment for a successful SQL injection, and its most valuable single line is the `REVOKE UPDATE, DELETE ON audit_events` from the application role — because that means the record of an intrusion survives the intrusion, and it is stronger than hash chaining: chaining detects tampering while a missing grant prevents it. The second property is index usage: the integration suite asserts specific queries use specific indexes, and that only holds if `random_page_cost` is set for SSD, since the default of 4.0 makes the planner over-estimate index cost and choose sequential scans. That one setting is the most likely cause of a query that is fast in testing and slow in production.

Migration discipline is shaped by the rolling restart. Because replicas are replaced one at a time, there is always an interval where two application versions are live — so a column cannot be dropped in the same release that stops using it, and a rename is four releases of additive steps. That cost is why check identifiers are never renamed at all: they are stored on historical findings and mapped to knowledge base entries, so a rename would orphan every historical finding, making it a data-integrity problem rather than a migration one.

Two operational hazards are specific to this schema. `CONCURRENTLY` index creation avoids a write outage on the largest table and can fail leaving an **invalid index** — ignored by the planner, so the query that depended on it silently reverts to a sequential scan with no error anywhere. And append-only tables need `analyze` more than `vacuum`: there are few dead tuples to reclaim, while every insert shifts the distribution of `detected_at`, so stale statistics are the real risk and the analyze threshold is set lower than the vacuum one.

Two costs are named rather than absorbed silently. UUID primary keys fragment B-tree indexes because insertions land at random points, which is why index bloat gets a quarterly `REINDEX CONCURRENTLY` — the anti-enumeration benefit of UUIDs is judged worth that maintenance. And an external connection pooler is deliberately deferred: 78 of 100 connections leaves adequate headroom, and transaction-mode pooling interacts subtly with the row locks used for quota enforcement, which is a reason to add PgBouncer deliberately when replica count demands it rather than casually now.

Finally, two monitoring signals are worth more than they appear. Cache hit ratio below 95% is the primary indicator that PostgreSQL needs more memory, which is the vertical scaling step that binds before CPU. And WAL archive lag is a *backup* signal rather than a database one — the database keeps working normally while the fifteen-minute recovery point objective silently becomes whatever the lag is, which is precisely the kind of failure that never announces itself.

---

# 14. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ENVIRONMENT_VARIABLES.md`
- `DOCKER_COMPOSE.md`
- `BACKUPS.md`
- `MONITORING.md`
- `OBSERVABILITY.md`
- `SCALING.md`
- `RELEASE_PROCESS.md`
- `PRODUCTION_CHECKLIST.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../04_API/RATE_LIMITING.md`
- `../08_SECURITY/AUTHORIZATION.md`
- `../08_SECURITY/SQL_INJECTION.md`
- `../08_SECURITY/AUDIT_LOGGING.md`
- `../08_SECURITY/ENCRYPTION.md`
- `../09_TESTING/TEST_STRATEGY.md`
- `../09_TESTING/INTEGRATION_TESTING.md`
- `../09_TESTING/PERFORMANCE_TESTING.md`
- `../09_TESTING/LOAD_TESTING.md`
- `../09_TESTING/REGRESSION_TESTING.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Database Deployment specification |
