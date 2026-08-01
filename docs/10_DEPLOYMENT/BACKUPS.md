# InspectWP - Backups

**Project:** InspectWP  
**Document:** Backup and Recovery  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`README.md` §2.6 states the governing principle: **a backup that has never been restored is a hypothesis.**

`ARCHITECTURE.md` §9.2 names Nginx, PostgreSQL, and Redis as single points of failure on a single host, and §9.3 makes a host failure a recovery scenario rather than a failover. That means the backups in this document are not a secondary safeguard — they are the primary recovery mechanism for the platform's most likely serious failure.

Two properties are enforced here that would otherwise be decorative. `../08_SECURITY/ENCRYPTION.md` §5.4 requires backup encryption **with the key held apart from the backups**, because a key stored alongside them makes the encryption pointless — §5.4 here specifies the separation and §9 verifies it. And `../08_SECURITY/PRIVACY.md` §8.3 requires deleted data to age out of backups rather than being edited out, with the window disclosed to users.

---

# 2. Scope

## In Scope

- What is backed up and what deliberately is not
- Database backups: base and continuous WAL
- Configuration and certificate backups
- Report artifact backups
- Encryption and key separation
- Retention
- Recovery objectives
- Restore procedures
- Verification
- Disaster recovery

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Database deployment | `DATABASE.md` |
| Redis persistence | `REDIS.md` §5 |
| Key management | `../08_SECURITY/ENCRYPTION.md` §8 |
| Retention as a privacy obligation | `../08_SECURITY/PRIVACY.md` §8 |
| Incident procedure | `../08_SECURITY/INCIDENT_RESPONSE.md` |

---

# 3. Inventory

| Asset | Backed Up | Method | Frequency |
|-------|:---------:|--------|-----------|
| PostgreSQL data | **Yes** | `pg_basebackup` + WAL archiving | Daily base, continuous WAL |
| Report artifacts | **Yes** | Object storage versioning + cross-region copy | Continuous |
| Configuration and secrets | **Yes** | Encrypted archive | On change, weekly minimum |
| TLS certificates | **Yes** | With configuration | With configuration |
| Redis data | **No** | — | §3.2 |
| Container images | **No** | Rebuilt from source | — |
| Application logs | **No** | 30-day retention is the policy | — |
| Audit events | **Yes** | Within the database backup | — |

## 3.1 Audit Events Are the Longest-Lived Data

`../08_SECURITY/AUDIT_LOGGING.md` §9 retains them for seven years, against 35 days of backup retention.

That is not a contradiction: the audit events live in PostgreSQL and are covered by the database backup like everything else. What matters is that a restore from a 35-day-old backup would lose the most recent audit records — so §7.2's recovery point objective applies to the audit trail too, and `../08_SECURITY/INCIDENT_RESPONSE.md` §5.4's scoping depends on it.

## 3.2 Redis Is Deliberately Not Backed Up

`REDIS.md` §5.4 and `DOCKER_COMPOSE.md` §7.2.

| Contents | On Loss |
|----------|---------|
| Rate-limit counters | Reset — briefly permissive, self-correcting |
| AI cache | Regenerated at cost |
| Token denylist | Revoked sessions valid for ≤15 min |
| Per-domain counters | Reset — **scans refused**, fail closed |
| Celery queues | Reconciled from the database — `CELERY.md` §10.3 |

Restoring stale rate-limit counters and stale queue state would be worse than starting clean. The only entry with a security consequence is the denylist, bounded at fifteen minutes by the token lifetime, and AOF persistence narrows it further.

## 3.3 Container Images Are Not Backed Up

`README.md` §2.1: production must be reconstructable from the repository plus the secret store.

Images are rebuilt from a pinned commit. `DOCKER.md` §9.3 retains SHA-tagged images in the registry for a year, which serves rollback rather than disaster recovery — if the registry were lost, the images rebuild from source.

## 3.4 Application Logs Are Not Backed Up

Thirty-day retention is the policy, not an accident of rotation — `../08_SECURITY/AUDIT_LOGGING.md` §3.

