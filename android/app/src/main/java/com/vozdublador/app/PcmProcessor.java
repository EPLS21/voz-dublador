package com.vozdublador.app;

import java.nio.ByteBuffer;

/**
 * Ponte entre buffers PCM de um app (short[], float[], bytes 16 bits ou float) e o motor de
 * áudio. Sem nenhuma dependência do Android, para poder ser testado no PC (android/parity/PcmTest).
 * Se o buffer tiver mais de um canal, mistura para mono, processa e devolve igual em todos os canais.
 */
final class PcmProcessor {
    final Dsp.Engine eng;
    final int ch;
    final boolean floatPcm;
    private double[] mono = new double[0];

    PcmProcessor(Dsp.Engine eng, int channels, boolean floatPcm) {
        this.eng = eng;
        this.ch = Math.max(1, channels);
        this.floatPcm = floatPcm;
    }

    private double[] mono(int frames) {
        if (mono.length < frames) mono = new double[frames];
        return mono;
    }

    private static short toShort(double v) {
        long s = Math.round(v * 32768.0);
        return (short) Math.max(-32768, Math.min(32767, s));
    }

    private static float toFloat(double v) {
        return (float) Math.max(-1.0, Math.min(1.0, v));
    }

    /** {@code n} = quantidade de shorts válidos a partir de {@code off}. */
    void shorts(short[] a, int off, int n) {
        int frames = n / ch;
        double[] m = mono(frames);
        for (int f = 0; f < frames; f++) {
            double s = 0;
            for (int c = 0; c < ch; c++) s += a[off + f * ch + c];
            m[f] = s / ch / 32768.0;
        }
        eng.process(m, 0, m, 0, frames);
        for (int f = 0; f < frames; f++) {
            short v = toShort(m[f]);
            for (int c = 0; c < ch; c++) a[off + f * ch + c] = v;
        }
    }

    /** {@code n} = quantidade de floats válidos a partir de {@code off}. */
    void floats(float[] a, int off, int n) {
        int frames = n / ch;
        double[] m = mono(frames);
        for (int f = 0; f < frames; f++) {
            double s = 0;
            for (int c = 0; c < ch; c++) s += a[off + f * ch + c];
            m[f] = s / ch;
        }
        eng.process(m, 0, m, 0, frames);
        for (int f = 0; f < frames; f++) {
            float v = toFloat(m[f]);
            for (int c = 0; c < ch; c++) a[off + f * ch + c] = v;
        }
    }

    /**
     * Bytes PCM (16 bits ou float) em little-endian. O índice 0 de {@code bb} é a primeira amostra;
     * só são usados acessos absolutos (a posição do buffer não é alterada).
     */
    void bytes(ByteBuffer bb, int nBytes) {
        int w = floatPcm ? 4 : 2;
        int frames = nBytes / (w * ch);
        double[] m = mono(frames);
        for (int f = 0; f < frames; f++) {
            double s = 0;
            for (int c = 0; c < ch; c++) {
                int idx = (f * ch + c) * w;
                s += floatPcm ? bb.getFloat(idx) : bb.getShort(idx) / 32768.0;
            }
            m[f] = s / ch;
        }
        eng.process(m, 0, m, 0, frames);
        for (int f = 0; f < frames; f++) {
            for (int c = 0; c < ch; c++) {
                int idx = (f * ch + c) * w;
                if (floatPcm) bb.putFloat(idx, toFloat(m[f]));
                else bb.putShort(idx, toShort(m[f]));
            }
        }
    }
}
