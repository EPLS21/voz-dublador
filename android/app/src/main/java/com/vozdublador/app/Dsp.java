package com.vozdublador.app;

import java.util.HashMap;
import java.util.Map;

/**
 * Motor de áudio do Voz Dublador: porte fiel do dsp.py (PC) para Java, sem nenhuma
 * dependência do Android. A equivalência com o motor Python é verificada por
 * tools/android_parity.py (mesma entrada -> mesma saída).
 *
 * Cadeia: ganho -> HPF -> redução de ruído -> gate -> nivelador -> EQ 6 bandas -> de-esser
 *         -> compressor -> saturação -> efeitos -> volume de saída -> limitador
 */
public final class Dsp {
    private Dsp() {}

    public static final int BLOCK = 256;
    private static final double TWO_PI = 2.0 * Math.PI;
    private static final double[] HPF_Q = {0.5412, 1.3066};
    private static final double[] EQ_Q = {0.7071, 1.0, 1.0, 0.9, 0.9, 0.7071};
    private static final String[] EQ_TYPES = {"lowshelf", "peaking", "peaking", "peaking", "peaking", "highshelf"};
    private static final double DEESS_Q = 1.1;

    // ------------------------------------------------------------------ utilidades
    static double db2lin(double db) { return Math.pow(10.0, db / 20.0); }

    static double lin2db(double x) { return 20.0 * Math.log10(Math.max(x, 1e-10)); }

    static double tcCoef(double ms, double rate) {
        if (ms <= 0.0) return 0.0;
        return Math.exp(-1.0 / (ms * 0.001 * rate));
    }

    static double mod1(double v) { return v - Math.floor(v); }

    static int floorMod(long a, int m) {
        long r = a % m;
        if (r < 0) r += m;
        return (int) r;
    }

    static void subRms(double[] x, int sub, double[] out) {
        int k = BLOCK / sub;
        for (int j = 0; j < k; j++) {
            double s = 0.0;
            int o = j * sub;
            for (int i = 0; i < sub; i++) {
                double v = x[o + i];
                s += v * v;
            }
            out[j] = Math.sqrt(s / sub + 1e-20);
        }
    }

    /** Ganho por amostra, interpolando linearmente entre centros de sub-blocos. */
    static void interpGain(double prev, double[] vals, int k, int sub, double[] out) {
        for (int s = 0; s < BLOCK; s++) {
            double u = (s + 0.5 * sub) / sub;
            int j = (int) Math.floor(u);
            double v;
            if (j >= k) {
                v = vals[k - 1];
            } else {
                double a = (j == 0) ? prev : vals[j - 1];
                double b = vals[j];
                v = a + (b - a) * (u - j);
            }
            out[s] = v;
        }
    }

    static void softClip(double[] x, double ceil) {
        double t = 0.85 * ceil;
        for (int i = 0; i < BLOCK; i++) {
            double ax = Math.abs(x[i]);
            if (ax > t) {
                double d = (ax - t) / (ceil - t);
                x[i] = Math.signum(x[i]) * (t + (ceil - t) * Math.tanh(d));
            }
        }
    }

    /** Coeficientes [b0 b1 b2 1 a1 a2] (Audio EQ Cookbook). */
    static double[] biquad(String kind, double fs, double f0, double q, double gainDb) {
        f0 = Math.min(Math.max(f0, 10.0), fs * 0.45);
        double A = Math.pow(10.0, gainDb / 40.0);
        double w0 = TWO_PI * f0 / fs;
        double cw = Math.cos(w0), sw = Math.sin(w0);
        double alpha = sw / (2.0 * q);
        double b0, b1, b2, a0, a1, a2;
        switch (kind) {
            case "lowpass":
                b0 = (1 - cw) / 2; b1 = 1 - cw; b2 = (1 - cw) / 2;
                a0 = 1 + alpha; a1 = -2 * cw; a2 = 1 - alpha;
                break;
            case "highpass":
                b0 = (1 + cw) / 2; b1 = -(1 + cw); b2 = (1 + cw) / 2;
                a0 = 1 + alpha; a1 = -2 * cw; a2 = 1 - alpha;
                break;
            case "bandpass":
                b0 = alpha; b1 = 0.0; b2 = -alpha;
                a0 = 1 + alpha; a1 = -2 * cw; a2 = 1 - alpha;
                break;
            case "peaking":
                b0 = 1 + alpha * A; b1 = -2 * cw; b2 = 1 - alpha * A;
                a0 = 1 + alpha / A; a1 = -2 * cw; a2 = 1 - alpha / A;
                break;
            case "lowshelf": {
                double s = 2.0 * Math.sqrt(A) * alpha;
                b0 = A * ((A + 1) - (A - 1) * cw + s);
                b1 = 2 * A * ((A - 1) - (A + 1) * cw);
                b2 = A * ((A + 1) - (A - 1) * cw - s);
                a0 = (A + 1) + (A - 1) * cw + s;
                a1 = -2 * ((A - 1) + (A + 1) * cw);
                a2 = (A + 1) + (A - 1) * cw - s;
                break;
            }
            case "highshelf": {
                double s = 2.0 * Math.sqrt(A) * alpha;
                b0 = A * ((A + 1) + (A - 1) * cw + s);
                b1 = -2 * A * ((A - 1) + (A + 1) * cw);
                b2 = A * ((A + 1) + (A - 1) * cw - s);
                a0 = (A + 1) - (A - 1) * cw + s;
                a1 = 2 * ((A - 1) - (A + 1) * cw);
                a2 = (A + 1) - (A - 1) * cw - s;
                break;
            }
            default:
                throw new IllegalArgumentException(kind);
        }
        return new double[]{b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0};
    }

