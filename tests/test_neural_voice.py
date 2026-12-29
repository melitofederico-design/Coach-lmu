"""The app's own voice (Piper, "Paola"): speed, timing, cache, fallback, no network."""

from __future__ import annotations

import socket
import time
import wave

import numpy as np
import pytest

from coach_lmu.coaching.messages_it import all_cues
from coach_lmu.config import load_defaults
from coach_lmu.ui import neural_voice as N
from coach_lmu.ui.audio import PAOLA, QtAudio, VoiceOption, pick_voice, rank_voices

HUD = load_defaults()["hud"]
needs_model = pytest.mark.skipif(not N.available(), reason="run python packaging/fetch_voice.py")
PHRASES = ["Curva 4: stacca 3 metri dopo.", "Curva 1: più 4 all'apice.", "Curva 4: bravo, così.",
           "Curva 3, staccata 7 metri prima, velocità meno 4."]


def _seconds(path) -> float:
    with wave.open(str(path)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 44100)
        return w.getnframes() / w.getframerate()


def test_paola_is_the_default_but_the_users_choice_wins():
    elsa = VoiceOption("winrt", "Microsoft Elsa")
    assert rank_voices([elsa, PAOLA])[0] == PAOLA
    assert pick_voice([elsa, PAOLA], "winrt/Microsoft Elsa") == elsa
    assert "inclusa" in PAOLA.label


def test_pcm_is_trimmed_and_keeps_the_pitch():
    rate = 22050
    tone = 0.5 * np.sin(2 * np.pi * 440 * np.arange(rate) / rate)
    pcm = N.to_pcm(np.concatenate([np.zeros(rate), tone, np.zeros(rate)]), rate)
    assert len(pcm) / N.RATE == pytest.approx(1.06, abs=0.01)
    peak = np.argmax(np.abs(np.fft.rfft(pcm))) * N.RATE / len(pcm)
    assert peak == pytest.approx(440, abs=2)
    assert len(N.to_pcm(np.zeros(0), rate)) == 0


@needs_model
def test_phrases_fit_the_time_the_coach_reserves(tmp_path, monkeypatch):
    def no_network(*a, **k):
        raise AssertionError("the voice must work offline")
    monkeypatch.setattr(socket.socket, "connect", no_network)
    s = N.Synthesizer()
    s.warm_up().result(30)
    for text in PHRASES:
        reserved = len(text) / HUD["voice_chars_per_s"]
        assert _seconds(s.render(text, HUD["voice_rate"], tmp_path)) <= reserved + 0.15, text
    for text in all_cues():                                  # must be over before the beep
        reserved = len(text) / HUD["voice_chars_per_s"] + HUD["cue_gap_s"]
        assert _seconds(s.render(text, HUD["voice_rate"], tmp_path)) < reserved, text
    t = time.perf_counter()
    s.render(all_cues()[0], HUD["voice_rate"], tmp_path)
    assert time.perf_counter() - t < 0.02                    # cached


def _spin(app, cond, timeout=30.0):
    end = time.time() + timeout
    while not cond() and time.time() < end:
        app.processEvents()
        time.sleep(0.002)
    return cond()


@needs_model
def test_a_new_phrase_replaces_the_pending_one(qt_app, tmp_path):
    a = QtAudio(HUD, tmp_path, voice=True)
    assert a.voice_available and a.voice_option == PAOLA
    a.say(PHRASES[0])
    a.say(PHRASES[1])
    assert _spin(qt_app, lambda: a.neural.played)
    assert a.neural.played == [PHRASES[1]]


@needs_model
def test_a_failing_neural_voice_falls_back_to_windows(qt_app, tmp_path, monkeypatch):
    a = QtAudio(HUD, tmp_path, voice=True)
    said = []

    class FakeTts:
        def say(self, text):
            said.append(text)

    def use_system(choice):
        a.tts = FakeTts()
        a.voice_status = "Elsa"

    def broken(*_a):
        raise RuntimeError("model damaged")
    monkeypatch.setattr(a, "_use_system", use_system)
    monkeypatch.setattr(a.neural.synth, "render", broken)
    a.say("Curva 9: prova.")
    assert _spin(qt_app, lambda: said)
    a.say("ancora")
    assert said == ["Curva 9: prova.", "ancora"] and a.neural is None and a.voice_status == "Elsa"
