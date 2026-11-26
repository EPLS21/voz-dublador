# -*- coding: utf-8 -*-
"""
audio_io.py - entrada/saída de áudio em tempo real (PortAudio via sounddevice).

Microfone -> VoiceEngine -> saída (cabo virtual, ex.: "CABLE Input")
e, opcionalmente, também para os fones (monitor), para você se ouvir.
"""
import threading

import numpy as np
import sounddevice as sd

from dsp import VoiceEngine

# nome -> (tamanho do bloco, latência sugerida ao PortAudio)
LATENCY_MODES = {
    'Mínima (recomendado)': (256, 'low'),
    'Equilibrada': (512, 0.04),
    'Segura (sem falhas)': (1024, 0.10),
}
DEFAULT_LATENCY = 'Mínima (recomendado)'


def refresh_devices():
    """Relê a lista de dispositivos (só funciona sem stream aberto)."""
    try:
        sd._terminate()
        sd._initialize()
    except Exception:
        pass


def list_hostapis():
    """[(índice, nome)] das APIs de áudio que têm microfone ou saída."""
    out = []
    for i, h in enumerate(sd.query_hostapis()):
        if h['devices']:
            out.append((i, h['name']))
    return out


def default_hostapi():
    apis = list_hostapis()
    for pref in ('WASAPI', 'DirectSound', 'MME'):
        for i, n in apis:
            if pref in n:
                return i
    return apis[0][0] if apis else None


def list_devices(hostapi, kind):
    """[(índice, nome)] de entradas ('input') ou saídas ('output') da API."""
    key = 'max_%s_channels' % kind
    return [(i, d['name']) for i, d in enumerate(sd.query_devices())
            if d['hostapi'] == hostapi and d[key] > 0]


def default_device(hostapi, kind):
    h = sd.query_hostapis(hostapi)
    idx = h['default_%s_device' % kind]
    return idx if idx is not None and idx >= 0 else None


def guess_cable_output(devs):
    """Escolhe sozinho a saída do cabo virtual (VB-Cable / Voicemeeter), se existir."""
    for key in ('cable input', 'voicemeeter input', 'voicemeeter aux input', 'virtual'):
        for i, n in devs:
            if key in n.lower():
                return i
    return None


class Ring:
    """Buffer circular simples (monitor): escreve do callback de entrada, lê no de saída."""

    def __init__(self, size=1 << 16):
        self.buf = np.zeros(size, dtype=np.float32)
        self.size = size
        self.r = 0
        self.n = 0
        self.lock = threading.Lock()

    def clear(self):
        with self.lock:
            self.r = 0
            self.n = 0

    def write(self, x):
        with self.lock:
            m = len(x)
            if m >= self.size:
                x = x[-self.size + 1:]
                m = len(x)
            if self.n + m > self.size:  # estourou: descarta o mais antigo
                drop = self.n + m - self.size
                self.r = (self.r + drop) % self.size
                self.n -= drop
            w = (self.r + self.n) % self.size
            first = min(m, self.size - w)
            self.buf[w:w + first] = x[:first]
            if first < m:
                self.buf[:m - first] = x[first:]
            self.n += m

    def read(self, m):
        with self.lock:
            if self.n > 4 * m:  # evita acumular atraso se os relógios divergirem
                drop = self.n - 2 * m
                self.r = (self.r + drop) % self.size
                self.n -= drop
            k = min(m, self.n)
            out = np.zeros(m, dtype=np.float32)
            first = min(k, self.size - self.r)
            out[:first] = self.buf[self.r:self.r + first]
            if first < k:
                out[first:k] = self.buf[:k - first]
            self.r = (self.r + k) % self.size
            self.n -= k
            return out