    static double[][] hpfSos(double fs, double f) {
        return new double[][]{biquad("highpass", fs, f, HPF_Q[0], 0), biquad("highpass", fs, f, HPF_Q[1], 0)};
    }

    static double[][] eqSos(P p, double fs) {
        double[][] r = new double[6][];
        for (int i = 0; i < 6; i++) r[i] = biquad(EQ_TYPES[i], fs, p.eqF[i], EQ_Q[i], p.eqG[i]);
        return r;
    }

    /** Resposta (dB) do HPF + EQ numa frequência; usada para desenhar a curva do EQ. */
    public static double responseDb(Map<String, Double> params, int sr, double f) {
        P p = P.from(params);
        double w = TWO_PI * f / sr;
        double c1 = Math.cos(w), s1 = -Math.sin(w), c2 = Math.cos(2 * w), s2 = -Math.sin(2 * w);
        double mag = 1.0;
        double[][][] groups = {p.hpfOn ? hpfSos(sr, p.hpfFreq) : new double[0][], p.eqOn ? eqSos(p, sr) : new double[0][]};
        for (double[][] g : groups) {
            for (double[] r : g) {
                double nr = r[0] + r[1] * c1 + r[2] * c2, ni = r[1] * s1 + r[2] * s2;
                double dr = 1 + r[4] * c1 + r[5] * c2, di = r[4] * s1 + r[5] * s2;
                mag *= Math.hypot(nr, ni) / Math.hypot(dr, di);
            }
        }
        return 20.0 * Math.log10(Math.max(mag, 1e-6));
    }

    // ------------------------------------------------------------------ parâmetros
    /** Instantâneo tipado dos parâmetros (as chaves são as mesmas do dsp.py). */
    public static final class P {
        public boolean bypass, mute, fxOn, hpfOn, gateOn, agcOn, eqOn, deessOn, compOn, limOn;
        public double inGain, outGain, hpfFreq, nrAmount, gateThr, gateRange, gateHold, gateRelease, agcTarget;
        public double deessFreq, deessThr, deessMax;
        public double compThr, compRatio, compAttack, compRelease, compKnee, compMakeup, satAmount;
        public double pitchSemi, pitchMix, chorusMix, chorusRate, chorusDepth, flangerMix, flangerRate, flangerDepth;
        public double robotMix, robotFreq, radioMix, distAmt, echoMix, echoTime, echoFb;
        public double reverbMix, reverbSize, reverbDamp, limCeil;
        public final double[] eqF = new double[6];
        public final double[] eqG = new double[6];

        static double g(Map<String, Double> m, String k) {
            Double v = m.get(k);
            if (v == null) v = Presets.DEFAULTS.get(k);
            return v == null ? 0.0 : v;
        }

        static boolean b(Map<String, Double> m, String k) { return g(m, k) >= 0.5; }

        public static P from(Map<String, Double> m) {
            P p = new P();
            p.bypass = b(m, "bypass"); p.mute = b(m, "mute"); p.fxOn = b(m, "fx_on");
            p.inGain = g(m, "in_gain"); p.outGain = g(m, "out_gain");
            p.hpfOn = b(m, "hpf_on"); p.hpfFreq = g(m, "hpf_freq");
            p.nrAmount = g(m, "nr_amount");
            p.gateOn = b(m, "gate_on"); p.gateThr = g(m, "gate_thr"); p.gateRange = g(m, "gate_range");
            p.gateHold = g(m, "gate_hold"); p.gateRelease = g(m, "gate_release");
            p.agcOn = b(m, "agc_on"); p.agcTarget = g(m, "agc_target");
            p.eqOn = b(m, "eq_on");
            for (int i = 0; i < 6; i++) {
                p.eqF[i] = g(m, "eq" + (i + 1) + "_f");
                p.eqG[i] = g(m, "eq" + (i + 1) + "_g");
            }
            p.deessOn = b(m, "deess_on"); p.deessFreq = g(m, "deess_freq");
            p.deessThr = g(m, "deess_thr"); p.deessMax = g(m, "deess_max");
            p.compOn = b(m, "comp_on"); p.compThr = g(m, "comp_thr"); p.compRatio = g(m, "comp_ratio");
            p.compAttack = g(m, "comp_attack"); p.compRelease = g(m, "comp_release");
            p.compKnee = g(m, "comp_knee"); p.compMakeup = g(m, "comp_makeup");
            p.satAmount = g(m, "sat_amount");
            p.pitchSemi = g(m, "pitch_semi"); p.pitchMix = g(m, "pitch_mix");
            p.chorusMix = g(m, "chorus_mix"); p.chorusRate = g(m, "chorus_rate"); p.chorusDepth = g(m, "chorus_depth");
            p.flangerMix = g(m, "flanger_mix"); p.flangerRate = g(m, "flanger_rate"); p.flangerDepth = g(m, "flanger_depth");
            p.robotMix = g(m, "robot_mix"); p.robotFreq = g(m, "robot_freq");
            p.radioMix = g(m, "radio_mix"); p.distAmt = g(m, "dist_amt");
            p.echoMix = g(m, "echo_mix"); p.echoTime = g(m, "echo_time"); p.echoFb = g(m, "echo_fb");
            p.reverbMix = g(m, "reverb_mix"); p.reverbSize = g(m, "reverb_size"); p.reverbDamp = g(m, "reverb_damp");
            p.limOn = b(m, "lim_on"); p.limCeil = g(m, "lim_ceil");
            return p;
        }
    }

    // ------------------------------------------------------------------ filtro SOS (DF2T, igual ao scipy.sosfilt)
    static final class Sos {
        double[][] c;
        double[] z;

