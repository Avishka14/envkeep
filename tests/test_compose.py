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
    result = analyze(tmp_path, "a: ${A:?need it}\n", env={"A": "x"}, shell_env={"A": ""})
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


def test_env_file_path_with_defined_variable_is_checked(tmp_path):
    result = analyze(
        tmp_path,
        "services:\n  web:\n    env_file: ${CONFIG_DIR}/missing.env\n",
        env={"CONFIG_DIR": "cfg"},
    )

    assert result.missing_env_files == [EnvFileRef("web", "${CONFIG_DIR}/missing.env")]
    assert result.undefined == {}
    assert not result.ok


def test_env_file_path_with_defined_variable_passes_when_the_file_exists(tmp_path):
    (tmp_path / "cfg").mkdir()
    (tmp_path / "cfg" / "web.env").write_text("A=1\n", encoding="utf-8")

    result = analyze(
        tmp_path,
        "services:\n  web:\n    env_file: ${CONFIG_DIR}/web.env\n",
        env={"CONFIG_DIR": "cfg"},
    )

    assert result.ok


def test_env_file_path_with_undefined_variable_reports_the_variable_not_the_file(tmp_path):
    result = analyze(tmp_path, "services:\n  web:\n    env_file: ${CONFIG_DIR}/web.env\n")

    assert result.undefined == {"CONFIG_DIR": ["services.web.env_file"]}
    assert result.missing_env_files == []


def test_env_file_path_default_is_used_when_the_variable_is_unset(tmp_path):
    text = "services:\n  web:\n    env_file: ./${STAGE:-dev}.env\n"

    assert analyze(tmp_path, text).missing_env_files == [EnvFileRef("web", "./${STAGE:-dev}.env")]

    (tmp_path / "dev.env").write_text("A=1\n", encoding="utf-8")
    assert analyze(tmp_path, text).ok


def test_env_file_path_uses_the_variable_value_when_it_is_set(tmp_path):
    (tmp_path / "prod.env").write_text("A=1\n", encoding="utf-8")

    result = analyze(
        tmp_path,
        "services:\n  web:\n    env_file: ./${STAGE:-dev}.env\n",
        env={"STAGE": "prod"},
    )

    assert result.ok


def test_env_file_path_follows_the_shell_environment(tmp_path):
    text = "services:\n  web:\n    env_file: ${CONFIG_DIR}/web.env\n"

    result = analyze(tmp_path, text, env={"CONFIG_DIR": "a"}, shell_env={"CONFIG_DIR": "b"})

    assert result.missing_env_files == [EnvFileRef("web", "${CONFIG_DIR}/web.env")]


def test_optional_env_file_with_a_variable_is_never_reported(tmp_path):
    result = analyze(
        tmp_path,
        "services:\n  web:\n    env_file:\n      - path: ${DIR}/x.env\n        required: false\n",
        env={"DIR": "cfg"},
    )

    assert result.ok


def test_expanded_path_values_are_not_printed_in_the_result(tmp_path):
    result = analyze(
        tmp_path,
        "services:\n  web:\n    env_file: ${SECRET_DIR}/web.env\n",
        env={"SECRET_DIR": "supersecret"},
    )

    assert "supersecret" not in repr(result)


# nested references

NESTED = 'image: "${IMAGE:-${FALLBACK:?set FALLBACK}}"\n'


def test_active_nested_fallback_is_checked(tmp_path):
    result = analyze(tmp_path, NESTED)  # IMAGE and FALLBACK both undefined

    assert list(result.undefined) == ["FALLBACK"]
    assert result.optional == ["IMAGE"]
    assert not result.ok


def test_inactive_nested_fallback_is_not_required(tmp_path):
    result = analyze(tmp_path, NESTED, env={"IMAGE": "app:1"})
    assert result.ok


def test_colon_default_treats_empty_as_unset_so_the_fallback_is_active(tmp_path):
    result = analyze(tmp_path, NESTED, env={"IMAGE": ""})
    assert list(result.undefined) == ["FALLBACK"]


def test_default_without_colon_keeps_an_empty_value_so_the_fallback_is_inactive(tmp_path):
    result = analyze(tmp_path, 'image: "${IMAGE-${FALLBACK:?need it}}"\n', env={"IMAGE": ""})
    assert result.ok


def test_defined_but_blank_required_fallback_is_reported_as_empty(tmp_path):
    result = analyze(tmp_path, NESTED, env={"FALLBACK": ""})
    assert list(result.empty) == ["FALLBACK"]


def test_chain_of_defaults_is_followed_until_a_value_is_found(tmp_path):
    text = 'a: "${A:-${B:-${C}}}"\n'

    assert list(analyze(tmp_path, text).undefined) == ["C"]
    assert analyze(tmp_path, text, env={"B": "x"}).ok
    assert analyze(tmp_path, text, env={"A": "x"}).ok


def test_alternate_value_is_checked_only_when_the_variable_is_set(tmp_path):
    text = 'a: "${A:+${B}}"\n'

    assert analyze(tmp_path, text).ok  # A unset: the replacement isn't used
    assert list(analyze(tmp_path, text, env={"A": "x"}).undefined) == ["B"]
    assert analyze(tmp_path, text, env={"A": ""}).ok  # ":+" treats empty as unset


def test_alternate_without_colon_is_active_for_an_empty_value(tmp_path):
    result = analyze(tmp_path, 'a: "${A+${B}}"\n', env={"A": ""})
    assert list(result.undefined) == ["B"]


def test_error_message_text_is_not_evaluated(tmp_path):
    result = analyze(tmp_path, 'a: "${A:?please set ${B}}"\n', env={"A": "x"})
    assert result.ok


def test_escaped_dollar_inside_a_nested_default_is_ignored(tmp_path):
    assert analyze(tmp_path, 'a: "${A:-$$B}"\n').ok


def test_nested_reference_location_is_the_same_as_the_outer_one(tmp_path):
    result = analyze(tmp_path, "services:\n  web:\n    image: ${A:-${B}}\n")
    assert result.undefined == {"B": ["services.web.image"]}


def test_extremely_deep_nesting_is_handled_without_crashing(tmp_path):
    depth = 2000
    text = "${A:-" * depth + "${Z}" + "}" * depth

    result = analyze_compose({"x": text}, {}, tmp_path)

    assert isinstance(result.ok, bool)  # completes quickly; no RecursionError


def test_duplicate_key_inside_a_merge_source_is_rejected():
    text = "services:\n  web:\n    <<:\n      env_file: a.env\n      env_file: b.env\n"

    with pytest.raises(ComposeError, match="duplicate key"):
        load_compose_text(text)


def test_impossible_date_in_a_compose_file_is_a_compose_error():
    with pytest.raises(ComposeError):
        load_compose_text("x-date: 2020-13-45\nservices: {}\n")
