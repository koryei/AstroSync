"""Audio input adapters so macOS AirPods tap, BlackHole, mic, and demo share one API."""

from __future__ import annotations

import math
import shlex
import struct
import subprocess
import threading
from abc import ABC, abstractmethod
from collections import deque

from astrosync.config import AstroSyncConfig


class AudioSource(ABC):
    """Uniform interface returning recent mono float samples in [-1.0, 1.0]."""

    name: str

    @abstractmethod
    def read_samples(self, count: int) -> list[float]:
        """Return up to `count` recent audio samples."""

    def start(self) -> None:
        """Optional hook to begin capturing audio."""

    def close(self) -> None:
        """Optional hook to release audio devices or subprocesses."""


class NullSource(AudioSource):
    """Silent source used when running manual patterns without audio reactivity."""

    name = "none"

    def read_samples(self, count: int) -> list[float]:
        return [0.0] * count


class SynthDemoSource(AudioSource):
    """Synthesizes a 128 BPM NCS-style loop so demos and tests work with zero hardware."""

    name = "demo"

    def __init__(self, sample_rate: int = 44100, bpm: float = 128.0) -> None:
        self.sample_rate = sample_rate
        self.bpm = bpm
        self._sample_index = 0

    def read_samples(self, count: int) -> list[float]:
        sr = self.sample_rate
        beat_period = 60.0 / self.bpm
        samples: list[float] = []
        base_index = self._sample_index
        for i in range(count):
            t = (base_index + i) / sr
            beat_pos = (t % beat_period) / beat_period
            bar_pos = (t % (beat_period * 4.0)) / (beat_period * 4.0)

            # Punchy four-on-the-floor kick drum around 55-120 Hz.
            kick_env = math.exp(-beat_pos * 13.0)
            kick_freq = 52.0 + 75.0 * math.exp(-beat_pos * 22.0)
            kick = math.sin(2.0 * math.pi * kick_freq * beat_pos * beat_period) * kick_env * 0.72

            # Sidechained warm synth lead changing chord notes every beat.
            note_freqs = (220.0, 261.63, 329.63, 392.0) if bar_pos < 0.5 else (196.0, 246.94, 293.66, 392.0)
            note = note_freqs[int((t / (beat_period * 0.5)) % len(note_freqs))]
            sidechain = min(1.0, beat_pos * 3.0)
            lead = (
                (0.6 * math.sin(2.0 * math.pi * note * t) + 0.4 * math.sin(4.0 * math.pi * note * t))
                * sidechain
                * 0.28
            )

            # Off-beat hi-hat shimmer around 4.5-7 kHz (deterministic pseudo-noise).
            hat_phase = ((t + beat_period * 0.5) % beat_period) / beat_period
            hat_env = math.exp(-hat_phase * 38.0)
            shimmer = (
                math.sin(2.0 * math.pi * 5120.0 * t)
                + math.sin(2.0 * math.pi * 6840.0 * t)
                + math.sin(2.0 * math.pi * 8190.0 * t)
            ) / 3.0
            hat = shimmer * hat_env * 0.24

            samples.append(max(-1.0, min(1.0, kick + lead + hat)))
        self._sample_index += count
        return samples


class SoundDeviceSource(AudioSource):
    """Captures audio from BlackHole, Loopback, or a microphone via optional `sounddevice`."""

    name = "sounddevice"

    def __init__(self, sample_rate: int = 44100, fft_size: int = 1024, device: str | None = None) -> None:
        self.sample_rate = sample_rate
        self.device = device
        self._buffer: deque[float] = deque([0.0] * (fft_size * 4), maxlen=fft_size * 4)
        self._lock = threading.Lock()
        self._stream: object | None = None

    def start(self) -> None:
        try:
            import sounddevice as sd  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "sounddevice is not installed. Run: pip install 'astrosync[audio]'"
            ) from exc

        def _callback(indata: object, frames: int, time_info: object, status: object) -> None:
            del frames, time_info, status
            mono = [float(frame[0]) for frame in indata]  # type: ignore[index]
            with self._lock:
                self._buffer.extend(mono)

        stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="float32",
            device=self.device,
            callback=_callback,
        )
        stream.start()
        self._stream = stream

    def read_samples(self, count: int) -> list[float]:
        with self._lock:
            items = list(self._buffer)
        return items[-count:] if len(items) >= count else ([0.0] * (count - len(items)) + items)

    def close(self) -> None:
        if self._stream is not None:
            self._stream.stop()  # type: ignore[attr-defined]
            self._stream.close()  # type: ignore[attr-defined]
            self._stream = None


class SubprocessPcmSource(AudioSource):
    """Reads little-endian mono float32 PCM samples from a macOS system-audio tap helper."""

    name = "tap"

    def __init__(self, command: str, fft_size: int = 1024) -> None:
        self.command = command
        self._buffer: deque[float] = deque([0.0] * (fft_size * 4), maxlen=fft_size * 4)
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[bytes] | None = None
        self._reader: threading.Thread | None = None
        self._stopping = threading.Event()

    def start(self) -> None:
        args = shlex.split(self.command)
        self._proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self._stopping.clear()
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    def _read_loop(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        chunk_bytes = 512 * 4
        while not self._stopping.is_set():
            raw = self._proc.stdout.read(chunk_bytes)
            if not raw:
                break
            usable = len(raw) - (len(raw) % 4)
            if usable <= 0:
                continue
            floats = struct.unpack(f"<{usable // 4}f", raw[:usable])
            with self._lock:
                self._buffer.extend(floats)

    def read_samples(self, count: int) -> list[float]:
        with self._lock:
            items = list(self._buffer)
        return items[-count:] if len(items) >= count else ([0.0] * (count - len(items)) + items)

    def close(self) -> None:
        self._stopping.set()
        if self._proc is not None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._proc.kill()
            self._proc = None


def create_audio_source(config: AstroSyncConfig) -> AudioSource:
    """Factory picking the configured audio source adapter."""
    if config.audio_source == "demo":
        return SynthDemoSource(sample_rate=config.sample_rate)
    if config.audio_source == "sounddevice":
        return SoundDeviceSource(
            sample_rate=config.sample_rate,
            fft_size=config.fft_size,
            device=config.audio_device,
        )
    if config.audio_source == "tap":
        assert config.tap_command is not None
        return SubprocessPcmSource(command=config.tap_command, fft_size=config.fft_size)
    return NullSource()