        Sos(double[][] rows) { set(rows); }

        void set(double[][] rows) {
            if (c == null || c.length != rows.length) z = new double[rows.length * 2];
            c = rows;
        }

        void reset() { z = new double[c.length * 2]; }

        void process(double[] x) {
            for (int s = 0; s < c.length; s++) {
                double[] r = c[s];
                double b0 = r[0], b1 = r[1], b2 = r[2], a1 = r[4], a2 = r[5];
                double z0 = z[2 * s], z1 = z[2 * s + 1];
                for (int i = 0; i < BLOCK; i++) {
                    double xi = x[i];
                    double y = b0 * xi + z0;
                    z0 = b1 * xi - a1 * y + z1;
                    z1 = b2 * xi - a2 * y;
                    x[i] = y;
                }
                z[2 * s] = z0;
                z[2 * s + 1] = z1;
            }
        }
    }

    // ------------------------------------------------------------------ FFT radix-2
    static final class Fft {
        final int n;
        final double[] cs, sn;
        final int[] rev;

        Fft(int n) {
            this.n = n;
            cs = new double[n / 2];
            sn = new double[n / 2];
            for (int i = 0; i < n / 2; i++) {
                cs[i] = Math.cos(TWO_PI * i / n);
                sn[i] = -Math.sin(TWO_PI * i / n);
            }
            rev = new int[n];
            int bits = Integer.numberOfTrailingZeros(n);
            for (int i = 0; i < n; i++) rev[i] = Integer.reverse(i) >>> (32 - bits);
        }

        void transform(double[] re, double[] im, boolean inverse) {
            for (int i = 0; i < n; i++) {
                int j = rev[i];
                if (j > i) {
                    double t = re[i]; re[i] = re[j]; re[j] = t;
                    t = im[i]; im[i] = im[j]; im[j] = t;
                }
            }
            for (int len = 2; len <= n; len <<= 1) {
                int half = len >> 1, step = n / len;
                for (int i = 0; i < n; i += len) {
                    for (int k = 0; k < half; k++) {
                        double wr = cs[k * step];
                        double wi = inverse ? -sn[k * step] : sn[k * step];
                        int a = i + k, b = a + half;
                        double xr = re[b] * wr - im[b] * wi;
                        double xi = re[b] * wi + im[b] * wr;
                        re[b] = re[a] - xr;
                        im[b] = im[a] - xi;
                        re[a] += xr;
                        im[a] += xi;
                    }
                }
            }
            if (inverse) {
                for (int i = 0; i < n; i++) { re[i] /= n; im[i] /= n; }
            }
        }
    }

    // ------------------------------------------------------------------ redução de ruído espectral
    static final class Denoiser {
        static final int N = 2 * BLOCK;
        static final int NB = N / 2 + 1;
        final int sr;
        final double[] win = new double[N];
        final double leak;
        final Fft fft = new Fft(N);
        double[] profile;
        double[] prev, tail, noise, ps, gs, calAcc;
        int calLeft, calN;
        final double[] re = new double[N], im = new double[N], pw = new double[NB], g = new double[NB], gp = new double[NB + 2];

        Denoiser(int sr) {
            this.sr = sr;
            for (int i = 0; i < N; i++) win[i] = Math.sqrt(0.5 - 0.5 * Math.cos(TWO_PI * i / N));
            leak = Math.pow(10.0, 3.0 / 10.0 / ((double) sr / BLOCK));
            reset();
        }

        void reset() {
            prev = new double[BLOCK];
            tail = new double[BLOCK];
            noise = null;
            ps = null;
            gs = new double[NB];
            java.util.Arrays.fill(gs, 1.0);
            calLeft = 0;
            calAcc = new double[NB];
            calN = 0;
        }

        void calibrate(double seconds) {
            calLeft = Math.max(1, (int) (seconds * sr / BLOCK));
            calAcc = new double[NB];
            calN = 0;
        }

        void clearProfile() { profile = null; }

        boolean calibrating() { return calLeft > 0; }

        void process(double[] x, double amount) {
            boolean cal = calLeft > 0;
            if (amount <= 0.0 && !cal) {
                System.arraycopy(x, 0, prev, 0, BLOCK);
                java.util.Arrays.fill(tail, 0.0);
                return;
            }
            for (int i = 0; i < BLOCK; i++) {
                re[i] = prev[i] * win[i];
                re[BLOCK + i] = x[i] * win[BLOCK + i];
            }
            java.util.Arrays.fill(im, 0.0);
            System.arraycopy(x, 0, prev, 0, BLOCK);
            fft.transform(re, im, false);
            for (int k = 0; k < NB; k++) pw[k] = re[k] * re[k] + im[k] * im[k];
            if (noise == null) {
                noise = new double[NB];
                ps = new double[NB];
                for (int k = 0; k < NB; k++) { noise[k] = pw[k] + 1e-12; ps[k] = pw[k]; }
            }
            for (int k = 0; k < NB; k++) {
                ps[k] = 0.7 * ps[k] + 0.3 * pw[k];
                noise[k] = Math.min(ps[k], noise[k] * leak) + 1e-14;
            }
            if (cal) {
                for (int k = 0; k < NB; k++) calAcc[k] += pw[k];
                calN++;
                calLeft--;
                if (calLeft == 0 && calN > 0) {
                    profile = new double[NB];
                    for (int k = 0; k < NB; k++) profile[k] = calAcc[k] / calN;
                }
            }
            if (amount <= 0.0) {
                java.util.Arrays.fill(tail, 0.0);
                return;
            }
            double alpha = 1.0 + 2.0 * amount;
            double floor = Math.pow(10.0, -(6.0 + 24.0 * amount) / 20.0);
            for (int k = 0; k < NB; k++) {
                double nEst = noise[k] * 2.0;
                if (profile != null) nEst = Math.max(nEst, profile[k]);
                double mag = Math.sqrt(pw[k]);
                double nm = Math.sqrt(nEst);
                double v = 1.0 - alpha * nm / (mag + 1e-12);
                g[k] = Math.min(Math.max(v, floor), 1.0);
            }
            gp[0] = g[0];
            gp[NB + 1] = g[NB - 1];
            System.arraycopy(g, 0, gp, 1, NB);
            for (int k = 0; k < NB; k++) {
                double sm = 0.25 * gp[k] + 0.5 * gp[k + 1] + 0.25 * gp[k + 2];
                gs[k] = (sm > gs[k]) ? 0.4 * gs[k] + 0.6 * sm : 0.85 * gs[k] + 0.15 * sm;
            }
            // espectro modificado -> sinal (irfft: bins DC e Nyquist reais)
            for (int k = 0; k < NB; k++) { re[k] *= gs[k]; im[k] *= gs[k]; }
            im[0] = 0.0;
            im[NB - 1] = 0.0;
            for (int k = 1; k < NB - 1; k++) { re[N - k] = re[k]; im[N - k] = -im[k]; }
            fft.transform(re, im, true);
            for (int i = 0; i < BLOCK; i++) {
                x[i] = tail[i] + re[i] * win[i];
                tail[i] = re[BLOCK + i] * win[BLOCK + i];
            }
        }
    }

