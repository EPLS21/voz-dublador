# -*- coding: utf-8 -*-
"""Gera as imagens do README (capa, ícone, curva de EQ e antes/depois).  Uso: python tools/make_assets.py"""
import math
import os
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))
ASSETS = os.path.join(ROOT, 'assets')
os.makedirs(ASSETS, exist_ok=True)

FONT_DIR = os.path.join(matplotlib.get_data_path(), 'fonts', 'ttf')
BOLD = os.path.join(FONT_DIR, 'DejaVuSans-Bold.ttf')
REG = os.path.join(FONT_DIR, 'DejaVuSans.ttf')

BG0, BG1 = (13, 16, 21), (26, 35, 48)
TEAL, BLUE, GRAY = (61, 220, 151), (90, 169, 255), (92, 102, 120)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def background(w, h):
    yy, xx = np.mgrid[0:h, 0:w]
    t = (yy / h)[..., None]
    arr = np.array(BG0) * (1 - t) + np.array(BG1) * t
    d2 = ((xx - 0.80 * w) ** 2 + (yy - 0.50 * h) ** 2) / (0.30 * w) ** 2
    arr = arr + np.exp(-d2)[..., None] * np.array([6, 48, 40])
    d2b = ((xx - 0.05 * w) ** 2 + (yy - 0.05 * h) ** 2) / (0.30 * w) ** 2
    arr = arr + np.exp(-d2b)[..., None] * np.array([10, 22, 48])
    return Image.fromarray(np.clip(arr, 0, 255).astype('uint8'), 'RGB')


def draw_mic(d, cx, cy, s, color):
    """Microfone estilizado, centrado em (cx, cy), altura ~ s."""
    bw, bh = s * 0.34, s * 0.52
    d.rounded_rectangle((cx - bw / 2, cy - s / 2, cx + bw / 2, cy - s / 2 + bh), radius=bw / 2,
                        outline=color, width=max(2, int(s * 0.07)))
    r = s * 0.30
    d.arc((cx - r, cy - s * 0.30, cx + r, cy + s * 0.20), 20, 160, fill=color,
          width=max(2, int(s * 0.07)))
    d.line((cx, cy + s * 0.20, cx, cy + s * 0.42), fill=color, width=max(2, int(s * 0.07)))
    d.line((cx - s * 0.16, cy + s * 0.42, cx + s * 0.16, cy + s * 0.42), fill=color,
           width=max(2, int(s * 0.07)))


def spaced_text(d, xy, text, font, fill, spacing):
    x, y = xy
    for ch in text:
        d.text((x, y), ch, font=font, fill=fill)
        x += d.textlength(ch, font=font) + spacing
    return x


def banner():
    W, H, S = 1600, 520, 2
    img = background(W * S, H * S)
    d = ImageDraw.Draw(img, 'RGBA')
    rng = np.random.default_rng(11)

    # barras: voz crua (esquerda) -> voz tratada (direita)
    n = 58
    x0, x1 = 0.63 * W * S, 0.965 * W * S
    cy = 0.50 * H * S
    maxh = 0.70 * H * S
    slot = (x1 - x0) / n
    for i in range(n):
        t = i / (n - 1)
        raw = 0.10 + 0.90 * rng.random() ** 2.2 * (0.4 + 0.6 * abs(math.sin(i * 0.9 + 1)))
        smooth = 0.30 + 0.62 * abs(math.sin(t * math.pi * 2.1 + 0.4)) ** 0.8
        mix = min(1.0, max(0.0, (t - 0.38) / 0.28))
        mix = mix * mix * (3 - 2 * mix)
        h = (raw * (1 - mix) + smooth * mix) * maxh
        col = lerp(GRAY, lerp(TEAL, BLUE, t), mix)
        bx = x0 + i * slot + slot * 0.18
        bw = slot * 0.64
        d.rounded_rectangle((bx, cy - h / 2, bx + bw, cy + h / 2), radius=bw / 2,
                            fill=col + (235,))
        if mix > 0.6:  # brilho suave
            d.rounded_rectangle((bx - bw * 0.4, cy - h / 2 - 4, bx + bw * 1.4, cy + h / 2 + 4),
                                radius=bw, fill=col + (22,))

    # selo com microfone
    mx, my, ms = 140 * S, 150 * S, 112 * S
    d.ellipse((mx - ms * 0.62, my - ms * 0.62, mx + ms * 0.62, my + ms * 0.62),
              fill=(20, 28, 38, 255), outline=TEAL + (255,), width=3 * S)
    draw_mic(d, mx, my - 2 * S, ms * 0.78, TEAL)

    f_title = ImageFont.truetype(BOLD, 90 * S)
    f_sub = ImageFont.truetype(REG, 33 * S)
    f_chip = ImageFont.truetype(BOLD, 24 * S)
    spaced_text(d, (88 * S, 236 * S), 'VOZ DUBLADOR', f_title, (240, 244, 250), 5 * S)
    d.text((92 * S, 360 * S), 'Sua voz com qualidade de dublagem, em tempo real.', font=f_sub,
           fill=(176, 186, 204))
    d.text((92 * S, 408 * S), 'Discord, jogos e lives  •  EQ de estúdio  •  Efeitos', font=f_sub,
           fill=TEAL)
    x = 92 * S
    for label in ('Compressor', 'De-esser', 'Gate', 'Reverb', 'Pitch', 'Robô'):
        tw = d.textlength(label, font=f_chip)
        d.rounded_rectangle((x, 458 * S, x + tw + 28 * S, 496 * S), radius=19 * S,
                            outline=(70, 82, 102, 255), width=2 * S)
        d.text((x + 14 * S, 462 * S), label, font=f_chip, fill=(150, 162, 184))
        x += tw + 44 * S
    img = img.resize((W, H), Image.LANCZOS)
    img.save(os.path.join(ASSETS, 'banner.png'), optimize=True)


