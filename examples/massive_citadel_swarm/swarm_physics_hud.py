"""ManimGX GPU RGBA physics breakdown overlay for Sprite-Stacking + Rain World Swarm (9.0s, 216f)."""
from __future__ import annotations

import numpy as np
from manimgx import *


class SwarmPhysicsHUD(Scene):
    def construct(self):
        gold = ManimColor("#F6B73C")
        cream = ManimColor("#F8E7B9")
        ember = ManimColor("#FF7A38")

        # Beat 1 (0.0 - 3.0s): Sprite-Stacking Z-Slice Schematic on left margin
        stack_rects = VGroup(*[
            Rectangle(width=1.4, height=0.14, color=gold, stroke_width=1.6).move_to(LEFT * 5.2 + DOWN * (2.6 - i * 0.20))
            for i in range(6)
        ])
        s_title = Text("SPRITE STACKING  (24 Z-SLICES, 1 DRAW CALL)", font_size=20, color=cream).move_to(LEFT * 3.8 + DOWN * 3.1)

        self.play(LaggedStart(*[FadeIn(r, shift=UP * 0.1) for r in stack_rects], lag_ratio=0.12), FadeIn(s_title), run_time=1.4)
        self.wait(1.6)

        # Beat 2 (3.0 - 6.0s): Rain World 2-Circle Distance Constraint + Anchor Gravity Formula
        self.play(FadeOut(stack_rects), FadeOut(s_title), run_time=0.4)

        c1 = Circle(radius=0.28, color=ember, stroke_width=2.6).move_to(LEFT * 5.6 + DOWN * 1.4)
        c2 = Circle(radius=0.22, color=ember, stroke_width=2.6).move_to(LEFT * 4.5 + DOWN * 1.9)
        link = Line(c1.get_center(), c2.get_center(), color=cream, stroke_width=2.4)
        tent1 = Line(c1.get_center(), LEFT * 6.2 + DOWN * 0.7, color=gold, stroke_width=2.0)
        tent2 = Line(c2.get_center(), LEFT * 3.9 + DOWN * 2.4, color=gold, stroke_width=2.0)
        eq_g = Text("VERLET 2-CIRCLE + GRIP GRAVITY:  g_eff = g * (1 - k / N)", font_size=18, color=gold).move_to(LEFT * 2.55 + DOWN * 2.95)

        self.play(Create(c1), Create(c2), Create(link), Create(tent1), Create(tent2), FadeIn(eq_g), run_time=1.3)
        self.wait(1.3)

        # Beat 3 (6.0 - 9.0s): Morph to Instanced Crowd Count Footer cleanly
        self.play(FadeOut(c1), FadeOut(c2), FadeOut(link), FadeOut(tent1), FadeOut(tent2), FadeOut(eq_g), run_time=0.4)

        badge = Text("1,500 PROCEDURAL CRAWLERS  +  14 VERLET CLIMBERS  |  INSTANCED GLSL", font_size=21, color=gold).to_edge(DOWN, buff=0.62)
        rule = Line(LEFT * 4.8 + DOWN * 3.18, RIGHT * 4.8 + DOWN * 3.18, color=cream, stroke_width=2.0)
        self.play(Create(rule), FadeIn(badge, shift=UP * 0.1), run_time=1.1)
        self.wait(1.5)
