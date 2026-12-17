"""The docs must describe the send_command reply the way superior6000s.py builds it."""

import json

from fakes import repo_root

_DOCS = (
    "README.md",
    "CLAUDE.md",
    "custom_components/vesync/strings.json",
    "custom_components/vesync/translations/en.json",
)

_STRINGS = "custom_components/vesync/strings.json"
_TRANSLATIONS = "custom_components/vesync/translations/en.json"


def _text(name: str) -> str:
    return (repo_root() / name).read_text(encoding="utf-8")


def _developer_action_section() -> str:
    """The README's Developer action section, whitespace-normalised."""
    lines = _text("README.md").splitlines()
    headings = [line.strip() for line in lines if line.startswith("#")]
    assert "### Developer action" in headings, (
        f"the README has no Developer action section; its headings are: {headings}"
    )
    start = next(
        i for i, line in enumerate(lines) if line.strip() == "### Developer action"
    )
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("#")),
        len(lines),
    )
    return " ".join(line.strip() for line in lines[start:end])


def test_readme_developer_action_describes_the_reply() -> None:
    section = _developer_action_section()
    for key in ("`method`", "`data`", "`code`", "`msg`", "`device_code`", "`status`"):
        assert key in section, (
            f"the Developer action section must name {key}; it says: {section}"
        )
    assert "Superior 6000S only" in section, (
        f"status must be for a Superior 6000S only; the section says: {section}"
    )
    assert "`null` for any other device" in section, (
        f"status must be null for other devices; the section says: {section}"
    )
    assert "read-back fails" in section, (
        f"the section must say the read-back can fail and leave status null; "
        f"it says: {section}"
    )
    assert "administrator" in section, (
        f"the section must say an administrator is required; it says: {section}"
    )


def test_readme_developer_action_qualifies_device_code() -> None:
    section = _developer_action_section()
    assert "`device_code`" in section, (
        f"the Developer action section must name `device_code`; it says: {section}"
    )
    assert "no `code`" in section, (
        "the section must say `device_code` is null when the cloud's reply has "
        f"no `code`; it says: {section}"
    )


def test_readme_developer_action_only_answers() -> None:
    section = _developer_action_section()
    assert "only answers" in section, (
        f"the section must say the action only answers and returns the reply; "
        f"it says: {section}"
    )


def test_send_command_description_is_short_enough_for_the_ui() -> None:
    description = json.loads(_text(_STRINGS))["services"]["send_command"]["description"]
    assert len(description) <= 600, (
        "the send_command description must stay readable in the Actions UI; it "
        f"is {len(description)} characters: {description}"
    )


def test_readme_says_it_replaces_the_builtin_integration() -> None:
    intro = _text("README.md").split("## What it adds")[0]
    assert "replaces the built-in" in intro, (
        f"the intro must say the integration replaces the built-in one; "
        f"it says: {intro!r}"
    )


def test_no_doc_says_status_read_right_after() -> None:
    for name in _DOCS:
        found = [
            line.strip()
            for line in _text(name).splitlines()
            if "status read right after" in line
        ]
        assert not found, (
            f"{name} still claims the status is read right after: {found}"
        )


def test_send_command_description_matches_in_both_translation_files() -> None:
    strings_description = json.loads(_text(_STRINGS))["services"]["send_command"][
        "description"
    ]
    translations_description = json.loads(_text(_TRANSLATIONS))["services"][
        "send_command"
    ]["description"]
    assert strings_description == translations_description, (
        "strings.json and translations/en.json disagree about send_command: "
        f"strings.json says {strings_description!r}, en.json says "
        f"{translations_description!r}"
    )
    assert strings_description.startswith(
        "Developer tool. For administrators only."
    ), (
        "the send_command description must start with the admin notice: "
        f"{strings_description!r}"
    )


def test_translation_files_parse() -> None:
    for name in (_STRINGS, _TRANSLATIONS):
        try:
            with (repo_root() / name).open(encoding="utf-8") as handle:
                json.load(handle)
        except json.JSONDecodeError as err:
            raise AssertionError(f"{name} is not valid JSON: {err}") from err