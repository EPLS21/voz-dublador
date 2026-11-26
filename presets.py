# -*- coding: utf-8 -*-
"""Presets do Voz Dublador. Cada preset só lista o que muda em relação ao DEFAULTS."""
from dsp import DEFAULTS

# Base: cadeia de dublador / locutor de estúdio.
_DUBLADOR = dict(
    hpf_on=True, hpf_freq=90.0,
    gate_on=True, gate_thr=-50.0, gate_range=-30.0, gate_hold=140.0, gate_release=200.0,
    agc_on=True, agc_target=-22.0,
    eq_on=True,
    eq1_f=120.0, eq1_g=2.5,      # corpo / efeito de proximidade
    eq2_f=300.0, eq2_g=-3.0,     # tira a "lama" da sala
    eq3_f=1000.0, eq3_g=-0.5,
    eq4_f=3500.0, eq4_g=3.0,     # presença e inteligibilidade
    eq5_f=5500.0, eq5_g=1.0,
    eq6_f=11000.0, eq6_g=3.0,    # ar / brilho de estúdio
    deess_on=True, deess_freq=6500.0, deess_thr=-34.0, deess_max=8.0,
    comp_on=True, comp_thr=-26.0, comp_ratio=3.5, comp_attack=6.0, comp_release=140.0,
    comp_knee=8.0, comp_makeup=6.0,
    sat_amount=18.0,
    out_gain=5.0,
    lim_on=True, lim_ceil=-1.0,
)


def _make(**kw):
    d = dict(_DUBLADOR)
    d.update(kw)
    return d


PRESETS = {
    # ---- voz de estúdio ----------------------------------------------------
    'Dublador Pro': _make(),
    'Dublador Grave (trailer)': _make(
        eq1_g=4.5, eq1_f=100.0, eq2_g=-2.5, eq4_g=2.5, eq6_g=2.0,
        comp_ratio=4.0, comp_makeup=7.0, sat_amount=28.0,
        reverb_mix=7.0, reverb_size=45.0, reverb_damp=60.0),
    'Locutor de Rádio FM': _make(
        eq1_g=5.0, eq1_f=110.0, eq2_g=-3.5, eq4_g=3.5, eq6_g=3.0,
        comp_thr=-30.0, comp_ratio=5.0, comp_makeup=8.0, sat_amount=30.0),
    'Podcast Limpo': _make(
        nr_amount=35.0, gate_thr=-48.0,
        eq1_g=1.5, eq2_g=-2.5, eq4_g=2.0, eq6_g=1.5,
        comp_ratio=3.0, comp_makeup=5.0, sat_amount=8.0),
    'Gamer Claro (anti-ruído)': _make(
        nr_amount=55.0, gate_thr=-44.0, gate_range=-40.0, hpf_freq=110.0,
        eq1_g=1.0, eq2_g=-3.0, eq4_g=3.5, eq6_g=2.0,
        comp_thr=-28.0, comp_ratio=4.0, comp_makeup=7.0, sat_amount=12.0),
    'Natural (leve)': dict(
        hpf_on=True, hpf_freq=80.0, gate_on=True, gate_thr=-55.0, gate_range=-20.0,
        agc_on=False, eq_on=False, deess_on=True, deess_max=5.0,
        comp_on=True, comp_thr=-24.0, comp_ratio=2.0, comp_makeup=2.0,
        sat_amount=0.0, out_gain=4.0, lim_on=True),

    # ---- vozes com efeito (já com a base de dublador por baixo) -------------
    'Rádio Militar (walkie-talkie)': _make(
        radio_mix=100.0, dist_amt=12.0, comp_ratio=5.0, comp_makeup=7.0,
        eq_on=False, sat_amount=0.0, out_gain=-3.0),
    'Telefone Antigo': _make(
        radio_mix=100.0, eq_on=False, sat_amount=0.0, comp_makeup=6.0, out_gain=0.0),
    'Megafone': _make(
        radio_mix=100.0, dist_amt=35.0, eq_on=False, comp_makeup=5.0, sat_amount=0.0,
        reverb_mix=10.0, reverb_size=60.0, out_gain=-6.0),
    'Robô': _make(
        robot_mix=85.0, robot_freq=55.0, chorus_mix=30.0, eq6_g=1.0, out_gain=10.0),
    'Demônio': _make(
        pitch_semi=-6.0, pitch_mix=100.0, dist_amt=18.0, eq1_g=4.0,
        reverb_mix=22.0, reverb_size=70.0, reverb_damp=45.0, echo_mix=10.0,
        echo_time=180.0, echo_fb=30.0, out_gain=-1.0),
    'Gigante': _make(
        pitch_semi=-9.0, pitch_mix=100.0, eq1_g=5.0, reverb_mix=15.0, reverb_size=60.0),
    'Esquilo (agudo)': _make(
        pitch_semi=7.0, pitch_mix=100.0, eq1_g=-1.0),
    'Alienígena': _make(
        pitch_semi=4.0, pitch_mix=100.0, flanger_mix=70.0, flanger_rate=0.4,
        robot_mix=25.0, robot_freq=130.0, reverb_mix=12.0, out_gain=9.0),
    'Caverna': _make(
        reverb_mix=90.0, reverb_size=92.0, reverb_damp=35.0,
        echo_mix=28.0, echo_time=360.0, echo_fb=40.0, out_gain=1.0),
}

DEFAULT_PRESET = 'Dublador Pro'


def preset_params(name):
    """Parâmetros completos (DEFAULTS + preset)."""
    d = dict(DEFAULTS)
    d.update(PRESETS.get(name, {}))
    return d