Backing up diagnostic logs for seven years would contradict the minimization argument in `../08_SECURITY/PRIVACY.md` §8, and `../08_SECURITY/AUDIT_LOGGING.md` §3.2 is explicit that application logs are not evidence: they may be sampled, truncated, or lost during an aggregator outage.

The audit stream is what must survive, and it does.

---

# 4. Database Backups

## 4.1 Two Mechanisms

```
Continuous:  WAL archiving
      │  every segment, or every 60 s whichever first
      │  enables point-in-time recovery
      ▼
Daily:       pg_basebackup
      │  a full consistent snapshot
      │  the starting point for WAL replay
      ▼
Restore = the most recent base + WAL up to a chosen point
```

## 4.2 WAL Archiving Configuration

```
archive_mode = on
archive_command = '/usr/local/bin/archive-wal.sh %p %f'
archive_timeout = 60s
wal_level = replica
wal_compression = on
```

## 4.3 `archive_timeout` Bounds the Recovery Point

Without it, a WAL segment is archived only when it fills — 16 MB by default. On a quiet system that could take hours.

Sixty seconds means the recovery point objective in §7.2 is bounded by time rather than by write volume, which is what makes a fifteen-minute RPO achievable during low activity.

## 4.4 The Archive Command Must Be Idempotent and Must Fail Loudly

```bash
#!/usr/bin/env bash
set -euo pipefail
src="$1"; name="$2"

# Refuse to overwrite — a duplicate name means something is wrong
if aws s3api head-object --bucket "$WAL_BUCKET" --key "wal/$name" >/dev/null 2>&1; then
    exit 0                      # already archived; idempotent success
fi

gzip -c "$src" | \
  openssl enc -aes-256-cbc -pbkdf2 -pass "file:$BACKUP_KEY_PATH" | \
  aws s3 cp - "s3://$WAL_BUCKET/wal/$name.gz.enc"
```

**A failing `archive_command` causes PostgreSQL to retain WAL indefinitely**, which eventually fills the disk and stops the database. That is the correct behaviour — the alternative would be silently discarding WAL and losing the ability to recover — and it is why §9.3 alerts on archive lag.

## 4.5 Base Backups Use a Dedicated Role

`inspectwp_backup`, per `DATABASE.md` §4.1: `SELECT` on everything plus replication.

Not the application role and not a superuser. A compromised backup credential can read everything and cannot write anything.

## 4.6 Base Backups Are Verified for Consistency on Creation

`pg_verifybackup` runs immediately after each base backup.

A base backup that is corrupt at creation is worse than no backup, because it consumes retention and provides false confidence. Verifying at creation means the failure is known within minutes rather than during a recovery.

`DOCKER_COMPOSE.md` §6.15's `--data-checksums` is the complementary control: it detects page-level corruption *before* it propagates into every retained backup.

---

# 5. Encryption

## 5.1 Everything Is Encrypted

| Backup | Cipher | Key |
|--------|--------|-----|
| Base backup | AES-256 | `BACKUP_ENCRYPTION_KEY` |
| WAL segments | AES-256 | Same |
| Configuration archive | AES-256 | Same |
| Report artifacts | Server-side AES-256 | `STORAGE_ENCRYPTION_KEY` — envelope |

## 5.2 Backups Contain Password Hashes and Every Token Hash

`../08_SECURITY/ENCRYPTION.md` §5.4. A database backup holds Argon2id hashes, refresh token hashes, share token hashes, and finding evidence.

The evidence is the part most easily overlooked: `../08_SECURITY/SECURITY_ARCHITECTURE.md` §6.6 treats third-party secrets held in evidence as a first-class asset, and a backup file is a complete copy of all of it in one object.

## 5.3 The Configuration Archive Contains Every Secret

By definition. `../08_SECURITY/SECRETS_MANAGEMENT.md` §10.5.

| Rule |
|------|
| Encrypted, mandatory, with no unencrypted option |
| Access restricted to operators and audited |
| Retention shorter than database backups — §6.3 |
| Restore tested quarterly into an isolated environment |

## 5.4 The Backup Key Is Not on the Backup Host