    // ------------------------------------------------------------------ dinâmica
    static final class Gate {
        static final int SUB = 64, K = BLOCK / SUB;
        final double rate;
        double gainDb, prev;
        boolean open;
        int hold;
        final double[] lvl = new double[K], out = new double[K], lin = new double[K], gl = new double[BLOCK];

        Gate(int sr) { rate = (double) sr / SUB; reset(); }

        void reset() { gainDb = 0.0; open = true; hold = 0; prev = 1.0; }

        boolean process(double[] x, P p) {
            if (!p.gateOn) { reset(); return true; }
            subRms(x, SUB, lvl);
            double thr = p.gateThr, rng = Math.min(p.gateRange, 0.0);
            double att = tcCoef(1.5, rate), rel = tcCoef(p.gateRelease, rate);
            int holdN = (int) Math.rint(p.gateHold * 0.001 * rate);
            double g = gainDb;
            for (int i = 0; i < K; i++) {
                double l = lin2db(lvl[i]);
                if (l > thr) { open = true; hold = holdN; }
                else if (hold > 0) { hold--; }
                else if (l < thr - 4.0) { open = false; }
                double tgt = open ? 0.0 : rng;
                double c = (tgt > g) ? att : rel;
                g = c * g + (1.0 - c) * tgt;
                out[i] = g;
            }
            gainDb = g;
            for (int i = 0; i < K; i++) lin[i] = Math.pow(10.0, out[i] / 20.0);
            interpGain(prev, lin, K, SUB, gl);
            prev = lin[K - 1];
            for (int i = 0; i < BLOCK; i++) x[i] *= gl[i];
            return open;
        }
    }

    static final class Agc {
        final double rate;
        double gainDb;

        Agc(int sr) { rate = (double) sr / BLOCK; }

        void reset() { gainDb = 0.0; }

        void process(double[] x, P p, boolean gateOpen) {
            if (!p.agcOn) { gainDb = 0.0; return; }
            double s = 0.0;
            for (int i = 0; i < BLOCK; i++) s += x[i] * x[i];
            double lvl = lin2db(Math.sqrt(s / BLOCK + 1e-20));
            double g0 = gainDb, g1;
            if (gateOpen && lvl > Math.max(p.gateThr, -60.0)) {
                double desired = Math.min(Math.max(p.agcTarget - lvl, -12.0), 18.0);
                double c = (desired < g0) ? tcCoef(250.0, rate) : tcCoef(1500.0, rate);
                g1 = c * g0 + (1.0 - c) * desired;
            } else {
                g1 = g0;
            }
            gainDb = g1;
            for (int i = 0; i < BLOCK; i++) {
                double gd = g0 + (g1 - g0) * i / (BLOCK - 1);
                x[i] *= Math.pow(10.0, gd / 20.0);
            }
        }
    }

    static final class DeEsser {
        static final int SUB = 64, K = BLOCK / SUB;
        final int sr;
        final double rate;
        final Sos bp;
        double red, prev, lastGr;
        final double[] hi = new double[BLOCK], lvl = new double[K], out = new double[K], gains = new double[K], gl = new double[BLOCK];

        DeEsser(int sr) {
            this.sr = sr;
            rate = (double) sr / SUB;
            bp = new Sos(new double[][]{biquad("bandpass", sr, 6500.0, DEESS_Q, 0)});
            resetState();
        }

        void resetState() { red = 0.0; prev = 1.0; lastGr = 0.0; }

        void reset() { bp.reset(); resetState(); }

        void update(P p) { bp.set(new double[][]{biquad("bandpass", sr, p.deessFreq, DEESS_Q, 0)}); }

        void process(double[] x, P p) {
            if (!p.deessOn) { resetState(); return; }
            System.arraycopy(x, 0, hi, 0, BLOCK);
            bp.process(hi);
            subRms(hi, SUB, lvl);
            double att = tcCoef(1.0, rate), rel = tcCoef(40.0, rate);
            double r = red, mn = 0.0;
            for (int i = 0; i < K; i++) {
                double over = Math.max(lin2db(lvl[i]) - p.deessThr, 0.0);
                double t = -Math.min(over * 0.75, Math.max(p.deessMax, 0.0));
                double c = (t < r) ? att : rel;
                r = c * r + (1.0 - c) * t;
                gains[i] = Math.pow(10.0, r / 20.0);
                if (r < mn) mn = r;
            }
            red = r;
            lastGr = mn;
            interpGain(prev, gains, K, SUB, gl);
            prev = gains[K - 1];
            for (int i = 0; i < BLOCK; i++) x[i] = x[i] - (1.0 - gl[i]) * hi[i];
        }
    }

