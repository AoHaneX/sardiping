"""The mascot's escape: the fish always ends up home, and the logo with it."""

from __future__ import annotations

import math

from sardiping.core import mascotshow
from sardiping.core.mascotshow import Logo, Show

LOGO = Logo(fish=(110.0, 613.0), left_wave=(35.0, 604.0), right_wave=(197.0, 604.0), cell=2.8)
AREA = (330.0, 130.0, 760.0, 470.0)


def test_the_fish_leaves_visits_four_quarters_of_the_window_and_comes_home():
    show = Show(LOGO, AREA, seed=3)
    assert show.at(0).empty == 0 and show.at(0).pieces == ()  # the first picture is the logo untouched
    assert show.at(mascotshow.HOP).empty == 1
    x0, y0, x1, y1 = AREA
    quarters = set()
    for spot, arrived in zip(show.spots, show.arrive, strict=True):
        assert x0 <= spot[0] <= x1 and y0 <= spot[1] <= y1
        quarters.add((spot[0] > (x0 + x1) / 2, spot[1] > (y0 + y1) / 2))
        fish = [p for p in show.at(arrived + 0.3).pieces if p.kind == "fish"]
        assert len(fish) == 1 and math.dist((fish[0].x, fish[0].y), spot) < 5  # it is there, floating a little
    assert len(quarters) == 4
    end = show.at(show.duration)
    assert end.empty == 0 and end.pieces == ()  # nothing is left behind
    for step in range(int(show.duration * 100) + 1):
        frame = show.at(step / 100)
        assert 0 <= frame.empty <= 1
        assert all(0 < p.opacity <= 1 for p in frame.pieces)
        assert sum(p.kind == "fish" for p in frame.pieces) <= 1  # one fish


def test_the_same_seed_gives_the_same_show_and_another_gives_another():
    assert Show(LOGO, AREA, seed=5).spots == Show(LOGO, AREA, seed=5).spots
    assert len({tuple(Show(LOGO, AREA, seed=s).spots) for s in range(10)}) > 1
