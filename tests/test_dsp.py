# -*- coding: utf-8 -*-
"""Testes offline do motor de áudio (sem placa de som).  Uso:  python tests/test_dsp.py"""
import os
import sys
import time

import numpy as np
from scipy import signal

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from dsp import BLOCK, DEFAULTS, VoiceEngine, db2lin, eq_curve, lin2db, sanitize  # noqa: E402
from presets import PRESETS, preset_params  # noqa: E402

SR = 48000


def rms_db(x):
    return float(lin2db(np.sqrt(np.mean(np.square(x)) + 1e-20)))


def synth_voice(dur=8.0, sr=SR, seed=1, noise_db=-56.0, sib=True):
    """Voz sintética: fonte glotal + formantes, sílabas, sibilantes e ruído de fundo."""
    rng = np.random.default_rng(seed)
    n = int(dur * sr)
    t = np.arange(n) / sr
    f0 = 118.0 * (1 + 0.07 * np.sin(2 * np.pi * 0.6 * t))
    ph = 2 * np.pi * np.cumsum(f0) / sr
    src = sum(np.sin(h * ph) / h for h in range(1, 40))
    y = np.zeros(n)
    for fc, bw in ((700, 90), (1220, 110), (2600, 160), (3300, 200)):
        lo, hi = fc - bw, fc + bw
        sos = signal.butter(2, [lo, hi], btype='band', fs=sr, output='sos')
        y += signal.sosfilt(sos, src)
    # envelope de sílabas com pausas
    syl = np.clip(np.sin(2 * np.pi * 2.2 * t) * 2.5, 0, 1)
    syl *= np.where((t % 4.0) > 3.0, 0.0, 1.0)  # pausa a cada 4 s
    y *= syl
    y *= db2lin(-21.0) / (np.sqrt(np.mean(y[syl > 0.9] ** 2)) + 1e-12)
    voiced = syl > 0.05
    sibmask = np.zeros(n)
    if sib:
        hp = signal.butter(4, 5000, 'highpass', fs=sr, output='sos')
        s = signal.sosfilt(hp, rng.standard_normal(n))
        for k in range(1, int(dur)):
            c = int((k * 1.0 + 0.45) * sr)
            if c + 3000 < n and (c / sr) % 4.0 < 2.9:
                sibmask[c:c + 3000] = np.hanning(3000)
        y += s * sibmask * db2lin(-16.0) / np.sqrt(np.mean(s ** 2))
    bg = rng.standard_normal(n) * db2lin(noise_db)
    pause = ((t % 4.0) > 3.4) & ((t % 4.0) < 3.95)
    return y + bg, voiced, sibmask > 0.2, pause


def run(engine, x, chunk=BLOCK):
    out = np.empty(len(x))
    for i in range(0, len(x) - chunk + 1, chunk):
        out[i:i + chunk] = engine.process(x[i:i + chunk])
    return out


def band_db(x, lo, hi, mask=None, sr=SR):
    sos = signal.butter(4, [lo, hi], 'bandpass', fs=sr, output='sos')
    y = signal.sosfilt(sos, x)
    return rms_db(y if mask is None else y[mask])


def test_eq_matches_design():
    p = preset_params('Dublador Pro')
    f = np.array([50, 120, 300, 1000, 3500, 11000])
    c = eq_curve(p, SR, f)
    assert c[0] < -6, 'HPF deve cortar 50 Hz'
    assert c[2] < -1.5, 'corte de lama em 300 Hz'
    assert c[4] > 2.0, 'presença em 3,5 kHz'
    assert c[5] > 2.0, 'ar em 11 kHz'
    print('  curva EQ(dB) @', f.tolist(), '->', np.round(c, 1).tolist())


def test_presets_stable_and_limited():
    x, voiced, sibm, noise_only = synth_voice(6.0)
    for name in PRESETS:
        e = VoiceEngine(SR, preset_params(name))
        y = run(e, x)
        assert np.all(np.isfinite(y)), name
        assert np.max(np.abs(y)) <= 1.0, name
        ceil = db2lin(preset_params(name)['lim_ceil'])
        assert np.max(np.abs(y)) <= ceil + 1e-6, (name, np.max(np.abs(y)), ceil)
        print('  %-30s pico %.1f dBFS  voz %.1f dBFS RMS' % (
            name, lin2db(np.max(np.abs(y))), rms_db(y[voiced])))