    static final class Compressor {
        static final int SUB = 64, K = BLOCK / SUB;
        final double rate;
        double red, prev, lastGr;
        final double[] lvl = new double[K], gains = new double[K], gl = new double[BLOCK];

        Compressor(int sr) { rate = (double) sr / SUB; reset(); }

        void reset() { red = 0.0; prev = 1.0; lastGr = 0.0; }

        void process(double[] x, P p) {
            if (!p.compOn) { reset(); return; }
            subRms(x, SUB, lvl);
            double slope = 1.0 / Math.max(p.compRatio, 1.0) - 1.0;
            double knee = Math.max(p.compKnee, 0.0);
            double att = tcCoef(p.compAttack, rate), rel = tcCoef(p.compRelease, rate);
            double r = red, mn = 0.0;
            for (int i = 0; i < K; i++) {
                double over = lin2db(lvl[i] * 1.4142) - p.compThr;
                double t;
                if (knee > 0.01) {
                    if (over <= -knee / 2.0) t = 0.0;
                    else if (over >= knee / 2.0) t = slope * over;
                    else t = slope * (over + knee / 2.0) * (over + knee / 2.0) / (2.0 * knee);
                } else {
                    t = over > 0.0 ? slope * over : 0.0;
                }
                double c = (t < r) ? att : rel;
                r = c * r + (1.0 - c) * t;
                gains[i] = Math.pow(10.0, (r + p.compMakeup) / 20.0);
                if (r < mn) mn = r;
            }
            red = r;
            lastGr = mn;
            interpGain(prev, gains, K, SUB, gl);
            prev = gains[K - 1];
            for (int i = 0; i < BLOCK; i++) x[i] *= gl[i];
        }
    }

    static void saturate(double[] x, double amount) {
        if (amount <= 0.0) return;
        double d = 1.0 + 3.0 * amount;
        for (int i = 0; i < BLOCK; i++) x[i] = (1.0 - amount) * x[i] + amount * Math.tanh(d * x[i]) / d;
    }

    static final class Limiter {
        static final int SUB = 32, K = BLOCK / SUB;
        final double rate;
        double g, lastG;
        final double[] gs = new double[K], knots = new double[K + 1];

        Limiter(int sr) { rate = (double) sr / SUB; reset(); }

        void reset() { g = 1.0; lastG = 1.0; }

        void process(double[] x, P p) {
            double ceil = db2lin(Math.min(p.limCeil, 0.0));
            if (p.limOn) {
                double rel = tcCoef(90.0, rate);
                double gg = g;
                for (int j = 0; j < K; j++) {
                    double pk = 0.0;
                    for (int i = 0; i < SUB; i++) pk = Math.max(pk, Math.abs(x[j * SUB + i]));
                    double need = Math.min(1.0, ceil / Math.max(pk, 1e-9));
                    if (need < gg) {
                        gg = need;
                    } else {
                        gg = rel * gg + (1.0 - rel) * need;
                        if (gg > need) gg = need;
                    }
                    gs[j] = gg;
                }
                g = gg;
                knots[0] = Math.min(lastG, gs[0]);
                for (int j = 1; j < K; j++) knots[j] = Math.min(gs[j - 1], gs[j]);
                knots[K] = gs[K - 1];
                lastG = gs[K - 1];
                for (int s = 0; s < BLOCK; s++) {
                    double u = (double) s / SUB;
                    int j = (int) Math.floor(u);
                    double v = knots[j] + (knots[j + 1] - knots[j]) * (u - j);
                    x[s] *= v;
                }
            }
            softClip(x, ceil);
            for (int i = 0; i < BLOCK; i++) x[i] = Math.min(1.0, Math.max(-1.0, x[i]));
        }
    }

    // ------------------------------------------------------------------ efeitos
    static final class PitchShifter {
        final int W, L;
        double[] buf;
        int wp;
        double phase;
        final double[] wet = new double[BLOCK];

        PitchShifter(int sr) { W = (int) (0.045 * sr); L = W + 2 * BLOCK; reset(); }

        void reset() { buf = new double[L]; wp = 0; phase = 0.0; }

        void process(double[] x, double semi, double mix) {
            double r = Math.pow(2.0, semi / 12.0);
            double inc = (1.0 - r) / W;
            for (int i = 0; i < BLOCK; i++) buf[(wp + i) % L] = x[i];
            java.util.Arrays.fill(wet, 0.0);
            double lastPh = 0.0;
            for (int i = 0; i < BLOCK; i++) {
                double ph0 = mod1(phase + (i + 1.0) * inc);
                if (i == BLOCK - 1) lastPh = ph0;
                for (int tap = 0; tap < 2; tap++) {
                    double ph = (tap == 0) ? ph0 : mod1(ph0 + 0.5);
                    double pos = wp + (double) i - ph * W;
                    long i0 = (long) Math.floor(pos);
                    double fr = pos - i0;
                    double v = buf[floorMod(i0, L)] * (1.0 - fr) + buf[floorMod(i0 + 1, L)] * fr;
                    double s = Math.sin(Math.PI * ph);
                    wet[i] += v * s * s;
                }
            }
            phase = lastPh;
            wp = (wp + BLOCK) % L;
            for (int i = 0; i < BLOCK; i++) x[i] = x[i] * (1.0 - mix) + wet[i] * mix;
        }
    }

