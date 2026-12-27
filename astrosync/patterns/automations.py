"""Timed scene playlists so lights evolve automatically over a listening session."""

from __future__ import annotations

from dataclasses import dataclass

from astrosync.patterns.engine import AVAILABLE_MODES, EngineSettings, hex_to_rgb


@dataclass(frozen=True, slots=True)
class AutomationStep:
    """One timed scene in an automation playlist."""

    label: str
    mode: str
    duration_s: float
    color_a: str | None = None
    color_b: str | None = None
    speed: float = 1.0
    audio_reactivity: float = 0.90

    def __post_init__(self) -> None:
        if not self.label.strip():
            raise ValueError("AutomationStep label cannot be empty")
        if self.mode not in AVAILABLE_MODES:
            raise ValueError(f"Invalid automation mode {self.mode!r}")
        if self.duration_s <= 0:
            raise ValueError(f"duration_s must be > 0, got {self.duration_s}")
        if self.color_a is not None:
            hex_to_rgb(self.color_a)
        if self.color_b is not None:
            hex_to_rgb(self.color_b)

    def as_dict(self) -> dict[str, object]:
        return {
            "label": self.label,
            "mode": self.mode,
            "durationS": self.duration_s,
            "colorA": self.color_a,
            "colorB": self.color_b,
            "speed": self.speed,
            "audioReactivity": self.audio_reactivity,
        }


class AutomationPlaylist:
    """Loops through a sequence of scenes based on elapsed seconds."""

    def __init__(self, steps: list[AutomationStep]) -> None:
        if not steps:
            raise ValueError("AutomationPlaylist requires at least one step")
        self.steps = list(steps)
        self.total_duration_s = sum(step.duration_s for step in self.steps)

    def current_step(self, elapsed_s: float) -> tuple[int, AutomationStep]:
        cursor = elapsed_s % self.total_duration_s
        accum = 0.0
        for idx, step in enumerate(self.steps):
            accum += step.duration_s
            if cursor < accum:
                return idx, step
        return len(self.steps) - 1, self.steps[-1]

    def apply(self, elapsed_s: float, settings: EngineSettings) -> tuple[int, AutomationStep]:
        """Update `settings` in place with the active step while keeping laser safety intact."""
        idx, step = self.current_step(elapsed_s)
        settings.mode = step.mode
        settings.speed = step.speed
        settings.audio_reactivity = step.audio_reactivity
        if step.color_a is not None:
            settings.projector_a.color = hex_to_rgb(step.color_a)
        if step.color_b is not None:
            settings.projector_b.color = hex_to_rgb(step.color_b)
        return idx, step

    def as_list(self) -> list[dict[str, object]]:
        return [step.as_dict() for step in self.steps]


def default_showcase_playlist() -> AutomationPlaylist:
    """Curated 4-scene loop showing off calm drift, split bass, and NCS drops."""
    return AutomationPlaylist(
        [
            AutomationStep(
                label="Deep aurora",
                mode="aurora",
                duration_s=18.0,
                speed=0.9,
                audio_reactivity=0.75,
            ),
            AutomationStep(
                label="NCS drop (overdrive)",
                mode="ncs_drop",
                duration_s=24.0,
                speed=1.2,
                audio_reactivity=1.0,
            ),
            AutomationStep(
                label="Bass vs melody split",
                mode="split",
                duration_s=20.0,
                color_a="#2A7BFF",
                color_b="#FF3FA4",
                speed=1.0,
                audio_reactivity=0.95,
            ),
            AutomationStep(
                label="Midnight breathe",
                mode="breathe",
                duration_s=16.0,
                color_a="#4D5EFF",
                color_b="#1EE6B4",
                speed=0.75,
                audio_reactivity=0.65,
            ),
        ]
    )