The requirement that makes backup encryption meaningful rather than decorative.

`../08_SECURITY/ENCRYPTION.md` §5.4: storing the key alongside the backups is common — in the same bucket, on the same host, or in the same configuration file the backup script reads — and it makes the encryption pointless.

| Where the key lives | Where it does not |
|---------------------|-------------------|
| A separate secret store | The backup bucket |
| Retrieved at restore time by an operator | The backup host's filesystem |
| Distinct from `STORAGE_ENCRYPTION_KEY` | The configuration archive it encrypts |

**The last is the recursive trap**: the configuration archive contains `BACKUP_ENCRYPTION_KEY`, so a restore of that archive requires the key it contains. The key must be retrievable independently, which is why §8.4's procedure retrieves it first.

`../09_TESTING/TEST_STRATEGY.md` §12 lists "the backup key is absent from the backup host" as a quarterly manual verification, and §9.2 here is where it happens.

## 5.5 The Backup Key Rotates Annually

`../08_SECURITY/SECRETS_MANAGEMENT.md` §12.5's reasoning applies: rotating a data-encryption key requires re-encrypting the data it protects.

For backups the resolution is simpler than the artifact envelope scheme — new backups use the new key, and the old key is retained until the last backup encrypted with it ages out of retention. After 35 days no backup needs the old key, and it is destroyed.

That means the old key must be retained for at least the retention period, which is a constraint worth stating: destroying it early makes every backup in the window unrecoverable.

---

# 6. Retention

## 6.1 Schedule

| Backup | Retention |
|--------|----------:|
| Base backups, daily | 35 days |
| Base backups, weekly | 90 days |
| Base backups, monthly | 12 months |
| WAL segments | 35 days |
| Configuration archives | 90 days |
| Report artifact versions | 35 days after deletion |
| Verification records | 2 years |

## 6.2 Thirty-Five Days Rather Than Thirty

Five days of margin over the 30-day figure quoted in `../08_SECURITY/PRIVACY.md` §8.3.

The privacy documentation discloses a 35-day window to users, and setting the operational retention at exactly the disclosed figure leaves no room for a delayed pruning job. Thirty-five is the disclosed and operational figure both.

## 6.3 Configuration Archives Are Retained Longer Than Database Backups

Ninety days against thirty-five, and this looks backwards until the contents are considered.

A configuration archive contains secrets that have since been rotated. A ninety-day-old archive holds keys that are no longer valid anywhere, so its disclosure value decays — whereas a database backup contains customer data whose sensitivity does not decay at all.

`../08_SECURITY/SECRETS_MANAGEMENT.md` §10.5 asks for shorter retention than database backups. That guidance targets the case where secrets are *not* rotated quarterly; here they are, so the tension resolves in favour of retaining enough history to recover a configuration from a previous release.

Recorded explicitly because the two documents appear to disagree.

## 6.4 Monthly Backups for Twelve Months

Not for operational recovery — a twelve-month-old backup would be useless for that.

They exist for the case where a data-integrity problem is discovered long after it was introduced: a migration bug, a scoring change applied retroactively, a corruption that `--data-checksums` did not catch. A monthly series is what makes "when did this start" answerable.

## 6.5 Deleted Data Ages Out Rather Than Being Edited Out

`../08_SECURITY/PRIVACY.md` §8.3.

| Rule |
|------|
| Backups are never edited to remove individual records |
| Deleted data persists until its backup expires |
| The window is disclosed in the privacy policy |
| A restore is followed by re-applying pending deletions |

Editing a backup to remove records would corrupt its integrity and its restorability, which is a worse outcome than a bounded, disclosed delay.

## 6.6 The Post-Restore Deletion Re-Application Is Easy to Forget

§6.5's last rule, and `../08_SECURITY/INCIDENT_RESPONSE.md` §7.5 states it too.

A restore reintroduces data that was deleted after the backup was taken. Without re-applying pending deletions, a recovery action silently violates a customer's erasure request — and the violation is invisible, because nothing errors.

§8.6 makes it a numbered step in the restore procedure for exactly that reason.