    static final class ModDelay {
        final int sr, L;
        double[] buf;
        int wp;
        double ph;
        final double[] wet = new double[BLOCK];

        ModDelay(int sr) { this.sr = sr; L = (int) (sr * 45.0 / 1000.0) + 2 * BLOCK; reset(); }

        void reset() { buf = new double[L]; wp = 0; ph = 0.0; }

        void process(double[] x, double baseMs, double depthMs, double rate, int voices, double mix) {
            for (int i = 0; i < BLOCK; i++) buf[(wp + i) % L] = x[i];
            java.util.Arrays.fill(wet, 0.0);
            for (int v = 0; v < voices; v++) {
                for (int i = 0; i < BLOCK; i++) {
                    double lfo = Math.sin(TWO_PI * (ph + (double) v / voices + rate * i / sr));
                    double d = (baseMs + depthMs * lfo) * sr / 1000.0;
                    double pos = wp + (double) i - d;
                    long i0 = (long) Math.floor(pos);
                    double fr = pos - i0;
                    wet[i] += buf[floorMod(i0, L)] * (1.0 - fr) + buf[floorMod(i0 + 1, L)] * fr;
                }
            }
            for (int i = 0; i < BLOCK; i++) wet[i] /= voices;
            ph = mod1(ph + rate * BLOCK / sr);
            wp = (wp + BLOCK) % L;
            for (int i = 0; i < BLOCK; i++) x[i] = x[i] * (1.0 - 0.5 * mix) + wet[i] * (0.5 * mix);
        }
    }

    static final class RingMod {
        final int sr;
        double ph;

        RingMod(int sr) { this.sr = sr; }

        void reset() { ph = 0.0; }

        void process(double[] x, double freq, double mix) {
            double last = 0.0;
            for (int i = 0; i < BLOCK; i++) {
                double p = ph + freq / sr * (i + 1.0);
                last = p;
                double car = Math.sin(TWO_PI * p);
                x[i] = x[i] * (1.0 - mix) + x[i] * car * mix;
            }
            ph = mod1(last);
        }
    }

    static final class Radio {
        final Sos f;
        final double[] y = new double[BLOCK];

        Radio(int sr) {
            f = new Sos(new double[][]{biquad("highpass", sr, 380.0, 0.7071, 0), biquad("highpass", sr, 380.0, 0.7071, 0),
                    biquad("lowpass", sr, 3300.0, 0.7071, 0), biquad("lowpass", sr, 3300.0, 0.7071, 0)});
        }

        void reset() { f.reset(); }

        void process(double[] x, double mix) {
            System.arraycopy(x, 0, y, 0, BLOCK);
            f.process(y);
            for (int i = 0; i < BLOCK; i++) {
                double t = Math.tanh(2.2 * y[i]) / 2.2 * 2.2;
                x[i] = x[i] * (1.0 - mix) + t * mix;
            }
        }
    }

    static void distort(double[] x, double amt) {
        double drive = 1.0 + 30.0 * amt;
        double w = Math.min(1.0, amt * 3.0);
        for (int i = 0; i < BLOCK; i++) {
            double y = Math.tanh(drive * x[i]) / (1.0 + 2.5 * amt);
            x[i] = x[i] * (1.0 - w) + y * w;
        }
    }

    static final class Echo {
        final int sr, M;
        final double a;
        double[] buf;
        int wp;
        double z;

        Echo(int sr) {
            this.sr = sr;
            M = (int) (sr * 1.05) + 2 * BLOCK;
            a = Math.exp(-2.0 * Math.PI * 3500.0 / sr);
            reset();
        }

        void reset() { buf = new double[M]; wp = 0; z = 0.0; }

        void process(double[] x, double timeMs, double fb, double mix) {
            int D = Math.max((int) (timeMs * sr / 1000.0), BLOCK);
            for (int i = 0; i < BLOCK; i++) {
                double wet = buf[floorMod((long) wp - D + i, M)];
                z = (1.0 - a) * wet + a * z;
                buf[(wp + i) % M] = x[i] + fb * z;
                x[i] = x[i] + mix * wet;
            }
            wp = (wp + BLOCK) % M;
        }
    }

    static final class Reverb {
        static final int[] COMB = {1116, 1188, 1277, 1356, 1422, 1491, 1557, 1617};
        static final int[] AP = {556, 441, 341, 225};
        static final double WET_GAIN = 0.05;
        final int[] cd = new int[COMB.length], ad = new int[AP.length];
        double[][] cbuf, abuf;
        int[] cptr, aptr;
        double[] cz;
        final double[] acc = new double[BLOCK], src = new double[BLOCK];

        Reverb(int sr) {
            double sc = sr / 44100.0;
            for (int i = 0; i < COMB.length; i++) cd[i] = Math.max((int) (COMB[i] * sc), BLOCK);
            for (int i = 0; i < AP.length; i++) ad[i] = Math.max((int) (AP[i] * sc), BLOCK);
            reset();
        }

        void reset() {
            cbuf = new double[cd.length][];
            abuf = new double[ad.length][];
            for (int i = 0; i < cd.length; i++) cbuf[i] = new double[cd[i]];
            for (int i = 0; i < ad.length; i++) abuf[i] = new double[ad[i]];
            cptr = new int[cd.length];
            aptr = new int[ad.length];
            cz = new double[cd.length];
        }

