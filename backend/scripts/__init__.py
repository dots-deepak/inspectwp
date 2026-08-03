"""Operational scripts — seeding and database maintenance.

A PACKAGE rather than loose files, so modules can import one another
(`seed.py` imports both seeders) without path manipulation.

NOTE ON LOCATION. docs/01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md §6 places a
`scripts/` directory at the REPOSITORY ROOT, and one exists there for
repo-wide tooling. This package is backend-specific and lives beside the code
it imports, because a seed script that imports `app.models` must run inside
the backend's environment. The root directory holds tooling that does not.
"""
