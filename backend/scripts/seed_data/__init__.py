"""Seed data, separated from the seeding LOGIC.

WHY THE SPLIT. Data changes often — a new rule, a corrected CWE mapping, an
extra knowledge base article. Logic changes rarely. Keeping them apart means
adding a rule is a one-line edit to a list rather than a change to a script
that talks to the database, so a content change cannot introduce a transaction
bug.

It also makes the data directly importable by tests, which can assert on the
catalog without running a seed.
"""
