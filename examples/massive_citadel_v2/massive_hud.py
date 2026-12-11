"""ManimGX GPU RGBA vector/physics HUD overlay for Massive Cliffside Citadel (10.0s, 240f)."""
from __future__ import annotations

import numpy as np
from manimgx import *


class MassiveCitadelHUD(Scene):
    def construct(self):
        gold = ManimColor("#F6B73C")
        cream = ManimColor("#F8E7B9")
        amber = ManimColor("#FF8A3D")

        # Phase 1 (0.0 - 3.0s): Left canyon margin scale bar + compact title cleanly clear of bright viaduct braziers
        elev_line = DashedLine(LEFT * 6.1 + DOWN * 2.0, LEFT * 6.1 + UP * 2.3, color=gold, stroke_width=2.2)
        top_tick = Line(LEFT * 6.25 + UP * 2.3, LEFT * 5.95 + UP * 2.3, color=gold, stroke_width=2.5)
        bot_tick = Line(LEFT * 6.25 + DOWN * 2.0, LEFT * 5.95 + DOWN * 2.0, color=gold, stroke_width=2.5)
        elev_lbl = Text("H = 52.8m CROWN", font_size=21, color=cream).next_to(top_tick, RIGHT, buff=0.16)

        title = Text("OBSIDIAN SANCTUM  -  56m VIADUCT", font_size=22, color=gold).move_to(LEFT * 4.35 + DOWN * 2.75)
        sub_rule = Line(LEFT * 6.1 + DOWN * 3.05, LEFT * 2.6 + DOWN * 3.05, color=cream, stroke_width=2.0)

        self.play(Create(elev_line), Create(top_tick), Create(bot_tick), Create(sub_rule), run_time=0.8)
        self.play(FadeIn(elev_lbl, shift=RIGHT * 0.12), FadeIn(title, shift=UP * 0.12), run_time=0.8)
        self.wait(1.4)

        # Phase 2 (3.0 - 6.0s): Buttress Stress Distribution tucked cleanly into left negative space
        self.play(FadeOut(elev_line), FadeOut(top_tick), FadeOut(bot_tick), FadeOut(elev_lbl), FadeOut(title), FadeOut(sub_rule), run_time=0.4)

        axes_x = Line(LEFT * 6.1 + DOWN * 2.65, LEFT * 3.1 + DOWN * 2.65, color=cream, stroke_width=2.0)
        axes_y = Line(LEFT * 6.1 + DOWN * 2.65, LEFT * 6.1 + DOWN * 0.85, color=cream, stroke_width=2.0)
        stress_curve = ParametricFunction(
            lambda t: np.array([-6.0 + t * 2.8, -2.6 + 1.65 * np.exp(-1.4 * t), 0.0]),
            t_range=[0.0, 1.0],
            color=amber,
            stroke_width=3.0,
        )
        eq_lbl = Text("BUTTRESS LOAD  s(z) = W / A(z)", font_size=20, color=gold).next_to(axes_x, DOWN, buff=0.20).align_to(axes_x, LEFT)

        self.play(Create(axes_x), Create(axes_y), run_time=0.5)
        self.play(Create(stress_curve), FadeIn(eq_lbl), run_time=0.9)
        self.wait(1.2)

        # Phase 3 (6.0 - 9.0s): Fade force chart -> reveal Astrolabe Orbital Angular Velocity Footer
        self.play(FadeOut(axes_x), FadeOut(axes_y), FadeOut(stress_curve), FadeOut(eq_lbl), run_time=0.4)

        orbit_ring = Circle(radius=0.52, color=gold, stroke_width=2.5).to_edge(RIGHT, buff=1.1).to_edge(DOWN, buff=0.65)
        vec_arrow = Arrow(orbit_ring.get_center(), orbit_ring.get_center() + RIGHT * 0.52 + UP * 0.36, color=amber, buff=0, stroke_width=2.6)
        omega_lbl = Text("ASTROLABE  w = 0.45 rad/s  |  RUST3D + GLSL AGX", font_size=24, color=cream).next_to(orbit_ring, LEFT, buff=0.35)

        self.play(Create(orbit_ring), Create(vec_arrow), FadeIn(omega_lbl, shift=LEFT * 0.15), run_time=0.8)
        self.play(Rotate(orbit_ring, angle=1.4), Rotate(vec_arrow, angle=1.4, about_point=orbit_ring.get_center()), run_time=1.8)
