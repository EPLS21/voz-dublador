# -*- coding: utf-8 -*-
"""
dsp.py - motor de áudio em tempo real do Voz Dublador.

Cadeia de voz (mono, blocos internos de BLOCK amostras):

  ganho de entrada -> HPF -> redução de ruído -> gate -> nivelador (AGC)
  -> EQ 6 bandas -> de-esser -> compressor -> saturação -> efeitos
  -> volume de saída -> limitador

Depende apenas de numpy e scipy. Não usa nenhuma biblioteca de áudio, então
pode ser testado offline (veja tests/test_dsp.py).
"""
import math

import numpy as np
from scipy import signal

BLOCK = 256  # tamanho interno de processamento (amostras)
_IDX = np.arange(BLOCK, dtype=np.float64)
_IDXI = np.arange(BLOCK, dtype=np.int64)

# --------------------------------------------------------------------------
# Parâmetros (valores neutros). Os presets em presets.py sobrescrevem estes.
# --------------------------------------------------------------------------
DEFAULTS = {
    # gerais
    'bypass': False, 'mute': False, 'fx_on': True,
    'in_gain': 0.0, 'out_gain': 0.0,
    # filtro passa-altas
    'hpf_on': True, 'hpf_freq': 90.0,
    # redução de ruído (espectral) e gate
    'nr_amount': 0.0,
    'gate_on': True, 'gate_thr': -50.0, 'gate_range': -30.0,
    'gate_hold': 120.0, 'gate_release': 180.0,
    # nivelador automático
    'agc_on': False, 'agc_target': -22.0,
    # equalizador (6 bandas: grave, lama, médios, presença, brilho, ar)
    'eq_on': True,
    'eq1_f': 120.0, 'eq1_g': 0.0,
    'eq2_f': 300.0, 'eq2_g': 0.0,
    'eq3_f': 1000.0, 'eq3_g': 0.0,
    'eq4_f': 3500.0, 'eq4_g': 0.0,
    'eq5_f': 5500.0, 'eq5_g': 0.0,
    'eq6_f': 11000.0, 'eq6_g': 0.0,
    # de-esser
    'deess_on': False, 'deess_freq': 6500.0, 'deess_thr': -34.0, 'deess_max': 8.0,
    # compressor
    'comp_on': False, 'comp_thr': -26.0, 'comp_ratio': 3.0, 'comp_attack': 6.0,
    'comp_release': 140.0, 'comp_knee': 8.0, 'comp_makeup': 0.0,
    # saturação
    'sat_amount': 0.0,
    # efeitos
    'pitch_semi': 0.0, 'pitch_mix': 100.0,
    'chorus_mix': 0.0, 'chorus_rate': 0.8, 'chorus_depth': 50.0,
    'flanger_mix': 0.0, 'flanger_rate': 0.3, 'flanger_depth': 60.0,
    'robot_mix': 0.0, 'robot_freq': 55.0,
    'radio_mix': 0.0,
    'dist_amt': 0.0,
    'echo_mix': 0.0, 'echo_time': 280.0, 'echo_fb': 35.0,
    'reverb_mix': 0.0, 'reverb_size': 55.0, 'reverb_damp': 50.0,
    # limitador
    'lim_on': True, 'lim_ceil': -1.0,
}

EQ_TYPES = ['lowshelf', 'peaking', 'peaking', 'peaking', 'peaking', 'highshelf']
EQ_Q = [0.7071, 1.0, 1.0, 0.9, 0.9, 0.7071]
EQ_NAMES = ['Graves (corpo)', 'Lama', 'Médios / nasal', 'Presença', 'Brilho', 'Ar']
HPF_Q = (0.5412, 1.3066)  # Butterworth de 4ª ordem (24 dB/oitava)


def sanitize(params):
    """Mescla com DEFAULTS, ignora chaves desconhecidas e converte tipos."""
    out = dict(DEFAULTS)
    for k, v in (params or {}).items():
        if k in DEFAULTS:
            try:
                out[k] = bool(v) if isinstance(DEFAULTS[k], bool) else float(v)
            except (TypeError, ValueError):
                pass
    return out


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------
def db2lin(db):
    return 10.0 ** (db / 20.0)


def lin2db(x):
    return 20.0 * np.log10(np.maximum(x, 1e-10))


