"""SQLAlchemy ORM models — one module per table.

The schema is authoritative in docs/03_DATABASE/. These models translate it;
they do not extend it. UUID primary keys per ADR-005.

EVERY MODEL MUST BE IMPORTED HERE. `backend/alembic/env.py` does
`from app import models` and then reads `Base.metadata` — a model that is not
imported is not registered, so `alembic revision --autogenerate` emits an
empty migration while the model file looks perfectly correct. That failure is
silent until a missing table surfaces at deploy time, which is why
docs/09_TESTING/INTEGRATION_TESTING.md §5.5 asserts model/migration parity.

Import order does not matter — SQLAlchemy resolves relationships by string
name once all mappers are configured — but the order below follows the
ownership hierarchy in relationships.md §12 so the file reads as the structure
it describes.
"""

from app.db.base import Base
from app.models.enums import (
    ClientType,
    Confidence,
    FindingStatus,
    KnowledgeBaseStatus,
    ProjectStatus,
    ReportFormat,
    ReportStatus,
    ReportType,
    RevocationReason,
    RiskLevel,
    RuleCategory,
    RuleStatus,
    ScanStatus,
    ScanType,
    Severity,
    Theme,
    TriggerSource,
    UserRole,
    UserStatus,
    VerificationMethod,
    VerificationStatus,
    WebsiteStatus,
)
from app.models.finding_instance import FindingInstance
from app.models.knowledge_base import KnowledgeBase
from app.models.mixins import (
    ActiveFlagMixin,
    AuditedMixin,
    SoftDeleteMixin,
    TimestampMixin,
    UUIDMixin,
)
from app.models.profile import Profile
from app.models.project import Project
from app.models.refresh_token import RefreshToken
from app.models.report import Report
from app.models.scan_session import ScanSession
from app.models.security_check import SecurityCheck
from app.models.user import User
from app.models.website import Website

__all__ = [
    # Base and mixins
    "ActiveFlagMixin",
    "AuditedMixin",
    "Base",
    "SoftDeleteMixin",
    "TimestampMixin",
    "UUIDMixin",
    # Models — ownership order per relationships.md §12
    "User",
    "Profile",
    "Project",
    "Website",
    "ScanSession",
    "FindingInstance",
    "SecurityCheck",
    "KnowledgeBase",
    "Report",
    "RefreshToken",
    # Enums
    "ClientType",
    "Confidence",
    "FindingStatus",
    "KnowledgeBaseStatus",
    "ProjectStatus",
    "ReportFormat",
    "ReportStatus",
    "ReportType",
    "RevocationReason",
    "RiskLevel",
    "RuleCategory",
    "RuleStatus",
    "ScanStatus",
    "ScanType",
    "Severity",
    "Theme",
    "TriggerSource",
    "UserRole",
    "UserStatus",
    "VerificationMethod",
    "VerificationStatus",
    "WebsiteStatus",
]