def test_dublador_levels_and_gate():
    x, voiced, sibm, noise_only = synth_voice(8.0)
    e = VoiceEngine(SR, preset_params('Dublador Pro'))
    y = run(e, x)
    v_in, v_out = rms_db(x[voiced]), rms_db(y[voiced])
    n_in, n_out = rms_db(x[noise_only]), rms_db(y[noise_only])
    print('  voz: %.1f -> %.1f dBFS | ruído de fundo: %.1f -> %.1f dBFS' % (v_in, v_out, n_in, n_out))
    assert -20 < v_out < -14, 'voz deve sair com nível de locução (-18 dBFS RMS)'
    assert n_out < n_in - 15, 'gate deve derrubar o ruído nas pausas'


def test_compressor_reduces_dynamics():
    x, voiced, _, _ = synth_voice(8.0, sib=False)
    # voz com variação de volume forte (frases altas e baixas)
    t = np.arange(len(x)) / SR
    x2 = x * (db2lin(-12) + (1 - db2lin(-12)) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.35 * t)))
    p = preset_params('Dublador Pro')
    p.update(agc_on=False, sat_amount=0.0, eq_on=False, deess_on=False)
    a = VoiceEngine(SR, dict(p, comp_on=False, comp_makeup=0.0))
    b = VoiceEngine(SR, p)
    ya, yb = run(a, x2), run(b, x2)

    def spread(y):
        w = SR // 20
        r = [rms_db(y[i:i + w]) for i in range(0, len(y) - w, w) if voiced[i:i + w].all()]
        return float(np.std(r))
    sa, sb = spread(ya), spread(yb)
    print('  oscilação de volume (desvio-padrão): %.1f dB sem compressor -> %.1f dB com compressor' % (sa, sb))
    assert sb < sa * 0.6


def test_deesser_cuts_sibilance():
    x, voiced, sibm, _ = synth_voice(8.0)
    p = preset_params('Dublador Pro')
    p.update(agc_on=False, comp_on=False, sat_amount=0.0, eq_on=False,
             out_gain=0.0, lim_on=False)
    off = run(VoiceEngine(SR, dict(p, deess_on=False)), x)
    on = run(VoiceEngine(SR, dict(p, deess_on=True)), x)
    a, b = band_db(off, 5000, 9000, sibm), band_db(on, 5000, 9000, sibm)
    print('  sibilância 5-9 kHz: %.1f -> %.1f dB' % (a, b))
    assert b < a - 3.0


