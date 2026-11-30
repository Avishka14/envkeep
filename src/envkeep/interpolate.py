from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

Kind = Literal["plain", "default", "required", "alternate"]

# operator -> (kind, whether an empty value counts as unset)
_OPERATORS: dict[str, tuple[Kind, bool]] = {
    ":-": ("default", True),
    "-": ("default", False),
    ":?": ("required", True),
    "?": ("required", False),
    ":+": ("alternate", True),
    "+": ("alternate", False),
}


@dataclass(frozen=True)
class Reference:
    """One variable reference found in a string."""

    name: str
    kind: Kind
    treat_empty_as_unset: bool = False
    body: str = ""  # the text after the operator; may contain nested references


def _closing_brace(text: str, start: int) -> int:
    """Index of the "}" that closes a "${" (nested "${...}" allowed), or -1."""
    depth = 1
    index = start
    while index < len(text):
        if text.startswith("${", index):
            depth += 1
            index += 2
            continue
        if text[index] == "}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return -1


def find_references(text: str) -> list[Reference]:
    """Find the variables a compose string refers to, at the top level only.

    "$$" is an escaped literal dollar sign and is skipped. A reference nested inside
    another one ("${A:-${B}}") is not returned here: it stays in the outer reference's
    body, because whether it matters depends on the outer variable's value. Run
    find_references on the body to get it. Malformed syntax is ignored.
    """
    refs: list[Reference] = []
    index = 0
    while index < len(text):
        if text[index] != "$":
            index += 1
            continue

        following = text[index + 1 : index + 2]
        if following == "$":  # escaped dollar sign
            index += 2
        elif following == "{":
            match = _NAME.match(text, index + 2)
            if not match:
                index += 2
                continue
            name, pos = match.group(), match.end()
            if text[pos : pos + 1] == "}":
                refs.append(Reference(name, "plain"))
                index = pos + 1
                continue
            operator = text[pos : pos + 2]
            if operator not in _OPERATORS:
                operator = text[pos : pos + 1]
            if operator not in _OPERATORS:
                index = pos  # malformed: skip it
                continue
            body_start = pos + len(operator)
            end = _closing_brace(text, body_start)
            if end == -1:
                index = pos  # unterminated: skip it
                continue
            kind, treat_empty = _OPERATORS[operator]
            refs.append(Reference(name, kind, treat_empty, text[body_start:end]))
            index = end + 1
        else:
            match = _NAME.match(text, index + 1)
            if match:
                refs.append(Reference(match.group(), "plain"))
                index = match.end()
            else:
                index += 1
    return refs
