"""Pydantic request and response models.

Every endpoint declares explicit models; response models never
include password_hash. Every string field declares max_length.
See docs/08_SECURITY/INPUT_VALIDATION.md §5.2.
"""
