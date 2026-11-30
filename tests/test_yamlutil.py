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


def test_duplicate_key_in_an_inline_merge_source_is_rejected():
    # The exact case from the review, in flow style
    text = "services: {web: {<<: {env_file: missing.env, env_file: existing.env}}}\n"

    with pytest.raises(YamlSyntaxError, match="duplicate key at line 1"):
        load_yaml(text)


def test_duplicate_key_in_an_inline_merge_source_in_block_style():
    text = "web:\n  <<:\n    env_file: missing.env\n    env_file: existing.env\n"

    with pytest.raises(YamlSyntaxError, match="duplicate key at line 4, column 5"):
        load_yaml(text)


def test_duplicate_key_in_a_merge_source_list_is_rejected():
    text = "a: &a {x: 1}\nb:\n  <<: [*a, {y: 1, y: 2}]\n"

    with pytest.raises(YamlSyntaxError, match="duplicate key at line 3"):
        load_yaml(text)


def test_duplicate_key_in_an_aliased_merge_source_is_rejected():
    text = "base: &b {x: 1, x: 2}\nderived:\n  <<: *b\n"

    with pytest.raises(YamlSyntaxError, match="duplicate key at line 1"):
        load_yaml(text)


def test_explicit_key_may_still_override_a_merged_key():
    text = "base: &base\n  x: 1\nderived:\n  <<: *base\n  x: 2\n"

    assert load_yaml(text)["derived"] == {"x": 2}


def test_reused_anchor_that_overrides_a_merged_key_is_valid():
    # The anchored mapping has its own merge plus an override, and is merged elsewhere.
    # Regression guard: this must not be reported as a duplicate key.
    text = "base: &base\n  x: 1\nnested:\n  inner: &i\n    <<: *base\n    x: 2\nuser:\n  <<: *i\n"

    data = load_yaml(text)  # must not raise

    assert data["nested"]["inner"] == {"x": 2}
    assert "x" in data["user"]  # which value wins here is up to PyYAML, not envkeep


def test_two_merge_keys_are_not_duplicates():
    text = "a: &a {x: 1}\nb: &b {y: 2}\nc:\n  <<: *a\n  <<: *b\n"

    assert load_yaml(text)["c"]["y"] == 2  # no "duplicate key" error


def test_impossible_date_becomes_a_syntax_error():
    with pytest.raises(YamlSyntaxError) as excinfo:
        load_yaml("x-date: 2020-13-45\n")

    assert "could not be read" in str(excinfo.value)


def test_impossible_date_error_has_no_original_text_and_no_chain():
    with pytest.raises(YamlSyntaxError) as excinfo:
        load_yaml("x-date: 2020-13-45\n")

    assert "month" not in str(excinfo.value)  # the original ValueError text
    assert "2020" not in str(excinfo.value)
    assert excinfo.value.__cause__ is None


def test_impossible_timestamp_with_time_is_also_handled():
    with pytest.raises(YamlSyntaxError):
        load_yaml("x: 2020-01-01 25:61:61\n")


def test_valid_dates_still_load():
    import datetime

    assert load_yaml("x: 2020-01-31\n") == {"x": datetime.date(2020, 1, 31)}


def test_deeply_nested_document_does_not_crash():
    text = "[" * 50000 + "]" * 50000

    with pytest.raises(YamlSyntaxError):
        load_yaml(text)
