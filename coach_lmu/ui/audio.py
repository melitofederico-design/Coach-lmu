"""Audio output: braking beep and (optional) spoken advice. Offline only.

- Beep: a short sine WAV generated once in the local data folder and played
  with ``QSoundEffect`` (low latency, preloaded).
- Voice: the app's own neural voice (``neural_voice.py``), or ``QTextToSpeech``
  with the operating system's engines (on Windows ``winrt`` and ``sapi``), which
  is also the fallback if the neural voice fails. Only Italian voices; the most
  natural one is chosen unless the user picked one. Voices whose name says "Online" are never used:
  they would send the advice text over the network. If no engine is available
  the voice is disabled and the reason is reported, the beep keeps working.
"""

from __future__ import annotations

import math
import struct
import wave
from dataclasses import dataclass
from pathlib import Path

from coach_lmu.storage import paths
from coach_lmu.ui import neural_voice

ENGINE_ORDER = ("piper", "winrt", "sapi")    # piper: the app's own voice; winrt: OneCore; sapi: desktop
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
        if self.engine == "piper":
            return f"{self.name} (naturale, inclusa in Coach LMU)"
        kind = "naturale" if is_natural(self.name) else "standard"
        return f"{self.name} ({kind}, {self.engine})"


PAOLA = VoiceOption("piper", "Paola")


def is_natural(name: str) -> bool:
    return "natural" in name.lower()


def is_online(name: str) -> bool:
    return "online" in name.lower()


def rank_voices(options: list[VoiceOption]) -> list[VoiceOption]:
    """Local voices only, most natural first, then by engine preference (pure, no Qt)."""
    local = [o for o in options if not is_online(o.name)]

    def score(o: VoiceOption) -> tuple:
        eng = ENGINE_ORDER.index(o.engine) if o.engine in ENGINE_ORDER else len(ENGINE_ORDER)
        return (0 if o.engine == "piper" or is_natural(o.name) else 1, eng, o.name)
    return sorted(local, key=score)


def pick_voice(options: list[VoiceOption], wanted: str) -> VoiceOption | None:
    ranked = rank_voices(options)
    for o in ranked:
        if wanted and o.key == wanted:
            return o
    return ranked[0] if ranked else None


def italian_voices() -> list[VoiceOption]:
    """The app's own voice and the Italian voices of every system engine, ranked. Needs a Qt application."""
    return rank_voices(([PAOLA] if neural_voice.available() else []) + system_voices())


def system_voices() -> list[VoiceOption]:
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
    return out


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
        self.beeps: list[str] = []
        self.spoken: list[str] = []
        self.voice_available = True
        self.voice_status = "voce finta (test)"
        self.volumes: tuple[float, float] | None = None

    def start_voice(self, voice_name: str = "") -> None:
        pass

    def set_volumes(self, beep: float, voice: float) -> None:
        self.volumes = (beep, voice)

    def beep(self, kind: str = "brake") -> None:
        self.beeps.append(kind)

    def say(self, text: str) -> None:
        self.spoken.append(text)