def tc_coef(ms, rate):
    """Coeficiente de suavização de 1 polo para um tempo em ms."""
    if ms <= 0.0:
        return 0.0
    return math.exp(-1.0 / (ms * 0.001 * rate))


def sub_rms(x, sub):
    r = x.reshape(-1, sub)
    return np.sqrt(np.mean(r * r, axis=1) + 1e-20)


def interp_gain(prev, vals, sub, n=BLOCK):
    """Ganho por amostra interpolando linearmente entre centros de sub-blocos."""
    k = len(vals)
    xp = np.empty(k + 1)
    xp[0] = -0.5 * sub
    xp[1:] = (np.arange(k) + 0.5) * sub
    fp = np.empty(k + 1)
    fp[0] = prev
    fp[1:] = vals
    return np.interp(_IDX[:n], xp, fp)


def soft_clip(x, ceil):
    """Saturação suave só acima de 85% do teto (guarda final do limitador)."""
    t = 0.85 * ceil
    ax = np.abs(x)
    m = ax > t
    if not m.any():
        return x
    y = x.copy()
    d = (ax[m] - t) / (ceil - t)
    y[m] = np.sign(x[m]) * (t + (ceil - t) * np.tanh(d))
    return y


def biquad(kind, fs, f0, q=0.7071, gain_db=0.0):
    """Coeficientes SOS [b0 b1 b2 1 a1 a2] (Audio EQ Cookbook, R. Bristow-Johnson)."""
    f0 = float(min(max(f0, 10.0), fs * 0.45))
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / fs
    cw, sw = math.cos(w0), math.sin(w0)
    alpha = sw / (2.0 * q)
    if kind == 'lowpass':
        b0, b1, b2 = (1 - cw) / 2, 1 - cw, (1 - cw) / 2
        a0, a1, a2 = 1 + alpha, -2 * cw, 1 - alpha
    elif kind == 'highpass':
        b0, b1, b2 = (1 + cw) / 2, -(1 + cw), (1 + cw) / 2
        a0, a1, a2 = 1 + alpha, -2 * cw, 1 - alpha
    elif kind == 'bandpass':  # ganho 0 dB no centro
        b0, b1, b2 = alpha, 0.0, -alpha
        a0, a1, a2 = 1 + alpha, -2 * cw, 1 - alpha
    elif kind == 'peaking':
        b0, b1, b2 = 1 + alpha * A, -2 * cw, 1 - alpha * A
        a0, a1, a2 = 1 + alpha / A, -2 * cw, 1 - alpha / A
    elif kind == 'lowshelf':
        s = 2.0 * math.sqrt(A) * alpha
        b0 = A * ((A + 1) - (A - 1) * cw + s)
        b1 = 2 * A * ((A - 1) - (A + 1) * cw)
        b2 = A * ((A + 1) - (A - 1) * cw - s)
        a0 = (A + 1) + (A - 1) * cw + s
        a1 = -2 * ((A - 1) + (A + 1) * cw)
        a2 = (A + 1) + (A - 1) * cw - s
    elif kind == 'highshelf':
        s = 2.0 * math.sqrt(A) * alpha
        b0 = A * ((A + 1) + (A - 1) * cw + s)
        b1 = -2 * A * ((A - 1) + (A + 1) * cw)
        b2 = A * ((A + 1) + (A - 1) * cw - s)
        a0 = (A + 1) - (A - 1) * cw + s
        a1 = 2 * ((A - 1) - (A + 1) * cw)
        a2 = (A + 1) - (A - 1) * cw - s
    else:
        raise ValueError(kind)
    return np.array([b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0])


def hpf_sos(fs, f):
    return [biquad('highpass', fs, f, HPF_Q[0]), biquad('highpass', fs, f, HPF_Q[1])]


def eq_sos(p, fs):
    return [biquad(EQ_TYPES[i], fs, p['eq%d_f' % (i + 1)], EQ_Q[i], p['eq%d_g' % (i + 1)])
            for i in range(6)]


