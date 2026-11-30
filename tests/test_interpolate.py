import pytest

from envkeep.interpolate import find_references


def summary(text):
    return [(r.name, r.kind, r.treat_empty_as_unset) for r in find_references(text)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("$VAR", [("VAR", "plain", False)]),
        ("${VAR}", [("VAR", "plain", False)]),
        ("${VAR:-x}", [("VAR", "default", True)]),
        ("${VAR-x}", [("VAR", "default", False)]),
        ("${VAR:?must be set}", [("VAR", "required", True)]),
        ("${VAR?must be set}", [("VAR", "required", False)]),
        ("${VAR:+x}", [("VAR", "alternate", True)]),
        ("${VAR+x}", [("VAR", "alternate", False)]),
        ("${VAR:-}", [("VAR", "default", True)]),
        ("$VAR-suffix", [("VAR", "plain", False)]),
        ("a $A and ${B} and $$C", [("A", "plain", False), ("B", "plain", False)]),
        ("${A:-x}${B}", [("A", "default", True), ("B", "plain", False)]),
        ("${A:-${B}}", [("A", "default", True)]),  # nested reference is conditional
        ("${A:-${B:-${C}}}", [("A", "default", True)]),
    ],
)
def test_finds_references(text, expected):
    assert summary(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "$$VAR",
        "$${VAR}",
        "plain text",
        "",
        "$1",
        "price: 5$",
        "${",
        "${A",
        "${A:-x",
        "${1A}",
        "${A:x}",
    ],
)
def test_ignores_escapes_and_malformed_syntax(text):
    assert find_references(text) == []
