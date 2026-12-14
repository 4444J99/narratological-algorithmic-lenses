"""Tests for LensRenderer chromatic lens color adjustments and SVG rendering."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import pytest

from art_from_narratological_lenses.lens_renderer import LensRenderer, _adjust_chromatic_color
from art_from_narratological_lenses.narrative_engine import NarrativeVisualizationEngine


@pytest.fixture
def engine() -> NarrativeVisualizationEngine:
    return NarrativeVisualizationEngine(width=1400, height=900)


@pytest.fixture
def renderer(engine: NarrativeVisualizationEngine) -> LensRenderer:
    return LensRenderer(engine=engine)


class TestChromaticLensColors:
    """Test chromatic lens color adjustments and emitted SVG fill values."""

    def test_chromatic_lens_emits_valid_svg_fill_colors(
        self, renderer: LensRenderer
    ) -> None:
        svg_str = renderer.render_with_lens("heros_journey", "chromatic")
        root = ET.fromstring(svg_str)

        assert root.tag == "g"
        assert root.get("id") == "lens-chromatic-heros_journey"

        circles = root.findall("circle")
        assert len(circles) == 12

        hex_pattern = re.compile(r"^#[0-9a-fA-F]{6}$")
        fills = [circle.get("fill") for circle in circles]

        for fill in fills:
            assert fill is not None
            assert hex_pattern.match(fill), f"Invalid fill color format: {fill}"

        # At least two stages must have different fill colors after transformation
        assert len(set(fills)) >= 2

    def test_chromatic_lens_transforms_source_palette_colors(
        self, renderer: LensRenderer, engine: NarrativeVisualizationEngine
    ) -> None:
        base_positions = engine.compute_layout("heros_journey")
        svg_str = renderer.render_with_lens("heros_journey", "chromatic")
        root = ET.fromstring(svg_str)
        circles = root.findall("circle")

        for i, (pos, circle) in enumerate(zip(base_positions, circles, strict=True)):
            emitted_fill = circle.get("fill")
            assert emitted_fill is not None

            # Calculate expected chromatic shift
            n = len(base_positions)
            hue_shift = (360 * i / n) % 360
            config = renderer.get_lens_config("chromatic")
            expected_color = _adjust_chromatic_color(
                pos.color, hue_shift, config.saturation_boost
            )

            assert emitted_fill == expected_color

            # For stages with hue_shift > 0, emitted fill must differ from source pos.color
            if hue_shift > 0:
                assert (
                    emitted_fill != pos.color
                ), f"Stage {i} ({pos.name}) hue_shift={hue_shift} but fill color did not change"

    def test_chromatic_edges_use_transformed_source_color(
        self, renderer: LensRenderer, engine: NarrativeVisualizationEngine
    ) -> None:
        model_name = "heros_journey"
        svg = renderer.render_with_lens(model_name, "chromatic")
        assert svg == renderer.render_with_lens(model_name, "chromatic")
        root = ET.fromstring(svg)
        fills = [circle.get("fill") for circle in root.findall("circle")]
        edges = engine.get_model(model_name).stage_connections

        for (source, _), line in zip(edges, root.findall("line"), strict=True):
            assert line.get("stroke") == fills[source]

    def test_adjust_chromatic_color_helper(self) -> None:
        # Check hue shift and saturation boost logic directly
        orig = "#c9a227"
        # Same hue (0 deg shift), saturation boosted
        boosted = _adjust_chromatic_color(orig, 0.0, 1.4)
        assert boosted != orig

        # Shifted hue (180 deg)
        shifted = _adjust_chromatic_color(orig, 180.0, 1.0)
        assert shifted != orig

    def test_non_chromatic_lenses_output_preserved(
        self, renderer: LensRenderer
    ) -> None:
        for lens in ("topographic", "temporal", "relational"):
            svg_str = renderer.render_with_lens("three_act", lens)
            root = ET.fromstring(svg_str)
            assert root.get("id") == f"lens-{lens}-three_act"
            circles = root.findall("circle")
            assert len(circles) == 3

    def test_invalid_lens_error_raised(self, renderer: LensRenderer) -> None:
        with pytest.raises(ValueError, match="Unknown lens"):
            renderer.get_lens_config("invalid_lens")  # type: ignore[arg-type]

    def test_invalid_model_error_raised(self, renderer: LensRenderer) -> None:
        with pytest.raises(ValueError, match="Unknown narrative model"):
            renderer.render_with_lens("invalid_model", "chromatic")
