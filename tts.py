"""Synteza mowy z pamięcią podręczną i własnymi nagraniami.

Silniki:
  sapi   – głosy SAPI5 zainstalowane w Windows (np. IVONA 2 Ewa, Microsoft Paulina) – przez PowerShell 64-bit
  sapi32 – to samo, ale 32-bitowy PowerShell (starsze głosy IVONA bywają tylko 32-bitowe)
  polly  – Amazon Polly, głos Ewa (silnik standard = oryginalna IVONA Ewa)
  edge   – Microsoft Edge TTS online (pl-PL-ZofiaNeural / pl-PL-MarekNeural), darmowy
  test   – piski zamiast mowy, do sprawdzania programu bez syntezatora

Każdy wygenerowany kawałek trafia do dane/nagrania/<głos i ustawienia>/<tekst>.wav (czytelnie podpisany),
więc drugi raz nie jest syntezowany; stary cache z dane/cache przenosi się tam przy pierwszym użyciu.
Gdy w folderze bieżącego głosu nie ma frazy, program szuka pliku o tej nazwie w całym dane/nagrania
(dowolne podfoldery, np. przeniesione z innego komputera albo z folderu innego głosu) – najpierw w folderach
tego samego głosu, potem w pozostałych. Syntezator rusza dopiero, gdy nigdzie jej nie ma.
Plik WAV wrzucony do dane/nagrania/ o nazwie równej tekstowi (np. „Kraków Główny.wav”)
ma pierwszeństwo przed syntezą – tak podmieniasz źle wymówione słowa własnym nagraniem.
"""
import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.request

import numpy as np

import audio as A
import engine as E

CACHE = os.path.join(E.DANE, "cache")
NAGRANIA = os.path.join(E.DANE, "nagrania")


class BladTTS(Exception):
    pass


def sciezka_uzytkownika(p):
    """Ścieżka wpisana/wybrana przez użytkownika: bez cudzysłowów, ze zmiennymi (%USERPROFILE%, ~);
    względna – liczona od folderu programu albo dane/, nie od bieżącego katalogu (inny przy exe)."""
    p = str(p or "").strip().strip('"').strip("'").strip()
    if not p:
        return ""
    p = os.path.normpath(os.path.expanduser(os.path.expandvars(p)))
    if os.path.isabs(p):
        return p
    for baza in (E.KATALOG, E.DANE, os.getcwd()):
        q = os.path.join(baza, p)
        if os.path.exists(q):
            return q
    return os.path.join(E.KATALOG, p)


def nazwa_pliku(tekst: str) -> str:
    t = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", tekst.strip()).strip(" .")
    return t[:120] or "_"


def plik_tekstu(tekst: str) -> str:
    """Nazwa pliku dla wygenerowanego fragmentu: sam tekst, a przy długich zdaniach skrót + kawałek skrótu
    SHA, żeby dwa długie zdania o tym samym początku się nie nadpisały."""
    t = nazwa_pliku(tekst)
    if len(tekst.strip()) > 100:
        t = t[:100].rstrip(" .") + " ~" + hashlib.sha1(tekst.encode("utf-8")).hexdigest()[:8]
    return t


# ------------------------------------------------------------------ silniki

class Silnik:
    id = "?"

    def __init__(self, cfg):
        self.cfg = cfg

    @property
    def glos(self):
        return self.cfg.get("glos", "")

    def klucz(self, tekst):
        return f"{self.id}|{self.glos}|{self.cfg.get('tempo', 0)}|{self.cfg.get('polly_silnik', '')}|{tekst}"

    def nazwa_glosu(self):
        g = (self.glos or "domyślny").split("|")
        return (g[1] if len(g) > 1 and g[1] and g[1][0].isalpha() and "-" not in g[1] else g[0]) or "domyślny"

    def etykieta(self):
        """Nazwa folderu z nagraniami tego głosu w dane/nagrania (czytelna, zależy od ustawień)."""
        t = int(self.cfg.get("tempo", 0) or 0)
        return f"{self.id} – {self.nazwa_glosu()}" + (f" (tempo {t:+d})" if t else "")

    def syntezuj(self, teksty: list) -> list:
        raise NotImplementedError

    def glosy(self) -> list:
        return []


_PS_SKRYPT = r'''
param([string]$zadania, [string]$wynik)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
if ($wynik) {
  $l = @()
  foreach ($v in $s.GetInstalledVoices()) { if ($v.Enabled) { $l += ($v.VoiceInfo.Name + "|" + $v.VoiceInfo.Culture.Name) } }
  [System.IO.File]::WriteAllLines($wynik, [string[]]$l, (New-Object System.Text.UTF8Encoding($false)))
  exit 0
}
$cfg = [System.IO.File]::ReadAllText($zadania, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
if ($cfg.glos) { $s.SelectVoice([string]$cfg.glos) }
$s.Rate = [int]$cfg.tempo
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
foreach ($j in $cfg.zadania) {
  $s.SetOutputToWaveFile($j.out, $fmt)
  $s.Speak([string]$j.text)
}
$s.SetOutputToNull()
$s.Dispose()
'''


