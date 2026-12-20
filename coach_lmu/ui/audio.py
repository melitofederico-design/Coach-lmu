"""Audio output: braking beep and (optional) spoken advice. Offline only.

- Beep: a short sine WAV generated once in the local data folder and played
  with ``QSoundEffect`` (low latency, preloaded).
- Voice: ``QTextToSpeech`` with the operating system's engine (on Windows the
  built-in voices); Italian voice if installed. If no engine is available the
  voice is disabled and the reason is reported, the beep keeps working.
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path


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
    def __init__(self, hud_cfg: dict, wav_dir: Path, voice: bool = True) -> None:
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
        if voice:
            self._init_voice(h)

    def _init_voice(self, h: dict) -> None:
        try:
            from PySide6.QtCore import QLocale
            from PySide6.QtTextToSpeech import QTextToSpeech
        except ImportError as exc:                       # pragma: no cover - PySide6 without the module
            self.voice_status = f"voce non disponibile ({exc})"
            return
        engines = [e for e in QTextToSpeech.availableEngines() if e != "mock"]
        if not engines:
            self.voice_status = "voce non disponibile: nessun motore di sintesi vocale nel sistema"
            return
        tts = QTextToSpeech(engines[0])
        if tts.state() == QTextToSpeech.State.Error:
            self.voice_status = f"voce non disponibile: errore del motore {engines[0]}"
            return
        italian = [loc for loc in tts.availableLocales() if loc.language() == QLocale.Language.Italian]
        if italian:
            tts.setLocale(italian[0])
            self.voice_status = f"voce italiana ({engines[0]})"
        else:
            self.voice_status = f"voce attiva ({engines[0]}), ma nessuna voce italiana installata"
        tts.setRate(float(h["voice_rate"]))
        self.tts = tts
        self.voice_available = True

    def beep(self) -> None:
        self._beep.play()

    def say(self, text: str) -> None:
        if self.tts is not None:
            self.tts.say(text)                           # replaces anything still being spoken