class QtAudio:
    def __init__(self, hud_cfg: dict, wav_dir: Path, voice: bool = True, voice_name: str = "",
                 beep_volume: float | None = None, voice_volume: float | None = None) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtMultimedia import QSoundEffect
        h = hud_cfg
        self._beeps: dict[str, QSoundEffect] = {}
        for kind, freq, length in (("brake", h["beep_frequency_hz"], h["beep_duration_s"]),
                                   ("gas", h["gas_beep_frequency_hz"], h["gas_beep_duration_s"])):
            wav = wav_dir / f"beep-{int(freq)}-{int(length * 1000)}.wav"
            if not wav.exists():
                write_beep_wav(wav, freq, length, 1.0)
            self._beeps[kind] = QSoundEffect()
            self._beeps[kind].setSource(QUrl.fromLocalFile(str(wav)))
        self._beep = self._beeps["brake"]
        self._voice_volume = 1.0
        self.tts = None
        self.neural: NeuralPlayer | None = None
        self.voice_available = False
        self.voice_status = "voce disattivata"
        self.voice_option: VoiceOption | None = None
        self._rate = float(h["voice_rate"])
        self._voice_dir, self._voice_started = wav_dir / "voice", False
        if voice:
            self.start_voice(voice_name)
        self.set_volumes(h["beep_volume"] if beep_volume is None else beep_volume,
                         h["voice_volume"] if voice_volume is None else voice_volume)

    def start_voice(self, voice_name: str = "") -> None:
        """Once: it loads the voice, which takes memory nobody wants when it is off."""
        if self._voice_started:
            return
        self._voice_started = True
        choice = pick_voice(italian_voices(), voice_name)
        if choice == PAOLA:
            self.neural = NeuralPlayer(self._rate, self._voice_dir, self._neural_failed)
            self._use(choice)
        else:
            self._use_system(choice)

    def set_volumes(self, beep: float, voice: float) -> None:
        """0..1 each; also changes what is playing now."""
        for b in self._beeps.values():
            b.setVolume(float(beep))
        self._voice_volume = float(voice)
        if self.neural is not None:
            self.neural.set_volume(self._voice_volume)
        if self.tts is not None:
            self.tts.setVolume(self._voice_volume)

    def _use(self, choice: VoiceOption) -> None:
        self.voice_option, self.voice_status, self.voice_available = choice, choice.label, True

    def _use_system(self, choice: VoiceOption | None) -> None:
        self.voice_available = False
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech
        except ImportError as exc:                       # pragma: no cover - PySide6 without the module
            self.voice_status = f"voce non disponibile ({exc})"
            return
        if choice is None:
            engines = [e for e in QTextToSpeech.availableEngines() if e != "mock"]
            why = "nessuna voce italiana installata" if engines else "nessun motore di sintesi vocale nel sistema"
            self.voice_status = f"voce non disponibile: {why}"
            return
        tts = QTextToSpeech(choice.engine)
        for v in tts.availableVoices():
            if v.name() == choice.name:
                tts.setVoice(v)
                break
        tts.setRate(self._rate)
        tts.setVolume(self._voice_volume)
        self.tts = tts
        self._use(choice)

    def _neural_failed(self, text: str, error: BaseException) -> None:
        """Say it with a system voice, now and from here on."""
        paths.append_crash_log(f"voce Paola: {type(error).__name__}: {error}")
        self.neural = None
        self._use_system(pick_voice(system_voices(), ""))
        self.say(text)

    def beep(self, kind: str = "brake") -> None:
        self._beeps[kind].play()

    def say(self, text: str) -> None:                    # replaces anything still being spoken
        if self.neural is not None:
            self.neural.say(text)
        elif self.tts is not None:
            self.tts.say(text)


class NeuralPlayer:
    """Plays the phrases of ``neural_voice``. Lives on the GUI thread and only polls the worker,
    so the worker thread never owns a Qt object."""

    POLL_MS = 10

    def __init__(self, rate: float, cache_dir: Path, on_error) -> None:
        from PySide6.QtCore import QTimer
        from coach_lmu.coaching.messages_it import all_cues, side_calls
        self.rate, self.cache_dir, self.on_error = rate, cache_dir, on_error
        self.synth = neural_voice.shared()
        self.synth.warm_up()
        for text in all_cues() + side_calls():                          # said right before a corner: must start at once
            self.synth.submit(text, rate, cache_dir)
        self.pending: tuple[str, object] | None = None
        self.effect = None
        self.volume = 1.0
        self.played: list[str] = []
        self.timer = QTimer()
        self.timer.setInterval(self.POLL_MS)
        self.timer.timeout.connect(self._poll)

    def say(self, text: str) -> None:
        if self.pending is not None:
            self.pending[1].cancel()
        self.pending = (text, self.synth.submit(text, self.rate, self.cache_dir))
        self.timer.start()

    def set_volume(self, volume: float) -> None:
        self.volume = volume
        if self.effect is not None:
            self.effect.setVolume(volume)

    def _poll(self) -> None:
        if self.pending is None or not self.pending[1].done():
            return
        text, future = self.pending
        self.pending = None
        self.timer.stop()
        error = future.exception()
        if error is not None:
            self.on_error(text, error)
            return
        from PySide6.QtCore import QUrl
        from PySide6.QtMultimedia import QSoundEffect
        if self.effect is not None:
            self.effect.stop()
        self.effect = QSoundEffect()
        self.effect.setSource(QUrl.fromLocalFile(str(future.result())))
        self.effect.setVolume(self.volume)
        self.effect.play()
        self.played.append(text)