class SilnikSAPI(Silnik):
    id = "sapi"
    bity32 = False

    def _ps(self):
        if sys.platform != "win32":
            raise BladTTS("SAPI działa tylko w Windows")
        win = os.environ.get("WINDIR", r"C:\Windows")
        if self.bity32:
            p = os.path.join(win, "SysWOW64", "WindowsPowerShell", "v1.0", "powershell.exe")
            if not os.path.exists(p):           # 32-bitowy Windows
                p = os.path.join(win, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
        else:
            p = os.path.join(win, "Sysnative" if os.path.exists(os.path.join(win, "Sysnative")) else "System32",
                             "WindowsPowerShell", "v1.0", "powershell.exe")
        return p

    def _uruchom(self, args, timeout):
        tmp = tempfile.mkdtemp(prefix="pkpz_")
        skrypt = os.path.join(tmp, "s.ps1")
        with open(skrypt, "w", encoding="utf-8-sig") as f:
            f.write(_PS_SKRYPT)
        cmd = [self._ps(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", skrypt] + args
        flags = 0x08000000 if sys.platform == "win32" else 0      # CREATE_NO_WINDOW
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=flags)
        if r.returncode != 0:
            err = (r.stderr or r.stdout).decode("utf-8", "replace").strip()
            raise BladTTS("SAPI: " + (err.splitlines()[0] if err else f"kod {r.returncode}"))
        return tmp

    def glosy(self):
        tmp = tempfile.mkdtemp(prefix="pkpz_")
        out = os.path.join(tmp, "glosy.txt")
        self._uruchom(["-wynik", out], 60)
        with open(out, encoding="utf-8") as f:
            return [l.strip() for l in f if l.strip()]

    def syntezuj(self, teksty):
        tmp = tempfile.mkdtemp(prefix="pkpz_")
        zad = [{"text": t, "out": os.path.join(tmp, f"{i}.wav")} for i, t in enumerate(teksty)]
        zp = os.path.join(tmp, "zadania.json")
        tempo = max(-10, min(10, int(self.cfg.get("tempo", 0) or 0)))
        with open(zp, "w", encoding="utf-8") as f:
            json.dump({"glos": self.glos.split("|")[0], "tempo": tempo, "zadania": zad}, f, ensure_ascii=False)
        self._uruchom(["-zadania", zp], 30 + 10 * len(teksty))
        return [A.wczytaj_wav(z["out"]) for z in zad]


class SilnikSAPI32(SilnikSAPI):
    id = "sapi32"
    bity32 = True


class SilnikPolly(Silnik):
    id = "polly"

    def etykieta(self):
        return super().etykieta() + f" ({self.cfg.get('polly_silnik') or 'standard'})"

    def _klient(self):
        try:
            import boto3
        except ImportError:
            raise BladTTS("brak biblioteki boto3 (pip install boto3)")
        kw = {"region_name": self.cfg.get("polly_region") or "eu-central-1"}
        if self.cfg.get("polly_klucz"):
            kw["aws_access_key_id"] = self.cfg["polly_klucz"]
            kw["aws_secret_access_key"] = self.cfg.get("polly_sekret", "")
        return boto3.client("polly", **kw)

    def glosy(self):
        try:
            r = self._klient().describe_voices(LanguageCode="pl-PL")
            return [f"{v['Id']}|{','.join(v.get('SupportedEngines', []))}" for v in r["Voices"]]
        except BladTTS:
            raise
        except Exception as e:
            raise BladTTS(f"Polly: {e}")

    def syntezuj(self, teksty):
        k = self._klient()
        glos = (self.glos or "Ewa").split("|")[0]
        silnik = self.cfg.get("polly_silnik") or "standard"
        out = []
        for t in teksty:
            tempo = int(self.cfg.get("tempo", 0) or 0)
            if tempo:
                import html
                txt, typ = f'<speak><prosody rate="{100 + tempo}%">{html.escape(t)}</prosody></speak>', "ssml"
            else:
                txt, typ = t, "text"
            try:
                r = k.synthesize_speech(Text=txt, TextType=typ, VoiceId=glos, Engine=silnik,
                                        OutputFormat="pcm", SampleRate="16000", LanguageCode="pl-PL")
            except Exception as e:
                raise BladTTS(f"Polly: {e}")
            out.append(A.z_pcm16(r["AudioStream"].read(), 16000))
        return out


class SilnikEdge(Silnik):
    id = "edge"

    def glosy(self):
        return ["pl-PL-ZofiaNeural", "pl-PL-MarekNeural"]

    def syntezuj(self, teksty):
        try:
            import edge_tts
        except ImportError:
            raise BladTTS("brak biblioteki edge-tts (pip install edge-tts)")
        glos = (self.glos or "pl-PL-ZofiaNeural").split("|")[0]
        tempo = int(self.cfg.get("tempo", 0) or 0)

        async def jeden(t):
            c = edge_tts.Communicate(t, glos, rate=f"{tempo:+d}%")
            buf = b""
            async for ch in c.stream():
                if ch["type"] == "audio":
                    buf += ch["data"]
            return buf

        async def wszystkie():
            return [await jeden(t) for t in teksty]

        try:
            mp3 = asyncio.run(wszystkie())
        except Exception as e:
            raise BladTTS(f"Edge TTS: {e}")
        return [dekoduj_mp3(b) for b in mp3]


def dekoduj_mp3(b: bytes) -> np.ndarray:
    try:
        import miniaudio
        d = miniaudio.decode(b, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=A.RATE)
        return np.frombuffer(d.samples.tobytes(), "<i2").astype(np.float32) / 32768
    except ImportError:
        pass
    try:
        r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-f", "s16le", "-ac", "1",
                            "-ar", str(A.RATE), "pipe:1"], input=b, capture_output=True, timeout=60)
        if r.returncode == 0:
            return np.frombuffer(r.stdout, "<i2").astype(np.float32) / 32768
    except FileNotFoundError:
        pass
    raise BladTTS("nie umiem zdekodować MP3 – zainstaluj miniaudio (pip install miniaudio)")


