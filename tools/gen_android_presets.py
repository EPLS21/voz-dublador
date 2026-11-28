# -*- coding: utf-8 -*-
"""Gera android/.../Presets.java a partir de dsp.DEFAULTS e presets.PRESETS.

Assim o app Android usa exatamente os mesmos parâmetros do PC.
Uso:  python tools/gen_android_presets.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dsp import DEFAULTS  # noqa: E402
from presets import PRESETS, DEFAULT_PRESET, preset_params  # noqa: E402

OUT = os.path.join(ROOT, 'android', 'app', 'src', 'main', 'java', 'com', 'vozdublador', 'app', 'Presets.java')


def num(v):
    if isinstance(v, bool):
        return '1.0' if v else '0.0'
    return repr(float(v))


def main():
    L = []
    L.append('package com.vozdublador.app;')
    L.append('')
    L.append('import java.util.Collections;')
    L.append('import java.util.HashMap;')
    L.append('import java.util.LinkedHashMap;')
    L.append('import java.util.Map;')
    L.append('')
    L.append('/** GERADO por tools/gen_android_presets.py a partir do dsp.py/presets.py. Não edite à mão. */')
    L.append('public final class Presets {')
    L.append('    private Presets() {}')
    L.append('')
    L.append('    public static final Map<String, Double> DEFAULTS;')
    L.append('    public static final Map<String, Map<String, Double>> PRESETS;')
    L.append('    public static final String DEFAULT_PRESET = "%s";' % DEFAULT_PRESET)
    L.append('')
    L.append('    static {')
    L.append('        HashMap<String, Double> d = new HashMap<>();')
    for k, v in DEFAULTS.items():
        L.append('        d.put("%s", %s);' % (k, num(v)))
    L.append('        DEFAULTS = Collections.unmodifiableMap(d);')
    L.append('        LinkedHashMap<String, Map<String, Double>> all = new LinkedHashMap<>();')
    for name in PRESETS:
        full = preset_params(name)
        L.append('        {')
        L.append('            HashMap<String, Double> p = new HashMap<>();')
        for k, v in full.items():
            L.append('            p.put("%s", %s);' % (k, num(v)))
        L.append('            all.put("%s", Collections.unmodifiableMap(p));' % name)
        L.append('        }')
    L.append('        PRESETS = Collections.unmodifiableMap(all);')
    L.append('    }')
    L.append('')
    L.append('    public static String[] names() { return PRESETS.keySet().toArray(new String[0]); }')
    L.append('')
    L.append('    public static Map<String, Double> get(String name) {')
    L.append('        Map<String, Double> m = PRESETS.get(name);')
    L.append('        return m != null ? m : PRESETS.get(DEFAULT_PRESET);')
    L.append('    }')
    L.append('}')
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(L) + '\n')
    print('gerado', OUT, len(PRESETS), 'presets')


if __name__ == '__main__':
    main()
