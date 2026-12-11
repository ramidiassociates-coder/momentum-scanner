"""Voice (Kokoro TTS), lip-sync visemes, procedural music and sound effects."""
import json, os, sys
import numpy as np
import soundfile as sf
from scipy.signal import lfilter, butter, sosfilt

SR = 24000
FPS = 25
LANG = sys.argv[1] if len(sys.argv) > 1 else "en"
VOICE = "hm_omega"
import re
NATIVE = {"te": ("te", r"[\u0C00-\u0C7F]"), "hi": ("hi", r"[\u0900-\u097F]")}


def mixed_phonemes(k, text, lang=None):
    text = text.replace("।", ".")
    P = r"[\s,.!?:;'’-]"
    runs = re.findall(rf"(?:[\u0C00-\u0C7F]|{P})*[\u0C00-\u0C7F](?:[\u0C00-\u0C7F]|{P})*"
                      rf"|(?:[\u0900-\u097F]|{P})*[\u0900-\u097F](?:[\u0900-\u097F]|{P})*|[^\u0900-\u0C7F]+", text)
    out = []
    for r in runs:
        if not r.strip():
            continue
        code = "te" if re.search(r"[\u0C00-\u0C7F]", r) else "hi" if re.search(r"[\u0900-\u097F]", r) else "en-us"
        out.append(k.tokenizer.phonemize(r.strip(), code))
    return " ".join(p for p in out if p.strip())


EN_SAY = [("Aasha Anna", "ఆశా అన్న"), ("Anna's", "అన్న"), ("Anna,", "అన్న,"), ("Guntur", "గుంటూరు"),
          ("Hyderabad", "హైదరాబాద్"), ("Namaste", "नमस्ते"), ("namaste", "नमस्ते"), ("Ekdum", "एकदम"),
          ("Dalal", "दलाल"), ("mirchi", "मिर्ची"), ("biryani", "बिरयानी"), ("Masala", "मसाला"), ("chai", "चाय")]


def say_en(line):
    for a, b in EN_SAY:
        line = line.replace(a, b)
    return line


def tts_episode(scenes, out="build"):
    from kokoro_onnx import Kokoro
    k = Kokoro(os.environ.get("KOKORO_MODEL", "kokoro-v1.0.int8.onnx"), os.environ.get("KOKORO_VOICES", "voices-v1.0.bin"))
    pieces, t, timing = [], 0.0, []
    lead = np.zeros(int(SR * 1.6))  # intro sting before first word
    pieces.append(lead); t += len(lead) / SR
    for sc in scenes:
        sc_t = {"id": sc["id"], "start": t, "lines": []}
        for i, line in enumerate(sc["lines"]):
            if isinstance(line, (tuple, list)):
                spoken, line = line
                ph = mixed_phonemes(k, spoken, LANG)
                a, sr = k.create(ph, voice=VOICE, speed=1.08, is_phonemes=True)
            else:
                a, sr = k.create(mixed_phonemes(k, say_en(line)), voice=VOICE, speed=1.02, is_phonemes=True)
            assert sr == SR
            a = a.astype(np.float32)
            # trim tiny silences at edges
            idx = np.where(np.abs(a) > 0.01)[0]
            if len(idx):
                a = a[max(0, idx[0] - 600): idx[-1] + 1200]
            sc_t["lines"].append({"text": line, "start": t, "end": t + len(a) / SR})
            pieces.append(a); t += len(a) / SR
            gap = np.zeros(int(SR * 0.28)); pieces.append(gap); t += len(gap) / SR
        tail = 0.9 if sc.get("tail") else 0.35
        gap = np.zeros(int(SR * tail)); pieces.append(gap); t += len(gap) / SR
        sc_t["end"] = t
        timing.append(sc_t)
    end = np.zeros(int(SR * 2.0)); pieces.append(end); t += len(end) / SR
    voice = np.concatenate(pieces)
    voice = voice / (np.abs(voice).max() + 1e-6) * 0.9
    sf.write(f"{out}/voice.wav", voice, SR)
    json.dump({"duration": t, "scenes": timing}, open(f"{out}/timing.json", "w"), indent=1)
    return voice, timing


