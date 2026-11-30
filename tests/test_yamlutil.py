import pytest

from envkeep.yamlutil import YamlSyntaxError, load_yaml


def test_loads_valid_yaml():
    assert load_yaml("a: 1\nb: [x, y]\n") == {"a": 1, "b": ["x", "y"]}


def test_duplicate_key_is_reported_by_position_only():
    with pytest.raises(YamlSyntaxError) as excinfo:
        load_yaml("supersecret: 1\nsupersecret: 2\n")

    assert "duplicate key at line 2, column 1" in str(excinfo.value)
    assert "supersecret" not in str(excinfo.value)


def test_syntax_error_has_no_source_text_and_no_chained_exception():
    with pytest.raises(YamlSyntaxError) as excinfo:
        load_yaml('k: "supersecret\n')

    assert "supersecret" not in str(excinfo.value)
    assert excinfo.value.__cause__ is None
