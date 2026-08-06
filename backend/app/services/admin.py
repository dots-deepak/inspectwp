"""AdminService — account lifecycle, rule administration, Knowledge Base authoring.

PURPOSE
    `users.md` §10 and `knowledge_base.md` §10: the ten administrator endpoints.

RESPONSIBILITIES
    The decisions an administrator action turns on — who may be changed, which
    transitions are legal, what a publish does to the previous version. Route
    modules do the HTTP; this does the reasoning.

CLEAN ARCHITECTURE
    Service layer. Repositories own row access; this owns the transaction boundary
    and the audit log line.

ARCHITECTURE DECISIONS

    ADMINISTRATORS DO NOT READ TENANT DATA, AND THIS SERVICE CANNOT.
    `users.md` §494: administrator capability "does not include reading a
    customer's projects, websites, findings, or reports.
    `AUTHENTICATION.md` §13.1 states that administrators do not bypass ownership
    resolution for tenant data, and support access is a deliberate Phase 3 decision
    rather than an accidental default."

    The only tenant-adjacent thing here is a COUNT of projects and websites, which
    §10.1 asks for and which discloses nothing about either. No method in this file
    returns a project, a website, a scan, or a finding.

    SELF-DEMOTION AND SELF-SUSPENSION ARE REFUSED.
    §10.3: "An administrator cannot change their own role, and cannot suspend their
    own account. Both return `409 invalid_state_transition`. This prevents the
    platform from being left with no administrator through a single mistaken
    request." Checked against the CALLER's id, which is why every mutating method
    takes an `actor`.

    A PUBLISHED ARTICLE IS NEVER EDITED.
    §10.3: "A published version can never be edited. `PATCH` on a published article
    returns `409 invalid_state_transition`, naming the version-creation path
    instead. This is what makes the `immutable` cache directive in §9 truthful, and
    what makes historical version references trustworthy." The public read endpoint
    serves pinned versions with `Cache-Control: immutable`; an editable published
    article would make that header a lie for every cache that honoured it.

    PUBLISHING DEPRECATES THE PREVIOUS VERSION IN THE SAME TRANSACTION.
    §10.3 lists both as effects of one call. Split across two commits, a failure
    between them leaves two published versions of one article — and
    `_current_version` would then answer "which is current" arbitrarily.

SECURITY CONSIDERATIONS
    * Every mutation logs the actor, the target, and the note. §10.3 makes `note`
      required precisely so the audit trail explains itself later.
    * `reviewed_by` must differ from the publisher (§717). Enforced here because
      only the service knows who is calling — a schema cannot compare a field to
      the bearer token.
    * Nothing here can set a password, mint a token, or read one.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import denylist
from app.core.logging import get_logger
from app.db.utils import transaction
from app.exceptions.base import NotFoundError, ValidationFailedError
from app.exceptions.database import ResourceConflictError
from app.exceptions.knowledge_base import (
    KnowledgeBaseNotFoundError,
    KnowledgeBaseVersionNotFoundError,
    SecurityCheckNotFoundError,
)
from app.models.enums import (
    KnowledgeBaseStatus,
    RevocationReason,
    RuleStatus,
    ScanStatus,
    UserRole,
    UserStatus,
)
from app.models.knowledge_base import KnowledgeBase
from app.models.project import Project
from app.models.scan_session import ScanSession
from app.models.security_check import SecurityCheck
from app.models.user import User
from app.models.website import Website
from app.repositories.knowledge_base import KnowledgeBaseRepository
from app.repositories.pagination import Page
from app.repositories.refresh_token import RefreshTokenRepository
from app.repositories.security_check import SecurityCheckRepository
from app.repositories.user import UserRepository
from app.schemas.admin import (
    AdminUserPatch,
    AdminUserSummary,
    ArticleCreate,
    ArticlePatch,
    DeprecateRequest,
    PublishRequest,
    RuleAdminPatch,
    SuspendRequest,
)
from app.services import email as email_content
from app.utils.slug import slugify
from app.workers.tasks import email as email_tasks

logger = get_logger(__name__)


class SelfActionRefusedError(ResourceConflictError):
    """§10.3 — an administrator acting destructively on their own account.

    A `409 invalid_state_transition` rather than a `403`: the caller has the
    permission, and the request is refused because of what it would leave behind,
    not because of who they are.
    """

    message = "An administrator cannot change their own role or suspend themselves."


class InvalidStateTransitionError(ResourceConflictError):
    """§10.5 — editing a published version, or an illegal workflow move."""

    message = "That transition is not allowed from the current state."


class AdminService:
    """The ten administrator endpoints."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.tokens = RefreshTokenRepository(session)
        self.checks = SecurityCheckRepository(session)
        self.articles = KnowledgeBaseRepository(session)

    # ── Accounts — users.md §10.1–§10.2 ───────────────────────────────

    async def list_users(
        self,
        *,
        filters: dict[str, object] | None = None,
        sort: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
    ) -> tuple[list[AdminUserSummary], Page[User]]:
        """§10.1 — every account, cursor-paginated.

        Returns the summaries and the raw page, so the route can build the
        documented envelope without this method knowing about HTTP.

        DEFAULT SORT IS `-created_at`, per §10.1. Newest first is what an
        administrator opening this screen is looking for — a new signup, a recent
        change — and an unsorted list would return rows in whatever order the
        planner chose, which is not stable across pages.

        THE COUNTS COST ONE QUERY EACH, NOT ONE PER ROW. A `project_count` fetched
        per user is fifty round trips for a fifty-row page; two grouped queries
        answer the whole page. This is the difference between a screen that opens
        and one that times out at a few thousand accounts.
        """
        page = await self.users.paginate(
            filters=filters, sort=sort or "-created_at", cursor=cursor, limit=limit
        )
        summaries = await self._summarise(page.items)
        return summaries, page

    async def get_user(self, user_id: UUID) -> AdminUserSummary:
        """§10.2 — one account, same representation as the list."""
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise NotFoundError(message="No such account.")
        summaries = await self._summarise([user])
        return summaries[0]

    async def update_user(
        self, *, user_id: UUID, actor: User, patch: AdminUserPatch
    ) -> AdminUserSummary:
        """§10.3 — change role or status.

        A PATCH THAT CHANGES NOTHING IS REFUSED. Both fields are optional in the
        schema, so a body carrying only a note is syntactically valid and means
        nothing. Answering 200 would write an audit entry describing an event that
        did not occur, which is worse than no entry at all.

        `note` IS REQUIRED WHEN GRANTING `administrator` — §10.3, "so every
        privilege escalation carries a recorded justification". The schema already
        makes `note` mandatory on every patch, which is stricter and covers this.
        """
        if patch.role is None and patch.status is None:
            raise ValidationFailedError(
                message="The request contains 1 invalid field.",
                details={
                    "fields": [
                        {
                            "field": "role",
                            "code": "missing_field",
                            "message": "Supply a role, a status, or both.",
                        }
                    ]
                },
            )

        user = await self.users.get_by_id(user_id)
        if user is None:
            raise NotFoundError(message="No such account.")

        # §10.3's self-action guard. Checked before anything is written, and against
        # BOTH kinds of change: demoting yourself and suspending yourself leave the
        # platform in the same place.
        if user.id == actor.id:
            if patch.role is not None and patch.role != user.role.value:
                raise SelfActionRefusedError()
            if patch.status is not None and patch.status != user.status.value:
                raise SelfActionRefusedError()

        previous_role, previous_status = user.role.value, user.status.value

        async with transaction(self.session):
            if patch.role is not None:
                user.role = UserRole(patch.role)
            if patch.status is not None:
                user.status = UserStatus(patch.status)
            await self.session.flush()

        # A user moved to `suspended` through this route gets the same treatment as
        # one suspended through §10.4 — otherwise there are two ways to suspend an
        # account and only one of them ends the sessions.
        if patch.status == UserStatus.SUSPENDED.value and previous_status != patch.status:
            await self._terminate_access(user, reason=RevocationReason.SESSION_REVOKED)

        logger.warning(
            "admin.user_updated",
            actor_id=str(actor.id),
            user_id=str(user.id),
            previous_role=previous_role,
            role=user.role.value,
            previous_status=previous_status,
            status=user.status.value,
            note=patch.note,
        )
        summaries = await self._summarise([user])
        return summaries[0]

    async def suspend_user(
        self, *, user_id: UUID, actor: User, payload: SuspendRequest
    ) -> AdminUserSummary:
        """§10.4 — suspend an account.

        FOUR EFFECTS, AND ALL FOUR HAPPEN. §10.4 lists them: status set, all tokens
        revoked and deny-listed, queued scans cancelled, every historical record
        preserved. The third is the one easily forgotten — a suspended account with
        work still in the queue keeps consuming scanner capacity and keeps writing
        findings to a tenant nobody is meant to be serving.

        RUNNING SCANS ARE LEFT ALONE, per §10.4: "running scans complete and are
        preserved". Killing one mid-flight would leave a scan session that is
        neither complete nor failed, and `ADR-010`'s immutability makes that state
        unrecoverable — the scan can never be finished later.
        """
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise NotFoundError(message="No such account.")
        if user.id == actor.id:
            raise SelfActionRefusedError()

        # Collected first: after the revocation there is nothing left to enumerate,
        # and doing it here keeps one transaction scope open at a time.
        sessions = {row.session_id for row in await self.tokens.list_active_sessions(user.id)}

        async with transaction(self.session):
            user.status = UserStatus.SUSPENDED
            cancelled = await self._cancel_queued_scans(user.id)
            await self.tokens.revoke_all_for_user(user.id, RevocationReason.SESSION_REVOKED)
            await self.session.flush()

        await self._deny_sessions(sessions)

        logger.warning(
            "admin.user_suspended",
            actor_id=str(actor.id),
            user_id=str(user.id),
            reason=payload.reason,
            note=payload.note,
            scans_cancelled=cancelled,
            notify_user=payload.notify_user,
        )

        # §10.4 — "Optionally emails the account owner." THE REASON CODE IS SENT AND
        # THE NOTE IS NOT: §10.3 records the note "in the audit event", where it is
        # written by an administrator for other administrators and may name a
        # complainant or quote an investigation. `services/email.py` enforces that
        # split; this only chooses whether to send at all.
        if payload.notify_user:
            email_tasks.queue(
                email_content.account_suspended(to=user.email, reason=payload.reason),
            )
        summaries = await self._summarise([user])
        return summaries[0]

    async def reinstate_user(self, *, user_id: UUID, actor: User, note: str) -> AdminUserSummary:
        """§10.4 — restore `status` to `active`.

        NO SESSION IS RESTORED, and §10.4 says why: "The user must sign in again,
        since all sessions were revoked." There is nothing to restore — the refresh
        families are revoked rows, not suspended ones, and reviving them would mean
        un-revoking a credential, which no part of this system can do.
        """
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise NotFoundError(message="No such account.")
        if user.status != UserStatus.SUSPENDED:
            raise InvalidStateTransitionError(message="Only a suspended account can be reinstated.")

        async with transaction(self.session):
            user.status = UserStatus.ACTIVE
            await self.session.flush()

        logger.warning(
            "admin.user_reinstated",
            actor_id=str(actor.id),
            user_id=str(user.id),
            note=note,
        )
        summaries = await self._summarise([user])
        return summaries[0]

    # ── Rules — knowledge_base.md §10.1 ───────────────────────────────

    async def update_rule(
        self, *, rule_id: str, actor: User, patch: RuleAdminPatch
    ) -> SecurityCheck:
        """§10.1 — enable, disable, or change status.

        DISABLING TAKES EFFECT ON THE NEXT SCAN AND CHANGES NOTHING HISTORICAL.
        §10.1: "It never alters historical findings, which continue to reference the
        rule and its version." Nothing in this method touches a finding, and that is
        deliberate rather than incidental — a disabled rule whose past findings
        vanished would rewrite every report that cited them.
        """
        if patch.enabled is None and patch.status is None:
            raise ValidationFailedError(
                message="The request contains 1 invalid field.",
                details={
                    "fields": [
                        {
                            "field": "enabled",
                            "code": "missing_field",
                            "message": "Supply `enabled`, `status`, or both.",
                        }
                    ]
                },
            )

        check = await self.checks.get_by_rule_id(rule_id.upper())
        if check is None:
            raise SecurityCheckNotFoundError()

        previous = (check.is_enabled, check.status.value)

        async with transaction(self.session):
            if patch.enabled is not None:
                check.is_enabled = patch.enabled
            if patch.status is not None:
                check.status = RuleStatus(patch.status)
            await self.session.flush()

        logger.warning(
            "admin.rule_updated",
            actor_id=str(actor.id),
            rule_id=check.rule_id,
            previous_enabled=previous[0],
            enabled=check.is_enabled,
            previous_status=previous[1],
            status=check.status.value,
            note=patch.note,
        )
        return check

    # ── Knowledge Base authoring — §10.2–§10.4 ────────────────────────

    async def create_article(self, *, actor: User, payload: ArticleCreate) -> KnowledgeBase:
        """§10.2 — create a DRAFT.

        THE ARTICLE IDENTIFIER IS DERIVED, NOT SUPPLIED. `KB-` plus the rule id is
        what every seeded article uses, and letting a caller choose would allow two
        articles for one rule under different identifiers — which `relationships.md`
        §11's one-to-one makes meaningless.
        """
        check = await self.checks.get_by_rule_id(payload.rule_id.upper())
        if check is None:
            raise SecurityCheckNotFoundError()

        kb_id = f"KB-{check.rule_id.upper()}"
        if await self.articles.get_by_kb_id(kb_id, version=payload.version) is not None:
            raise ResourceConflictError(
                message="That version of the article already exists.",
            )

        async with transaction(self.session):
            article = KnowledgeBase(
                security_check_id=check.id,
                kb_id=kb_id,
                rule_id=check.rule_id,
                version=payload.version,
                slug=payload.slug or slugify(payload.title),
                title=payload.title,
                short_description=payload.short_description,
                summary=payload.summary,
                technical_explanation=payload.technical_explanation,
                remediation=payload.remediation,
                business_risk=payload.business_impact,
                security_risk=payload.technical_impact,
                user_impact=payload.user_impact,
                compliance_impact=payload.compliance_impact,
                common_causes=payload.common_causes,
                best_practices=payload.best_practices,
                verification_steps=payload.verification_steps,
                estimated_fix_minutes=payload.estimated_fix_minutes,
                fix_difficulty=payload.fix_difficulty,
                owasp_references=payload.owasp_references,
                cwe_references=payload.cwe_references,
                external_references=payload.external_references,
                # §10.2 — "Creates the article in `draft` status." Not accepted from
                # the caller; see `ArticleCreate`.
                status=KnowledgeBaseStatus.DRAFT,
            )
            self.session.add(article)
            await self.session.flush()

        logger.info(
            "admin.article_created",
            actor_id=str(actor.id),
            kb_id=article.kb_id,
            version=article.version,
        )
        return article

    async def update_article(
        self, *, kb_id: str, version: str | None, actor: User, patch: ArticlePatch
    ) -> KnowledgeBase:
        """§10.3's `PATCH` — a draft only.

        A PUBLISHED VERSION IS A 409, NOT A SILENT NO-OP. §10.3 names the
        version-creation path instead, so the error message does too: an
        administrator who wanted to fix a typo needs to know the fix is a new
        version, not that their request was rejected.
        """
        article = await self.articles.get_by_kb_id(kb_id.upper(), version=version)
        if article is None:
            if await self.articles.get_by_kb_id(kb_id.upper()) is None:
                raise KnowledgeBaseNotFoundError()
            raise KnowledgeBaseVersionNotFoundError()

        if article.status not in (KnowledgeBaseStatus.DRAFT, KnowledgeBaseStatus.REVIEW):
            raise InvalidStateTransitionError(
                message=(
                    "A published version cannot be edited. Create a new version and "
                    "publish that instead."
                ),
            )

        # `business_impact` and `technical_impact` are the API's names for the
        # `business_risk` and `security_risk` columns — see `services/knowledge_base.py`.
        renamed = {"business_impact": "business_risk", "technical_impact": "security_risk"}

        async with transaction(self.session):
            for field, value in patch.model_dump(exclude_unset=True).items():
                setattr(article, renamed.get(field, field), value)
            await self.session.flush()

        logger.info(
            "admin.article_updated",
            actor_id=str(actor.id),
            kb_id=article.kb_id,
            version=article.version,
            fields=sorted(patch.model_dump(exclude_unset=True)),
        )
        return article

    async def publish_article(
        self, *, kb_id: str, version: str | None, actor: User, payload: PublishRequest
    ) -> KnowledgeBase:
        """§10.3 — publish a draft and deprecate its predecessor.

        THE REVIEWER MUST DIFFER FROM THE PUBLISHER, and this is where it can be
        checked. §717: "Security guidance is exactly the kind of content where a
        second reader catches an error that would otherwise reach every customer,
        and requiring a distinct reviewer enforces that rather than trusting it." A
        schema cannot compare a field to the bearer token; only the service knows
        who is calling.

        THE REVIEWER MUST ALSO EXIST AND BE AN ADMINISTRATOR. A `reviewed_by`
        pointing at a random UUID, or at a customer, would satisfy "differs from the
        publisher" while providing no review at all — which is the control failing
        quietly, the worst way for a control to fail.

        BOTH TRANSITIONS COMMIT TOGETHER. §10.3 lists deprecating the previous
        published version as an effect of publishing; split across two commits, a
        failure between them leaves two published versions of one article.
        """
        article = await self.articles.get_by_kb_id(kb_id.upper(), version=version)
        if article is None:
            if await self.articles.get_by_kb_id(kb_id.upper()) is None:
                raise KnowledgeBaseNotFoundError()
            raise KnowledgeBaseVersionNotFoundError()

        if article.status not in (KnowledgeBaseStatus.DRAFT, KnowledgeBaseStatus.REVIEW):
            raise InvalidStateTransitionError(
                message="Only a draft or an article in review can be published.",
            )

        if payload.reviewed_by == actor.id:
            raise ValidationFailedError(
                message="The request contains 1 invalid field.",
                details={
                    "fields": [
                        {
                            "field": "reviewed_by",
                            "code": "invalid_value",
                            "message": "The reviewer must be a different administrator.",
                            "constraint": {"rule": "distinct_reviewer"},
                        }
                    ]
                },
            )

        reviewer = await self.users.get_by_id(payload.reviewed_by)
        if reviewer is None or reviewer.role != UserRole.ADMINISTRATOR:
            raise ValidationFailedError(
                message="The request contains 1 invalid field.",
                details={
                    "fields": [
                        {
                            "field": "reviewed_by",
                            "code": "invalid_value",
                            "message": "The reviewer must be an existing administrator.",
                            "constraint": {"rule": "distinct_reviewer"},
                        }
                    ]
                },
            )

        previous = await self.articles.get_published_for_rule(article.rule_id)
        now = datetime.now(UTC)

        async with transaction(self.session):
            if previous is not None and previous.id != article.id:
                previous.status = KnowledgeBaseStatus.DEPRECATED
                previous.deprecated_at = now

            article.status = KnowledgeBaseStatus.PUBLISHED
            article.published_at = now
            article.change_type = payload.change_type
            article.change_summary = payload.change_summary
            article.reviewed_by = payload.reviewed_by
            await self.session.flush()

        logger.warning(
            "admin.article_published",
            actor_id=str(actor.id),
            reviewed_by=str(payload.reviewed_by),
            kb_id=article.kb_id,
            version=article.version,
            change_type=payload.change_type,
            deprecated_version=previous.version if previous and previous.id != article.id else None,
        )
        return article

    async def deprecate_article(
        self, *, kb_id: str, actor: User, payload: DeprecateRequest
    ) -> KnowledgeBase:
        """§10.4 — retire one version.

        A DEPRECATED VERSION REMAINS RETRIEVABLE. §10.4, citing
        `relationships.md` §15: older versions must "remain available for historical
        findings". So this changes a status and a timestamp and deletes nothing —
        `GET /knowledge-base/{kb_id}/versions/{version}` keeps serving it, which is
        what stops every report citing it from breaking.
        """
        article = await self.articles.get_by_kb_id(kb_id.upper(), version=payload.version)
        if article is None:
            if await self.articles.get_by_kb_id(kb_id.upper()) is None:
                raise KnowledgeBaseNotFoundError()
            raise KnowledgeBaseVersionNotFoundError()

        if article.status == KnowledgeBaseStatus.DEPRECATED:
            raise InvalidStateTransitionError(message="That version is already deprecated.")

        async with transaction(self.session):
            article.status = KnowledgeBaseStatus.DEPRECATED
            article.deprecated_at = datetime.now(UTC)
            await self.session.flush()

        logger.warning(
            "admin.article_deprecated",
            actor_id=str(actor.id),
            kb_id=article.kb_id,
            version=article.version,
            reason=payload.reason,
        )
        return article

    # ── Internals ─────────────────────────────────────────────────────

    async def _summarise(self, users: list[User]) -> list[AdminUserSummary]:
        """Build §10.1's representation, counts included.

        TWO GROUPED QUERIES FOR THE WHOLE PAGE, not one pair per row. Fifty users
        would otherwise cost a hundred round trips — the difference between a screen
        that opens and one that times out once the platform has real accounts.
        """
        if not users:
            return []

        ids = [user.id for user in users]

        project_rows = await self.session.execute(
            select(Project.owner_id, func.count(Project.id))
            .where(Project.owner_id.in_(ids), Project.deleted_at.is_(None))
            .group_by(Project.owner_id)
        )
        projects = dict(project_rows.all())

        website_rows = await self.session.execute(
            select(Project.owner_id, func.count(Website.id))
            .join(Website, Website.project_id == Project.id)
            .where(Project.owner_id.in_(ids), Website.deleted_at.is_(None))
            .group_by(Project.owner_id)
        )
        websites = dict(website_rows.all())

        return [
            AdminUserSummary(
                user_id=user.id,
                email=user.email,
                display_name=user.display_name,
                role=user.role.value,
                status=user.status.value,
                email_verified=user.is_email_verified,
                last_login_at=user.last_login_at,
                login_count=user.login_count,
                project_count=projects.get(user.id, 0),
                website_count=websites.get(user.id, 0),
                created_at=user.created_at,
            )
            for user in users
        ]

    async def _cancel_queued_scans(self, user_id: UUID) -> int:
        """Cancel a suspended user's QUEUED scans — §10.4.

        QUEUED ONLY. §10.4: "running scans complete and are preserved". Killing one
        mid-flight leaves a session that is neither complete nor failed, and
        `ADR-010`'s immutability makes that permanent — the scan can never be
        finished later.
        """
        rows = await self.session.execute(
            select(ScanSession)
            .join(Project, Project.id == ScanSession.project_id)
            .where(Project.owner_id == user_id, ScanSession.status == ScanStatus.QUEUED)
        )
        queued = list(rows.scalars().all())
        now = datetime.now(UTC)
        for scan in queued:
            scan.status = ScanStatus.CANCELLED
            scan.completed_at = now
        return len(queued)

    async def _deny_sessions(self, sessions: set[UUID]) -> None:
        """Deny-list a set of session ids — the second half of ending access.

        SEPARATE FROM THE DATABASE WRITE, and called after it commits. Redis writes
        cannot be rolled back, so performing them inside the transaction would leave
        sessions deny-listed after a database failure had undone the suspension that
        justified it.
        """
        deny_until = datetime.now(UTC) + self._access_token_window()
        for session_id in sessions:
            await denylist.revoke_session(session_id, deny_until)

    async def _terminate_access(self, user: User, *, reason: RevocationReason) -> None:
        """End every session — §10.4's second effect.

        BOTH HALVES, for the same reason the password-change flow does both:
        revoking refresh families stops a device RENEWING, while the access token
        already in its hands keeps working for up to fifteen minutes. A suspension
        that leaves the suspended user working for another quarter of an hour is not
        a suspension.
        """
        sessions = {row.session_id for row in await self.tokens.list_active_sessions(user.id)}

        async with transaction(self.session):
            await self.tokens.revoke_all_for_user(user.id, reason)
            await self.session.flush()

        # REDIS WRITES HAPPEN OUTSIDE THE TRANSACTION, deliberately. They are not
        # rollback-able, so performing them inside would leave sessions deny-listed
        # after a database failure had undone the suspension that justified it.
        #
        # One access-token lifetime is the longest any of them can still be valid.
        deny_until = datetime.now(UTC) + self._access_token_window()
        for session_id in sessions:
            await denylist.revoke_session(session_id, deny_until)

    @staticmethod
    def _access_token_window():
        from datetime import timedelta

        from app.config.settings import get_settings

        return timedelta(minutes=get_settings().ACCESS_TOKEN_MINUTES)


__all__ = ["AdminService", "InvalidStateTransitionError", "SelfActionRefusedError"]