def icon():
    S, N = 4, 256
    img = background(N * S, N * S)
    d = ImageDraw.Draw(img, 'RGBA')
    d.rounded_rectangle((0, 0, N * S - 1, N * S - 1), radius=52 * S, outline=TEAL + (255,),
                        width=6 * S)
    draw_mic(d, N * S / 2, N * S / 2 - 6 * S, 160 * S, TEAL)
    # fundo arredondado transparente
    mask = Image.new('L', (N * S, N * S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, N * S - 1, N * S - 1), radius=52 * S, fill=255)
    img = img.resize((N, N), Image.LANCZOS)
    mask = mask.resize((N, N), Image.LANCZOS)
    out = Image.new('RGBA', (N, N), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    out.save(os.path.join(ASSETS, 'icon.png'))
    out.save(os.path.join(ASSETS, 'icon.ico'), sizes=[(16, 16), (32, 32), (48, 48), (64, 64),
                                                      (128, 128), (256, 256)])


def style_ax(ax):
    ax.set_facecolor('#161a21')
    for sp in ax.spines.values():
        sp.set_color('#2f3542')
    ax.tick_params(colors='#9aa3b5')
    ax.grid(True, color='#262c37', lw=0.8)


def eq_plot():
    from dsp import eq_curve
    from presets import preset_params
    f = np.logspace(math.log10(20), math.log10(20000), 400)
    fig, ax = plt.subplots(figsize=(9.6, 4.2), dpi=150)
    fig.patch.set_facecolor('#0f1318')
    style_ax(ax)
    ax.set_xscale('log')
    for name, col in (('Dublador Pro', '#3ddc97'), ('Dublador Grave (trailer)', '#5aa9ff'),
                      ('Locutor de Rádio FM', '#ffb84d')):
        ax.plot(f, eq_curve(preset_params(name), 48000, f), color=col, lw=2.2, label=name)
    ax.axhline(0, color='#6b7488', lw=1)
    ax.set_xlim(20, 20000)
    ax.set_ylim(-15, 9)
    ax.set_xticks([50, 100, 200, 500, 1000, 2000, 5000, 10000])
    ax.set_xticklabels(['50', '100', '200', '500', '1k', '2k', '5k', '10k'])
    ax.set_xlabel('Frequência (Hz)', color='#9aa3b5')
    ax.set_ylabel('Ganho (dB)', color='#9aa3b5')
    ax.set_title('Curva de EQ dos presets de voz (filtro de graves + 6 bandas)', color='#e8eaf0',
                 fontsize=12, pad=10)
    leg = ax.legend(facecolor='#161a21', edgecolor='#2f3542', labelcolor='#e8eaf0')
    leg.get_frame().set_alpha(0.95)
    fig.tight_layout()
    fig.savefig(os.path.join(ASSETS, 'eq_curve.png'), facecolor=fig.get_facecolor())
    plt.close(fig)


def before_after():
    from dsp import VoiceEngine, lin2db
    from presets import preset_params
    from test_dsp import SR, rms_db, run, synth_voice
    x, voiced, _, pause = synth_voice(8.0)
    y = run(VoiceEngine(SR, preset_params('Dublador Pro')), x)
    t = np.arange(len(x)) / SR
    w = SR // 200

    def env(sig):
        m = sig[:len(sig) // w * w].reshape(-1, w)
        return m.min(axis=1), m.max(axis=1)

    fig, axs = plt.subplots(2, 1, figsize=(9.6, 4.6), dpi=150, sharex=True, sharey=True)
    fig.patch.set_facecolor('#0f1318')
    tt = t[:len(t) // w * w:w]
    for ax, sig, col, ttl in ((axs[0], x, '#7d889c', 'Antes: voz crua + ruído de fundo'),
                              (axs[1], y, '#3ddc97', 'Depois: preset "Dublador Pro"')):
        style_ax(ax)
        lo, hi = env(sig)
        ax.fill_between(tt, lo, hi, color=col, lw=0)
        ax.set_title(ttl, color='#e8eaf0', fontsize=10.5, loc='left', pad=4)
        ax.set_ylim(-1, 1)
        ax.set_yticks([-1, -0.5, 0, 0.5, 1])
    axs[1].set_xlabel('Tempo (s)', color='#9aa3b5')
    txt = ('Voz: %.1f → %.1f dBFS RMS   |   ruído nas pausas: %.0f → %.0f dBFS   |   pico: %.1f dBFS' % (
        rms_db(x[voiced]), rms_db(y[voiced]), rms_db(x[pause]), rms_db(y[pause]),
        lin2db(np.max(np.abs(y)))))
    fig.text(0.5, 0.005, txt + '\nsinal sintético de teste (tests/test_dsp.py), processado pelo motor real',
             ha='center', va='bottom', color='#9aa3b5', fontsize=8.5)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.savefig(os.path.join(ASSETS, 'antes_depois.png'), facecolor=fig.get_facecolor())
    plt.close(fig)
    print(txt)


if __name__ == '__main__':
    banner()
    icon()
    eq_plot()
    before_after()
    print('imagens geradas em', os.path.abspath(ASSETS))