def eq_curve(params, fs, freqs):
    """Resposta em dB do HPF + EQ (usada para desenhar a curva na interface)."""
    p = sanitize(params)
    rows = []
    if p['hpf_on']:
        rows += hpf_sos(fs, p['hpf_freq'])
    if p['eq_on']:
        rows += eq_sos(p, fs)
    if not rows:
        return np.zeros(len(freqs))
    _, h = signal.sosfreqz(np.array(rows), worN=np.asarray(freqs), fs=fs)
    return 20.0 * np.log10(np.maximum(np.abs(h), 1e-6))


class SosFilter:
    """Cascata de biquads com estado (processamento em blocos)."""

    def __init__(self, rows):
        self.sos = None
        self.zi = None
        self.set(rows)

    def set(self, rows):
        sos = np.atleast_2d(np.asarray(rows, dtype=np.float64))
        if self.sos is None or self.sos.shape != sos.shape:
            self.zi = np.zeros((sos.shape[0], 2))
        self.sos = sos

    def reset(self):
        self.zi = np.zeros((self.sos.shape[0], 2))

    def process(self, x):
        y, self.zi = signal.sosfilt(self.sos, x, zi=self.zi)
        return y


# --------------------------------------------------------------------------
# Redução de ruído espectral (STFT 512 / hop 256, janela raiz-de-Hann)
# --------------------------------------------------------------------------
class Denoiser:
    N = 2 * BLOCK

    def __init__(self, sr):
        self.sr = sr
        self.win = np.sqrt(0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(self.N) / self.N))
        self.nb = self.N // 2 + 1
        self.leak = 10.0 ** (3.0 / 10.0 / (sr / BLOCK))  # estimativa sobe ~3 dB/s
        self.profile = None
        self.reset()

    def reset(self):
        self.prev = np.zeros(BLOCK)
        self.tail = np.zeros(BLOCK)
        self.noise = None
        self.ps = None
        self.gs = np.ones(self.nb)
        self.cal_left = 0
        self.cal_acc = np.zeros(self.nb)
        self.cal_n = 0

    def calibrate(self, seconds=2.0):
        self.cal_left = max(1, int(seconds * self.sr / BLOCK))
        self.cal_acc = np.zeros(self.nb)
        self.cal_n = 0

    def clear_profile(self):
        self.profile = None

    @property
    def calibrating(self):
        return self.cal_left > 0

    def process(self, x, amount):
        cal = self.cal_left > 0
        if amount <= 0.0 and not cal:
            self.prev = x.copy()
            self.tail[:] = 0.0
            return x
        frame = np.concatenate((self.prev, x)) * self.win
        self.prev = x.copy()
        X = np.fft.rfft(frame)
        P = X.real ** 2 + X.imag ** 2
        if self.noise is None:
            self.noise = P + 1e-12
            self.ps = P.copy()
        self.ps = 0.7 * self.ps + 0.3 * P
        self.noise = np.minimum(self.ps, self.noise * self.leak) + 1e-14
        if cal:
            self.cal_acc += P
            self.cal_n += 1
            self.cal_left -= 1
            if self.cal_left == 0 and self.cal_n > 0:
                self.profile = self.cal_acc / self.cal_n
        if amount <= 0.0:
            self.tail[:] = 0.0
            return x
        n_est = self.noise * 2.0  # compensa o viés baixo do rastreio de mínimo
        if self.profile is not None:
            n_est = np.maximum(n_est, self.profile)
        mag = np.sqrt(P)
        nm = np.sqrt(n_est)
        alpha = 1.0 + 2.0 * amount
        g = 1.0 - alpha * nm / (mag + 1e-12)
        floor = 10.0 ** (-(6.0 + 24.0 * amount) / 20.0)
        g = np.clip(g, floor, 1.0)
        gp = np.pad(g, 1, mode='edge')
        g = 0.25 * gp[:-2] + 0.5 * gp[1:-1] + 0.25 * gp[2:]
        self.gs = np.where(g > self.gs, 0.4 * self.gs + 0.6 * g, 0.85 * self.gs + 0.15 * g)
        y = np.fft.irfft(X * self.gs, self.N) * self.win
        out = self.tail + y[:BLOCK]
        self.tail = y[BLOCK:].copy()
        return out


