# -*- coding: utf-8 -*-
"""Confere se o motor Java (android/.../Dsp.java) produz o mesmo áudio do dsp.py.

Uso:  python tools/android_parity.py          (precisa de javac)
Sai com código 1 se algum preset divergir além da tolerância.
"""
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))

from dsp import VoiceEngine  # noqa: E402
from presets import PRESETS, preset_params  # noqa: E402
from test_dsp import synth_voice  # noqa: E402

SR = 48000
CHUNK = 480          # tamanho "quebrado" de propósito: exercita a fila interna
TOL_DB = -80.0       # erro RMS relativo máximo (dB)


def main():
    if not shutil.which('javac'):
        print('javac não encontrado - teste de paridade ignorado')
        return 0
    tmp = tempfile.mkdtemp(prefix='parity_')
    src = os.path.join(ROOT, 'android', 'app', 'src', 'main', 'java', 'com', 'vozdublador', 'app')
    cls = os.path.join(tmp, 'cls')
    os.makedirs(cls)
    subprocess.check_call(['javac', '-encoding', 'UTF-8', '-d', cls,
                           os.path.join(src, 'Dsp.java'), os.path.join(src, 'Presets.java'),
                           os.path.join(src, 'PcmProcessor.java'), os.path.join(src, 'Codec.java'),
                           os.path.join(ROOT, 'android', 'parity', 'ParityMain.java'),
                           os.path.join(ROOT, 'android', 'parity', 'PcmTest.java')])
    x, *_ = synth_voice(dur=6.0, sr=SR)
    n = (len(x) // CHUNK) * CHUNK
    x = x[:n]
    x.astype('<f8').tofile(os.path.join(tmp, 'in.f64'))
    subprocess.check_call(['java', '-cp', cls, 'ParityMain', tmp, str(SR), str(CHUNK)])

    bad = 0
    for idx, name in enumerate(PRESETS):
        p = preset_params(name)
        eng = VoiceEngine(SR, p)
        if p['nr_amount'] > 0:
            eng.start_calibration(0.5)
        ref = np.empty(n)
        for i in range(0, n, CHUNK):
            ref[i:i + CHUNK] = eng.process(x[i:i + CHUNK])
        got = np.fromfile(os.path.join(tmp, 'out_%d.f64' % idx), dtype='<f8')
        err = got - ref
        rms_ref = np.sqrt(np.mean(ref ** 2)) + 1e-12
        rel_db = 20 * np.log10(np.sqrt(np.mean(err ** 2)) / rms_ref + 1e-15)
        ok = rel_db <= TOL_DB
        bad += 0 if ok else 1
        print('%-34s erro %7.1f dB  max|dif| %.2e  %s' % (name, rel_db, np.max(np.abs(err)), 'OK' if ok else 'DIVERGE'))
    print('RESULTADO:', 'tudo igual ao Python' if bad == 0 else '%d preset(s) divergem' % bad)
    print('--- ponte PCM do módulo (formatos, estéreo, Codec) ---')
    pcm = subprocess.call(['java', '-cp', cls, 'com.vozdublador.app.PcmTest'])
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if (bad or pcm) else 0


if __name__ == '__main__':
    sys.exit(main())
