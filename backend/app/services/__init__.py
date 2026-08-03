"""Service layer — business rules, workflow, orchestration.

Must NOT contain SQL or outbound HTTP (BLUEPRINT §9).
Depends on repository interfaces, not on sessions.
"""
