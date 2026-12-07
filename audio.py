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


class BladWav(ValueError):
    pass


def surowy_wav(sciezka_lub_bajty):
    """Czyta WAV bez modułu wave (ten zna tylko PCM całkowite): (mono float32 -1..1, częstotliwość).

    Obsługuje PCM 8/16/24/32 bit, float 32/64 bit, A-law i µ-law, WAVE_FORMAT_EXTENSIBLE, RF64,
    dowolną liczbę kanałów i dodatkowe bloki (LIST, bext, cue…) w dowolnej kolejności."""
    if isinstance(sciezka_lub_bajty, (bytes, bytearray)):
        dane = bytes(sciezka_lub_bajty)
    elif hasattr(sciezka_lub_bajty, "read"):
        dane = sciezka_lub_bajty.read()
    else:
        with open(sciezka_lub_bajty, "rb") as f:
            dane = f.read()
    if len(dane) < 12 or dane[:4] not in (b"RIFF", b"RF64", b"BW64") or dane[8:12] != b"WAVE":
        raise BladWav("to nie jest plik WAV")
    fmt, pcm, ds64 = None, None, None
    i = 12
    while i + 8 <= len(dane):
        idb, dl = dane[i:i + 4], int.from_bytes(dane[i + 4:i + 8], "little")
        tresc = i + 8
        if idb == b"ds64":
            ds64 = int.from_bytes(dane[tresc + 8:tresc + 16], "little")     # rozmiar bloku data w RF64
        elif idb == b"fmt ":
            fmt = dane[tresc:tresc + dl]
        elif idb == b"data":
            if dl == 0xFFFFFFFF and ds64 is not None:
                dl = ds64
            pcm = dane[tresc:tresc + dl]           # obcięty plik: bierzemy tyle, ile jest
            if fmt is not None:
                break
        i = tresc + dl + (dl & 1)                  # bloki wyrównane do 2 bajtów
    if fmt is None or pcm is None:
        raise BladWav("brak bloku fmt albo data")
    kod = int.from_bytes(fmt[0:2], "little")
    ch = max(1, int.from_bytes(fmt[2:4], "little"))
    fr = int.from_bytes(fmt[4:8], "little")
    bity = int.from_bytes(fmt[14:16], "little")
    if kod == 0xFFFE and len(fmt) >= 26:          # EXTENSIBLE: prawdziwy format w GUID podformatu
        kod = int.from_bytes(fmt[24:26], "little")
    bajty = max(1, (bity + 7) // 8)
    pcm = pcm[: len(pcm) // (bajty * ch) * bajty * ch]
    if kod == 1:                                   # PCM całkowite
        if bajty == 1:
            a = (np.frombuffer(pcm, np.uint8).astype(np.float32) - 128) / 128
        elif bajty == 2:
            a = np.frombuffer(pcm, "<i2").astype(np.float32) / 32768
        elif bajty == 3:
            b = np.frombuffer(pcm, np.uint8).reshape(-1, 3).astype(np.int32)
            v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
            a = (np.where(v & 0x800000, v - 0x1000000, v)).astype(np.float32) / 8388608
        elif bajty == 4:
            a = np.frombuffer(pcm, "<i4").astype(np.float32) / 2147483648
        else:
            raise BladWav(f"nieobsługiwana głębia PCM: {bity} bit")
    elif kod == 3:                                 # IEEE float
        if bajty == 4:
            a = np.frombuffer(pcm, "<f4").astype(np.float32)
        elif bajty == 8:
            a = np.frombuffer(pcm, "<f8").astype(np.float32)
        else:
            raise BladWav(f"nieobsługiwana głębia float: {bity} bit")
        a = np.nan_to_num(a, nan=0.0, posinf=1.0, neginf=-1.0)
    elif kod in (6, 7) and bajty == 1:             # A-law / µ-law (G.711)
        u = ~np.frombuffer(pcm, np.uint8).astype(np.int32) & 0xFF if kod == 7 else \
            np.frombuffer(pcm, np.uint8).astype(np.int32) ^ 0x55
        znak = u & 0x80
        wyk = (u >> 4) & 0x07
        man = u & 0x0F
        if kod == 7:
            v = (((man << 3) + 0x84) << wyk) - 0x84
        else:
            v = np.where(wyk == 0, (man << 4) + 8, ((man << 4) + 0x108) << np.maximum(wyk - 1, 0))
        a = np.where(znak != 0, -v, v).astype(np.float32) / 32768
        if kod == 6:
            a = -a
    else:
        raise BladWav(f"nieobsługiwany format WAV (kod {kod}) – zapisz jako PCM albo float")
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    return a.astype(np.float32), fr


def wczytaj_wav(sciezka_lub_bajty) -> np.ndarray:
    """Dowolny WAV (PCM 8–32 bit, float 32/64 bit, A/µ-law, wielokanałowy) -> mono float32 w RATE."""
    a, fr = surowy_wav(sciezka_lub_bajty)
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
