import textwrap

import pytest

from envkeep.compose import (
    ComposeError,
    EnvFileRef,
    analyze_compose,
    load_compose_text,
)


def analyze(tmp_path, text, env=None, shell_env=None):
    data = load_compose_text(textwrap.dedent(text))
    return analyze_compose(data, env or {}, tmp_path, shell_env)


# loading


def test_top_level_must_be_a_mapping():
    with pytest.raises(ComposeError):
        load_compose_text("- just\n- a list\n")


def test_syntax_error_does_not_echo_the_source():
    with pytest.raises(ComposeError) as excinfo:
        load_compose_text('x: "supersecret\n')

    assert "supersecret" not in str(excinfo.value)


def test_duplicate_keys_are_rejected():
    with pytest.raises(ComposeError, match="duplicate key"):
        load_compose_text("services:\n  web: {}\n  web: {}\n")


# variables


def test_undefined_reference_is_reported_with_its_location(tmp_path):
    result = analyze(
        tmp_path,
        """
        services:
          web:
            environment:
              DB_URL: ${DB_URL}
        """,
    )

    assert result.undefined == {"DB_URL": ["services.web.environment.DB_URL"]}
    assert not result.ok


def test_list_items_get_an_index_in_their_location(tmp_path):
    result = analyze(
        tmp_path,
        """
        services:
          web:
            ports:
              - "${PORT}:80"
        """,
    )

    assert result.undefined == {"PORT": ["services.web.ports[0]"]}


def test_defined_variables_are_fine(tmp_path):
    result = analyze(
        tmp_path,
        "services:\n  web:\n    image: ${IMAGE}\n    command: $CMD\n",
        env={"IMAGE": "x", "CMD": "y"},
    )

    assert result.ok


def test_plain_reference_to_an_empty_variable_is_fine(tmp_path):
    assert analyze(tmp_path, "a: ${A}\n", env={"A": ""}).ok


def test_variables_with_defaults_are_optional_not_problems(tmp_path):
    result = analyze(tmp_path, "a: ${A:-1}\nb: ${B-2}\nc: ${C:+x}\n")

    assert result.ok
    assert result.optional == ["A", "B", "C"]


def test_required_reference_is_reported_when_undefined(tmp_path):
    result = analyze(tmp_path, "a: ${A:?A must be set}\n")
    assert list(result.undefined) == ["A"]


def test_colon_required_reference_is_reported_when_empty(tmp_path):
    result = analyze(tmp_path, "a: ${A:?must be set}\n", env={"A": ""})

    assert list(result.empty) == ["A"]
    assert not result.ok


def test_required_without_colon_accepts_an_empty_value(tmp_path):
    assert analyze(tmp_path, "a: ${A?must be set}\n", env={"A": ""}).ok


def test_escaped_dollar_signs_are_ignored(tmp_path):
    assert analyze(tmp_path, 'price: "costs $$5 or $${NOT_A_VAR}"\n').ok


def test_shell_environment_counts_when_provided(tmp_path):
    result = analyze(tmp_path, "a: ${A}\n", shell_env={"A": "1"})
    assert result.ok


def test_shell_environment_overrides_the_env_file(tmp_path):
    result = analyze(
        tmp_path, "a: ${A:?need it}\n", env={"A": "x"}, shell_env={"A": ""}
    )
    assert list(result.empty) == ["A"]


def test_every_location_of_a_variable_is_listed_sorted(tmp_path):
    result = analyze(tmp_path, "z: ${A}\na: ${A}\n")
    assert result.undefined == {"A": ["a", "z"]}


def test_shared_yaml_alias_is_visited_once(tmp_path):
    result = analyze(
        tmp_path,
        """
        base: &b
          command: ${A}
        one: *b
        two: *b
        """,
    )

    assert len(result.undefined["A"]) == 1


# env_file


def test_missing_env_file_is_reported(tmp_path):
    result = analyze(tmp_path, "services:\n  web:\n    env_file: ./web.env\n")

    assert result.missing_env_files == [EnvFileRef("web", "./web.env")]
    assert not result.ok


def test_existing_env_file_is_fine(tmp_path):
    (tmp_path / "web.env").write_text("A=1\n", encoding="utf-8")

    assert analyze(tmp_path, "services:\n  web:\n    env_file: ./web.env\n").ok


def test_env_file_list_and_long_syntax(tmp_path):
    result = analyze(
        tmp_path,
        """
        services:
          web:
            env_file:
              - ./a.env
              - path: ./b.env
                required: false
              - path: ./c.env
        """,
    )

    assert result.missing_env_files == [
        EnvFileRef("web", "./a.env"),
        EnvFileRef("web", "./c.env"),
    ]


def test_env_file_paths_with_variables_are_not_checked(tmp_path):
    assert analyze(
        tmp_path,
        "services:\n  web:\n    env_file: ./${STAGE:-dev}.env\n",
    ).ok