        void process(double[] x, double size, double damp, double mix) {
            double fb = 0.70 + 0.28 * size;
            double d = damp * 0.4;
            java.util.Arrays.fill(acc, 0.0);
            System.arraycopy(x, 0, src, 0, BLOCK);
            for (int c = 0; c < cd.length; c++) {
                int D = cd[c];
                double z = cz[c];
                for (int i = 0; i < BLOCK; i++) {
                    int idx = (cptr[c] + i) % D;
                    double out = cbuf[c][idx];
                    z = (1.0 - d) * out + d * z;
                    cbuf[c][idx] = src[i] + z * fb;
                    acc[i] += out;
                }
                cz[c] = z;
                cptr[c] = (cptr[c] + BLOCK) % D;
            }
            for (int j = 0; j < ad.length; j++) {
                int D = ad[j];
                for (int i = 0; i < BLOCK; i++) {
                    int idx = (aptr[j] + i) % D;
                    double bo = abuf[j][idx];
                    double y = -acc[i] + bo;
                    abuf[j][idx] = acc[i] + bo * 0.5;
                    acc[i] = y;
                }
                aptr[j] = (aptr[j] + BLOCK) % D;
            }
            for (int i = 0; i < BLOCK; i++) x[i] = src[i] + mix * acc[i] * WET_GAIN;
        }
    }

    // ------------------------------------------------------------------ motor
    public static final class Meters {
        public double inDb, outDb, grDb, agcDb;
        public boolean gateOpen, calibrating, hasProfile;
    }

    public static final class Engine {
        public final int sr;
        private volatile P params;
        private volatile Map<String, Double> raw;
        private P applied;
        private final Sos hpf;
        private final Denoiser nr;
        private final Gate gate;
        private final Agc agc;
        private final Sos eq;
        private final DeEsser deess;
        private final Compressor comp;
        private final Limiter lim;
        private final PitchShifter pitch;
        private final ModDelay chorus, flanger;
        private final RingMod robot;
        private final Radio radio;
        private final Echo echo;
        private final Reverb reverb;
        private final boolean[] fxActive = new boolean[7];
        private final double[] gState = {1.0, 1.0};
        private final double[] blk = new double[BLOCK];
        private double[] inBuf = new double[BLOCK * 8], outBuf = new double[BLOCK * 8];
        private int inCount, outCount;
        private boolean primed;
        private volatile double pkIn, pkOut;
        private boolean gateOpen = true;

        public Engine(int sr, Map<String, Double> params) {
            this.sr = sr;
            this.raw = new HashMap<>(params);
            this.params = P.from(raw);
            hpf = new Sos(hpfSos(sr, 90.0));
            nr = new Denoiser(sr);
            gate = new Gate(sr);
            agc = new Agc(sr);
            P d = P.from(Presets.DEFAULTS);
            eq = new Sos(eqSos(d, sr));
            deess = new DeEsser(sr);
            comp = new Compressor(sr);
            lim = new Limiter(sr);
            pitch = new PitchShifter(sr);
            chorus = new ModDelay(sr);
            flanger = new ModDelay(sr);
            robot = new RingMod(sr);
            radio = new Radio(sr);
            echo = new Echo(sr);
            reverb = new Reverb(sr);
        }

        /** Troca atômica (seguro chamar da interface enquanto o áudio roda). */
        public synchronized void setParams(Map<String, Double> update) {
            HashMap<String, Double> merged = new HashMap<>(raw);
            merged.putAll(update);
            raw = merged;
            params = P.from(merged);
        }

        public void startCalibration(double seconds) { nr.calibrate(seconds); }

        public void clearNoiseProfile() { nr.clearProfile(); }

        public double latencyMs() {
            P p = params;
            double extra = 0.0;
            if (p.nrAmount > 0) extra += BLOCK * 1000.0 / sr;
            if (p.fxOn && Math.abs(p.pitchSemi) > 0.01 && p.pitchMix > 0) extra += 22.0;
            return extra;
        }

        public Meters readMeters() {
            Meters m = new Meters();
            m.inDb = lin2db(pkIn);
            m.outDb = lin2db(pkOut);
            m.grDb = comp.lastGr + deess.lastGr;
            m.gateOpen = gateOpen;
            m.agcDb = agc.gainDb;
            m.calibrating = nr.calibrating();
            m.hasProfile = nr.profile != null;
            pkIn = 0.0;
            pkOut = 0.0;
            return m;
        }

        public void reset() {
            hpf.reset(); nr.reset(); gate.reset(); agc.reset(); eq.reset(); deess.reset(); comp.reset(); lim.reset();
            pitch.reset(); chorus.reset(); flanger.reset(); robot.reset(); radio.reset(); echo.reset(); reverb.reset();
            java.util.Arrays.fill(fxActive, false);
        }

