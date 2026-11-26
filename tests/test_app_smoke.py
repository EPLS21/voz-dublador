# -*- coding: utf-8 -*-
"""
Teste de fumaça da interface e do gerenciador de áudio SEM Tk e SEM placa de som.
Substitui tkinter e sounddevice por dublês e exercita: criação da janela, presets,
sliders, início/parada do áudio, callback de áudio e atualização dos medidores.
Uso:  python tests/test_app_smoke.py
"""
import os
import sys
import types

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))


# ---------------------------------------------------------------- dublê do tkinter
class W:
    def __init__(self, *a, **k):
        self.opts = dict(k)
        self._text = k.get('text', '')
        self._val = 0
        self.master = a[0] if a else None

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return lambda *a, **k: None

    def config(self, *a, **k):
        self.opts.update(k)
        if 'text' in k:
            self._text = k['text']
    configure = config

    def get(self, *a):
        return self._val

    def set(self, v):
        self._val = v

    def winfo_fpixels(self, *a):
        return 96.0

    def winfo_screenwidth(self):
        return 1920

    def winfo_screenheight(self):
        return 1080

    def create_rectangle(self, *a, **k):
        return 1
    create_line = create_oval = create_text = create_window = create_rectangle

    def after(self, *a, **k):
        return 1

    def mainloop(self):
        pass


class Var(W):
    def __init__(self, value=None, **k):
        super().__init__()
        self._val = value


class Combo(W):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._val = ''
        self.values = k.get('values', [])

    def config(self, *a, **k):
        if 'values' in k:
            self.values = k['values']
        super().config(*a, **k)
    configure = config


tk = types.ModuleType('tkinter')
for n in ('Tk', 'Frame', 'Label', 'Canvas', 'Scale', 'Checkbutton', 'LabelFrame', 'Text'):
    setattr(tk, n, type(n, (W,), {}))
tk.BooleanVar = Var
ttk = types.ModuleType('tkinter.ttk')
for n in ('Style', 'Notebook', 'Button', 'Scrollbar'):
    setattr(ttk, n, type(n, (W,), {}))
ttk.Combobox = Combo
mb = types.ModuleType('tkinter.messagebox')
mb.errors = []
mb.showerror = lambda *a, **k: mb.errors.append(a)
mb.showinfo = lambda *a, **k: None
mb.askyesno = lambda *a, **k: True
sdlg = types.ModuleType('tkinter.simpledialog')
sdlg.askstring = lambda *a, **k: 'Meu preset'
tk.ttk, tk.messagebox, tk.simpledialog = ttk, mb, sdlg
sys.modules.update({'tkinter': tk, 'tkinter.ttk': ttk, 'tkinter.messagebox': mb,
                    'tkinter.simpledialog': sdlg})


# ---------------------------------------------------------------- dublê do sounddevice
class FakeStream:
    def __init__(self, **kw):
        self.kw = kw
        self.latency = (0.01, 0.01)
        self.cpu_load = 0.07

    def start(self):
        pass

    def stop(self):
        pass

    def close(self):
        pass


sd = types.ModuleType('sounddevice')
HOST = [{'name': 'Windows WASAPI', 'devices': [0, 1, 2], 'default_input_device': 0,
         'default_output_device': 1},
        {'name': 'MME', 'devices': [3, 4], 'default_input_device': 3, 'default_output_device': 4}]
DEV = [
    {'name': 'Microfone (USB)', 'hostapi': 0, 'max_input_channels': 2, 'max_output_channels': 0,
     'default_samplerate': 48000.0},
    {'name': 'Fones (Realtek)', 'hostapi': 0, 'max_input_channels': 0, 'max_output_channels': 2,
     'default_samplerate': 48000.0},
    {'name': 'CABLE Input (VB-Audio Virtual Cable)', 'hostapi': 0, 'max_input_channels': 0,
     'max_output_channels': 2, 'default_samplerate': 48000.0},
    {'name': 'Microfone (USB)', 'hostapi': 1, 'max_input_channels': 2, 'max_output_channels': 0,
     'default_samplerate': 44100.0},
    {'name': 'Fones (Realtek)', 'hostapi': 1, 'max_input_channels': 0, 'max_output_channels': 2,
     'default_samplerate': 44100.0},
]
sd.query_hostapis = lambda i=None: HOST if i is None else HOST[i]
sd.query_devices = lambda i=None: DEV if i is None else DEV[i]
sd.Stream = sd.OutputStream = FakeStream
sd.WasapiSettings = lambda **k: ('wasapi', k)
sd._terminate = sd._initialize = lambda: None
sys.modules['sounddevice'] = sd

import audio_io  # noqa: E402
import voz_dublador as app_mod  # noqa: E402
from presets import PRESETS  # noqa: E402


def test_ring():
    r = audio_io.Ring(1000)
    r.write(np.arange(300, dtype=np.float32))
    assert np.array_equal(r.read(100), np.arange(100, dtype=np.float32))
    r.write(np.arange(900, dtype=np.float32))  # estoura -> descarta o antigo
    out = r.read(50)
    assert len(out) == 50 and np.all(np.isfinite(out))
    assert np.all(audio_io.Ring(100).read(64) == 0), 'underrun devolve silêncio'


def test_app_flow():
    app_mod.CFG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_cfg_test.json')
    if os.path.exists(app_mod.CFG_PATH):
        os.remove(app_mod.CFG_PATH)
    a = app_mod.App()
    # dispositivos escolhidos automaticamente
    assert a.api_cb.get() == 'Windows WASAPI', a.api_cb.get()
    assert 'CABLE Input' in a.out_cb.get(), a.out_cb.get()
    assert a.in_cb.get() == 'Microfone (USB)'
    # iniciar
    a._toggle_run()
    assert a.audio.running and not app_mod.messagebox.errors, app_mod.messagebox.errors
    # callback de áudio com microfone estéreo e saída estéreo
    t = np.arange(256) / 48000.0
    for _ in range(40):
        ind = (0.2 * np.sin(2 * np.pi * 200 * t))[:, None].repeat(2, axis=1).astype(np.float32)
        outd = np.zeros((256, 2), dtype=np.float32)
        a.audio._callback(ind, outd, 256, None, None)
        assert np.all(np.isfinite(outd)) and np.max(np.abs(outd)) <= 1.0
    assert a.audio.error is None, a.audio.error
    a._tick()
    # todos os presets + mexer em todos os sliders + atalhos
    for name in list(PRESETS):
        a._apply_preset(name)
        a.audio._callback(ind, outd, 256, None, None)
    for key, sl in a.sliders.items():
        for pos in (0, 500, 1000):
            sl.scale.set(pos)
            sl._silent = False
            sl._moved(pos)
        a.audio._callback(ind, outd, 256, None, None)
        assert np.all(np.isfinite(outd)), key
    for k in ('fx_on', 'bypass', 'mute'):
        a.hot_q.put(k)
    a._tick()
    a._save_preset()
    assert 'Meu preset' in a.cfg['user_presets']
    a._delete_preset()
    a._calibrate()
    a._on_api_change()  # troca de API reinicia o áudio
    a._close() if False else a._save_state()
    a._toggle_run()
    assert not a.audio.running
    os.remove(app_mod.CFG_PATH)
    print('  janela, presets, %d sliders, áudio e atalhos: OK' % len(a.sliders))


if __name__ == '__main__':
    fails = 0
    for fn in (test_ring, test_app_flow):
        print(fn.__name__)
        try:
            fn()
            print('  OK')
        except Exception:
            import traceback
            traceback.print_exc()
            fails += 1
    sys.exit(1 if fails else 0)
