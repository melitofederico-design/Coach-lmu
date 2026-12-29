"""The app's own Italian voice: Piper with the "Paola" model, entirely offline.

One model per process, on one worker thread that uses a single CPU core so the
game keeps the others. Phrases are cached as WAV files: a phrase already spoken
starts at once. The files use the same format as the braking beep.
"""

from __future__ import annotations

import hashlib
import importlib.util
import threading
import wave
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import numpy as np

MODEL = Path(__file__).resolve().parent.parent / "voices" / "it_IT-paola-medium.onnx"
RATE = 44100
CACHE_FILES = 400

_lock = threading.Lock()
_shared: "Synthesizer | None" = None


def available() -> bool:
    return MODEL.exists() and Path(f"{MODEL}.json").exists() and importlib.util.find_spec("piper_tts") is not None


def shared() -> "Synthesizer":
    global _shared
    with _lock:
        if _shared is None:
            _shared = Synthesizer()
        return _shared


def length_scale(voice_rate: float) -> float:
    """``voice_rate`` as for the system voices: -1 slowest, 0 normal, 1 fastest."""
    return 1.0 / (1.0 + 0.5 * max(-1.0, min(1.0, voice_rate)))


def to_pcm(audio: np.ndarray, rate: int) -> np.ndarray:
    """Trim the silence at both ends and convert to 16 bit at ``RATE`` (an exact multiple of ``rate``)."""
    if not len(audio):
        return np.zeros(0, dtype=np.int16)
    loud = np.flatnonzero(np.abs(audio) > 0.01)
    if len(loud):
        pad = int(rate * 0.03)
        audio = audio[max(0, loud[0] - pad):loud[-1] + pad]
    k = RATE // rate
    n = len(audio)
    up = np.fft.irfft(np.fft.rfft(audio), n * k) * k          # band-limited: no hiss from the upsampling
    return (np.clip(up, -1.0, 1.0) * 32767).astype(np.int16)


class Synthesizer:
    def __init__(self) -> None:
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="voice")
        self._voice = None

    def _load(self) -> None:
        import json
        import onnxruntime
        from piper_tts.config import PiperConfig
        from piper_tts.voice import PiperVoice
        onnxruntime.disable_telemetry_events()
        opts = onnxruntime.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
        session = onnxruntime.InferenceSession(str(MODEL), sess_options=opts, providers=["CPUExecutionProvider"])
        config = PiperConfig.from_dict(json.loads(Path(f"{MODEL}.json").read_text(encoding="utf-8")))
        self._voice = PiperVoice(session=session, config=config)

    def warm_up(self) -> Future:
        """Load the model ahead of the first phrase."""
        return self._pool.submit(lambda: self._voice is None and self._load())

    def submit(self, text: str, voice_rate: float, cache_dir: Path) -> Future:
        return self._pool.submit(self.render, text, voice_rate, cache_dir)

    def render(self, text: str, voice_rate: float, cache_dir: Path) -> Path:
        name = hashlib.sha1(f"{MODEL.name}|{voice_rate:.2f}|{text}".encode()).hexdigest()[:20]
        path = cache_dir / f"{name}.wav"
        if path.exists():
            return path
        if self._voice is None:
            self._load()
        from piper_tts.config import SynthesisConfig
        cfg = SynthesisConfig(length_scale=length_scale(voice_rate))
        chunks = list(self._voice.synthesize(text, cfg))
        pcm = to_pcm(np.concatenate([c.audio_float_array for c in chunks]) if chunks else np.zeros(0),
                     self._voice.config.sample_rate)
        cache_dir.mkdir(parents=True, exist_ok=True)
        old = sorted(cache_dir.glob("*.wav"), key=lambda p: p.stat().st_mtime)
        for p in old[:max(0, len(old) - CACHE_FILES)]:
            p.unlink(missing_ok=True)
        tmp = path.with_suffix(".tmp")
        with wave.open(str(tmp), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm.tobytes())
        tmp.replace(path)                                    # never a half-written phrase
        return path