# --------------------------------------------------------------------------
# Dinâmica
# --------------------------------------------------------------------------
class Gate:
    SUB = 64

    def __init__(self, sr):
        self.rate = sr / self.SUB
        self.reset()

    def reset(self):
        self.gain_db = 0.0
        self.open = True
        self.hold = 0
        self.prev = 1.0

    def process(self, x, p):
        if not p['gate_on']:
            self.reset()
            return x, True
        lvl = lin2db(sub_rms(x, self.SUB))
        thr, rng = p['gate_thr'], min(p['gate_range'], 0.0)
        att = tc_coef(1.5, self.rate)
        rel = tc_coef(p['gate_release'], self.rate)
        hold_n = int(round(p['gate_hold'] * 0.001 * self.rate))
        g = self.gain_db
        out = np.empty(len(lvl))
        for i, l in enumerate(lvl):
            if l > thr:
                self.open = True
                self.hold = hold_n
            elif self.hold > 0:
                self.hold -= 1
            elif l < thr - 4.0:
                self.open = False
            tgt = 0.0 if self.open else rng
            c = att if tgt > g else rel
            g = c * g + (1.0 - c) * tgt
            out[i] = g
        self.gain_db = g
        lin = 10.0 ** (out / 20.0)
        gl = interp_gain(self.prev, lin, self.SUB)
        self.prev = lin[-1]
        return x * gl, self.open


class AGC:
    """Nivelador lento: aproxima a voz de um nível-alvo, sem subir o ruído."""

    def __init__(self, sr):
        self.rate = sr / BLOCK
        self.gain_db = 0.0

    def reset(self):
        self.gain_db = 0.0

    def process(self, x, p, gate_open):
        if not p['agc_on']:
            self.gain_db = 0.0
            return x
        lvl = float(lin2db(math.sqrt(float(np.mean(x * x)) + 1e-20)))
        g0 = self.gain_db
        if gate_open and lvl > max(p['gate_thr'], -60.0):
            desired = min(max(p['agc_target'] - lvl, -12.0), 18.0)
            c = tc_coef(250.0, self.rate) if desired < g0 else tc_coef(1500.0, self.rate)
            g1 = c * g0 + (1.0 - c) * desired
        else:
            g1 = g0
        self.gain_db = g1
        ramp = 10.0 ** (np.linspace(g0, g1, BLOCK) / 20.0)
        return x * ramp


class EQ:
    def __init__(self, sr):
        self.sr = sr
        self.f = SosFilter(eq_sos(DEFAULTS, sr))

    def update(self, p):
        self.f.set(eq_sos(p, self.sr))

    def reset(self):
        self.f.reset()

    def process(self, x, p):
        return self.f.process(x) if p['eq_on'] else x


class DeEsser:
    """De-esser em banda: um 'sino' de redução centrado em deess_freq que só age
    quando a energia da faixa passa do limiar."""
    SUB = 64
    Q = 1.1

    def __init__(self, sr):
        self.sr = sr
        self.rate = sr / self.SUB
        self.hp = SosFilter([biquad('bandpass', sr, 6500.0, self.Q)])
        self.reset_state()

    def reset_state(self):
        self.red = 0.0
        self.prev = 1.0
        self.last_gr = 0.0

    def reset(self):
        self.hp.reset()
        self.reset_state()

    def update(self, p):
        self.hp.set([biquad('bandpass', self.sr, p['deess_freq'], self.Q)])

    def process(self, x, p):
        if not p['deess_on']:
            self.reset_state()
            return x
        hi = self.hp.process(x)
        lvl = lin2db(sub_rms(hi, self.SUB))
        over = np.maximum(lvl - p['deess_thr'], 0.0)
        tgt = -np.minimum(over * 0.75, max(p['deess_max'], 0.0))  # razão 4:1
        att = tc_coef(1.0, self.rate)
        rel = tc_coef(40.0, self.rate)
        r = self.red
        out = np.empty(len(tgt))
        for i, t in enumerate(tgt):
            c = att if t < r else rel
            r = c * r + (1.0 - c) * t
            out[i] = r
        self.red = r
        self.last_gr = float(out.min())
        gains = 10.0 ** (out / 20.0)
        gl = interp_gain(self.prev, gains, self.SUB)
        self.prev = gains[-1]
        return x - (1.0 - gl) * hi


