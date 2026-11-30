from __future__ import annotations

from collections.abc import Hashable
from typing import Any

import yaml


class YamlSyntaxError(ValueError):
    """The text isn't valid YAML. The message gives a position, never source text."""


class _DuplicateKeyError(yaml.YAMLError):
    """A mapping key was written twice. Carries only a position, never the key text."""

    def __init__(self, line: int, column: int) -> None:
        super().__init__("duplicate key")
        self.line = line
        self.column = column


def _describe_syntax_error(exc: yaml.YAMLError) -> str:
    """Describe a YAML error by position only, never by source text.

    PyYAML's own message embeds the offending source line, which could be a secret.
    """
    mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
    if mark is None:
        return "invalid YAML syntax"
    return f"invalid YAML syntax at line {mark.line + 1}, column {mark.column + 1}"


class _UniqueKeyLoader(yaml.SafeLoader):
    """A SafeLoader that rejects duplicate keys instead of silently keeping the last."""

    def construct_mapping(self, node, deep=False):
        if isinstance(node, yaml.MappingNode):
            seen = set()
            for key_node, _ in node.value:
                if key_node.tag == "tag:yaml.org,2002:merge":
                    continue  # "<<: *anchor" merges may be overridden by explicit keys
                key = self.construct_object(key_node, deep=True)
                if not isinstance(key, Hashable):
                    continue  # the parent class reports unhashable keys itself
                if key in seen:
                    mark = key_node.start_mark
                    raise _DuplicateKeyError(mark.line + 1, mark.column + 1)
                seen.add(key)
        return super().construct_mapping(node, deep=deep)


def load_yaml(text: str) -> Any:
    """Parse YAML text safely. Raises YamlSyntaxError with a position-only message."""
    try:
        # A SafeLoader subclass: never builds arbitrary Python objects,
        # and rejects duplicate keys at every level.
        return yaml.load(text, Loader=_UniqueKeyLoader)  # noqa: S506
    except _DuplicateKeyError as exc:
        raise YamlSyntaxError(
            f"invalid YAML: duplicate key at line {exc.line}, column {exc.column}"
        ) from None
    except yaml.YAMLError as exc:
        raise YamlSyntaxError(_describe_syntax_error(exc)) from None