import pytest

from envkeep.interpolate import expand, find_references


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
        ("${A:-${B}}", [("A", "default", True)]),  # nested reference stays in the body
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


def test_nested_expression_is_kept_as_the_body():
    [outer] = find_references("${A:-${B:?need B}}")

    assert outer.name == "A"
    assert outer.body == "${B:?need B}"
    assert [(r.name, r.kind) for r in find_references(outer.body)] == [("B", "required")]


def test_body_of_a_simple_default_is_plain_text():
    [ref] = find_references("${A:-fallback}")
    assert ref.body == "fallback"
    assert find_references(ref.body) == []


def test_plain_reference_has_no_body():
    [ref] = find_references("${A}")
    assert ref.body == ""


@pytest.mark.parametrize(
    ("text", "values", "expected"),
    [
        ("plain", {}, "plain"),
        ("${DIR}/a.env", {"DIR": "cfg"}, "cfg/a.env"),
        ("$DIR/a.env", {"DIR": "cfg"}, "cfg/a.env"),
        ("${DIR}/a.env", {}, None),
        ("${DIR}/a.env", {"DIR": ""}, "/a.env"),
        ("${DIR:-cfg}/a.env", {}, "cfg/a.env"),
        ("${DIR:-cfg}/a.env", {"DIR": ""}, "cfg/a.env"),
        ("${DIR-cfg}/a.env", {"DIR": ""}, "/a.env"),
        ("${DIR:?need}/a.env", {}, None),
        ("${DIR:?need}/a.env", {"DIR": ""}, None),
        ("${DIR?need}/a.env", {"DIR": ""}, "/a.env"),
        ("${A:+x}", {"A": "1"}, "x"),
        ("${A:+x}", {}, ""),
        ("${A+x}", {"A": ""}, "x"),
        ("${A:-${B}}", {"B": "b"}, "b"),
        ("${A:-${B}}", {}, None),
        ("${A:-${B}}", {"A": "a"}, "a"),
        ("price $$5", {}, "price $5"),
        ("${A}${B}", {"A": "1", "B": "2"}, "12"),
    ],
)
def test_expand(text, values, expected):
    assert expand(text, values) == expected


def test_expand_gives_up_on_extreme_nesting():
    text = "${A:-" * 2000 + "x" + "}" * 2000

    assert expand(text, {}) is None  # no RecursionError