class Compressor:
    SUB = 64

    def __init__(self, sr):
        self.rate = sr / self.SUB
        self.reset()

    def reset(self):
        self.red = 0.0
        self.prev = 1.0
        self.last_gr = 0.0

    def process(self, x, p):
        if not p['comp_on']:
            self.reset()
            return x
        lvl = lin2db(sub_rms(x, self.SUB) * 1.4142)
        over = lvl - p['comp_thr']
        slope = 1.0 / max(p['comp_ratio'], 1.0) - 1.0
        knee = max(p['comp_knee'], 0.0)
        if knee > 0.01:
            tgt = np.where(over <= -knee / 2.0, 0.0,
                           np.where(over >= knee / 2.0, slope * over,
                                    slope * (over + knee / 2.0) ** 2 / (2.0 * knee)))
        else:
            tgt = np.where(over > 0.0, slope * over, 0.0)
        att = tc_coef(p['comp_attack'], self.rate)
        rel = tc_coef(p['comp_release'], self.rate)
        r = self.red
        out = np.empty(len(tgt))
        for i, t in enumerate(tgt):
            c = att if t < r else rel
            r = c * r + (1.0 - c) * t
            out[i] = r
        self.red = r
        self.last_gr = float(out.min())
        gains = 10.0 ** ((out + p['comp_makeup']) / 20.0)
        gl = interp_gain(self.prev, gains, self.SUB)
        self.prev = gains[-1]
        return x * gl


def saturate(x, amount):
    if amount <= 0.0:
        return x
    d = 1.0 + 3.0 * amount
    return (1.0 - amount) * x + amount * np.tanh(d * x) / d


class Limiter:
    SUB = 32

    def __init__(self, sr):
        self.rate = sr / self.SUB
        self.reset()

    def reset(self):
        self.g = 1.0
        self.last_g = 1.0

    def process(self, x, p):
        ceil = db2lin(min(p['lim_ceil'], 0.0))
        if p['lim_on']:
            pk = np.max(np.abs(x.reshape(-1, self.SUB)), axis=1)
            need = np.minimum(1.0, ceil / np.maximum(pk, 1e-9))
            rel = tc_coef(90.0, self.rate)
            g = self.g
            gs = np.empty(len(need))
            for i, nd in enumerate(need):
                if nd < g:
                    g = nd
                else:
                    g = rel * g + (1.0 - rel) * nd
                    if g > nd:
                        g = nd
                gs[i] = g
            self.g = g
            k = len(gs)
            knots = np.empty(k + 1)
            knots[0] = min(self.last_g, gs[0])
            knots[1:k] = np.minimum(gs[:-1], gs[1:])
            knots[k] = gs[-1]
            self.last_g = gs[-1]
            gl = np.interp(_IDX, np.arange(k + 1) * self.SUB, knots)
            x = x * gl
        return np.clip(soft_clip(x, ceil), -1.0, 1.0)


# --------------------------------------------------------------------------
# Efeitos
# --------------------------------------------------------------------------
class PitchShifter:
    """Pitch shift granular de dois pontos (delay modulado com crossfade)."""

    def __init__(self, sr):
        self.W = int(0.045 * sr)
        self.L = self.W + 2 * BLOCK
        self.reset()

    def reset(self):
        self.buf = np.zeros(self.L)
        self.wp = 0
        self.phase = 0.0

    def process(self, x, semi, mix):
        r = 2.0 ** (semi / 12.0)
        inc = (1.0 - r) / self.W
        self.buf[(self.wp + _IDXI) % self.L] = x
        ph0 = (self.phase + (_IDX + 1.0) * inc) % 1.0
        wet = np.zeros(BLOCK)
        for ph in (ph0, (ph0 + 0.5) % 1.0):
            pos = self.wp + _IDX - ph * self.W
            i0 = np.floor(pos).astype(np.int64)
            fr = pos - i0
            v = self.buf[i0 % self.L] * (1.0 - fr) + self.buf[(i0 + 1) % self.L] * fr
            wet += v * np.sin(np.pi * ph) ** 2
        self.phase = float(ph0[-1])
        self.wp = (self.wp + BLOCK) % self.L
        return x * (1.0 - mix) + wet * mix