# ------------------------------------------------------------------ ElevenLabs (Franek)

ELEVEN_API = "https://api.elevenlabs.io/v1"

# godziny słownie: 16:58 -> „szesnastej pięćdziesiąt osiem” (styl PKP; ElevenLabs sam
# przeczytałby to jako „szesnaście pięćdziesiąt osiem”). Szablony i tak podają godziny słownie –
# to zabezpieczenie dla własnego tekstu z cyframi.
_JEDN = ["zero", "jeden", "dwa", "trzy", "cztery", "pięć", "sześć", "siedem", "osiem", "dziewięć",
         "dziesięć", "jedenaście", "dwanaście", "trzynaście", "czternaście", "piętnaście",
         "szesnaście", "siedemnaście", "osiemnaście", "dziewiętnaście"]
_DZIES = {2: "dwadzieścia", 3: "trzydzieści", 4: "czterdzieści", 5: "pięćdziesiąt"}
_GODZ = ["zero", "pierwszej", "drugiej", "trzeciej", "czwartej", "piątej", "szóstej", "siódmej",
         "ósmej", "dziewiątej", "dziesiątej", "jedenastej", "dwunastej", "trzynastej", "czternastej",
         "piętnastej", "szesnastej", "siedemnastej", "osiemnastej", "dziewiętnastej", "dwudziestej",
         "dwudziestej pierwszej", "dwudziestej drugiej", "dwudziestej trzeciej"]


def _godzina(m):
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        return m.group(0)
    if mi == 0:
        return _GODZ[h] + (" zero zero" if h == 0 else "")
    if mi < 10:
        mm = "zero " + _JEDN[mi]
    elif mi < 20:
        mm = _JEDN[mi]
    else:
        d, j = divmod(mi, 10)
        mm = _DZIES[d] + ("" if j == 0 else " " + _JEDN[j])
    return f"{_GODZ[h]} {mm}"


def slownie(t):
    return re.sub(r"\b(\d{1,2})[:.](\d{2})\b", _godzina, t)


