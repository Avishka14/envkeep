from __future__ import annotations

from collections.abc import Hashable
from typing import Any

import yaml

_MERGE_TAG = "tag:yaml.org,2002:merge"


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

    def get_single_data(self):
        node = self.get_single_node()
        if node is None:
            return None
        self._reject_duplicate_keys(node)
        return self.construct_document(node)

    def _reject_duplicate_keys(self, root: yaml.Node) -> None:
        """Check every mapping in the document for repeated keys.

        This runs on the raw node tree BEFORE PyYAML constructs anything, for two reasons:
        PyYAML never constructs a "<<" merge source as a mapping of its own (it copies its
        entries into the parent), and it rewrites nodes in place while flattening merges,
        which would make a legitimate override look like a duplicate. Each mapping's own
        explicit keys are compared only with each other, so an explicit key may still
        override a merged one. Iterative, and each shared node is visited once.
        """
        visited: set[int] = set()
        stack: list[yaml.Node] = [root]
        while stack:
            node = stack.pop()
            if id(node) in visited:
                continue
            visited.add(id(node))

            if isinstance(node, yaml.SequenceNode):
                stack.extend(reversed(node.value))  # reversed: report the earliest first
            elif isinstance(node, yaml.MappingNode):
                seen: set[Hashable] = set()
                children: list[yaml.Node] = []
                for key_node, value_node in node.value:
                    children.append(value_node)  # merge sources are checked too
                    if key_node.tag == _MERGE_TAG:
                        continue  # a merge key is not a regular key
                    key = self.construct_object(key_node, deep=True)
                    if not isinstance(key, Hashable):
                        continue  # PyYAML reports unhashable keys itself
                    if key in seen:
                        mark = key_node.start_mark
                        raise _DuplicateKeyError(mark.line + 1, mark.column + 1)
                    seen.add(key)
                stack.extend(reversed(children))


def load_yaml(text: str) -> Any:
    """Parse YAML text safely. Raises YamlSyntaxError with a position-only message."""
    try:
        # A SafeLoader subclass: never builds arbitrary Python objects,
        # and rejects duplicate keys at every level, including inside merge sources.
        return yaml.load(text, Loader=_UniqueKeyLoader)  # noqa: S506
    except _DuplicateKeyError as exc:
        raise YamlSyntaxError(
            f"invalid YAML: duplicate key at line {exc.line}, column {exc.column}"
        ) from None
    except yaml.YAMLError as exc:
        raise YamlSyntaxError(_describe_syntax_error(exc)) from None
    except (ValueError, TypeError, OverflowError, RecursionError, MemoryError):
        # A scalar that looks like a typed value but isn't one (for example the date
        # 2020-13-45), or a document too deeply nested to read. The original message is
        # deliberately dropped: it is not part of our contract and could carry file text.
        raise YamlSyntaxError(
            "invalid YAML: a value could not be read "
            "(for example an impossible date, or nesting that is too deep)"
        ) from None
