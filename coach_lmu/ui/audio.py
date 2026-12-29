"""Audio output: braking beep and (optional) spoken advice. Offline only.

- Beep: a short sine WAV generated once in the local data folder and played
  with ``QSoundEffect`` (low latency, preloaded).
- Voice: ``QTextToSpeech`` with the operating system's engines (on Windows
  ``winrt`` and ``sapi``). Only Italian voices; the most natural one is chosen
  unless the user picked one. Voices whose name says "Online" are never used:
  they would send the advice text over the network. If no engine is available
  the voice is disabled and the reason is reported, the beep keeps working.
"""

from __future__ import annotations

import math
import struct
import wave
from dataclasses import dataclass
from pathlib import Path

ENGINE_ORDER = ("winrt", "sapi")         # winrt: OneCore voices; sapi: desktop + natural (via adapter)
SAMPLE_TEXT = "Curva 3: stacca 5 metri più tardi, tieni 4 chilometri orari in più a centro curva."


@dataclass(frozen=True)
class VoiceOption:
    engine: str
    name: str

    @property
    def key(self) -> str:
        return f"{self.engine}/{self.name}"

    @property
    def label(self) -> str:
        kind = "naturale" if is_natural(self.name) else "standard"
        return f"{self.name} ({kind}, {self.engine})"


def is_natural(name: str) -> bool:
    return "natural" in name.lower()


def is_online(name: str) -> bool:
    return "online" in name.lower()


def rank_voices(options: list[VoiceOption]) -> list[VoiceOption]:
    """Local voices only, most natural first, then by engine preference (pure, no Qt)."""
    local = [o for o in options if not is_online(o.name)]

    def score(o: VoiceOption) -> tuple:
        eng = ENGINE_ORDER.index(o.engine) if o.engine in ENGINE_ORDER else len(ENGINE_ORDER)
        return (0 if is_natural(o.name) else 1, eng, o.name)
    return sorted(local, key=score)


def pick_voice(options: list[VoiceOption], wanted: str) -> VoiceOption | None:
    ranked = rank_voices(options)
    for o in ranked:
        if wanted and o.key == wanted:
            return o
    return ranked[0] if ranked else None


def italian_voices() -> list[VoiceOption]:
    """Italian voices of every real engine, ranked. Needs a Qt application."""
    try:
        from PySide6.QtCore import QLocale
        from PySide6.QtTextToSpeech import QTextToSpeech
    except ImportError:                                  # pragma: no cover
        return []
    out = []
    for engine in QTextToSpeech.availableEngines():
        if engine == "mock":
            continue
        tts = QTextToSpeech(engine)
        if tts.state() == QTextToSpeech.State.Error:
            continue
        out += [VoiceOption(engine, v.name()) for v in tts.availableVoices()
                if v.locale().language() == QLocale.Language.Italian]
    return rank_voices(out)


def write_beep_wav(path: Path, freq_hz: float, duration_s: float, volume: float, rate: int = 44100) -> Path:
    n = int(rate * duration_s)
    fade = max(1, int(rate * 0.005))                     # 5 ms fade: no click
    frames = bytearray()
    for i in range(n):
        env = min(1.0, i / fade, (n - 1 - i) / fade)
        frames += struct.pack("<h", int(32767 * volume * env * math.sin(2 * math.pi * freq_hz * i / rate)))
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return path


class NullAudio:
    """Test double / silent mode: records what would have been played."""

    def __init__(self) -> None:
        self.beeps: list[int] = []
        self.spoken: list[str] = []
        self.voice_available = True
        self.voice_status = "voce finta (test)"

    def beep(self) -> None:
        self.beeps.append(1)

    def say(self, text: str) -> None:
        self.spoken.append(text)


class QtAudio:
    def __init__(self, hud_cfg: dict, wav_dir: Path, voice: bool = True, voice_name: str = "") -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtMultimedia import QSoundEffect
        h = hud_cfg
        name = f"beep-{int(h['beep_frequency_hz'])}-{int(h['beep_duration_s'] * 1000)}.wav"
        wav = wav_dir / name
        if not wav.exists():
            write_beep_wav(wav, h["beep_frequency_hz"], h["beep_duration_s"], 1.0)
        self._beep = QSoundEffect()
        self._beep.setSource(QUrl.fromLocalFile(str(wav)))
        self._beep.setVolume(float(h["beep_volume"]))
        self.tts = None
        self.voice_available = False
        self.voice_status = "voce disattivata"
        self.voice_option: VoiceOption | None = None
        if voice:
            self._init_voice(h, voice_name)

    def _init_voice(self, h: dict, voice_name: str) -> None:
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech
        except ImportError as exc:                       # pragma: no cover - PySide6 without the module
            self.voice_status = f"voce non disponibile ({exc})"
            return
        engines = [e for e in QTextToSpeech.availableEngines() if e != "mock"]
        if not engines:
            self.voice_status = "voce non disponibile: nessun motore di sintesi vocale nel sistema"
            return
        choice = pick_voice(italian_voices(), voice_name)
        if choice is None:
            self.voice_status = "voce non disponibile: nessuna voce italiana installata"
            return
        tts = QTextToSpeech(choice.engine)
        for v in tts.availableVoices():
            if v.name() == choice.name:
                tts.setVoice(v)
                break
        tts.setRate(float(h["voice_rate"]))
        self.tts, self.voice_option = tts, choice
        self.voice_status = choice.label
        self.voice_available = True

    def beep(self) -> None:
        self._beep.play()

    def say(self, text: str) -> None:
        if self.tts is not None:
            self.tts.say(text)                           # replaces anything still being spoken
