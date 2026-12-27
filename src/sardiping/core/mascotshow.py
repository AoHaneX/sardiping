"""The mascot's escape, as pure geometry: where every piece of the show is at a given moment.

The fish leaves the gauge (the logo turns into the empty gauge), flies to a spot of the window, shows up and vanishes at
three more, then flies back; the logo comes back as it was. Waves go out to the left and to the right of the gauge and
of the fish each time it lands. Nothing here knows Qt or a clock: ``Show.at(seconds)`` is all the interface needs.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

STOPS = 4
HOP = 0.25  # the fish leaves the gauge: the logo fades into the empty gauge
FLIGHT = 0.6  # from the logo to the first spot, from the last spot back to the logo
STAY = 0.75  # one spot, from appearing to vanishing
GAP = 0.12  # nobody on screen between two spots
POP = 0.18  # appearing, vanishing
REFORM = 0.3  # the fish is home and the logo comes back as it was
WAVE_LIFE = 0.9
WAVE_TRAVEL = 36.0  # pixels the waves drift outwards
GROW = 1.5  # the fish is bigger away from its gauge
CELLS_FISH = (38, 32)  # the art is drawn on a grid: sizes are counted in its cells
CELLS_WAVE = (5, 18)
WAVE_SIDE = 0.62  # a wave sits this many fish widths from the fish, left and right


@dataclass(frozen=True)
class Logo:
    """The logo as the window shows it, in window pixels."""

    fish: tuple[float, float]  # centre of its fish
    left_wave: tuple[float, float]  # centre of its left wave
    right_wave: tuple[float, float]
    cell: float  # one cell of the art, at the logo's size


@dataclass(frozen=True)
class Piece:
    kind: str  # "fish" or "wave"
    x: float  # centre
    y: float
    scale: float = 1.0  # 1 = the size in the logo
    opacity: float = 1.0
    flip: bool = False  # the fish looks to the right; the wave is the left one


@dataclass(frozen=True)
class Frame:
    empty: float  # 0 = the logo as it is, 1 = the empty gauge
    pieces: tuple[Piece, ...]


def smooth(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def spots(area: tuple[float, float, float, float], rng: random.Random) -> list[tuple[float, float]]:
    """Four centres, one in each quarter of ``area`` (left, top, right, bottom), in a random order."""
    x0, y0, x1, y1 = area
    w, h = (x1 - x0) / 2, (y1 - y0) / 2
    cells = [(0, 0), (1, 0), (0, 1), (1, 1)]
    rng.shuffle(cells)
    return [(x0 + (c + 0.15 + 0.7 * rng.random()) * w, y0 + (r + 0.15 + 0.7 * rng.random()) * h) for c, r in cells]


class Show:
    def __init__(self, logo: Logo, area: tuple[float, float, float, float], seed: int | None = None) -> None:
        rng = random.Random(seed)  # where a drawing appears on screen: nothing to protect  # nosec B311
        self.logo = logo
        self.spots = spots(area, rng)
        self.flips = [rng.random() < 0.5 for _ in self.spots]
        self.flips[0] = True  # it arrives flying away from the sidebar, head first
        self.arrive: list[float] = []  # when the fish is at each spot
        t = HOP + FLIGHT
        for _ in self.spots:
            self.arrive.append(t)
            t += STAY + GAP
        self.leave = t - GAP  # the last spot: the fish takes off again
        self.landed = self.leave + FLIGHT
        self.duration = self.landed + REFORM

    def at(self, t: float) -> Frame:
        if t >= self.duration:
            return Frame(0.0, ())
        pieces = [*self._waves(t), self._fish(t)]  # the fish is in front
        return Frame(self._empty(t), tuple(p for p in pieces if p is not None and p.opacity > 0))

    def _empty(self, t: float) -> float:
        if t < HOP:
            return t / HOP
        return 1.0 if t < self.landed else max(0.0, 1 - (t - self.landed) / REFORM)

    def _fish(self, t: float) -> Piece | None:
        logo, last = self.logo, len(self.spots) - 1
        if t < HOP:  # leaping out of the gauge
            u = t / HOP
            jump = math.sin(math.pi * u)
            return Piece("fish", logo.fish[0], logo.fish[1] - 5 * jump, 1 + 0.1 * jump, min(1.0, u / 0.8))
        if t < self.arrive[0]:
            return self._flight(logo.fish, self.spots[0], (t - HOP) / FLIGHT, self.flips[0], out=True)
        if t >= self.leave:
            if t >= self.landed:  # home: the logo's own fish takes over
                return Piece("fish", *logo.fish, 1.0, 1 - (t - self.landed) / REFORM)
            return self._flight(self.spots[last], logo.fish, (t - self.leave) / FLIGHT, False, out=False)
        for i, start in enumerate(self.arrive):
            if start <= t < start + STAY + GAP:
                age = t - start
                if age >= STAY:
                    return None
                x, y = self.spots[i]
                y += 3 * math.sin(age * 7)  # it floats
                size, alpha = GROW, 1.0
                if age < POP and i > 0:  # the first one arrived flying
                    u = smooth(age / POP)
                    size, alpha = GROW * (0.5 + 0.5 * u + 0.12 * math.sin(math.pi * u)), u
                if age > STAY - POP and i < last:  # the last one takes off
                    u = smooth((age - (STAY - POP)) / POP)
                    size, alpha = GROW * (1 - 0.4 * u), 1 - u
                return Piece("fish", x, y, size, alpha, self.flips[i])
        return None

    def _flight(self, a: tuple[float, float], b: tuple[float, float], u: float, flip: bool, out: bool) -> Piece:
        e = smooth(u)
        arc = 0.25 * math.dist(a, b)  # it rises on the way, like a leap
        cx, cy = (a[0] + b[0]) / 2, min(a[1], b[1]) - arc
        x = (1 - e) ** 2 * a[0] + 2 * (1 - e) * e * cx + e**2 * b[0]
        y = (1 - e) ** 2 * a[1] + 2 * (1 - e) * e * cy + e**2 * b[1]
        return Piece("fish", x, y, 1 + (GROW - 1) * (e if out else 1 - e), 1.0, flip)

    def _waves(self, t: float) -> list[Piece]:
        logo = self.logo
        fish_width = CELLS_FISH[0] * logo.cell * GROW
        out = self._pulse(t, 0.0, logo.left_wave, logo.right_wave, 1.0, HOP)  # the gauge's own waves, crossfaded
        for i, start in enumerate(self.arrive):
            x, y = self.spots[i]
            reach = WAVE_SIDE * fish_width
            for k in range(2):  # two pulses by spot, like a sonar
                out += self._pulse(t, start + 0.05 + 0.3 * k, (x - reach, y), (x + reach, y), GROW, 0.1)
        return out

    @staticmethod
    def _pulse(
        t: float, start: float, left: tuple[float, float], right: tuple[float, float], scale: float, ramp: float
    ) -> list[Piece]:
        age = t - start
        if not 0 <= age < WAVE_LIFE:
            return []
        drift = WAVE_TRAVEL * (1 - (1 - age / WAVE_LIFE) ** 2)
        alpha = min(1.0, age / ramp) * (1 - age / WAVE_LIFE)
        return [
            Piece("wave", left[0] - drift, left[1], scale, alpha, flip=True),
            Piece("wave", right[0] + drift, right[1], scale, alpha),
        ]