        /** Processa n amostras (qualquer n). {@code in} e {@code out} podem ser o mesmo array. */
        public void process(double[] in, int inOff, double[] out, int outOff, int n) {
            if (n == BLOCK && inCount == 0 && outCount == 0) {
                System.arraycopy(in, inOff, blk, 0, BLOCK);
                processBlock(blk);
                System.arraycopy(blk, 0, out, outOff, BLOCK);
                return;
            }
            if (inCount + n > inBuf.length) inBuf = java.util.Arrays.copyOf(inBuf, Math.max(inBuf.length * 2, inCount + n));
            System.arraycopy(in, inOff, inBuf, inCount, n);
            inCount += n;
            int pos = 0;
            while (inCount - pos >= BLOCK) {
                System.arraycopy(inBuf, pos, blk, 0, BLOCK);
                pos += BLOCK;
                processBlock(blk);
                if (outCount + BLOCK > outBuf.length) outBuf = java.util.Arrays.copyOf(outBuf, Math.max(outBuf.length * 2, outCount + BLOCK));
                System.arraycopy(blk, 0, outBuf, outCount, BLOCK);
                outCount += BLOCK;
            }
            if (pos > 0) {
                System.arraycopy(inBuf, pos, inBuf, 0, inCount - pos);
                inCount -= pos;
            }
            if (!primed && outCount < n) {
                // blocos que não são múltiplos de BLOCK: reserva BLOCK-1 amostras de silêncio na frente,
                // para a fila nunca mais ficar sem saída (igual ao dsp.py). Múltiplos de BLOCK: latência zero.
                primed = true;
                if (outCount + BLOCK - 1 > outBuf.length) outBuf = java.util.Arrays.copyOf(outBuf, outCount + BLOCK - 1 + BLOCK);
                System.arraycopy(outBuf, 0, outBuf, BLOCK - 1, outCount);
                java.util.Arrays.fill(outBuf, 0, BLOCK - 1, 0.0);
                outCount += BLOCK - 1;
            }
            if (outCount >= n) {
                System.arraycopy(outBuf, 0, out, outOff, n);
                System.arraycopy(outBuf, n, outBuf, 0, outCount - n);
                outCount -= n;
            } else {
                int pad = n - outCount;
                // copia o que existe primeiro para um temporário (in e out podem ser o mesmo array)
                double[] tmp = java.util.Arrays.copyOf(outBuf, outCount);
                for (int i = 0; i < pad; i++) out[outOff + i] = 0.0;
                System.arraycopy(tmp, 0, out, outOff + pad, outCount);
                outCount = 0;
            }
        }

        /** Versão para float (Android). */
        public void processFloat(float[] in, int inOff, float[] out, int outOff, int n) {
            double[] a = new double[n];
            for (int i = 0; i < n; i++) a[i] = in[inOff + i];
            process(a, 0, a, 0, n);
            for (int i = 0; i < n; i++) out[outOff + i] = (float) a[i];
        }

        private void apply(P p) {
            hpf.set(hpfSos(sr, p.hpfFreq));
            eq.set(eqSos(p, sr));
            deess.update(p);
            applied = p;
        }

        private void ramp(double[] x, int key, double gainDb) {
            double g1 = Math.pow(10.0, gainDb / 20.0);
            double g0 = gState[key];
            gState[key] = g1;
            if (g0 == g1) {
                for (int i = 0; i < BLOCK; i++) x[i] *= g1;
            } else {
                for (int i = 0; i < BLOCK; i++) x[i] *= g0 + (g1 - g0) * i / (BLOCK - 1);
            }
        }

        private void processBlock(double[] x) {
            P p = params;
            if (p != applied) apply(p);
            double pk = 0.0;
            for (int i = 0; i < BLOCK; i++) pk = Math.max(pk, Math.abs(x[i]));
            pkIn = Math.max(pkIn, pk);
            if (p.mute) {
                java.util.Arrays.fill(x, 0.0);
            } else if (!p.bypass) {
                chain(x, p);
                boolean ok = true;
                for (int i = 0; i < BLOCK; i++) {
                    if (Double.isNaN(x[i]) || Double.isInfinite(x[i])) { ok = false; break; }
                }
                if (!ok) {
                    reset();
                    java.util.Arrays.fill(x, 0.0);
                }
            }
            pk = 0.0;
            for (int i = 0; i < BLOCK; i++) pk = Math.max(pk, Math.abs(x[i]));
            pkOut = Math.max(pkOut, pk);
        }

        private void chain(double[] x, P p) {
            ramp(x, 0, p.inGain);
            if (p.hpfOn) hpf.process(x);
            nr.process(x, p.nrAmount / 100.0);
            gateOpen = gate.process(x, p);
            agc.process(x, p, gateOpen);
            if (p.eqOn) eq.process(x);
            deess.process(x, p);
            comp.process(x, p);
            saturate(x, p.satAmount / 100.0);
            effects(x, p);
            ramp(x, 1, p.outGain);
            lim.process(x, p);
        }

        private boolean on(int idx, boolean flag) {
            if (fxActive[idx] && !flag) {
                switch (idx) {
                    case 0: pitch.reset(); break;
                    case 1: chorus.reset(); break;
                    case 2: flanger.reset(); break;
                    case 3: robot.reset(); break;
                    case 4: radio.reset(); break;
                    case 5: echo.reset(); break;
                    default: reverb.reset(); break;
                }
            }
            fxActive[idx] = flag;
            return flag;
        }

        private void effects(double[] x, P p) {
            boolean fx = p.fxOn;
            if (on(0, fx && Math.abs(p.pitchSemi) > 0.01 && p.pitchMix > 0)) pitch.process(x, p.pitchSemi, p.pitchMix / 100.0);
            if (on(1, fx && p.chorusMix > 0)) chorus.process(x, 20.0, 8.0 * p.chorusDepth / 100.0, p.chorusRate, 2, p.chorusMix / 100.0);
            if (on(2, fx && p.flangerMix > 0)) flanger.process(x, 3.0, 2.5 * p.flangerDepth / 100.0, p.flangerRate, 1, p.flangerMix / 100.0);
            if (on(3, fx && p.robotMix > 0)) robot.process(x, p.robotFreq, p.robotMix / 100.0);
            if (on(4, fx && p.radioMix > 0)) radio.process(x, p.radioMix / 100.0);
            if (fx && p.distAmt > 0) distort(x, p.distAmt / 100.0);
            if (on(5, fx && p.echoMix > 0)) echo.process(x, p.echoTime, p.echoFb / 100.0, p.echoMix / 100.0);
            if (on(6, fx && p.reverbMix > 0)) reverb.process(x, p.reverbSize / 100.0, p.reverbDamp / 100.0, p.reverbMix / 100.0);
        }
    }
}
