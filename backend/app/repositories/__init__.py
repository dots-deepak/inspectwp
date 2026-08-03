"""Repository layer — CRUD, queries, transactions.

Must NOT contain business logic (BLUEPRINT §9).
Ownership is applied as a query predicate, never a post-filter
(docs/08_SECURITY/AUTHORIZATION.md §5.4).

WHAT A REPOSITORY MAY AND MAY NOT DO
------------------------------------
The boundary is easy to state and easy to erode, so it is written down here.

MAY:
  * build and execute SELECT / INSERT / UPDATE statements
  * apply an ownership predicate it was GIVEN
  * translate driver exceptions into `app.exceptions.database` types
  * stage work with `flush()`

MAY NOT:
  * commit — the service owns the transaction boundary (`app/db/utils.py`)
  * decide who the current user is, or whether they are permitted
  * compute a security score, choose a severity, or orchestrate a scan
  * import from `app.api` or `app.services`
  * raise an HTTP exception

The distinction that matters most: a repository APPLIES an ownership filter,
it does not DETERMINE ownership. Passing `owner_id` is data access; deciding
what `owner_id` should be is authorization, and lives above this layer.
"""

from app.repositories.base import BaseRepository
from app.repositories.finding import FindingRepository
from app.repositories.knowledge_base import KnowledgeBaseRepository
from app.repositories.pagination import Page, SortSpec
from app.repositories.profile import ProfileRepository
from app.repositories.project import ProjectRepository
from app.repositories.report import ReportRepository
from app.repositories.scan_session import ScanSessionRepository
from app.repositories.security_check import SecurityCheckRepository
from app.repositories.user import UserRepository
from app.repositories.website import WebsiteRepository

__all__ = [
    "BaseRepository",
    "FindingRepository",
    "KnowledgeBaseRepository",
    "Page",
    "ProfileRepository",
    "ProjectRepository",
    "ReportRepository",
    "ScanSessionRepository",
    "SecurityCheckRepository",
    "SortSpec",
    "UserRepository",
    "WebsiteRepository",
]