class ModDelay:
    """Delay modulado por LFO (base do chorus e do flanger)."""

    def __init__(self, sr, max_ms=45.0):
        self.sr = sr
        self.L = int(sr * max_ms / 1000.0) + 2 * BLOCK
        self.reset()

    def reset(self):
        self.buf = np.zeros(self.L)
        self.wp = 0
        self.ph = 0.0

    def process(self, x, base_ms, depth_ms, rate, voices, mix):
        self.buf[(self.wp + _IDXI) % self.L] = x
        wet = np.zeros(BLOCK)
        for v in range(voices):
            lfo = np.sin(2.0 * np.pi * (self.ph + v / voices + rate * _IDX / self.sr))
            d = (base_ms + depth_ms * lfo) * self.sr / 1000.0
            pos = self.wp + _IDX - d
            i0 = np.floor(pos).astype(np.int64)
            fr = pos - i0
            wet += self.buf[i0 % self.L] * (1.0 - fr) + self.buf[(i0 + 1) % self.L] * fr
        wet /= voices
        self.ph = (self.ph + rate * BLOCK / self.sr) % 1.0
        self.wp = (self.wp + BLOCK) % self.L
        return x * (1.0 - 0.5 * mix) + wet * (0.5 * mix)


class RingMod:
    def __init__(self, sr):
        self.sr = sr
        self.ph = 0.0

    def reset(self):
        self.ph = 0.0

    def process(self, x, freq, mix):
        ph = self.ph + freq / self.sr * (_IDX + 1.0)
        self.ph = float(ph[-1] % 1.0)
        car = np.sin(2.0 * np.pi * ph)
        return x * (1.0 - mix) + x * car * mix


class Radio:
    """Rádio / telefone / megafone: banda 380 Hz - 3,3 kHz + saturação."""

    def __init__(self, sr):
        self.f = SosFilter([biquad('highpass', sr, 380.0, 0.7071),
                            biquad('highpass', sr, 380.0, 0.7071),
                            biquad('lowpass', sr, 3300.0, 0.7071),
                            biquad('lowpass', sr, 3300.0, 0.7071)])

    def reset(self):
        self.f.reset()

    def process(self, x, mix):
        y = self.f.process(x)
        y = np.tanh(2.2 * y) / 2.2 * 2.2
        return x * (1.0 - mix) + y * mix


def distort(x, amt):
    drive = 1.0 + 30.0 * amt
    y = np.tanh(drive * x) / (1.0 + 2.5 * amt)
    return x * (1.0 - min(1.0, amt * 3.0)) + y * min(1.0, amt * 3.0)


class Echo:
    def __init__(self, sr):
        self.sr = sr
        self.M = int(sr * 1.05) + 2 * BLOCK
        self.a = math.exp(-2.0 * math.pi * 3500.0 / sr)
        self.reset()

    def reset(self):
        self.buf = np.zeros(self.M)
        self.wp = 0
        self.zi = np.zeros(1)

    def process(self, x, time_ms, fb, mix):
        D = max(int(time_ms * self.sr / 1000.0), BLOCK)
        wet = self.buf[(self.wp - D + _IDXI) % self.M]
        lp, self.zi = signal.lfilter([1.0 - self.a], [1.0, -self.a], wet, zi=self.zi)
        self.buf[(self.wp + _IDXI) % self.M] = x + fb * lp
        self.wp = (self.wp + BLOCK) % self.M
        return x + mix * wet


class Reverb:
    """Reverb estilo Freeverb (8 combs + 4 allpass), mono."""
    COMB = [1116, 1188, 1277, 1356, 1422, 1491, 1557, 1617]
    AP = [556, 441, 341, 225]
    WET_GAIN = 0.05

    def __init__(self, sr):
        sc = sr / 44100.0
        self.cd = [max(int(t * sc), BLOCK) for t in self.COMB]
        self.ad = [max(int(t * sc), BLOCK) for t in self.AP]
        self.reset()

    def reset(self):
        self.cbuf = [np.zeros(d) for d in self.cd]
        self.cptr = [0] * len(self.cd)
        self.czi = [np.zeros(1) for _ in self.cd]
        self.abuf = [np.zeros(d) for d in self.ad]
        self.aptr = [0] * len(self.ad)

    def process(self, x, size, damp, mix):
        fb = 0.70 + 0.28 * size
        d = damp * 0.4
        acc = np.zeros(BLOCK)
        for i, D in enumerate(self.cd):
            idx = (self.cptr[i] + _IDXI) % D
            out = self.cbuf[i][idx]
            filt, self.czi[i] = signal.lfilter([1.0 - d], [1.0, -d], out, zi=self.czi[i])
            self.cbuf[i][idx] = x + filt * fb
            self.cptr[i] = (self.cptr[i] + BLOCK) % D
            acc += out
        for j, D in enumerate(self.ad):
            idx = (self.aptr[j] + _IDXI) % D
            bo = self.abuf[j][idx]
            y = -acc + bo
            self.abuf[j][idx] = acc + bo * 0.5
            self.aptr[j] = (self.aptr[j] + BLOCK) % D
            acc = y
        return x + mix * acc * self.WET_GAIN


