package com.vozdublador.app;

import android.media.AudioFormat;
import android.media.AudioRecord;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Collections;
import java.util.Map;
import java.util.WeakHashMap;

import de.robv.android.xposed.IXposedHookLoadPackage;
import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XSharedPreferences;
import de.robv.android.xposed.XposedBridge;
import de.robv.android.xposed.callbacks.XC_LoadPackage;

/**
 * MÓDULO LSPOSED (EXPERIMENTAL, exige root): intercepta AudioRecord.read() dentro do app alvo
 * e passa o áudio do microfone pela cadeia de dublador antes de o app recebê-lo.
 *
 * Limite: só pega apps que captam o microfone pela classe Java android.media.AudioRecord.
 * Apps/jogos que captam por código nativo (OpenSL ES / AAudio) não são afetados.
 */
public class XposedHook implements IXposedHookLoadPackage {
    private static final String MODULE = "com.vozdublador.app";

    private static final class State {
        PcmProcessor pcm;
        int stamp;
    }

    private static final Map<AudioRecord, State> STATES = Collections.synchronizedMap(new WeakHashMap<AudioRecord, State>());
    private static final ThreadLocal<int[]> DEPTH = new ThreadLocal<int[]>() {
        @Override
        protected int[] initialValue() { return new int[1]; }
    };

    private static volatile XSharedPreferences prefs;
    private static volatile boolean enabled = true;
    private static volatile Map<String, Double> params = Presets.get(Presets.DEFAULT_PRESET);
    private static volatile int paramStamp = 1;
    private static volatile boolean failed;
    private static String lastParams = "";
    private static boolean pollerStarted;

    @Override
    public void handleLoadPackage(XC_LoadPackage.LoadPackageParam lp) throws Throwable {
        if (MODULE.equals(lp.packageName)) {
            // Faz a tela do app mostrar "Módulo LSPosed: ATIVO".
            try {
                Class<?> c = lp.classLoader.loadClass(MODULE + ".MainActivity");
                XposedBridge.hookAllMethods(c, "isModuleActive", new XC_MethodHook() {
                    @Override
                    protected void afterHookedMethod(MethodHookParam p) {
                        p.setResult(Boolean.TRUE);
                    }
                });
            } catch (Throwable t) {
                XposedBridge.log(t);
            }
            return;
        }
        if ("android".equals(lp.packageName)) return;

        synchronized (XposedHook.class) {
            if (!pollerStarted) {
                pollerStarted = true;
                prefs = new XSharedPreferences(MODULE, Settings.FILE);
                poll();
                Thread t = new Thread(new Runnable() {
                    @Override
                    public void run() {
                        while (true) {
                            try {
                                Thread.sleep(1000);
                                poll();
                            } catch (InterruptedException e) {
                                return;
                            } catch (Throwable ignored) {
                                // tenta de novo no próximo ciclo
                            }
                        }
                    }
                }, "voz-prefs");
                t.setDaemon(true);
                t.start();
            }
        }

        XposedBridge.hookAllMethods(AudioRecord.class, "read", new XC_MethodHook() {
            @Override
            protected void beforeHookedMethod(MethodHookParam p) {
                DEPTH.get()[0]++;
            }

            @Override
            protected void afterHookedMethod(MethodHookParam p) {
                int[] d = DEPTH.get();
                d[0]--;
                // as variantes de read() chamam umas às outras: só processa na chamada mais externa
                if (d[0] != 0 || failed) return;
                try {
                    onRead(p);
                } catch (Throwable t) {
                    failed = true;
                    XposedBridge.log("VozDublador: desativado neste app após erro: " + t);
                }
            }
        });
        XposedBridge.log("VozDublador: AudioRecord.read hookado em " + lp.packageName);
    }

    private static void poll() {
        XSharedPreferences sp = prefs;
        if (sp == null) return;
        sp.reload();
        enabled = sp.getBoolean("enabled", true);
        String s = sp.getString("params", null);
        if (s != null && !s.equals(lastParams)) {
            lastParams = s;
            params = Codec.parse(s);
            paramStamp++;
        }
    }

    private static void onRead(XC_MethodHook.MethodHookParam p) {
        Object res = p.getResult();
        if (!(res instanceof Integer)) return;
        int n = (Integer) res;
        if (n <= 0 || !enabled) return;
        AudioRecord ar = (AudioRecord) p.thisObject;
        State st = STATES.get(ar);
        if (st == null) {
            int sr = ar.getSampleRate();
            int enc = ar.getAudioFormat();
            if (sr < 8000 || (enc != AudioFormat.ENCODING_PCM_16BIT && enc != AudioFormat.ENCODING_PCM_FLOAT)) return;
            st = new State();
            st.pcm = new PcmProcessor(new Dsp.Engine(sr, params), ar.getChannelCount(), enc == AudioFormat.ENCODING_PCM_FLOAT);
            st.stamp = paramStamp;
            STATES.put(ar, st);
        }
        if (st.stamp != paramStamp) {
            st.pcm.eng.setParams(params);
            st.stamp = paramStamp;
        }
        Object[] a = p.args;
        Object buf = a[0];
        if (buf instanceof short[]) {
            if (!st.pcm.floatPcm) st.pcm.shorts((short[]) buf, (Integer) a[1], n);
        } else if (buf instanceof float[]) {
            if (st.pcm.floatPcm) st.pcm.floats((float[]) buf, (Integer) a[1], n);
        } else if (buf instanceof byte[]) {
            ByteBuffer bb = ByteBuffer.wrap((byte[]) buf, (Integer) a[1], n).slice().order(ByteOrder.LITTLE_ENDIAN);
            st.pcm.bytes(bb, n);
        } else if (buf instanceof ByteBuffer) {
            ByteBuffer bb = ((ByteBuffer) buf).duplicate().order(ByteOrder.LITTLE_ENDIAN);
            st.pcm.bytes(bb, n);
        }
    }
}