def test_pitch():
    t = np.arange(SR * 2) / SR
    x = 0.3 * np.sin(2 * np.pi * 440 * t)
    for semi, want in ((12, 880), (-12, 220), (7, 440 * 2 ** (7 / 12))):
        p = dict(DEFAULTS, hpf_on=False, gate_on=False, comp_on=False, deess_on=False,
                 eq_on=False, lim_on=False, pitch_semi=semi, pitch_mix=100.0)
        y = run(VoiceEngine(SR, p), x)[SR // 2:]
        spec = np.abs(np.fft.rfft(y * np.hanning(len(y))))
        f = np.fft.rfftfreq(len(y), 1 / SR)
        got = f[np.argmax(spec)]
        print('  pitch %+d semitons: pico em %.1f Hz (esperado %.1f)' % (semi, got, want))
        assert abs(got - want) < want * 0.03


def test_denoiser():
    x, voiced, _, noise_only = synth_voice(10.0, noise_db=-48.0, sib=False)
    p = dict(DEFAULTS, hpf_on=True, gate_on=False, comp_on=False, deess_on=False, eq_on=False)
    off = run(VoiceEngine(SR, dict(p, nr_amount=0.0)), x)
    on = run(VoiceEngine(SR, dict(p, nr_amount=70.0)), x)
    lag = BLOCK
    on = np.concatenate((on[lag:], np.zeros(lag)))  # compensa a latência do NR
    # ignora os 2 primeiros segundos (rastreio do piso de ruído)
    sl = slice(2 * SR, None)
    nm = noise_only[sl]
    vm = voiced[sl]
    nr_db = rms_db(off[sl][nm]) - rms_db(on[sl][nm])
    v_chg = rms_db(on[sl][vm]) - rms_db(off[sl][vm])
    print('  redução de ruído: %.1f dB | variação da voz: %+.1f dB' % (nr_db, v_chg))
    assert nr_db > 6.0
    assert abs(v_chg) < 2.5


def test_fifo_constant_delay_no_dropouts():
    """Com blocos de tamanho qualquer a saída é a entrada só atrasada, sem buracos de silêncio."""
    rng = np.random.default_rng(3)
    x = rng.uniform(-0.5, 0.5, SR)
    for chunk in (480, 441, 1000, 333, 128, 256, 512, 1024):
        p = preset_params('Dublador Pro')
        p['bypass'] = True
        e = VoiceEngine(SR, p)
        n = (len(x) // chunk) * chunk   # run() só preenche blocos inteiros
        y = run(e, x, chunk)[:n]
        d = 0 if chunk % BLOCK == 0 else BLOCK - 1   # múltiplos de BLOCK: sem atraso extra
        assert np.array_equal(y[d:], x[:n - d]), 'chunk %d: saída não é a entrada atrasada de %d' % (chunk, d)
    print('  fila: sem buracos; atraso 0 (múltiplos de %d) ou fixo de %d amostras' % (BLOCK, BLOCK - 1))


def test_fifo_any_chunk_and_fuzz():
    x, *_ = synth_voice(3.0)
    for chunk in (480, 441, 1000, 256, 1024):
        e = VoiceEngine(SR, preset_params('Dublador Pro'))
        y = run(e, x, chunk)
        assert np.all(np.isfinite(y))
    rng = np.random.default_rng(7)
    e = VoiceEngine(SR, preset_params('Dublador Pro'))
    keys = [k for k, v in DEFAULTS.items() if not isinstance(v, bool)]
    for blk in range(0, 600):
        if blk % 5 == 0:  # parâmetros aleatórios mudando o tempo todo
            k = keys[rng.integers(len(keys))]
            base = DEFAULTS[k]
            e.set_params({k: base + rng.uniform(-1, 1) * max(abs(base), 10.0) * 0.8})
            for b in ('fx_on', 'deess_on', 'comp_on', 'gate_on', 'agc_on', 'eq_on', 'hpf_on'):
                if rng.random() < 0.05:
                    e.set_params({b: bool(rng.integers(2))})
        i = (blk * BLOCK) % (len(x) - BLOCK)
        y = e.process(x[i:i + BLOCK] * 4.0)
        assert np.all(np.isfinite(y)) and np.max(np.abs(y)) <= 1.0
    print('  fuzz de 600 blocos com parâmetros mudando: OK')


def test_speed_and_latency():
    x, *_ = synth_voice(4.0)
    heavy = preset_params('Dublador Pro')
    heavy.update(nr_amount=60.0, pitch_semi=-4.0, chorus_mix=50.0, flanger_mix=40.0,
                 robot_mix=30.0, radio_mix=40.0, dist_amt=20.0, echo_mix=30.0,
                 reverb_mix=40.0)
    for label, p in (('Dublador Pro', preset_params('Dublador Pro')),
                     ('TUDO ligado', heavy)):
        e = VoiceEngine(SR, p)
        run(e, x[:SR])  # aquecimento
        t0 = time.perf_counter()
        run(e, x)
        dt = time.perf_counter() - t0
        per_block = dt / (len(x) // BLOCK) * 1000.0
        budget = BLOCK / SR * 1000.0
        print('  %-14s %.2f ms por bloco de %.2f ms  (%.0f%% da CPU de um núcleo)' % (
            label, per_block, budget, 100 * per_block / budget))
        assert per_block < budget * 0.9
    # latência de grupo (impulso)
    imp = np.zeros(SR // 2)
    imp[1000] = 0.5
    p = dict(DEFAULTS, gate_on=False, hpf_on=False, eq_on=False, lim_on=False)
    y = run(VoiceEngine(SR, p), imp)
    print('  latência da cadeia neutra: %d amostras' % (int(np.argmax(np.abs(y))) - 1000))


def test_sanitize():
    p = sanitize({'comp_ratio': '4', 'nao_existe': 1, 'gate_on': 0})
    assert p['comp_ratio'] == 4.0 and p['gate_on'] is False and 'nao_existe' not in p


if __name__ == '__main__':
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_')]
    fails = 0
    for t in tests:
        print(t.__name__)
        try:
            t()
            print('  OK')
        except AssertionError as ex:
            fails += 1
            print('  FALHOU:', ex)
    print('\n%d teste(s), %d falha(s)' % (len(tests), fails))
    sys.exit(1 if fails else 0)
