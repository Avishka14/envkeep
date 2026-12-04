from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from envkeep.interpolate import expand, find_references
from envkeep.yamlutil import YamlSyntaxError, load_yaml


class ComposeError(ValueError):
    """The compose file can't be used. The message never contains file contents."""


@dataclass(frozen=True)
class EnvFileRef:
    """An env_file entry of one service."""

    service: str
    path: str
    required: bool = True


@dataclass
class ComposeResult:
    """What is wrong with a compose file. Holds names and locations, never values."""

    undefined: dict[str, list[str]] = field(default_factory=dict)  # name -> locations
    empty: dict[str, list[str]] = field(default_factory=dict)  # ${VAR:?} but blank
    optional: list[str] = field(default_factory=list)  # names that have a default
    missing_env_files: list[EnvFileRef] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.undefined or self.empty or self.missing_env_files)


def load_compose_text(text: str) -> Any:
    """Parse compose file text. Raises ComposeError if it can't be used."""
    try:
        data = load_yaml(text)
    except YamlSyntaxError as exc:
        raise ComposeError(str(exc)) from None
    if not isinstance(data, dict):
        raise ComposeError("expected a mapping at the top level; is this a compose file?")
    return data


def _iter_strings(root: Any) -> Iterator[tuple[str, str]]:
    """Yield (location, text) for every string value in the document.

    Iterative, and each list or mapping is visited once, so deep nesting and shared
    YAML aliases can't cause a crash or a blow-up.
    """
    seen: set[int] = set()
    stack: list[tuple[str, Any]] = [("", root)]
    while stack:
        path, node = stack.pop()
        if isinstance(node, str):
            yield path, node
        elif isinstance(node, dict):
            if id(node) in seen:
                continue
            seen.add(id(node))
            for key, value in node.items():
                stack.append((f"{path}.{key}" if path else str(key), value))
        elif isinstance(node, list):
            if id(node) in seen:
                continue
            seen.add(id(node))
            for index, value in enumerate(node):
                stack.append((f"{path}[{index}]", value))


def _env_file_refs(data: dict) -> list[EnvFileRef]:
    """Collect env_file entries: a string, a list of strings, or {path, required}."""
    services = data.get("services")
    if not isinstance(services, dict):
        return []

    refs: list[EnvFileRef] = []
    for service, spec in services.items():
        if not isinstance(spec, dict):
            continue
        value = spec.get("env_file")
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, str):
                refs.append(EnvFileRef(str(service), item))
            elif isinstance(item, dict) and isinstance(item.get("path"), str):
                required = item.get("required", True) is not False
                refs.append(EnvFileRef(str(service), item["path"], required))
    return refs


_MAX_NESTING = 32  # deeper nesting is ignored, which keeps pathological files fast


def _evaluate(
    text: str,
    location: str,
    values: Mapping[str, str],
    undefined: dict[str, set[str]],
    empty: dict[str, set[str]],
    optional: set[str],
) -> None:
    """Record every variable problem in one string, following only the active branches.

    A nested expression such as the fallback in ${A:-${B:?need B}} is evaluated only
    when Compose would evaluate it, given the effective values. Iterative, so deep
    nesting can't cause a RecursionError.
    """
    stack = [(text, 0)]
    while stack:
        current, depth = stack.pop()
        for ref in find_references(current):
            value = values.get(ref.name)
            unset = value is None or (ref.treat_empty_as_unset and value == "")

            if ref.kind in ("plain", "required"):
                if value is None:
                    undefined.setdefault(ref.name, set()).add(location)
                elif ref.kind == "required" and unset:
                    empty.setdefault(ref.name, set()).add(location)
                continue

            optional.add(ref.name)
            active = unset if ref.kind == "default" else not unset
            if active and ref.body and depth < _MAX_NESTING:
                stack.append((ref.body, depth + 1))


def analyze_compose(
    data: dict,
    env: Mapping[str, str],
    base_dir: Path,
    shell_env: Mapping[str, str] | None = None,
) -> ComposeResult:
    """Find undefined variables and missing env_file entries.

    env holds the values Compose would read from the project's .env file. shell_env,
    when given, also counts, and wins over env, as it does in Compose.
    """
    values = {**env, **(shell_env or {})}
    undefined: dict[str, set[str]] = {}
    empty: dict[str, set[str]] = {}
    optional: set[str] = set()

    for location, text in _iter_strings(data):
        _evaluate(text, location, values, undefined, empty, optional)

    missing: list[EnvFileRef] = []
    for ref in _env_file_refs(data):
        if not ref.required:
            continue
        # Expand ${VAR} in the path the way Compose does. If a variable it needs is
        # undefined, the real path is unknown: skip the check (that variable is
        # already reported where the path is written).
        resolved = expand(ref.path, values)
        if not resolved:
            continue
        if not (base_dir / resolved).is_file():
            missing.append(ref)  # reported as written, never with expanded values

    return ComposeResult(
        undefined={name: sorted(locs) for name, locs in sorted(undefined.items())},
        empty={name: sorted(locs) for name, locs in sorted(empty.items())},
        optional=sorted(optional),
        missing_env_files=sorted(missing, key=lambda ref: (ref.service, ref.path)),
    )
