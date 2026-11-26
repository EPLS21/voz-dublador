# -*- coding: utf-8 -*-
"""
Voz Dublador - processador de voz em tempo real para Discord, jogos e streams.

Microfone -> cadeia de dublador (EQ, compressor, de-esser, gate, limitador) + efeitos
-> cabo virtual de áudio (VB-Cable) -> Discord / jogos usam o cabo como microfone.
"""
import json
import math
import os
import queue
import sys
import traceback

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

try:
    import numpy as np
    import scipy  # noqa: F401
except ImportError as _e:  # dependências ainda não instaladas
    _root = tk.Tk()
    _root.withdraw()
    messagebox.showerror('Voz Dublador', 'Faltam componentes do programa (%s).\n\n'
                                         'Rode o INSTALAR.bat e abra de novo.' % _e)
    sys.exit(1)

from dsp import DEFAULTS, EQ_NAMES, eq_curve, sanitize
from presets import DEFAULT_PRESET, PRESETS, preset_params

try:
    import audio_io
    AUDIO_ERR = None
except Exception as _ex:  # sounddevice / PortAudio ausente
    audio_io = None
    AUDIO_ERR = str(_ex)

APP_NAME = 'Voz Dublador'
VERSION = '1.0'

# ---- cores ----------------------------------------------------------------
BG = '#14161b'
PANEL = '#1c2027'
PANEL2 = '#252a34'
TROUGH = '#2f3542'
FG = '#e8eaf0'
MUTED = '#8d94a5'
ACCENT = '#3ddc97'
ACCENT2 = '#5aa9ff'
WARN = '#ffb84d'
RED = '#ff5c5c'

HELP_TEXT = """\
COMO USAR EM 5 PASSOS

1) Instale o VB-Cable (gratuito): vb-audio.com/Cable  (reinicie o PC depois).
   Ele cria um "microfone virtual": CABLE Output.

2) Aqui no programa escolha:
   - Microfone: o seu microfone real.
   - Saída: "CABLE Input (VB-Audio Virtual Cable)".
   Clique em INICIAR. Fale: a barra de Entrada deve ir até perto do amarelo.

3) No Discord > Configurações > Voz e vídeo:
   - Dispositivo de entrada: "CABLE Output (VB-Audio Virtual Cable)".
   - Desligue: Supressão de ruído, Cancelamento de eco, Controle de ganho
     automático e Sensibilidade automática (senão ele estraga a voz já tratada).
   - Perfil de entrada: Personalizado.

4) Jogos e outros apps: escolha o mesmo "CABLE Output" como microfone.

5) Para se ouvir: marque "Ouvir minha voz" e escolha seus fones.
   USE FONES, senão o microfone capta o som e dá microfonia.

TECLAS DE ATALHO (funcionam com o jogo aberto)
   F7 = efeitos ligar/desligar | F8 = voz original (bypass) | F9 = mutar

DICAS PARA SOAR COMO DUBLADOR
   - O programa melhora tom, nivelamento e brilho, mas não cria um microfone
     melhor: fale a 10-15 cm, de lado do microfone (evita "p" estourado).
   - Ajuste o ganho do microfone no Windows para a barra de Entrada passar
     de vez em quando de -12 dB (nunca no vermelho).
   - Barulho de ventilador/teclado: use "Calibrar" na Redução de ruído
     (2 s em silêncio) e suba a redução até ~40-60%.
   - Falhas/estalos de áudio: troque Latência para "Equilibrada" ou "Segura".
   - Sem sons? Troque a "API de áudio" (WASAPI <-> MME).
"""


def config_dir():
    base = os.environ.get('APPDATA') or os.path.join(os.path.expanduser('~'), '.config')
    d = os.path.join(base, 'VozDublador')
    os.makedirs(d, exist_ok=True)
    return d


CFG_PATH = os.path.join(config_dir(), 'config.json')


