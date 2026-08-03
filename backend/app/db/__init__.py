"""Database engine, session factory, and declarative base.

Owns SQLAlchemy wiring only. Queries belong in repositories/.
The session is dependency-injected so tests can bind it to a
transaction — see docs/09_TESTING/TEST_DATA.md §10.3.
"""
