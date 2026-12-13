"""Tests for Fountain script parsing."""

import pytest

from narratological.parsers.fountain import FountainParser, parse_fountain

FOUNTAIN_TEXT = """Title: Parser Fixture

INT. FARMHOUSE - DAY
John waits by the window.

JOHN
I heard the engine.

MARY (V.O.)
Then we still have time.

CUT TO:

.MONTAGE - THE ROAD
The truck rolls past empty fields.

DRIVER^
No turning back.
"""


def test_parse_fountain_text_extracts_scenes_and_characters():
    """Direct text input should become a Script with ordered scenes and characters."""
    script = parse_fountain(FOUNTAIN_TEXT)

    assert script.title == "Untitled Script"
    assert script.format == "Fountain"
    assert script.scene_count == 2
    assert [scene.slug for scene in script.scenes] == [
        "INT. FARMHOUSE - DAY",
        "MONTAGE - THE ROAD",
    ]
    assert script.scenes[0].characters_present == ["JOHN", "MARY"]
    assert script.scenes[0].summary.startswith("John waits by the window.")
    assert {character.name for character in script.characters} == {"DRIVER", "JOHN", "MARY"}


def test_parse_fountain_path_uses_file_stem_for_title(tmp_path):
    """Path input should be read from disk and derive a human title from the file name."""
    path = tmp_path / "sample_script.fountain"
    path.write_text(FOUNTAIN_TEXT, encoding="utf-8")

    script_from_path = parse_fountain(path)
    script_from_string_path = parse_fountain(str(path))

    assert script_from_path.title == "Sample Script"
    assert script_from_string_path.title == "Sample Script"
    assert script_from_path.scene_count == script_from_string_path.scene_count == 2


def test_parse_fountain_missing_path_raises_file_not_found(tmp_path):
    """Explicit Path input should fail clearly when the file does not exist."""
    missing = tmp_path / "missing.fountain"

    with pytest.raises(FileNotFoundError, match="File not found"):
        parse_fountain(missing)


def test_fountain_parser_can_be_reused_without_leaking_state():
    """A parser instance should not carry scenes or characters across parse calls."""
    parser = FountainParser()

    first_scenes, first_characters = parser.parse(FOUNTAIN_TEXT)
    second_scenes, second_characters = parser.parse("EXT. PORCH - NIGHT\nA porch light hums.")

    assert len(first_scenes) == 2
    assert {character.name for character in first_characters} == {"DRIVER", "JOHN", "MARY"}
    assert len(second_scenes) == 1
    assert second_scenes[0].slug == "EXT. PORCH - NIGHT"
    assert second_characters == []


def test_parse_fountain_long_non_path_string_is_treated_as_content():
    """Long script text should not be interpreted as a filesystem path."""
    long_text = "INT. ROOM - DAY\n" + ("A quiet room.\n" * 300)

    script = parse_fountain(long_text)

    assert script.scene_count == 1
    assert script.page_count > 1
    assert script.scenes[0].slug == "INT. ROOM - DAY"


UPPERCASE_ACTION_TEXT = """INT. HALLWAY - NIGHT

THE DOOR SLAMS.

MARA
Who is there?
"""


def test_uppercase_action_line_is_not_a_character_cue():
    """Sentence-like uppercase lines stay scene action, not attribution."""
    script = parse_fountain(UPPERCASE_ACTION_TEXT)

    assert {character.name for character in script.characters} == {"MARA"}
    assert script.scenes[0].characters_present == ["MARA"]
    assert script.scenes[0].summary.startswith("THE DOOR SLAMS.")
    assert "THE DOOR SLAMS." in script.scenes[0].summary


def test_uppercase_action_lines_ending_in_other_sentence_punctuation():
    """Action prose ending in ! or ? is not a cue either."""
    text = """INT. ALLEY - NIGHT

THE CROWD GASPS!

MARA
What was that?

THE WIND HOWLS?
"""

    script = parse_fountain(text)

    assert {character.name for character in script.characters} == {"MARA"}
    assert script.scenes[0].characters_present == ["MARA"]
    assert "THE CROWD GASPS!" in script.scenes[0].summary
    assert "THE WIND HOWLS?" in script.scenes[0].summary


def test_character_cue_forms_still_parse_as_characters():
    """Names, parenthetical suffixes, carets and forced @ cues stay cues."""
    text = """INT. ROOM - DAY

JOHN
Hello.

MARY (V.O.)
Still here.

DRIVER^
No turning back.

@NARRATOR
Once upon a time.
"""

    script = parse_fountain(text)

    assert {character.name for character in script.characters} == {
        "DRIVER",
        "JOHN",
        "MARY",
        "NARRATOR",
    }
    assert script.scenes[0].characters_present == ["DRIVER", "JOHN", "MARY", "NARRATOR"]


def test_isolated_uppercase_line_without_punctuation_is_action():
    """A cue needs dialogue under it, so a lone uppercase line is action."""
    script = parse_fountain("INT. BANK - DAY\n\nBOOM\n\nGlass everywhere.\n\nTHE LIGHTS DIE")

    assert script.characters == []
    assert script.scenes[0].characters_present == []
    assert script.scenes[0].summary == "BOOM Glass everywhere. THE LIGHTS DIE"


def test_forced_action_line_is_not_a_cue_and_loses_its_marker():
    """``!`` forces action even where the next line would read as dialogue."""
    script = parse_fountain("INT. SHOP - DAY\n\n!SCANNING THE AISLES\nHe stops.")

    assert script.characters == []
    assert script.scenes[0].summary == "SCANNING THE AISLES He stops."


def test_uppercase_line_inside_a_dialogue_block_is_not_a_cue():
    """A cue needs an empty line before it."""
    script = parse_fountain("INT. BANK - DAY\n\nTELLER\nDown!\nNO ONE MOVES\nPlease.")

    assert script.scenes[0].characters_present == ["TELLER"]


def test_forced_mixed_case_cue_and_lowercase_extension():
    """``@`` allows any case, and an extension need not be uppercase."""
    script = parse_fountain(
        "INT. TOWER - NIGHT\n\n@McCLANE\nCome out.\n\nHANS (on the radio)\nNo."
    )

    assert script.scenes[0].characters_present == ["HANS", "McCLANE"]


def test_cue_directly_under_a_scene_heading_is_still_a_cue():
    """A missing blank line after the heading does not lose the speaker."""
    script = parse_fountain("INT. ROOM - DAY\nMARA\nWho is there?")

    assert script.scenes[0].characters_present == ["MARA"]