---

# 7. Recovery Objectives

## 7.1 Targets

| Objective | Target | Basis |
|-----------|-------:|-------|
| RTO — time to restore service | **< 1 hour** | `ARCHITECTURE.md` §9.3 |
| RPO — maximum data loss | **< 15 minutes** | WAL archiving with 60 s timeout |
| RTO, configuration only | < 15 minutes | — |
| RTO, single-table recovery | < 30 minutes | — |
| RTO, full host rebuild | < 4 hours | §10 |

## 7.2 The RPO Depends Entirely on WAL Archiving

Fifteen minutes is achievable only while WAL segments are reaching the archive.

`DATABASE.md` §11.2 makes archive lag a **backup** signal rather than a database one, and the reasoning is worth restating: the database keeps working normally while the RPO silently becomes whatever the lag is. Nothing announces it.

That is why §9.3 alerts on archive lag above five minutes rather than treating it as a capacity metric.

## 7.3 The One-Hour RTO Assumes the Host Survives

Restoring PostgreSQL onto a working host is under an hour. Rebuilding a lost host is under four — §10.

`ARCHITECTURE.md` §9.2's honest position: Phase 1 has single points of failure, the availability target is 99.5%, and claiming high availability while running single instances would be an overstatement the product does not make about itself.

## 7.4 The Availability Target Permits This

99.5% is roughly 3.6 hours of downtime per month. A one-hour recovery from a rare event fits comfortably; a four-hour full rebuild consumes most of a month's budget for a single occurrence.

`SCALING.md` §11 specifies the multi-host path when the target rises — at which point failover replaces recovery as the primary mechanism.

---

# 8. Restore Procedures

## 8.1 Full Database Restore

```
① Declare an incident                    ../08_SECURITY/INCIDENT_RESPONSE.md §5
② Stop the application — keep the database stopped
③ Retrieve BACKUP_ENCRYPTION_KEY from the secret store    §5.4
④ Identify the most recent verified base backup
⑤ Download and decrypt it
⑥ Verify with pg_verifybackup
⑦ Restore the data directory
⑧ Configure recovery: restore_command, recovery_target_time
⑨ Start PostgreSQL — WAL replay begins
⑩ Wait for recovery to complete
⑪ Promote out of recovery
⑫ ANALYZE the database                   §8.3
⑬ Verify: row counts · index validity · audit chain
⑭ Re-apply pending deletions             §6.6
⑮ Start the application
⑯ Verify with a smoke test
⑰ Elevated monitoring for 24 hours
```

## 8.2 Step ③ Comes Before Step ④ Deliberately

Retrieving the key first surfaces a key-availability problem before an hour of download and decryption.

§5.4's recursive trap: if the key were only in the configuration archive, this step would be impossible. Ordering it first makes the dependency visible in the procedure rather than discovered mid-restore.

## 8.3 `ANALYZE` After Restore Is Mandatory

A restored cluster has statistics from the backup, which may predate significant data growth.

`DATABASE.md` §10.4 makes the same point for upgrades. Skipping it produces a database that is dramatically slower immediately after recovery — which reads as an incomplete restore and is actually missing statistics.

## 8.4 Step ⑬ Verifies the Audit Chain

`../08_SECURITY/AUDIT_LOGGING.md` §8.4 and §8.5.

A restore truncates the audit stream at the recovery point, so the chain's head will not match the externally recorded head from after that point. That is expected and must be **distinguished from tampering** — `../08_SECURITY/INCIDENT_RESPONSE.md` §6.10 treats a head mismatch as evidence of a rewrite.

So the restore records the recovery point and the resulting chain head as an audit event, which is what makes the discontinuity explainable rather than suspicious.

## 8.5 Point-in-Time Recovery

Used when a specific bad change must be undone — a destructive migration, a bulk deletion, a corruption introduced at a known time.

```
recovery_target_time = '2026-07-31 14:22:00+00'
recovery_target_action = 'promote'
```

The target is set slightly *before* the known bad event. WAL replay stops there, and everything after is lost — which is the point, and which is why §8.6's single-table alternative exists.

