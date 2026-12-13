"""Fountain script parser.

Parses .fountain files into Script models.
Adheres to Fountain 1.1 syntax spec.
"""

from __future__ import annotations

import re
from pathlib import Path

from narratological.models.analysis import Character, Scene, Script


class FountainParser:
    """State-machine parser for Fountain syntax."""

    def __init__(self) -> None:
        self._reset()

    def _reset(self) -> None:
        """Reset parser state before parsing a new document."""
        self.scenes: list[Scene] = []
        self.characters: set[str] = set()
        self._current_scene: Scene | None = None
        self._current_content: list[str] = []
        self._scene_characters: set[str] = set()

    def parse(self, text: str) -> tuple[list[Scene], list[Character]]:
        """Parse fountain text into scenes and characters."""
        self._reset()
        lines = text.splitlines()

        # Ensure we capture the final scene
        if lines and lines[-1].strip():
            lines.append("")

        lines = [line.rstrip() for line in lines]
        # A cue is judged by its neighbours; the start of the document and a
        # scene heading count as the empty line before it.
        previous = ""

        for index, line in enumerate(lines):
            following = lines[index + 1] if index + 1 < len(lines) else ""
            after_break = not previous or self._is_scene_heading(previous)
            previous = line

            if self._is_scene_heading(line):
                self._finalize_current_scene()
                self._start_new_scene(line)
            elif after_break and following and self._is_character_cue(line):
                char_name = self._extract_character_name(line)
                self.characters.add(char_name)
                self._scene_characters.add(char_name)
            elif self._current_scene:
                # Cues are left out, so the summary is built from the rest.
                self._current_content.append(line.removeprefix("!"))

        self._finalize_current_scene()

        # Create Character models
        char_models = [
            Character(name=name, role="character", description="Extracted from script")
            for name in sorted(self.characters)
        ]

        return self.scenes, char_models

    def _is_scene_heading(self, line: str) -> bool:
        """Check if line is a scene heading."""
        # Forced scene heading
        if line.startswith("."):
            return True

        # Standard scene headings
        # INT, EXT, EST, INT./EXT., INT/EXT, I/E
        heading_prefixes = (
            "INT ",
            "EXT ",
            "EST ",
            "INT.",
            "EXT.",
            "EST.",
            "INT./EXT.",
            "INT/EXT ",
            "I/E ",
            "I/E.",
        )
        return line.upper().startswith(heading_prefixes)

    def _is_character_cue(self, line: str) -> bool:
        """Check if a line's own text can be a character cue.

        The caller applies the Fountain rule about neighbouring lines: an empty
        line before the cue and a non-empty line after it. That keeps an
        isolated uppercase line such as ``BOOM`` as action.

        On its own text a cue must be uppercase apart from a parenthetical
        extension, such as ``HANS (on the radio)``. A forced ``@`` prefix allows
        any case, and a forced ``!`` prefix always marks action. An uppercase
        line ending in sentence punctuation (``.``, ``!`` or ``?``) is action
        prose.
        """
        if line.startswith("!"):
            return False

        if line.startswith("@"):
            return True

        if not self._extract_character_name(line).isupper():
            return False

        # Ignore common transitions that might look like characters
        transitions = {"CUT TO:", "FADE OUT.", "SMASH CUT TO:", "FADE IN:", "THE END"}
        if line in transitions:
            return False

        # Sentence-terminal punctuation marks action prose, not a cue.
        if line.endswith((".", "!", "?")):
            return False

        return True

    def _extract_character_name(self, line: str) -> str:
        """Clean character name from cue."""
        if line.startswith("@"):
            name = line[1:]
        else:
            name = line

        # Remove parentheticals like (V.O.), (O.S.), (CONT'D)
        name = re.sub(r"\s*\(.*\)", "", name)
        # Remove caret for dual dialogue
        name = name.rstrip("^").strip()

        return name

    def _start_new_scene(self, heading: str) -> None:
        """Initialize a new scene."""
        clean_heading = heading.lstrip(".").strip()
        self._current_scene = Scene(
            number=len(self.scenes) + 1,
            slug=clean_heading,
            summary="",  # Will be generated later
            characters_present=[],  # Will be populated
        )
        self._current_content = []
        self._scene_characters = set()

    def _finalize_current_scene(self) -> None:
        """Save the current scene."""
        if self._current_scene:
            # Generate summary from content
            content_text = "\n".join(self._current_content).strip()
            summary = self._generate_summary(content_text)

            self._current_scene.summary = summary
            self._current_scene.characters_present = sorted(self._scene_characters)

            self.scenes.append(self._current_scene)

    def _generate_summary(self, content: str) -> str:
        """Generate a summary from the first few action lines."""
        lines = content.split("\n")
        action_lines = []

        for line in lines:
            if not line.strip():
                continue
            # Skip parentheticals
            if line.strip().startswith("("):
                continue

            action_lines.append(line.strip())
            if len(action_lines) >= 3:
                break

        summary = " ".join(action_lines)
        if len(summary) > 200:
            summary = summary[:197] + "..."

        return summary or "Scene action"


def parse_fountain(source: Path | str) -> Script:
    """Parse a .fountain file or direct text content into a Script model."""
    if isinstance(source, Path):
        if not source.exists():
            raise FileNotFoundError(f"File not found: {source}")
        text = source.read_text(encoding="utf-8")
        title = source.stem.replace("_", " ").title()
    else:
        # Check if source is a string representing a path that exists
        try:
            potential_path = Path(source)
            if len(source) < 260 and potential_path.exists() and potential_path.is_file():
                text = potential_path.read_text(encoding="utf-8")
                title = potential_path.stem.replace("_", " ").title()
            else:
                text = source
                title = "Untitled Script"
        except Exception:
            text = source
            title = "Untitled Script"

    parser = FountainParser()
    scenes, characters = parser.parse(text)

    # Estimate pages (Fountain: ~55 lines per page roughly)
    page_count = max(1, text.count("\n") // 55)

    return Script(
        title=title,
        format="Fountain",
        page_count=page_count,
        scene_count=len(scenes),
        scenes=scenes,
        characters=characters,
    )
