"""Pattern strategies generating smooth 0-255 RGB, motor, and laser states.

Each pattern takes the current timestamp, audio metrics, and user settings,
then returns a SyncFrame covering both Projector A (e.g., West & Arrow astronaut)
and Projector B (secondary galaxy/mood projector).
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from astrosync.audio.analyzer import AudioMetrics
from astrosync.protocol import ProjectorState, SyncFrame, clamp_byte

AVAILABLE_MODES = ("ncs", "ncs_drop", "aurora", "breathe", "solid", "strobe", "split")


def hsv_to_rgb(hue: float, sat: float, val: float) -> tuple[int, int, int]:
    """Convert normalized HSV (hue wraps 0-1, sat/val in 0-1) into 0-255 RGB."""
    h = (hue % 1.0) * 6.0
    s = max(0.0, min(1.0, sat))
    v = max(0.0, min(1.0, val))

    sector = int(h) % 6
    frac = h - math.floor(h)
    p = v * (1.0 - s)
    q = v * (1.0 - s * frac)
    t = v * (1.0 - s * (1.0 - frac))

    if sector == 0:
        r, g, b = v, t, p
    elif sector == 1:
        r, g, b = q, v, p
    elif sector == 2:
        r, g, b = p, v, t
    elif sector == 3:
        r, g, b = p, q, v
    elif sector == 4:
        r, g, b = t, p, v
    else:
        r, g, b = v, p, q

    return (clamp_byte(r * 255.0), clamp_byte(g * 255.0), clamp_byte(b * 255.0))


def hex_to_rgb(color_hex: str) -> tuple[int, int, int]:
    """Parse a '#RRGGBB' color string into an RGB tuple."""
    cleaned = color_hex.strip().lstrip("#")
    if len(cleaned) != 6:
        raise ValueError(f"Expected 6-digit hex color like #4488FF, got {color_hex!r}")
    try:
        return (
            int(cleaned[0:2], 16),
            int(cleaned[2:4], 16),
            int(cleaned[4:6], 16),
        )
    except ValueError as exc:
        raise ValueError(f"Invalid hex color {color_hex!r}") from exc


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


@dataclass(slots=True)
class ProjectorOverride:
    """User-editable controls for a single projector."""

    color: tuple[int, int, int] = (72, 130, 255)
    brightness: float = 1.0
    motor_speed: float = 0.45
    laser_enabled: bool = True

    def as_dict(self) -> dict[str, object]:
        return {
            "color": rgb_to_hex(self.color),
            "r": self.color[0],
            "g": self.color[1],
            "b": self.color[2],
            "brightness": round(self.brightness, 3),
            "motorSpeed": round(self.motor_speed, 3),
            "laserEnabled": self.laser_enabled,
        }


@dataclass(slots=True)
class EngineSettings:
    """Live runtime settings controlled from the UI, CLI, or automations."""

    mode: str = "ncs"
    audio_reactivity: float = 0.90
    speed: float = 1.0
    laser_master_enabled: bool = False
    automation_enabled: bool = False
    projector_a: ProjectorOverride = field(
        default_factory=lambda: ProjectorOverride(
            color=(60, 140, 255), brightness=1.0, motor_speed=0.45, laser_enabled=True
        )
    )
    projector_b: ProjectorOverride = field(
        default_factory=lambda: ProjectorOverride(
            color=(255, 68, 178), brightness=0.95, motor_speed=0.35, laser_enabled=True
        )
    )

    def as_dict(self) -> dict[str, object]:
        return {
            "mode": self.mode,
            "audioReactivity": round(self.audio_reactivity, 3),
            "speed": round(self.speed, 3),
            "laserMasterEnabled": self.laser_master_enabled,
            "automationEnabled": self.automation_enabled,
            "projectorA": self.projector_a.as_dict(),
            "projectorB": self.projector_b.as_dict(),
        }


def _scale_rgb(
    rgb: tuple[int, int, int], factor: float, brightness: float
) -> tuple[int, int, int]:
    level = max(0.0, min(1.0, factor)) * max(0.0, min(1.0, brightness))
    return (clamp_byte(rgb[0] * level), clamp_byte(rgb[1] * level), clamp_byte(rgb[2] * level))


def _laser_level(override: ProjectorOverride, desired: float) -> int:
    if not override.laser_enabled:
        return 0
    return clamp_byte(max(0.0, min(1.0, desired)) * 255.0)


def _motor_level(override: ProjectorOverride, boost: float = 0.0) -> int:
    return clamp_byte(max(0.0, min(1.0, override.motor_speed + boost)) * 255.0)


class PatternStrategy(ABC):
    """Strategy interface implemented by each lighting mode."""

    name: str

    @abstractmethod
    def render(
        self, t_s: float, audio: AudioMetrics, settings: EngineSettings
    ) -> tuple[ProjectorState, ProjectorState]:
        """Compute outputs for (Projector A, Projector B)."""


class SolidPattern(PatternStrategy):
    """Clean manual RGB control for both projectors."""

    name = "solid"

    def render(
        self, t_s: float, audio: AudioMetrics, settings: EngineSettings
    ) -> tuple[ProjectorState, ProjectorState]:
        del t_s, audio
        pa = settings.projector_a
        pb = settings.projector_b
        rgb_a = _scale_rgb(pa.color, 1.0, pa.brightness)
        rgb_b = _scale_rgb(pb.color, 1.0, pb.brightness)
        return (
            ProjectorState(*rgb_a, _motor_level(pa), _laser_level(pa, 0.85)),
            ProjectorState(*rgb_b, _motor_level(pb), _laser_level(pb, 0.85)),
        )


class BreathePattern(PatternStrategy):
    """Slow cosine glow that subtly swells on bass hits."""

    name = "breathe"

    def render(
        self, t_s: float, audio: AudioMetrics, settings: EngineSettings
    ) -> tuple[ProjectorState, ProjectorState]:
        pa, pb = settings.projector_a, settings.projector_b
        react = settings.audio_reactivity
        phase = t_s * settings.speed * 0.85
        wave_a = 0.25 + 0.75 * (0.5 + 0.5 * math.sin(phase))
        wave_b = 0.25 + 0.75 * (0.5 + 0.5 * math.sin(phase + math.pi * 0.65))
        lift = audio.bass * 0.45 * react
        rgb_a = _scale_rgb(pa.color, min(1.0, wave_a + lift), pa.brightness)
        rgb_b = _scale_rgb(pb.color, min(1.0, wave_b + lift * 0.85), pb.brightness)
        return (
            ProjectorState(*rgb_a, _motor_level(pa, audio.high * 0.18 * react), _laser_level(pa, 0.45 + 0.5 * wave_a)),
            ProjectorState(*rgb_b, _motor_level(pb, audio.high * 0.15 * react), _laser_level(pb, 0.45 + 0.5 * wave_b)),
        )


class AuroraPattern(PatternStrategy):
    """Complementary deep cyan/violet/blue sky drifts like northern lights."""

    name = "aurora"

    def render(
        self, t_s: float, audio: AudioMetrics, settings: EngineSettings
    ) -> tuple[ProjectorState, ProjectorState]:
        pa, pb = settings.projector_a, settings.projector_b
        react = settings.audio_reactivity
        drift = t_s * 0.045 * settings.speed
        hue_a = (0.48 + 0.16 * math.sin(drift * 2.0 * math.pi) + audio.mid * 0.05 * react) % 1.0
        hue_b = (0.74 + 0.14 * math.cos(drift * 1.6 * math.pi) + audio.bass * 0.04 * react) % 1.0
        pulse_a = 0.58 + 0.42 * (audio.bass * react + (1.0 - react) * 0.45)
        pulse_b = 0.52 + 0.48 * (audio.mid * react + (1.0 - react) * 0.45)
        rgb_a = _scale_rgb(hsv_to_rgb(hue_a, 0.90, 1.0), pulse_a, pa.brightness)
        rgb_b = _scale_rgb(hsv_to_rgb(hue_b, 0.92, 1.0), pulse_b, pb.brightness)
        return (
            ProjectorState(*rgb_a, _motor_level(pa, audio.high * 0.25 * react), _laser_level(pa, 0.70 + 0.30 * audio.high)),
            ProjectorState(*rgb_b, _motor_level(pb, audio.high * 0.20 * react), _laser_level(pb, 0.65 + 0.35 * audio.mid)),
        )


class CyberStrobePattern(PatternStrategy):
    """High-energy magenta/cyan pulse locked tightly to beat triggers."""

    name = "strobe"

    def render(
        self, t_s: float, audio: AudioMetrics, settings: EngineSettings
    ) -> tuple[ProjectorState, ProjectorState]:
        pa, pb = settings.projector_a, settings.projector_b
        react = settings.audio_reactivity
        # Fall back to a steady rhythmic clock when no audio is playing.
        auto_tick = 1.0 if ((t_s * settings.speed * 2.13) % 1.0) < 0.18 else 0.18
        hit = max(audio.beat * react, (1.0 - react) * auto_tick)
        hue_shift = (t_s * 0.09 * settings.speed) % 1.0
        rgb_a = _scale_rgb(hsv_to_rgb(0.53 + hue_shift * 0.12, 0.95, 1.0), 0.12 + 0.88 * hit, pa.brightness)
        rgb_b = _scale_rgb(hsv_to_rgb(0.86 - hue_shift * 0.10, 0.96, 1.0), 0.12 + 0.88 * max(hit * 0.85, audio.high * react), pb.brightness)
        return (
            ProjectorState(*rgb_a, _motor_level(pa, hit * 0.45), _laser_level(pa, 0.25 + 0.75 * hit)),
            ProjectorState(*rgb_b, _motor_level(pb, audio.mid * 0.40), _laser_level(pb, 0.25 + 0.75 * audio.beat)),
        )


class NcsReactivePattern(PatternStrategy):
    """NCS-inspired mapping: kicks punch brightness, mids shift hue, highs spin nebula."""

    name = "ncs"

    def render(
        self, t_s: float, audio: AudioMetrics, settings: EngineSettings
    ) -> tuple[ProjectorState, ProjectorState]:
        pa, pb = settings.projector_a, settings.projector_b
        react = settings.audio_reactivity

        idle_wave = 0.45 + 0.25 * math.sin(t_s * 1.4 * settings.speed)
        punch = audio.bass * 0.72 + audio.beat * 0.42
        level_a = idle_wave * (1.0 - react) + min(1.0, 0.16 + punch) * react
        level_b = idle_wave * (1.0 - react) + min(1.0, 0.18 + audio.mid * 0.78 + audio.high * 0.30) * react

        # Slow hue drift plus musical hue jump when mids or beats surge.
        base_hue = (t_s * 0.055 * settings.speed + audio.mid * 0.20 * react + audio.beat * 0.06 * react) % 1.0
        comp_hue = (base_hue + 0.38) % 1.0

        sat_a = min(1.0, 0.82 + 0.18 * audio.energy)
        sat_b = min(1.0, 0.84 + 0.16 * audio.high)
        rgb_a = _scale_rgb(hsv_to_rgb(base_hue, sat_a, 1.0), level_a, pa.brightness)
        rgb_b = _scale_rgb(hsv_to_rgb(comp_hue, sat_b, 1.0), level_b, pb.brightness)

        motor_boost = (audio.high * 0.38 + audio.beat * 0.22) * react
        laser_a = 0.30 + 0.70 * min(1.0, audio.beat * 0.9 + audio.high * 0.5)
        laser_b = 0.25 + 0.75 * min(1.0, audio.mid * 0.7 + audio.high * 0.6)
        return (
            ProjectorState(*rgb_a, _motor_level(pa, motor_boost), _laser_level(pa, laser_a)),
            ProjectorState(*rgb_b, _motor_level(pb, motor_boost * 0.75), _laser_level(pb, laser_b)),
        )


class NcsOverdrivePattern(PatternStrategy):
    """Aggressive drop mode: near-dark dips, 100% kick slams, hard palette snaps, star bursts.

    Tracks beat rising edges so the room snaps to a new high-contrast color pair
    once per kick instead of flickering erratically during the beat decay tail.
    """

    name = "ncs_drop"
    _PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int]], ...] = (
        ((0, 145, 255), (255, 25, 165)),    # Electric blue / hot magenta
        ((155, 35, 255), (255, 195, 15)),   # Ultraviolet / NCS gold
        ((0, 255, 215), (255, 35, 65)),     # Cyber cyan / crimson
        ((255, 95, 0), (40, 80, 255)),      # Festival amber / cobalt
        ((0, 235, 130), (205, 0, 255)),     # Laser emerald / acid violet
        ((255, 255, 255), (0, 165, 255)),   # Ice flash / deep cyan
    )

    def __init__(self) -> None:
        self._palette_index = 0
        self._was_high_beat = False

    def render(
        self, t_s: float, audio: AudioMetrics, settings: EngineSettings
    ) -> tuple[ProjectorState, ProjectorState]:
        del t_s
        pa, pb = settings.projector_a, settings.projector_b
        react = settings.audio_reactivity

        # Rising-edge detection flips the palette exactly once per distinct kick hit.
        beat_is_high = audio.beat >= 0.72
        if beat_is_high and not self._was_high_beat:
            self._palette_index = (self._palette_index + 1) % len(self._PALETTES)
        self._was_high_beat = beat_is_high

        base_a, base_b = self._PALETTES[self._palette_index]

        # Near-black pre-drop floor (0.04) lets the silence breathe before slamming to 1.0.
        kick = max(audio.beat, audio.bass * 0.85)
        dynamic_a = 0.04 + (min(1.0, math.pow(kick, 1.35) * 1.18)) * 0.96
        dynamic_b = 0.04 + (min(1.0, math.pow(max(audio.beat * 0.92, audio.mid * 0.82 + audio.high * 0.45), 1.3) * 1.15)) * 0.96

        level_a = 0.50 * (1.0 - react) + dynamic_a * react
        level_b = 0.50 * (1.0 - react) + dynamic_b * react

        # Brief white-hot punch on peak kicks mimics hard NCS drop flashes.
        flash = max(0.0, (audio.beat - 0.82) / 0.18) * 0.42 * react
        rgb_a = _scale_rgb(
            (
                int(base_a[0] + (255 - base_a[0]) * flash),
                int(base_a[1] + (255 - base_a[1]) * flash),
                int(base_a[2] + (255 - base_a[2]) * flash),
            ),
            level_a,
            pa.brightness,
        )
        rgb_b = _scale_rgb(
            (
                int(base_b[0] + (255 - base_b[0]) * flash * 0.85),
                int(base_b[1] + (255 - base_b[1]) * flash * 0.85),
                int(base_b[2] + (255 - base_b[2]) * flash * 0.85),
            ),
            level_b,
            pb.brightness,
        )

        # Star laser stays dim during quiet gaps and bursts to 100% right on drops.
        burst = 1.0 if audio.beat >= 0.60 else (0.06 + audio.high * 0.45)
        motor_a = clamp_byte((0.18 + kick * 0.82 * react) * 255.0)
        motor_b = clamp_byte((0.16 + max(audio.mid, audio.high) * 0.84 * react) * 255.0)
        return (
            ProjectorState(*rgb_a, motor_a, _laser_level(pa, burst)),
            ProjectorState(*rgb_b, motor_b, _laser_level(pb, burst)),
        )


class DualSplitPattern(PatternStrategy):
    """Splits frequency bands across rooms: Projector A = bass kicks, B = melody/hats."""

    name = "split"

    def render(
        self, t_s: float, audio: AudioMetrics, settings: EngineSettings
    ) -> tuple[ProjectorState, ProjectorState]:
        del t_s
        pa, pb = settings.projector_a, settings.projector_b
        react = settings.audio_reactivity
        kick_lvl = 0.20 + min(1.0, audio.bass * 0.85 + audio.beat * 0.45) * 0.80 * react + 0.50 * (1.0 - react)
        melody_lvl = 0.18 + min(1.0, audio.mid * 0.75 + audio.high * 0.55) * 0.82 * react + 0.45 * (1.0 - react)
        rgb_a = _scale_rgb(pa.color, min(1.0, kick_lvl), pa.brightness)
        rgb_b = _scale_rgb(pb.color, min(1.0, melody_lvl), pb.brightness)
        return (
            ProjectorState(*rgb_a, _motor_level(pa, audio.bass * 0.30 * react), _laser_level(pa, 0.20 + 0.80 * audio.beat)),
            ProjectorState(*rgb_b, _motor_level(pb, audio.high * 0.45 * react), _laser_level(pb, 0.25 + 0.75 * audio.high)),
        )


class PatternEngine:
    """Owns the active mode strategies and enforces laser master safety on every frame."""

    def __init__(self, initial_mode: str = "ncs") -> None:
        strategies: list[PatternStrategy] = [
            NcsReactivePattern(),
            NcsOverdrivePattern(),
            AuroraPattern(),
            BreathePattern(),
            SolidPattern(),
            CyberStrobePattern(),
            DualSplitPattern(),
        ]
        self._strategies = {strategy.name: strategy for strategy in strategies}
        if initial_mode not in self._strategies:
            raise ValueError(
                f"Unknown mode {initial_mode!r}. Expected one of {tuple(self._strategies)}"
            )
        self._sequence = 0

    def mode_names(self) -> tuple[str, ...]:
        return tuple(self._strategies.keys())

    def render_frame(
        self, t_s: float, audio: AudioMetrics, settings: EngineSettings
    ) -> SyncFrame:
        strategy = self._strategies.get(settings.mode)
        if strategy is None:
            raise ValueError(f"Unknown mode {settings.mode!r}")

        proj_a, proj_b = strategy.render(t_s, audio, settings)
        frame = SyncFrame(sequence=self._sequence, projectors=(proj_a, proj_b))
        self._sequence = (self._sequence + 1) & 0xFF
        return frame.enforce_laser_safety(settings.laser_master_enabled)