## 8.6 Single-Table Recovery Avoids Losing Everything After

Restoring a full database to a point in time discards all subsequent writes.

For a single-table problem, the better procedure restores to a temporary instance and copies the affected table:

```
① Restore the base + WAL to a temporary instance at the target time
② Export the affected table from the temporary instance
③ Import into production under a transaction
④ Verify
⑤ Destroy the temporary instance
```

Slower and it preserves everything else. `ADR-010`'s immutability means findings and scans cannot be selectively repaired this way — they are append-only, so a bad scan session is superseded rather than corrected — but reference tables and knowledge base entries can be.

## 8.7 Configuration Restore

```
① Retrieve BACKUP_ENCRYPTION_KEY from the secret store
② Download and decrypt the archive
③ Verify the checksum
④ Compare secret fingerprints against expectation    §8.8
⑤ Place the environment file with 0600 root ownership
⑥ Restore the certs volume
⑦ Start services
⑧ Verify startup fingerprints match
```

## 8.8 Fingerprint Comparison Catches an Environment Mix-Up

`../08_SECURITY/SECRETS_MANAGEMENT.md` §13.4 and `ENVIRONMENT_VARIABLES.md` §8.7.

Restoring a staging configuration archive onto production would produce a working platform with staging secrets — and a staging token would then authenticate against production.

Comparing fingerprints before starting services catches it. `PRODUCTION_CHECKLIST.md` §9 makes it a per-deployment step for the same reason.

## 8.9 Report Artifact Restore

Object storage versioning handles most cases: a deleted or overwritten artifact is restored from a previous version.

`../04_API/reports.md` §9.4's checksum verifies the restored artifact matches what was originally generated. `../07_REPORTS/README.md`'s reproducibility principle provides the fallback — a report can be regenerated from its scan session, which is why artifact loss is recoverable rather than permanent.

---

# 9. Verification

## 9.1 Automated, Per Backup

| Check | When |
|-------|------|
| `pg_verifybackup` on the base backup | Immediately after creation |
| Checksum on the encrypted object | After upload |
| Decryption succeeds | Weekly, on the most recent |
| WAL segment count matches expectation | Daily |
| Archive lag | Continuous |

## 9.2 Manual, Quarterly

`../09_TESTING/TEST_STRATEGY.md` §12 lists three of these as named manual procedures.

| Procedure | Owner |
|-----------|-------|
| Full restore into an isolated environment | Infrastructure |
| **The backup key is absent from the backup host** | Infrastructure |
| A configuration archive restore | Infrastructure |
| Restore timing measured against the RTO | Infrastructure |

## 9.3 Archive Lag Alerts at Five Minutes

`DATABASE.md` §11.2. Above five minutes, the fifteen-minute RPO is at risk.

Above thirty minutes it is breached. The alert is early because the remedy — investigating why `archive_command` is failing — takes time, and §4.4 notes that a persistently failing archive command eventually fills the disk and stops the database.

So archive lag is both a recovery signal and a leading indicator of an availability failure.

## 9.4 The Quarterly Restore Is the Only Real Test

`README.md` §2.6. Everything in §9.1 verifies that a backup *file* is well-formed. Only a restore verifies that a *platform* can be recovered from it.

The distinction matters because the failures that break a recovery are rarely in the backup file: a missing key, an undocumented step, a procedure that assumes a tool that is no longer installed, a WAL series with a gap nobody noticed.

## 9.5 The Restore Is Timed and the Figure Is Recorded

Measured against the one-hour RTO in §7.1.

A restore that takes three hours means the RTO is aspirational rather than real, and knowing that before an incident is the entire point. Recording the figure per quarter also shows drift as the database grows.

## 9.6 The Restore Target Is Isolated

A separate host or network segment with no route to production.

Restoring into an environment that could reach production risks a misconfigured restored instance being written to by a production service — or worse, a restored instance's credentials being used against production. `../08_SECURITY/PRIVACY.md` §9.1 also applies: the restored data is production data, and it must not persist in a lower environment.

The environment is destroyed after verification.

---

