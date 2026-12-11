"""ManimGX GPU RGBA vector overlays for Citadel Showcase (ASCII safe, zero background fill)."""
from __future__ import annotations

import json
import os
import numpy as np
from manimgx import *


def _get_params() -> dict:
    raw = os.environ.get("HYBRID_SCENE_PARAMS", "{}")
    try:
        return json.loads(raw)
    except Exception:
        return {}


class CitadelVectorHUD(Scene):
    def construct(self):
        params = _get_params()
        label_str = params.get("label", "OBSIDIAN CITADEL  |  RUST3D + CUDA AGX")

        accent = ManimColor("#F6B73C")
        cream = ManimColor("#F8E7B9")

        bar = Line(LEFT * 5.8 + DOWN * 3.1, LEFT * 2.4 + DOWN * 3.1, color=cream, stroke_width=2.5)
        tick_l = Line(LEFT * 5.8 + DOWN * 3.22, LEFT * 5.8 + DOWN * 2.98, color=cream, stroke_width=2.5)
        tick_r = Line(LEFT * 2.4 + DOWN * 3.22, LEFT * 2.4 + DOWN * 2.98, color=cream, stroke_width=2.5)
        title = Text(label_str, font_size=26, color=accent).next_to(bar, UP, buff=0.18).align_to(bar, LEFT)

        axis_v = DashedLine(RIGHT * 5.6 + DOWN * 2.2, RIGHT * 5.6 + UP * 2.0, color=accent, stroke_width=2.0)
        cap_lbl = Text("H = 13.9m  Z-PEEL", font_size=24, color=cream).next_to(axis_v, UP, buff=0.14).align_to(axis_v, RIGHT)

        self.play(Create(bar), Create(tick_l), Create(tick_r), run_time=0.8)
        self.play(FadeIn(title, shift=UP * 0.15), Create(axis_v), FadeIn(cap_lbl), run_time=1.0)
        self.wait(2.2)


class GateArchVector(Scene):
    def construct(self):
        params = _get_params()
        label_str = params.get("label", "CATENARY ARCH LOAD + WGPU SPARKS")

        gold = ManimColor("#F6B73C")
        warm = ManimColor("#FF8A3D")

        # Parabolic arch stress arc floating lightly beside gatehouse frame without occluding torches
        arch = ParametricFunction(
            lambda t: np.array([t, 0.9 - 0.55 * (t ** 2), 0.0]),
            t_range=[-1.4, 1.4],
            color=gold,
            stroke_width=3.0,
        ).shift(DOWN * 0.4)

        caption = Text(label_str, font_size=26, color=warm).move_to(DOWN * 3.25)

        self.play(Create(arch), FadeIn(caption, shift=UP * 0.1), run_time=1.1)
        self.wait(1.9)
