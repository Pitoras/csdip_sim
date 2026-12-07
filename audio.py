"""Proste operacje na dźwięku: WAV, pauzy, gong, sklejanie, odtwarzanie."""
import io
import os
import subprocess
import sys
import tempfile
import threading
import time
import wave

import numpy as np

RATE = 22050


def wczytaj_wav(sciezka_lub_bajty) -> np.ndarray:
    """Dowolny PCM WAV -> mono float32 w RATE."""
    src = io.BytesIO(sciezka_lub_bajty) if isinstance(sciezka_lub_bajty, (bytes, bytearray)) else sciezka_lub_bajty
    with wave.open(src, "rb") as w:
        n, ch, sw, fr = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(n)
    if sw == 1:
        a = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    elif sw == 2:
        a = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    elif sw == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3)
        v = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
        v = np.where(v & 0x800000, v - 0x1000000, v)
        a = v.astype(np.float32) / 8388608
    else:
        a = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    return przepróbkuj(a, fr)


def z_pcm16(raw: bytes, rate: int) -> np.ndarray:
    return przepróbkuj(np.frombuffer(raw, "<i2").astype(np.float32) / 32768, rate)


def przepróbkuj(a: np.ndarray, rate: int) -> np.ndarray:
    if rate == RATE or len(a) == 0:
        return a.astype(np.float32)
    n = int(round(len(a) * RATE / rate))
    x = np.linspace(0, len(a) - 1, n)
    return np.interp(x, np.arange(len(a)), a).astype(np.float32)


def zapisz_wav(sciezka, a: np.ndarray):
    a = np.clip(a, -1, 1)
    with wave.open(sciezka, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((a * 32767).astype("<i2").tobytes())


def wav_bajty(a: np.ndarray) -> bytes:
    b = io.BytesIO()
    zapisz_wav(b, a)
    return b.getvalue()


def cisza(ms) -> np.ndarray:
    return np.zeros(int(RATE * ms / 1000), np.float32)


def przytnij(a: np.ndarray, prog=0.012, margines_ms=25) -> np.ndarray:
    """Obcina ciszę na początku i końcu (TTS zwykle ją dokłada)."""
    if len(a) == 0:
        return a
    idx = np.nonzero(np.abs(a) > prog)[0]
    if len(idx) == 0:
        return a[:0]
    m = int(RATE * margines_ms / 1000)
    return a[max(0, idx[0] - m): min(len(a), idx[-1] + m)]


def normalizuj(a: np.ndarray, szczyt=0.89) -> np.ndarray:
    mx = float(np.max(np.abs(a))) if len(a) else 0
    return a * (szczyt / mx) if mx > 1e-6 else a


def gong_syntetyczny() -> np.ndarray:
    """Trzytonowy gong w stylu dworcowym (własna synteza – podmień w ustawieniach na swój plik)."""
    nuty = [(659.25, 0.0), (523.25, 0.42), (392.0, 0.84)]
    dl = 2.6
    t = np.arange(int(RATE * dl)) / RATE
    out = np.zeros_like(t, dtype=np.float32)
    for f, start in nuty:
        tt = t - start
        m = tt >= 0
        env = np.exp(-tt[m] * 2.4) * (1 - np.exp(-tt[m] * 300))
        ton = (np.sin(2 * np.pi * f * tt[m]) + 0.35 * np.sin(2 * np.pi * 2 * f * tt[m])
               + 0.12 * np.sin(2 * np.pi * 3.01 * f * tt[m]))
        out[m] += (env * ton).astype(np.float32)
    return normalizuj(out, 0.6)


def sklej(kawalki) -> np.ndarray:
    kawalki = [k for k in kawalki if k is not None and len(k)]
    return np.concatenate(kawalki).astype(np.float32) if kawalki else cisza(10)


class Odtwarzacz:
    """Odtwarzanie z możliwością przerwania. Windows: winsound, inne: sounddevice / aplay."""

    def __init__(self):
        self.stop_ev = threading.Event()
        self._proc = None
        try:
            import sounddevice  # noqa
            self._sd = sounddevice
        except Exception:
            self._sd = None

    def stop(self):
        self.stop_ev.set()
        if sys.platform == "win32" and not self._sd:
            import winsound
            winsound.PlaySound(None, winsound.SND_PURGE)
        if self._sd:
            try:
                self._sd.stop()
            except Exception:
                pass
        if self._proc:
            try:
                self._proc.terminate()
            except Exception:
                pass

    def graj(self, a: np.ndarray):
        """Blokuje do końca odtwarzania albo do stop()."""
        self.stop_ev.clear()
        dl = len(a) / RATE
        if self._sd:
            try:
                self._sd.play(a, RATE)
                t0 = time.time()
                while time.time() - t0 < dl + 0.2 and not self.stop_ev.is_set():
                    time.sleep(0.05)
                self._sd.stop()
                return
            except Exception as e:
                print("sounddevice:", e)
        fd, p = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        zapisz_wav(p, a)
        try:
            if sys.platform == "win32":
                import winsound
                winsound.PlaySound(p, winsound.SND_FILENAME | winsound.SND_ASYNC)
                t0 = time.time()
                while time.time() - t0 < dl + 0.3 and not self.stop_ev.is_set():
                    time.sleep(0.05)
                winsound.PlaySound(None, winsound.SND_PURGE)
            else:
                for cmd in (["paplay", p], ["aplay", "-q", p], ["afplay", p]):
                    try:
                        self._proc = subprocess.Popen(cmd)
                        while self._proc.poll() is None and not self.stop_ev.is_set():
                            time.sleep(0.05)
                        break
                    except FileNotFoundError:
                        continue
        finally:
            self._proc = None
            try:
                os.remove(p)
            except OSError:
                pass