def load_cfg():
    try:
        with open(CFG_PATH, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def save_cfg(cfg):
    try:
        with open(CFG_PATH, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


# ---- especificação dos controles ------------------------------------------
def S(key, label, lo, hi, unit='', scale='lin', dec=0):
    return dict(key=key, label=label, lo=float(lo), hi=float(hi), unit=unit,
                scale=scale, dec=dec)


EQ_RANGES = [(60, 300), (150, 600), (500, 2000), (1500, 6000), (3500, 9000), (6000, 16000)]


class Slider(tk.Frame):
    """Rótulo + valor + barra. Faz o mapeamento (linear/log) e arredondamento."""

    def __init__(self, master, spec, value, command, px):
        super().__init__(master, bg=PANEL)
        self.spec = spec
        self.command = command
        self._silent = False
        top = tk.Frame(self, bg=PANEL)
        top.pack(fill='x')
        tk.Label(top, text=spec['label'], bg=PANEL, fg=FG, anchor='w').pack(side='left')
        self.val = tk.Label(top, text='', bg=PANEL, fg=ACCENT, anchor='e')
        self.val.pack(side='right')
        self.scale = tk.Scale(self, from_=0, to=1000, orient='horizontal', showvalue=0,
                              command=self._moved, bg=PANEL, troughcolor=TROUGH,
                              highlightthickness=0, bd=0, sliderrelief='flat',
                              activebackground=ACCENT, width=px(11), sliderlength=px(16),
                              length=px(170))
        self.scale.pack(fill='x')
        self.set(value)

    def _to_pos(self, v):
        lo, hi = self.spec['lo'], self.spec['hi']
        v = min(max(v, lo), hi)
        if self.spec['scale'] == 'log':
            return 1000.0 * (math.log(v) - math.log(lo)) / (math.log(hi) - math.log(lo))
        return 1000.0 * (v - lo) / (hi - lo)

    def _from_pos(self, pos):
        lo, hi = self.spec['lo'], self.spec['hi']
        t = float(pos) / 1000.0
        if self.spec['scale'] == 'log':
            v = math.exp(math.log(lo) + t * (math.log(hi) - math.log(lo)))
        else:
            v = lo + t * (hi - lo)
        return round(v, self.spec['dec'])

    def _label(self, v):
        d = self.spec['dec']
        txt = ('%.*f' % (d, v)) if d else ('%d' % round(v))
        self.val.config(text='%s %s' % (txt, self.spec['unit']) if self.spec['unit'] else txt)

    def _moved(self, pos):
        if self._silent:
            return
        v = self._from_pos(pos)
        self._label(v)
        self.command(self.spec['key'], v)

    def set(self, value):
        self._silent = True
        self.scale.set(self._to_pos(value))
        self._silent = False
        self._label(value)


class Meter(tk.Canvas):
    """Barra de nível em dBFS (-60..0) com retenção de pico."""

    def __init__(self, master, px, width=220, height=14, lo=-60.0, hi=0.0, mode='level'):
        super().__init__(master, width=px(width), height=px(height), bg=TROUGH,
                         highlightthickness=0, bd=0)
        self.lo, self.hi, self.mode = lo, hi, mode
        self.w, self.h = px(width), px(height)
        self.peak = lo
        self.peak_age = 0
        self.bar = self.create_rectangle(0, 0, 0, self.h, width=0, fill=ACCENT)
        self.hold = self.create_line(0, 0, 0, self.h, fill=FG)

    def set(self, db):
        db = max(self.lo, min(self.hi, db))
        frac = (db - self.lo) / (self.hi - self.lo)
        if self.mode == 'gr':  # redução de ganho: cresce da direita para a esquerda
            frac = 1.0 - frac
            x0, x1 = self.w * (1.0 - frac), self.w
            color = ACCENT2
        else:
            x0, x1 = 0, self.w * frac
            color = RED if db > -3 else (WARN if db > -12 else ACCENT)
        self.coords(self.bar, x0, 0, x1, self.h)
        self.itemconfig(self.bar, fill=color)
        if self.mode == 'level':
            if db >= self.peak:
                self.peak, self.peak_age = db, 0
            else:
                self.peak_age += 1
                if self.peak_age > 25:
                    self.peak = max(self.lo, self.peak - 1.5)
            px_ = self.w * (self.peak - self.lo) / (self.hi - self.lo)
            self.coords(self.hold, px_, 0, px_, self.h)


class ScrollFrame(tk.Frame):
    """Área com rolagem vertical (para telas pequenas, ex.: notebook 1366x768)."""

    def __init__(self, master, bg=BG):
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vsb = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor='nw')
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.pack(side='left', fill='both', expand=True)
        self.vsb.pack(side='right', fill='y')
        self.inner.bind('<Configure>',
                        lambda e: self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>', lambda e: self.canvas.itemconfigure(self.win, width=e.width))
        self.bind('<Enter>', lambda e: self.canvas.bind_all('<MouseWheel>', self._wheel))
        self.bind('<Leave>', lambda e: self.canvas.unbind_all('<MouseWheel>'))

    def _wheel(self, e):
        self.canvas.yview_scroll(int(-e.delta / 120), 'units')


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.cfg = load_cfg()
        try:
            self.SC = max(1.0, float(self.winfo_fpixels('1i')) / 96.0)
        except Exception:
            self.SC = 1.0
        self.title('%s %s' % (APP_NAME, VERSION))
        self.configure(bg=BG)
        try:
            ico = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets', 'icon.ico')
            if os.path.exists(ico):
                self.iconbitmap(ico)
        except Exception:
            pass
        w, h = self.px(1080), self.px(780)
        w = min(w, self.winfo_screenwidth() - 40)
        h = min(h, self.winfo_screenheight() - 80)
        self.geometry('%dx%d+40+20' % (w, h))
        self.minsize(self.px(900), self.px(600))

        self.audio = audio_io.AudioManager() if audio_io else None
        self.params = preset_params(self.cfg.get('last_preset', DEFAULT_PRESET)
                                    if self.cfg.get('last_preset') in self._all_presets()
                                    else DEFAULT_PRESET)
        self.params.update(sanitize(self.cfg.get('params', {})) if self.cfg.get('params') else {})
        for k in ('bypass', 'mute'):
            self.params[k] = False
        self.sliders = {}
        self.checks = {}
        self.hot_q = queue.Queue()
        self._curve_job = None
        self._apis, self._ins, self._outs = [], [], []

        self._style()
        self._build()
        self._load_devices()
        self._setup_hotkeys()
        self._draw_curve()
        self.protocol('WM_DELETE_WINDOW', self._close)
        self.after(40, self._tick)

    # ---- utilidades -------------------------------------------------------
    def px(self, n):
        return int(n * self.SC)

    def _all_presets(self):
        d = dict(PRESETS)
        for k, v in self.cfg.get('user_presets', {}).items():
            d['★ ' + k] = v
        return d

    def _style(self):
        st = ttk.Style(self)
        st.theme_use('clam')
        st.configure('.', background=BG, foreground=FG, fieldbackground=PANEL2,
                     bordercolor=TROUGH, lightcolor=PANEL, darkcolor=PANEL,
                     troughcolor=TROUGH, font=('Segoe UI', 9))
        st.configure('TNotebook', background=BG, borderwidth=0)
        st.configure('TNotebook.Tab', background=PANEL, foreground=MUTED, padding=(16, 7),
                     font=('Segoe UI', 10, 'bold'))
        st.map('TNotebook.Tab', background=[('selected', PANEL2)],
               foreground=[('selected', ACCENT)])
        st.configure('TCombobox', fieldbackground=PANEL2, background=PANEL2, foreground=FG,
                     arrowcolor=FG, selectbackground=PANEL2, selectforeground=FG)
        st.map('TCombobox', fieldbackground=[('readonly', PANEL2)],
               foreground=[('readonly', FG)], selectbackground=[('readonly', PANEL2)],
               selectforeground=[('readonly', FG)])
        self.option_add('*TCombobox*Listbox.background', PANEL2)
        self.option_add('*TCombobox*Listbox.foreground', FG)
        self.option_add('*TCombobox*Listbox.selectBackground', ACCENT2)
        st.configure('TButton', background=PANEL2, foreground=FG, padding=(10, 5),
                     borderwidth=0)
        st.map('TButton', background=[('active', TROUGH)])
        st.configure('Go.TButton', background=ACCENT, foreground='#07110c', padding=(18, 8),
                     font=('Segoe UI', 11, 'bold'))
        st.map('Go.TButton', background=[('active', '#5af0b0')])
        st.configure('Stop.TButton', background=RED, foreground='#190606', padding=(18, 8),
                     font=('Segoe UI', 11, 'bold'))
        st.map('Stop.TButton', background=[('active', '#ff8080')])

    def _group(self, parent, title):
        f = tk.LabelFrame(parent, text=' %s ' % title, bg=PANEL, fg=ACCENT2,
                          font=('Segoe UI', 9, 'bold'), bd=0, highlightthickness=1,
                          highlightbackground=TROUGH, labelanchor='nw')
        return f

    def _check(self, parent, key, text, hint=''):
        var = tk.BooleanVar(value=bool(self.params.get(key, False)))
        self.checks[key] = var
        cb = tk.Checkbutton(parent, text=text, variable=var, bg=PANEL, fg=FG,
                            selectcolor=PANEL2, activebackground=PANEL, activeforeground=FG,
                            highlightthickness=0, bd=0, anchor='w',
                            command=lambda k=key, v=var: self._set(k, bool(v.get())))
        return cb

    def _slider(self, parent, spec):
        sl = Slider(parent, spec, self.params.get(spec['key'], DEFAULTS[spec['key']]),
                    self._set, self.px)
        self.sliders[spec['key']] = sl
        return sl

    def _fill(self, frame, widgets):
        for w in widgets:
            w.pack(fill='x', padx=self.px(10), pady=(self.px(2), self.px(4)))
        tk.Frame(frame, bg=PANEL, height=self.px(6)).pack()

    # ---- construção da interface ------------------------------------------
    def _build(self):
        self._build_top()
        nb = ttk.Notebook(self)
        nb.pack(fill='both', expand=True, padx=self.px(10), pady=(self.px(4), self.px(4)))
        self.tab_voice = ScrollFrame(nb)
        self.tab_eq = ScrollFrame(nb)
        self.tab_fx = ScrollFrame(nb)
        self.tab_help = tk.Frame(nb, bg=BG)
        nb.add(self.tab_voice, text='Voz de dublador')
        nb.add(self.tab_eq, text='Equalizador')
        nb.add(self.tab_fx, text='Efeitos')
        nb.add(self.tab_help, text='Ajuda')
        self._build_voice()
        self._build_eq()
        self._build_fx()
        self._build_help()
        self._build_bottom()

    def _build_top(self):
        top = tk.Frame(self, bg=PANEL)
        top.pack(fill='x', padx=self.px(10), pady=(self.px(10), self.px(4)))
        top.columnconfigure(1, weight=1)
        top.columnconfigure(3, weight=1)
        pad = dict(padx=self.px(8), pady=self.px(4))

        def lab(text, r, c):
            tk.Label(top, text=text, bg=PANEL, fg=MUTED, anchor='w').grid(row=r, column=c, sticky='w', **pad)

        lab('API de áudio', 0, 0)
        self.api_cb = ttk.Combobox(top, state='readonly', width=22)
        self.api_cb.grid(row=0, column=1, sticky='ew', **pad)
        lab('Microfone (entrada)', 0, 2)
        self.in_cb = ttk.Combobox(top, state='readonly', width=40)
        self.in_cb.grid(row=0, column=3, sticky='ew', **pad)
        lab('Saída → Discord/jogos', 1, 0)
        self.out_cb = ttk.Combobox(top, state='readonly', width=22)
        self.out_cb.grid(row=1, column=1, sticky='ew', **pad)
        tk.Label(top, text='(escolha  CABLE Input)', bg=PANEL, fg=MUTED, anchor='w').grid(
            row=1, column=2, sticky='w', **pad)
        lat = tk.Frame(top, bg=PANEL)
        lat.grid(row=1, column=3, sticky='ew', **pad)
        tk.Label(lat, text='Latência', bg=PANEL, fg=MUTED).pack(side='left')
        modes = list(audio_io.LATENCY_MODES) if audio_io else ['-']
        self.lat_cb = ttk.Combobox(lat, state='readonly', values=modes, width=22)
        self.lat_cb.pack(side='left', padx=self.px(8))
        self.lat_cb.set(self.cfg.get('latency', modes[0]) if self.cfg.get('latency') in modes else modes[0])

        mon = tk.Frame(top, bg=PANEL)
        mon.grid(row=2, column=0, columnspan=4, sticky='ew', **pad)
        self.mon_on = tk.BooleanVar(value=bool(self.cfg.get('monitor', False)))
        tk.Checkbutton(mon, text='Ouvir minha voz (use fones!)', variable=self.mon_on,
                       bg=PANEL, fg=FG, selectcolor=PANEL2, activebackground=PANEL,
                       activeforeground=FG, highlightthickness=0, bd=0,
                       command=self._on_device_change).pack(side='left')
        self.mon_cb = ttk.Combobox(mon, state='readonly', width=38)
        self.mon_cb.pack(side='left', padx=self.px(8))
        tk.Label(mon, text='Volume', bg=PANEL, fg=MUTED).pack(side='left', padx=(self.px(8), 0))
        self.mon_vol = tk.Scale(mon, from_=0, to=150, orient='horizontal', showvalue=0,
                                bg=PANEL, troughcolor=TROUGH, highlightthickness=0, bd=0,
                                sliderrelief='flat', activebackground=ACCENT,
                                width=self.px(11), sliderlength=self.px(16),
                                length=self.px(110), command=self._mon_volume)
        self.mon_vol.set(int(self.cfg.get('mon_vol', 70)))
        self.mon_vol.pack(side='left', padx=self.px(6))
        ttk.Button(mon, text='Atualizar dispositivos', command=self._refresh).pack(side='right')

        for cb in (self.api_cb,):
            cb.bind('<<ComboboxSelected>>', self._on_api_change)
        for cb in (self.in_cb, self.out_cb, self.mon_cb, self.lat_cb):
            cb.bind('<<ComboboxSelected>>', lambda e: self._on_device_change())

        row = tk.Frame(self, bg=BG)
        row.pack(fill='x', padx=self.px(10), pady=(self.px(2), self.px(2)))
        self.go_btn = ttk.Button(row, text='▶  INICIAR', style='Go.TButton', command=self._toggle_run)
        self.go_btn.pack(side='left')
        meters = tk.Frame(row, bg=BG)
        meters.pack(side='left', padx=self.px(16))
        self.meters = {}
        for i, (key, name, mode) in enumerate((('in', 'Entrada', 'level'),
                                               ('out', 'Saída', 'level'),
                                               ('gr', 'Compressão', 'gr'))):
            tk.Label(meters, text=name, bg=BG, fg=MUTED, width=10, anchor='w').grid(row=i, column=0)
            m = Meter(meters, self.px, mode=mode, lo=-60.0 if mode == 'level' else -18.0,
                      hi=0.0)
            m.grid(row=i, column=1, pady=self.px(1))
            self.meters[key] = m
        side = tk.Frame(row, bg=BG)
        side.pack(side='left', padx=self.px(10))
        self.gate_lbl = tk.Label(side, text='● gate', bg=BG, fg=MUTED, anchor='w')
        self.gate_lbl.pack(anchor='w')
        self.status = tk.Label(row, text='Parado', bg=BG, fg=MUTED, anchor='e', justify='right')
        self.status.pack(side='right')

        pr = tk.Frame(self, bg=BG)
        pr.pack(fill='x', padx=self.px(10), pady=(self.px(4), 0))
        tk.Label(pr, text='Preset', bg=BG, fg=MUTED).pack(side='left')
        self.preset_cb = ttk.Combobox(pr, state='readonly', width=34, values=list(self._all_presets()))
        self.preset_cb.pack(side='left', padx=self.px(8))
        self.preset_cb.set(self.cfg.get('last_preset', DEFAULT_PRESET)
                           if self.cfg.get('last_preset') in self._all_presets() else DEFAULT_PRESET)
        self.preset_cb.bind('<<ComboboxSelected>>', lambda e: self._apply_preset(self.preset_cb.get()))
        ttk.Button(pr, text='Salvar como…', command=self._save_preset).pack(side='left', padx=self.px(4))
        ttk.Button(pr, text='Excluir', command=self._delete_preset).pack(side='left')
        self.preset_note = tk.Label(pr, text='', bg=BG, fg=WARN)
        self.preset_note.pack(side='left', padx=self.px(10))

    def _build_voice(self):
        t = self.tab_voice.inner
        cols = []
        for i in range(4):
            c = tk.Frame(t, bg=BG)
            c.grid(row=0, column=i, sticky='nsew', padx=self.px(5), pady=self.px(8))
            t.columnconfigure(i, weight=1, uniform='v')
            cols.append(c)
        sl = self._slider

        g = self._group(cols[0], 'Entrada e saída')
        g.pack(fill='x', pady=(0, self.px(8)))
        self._fill(g, [sl(g, S('in_gain', 'Ganho de entrada', -20, 20, 'dB', dec=1)),
                       sl(g, S('out_gain', 'Volume de saída', -20, 12, 'dB', dec=1))])

        g = self._group(cols[0], 'Filtro de graves (HPF)')
        g.pack(fill='x', pady=(0, self.px(8)))
        self._fill(g, [self._check(g, 'hpf_on', 'Cortar rumbles e "pops"'),
                       sl(g, S('hpf_freq', 'Frequência', 40, 250, 'Hz', 'log'))])

        g = self._group(cols[0], 'Redução de ruído')
        g.pack(fill='x', pady=(0, self.px(8)))
        self.cal_btn = ttk.Button(g, text='Calibrar ruído (2 s em silêncio)', command=self._calibrate)
        self.clr_btn = ttk.Button(g, text='Limpar calibração', command=self._clear_cal)
        self.cal_lbl = tk.Label(g, text='', bg=PANEL, fg=WARN, anchor='w')
        self._fill(g, [sl(g, S('nr_amount', 'Intensidade', 0, 100, '%')),
                       self.cal_btn, self.clr_btn, self.cal_lbl])

        g = self._group(cols[1], 'Noise gate')
        g.pack(fill='x', pady=(0, self.px(8)))
        self._fill(g, [self._check(g, 'gate_on', 'Silenciar nas pausas'),
                       sl(g, S('gate_thr', 'Limiar', -80, -20, 'dB', dec=1)),
                       sl(g, S('gate_range', 'Redução nas pausas', -60, 0, 'dB')),
                       sl(g, S('gate_hold', 'Espera (hold)', 10, 500, 'ms')),
                       sl(g, S('gate_release', 'Soltura', 20, 800, 'ms'))])

        g = self._group(cols[2], 'Nivelador automático')
        g.pack(fill='x', pady=(0, self.px(8)))
        self._fill(g, [self._check(g, 'agc_on', 'Mesmo volume sempre'),
                       sl(g, S('agc_target', 'Nível alvo', -40, -10, 'dB'))])

        g = self._group(cols[2], 'De-esser (corta o "SSS")')
        g.pack(fill='x', pady=(0, self.px(8)))
        self._fill(g, [self._check(g, 'deess_on', 'Ativar de-esser'),
                       sl(g, S('deess_freq', 'Frequência', 4000, 10000, 'Hz')),
                       sl(g, S('deess_thr', 'Limiar', -60, -10, 'dB')),
                       sl(g, S('deess_max', 'Redução máxima', 0, 15, 'dB', dec=1))])

        g = self._group(cols[2], 'Limitador')
        g.pack(fill='x', pady=(0, self.px(8)))
        self._fill(g, [self._check(g, 'lim_on', 'Evitar estouro/clipping'),
                       sl(g, S('lim_ceil', 'Teto', -6, 0, 'dB', dec=1))])

        g = self._group(cols[3], 'Compressor (voz firme)')
        g.pack(fill='x', pady=(0, self.px(8)))
        self._fill(g, [self._check(g, 'comp_on', 'Ativar compressor'),
                       sl(g, S('comp_thr', 'Limiar', -50, 0, 'dB')),
                       sl(g, S('comp_ratio', 'Razão', 1, 10, ':1', dec=1)),
                       sl(g, S('comp_attack', 'Ataque', 1, 50, 'ms')),
                       sl(g, S('comp_release', 'Soltura', 20, 500, 'ms')),
                       sl(g, S('comp_knee', 'Joelho', 0, 12, 'dB')),
                       sl(g, S('comp_makeup', 'Ganho de compensação', 0, 18, 'dB', dec=1))])

        g = self._group(cols[1], 'Saturação (calor)')
        g.pack(fill='x')
        self._fill(g, [sl(g, S('sat_amount', 'Quantidade', 0, 100, '%'))])

    def _build_eq(self):
        t = self.tab_eq.inner
        top = tk.Frame(t, bg=PANEL)
        top.pack(fill='x', padx=self.px(8), pady=self.px(8))
        self.eq_w, self.eq_h = self.px(980), self.px(210)
        self.eq_canvas = tk.Canvas(top, width=self.eq_w, height=self.eq_h, bg=PANEL,
                                   highlightthickness=0)
        self.eq_canvas.pack(padx=self.px(8), pady=self.px(8))
        g = self._group(t, 'Bandas')
        g.pack(fill='x', padx=self.px(8), pady=(0, self.px(8)))
        head = tk.Frame(g, bg=PANEL)
        head.pack(fill='x', padx=self.px(10), pady=(self.px(4), 0))
        head.columnconfigure(0, weight=1)
        self._check(head, 'eq_on', 'Equalizador ligado').grid(row=0, column=0, sticky='w')
        for i in range(6):
            r = tk.Frame(g, bg=PANEL)
            r.pack(fill='x', padx=self.px(10), pady=self.px(1))
            r.columnconfigure(1, weight=1)
            r.columnconfigure(2, weight=2)
            tk.Label(r, text='%d  %s' % (i + 1, EQ_NAMES[i]), bg=PANEL, fg=FG, width=22,
                     anchor='w').grid(row=0, column=0, sticky='w')
            lo, hi = EQ_RANGES[i]
            f = self._slider(r, S('eq%d_f' % (i + 1), 'Frequência', lo, hi, 'Hz', 'log'))
            f.grid(row=0, column=1, sticky='ew', padx=self.px(10))
            gsl = self._slider(r, S('eq%d_g' % (i + 1), 'Ganho', -15, 15, 'dB', dec=1))
            gsl.grid(row=0, column=2, sticky='ew', padx=self.px(10))
        tk.Label(g, text='Dica: a curva inclui o filtro de graves (HPF). "Lama" = região que deixa a voz '
                         'abafada; "Presença" dá clareza; "Ar" dá brilho de estúdio.',
                 bg=PANEL, fg=MUTED, anchor='w', wraplength=self.px(980), justify='left').pack(
            fill='x', padx=self.px(10), pady=self.px(6))

    def _build_fx(self):
        t = self.tab_fx.inner
        sl = self._slider
        for c in range(4):
            t.columnconfigure(c, weight=1, uniform='f')
        specs = [
            ('Pitch (grave ↔ agudo)', [S('pitch_semi', 'Tom (semitons)', -12, 12, 'st', dec=1),
                                       S('pitch_mix', 'Mistura', 0, 100, '%')]),
            ('Chorus (voz dupla)', [S('chorus_mix', 'Mistura', 0, 100, '%'),
                                    S('chorus_rate', 'Velocidade', 0.1, 5, 'Hz', 'log', 2),
                                    S('chorus_depth', 'Profundidade', 0, 100, '%')]),
            ('Flanger (jato)', [S('flanger_mix', 'Mistura', 0, 100, '%'),
                                S('flanger_rate', 'Velocidade', 0.05, 3, 'Hz', 'log', 2),
                                S('flanger_depth', 'Profundidade', 0, 100, '%')]),
            ('Robô', [S('robot_mix', 'Mistura', 0, 100, '%'),
                      S('robot_freq', 'Frequência', 20, 300, 'Hz', 'log')]),
            ('Rádio / telefone / megafone', [S('radio_mix', 'Rádio militar', 0, 100, '%'),
                                             S('dist_amt', 'Distorção', 0, 100, '%')]),
            ('Eco', [S('echo_mix', 'Mistura', 0, 100, '%'),
                     S('echo_time', 'Tempo', 60, 800, 'ms'),
                     S('echo_fb', 'Repetições', 0, 90, '%')]),
            ('Reverb (ambiente)', [S('reverb_mix', 'Mistura', 0, 100, '%'),
                                   S('reverb_size', 'Tamanho da sala', 0, 100, '%'),
                                   S('reverb_damp', 'Abafamento', 0, 100, '%')]),
        ]
        for i, (title, items) in enumerate(specs):
            g = self._group(t, title)
            g.grid(row=i // 4, column=i % 4, sticky='nsew', padx=self.px(5), pady=self.px(8))
            self._fill(g, [sl(g, s) for s in items])
        g = self._group(t, 'Geral')
        g.grid(row=1, column=3, sticky='nsew', padx=self.px(5), pady=self.px(8))
        self._fill(g, [self._check(g, 'fx_on', 'Efeitos ligados  (F7)'),
                       tk.Label(g, text='Os efeitos entram depois da cadeia de dublador.\n'
                                        'Pitch adiciona ~20 ms de atraso.',
                                bg=PANEL, fg=MUTED, justify='left', anchor='w',
                                wraplength=self.px(220))])

    def _build_help(self):
        txt = tk.Text(self.tab_help, bg=PANEL, fg=FG, bd=0, highlightthickness=0, wrap='word',
                      font=('Segoe UI', 10), padx=self.px(16), pady=self.px(12))
        txt.insert('1.0', HELP_TEXT)
        txt.config(state='disabled')
        txt.pack(fill='both', expand=True, padx=self.px(8), pady=self.px(8))

    def _build_bottom(self):
        b = tk.Frame(self, bg=PANEL)
        b.pack(fill='x', padx=self.px(10), pady=(self.px(2), self.px(10)))
        for key, text in (('fx_on_b', 'Efeitos ligados (F7)'),
                          ('bypass', 'Voz original / bypass (F8)'),
                          ('mute', 'Mutar microfone (F9)')):
            real = 'fx_on' if key == 'fx_on_b' else key
            var = tk.BooleanVar(value=bool(self.params.get(real, False)))
            self.checks[key] = var
            tk.Checkbutton(b, text=text, variable=var, bg=PANEL, fg=FG, selectcolor=PANEL2,
                           activebackground=PANEL, activeforeground=FG, highlightthickness=0,
                           bd=0, command=lambda k=real, v=var: self._set(k, bool(v.get()))
                           ).pack(side='left', padx=self.px(12), pady=self.px(6))
        self.hot_lbl = tk.Label(b, text='', bg=PANEL, fg=MUTED)
        self.hot_lbl.pack(side='right', padx=self.px(10))

    # ---- parâmetros -------------------------------------------------------
    def _set(self, key, value):
        self.params[key] = value
        if self.audio and self.audio.engine:
            self.audio.engine.set_params({key: value})
        if key in ('fx_on', 'bypass', 'mute'):
            self._sync_toggle_vars()
        if key.startswith('eq') or key.startswith('hpf'):
            self._schedule_curve()
        if key not in ('fx_on', 'bypass', 'mute', 'in_gain'):
            self.preset_note.config(text='(modificado)')

    def _sync_toggle_vars(self):
        self.checks['bypass'].set(bool(self.params['bypass']))
        self.checks['mute'].set(bool(self.params['mute']))
        self.checks['fx_on_b'].set(bool(self.params['fx_on']))
        if 'fx_on' in self.checks:
            self.checks['fx_on'].set(bool(self.params['fx_on']))

    def _load_params(self, params):
        keep = {k: self.params[k] for k in ('bypass', 'mute', 'fx_on')}
        self.params = sanitize(params)
        self.params.update(keep)
        for k, sl in self.sliders.items():
            sl.set(self.params[k])
        for k, var in self.checks.items():
            real = 'fx_on' if k == 'fx_on_b' else k
            var.set(bool(self.params[real]))
        if self.audio and self.audio.engine:
            self.audio.engine.set_params(self.params)
        self._draw_curve()

    def _apply_preset(self, name):
        data = self._all_presets().get(name)
        if data is None:
            return
        self._load_params(preset_params_from(name, data))
        self.preset_note.config(text='')

    def _save_preset(self):
        name = simpledialog.askstring(APP_NAME, 'Nome do seu preset:', parent=self)
        if not name or not name.strip():
            return
        name = name.strip()
        self.cfg.setdefault('user_presets', {})[name] = dict(self.params)
        self.preset_cb.config(values=list(self._all_presets()))
        self.preset_cb.set('★ ' + name)
        self.preset_note.config(text='salvo')
        save_cfg(self.cfg)

    def _delete_preset(self):
        name = self.preset_cb.get()
        if not name.startswith('★ '):
            messagebox.showinfo(APP_NAME, 'Só os seus presets (com ★) podem ser excluídos.', parent=self)
            return
        if messagebox.askyesno(APP_NAME, 'Excluir o preset "%s"?' % name[2:], parent=self):
            self.cfg.get('user_presets', {}).pop(name[2:], None)
            self.preset_cb.config(values=list(self._all_presets()))
            self.preset_cb.set(DEFAULT_PRESET)
            self._apply_preset(DEFAULT_PRESET)
            save_cfg(self.cfg)

    def _calibrate(self):
        if not (self.audio and self.audio.engine and self.audio.running):
            messagebox.showinfo(APP_NAME, 'Clique em INICIAR primeiro e depois calibre, '
                                          'em silêncio (sem falar).', parent=self)
            return
        self.audio.engine.start_calibration(2.0)

    def _clear_cal(self):
        if self.audio and self.audio.engine:
            self.audio.engine.clear_noise_profile()

    # ---- curva do EQ ------------------------------------------------------
    def _schedule_curve(self):
        if self._curve_job is None:
            self._curve_job = self.after(40, self._draw_curve)

    def _draw_curve(self):
        self._curve_job = None
        c = self.eq_canvas
        W, H = self.eq_w, self.eq_h
        c.delete('all')
        ml, mr, mt, mb = self.px(38), self.px(10), self.px(10), self.px(22)
        pw, ph = W - ml - mr, H - mt - mb
        lo_f, hi_f = 20.0, 20000.0
        rng = 15.0

        def X(f):
            return ml + pw * (math.log10(f) - math.log10(lo_f)) / (math.log10(hi_f) - math.log10(lo_f))

        def Y(db):
            return mt + ph * (1.0 - (db + rng) / (2 * rng))

        for f in (50, 100, 200, 500, 1000, 2000, 5000, 10000):
            c.create_line(X(f), mt, X(f), mt + ph, fill=TROUGH)
            c.create_text(X(f), H - self.px(10), text=('%gk' % (f / 1000)) if f >= 1000 else str(f),
                          fill=MUTED, font=('Segoe UI', 8))
        for db in (-12, -6, 0, 6, 12):
            c.create_line(ml, Y(db), ml + pw, Y(db), fill=MUTED if db == 0 else TROUGH)
            c.create_text(ml - self.px(6), Y(db), text='%+d' % db if db else '0', fill=MUTED,
                          font=('Segoe UI', 8), anchor='e')
        sr = 48000
        freqs = np.logspace(math.log10(lo_f), math.log10(hi_f), 240)
        try:
            resp = eq_curve(self.params, sr, freqs)
        except Exception:
            return
        pts = []
        for f, d in zip(freqs, resp):
            pts += [X(f), Y(max(-rng, min(rng, float(d))))]
        c.create_line(*pts, fill=ACCENT, width=self.px(2), smooth=True)
        if self.params.get('eq_on'):
            for i in range(6):
                f = self.params['eq%d_f' % (i + 1)]
                g = self.params['eq%d_g' % (i + 1)]
                r = self.px(5)
                c.create_oval(X(f) - r, Y(g) - r, X(f) + r, Y(g) + r, fill=ACCENT2, outline=BG)
                c.create_text(X(f), Y(g) - self.px(12), text=str(i + 1), fill=FG,
                              font=('Segoe UI', 8, 'bold'))

    # ---- dispositivos -------------------------------------------------------
    def _load_devices(self):
        if audio_io is None:
            self.status.config(text='Falta instalar o componente de áudio (rode INSTALAR.bat)', fg=RED)
            return
        try:
            self._apis = audio_io.list_hostapis()
        except Exception as ex:
            self.status.config(text='Erro ao listar dispositivos: %s' % ex, fg=RED)
            return
        names = [n for _, n in self._apis]
        self.api_cb.config(values=names)
        want = self.cfg.get('api')
        idx = next((i for i, n in self._apis if n == want), audio_io.default_hostapi())
        if idx is not None:
            self.api_cb.set(dict(self._apis)[idx])
        self._fill_devices(first=True)

    def _api_index(self):
        for i, n in self._apis:
            if n == self.api_cb.get():
                return i
        return None

    def _fill_devices(self, first=False):
        api = self._api_index()
        if api is None:
            return
        self._ins = audio_io.list_devices(api, 'input')
        self._outs = audio_io.list_devices(api, 'output')
        self.in_cb.config(values=[n for _, n in self._ins])
        self.out_cb.config(values=[n for _, n in self._outs])
        self.mon_cb.config(values=[n for _, n in self._outs])

        def pick(cb, devs, saved, fallback):
            names = [n for _, n in devs]
            if saved in names:
                cb.set(saved)
            elif fallback is not None and fallback in dict(devs):
                cb.set(dict(devs)[fallback])
            elif names:
                cb.set(names[0])
            else:
                cb.set('')
        pick(self.in_cb, self._ins, self.cfg.get('in') if first else None,
             audio_io.default_device(api, 'input'))
        pick(self.out_cb, self._outs, self.cfg.get('out') if first else None,
             audio_io.guess_cable_output(self._outs) or audio_io.default_device(api, 'output'))
        pick(self.mon_cb, self._outs, self.cfg.get('mon') if first else None,
             audio_io.default_device(api, 'output'))

    def _dev(self, cb, devs):
        for i, n in devs:
            if n == cb.get():
                return i
        return None

    def _refresh(self):
        if self.audio and self.audio.running:
            self._stop()
        audio_io.refresh_devices()
        self._load_devices()

    def _on_api_change(self, _e=None):
        self._fill_devices()
        self._on_device_change()

    def _on_device_change(self):
        if self.audio and self.audio.running:
            self._start()  # reinicia com a nova escolha

    def _mon_volume(self, v):
        if self.audio:
            self.audio.monitor_gain = (float(v) / 100.0) if self.mon_on.get() else 0.0

    # ---- iniciar / parar ----------------------------------------------------
    def _toggle_run(self):
        if self.audio and self.audio.running:
            self._stop()
        else:
            self._start()

    def _start(self):
        if audio_io is None:
            messagebox.showerror(APP_NAME, 'O componente de áudio não carregou.\n\n'
                                           'Rode o INSTALAR.bat (ou: pip install -r requirements.txt).\n\n'
                                           'Detalhe: %s' % AUDIO_ERR, parent=self)
            return
        mon_dev = self._dev(self.mon_cb, self._outs) if self.mon_on.get() else None
        gain = float(self.mon_vol.get()) / 100.0 if self.mon_on.get() else 0.0
        ok, msg = self.audio.start(self.params, self._api_index(),
                                   self._dev(self.in_cb, self._ins),
                                   self._dev(self.out_cb, self._outs),
                                   mon_dev, self.lat_cb.get(), gain)
        if not ok:
            self.go_btn.config(text='▶  INICIAR', style='Go.TButton')
            self.status.config(text='Parado', fg=MUTED)
            messagebox.showerror('Não foi possível iniciar', msg, parent=self)
            return
        self.go_btn.config(text='■  PARAR', style='Stop.TButton')
        self.status.config(text=msg, fg=ACCENT)
        self._save_state()

    def _stop(self):
        if self.audio:
            self.audio.stop()
        self.go_btn.config(text='▶  INICIAR', style='Go.TButton')
        self.status.config(text='Parado', fg=MUTED)
        for m in self.meters.values():
            m.set(-60.0 if m.mode == 'level' else 0.0)

    # ---- atalhos globais ----------------------------------------------------
    def _setup_hotkeys(self):
        try:
            import keyboard
            keyboard.add_hotkey('f7', lambda: self.hot_q.put('fx_on'))
            keyboard.add_hotkey('f8', lambda: self.hot_q.put('bypass'))
            keyboard.add_hotkey('f9', lambda: self.hot_q.put('mute'))
            self.hot_lbl.config(text='Atalhos globais ativos: F7 / F8 / F9')
        except Exception:
            self.hot_lbl.config(text='Atalhos F7/F8/F9 só com: pip install keyboard')

    # ---- laço de atualização ------------------------------------------------
    def _tick(self):
        try:
            while True:
                k = self.hot_q.get_nowait()
                self._set(k, not self.params[k])
        except queue.Empty:
            pass
        a = self.audio
        if a and a.running and a.engine:
            m = a.engine.read_meters()
            self.meters['in'].set(m['in_db'])
            self.meters['out'].set(m['out_db'])
            self.meters['gr'].set(max(-18.0, m['gr_db']))
            self.gate_lbl.config(text='● gate %s' % ('aberto' if m['gate_open'] else 'fechado'),
                                 fg=ACCENT if m['gate_open'] else MUTED)
            if m['calibrating']:
                self.cal_lbl.config(text='Calibrando… fique em silêncio')
            else:
                self.cal_lbl.config(text='Perfil de ruído calibrado' if m['has_profile'] else '')
            extra = a.engine.latency_ms()
            txt = '%s%s | CPU %d%% | falhas: %d' % (
                a.info, (' + %d ms de efeitos' % extra) if extra else '',
                int(a.cpu_load() * 100), a.xruns)
            if a.error:
                txt += ' | ERRO: %s' % a.error
            warn = a.xruns > 5 and a.cpu_load() > 0.8
            self.status.config(text=txt, fg=WARN if (warn or a.error) else ACCENT)
        self.after(40, self._tick)

    # ---- encerramento -------------------------------------------------------
    def _save_state(self):
        self.cfg.update({
            'params': {k: v for k, v in self.params.items() if k not in ('bypass', 'mute')},
            'last_preset': self.preset_cb.get(),
            'api': self.api_cb.get(), 'in': self.in_cb.get(), 'out': self.out_cb.get(),
            'mon': self.mon_cb.get(), 'monitor': bool(self.mon_on.get()),
            'mon_vol': int(self.mon_vol.get()), 'latency': self.lat_cb.get(),
        })
        save_cfg(self.cfg)

    def _close(self):
        try:
            self._save_state()
            if self.audio:
                self.audio.stop()
        finally:
            self.destroy()


def preset_params_from(name, data):
    """Preset embutido (só diferenças) ou do usuário (completo) -> parâmetros completos."""
    d = dict(DEFAULTS)
    d.update(data)
    return d


def main():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    try:
        App().mainloop()
    except Exception:
        err = traceback.format_exc()
        try:
            with open(os.path.join(config_dir(), 'erro.log'), 'w', encoding='utf-8') as f:
                f.write(err)
        except Exception:
            pass
        try:
            messagebox.showerror(APP_NAME, 'Erro inesperado:\n\n%s' % err[-1200:])
        except Exception:
            print(err)
        sys.exit(1)


if __name__ == '__main__':
    main()