def visemes(voice):
    """Per video frame: mouth shape from loudness and spectral balance."""
    hop = SR // FPS
    n = len(voice) // hop
    out, rms_all = [], []
    win = np.hanning(hop * 2)
    for i in range(n):
        seg = voice[max(0, i * hop - hop // 2): i * hop + hop + hop // 2]
        if len(seg) < hop * 2:
            seg = np.pad(seg, (0, hop * 2 - len(seg)))
        seg = seg[:hop * 2]
        rms = float(np.sqrt(np.mean(seg ** 2)))
        spec = np.abs(np.fft.rfft(seg * win))
        f = np.fft.rfftfreq(len(seg), 1 / SR)
        low = spec[(f > 200) & (f < 900)].sum()
        mid = spec[(f > 900) & (f < 2500)].sum()
        high = spec[(f > 2500) & (f < 7000)].sum()
        tot = low + mid + high + 1e-9
        rms_all.append(rms)
        out.append((rms, low / tot, mid / tot, high / tot))
    peak = np.percentile(rms_all, 97) + 1e-9
    shapes = []
    for rms, lo, mi, hi in out:
        e = rms / peak
        if e < 0.06:
            s = "rest"
        elif e < 0.2:
            s = "M" if hi > 0.45 else "S"
        elif hi > 0.42:
            s = "E"
        elif lo > 0.62 and e < 0.75:
            s = "O"
        elif e > 0.45:
            s = "A"
        else:
            s = "S" if mi > 0.4 else "E"
        shapes.append(s)
    # smooth: avoid single-frame flicker
    for i in range(1, len(shapes) - 1):
        if shapes[i - 1] == shapes[i + 1] and shapes[i] != shapes[i - 1] and shapes[i] != "rest":
            shapes[i] = shapes[i - 1]
    energy = [min(1.0, r[0] / peak) for r in out]
    return shapes, energy


# ------------------------------------------------------------------ synthesis helpers
MSR = 44100


def env(n, a=0.005, d=0.2, sr=MSR):
    t = np.arange(n) / sr
    e = np.minimum(1, t / a) * np.exp(-t / d)
    return e


def ks_pluck(freq, dur, decay=0.996, bright=0.6):
    n = int(MSR * dur)
    N = int(MSR / freq)
    burst = np.random.uniform(-1, 1, N) * bright
    x = np.zeros(n); x[:N] = burst
    a = np.zeros(N + 2); a[0] = 1; a[N] = -0.5 * decay; a[N + 1] = -0.5 * decay
    y = lfilter([1], a, x)
    return y / (np.abs(y).max() + 1e-9)


def tabla(kind, dur=0.35):
    n = int(MSR * dur); t = np.arange(n) / MSR
    if kind == "na":  # bright dayan
        f = 520 * (1 + 0.15 * np.exp(-t * 40))
        s = np.sin(2 * np.pi * np.cumsum(f) / MSR) * env(n, 0.001, 0.12)
        s += 0.3 * np.sin(2 * np.pi * np.cumsum(f * 2.7) / MSR) * env(n, 0.001, 0.05)
    elif kind == "ge":  # bayan bend
        f = 95 + 60 * np.exp(-t * 12)
        s = np.sin(2 * np.pi * np.cumsum(f) / MSR) * env(n, 0.002, 0.25)
    else:  # ti, short slap
        s = np.random.uniform(-1, 1, n) * env(n, 0.001, 0.02)
        s = sosfilt(butter(2, [1500, 6000], "band", fs=MSR, output="sos"), s) * 2
    return s


def kick(dur=0.3):
    n = int(MSR * dur); t = np.arange(n) / MSR
    f = 50 + 90 * np.exp(-t * 30)
    return np.sin(2 * np.pi * np.cumsum(f) / MSR) * env(n, 0.001, 0.15)


def clap(dur=0.25):
    n = int(MSR * dur)
    s = np.random.uniform(-1, 1, n) * env(n, 0.001, 0.06)
    return sosfilt(butter(2, [900, 4000], "band", fs=MSR, output="sos"), s) * 2.5


def shaker(dur=0.08):
    n = int(MSR * dur)
    s = np.random.uniform(-1, 1, n) * env(n, 0.004, 0.025)
    return sosfilt(butter(2, 6000, "high", fs=MSR, output="sos"), s)


def bass(freq, dur):
    n = int(MSR * dur); t = np.arange(n) / MSR
    s = np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(4 * np.pi * freq * t)
    return s * env(n, 0.005, dur * 0.6)


def place(buf, s, at, gain=1.0):
    i = int(at * MSR)
    if i >= len(buf):
        return
    j = min(len(buf), i + len(s))
    buf[i:j] += s[:j - i] * gain


def music(duration, bpm=112):
    """Upbeat desi-pop loop: tabla groove, sitar-like plucks, bass. A major pentatonic."""
    np.random.seed(7)
    beat = 60 / bpm
    buf = np.zeros(int(MSR * (duration + 2)))
    notes = {"A3": 220, "B3": 246.94, "C#4": 277.18, "E4": 329.63, "F#4": 369.99, "A4": 440, "B4": 493.88,
             "C#5": 554.37, "E5": 659.25, "A2": 110, "D3": 146.83, "E3": 164.81, "F#2": 92.5}
    riff = ["A4", None, "C#5", "B4", "A4", None, "E4", "F#4", "A4", None, "B4", "C#5", "E5", "C#5", "B4", None]
    chords = ["A2", "A2", "F#2", "F#2", "D3", "D3", "E3", "E3"]
    plucks = {k: ks_pluck(v, 0.6) for k, v in notes.items() if k[-1] in "45"}
    bar = 4 * beat
    nbars = int(duration / bar) + 1
    groove = ["ge", "ti", "na", "ti", "ge", "na", "na", "ti"]
    for b in range(nbars):
        t0 = b * bar
        for k8 in range(8):
            tt = t0 + k8 * beat / 2
            place(buf, tabla(groove[k8]), tt, 0.35)
            place(buf, shaker(), tt + beat / 4, 0.12)
        place(buf, kick(), t0, 0.5); place(buf, kick(), t0 + 2 * beat + beat / 2, 0.4)
        place(buf, clap(), t0 + beat, 0.25); place(buf, clap(), t0 + 3 * beat, 0.25)
        root = notes[chords[b % 8]]
        for q in range(4):
            place(buf, bass(root, beat * 0.9), t0 + q * beat, 0.35)
        if b % 4 in (0, 1, 2):
            half = riff[:8] if b % 2 == 0 else riff[8:]
            for k8, nn in enumerate(half):
                if nn:
                    place(buf, plucks[nn], t0 + k8 * beat / 2, 0.22)
    return buf[:int(MSR * duration)]


def sfx(kind):
    if kind == "whoosh":
        n = int(MSR * 0.6); t = np.arange(n) / MSR
        s = np.random.uniform(-1, 1, n)
        out = np.zeros(n)
        for i0 in range(0, n, 2048):  # sweeping bandpass
            fc = 400 + 4000 * (i0 / n)
            seg = sosfilt(butter(2, [fc * 0.7, fc * 1.3], "band", fs=MSR, output="sos"), s[i0:i0 + 2048])
            out[i0:i0 + 2048] = seg
        return out * np.sin(np.pi * t / t[-1]) ** 2 * 1.6
    if kind == "ding":
        n = int(MSR * 1.2); t = np.arange(n) / MSR
        return (np.sin(2 * np.pi * 1320 * t) + 0.5 * np.sin(2 * np.pi * 2640 * t)) * env(n, 0.002, 0.4) * 0.6
    if kind == "rimshot":  # ba-dum-tss
        buf = np.zeros(int(MSR * 1.3))
        place(buf, tabla("na") * 0.8, 0.0); place(buf, kick(), 0.18, 0.8)
        n = int(MSR * 0.9)
        cym = sosfilt(butter(2, 5000, "high", fs=MSR, output="sos"), np.random.uniform(-1, 1, n)) * env(n, 0.002, 0.3)
        place(buf, cym, 0.36, 0.9)
        return buf
    if kind == "sting":  # dun dun DUNNN
        buf = np.zeros(int(MSR * 2.0))
        for i, (f, d) in enumerate([(220, 0.25), (207.65, 0.25), (155.56, 1.3)]):
            n = int(MSR * d); t = np.arange(n) / MSR
            saw = sum(np.sin(2 * np.pi * f * h * t) / h for h in range(1, 9))
            place(buf, saw * env(n, 0.01, d * 0.8) * 0.45, i * 0.3)
            place(buf, kick(0.4), i * 0.3, 0.8)
        return buf
    if kind == "shimmer":
        buf = np.zeros(int(MSR * 1.6))
        for i, f in enumerate([1046, 1318, 1568, 2093, 2637, 3136]):
            n = int(MSR * 0.8); t = np.arange(n) / MSR
            place(buf, np.sin(2 * np.pi * f * t) * env(n, 0.005, 0.3) * 0.3, i * 0.08)
        return buf
    if kind == "hero":  # rising brass chord
        n = int(MSR * 1.4); t = np.arange(n) / MSR
        s = np.zeros(n)
        for f in (220, 277.18, 329.63, 440):
            s += sum(np.sin(2 * np.pi * f * h * t) / h for h in range(1, 7))
        e = np.minimum(1, t / 0.08) * np.exp(-np.maximum(0, t - 0.6) * 3)
        out = s * e * 0.18
        place(out, kick(), 0, 0.8)
        return out
    if kind == "drumroll":
        buf = np.zeros(int(MSR * 2.0))
        for i in range(24):
            place(buf, tabla("na" if i % 2 else "ti", 0.15), i * 0.05, 0.25 + i * 0.02)
        n = int(MSR * 1.2)
        cym = sosfilt(butter(2, 4500, "high", fs=MSR, output="sos"), np.random.uniform(-1, 1, n)) * env(n, 0.002, 0.45)
        place(buf, cym, 1.2, 0.8); place(buf, kick(), 1.2, 1.0)
        return buf
    if kind == "pop":
        n = int(MSR * 0.12); t = np.arange(n) / MSR
        f = 600 + 900 * t / t[-1]
        return np.sin(2 * np.pi * np.cumsum(f) / MSR) * env(n, 0.002, 0.04) * 0.5
    return np.zeros(10)


def mix(voice24, timing, out="build"):
    from scipy.signal import resample_poly
    v = resample_poly(voice24, MSR, SR)
    dur = len(v) / MSR
    m = music(dur)
    # duck music under voice
    hop = 1024
    e = np.array([np.sqrt(np.mean(v[i:i + hop] ** 2)) for i in range(0, len(v), hop)])
    e = np.convolve(e > 0.01, np.ones(12) / 12, mode="same")
    duck = np.repeat(1 - 0.7 * e, hop)[:len(m)]
    m = m * duck * 0.45
    fx = np.zeros(len(v) + MSR * 3)
    for sc in timing:
        kind = SCENES_BY_ID[sc["id"]].get("sfx")
        at = sc["start"] - (1.4 if kind == "drumroll" else 0.15)
        place(fx, sfx(kind), max(0, at), 0.9 if kind in ("rimshot", "drumroll") else 0.7)
        if SCENES_BY_ID[sc["id"]].get("tail"):
            place(fx, sfx("rimshot"), sc["lines"][-1]["end"] + 0.05, 0.9)
        for k, _ in enumerate(SCENES_BY_ID[sc["id"]].get("emoji", [])):
            place(fx, sfx("pop"), sc["start"] + 0.5 + k * 0.6, 0.5)
    total = v * 1.0 + m + fx[:len(v)]
    total = total / (np.abs(total).max() + 1e-9) * 0.95
    sf.write(f"{out}/mix.wav", total, MSR)


if __name__ == "__main__":
    import os
    from episode import SCENES
    SCENES_BY_ID = {s["id"]: s for s in SCENES}
    B = "build" if LANG == "en" else f"build_{LANG}"
    os.makedirs(B, exist_ok=True)
    if LANG != "en":
        import lines_i18n
        L = {"te": lines_i18n.TE, "hi": lines_i18n.HI}[LANG]
        SCENES = [dict(s, lines=L[s["id"]]) for s in SCENES]
    voice, timing = tts_episode(SCENES, B)
    shapes, energy = visemes(voice)
    json.dump({"shapes": shapes, "energy": energy}, open(f"{B}/visemes.json", "w"))
    mix(voice, timing, B)
    print("duration", len(voice) / SR)