# 10. Disaster Recovery

## 10.1 Scenarios

| Scenario | Recovery | Target |
|----------|----------|-------:|
| A container fails | Automatic restart | Seconds |
| A volume corrupts | Restore that volume | < 1 h |
| The database is corrupted | Full restore | < 1 h |
| Bad data at a known time | Point-in-time recovery | < 1 h |
| A single table is damaged | Single-table recovery | < 30 min |
| The host is lost | Full rebuild | < 4 h |
| The region is lost | Rebuild elsewhere | < 8 h |
| Object storage is lost | Restore or regenerate | Varies |
| A secret is exposed | Rotate — not a backup scenario | < 1 h |

## 10.2 Full Host Rebuild

```
① Provision a new Ubuntu LTS host
② Install Docker Engine and Compose
③ Clone the repository at the production commit tag
④ Retrieve secrets from the secret store            §5.4
⑤ Restore the configuration archive
⑥ Restore the certs volume                          §10.4
⑦ Restore the PostgreSQL base backup
⑧ Replay WAL to the latest available point
⑨ Apply the host firewall rules                     §10.3
⑩ Start services in dependency order
⑪ Verify: health checks · audit chain · smoke test
⑫ Re-apply pending deletions
⑬ Update DNS
⑭ Verify the served certificate                     HTTPS.md §5.4
⑮ Elevated monitoring for 48 hours
```

## 10.3 Step ⑨ Is the Step Most Likely to Be Skipped

`DOCKER_COMPOSE.md` §4.4's worker egress firewall rules live at the host level, not in Compose.

A rebuilt host with everything else correct and no firewall rules is a working platform with **no SSRF containment** — `../08_SECURITY/INPUT_VALIDATION.md` §6.6's compensating control for DNS rebinding is simply absent, and nothing breaks.

`../09_TESTING/INTEGRATION_TESTING.md` §8.6's assertion is what catches it, which is why §11 of `PRODUCTION_CHECKLIST.md` runs that verification after a rebuild rather than trusting the procedure.

## 10.4 Step ⑥ Avoids a Rate Limit

`HTTPS.md` §5.7. Restoring certificates rather than reissuing them avoids consuming Let's Encrypt's per-domain issuance limit during a recovery.

Four subdomains reissued during a rebuild can approach that limit, turning a four-hour recovery into a longer one for a reason unrelated to the failure.

## 10.5 Region Loss Requires Cross-Region Backup Copies

Base backups, WAL, and report artifacts are copied to a second region.

Without that, a region failure means the backups are as unavailable as the platform. This is the one place where the single-host architecture's simplicity does not extend — backup storage must be geographically separate from what it protects, or it protects nothing against a class of failure.

## 10.6 A Secret Exposure Is Not a Backup Scenario

Listed in §10.1 to make the distinction, because the instinct is to treat it as one.

`../08_SECURITY/INCIDENT_RESPONSE.md` §6.4's containment is rotation. Restoring a backup would restore the exposed secret, which is the opposite of what is needed.

`../08_SECURITY/SECRETS_MANAGEMENT.md` §12.4: a pushed secret is public, and no backup operation changes that.

## 10.7 The Rebuild Is Exercised, Not Only Documented

`README.md` §2.1's uncomfortable test: if the production host were lost entirely, could it be rebuilt from the repository and the secret store alone?

The quarterly restore in §9.2 exercises steps ④ through ⑧. The full rebuild — including provisioning, firewall rules, and DNS — is exercised annually, because it is the procedure whose gaps are least visible and most expensive.

---

# 11. Rules