# --------------------------------------------------------------------------
# Motor
# --------------------------------------------------------------------------
class VoiceEngine:
    def __init__(self, sr=48000, params=None):
        self.sr = int(sr)
        self.params = sanitize(params)
        self._applied = None
        self.hpf = SosFilter(hpf_sos(self.sr, 90.0))
        self.nr = Denoiser(self.sr)
        self.gate = Gate(self.sr)
        self.agc = AGC(self.sr)
        self.eq = EQ(self.sr)
        self.deess = DeEsser(self.sr)
        self.comp = Compressor(self.sr)
        self.lim = Limiter(self.sr)
        self.fx = {
            'pitch': PitchShifter(self.sr),
            'chorus': ModDelay(self.sr),
            'flanger': ModDelay(self.sr),
            'robot': RingMod(self.sr),
            'radio': Radio(self.sr),
            'echo': Echo(self.sr),
            'reverb': Reverb(self.sr),
        }
        self._fx_active = {}
        self._g = {'in': 1.0, 'out': 1.0}
        self._inbuf = np.zeros(0)
        self._outbuf = np.zeros(0)
        self._primed = False
        self._pk_in = 0.0
        self._pk_out = 0.0
        self._gate_open = True

    # ---- parâmetros -------------------------------------------------------
    def set_params(self, new):
        """Troca atômica: a thread de áudio só vê o dicionário novo inteiro."""
        merged = dict(self.params)
        merged.update(sanitize({**self.params, **new}))
        self.params = merged

    def _apply(self, p):
        self.hpf.set(hpf_sos(self.sr, p['hpf_freq']))
        self.eq.update(p)
        self.deess.update(p)
        self._applied = p

    def reset(self):
        for part in (self.hpf, self.nr, self.gate, self.agc, self.eq, self.deess,
                     self.comp, self.lim):
            part.reset()
        for e in self.fx.values():
            e.reset()
        self._fx_active = {}

    def start_calibration(self, seconds=2.0):
        self.nr.calibrate(seconds)

    def clear_noise_profile(self):
        self.nr.clear_profile()

    def latency_ms(self):
        """Latência extra aproximada introduzida pelo processamento ativo."""
        p = self.params
        extra = 0.0
        if p['nr_amount'] > 0:
            extra += BLOCK / self.sr * 1000.0
        if p['fx_on'] and abs(p['pitch_semi']) > 0.01 and p['pitch_mix'] > 0:
            extra += 22.0
        return extra

    def read_meters(self):
        """Lê (e zera) os picos acumulados desde a última leitura."""
        m = {
            'in_db': float(lin2db(self._pk_in)),
            'out_db': float(lin2db(self._pk_out)),
            'gr_db': float(self.comp.last_gr + self.deess.last_gr),
            'gate_open': bool(self._gate_open),
            'agc_db': float(self.agc.gain_db),
            'calibrating': self.nr.calibrating,
            'has_profile': self.nr.profile is not None,
        }
        self._pk_in = 0.0
        self._pk_out = 0.0
        return m

    # ---- processamento ----------------------------------------------------
    def process(self, x):
        """Processa um bloco de qualquer tamanho; devolve len(x) amostras."""
        x = np.asarray(x, dtype=np.float64)
        n = len(x)
        if n == BLOCK and len(self._inbuf) == 0 and len(self._outbuf) == 0:
            return self._process_block(x)
        self._inbuf = np.concatenate((self._inbuf, x))
        outs = []
        while len(self._inbuf) >= BLOCK:
            blk = self._inbuf[:BLOCK]
            self._inbuf = self._inbuf[BLOCK:]
            outs.append(self._process_block(blk))
        if outs:
            self._outbuf = np.concatenate([self._outbuf] + outs)
        if not self._primed and len(self._outbuf) < n:
            # Blocos que não são múltiplos de BLOCK: reserva BLOCK-1 amostras de silêncio na frente.
            # Assim a fila nunca mais fica sem saída (senão entraria silêncio no meio da voz
            # nas primeiras leituras). Latência fixa de ~5 ms; com múltiplos de BLOCK é zero.
            self._outbuf = np.concatenate((np.zeros(BLOCK - 1), self._outbuf))
            self._primed = True
        if len(self._outbuf) >= n:
            y = self._outbuf[:n]
            self._outbuf = self._outbuf[n:]
        else:
            y = np.concatenate((np.zeros(n - len(self._outbuf)), self._outbuf))
            self._outbuf = np.zeros(0)
        return y

    def _ramp(self, x, key, gain_db):
        g1 = 10.0 ** (gain_db / 20.0)
        g0 = self._g[key]
        self._g[key] = g1
        if g0 == g1:
            return x * g1
        return x * np.linspace(g0, g1, BLOCK)

    def _process_block(self, x):
        p = self.params
        if p is not self._applied:
            self._apply(p)
        self._pk_in = max(self._pk_in, float(np.max(np.abs(x))))
        if p['mute']:
            y = np.zeros(BLOCK)
        elif p['bypass']:
            y = x.copy()
        else:
            y = self._chain(x, p)
            if not np.all(np.isfinite(y)):
                self.reset()
                y = np.zeros(BLOCK)
        self._pk_out = max(self._pk_out, float(np.max(np.abs(y))))
        return y

    def _chain(self, x, p):
        x = self._ramp(x, 'in', p['in_gain'])
        if p['hpf_on']:
            x = self.hpf.process(x)
        x = self.nr.process(x, p['nr_amount'] / 100.0)
        x, self._gate_open = self.gate.process(x, p)
        x = self.agc.process(x, p, self._gate_open)
        x = self.eq.process(x, p)
        x = self.deess.process(x, p)
        x = self.comp.process(x, p)
        x = saturate(x, p['sat_amount'] / 100.0)
        x = self._effects(x, p)
        x = self._ramp(x, 'out', p['out_gain'])
        return self.lim.process(x, p)

    def _on(self, name, flag):
        was = self._fx_active.get(name, False)
        if was and not flag:
            self.fx[name].reset()
        self._fx_active[name] = flag
        return flag

    def _effects(self, x, p):
        fx_on = p['fx_on']
        f = self.fx
        if self._on('pitch', fx_on and abs(p['pitch_semi']) > 0.01 and p['pitch_mix'] > 0):
            x = f['pitch'].process(x, p['pitch_semi'], p['pitch_mix'] / 100.0)
        if self._on('chorus', fx_on and p['chorus_mix'] > 0):
            x = f['chorus'].process(x, 20.0, 8.0 * p['chorus_depth'] / 100.0,
                                    p['chorus_rate'], 2, p['chorus_mix'] / 100.0)
        if self._on('flanger', fx_on and p['flanger_mix'] > 0):
            x = f['flanger'].process(x, 3.0, 2.5 * p['flanger_depth'] / 100.0,
                                     p['flanger_rate'], 1, p['flanger_mix'] / 100.0)
        if self._on('robot', fx_on and p['robot_mix'] > 0):
            x = f['robot'].process(x, p['robot_freq'], p['robot_mix'] / 100.0)
        if self._on('radio', fx_on and p['radio_mix'] > 0):
            x = f['radio'].process(x, p['radio_mix'] / 100.0)
        if fx_on and p['dist_amt'] > 0:
            x = distort(x, p['dist_amt'] / 100.0)
        if self._on('echo', fx_on and p['echo_mix'] > 0):
            x = f['echo'].process(x, p['echo_time'], p['echo_fb'] / 100.0,
                                  p['echo_mix'] / 100.0)
        if self._on('reverb', fx_on and p['reverb_mix'] > 0):
            x = f['reverb'].process(x, p['reverb_size'] / 100.0,
                                    p['reverb_damp'] / 100.0, p['reverb_mix'] / 100.0)
        return x