class AudioManager:
    def __init__(self):
        self.engine = None
        self.stream = None
        self.mon_stream = None
        self.ring = Ring()
        self.monitor_gain = 0.0  # 0 = desligado
        self.xruns = 0
        self.error = None
        self.sr = 0
        self.info = ''

    @property
    def running(self):
        return self.stream is not None

    # ---- callbacks (thread do PortAudio) ----------------------------------
    def _callback(self, indata, outdata, frames, time_info, status):
        if status:
            self.xruns += 1
        try:
            if indata.shape[1] == 1:
                x = indata[:, 0].astype(np.float64)
            else:
                x = indata.mean(axis=1, dtype=np.float64)
            y = self.engine.process(x).astype(np.float32)
            outdata[:] = y[:, None]
            g = self.monitor_gain
            if g > 0.0 and self.mon_stream is not None:
                self.ring.write(y * g)
        except Exception as ex:  # nunca deixar a exceção subir ao PortAudio
            outdata.fill(0)
            self.error = repr(ex)

    def _mon_callback(self, outdata, frames, time_info, status):
        outdata[:] = self.ring.read(frames)[:, None]

    # ---- ciclo de vida -----------------------------------------------------
    def start(self, params, hostapi, in_dev, out_dev, mon_dev=None,
              latency_mode=DEFAULT_LATENCY, monitor_gain=0.0):
        """Abre o áudio. Retorna (ok, mensagem)."""
        self.stop()
        if in_dev is None or out_dev is None:
            return False, 'Escolha o microfone e a saída (cabo virtual).'
        block, lat = LATENCY_MODES.get(latency_mode, LATENCY_MODES[DEFAULT_LATENCY])
        api_name = sd.query_hostapis(hostapi)['name']
        din, dout = sd.query_devices(in_dev), sd.query_devices(out_dev)

        rates = []
        for r in (48000, int(din['default_samplerate']), 44100):
            if r not in rates:
                rates.append(r)
        combos = [(1, 2), (2, 2), (1, 1), (2, 1)]
        last_err = None
        for sr in rates:
            for in_ch, out_ch in combos:
                if in_ch > din['max_input_channels'] or out_ch > dout['max_output_channels']:
                    continue
                engine = VoiceEngine(sr, params)
                self.engine = engine
                extra = None
                if 'WASAPI' in api_name:
                    try:
                        extra = (sd.WasapiSettings(auto_convert=True),) * 2
                    except TypeError:
                        extra = None
                try:
                    st = sd.Stream(samplerate=sr, blocksize=block, device=(in_dev, out_dev),
                                   channels=(in_ch, out_ch), dtype='float32', latency=lat,
                                   callback=self._callback, extra_settings=extra)
                    self.xruns = 0
                    self.error = None
                    self.ring.clear()
                    self.monitor_gain = monitor_gain
                    if mon_dev is not None:
                        self._open_monitor(sr, block, lat, mon_dev, api_name)
                    st.start()
                    self.stream = st
                    self.sr = sr
                    lt = st.latency
                    lat_ms = (lt[0] + lt[1]) * 1000.0 if isinstance(lt, (tuple, list)) else lt * 1000.0
                    self.info = '%s | %d Hz | latência do driver ~%d ms' % (api_name, sr, lat_ms)
                    return True, self.info
                except Exception as ex:
                    last_err = ex
                    self._close_monitor()
        self.engine = None
        return False, ('Não consegui abrir o áudio com esses dispositivos.\n\n'
                       'Dica: troque a "API de áudio" (WASAPI / MME), confira se o cabo virtual '
                       '(VB-Cable) está instalado e feche outros programas que usem o microfone '
                       'em modo exclusivo.\n\nDetalhe técnico: %s' % last_err)

    def _open_monitor(self, sr, block, lat, mon_dev, api_name):
        extra = None
        if 'WASAPI' in api_name:
            try:
                extra = sd.WasapiSettings(auto_convert=True)
            except TypeError:
                extra = None
        ch = 2 if sd.query_devices(mon_dev)['max_output_channels'] >= 2 else 1
        self.mon_stream = sd.OutputStream(samplerate=sr, blocksize=block, device=mon_dev,
                                          channels=ch, dtype='float32', latency=lat,
                                          callback=self._mon_callback, extra_settings=extra)
        self.mon_stream.start()

    def _close_monitor(self):
        if self.mon_stream is not None:
            try:
                self.mon_stream.stop()
                self.mon_stream.close()
            except Exception:
                pass
            self.mon_stream = None

    def stop(self):
        st, self.stream = self.stream, None
        if st is not None:
            try:
                st.stop()
                st.close()
            except Exception:
                pass
        self._close_monitor()

    def cpu_load(self):
        try:
            return float(self.stream.cpu_load) if self.stream is not None else 0.0
        except Exception:
            return 0.0
