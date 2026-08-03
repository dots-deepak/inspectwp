"""Scanner layer — passive detection, evidence collection, rule execution.

Must NOT write to the database, call AI, or generate reports (BLUEPRINT §9).
Passive only — no exploitation, no brute force (ADR-006).
"""