| Rule |
|------|
| A backup that has never been restored is a hypothesis |
| Daily base backups plus continuous WAL archiving |
| `archive_timeout` bounds the recovery point by time, not write volume |
| The archive command is idempotent and fails loudly |
| Base backups are verified with `pg_verifybackup` at creation |
| Backups use a dedicated read-only database role |
| Every backup is encrypted, with no unencrypted option |
| **The backup key is not stored on the backup host** |
| The backup key is retained until the last backup using it expires |
| Redis, images, and application logs are deliberately not backed up |
| Retention is 35 days daily, 90 weekly, 12 months monthly |
| Configuration archives are retained 90 days, and the reasoning is recorded |
| Backups are never edited to remove individual records |
| **Pending deletions are re-applied after every restore** |
| RTO under 1 hour, RPO under 15 minutes |
| Archive lag alerts at 5 minutes |
| The key is retrieved before the backup is downloaded |
| `ANALYZE` runs after every restore |
| The audit chain discontinuity from a restore is recorded as an audit event |
| Secret fingerprints are compared before starting restored services |
| A full restore is exercised quarterly into an isolated environment |
| The restore is timed against the RTO and the figure recorded |
| The restore environment is destroyed after verification |
| Host firewall rules are re-applied and verified after a rebuild |
| Certificates are restored rather than reissued during a rebuild |
| Backups are copied cross-region |
| A secret exposure is a rotation scenario, never a restore scenario |
| The full host rebuild is exercised annually |

---

# 12. Summary

Because Phase 1 runs single instances of Nginx, PostgreSQL, and Redis on one host, backups are not a secondary safeguard — they are the primary recovery mechanism for the platform's most likely serious failure. The governing principle is that a backup nobody has restored is a hypothesis, which is why a full restore into an isolated environment is a quarterly named procedure with an owner and a recorded timing figure.

The requirement that makes backup encryption meaningful is that **the key is not on the backup host**. Storing it in the backup bucket, on the backup host, or in the configuration file the backup script reads is common and makes the encryption pointless. There is also a recursive trap worth naming: the configuration archive *contains* the backup key, so a restore of that archive requires the key it holds — which is why the restore procedure retrieves the key from the secret store as step ③, before an hour of download and decryption, rather than discovering the dependency mid-recovery.

Two settings determine whether the fifteen-minute recovery point objective is real. `archive_timeout` at sixty seconds bounds the RPO by time rather than by write volume, so a quiet period does not silently extend it to hours. And archive lag is monitored as a **backup** signal rather than a database one, because the database keeps working normally while the RPO becomes whatever the lag is — nothing announces it. That same failing archive command eventually fills the disk and stops PostgreSQL, so archive lag is simultaneously a recovery signal and a leading indicator of an outage.

Two steps in the procedures are easy to skip and produce no error. **Re-applying pending deletions after a restore** — because a restore reintroduces data a customer asked to have erased, and the violation is invisible. And **re-applying host firewall rules after a rebuild** — because the worker egress restrictions live at the host level rather than in Compose, so a rebuilt host with everything else correct is a fully working platform with no SSRF containment whatsoever.

One retention decision appears to contradict the security documentation and is resolved explicitly. Configuration archives are retained ninety days against thirty-five for database backups, because a ninety-day-old configuration holds secrets that have since been rotated and are no longer valid anywhere — while a database backup holds customer data whose sensitivity does not decay.

Finally, a secret exposure is deliberately listed among the disaster scenarios in order to be excluded from them. The instinct is to reach for a backup; the correct response is rotation, since restoring a backup would restore the exposed secret. A pushed secret is public, and no backup operation changes that.

---

# 13. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ENVIRONMENT_VARIABLES.md`
- `DOCKER.md`
- `DOCKER_COMPOSE.md`
- `DATABASE.md`
- `REDIS.md`
- `CELERY.md`
- `HTTPS.md`
- `MONITORING.md`
- `SCALING.md`
- `PRODUCTION_CHECKLIST.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../04_API/reports.md`
- `../07_REPORTS/README.md`
- `../08_SECURITY/SECURITY_ARCHITECTURE.md`
- `../08_SECURITY/ENCRYPTION.md`
- `../08_SECURITY/SECRETS_MANAGEMENT.md`
- `../08_SECURITY/AUDIT_LOGGING.md`
- `../08_SECURITY/PRIVACY.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/INCIDENT_RESPONSE.md`
- `../09_TESTING/TEST_STRATEGY.md`
- `../09_TESTING/INTEGRATION_TESTING.md`

---

# 14. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Backup and Recovery specification |
