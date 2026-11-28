package com.vozdublador.app;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Estado compartilhado do app (preset, ajustes finos, chaves). É gravado em "voz_prefs";
 * o módulo LSPosed lê esse mesmo arquivo dentro do app alvo (veja XposedHook).
 */
final class Settings {
    static final String FILE = "voz_prefs";
    /** Sobe a cada mudança; o serviço de áudio compara para reaplicar os parâmetros. */
    static final AtomicInteger version = new AtomicInteger();

    private static SharedPreferences sp;
    private static String preset = Presets.DEFAULT_PRESET;
    private static final HashMap<String, Double> overrides = new HashMap<>();
    private static boolean hookEnabled = true;
    private static boolean monitor = true;
    private static boolean record = false;
    private static boolean original = false;

    private Settings() {}

    @SuppressWarnings("deprecation")
    static synchronized void init(Context c) {
        if (sp != null) return;
        Context app = c.getApplicationContext();
        SharedPreferences p;
        try {
            // Só funciona com LSPosed (deixa o módulo ler as preferências dentro do app alvo).
            p = app.getSharedPreferences(FILE, Context.MODE_WORLD_READABLE);
        } catch (SecurityException e) {
            p = app.getSharedPreferences(FILE, Context.MODE_PRIVATE);
        }
        sp = p;
        String name = sp.getString("preset", Presets.DEFAULT_PRESET);
        preset = Presets.PRESETS.containsKey(name) ? name : Presets.DEFAULT_PRESET;
        overrides.clear();
        overrides.putAll(Codec.parse(sp.getString("overrides", "")));
        hookEnabled = sp.getBoolean("enabled", true);
        monitor = sp.getBoolean("monitor", true);
        original = sp.getBoolean("original", false);
        save();
    }

    static synchronized Map<String, Double> resolved() {
        HashMap<String, Double> m = new HashMap<>(Presets.get(preset));
        m.putAll(overrides);
        m.put("bypass", original ? 1.0 : 0.0);
        return m;
    }

    private static void save() {
        if (sp == null) return;
        sp.edit()
                .putString("preset", preset)
                .putString("overrides", Codec.encode(overrides))
                .putString("params", Codec.encode(resolved()))
                .putBoolean("enabled", hookEnabled)
                .putBoolean("monitor", monitor)
                .putBoolean("original", original)
                .apply();
        version.incrementAndGet();
    }

    static synchronized String preset() { return preset; }

    static synchronized void setPreset(String name) {
        preset = Presets.PRESETS.containsKey(name) ? name : Presets.DEFAULT_PRESET;
        overrides.clear();
        save();
    }

    static synchronized void setOverride(String key, double value) {
        overrides.put(key, value);
        save();
    }

    static synchronized boolean hookEnabled() { return hookEnabled; }

    static synchronized void setHookEnabled(boolean v) { hookEnabled = v; save(); }

    static synchronized boolean monitor() { return monitor; }

    static synchronized void setMonitor(boolean v) { monitor = v; save(); }

    static synchronized boolean record() { return record; }

    static synchronized void setRecord(boolean v) { record = v; version.incrementAndGet(); }

    static synchronized boolean original() { return original; }

    static synchronized void setOriginal(boolean v) { original = v; save(); }
}