class SilnikElevenLabs(Silnik):
    """ElevenLabs – głos „Franek” (albo dowolny inny Voice ID). Każdy tekst idzie do API tylko raz,
    potem bierze go cache Lektora, więc codzienny rozkład nie zjada kredytów."""
    id = "eleven"
    PCM = (16000, 22050, 24000)  # formaty PCM dostępne na każdym planie (44,1 kHz tylko od Pro)

    @property
    def glos(self):
        return (self.cfg.get("glos", "") or "").split("|")[0].strip()

    def klucz(self, tekst):
        # zmiana modelu albo ustawień głosu = nowe nagrania, a nie stare z cache
        c = self.cfg
        return (f"{self.id}|{self.glos}|{c.get('eleven_model', 'eleven_multilingual_v2')}|"
                f"{c.get('eleven_stability', 0.35)}|{c.get('eleven_similarity', 0.75)}|"
                f"{c.get('eleven_style', 0.0)}|{c.get('eleven_seed', '')}|{tekst}")

    def nazwa_glosu(self):
        g = (self.cfg.get("glos", "") or "").split("|")
        return (g[1] if len(g) > 1 and g[1].strip() else g[0]).strip() or "brak głosu"

    def etykieta(self):
        c = self.cfg
        return (f"eleven – {self.nazwa_glosu()} ({c.get('eleven_model', 'eleven_multilingual_v2')}, "
                f"stab {c.get('eleven_stability', 0.35)}, pod {c.get('eleven_similarity', 0.75)}, "
                f"styl {c.get('eleven_style', 0.0)}, seed {c.get('eleven_seed', '') or '-'})")

    def _klucz(self):
        k = (self.cfg.get("eleven_klucz") or "").strip() or os.environ.get("ELEVEN_API_KEY", "")
        p = os.path.join(E.DANE, "elevenlabs_klucz.txt")
        if not k and os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                k = f.read().strip()
        if not k:
            raise BladTTS("ElevenLabs: brak klucza API (Ustawienia albo dane/elevenlabs_klucz.txt)")
        return k

    def _zapytanie(self, url, k, dane=None, prob=4):
        for i in range(prob):
            req = urllib.request.Request(
                url, data=json.dumps(dane).encode() if dane is not None else None,
                method="POST" if dane is not None else "GET",
                headers={"xi-api-key": k, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return r.read()
            except urllib.error.HTTPError as e:
                tresc = e.read().decode(errors="replace")[:200]
                if e.code in (429, 500, 502, 503) and i < prob - 1:
                    time.sleep(3 * (i + 1))
                    continue
                if e.code == 401:
                    raise BladTTS("ElevenLabs: zły klucz API")
                if "quota" in tresc.lower():
                    raise BladTTS("ElevenLabs: skończyły się kredyty w tym miesiącu")
                raise BladTTS(f"ElevenLabs HTTP {e.code}: {tresc}")
            except urllib.error.URLError as e:
                if i < prob - 1:
                    time.sleep(2)
                    continue
                raise BladTTS(f"ElevenLabs: brak połączenia ({e.reason})")

    def glosy(self):
        """Głosy z konta (Twoje sklonowane też) jako „voice_id|nazwa”."""
        j = json.loads(self._zapytanie(f"{ELEVEN_API}/voices", self._klucz()))
        return [f"{v['voice_id']}|{v.get('name', '')}" for v in j.get("voices", [])]

    def syntezuj(self, teksty):
        if not re.fullmatch(r"[A-Za-z0-9]{10,40}", self.glos or ""):
            raise BladTTS(f"ElevenLabs: „{self.glos or '(puste)'}” to nie jest Voice ID. W Ustawieniach kliknij "
                          "„Wykryj głosy” i wybierz Franka.")
        k = self._klucz()
        pcm = A.RATE in self.PCM
        fmt = f"pcm_{A.RATE}" if pcm else "mp3_44100_128"
        c = self.cfg
        ustaw = {"stability": float(c.get("eleven_stability", 0.35)),
                 "similarity_boost": float(c.get("eleven_similarity", 0.75)),
                 "style": float(c.get("eleven_style", 0.0)),
                 "use_speaker_boost": True}
        out = []
        for t in teksty:
            dane = {"text": slownie(t), "model_id": c.get("eleven_model") or "eleven_multilingual_v2",
                    "language_code": "pl", "voice_settings": ustaw}
            seed = str(c.get("eleven_seed", "")).strip()
            if seed.isdigit():
                dane["seed"] = int(seed)
            b = self._zapytanie(f"{ELEVEN_API}/text-to-speech/{urllib.request.quote(self.glos)}"
                                f"?output_format={fmt}", k, dane)
            if pcm:
                out.append(np.frombuffer(b[:len(b) // 2 * 2], "<i2").astype(np.float32) / 32768)
            else:
                out.append(dekoduj_mp3(b))
        return out


PIPER = os.path.join(E.DANE, "piper")       # modele głosów Piper użytkownika: *.onnx + *.onnx.json
# model dołączony do programu: folder „piper” obok exe (albo w kodzie źródłowym)
PIPER_FOLDERY = [PIPER] + list(dict.fromkeys(os.path.join(k, "piper") for k in (E.KATALOG, E.ZASOBY)))
PIPER_DOMYSLNY = "pl_PL-plk-medium"
_piper_cache = {}


def _plik_modelu(nazwa):
    for d in PIPER_FOLDERY:
        p = os.path.join(d, nazwa + ".onnx")
        if os.path.exists(p):
            return p
    return None


def modele_piper():
    """Modele z dane/piper i folderu „piper” programu (nazwa pliku bez .onnx); dołączony – pierwszy."""
    m = set()
    for d in PIPER_FOLDERY:
        try:
            m |= {n[:-5] for n in os.listdir(d) if n.lower().endswith(".onnx")}
        except OSError:
            pass
    return sorted(m, key=lambda n: (n != PIPER_DOMYSLNY, n.lower()))


class SilnikPiper(Silnik):
    """Lokalny neuronowy TTS Piper (VITS/ONNX) – własne modele w dane/piper, offline, bez kluczy.
    Model to para plików: NAZWA.onnx i NAZWA.onnx.json (konfiguracja z tej samej sesji treningu)."""
    id = "piper"

    def glosy(self):
        return modele_piper()

    def nazwa_glosu(self):
        g = (self.glos or "").split("|")[0]
        return g or (modele_piper() or ["brak modelu"])[0]

    def _model(self):
        nazwa = self.nazwa_glosu()
        p = nazwa if nazwa.lower().endswith(".onnx") and os.path.isabs(nazwa) else _plik_modelu(nazwa)
        if not p:
            raise BladTTS(f"brak modelu Piper „{nazwa}” – wrzuć NAZWA.onnx i NAZWA.onnx.json do {PIPER}")
        j = p + ".json"
        if not os.path.exists(j):                       # np. „ba939158-NAZWA.onnx.json” po pobraniu
            kat = os.path.dirname(p)
            kand = [os.path.join(kat, n) for n in os.listdir(kat)
                    if n.lower().endswith(".onnx.json") and n.endswith(os.path.basename(p) + ".json")]
            if not kand:
                raise BladTTS(f"brak pliku konfiguracji {os.path.basename(j)} obok modelu")
            j = kand[0]
        if p not in _piper_cache:
            try:
                try:
                    from piper_tts import PiperVoice
                except ImportError:
                    from piper import PiperVoice
            except ImportError:
                raise BladTTS("brak biblioteki Piper (pip install piper-tts)")
            _piper_cache[p] = PiperVoice.load(p, config_path=j)
        return _piper_cache[p]

    def syntezuj(self, teksty):
        v = self._model()
        try:
            from piper_tts import SynthesisConfig
        except ImportError:
            from piper import SynthesisConfig
        tempo = int(self.cfg.get("tempo", 0) or 0)           # -10…+10 jak w SAPI: + szybciej
        ls = max(0.5, min(2.0, (v.config.length_scale or 1.0) * (1 - 0.04 * tempo)))
        out = []
        for t in teksty:
            kaw, sr = [], 22050
            for ch in v.synthesize(t, SynthesisConfig(length_scale=ls)):
                kaw.append(ch.audio_float_array)
                sr = ch.sample_rate
            a = np.concatenate(kaw).astype(np.float32) if kaw else np.zeros(1, np.float32)
            out.append(A.przepróbkuj(a, sr))
        return out


class SilnikTest(Silnik):
    """Piski zamiast mowy: ~1 pisk na sylabę. Tylko do testów."""
    id = "test"

    def glosy(self):
        return ["piski"]

    def syntezuj(self, teksty):
        out = []
        for t in teksty:
            syl = max(1, len(re.findall(r"[aąeęioóuy]+", t.lower())))
            h = int(hashlib.md5(t.encode()).hexdigest(), 16)
            kaw = []
            for i in range(syl):
                f = 300 + ((h >> (i % 24)) & 0xff) * 2
                tt = np.arange(int(A.RATE * 0.11)) / A.RATE
                kaw.append(0.4 * np.sin(2 * np.pi * f * tt) * np.hanning(len(tt)))
                kaw.append(A.cisza(25))
            out.append(np.concatenate(kaw).astype(np.float32))
        return out


SILNIKI = {"sapi": SilnikSAPI, "sapi32": SilnikSAPI32, "polly": SilnikPolly, "edge": SilnikEdge,
           "eleven": SilnikElevenLabs, "piper": SilnikPiper, "test": SilnikTest}
OPISY = {
    "sapi": "Głosy zainstalowane w Windows (SAPI)",
    "sapi32": "Głosy zainstalowane w Windows – 32-bit (SAPI)",
    "polly": "Amazon Polly – Ewa (to jest IVONA)",
    "edge": "Edge TTS online (Zofia/Marek)",
    "eleven": "ElevenLabs – Franek (online, płatne kredytami)",
    "piper": "Piper – własny model offline (dane/piper)",
    "test": "Test – piski",
}


# ------------------------------------------------------------------ lektor

class Lektor:
    """Zapowiedź -> dźwięk. Pilnuje cache, nagrań własnych i słownika wymowy."""

    def __init__(self, zasoby: E.Zasoby):
        self.z = zasoby
        self.lock = threading.Lock()
        os.makedirs(NAGRANIA, exist_ok=True)
        self._indeks = None
        self._mapa = None            # znormalizowana nazwa pliku -> [ścieżki] w całym dane/nagrania
        self._mapa_czas = 0.0

    @property
    def cfg(self):
        return self.z.cfg

    def silnik(self) -> Silnik:
        return SILNIKI.get(self.cfg.get("tts", "sapi"), SilnikSAPI)(self.cfg)

    # --- indeks wygenerowanych nagrań (dane/nagrania/_indeks.json): ścieżka -> tekst, tekst dla TTS, głos…
    def _ip(self):
        return os.path.join(NAGRANIA, "_indeks.json")

    def indeks(self):
        if self._indeks is None:
            try:
                with open(self._ip(), encoding="utf-8") as f:
                    self._indeks = json.load(f)
            except Exception:
                self._indeks = {}
        return self._indeks

    def _zapisz_indeks(self):
        os.makedirs(NAGRANIA, exist_ok=True)
        tmp = self._ip() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.indeks(), f, ensure_ascii=False, indent=0)
        os.replace(tmp, self._ip())

    # --- wszystkie nagrania w dane/nagrania (także podfoldery wrzucone ręcznie)
    @staticmethod
    def _klucz_nazwy(nazwa: str) -> str:
        return unicodedata.normalize("NFC", nazwa).strip().lower()

    def _mapa_nagran(self, odswiez=False):
        """Mapa nazwa → ścieżki (dane/nagrania, wszystkie podfoldery). Odbudowywana przy pierwszym użyciu i przy chybieniu (najwyżej co sekundę),
        więc pliki dorzucone do folderu w trakcie pracy też są widoczne."""
        if self._mapa is None or (odswiez and time.monotonic() - self._mapa_czas > 1):
            mapa = {}
            for kat, _, pliki in os.walk(NAGRANIA):
                for p in pliki:
                    if p.lower().endswith(".wav"):
                        mapa.setdefault(self._klucz_nazwy(p[:-4]), []).append(os.path.join(kat, p))
            self._mapa, self._mapa_czas = mapa, time.monotonic()
        return self._mapa

    def _dopisz_do_mapy(self, p):
        if self._mapa is not None:
            lst = self._mapa.setdefault(self._klucz_nazwy(os.path.basename(p)[:-4]), [])
            if p not in lst:
                lst.append(p)

    def _znajdz(self, s: Silnik, tekst: str):
        """Gotowe nagranie frazy gdziekolwiek w dane/nagrania poza folderem bieżącego głosu (ten sprawdza
        _wygenerowane). Kolejność: foldery z tą samą nazwą głosu (np. „sapi32 – Ewa” dla „sapi – Ewa”),
        potem pozostałe."""
        if not self.cfg.get("nagrania_wszedzie", True):
            return None
        klucze = {self._klucz_nazwy(plik_tekstu(tekst)), self._klucz_nazwy(nazwa_pliku(tekst))}
        wlasny = os.path.normcase(os.path.dirname(self.sciezka(s, tekst)))
        glos = self._klucz_nazwy(s.nazwa_glosu())
        for odswiez in (False, True):
            mapa = self._mapa_nagran(odswiez)
            kand = [p for k in klucze for p in mapa.get(k, [])
                    if os.path.normcase(os.path.dirname(p)) != wlasny and os.path.exists(p)]
            if kand:
                kand.sort(key=lambda p: (glos not in self._klucz_nazwy(os.path.basename(os.path.dirname(p))),
                                         len(p)))
                return kand[0]
        return None

    def foldery_nagran(self):
        """Podfoldery dane/nagrania (pierwszy poziom) – do wyboru jako „Własny folder nagrań”."""
        try:
            return sorted(n for n in os.listdir(NAGRANIA)
                          if os.path.isdir(os.path.join(NAGRANIA, n)) and not n.startswith((".", "_")))
        except OSError:
            return []

    def _z_folderu(self, tekst: str):
        """Nagranie frazy z „Własnego folderu nagrań” (cały jego podkatalog) albo None."""
        nazwa = str(self.cfg.get("folder_nagran") or "").strip()
        if not nazwa:
            return None
        korzen = os.path.normcase(os.path.join(NAGRANIA, nazwa))
        klucze = {self._klucz_nazwy(plik_tekstu(tekst)), self._klucz_nazwy(nazwa_pliku(tekst))}
        for odswiez in (False, True):
            mapa = self._mapa_nagran(odswiez)
            for k in klucze:
                for p in mapa.get(k, []):
                    if os.path.normcase(p).startswith(korzen + os.sep) and os.path.exists(p):
                        return p
        for n in (plik_tekstu(tekst), nazwa_pliku(tekst)):       # plik dorzucony przed chwilą
            p = os.path.join(NAGRANIA, nazwa, n + ".wav")
            if os.path.exists(p):
                self._dopisz_do_mapy(p)
                return p
        return None

    def sciezka(self, s: Silnik, tekst: str):
        """dane/nagrania/<głos i ustawienia>/<tekst>.wav – czytelnie podpisane."""
        folder = nazwa_pliku(s.etykieta())
        return os.path.join(NAGRANIA, folder, plik_tekstu(tekst) + ".wav")

    def _stara_sciezka(self, s: Silnik, tekst_tts: str):
        """Dawny cache (dane/cache/<silnik>/<hash>.wav) – przenoszony przy pierwszym użyciu."""
        h = hashlib.sha1(s.klucz(tekst_tts).encode("utf-8")).hexdigest()[:20]
        return os.path.join(CACHE, s.id, h + ".wav")

    def nagranie(self, tekst: str):
        """Własne nagranie użytkownika (dane/nagrania/<tekst>.wav) – zawsze ma pierwszeństwo."""
        for kand in (tekst, tekst.lower()):
            p = os.path.join(NAGRANIA, nazwa_pliku(kand) + ".wav")
            if os.path.exists(p):
                return p
        return None

    def _wygenerowane(self, s: Silnik, tekst: str, tt: str):
        """Ścieżka gotowego nagrania wygenerowanego tym głosem albo None (stare przenosi na nowe miejsce)."""
        p = self.sciezka(s, tekst)
        rel = os.path.relpath(p, NAGRANIA)
        if os.path.exists(p):
            wpis = self.indeks().get(rel)
            if wpis and wpis.get("tts") not in (None, tt):     # zmieniła się wymowa – generujemy od nowa
                return None
            return p
        stara = self._stara_sciezka(s, tt)
        if os.path.exists(stara):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            shutil.move(stara, p)
            self.indeks()[rel] = {"tekst": tekst, "tts": tt, "silnik": s.id, "glos": s.nazwa_glosu(),
                                  "czas": time.strftime("%Y-%m-%d %H:%M"), "z": "stary cache"}
            return p
        return None

    def stan(self, tekst: str) -> str:
        """'nagranie' (własny WAV), 'cache' (już wygenerowany) albo 'brak' (trzeba syntezować)."""
        if self.nagranie(tekst) or self._z_folderu(tekst):
            return "nagranie"
        s = self.silnik()
        tt = E.wymow(tekst, self.z.wymowa)
        p = self.sciezka(s, tekst)
        if os.path.exists(p):
            wpis = self.indeks().get(os.path.relpath(p, NAGRANIA))
            if not (wpis and wpis.get("tts") not in (None, tt)):
                return "cache"
            return "brak"          # zmieniła się wymowa – ten głos wygeneruje frazę od nowa
        if os.path.exists(self._stara_sciezka(s, tt)) or self._znajdz(s, tekst):
            return "cache"
        return "brak"

    def czesci(self, bud, zp):
        """Warianty komunikatu do wygłoszenia (Ipi-9 §3.18)."""
        # w trybie modułów te elementy zostają osobnymi nagraniami (powtarzają się w wielu zapowiedziach)
        self._osobne = E.osobne_zapowiedzi(zp)
        pelny = bud.buduj(zp)
        if self.cfg.get("wyswietlacze", True) or zp.typ == "wlasny":
            return [pelny]
        return [bud.buduj(zp, bez_grzecznosci=True), pelny]

    def kawalki(self, teksty: list, odswiez=False) -> list:
        """Lista tekstów -> lista tablic audio (przycięte). Brakujące syntezuje jednym wywołaniem."""
        s = self.silnik()
        wynik = [None] * len(teksty)
        brak = []
        with self.lock:
            przeniesione = False
            for i, t in enumerate(teksty):
                n = self.nagranie(t)
                if n:
                    wynik[i] = A.przytnij(A.wczytaj_wav(n))
                    continue
                # własny folder nagrań: najpierw on, dopiero potem folder wybranego silnika i synteza
                n = None if odswiez else self._z_folderu(t)
                if n:
                    wynik[i] = A.wczytaj_wav(n)
                    continue
                tt = E.wymow(t, self.z.wymowa)
                p = None if odswiez else self._wygenerowane(s, t, tt)
                if p:
                    przeniesione = przeniesione or os.path.relpath(p, NAGRANIA) not in self.indeks()
                elif not odswiez and not os.path.exists(self.sciezka(s, t)):
                    p = self._znajdz(s, t)         # nagranie leżące gdzie indziej w dane/nagrania
                if p:
                    wynik[i] = A.wczytaj_wav(p)
                else:
                    brak.append((i, t, tt, self.sciezka(s, t)))
            if brak:
                # te same teksty syntezujemy raz
                unik = list(dict.fromkeys(b[2] for b in brak))
                audio = s.syntezuj(unik)
                mapa = dict(zip(unik, audio))
                for i, t, tt, p in brak:
                    a = A.przytnij(mapa[tt])
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                    A.zapisz_wav(p, a)
                    self._dopisz_do_mapy(p)
                    self.indeks()[os.path.relpath(p, NAGRANIA)] = {
                        "tekst": t, "tts": tt, "silnik": s.id, "glos": s.nazwa_glosu(),
                        "czas": time.strftime("%Y-%m-%d %H:%M")}
                    wynik[i] = a
            if brak or przeniesione:
                self._zapisz_indeks()
        return wynik

    def jednostki(self, zdania):
        """Dzieli zapowiedź na jednostki do syntezy wg trybu: (tekst | None, pauza_ms_po)."""
        cfg = self.cfg
        p_mod, p_przec, p_zd = (int(cfg.get("pauza_modul_ms", 60)), int(cfg.get("pauza_przecinek_ms", 180)),
                                int(cfg.get("pauza_zdanie_ms", 450)))
        j = []
        if cfg.get("tryb") == "moduly" and cfg.get("moduly_scalaj", True):
            # moduły kanoniczne (E.moduly_zdania): każda zmienna zawsze w tej samej frazie, niezależnie od
            # wzoru – „na tor drugi”, „przy peronie pierwszym”, „o godzinie szesnastej”, „około piętnastu
            # minut”, „pociąg osobowy”; reszta wzoru, minuty, przewoźnik, stacje i nazwy – osobno.
            # Bez rozbijania na drobniejsze kawałki, gdy frazy brak: brakująca fraza jest syntezowana raz
            # i potem zawsze brzmi tak samo.
            osobne = getattr(self, "_osobne", set())
            kp = E.kotwice_pociagu(self.z)
            pauzy = {"m": p_mod, ",": p_przec, ".": p_zd}
            for zd in zdania:
                for tekst, _, pz in E.moduly_zdania(zd, osobne, kp):
                    j.append((tekst, pauzy[pz]))
            return j
        if cfg.get("tryb") == "moduly":
            for zd in zdania:
                for typ, t in zd:
                    if typ == "p":
                        dl = p_zd if t in ".!?" else p_przec
                        if j:
                            j[-1] = (j[-1][0], max(j[-1][1], dl))
                    else:
                        j.append((t, p_mod))
                if j:
                    j[-1] = (j[-1][0], max(j[-1][1], p_zd))
        else:
            for zd in zdania:
                j.append((E.tekst_zdania(zd), p_zd))
        return j

    def audio_zapowiedzi(self, bud: E.Budowniczy, zp: E.Zapowiedz, gong=None):
        """Zwraca (tekst do wyświetlenia, audio).

        Ipi-9 §3 ust. 18: na stacji z wyświetlaczami komunikat 1× w pełnej treści; bez wyświetlaczy 2×,
        przy czym pierwszy bez zwrotów grzecznościowych i ostrzegawczych."""
        czesci = self.czesci(bud, zp)
        tekst = "  ⟲  ".join(E.tekst_calosci(c) for c in czesci)
        return tekst, self.zloz(czesci, gong)

    def zloz(self, czesci, gong=None):
        cfg = self.cfg
        wszystkie = [self.jednostki(c) for c in czesci]
        teksty = [t for jed in wszystkie for t, _ in jed]
        audio = iter(self.kawalki(teksty))
        out = []
        if gong is None:
            gong = cfg.get("gong", True)
        if gong:
            out += [self.gong(), A.cisza(250)]
        for n, jed in enumerate(wszystkie):
            if n:
                out.append(A.cisza(int(cfg.get("pauza_powtorzenie_ms", 1500))))
            for _, pauza in jed:
                out += [next(audio), A.cisza(pauza)]
        a = A.normalizuj(A.sklej(out))
        godz = __import__("datetime").datetime.now().hour
        if godz >= 22 or godz < 6:                      # Ipi-9 §3 ust. 9: w nocy ciszej
            a = a * max(0.05, min(1.0, int(cfg.get("glosnosc_noc_proc", 60) or 100) / 100))
        return a

    def gong(self):
        """Gong z pliku użytkownika (dowolne miejsce na dysku; WAV, a z miniaudio też MP3/FLAC/OGG), a gdy
        się nie da – wbudowany. Powód porażki trafia do dziennika i paska stanu (raz na plik)."""
        p = sciezka_uzytkownika(self.cfg.get("gong_plik"))
        if not p:
            return A.gong_syntetyczny()
        try:
            mt = os.path.getmtime(p)
        except OSError:
            self._zgloś_gong(p, "nie ma takiego pliku")
            return A.gong_syntetyczny()
        c = getattr(self, "_gong_cache", None)
        if c and c[0] == (p, mt):
            return c[1]
        try:
            a = A.wczytaj_wav(p)
        except Exception as e:
            try:
                import miniaudio
                d = miniaudio.decode_file(p, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1,
                                          sample_rate=A.RATE)
                a = np.frombuffer(d.samples.tobytes(), "<i2").astype(np.float32) / 32768
            except Exception:
                self._zgloś_gong(p, f"nie da się odczytać ({e})")
                return A.gong_syntetyczny()
        self._gong_cache = ((p, mt), a)
        return a

    def _zgloś_gong(self, p, powod):
        if getattr(self, "_gong_blad", None) == (p, powod):
            return
        self._gong_blad = (p, powod)
        msg = f"Gong: {p} – {powod}; gra wbudowany"
        print(msg)
        try:
            import live
            live.dziennik("BŁĄD " + msg)
        except Exception:
            pass
