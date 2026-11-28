package com.vozdublador.app;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.HashMap;
import java.util.Map;

/** Testes da ponte PCM do módulo (sem Android): formatos short/byte/float, estéreo, deslocamento, Codec. */
public class PcmTest {
    static int fails;

    static void check(boolean ok, String what) {
        System.out.println((ok ? "  OK   " : "  FALHA ") + what);
        if (!ok) fails++;
    }

    static short[] voiceLike(int n, int sr) {
        short[] a = new short[n];
        java.util.Random r = new java.util.Random(7);
        for (int i = 0; i < n; i++) {
            double t = (double) i / sr;
            double env = 0.5 + 0.5 * Math.sin(2 * Math.PI * 2.0 * t);
            double v = env * (0.25 * Math.sin(2 * Math.PI * 140 * t) + 0.12 * Math.sin(2 * Math.PI * 1400 * t))
                    + 0.004 * r.nextGaussian();
            a[i] = (short) Math.round(v * 32768.0);
        }
        return a;
    }

    static Dsp.Engine engine(int sr, String preset, boolean bypass) {
        Map<String, Double> p = new HashMap<>(Presets.get(preset));
        p.put("bypass", bypass ? 1.0 : 0.0);
        return new Dsp.Engine(sr, p);
    }

    public static void main(String[] args) {
        final int sr = 48000, n = sr, chunk = 441;
        short[] src = voiceLike(n, sr);

        // 1) bypass = só o atraso fixo da fila interna (BLOCK-1 amostras), sem buracos nem alterações
        short[] a = src.clone();
        PcmProcessor pb = new PcmProcessor(engine(sr, "Dublador Pro", true), 1, false);
        for (int i = 0; i + chunk <= n; i += chunk) pb.shorts(a, i, chunk);
        final int d = Dsp.BLOCK - 1;
        int used = (n / chunk) * chunk;
        boolean same0 = true;
        for (int i = d; i < used && same0; i++) same0 = a[i] == src[i - d];
        boolean zeros = true;
        for (int i = 0; i < d; i++) zeros &= a[i] == 0;
        check(same0 && zeros, "bypass devolve as mesmas amostras com atraso fixo de " + d + " ("
                + String.format("%.1f", d * 1000.0 / sr) + " ms), sem buracos");

        // 1b) blocos múltiplos de 256: nenhuma latência extra
        short[] a512 = src.clone();
        PcmProcessor p512 = new PcmProcessor(engine(sr, "Dublador Pro", true), 1, false);
        for (int i = 0; i + 512 <= n; i += 512) p512.shorts(a512, i, 512);
        boolean zero = true;
        for (int i = 0; i < (n / 512) * 512 && zero; i++) zero = a512[i] == src[i];
        check(zero, "blocos de 512 amostras: sem atraso extra");

        // 2) short[] x byte[] (little-endian, com deslocamento) x float[]: mesmo resultado
        short[] s1 = src.clone();
        PcmProcessor ps = new PcmProcessor(engine(sr, "Dublador Pro", false), 1, false);
        for (int i = 0; i + chunk <= n; i += chunk) ps.shorts(s1, i, chunk);

        final int off = 13;
        byte[] raw = new byte[off + 2 * n + 7];
        java.util.Arrays.fill(raw, (byte) 0x5A);
        ByteBuffer w = ByteBuffer.wrap(raw).order(ByteOrder.LITTLE_ENDIAN);
        for (int i = 0; i < n; i++) w.putShort(off + 2 * i, src[i]);
        PcmProcessor pby = new PcmProcessor(engine(sr, "Dublador Pro", false), 1, false);
        for (int i = 0; i + chunk <= n; i += chunk) {
            ByteBuffer bb = ByteBuffer.wrap(raw, off + 2 * i, 2 * chunk).slice().order(ByteOrder.LITTLE_ENDIAN);
            pby.bytes(bb, 2 * chunk);
        }
        boolean same = true;
        for (int i = 0; i < used && same; i++) same = w.getShort(off + 2 * i) == s1[i];
        check(same, "short[] e byte[] (com deslocamento) dão o mesmo áudio");
        boolean guard = true;
        for (int i = 0; i < off; i++) guard &= raw[i] == (byte) 0x5A;
        for (int i = off + 2 * n; i < raw.length; i++) guard &= raw[i] == (byte) 0x5A;
        check(guard, "bytes fora da região lida ficam intactos");

        float[] f = new float[n];
        for (int i = 0; i < n; i++) f[i] = src[i] / 32768f;
        PcmProcessor pf = new PcmProcessor(engine(sr, "Dublador Pro", false), 1, true);
        for (int i = 0; i + chunk <= n; i += chunk) pf.floats(f, i, chunk);
        int maxLsb = 0;
        for (int i = 0; i < used; i++) maxLsb = Math.max(maxLsb, Math.abs(Math.round(f[i] * 32768f) - s1[i]));
        check(maxLsb <= 1, "float[] bate com short[] (dif. máx. " + maxLsb + " LSB)");

        // 3) estéreo: L = R = voz -> os dois canais saem iguais ao resultado mono
        short[] st = new short[2 * n];
        for (int i = 0; i < n; i++) { st[2 * i] = src[i]; st[2 * i + 1] = src[i]; }
        PcmProcessor p2 = new PcmProcessor(engine(sr, "Dublador Pro", false), 2, false);
        for (int i = 0; i + chunk <= n; i += chunk) p2.shorts(st, 2 * i, 2 * chunk);
        boolean ster = true;
        for (int i = 0; i < used && ster; i++) ster = st[2 * i] == s1[i] && st[2 * i + 1] == s1[i];
        check(ster, "estéreo: canais iguais e idênticos ao mono");

        // 4) sinal no fundo da escala: sem estouro nem NaN
        short[] loud = new short[n];
        for (int i = 0; i < n; i++) loud[i] = (short) ((i / 40) % 2 == 0 ? 32767 : -32768);
        PcmProcessor pl = new PcmProcessor(engine(sr, "Dublador Pro", false), 1, false);
        for (int i = 0; i + chunk <= n; i += chunk) pl.shorts(loud, i, chunk);
        int peak = 0;
        boolean flipped = false;
        for (int i = 2000; i < n - chunk; i++) peak = Math.max(peak, Math.abs((int) loud[i]));
        check(peak <= 32767 && peak > 1000, "onda quadrada em fundo de escala sai limitada (pico " + peak + ")");

        // 5) Codec: preset -> texto -> preset
        Map<String, Double> m = Presets.get("Demônio");
        Map<String, Double> back = Codec.parse(Codec.encode(m));
        check(back.equals(m), "Codec: ida e volta dos " + m.size() + " parâmetros");

        System.out.println(fails == 0 ? "PcmTest: tudo certo" : "PcmTest: " + fails + " falha(s)");
        System.exit(fails == 0 ? 0 : 1);
    }
}
