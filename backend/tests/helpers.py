"""Shared test helpers.

WHY THIS FILE EXISTS
    `executable_source` is needed by two suites — the rule engine's separation
    test and the rule pack's passive-only test — and both learned the same lesson
    the hard way: a source-scanning assertion that reads docstrings and comments
    is asserting something about PROSE, not about behaviour.

    Both tests initially failed against their own explanatory docstrings. Keeping
    the helper in one place means the next such test starts from the corrected
    version rather than rediscovering the problem.

NOT `conftest.py`
    `conftest.py` is for fixtures pytest injects. This is a plain function two
    modules import, and putting it in conftest would make its provenance
    invisible at the call site.
"""

from __future__ import annotations

import ast
from pathlib import Path


def executable_source(path: Path) -> str:
    """A module's CODE, lowercased, with docstrings and comments removed.

    Used by tests that assert a package does not REFERENCE something — a header
    name, an HTTP client. The distinction that matters:

        "See RFC 6797 for HSTS"            prose, and fine
        value = headers["strict-..."]      a detection, and the violation

    `ast.unparse` drops comments; docstring nodes are removed explicitly. What
    remains is what the module actually does.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))

    for node in ast.walk(tree):
        if not isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        first = node.body[0] if node.body else None
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            node.body.pop(0)
            if not node.body:
                node.body.append(ast.Pass())

    return ast.unparse(tree).lower()


__all__ = ["executable_source"]
