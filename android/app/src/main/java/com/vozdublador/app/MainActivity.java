package com.vozdublador.app;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CompoundButton;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.Spinner;
import android.widget.Switch;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.Locale;
import java.util.Map;

/** Tela única, montada por código (sem XML de layout). */
public class MainActivity extends Activity {
    private static final int BG = 0xFF0E1218;
    private static final int CARD = 0xFF1A212C;
    private static final int ACCENT = 0xFF27C4F5;
    private static final int MUTED = 0xFF9AA7B8;
    private static final int REQ_PERM = 7;

    /** O módulo LSPosed troca o retorno deste método por true quando está ativo. */
    public static boolean isModuleActive() { return false; }

    private static final class Ctl {
        final String key, label, unit;
        final double min, max, step;
        SeekBar bar;
        TextView text;

        Ctl(String key, String label, double min, double max, double step, String unit) {
            this.key = key; this.label = label; this.min = min; this.max = max; this.step = step; this.unit = unit;
        }
    }

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ArrayList<Ctl> ctls = new ArrayList<>();
    private TextView statusView, infoView, moduleView;
    private ProgressBar inBar, outBar;
    private Button startBtn;
    private Spinner presetSpinner;
    private Switch swMonitor, swRecord, swOriginal, swHook;
    private boolean building;

    private final Runnable tick = new Runnable() {
        @Override
        public void run() {
            refresh();
            ui.postDelayed(this, 100);
        }
    };

    private int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private TextView text(String s, int sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }

    private LinearLayout card() {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setPadding(dp(14), dp(12), dp(14), dp(12));
        GradientDrawable g = new GradientDrawable();
        g.setColor(CARD);
        g.setCornerRadius(dp(14));
        l.setBackground(g);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, 0, 0, dp(12));
        l.setLayoutParams(lp);
        return l;
    }

    private ProgressBar meter() {
        ProgressBar p = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        p.setMax(100);
        p.getProgressDrawable().setColorFilter(ACCENT, android.graphics.PorterDuff.Mode.SRC_IN);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(10));
        lp.setMargins(0, dp(4), 0, dp(8));
        p.setLayoutParams(lp);
        return p;
    }

    private Switch toggle(String label, boolean on, CompoundButton.OnCheckedChangeListener l) {
        Switch s = new Switch(this);
        s.setText(label);
        s.setTextColor(Color.WHITE);
        s.setChecked(on);
        s.setPadding(0, dp(6), 0, dp(6));
        s.setOnCheckedChangeListener(l);
        return s;
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        Settings.init(this);
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        building = true;

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(BG);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(14), dp(18), dp(14), dp(24));
        scroll.addView(root);

        root.addView(text("Voz Dublador", 26, Color.WHITE, true));
        TextView sub = text("Voz de dublador em tempo real", 14, MUTED, false);
        sub.setPadding(0, 0, 0, dp(14));
        root.addView(sub);

        // ---- Controle principal
        LinearLayout main = card();
        statusView = text("Parado", 15, ACCENT, true);
        main.addView(statusView);
        startBtn = new Button(this);
        startBtn.setText("Iniciar");
        startBtn.setOnClickListener(v -> toggleService());
        main.addView(startBtn);
        main.addView(text("Entrada", 12, MUTED, false));
        inBar = meter();
        main.addView(inBar);
        main.addView(text("Saída (voz processada)", 12, MUTED, false));
        outBar = meter();
        main.addView(outBar);
        infoView = text("", 12, MUTED, false);
        main.addView(infoView);
        root.addView(main);

        // ---- Preset
        LinearLayout pc = card();
        pc.addView(text("Preset de voz", 15, Color.WHITE, true));
        presetSpinner = new Spinner(this);
        String[] names = Presets.names();
        ArrayAdapter<String> ad = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item, names);
        ad.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        presetSpinner.setAdapter(ad);
        for (int i = 0; i < names.length; i++) if (names[i].equals(Settings.preset())) presetSpinner.setSelection(i);
        presetSpinner.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> p, View v, int pos, long id) {
                String n = (String) p.getItemAtPosition(pos);
                if (!building && !n.equals(Settings.preset())) {
                    Settings.setPreset(n);
                    syncSliders();
                }
            }

            @Override
            public void onNothingSelected(AdapterView<?> p) { }
        });
        pc.addView(presetSpinner);
        swOriginal = toggle("Ouvir voz original (comparar)", Settings.original(), (v, on) -> Settings.setOriginal(on));
        pc.addView(swOriginal);
        root.addView(pc);

        // ---- Estúdio (sem root)
        LinearLayout st = card();
        st.addView(text("Modo Estúdio (sem root)", 15, Color.WHITE, true));
        st.addView(text("Ouve e grava a sua voz processada. Não muda o que os outros apps escutam do microfone.", 12, MUTED, false));
        swMonitor = toggle("Ouvir minha voz (use FONES!)", Settings.monitor(), (v, on) -> Settings.setMonitor(on));
        st.addView(swMonitor);
        swRecord = toggle("Gravar (Músicas/VozDublador)", false, (v, on) -> Settings.setRecord(on));
        st.addView(swRecord);
        Button cal = new Button(this);
        cal.setText("Calibrar ruído (2 s em silêncio)");
        cal.setOnClickListener(v -> VoiceService.calibrateRequest = true);
        st.addView(cal);
        Button clr = new Button(this);
        clr.setText("Limpar calibração");
        clr.setOnClickListener(v -> VoiceService.clearProfileRequest = true);
        st.addView(clr);
        root.addView(st);

        // ---- Módulo LSPosed
        LinearLayout hk = card();
        hk.addView(text("Nas calls dos jogos (root + LSPosed)", 15, Color.WHITE, true));
        moduleView = text("", 13, ACCENT, true);
        hk.addView(moduleView);
        hk.addView(text("Ative este app como módulo no LSPosed e marque Discord/jogo no escopo. "
                + "Só funciona em apps que captam o microfone pela API Java (AudioRecord). "
                + "Experimental: veja o README.", 12, MUTED, false));
        swHook = toggle("Aplicar a voz nos apps do escopo", Settings.hookEnabled(), (v, on) -> Settings.setHookEnabled(on));
        hk.addView(swHook);
        root.addView(hk);

        // ---- Ajuste fino
        LinearLayout fine = card();
        fine.addView(text("Ajuste fino", 15, Color.WHITE, true));
        addCtl(fine, new Ctl("in_gain", "Ganho de entrada", -12, 12, 0.5, " dB"));
        addCtl(fine, new Ctl("out_gain", "Volume de saída", -12, 18, 0.5, " dB"));
        addCtl(fine, new Ctl("nr_amount", "Redução de ruído", 0, 100, 1, " %"));
        addCtl(fine, new Ctl("gate_thr", "Limiar do gate", -70, -20, 1, " dB"));
        addCtl(fine, new Ctl("eq1_g", "Graves (corpo)", -9, 9, 0.5, " dB"));
        addCtl(fine, new Ctl("eq4_g", "Presença", -9, 9, 0.5, " dB"));
        addCtl(fine, new Ctl("eq6_g", "Ar / brilho", -9, 9, 0.5, " dB"));
        addCtl(fine, new Ctl("comp_makeup", "Compressão (ganho)", 0, 15, 0.5, " dB"));
        addCtl(fine, new Ctl("sat_amount", "Calor (saturação)", 0, 60, 1, " %"));
        addCtl(fine, new Ctl("pitch_semi", "Tom (semitons)", -12, 12, 1, " st"));
        addCtl(fine, new Ctl("reverb_mix", "Reverb", 0, 100, 1, " %"));
        addCtl(fine, new Ctl("echo_mix", "Eco", 0, 100, 1, " %"));
        root.addView(fine);

        setContentView(scroll);
        syncSliders();
        building = false;
    }

    private void addCtl(LinearLayout parent, Ctl c) {
        c.text = text("", 13, Color.WHITE, false);
        c.text.setPadding(0, dp(8), 0, 0);
        c.bar = new SeekBar(this);
        c.bar.setMax((int) Math.round((c.max - c.min) / c.step));
        c.bar.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override
            public void onProgressChanged(SeekBar s, int p, boolean fromUser) {
                double v = c.min + p * c.step;
                showValue(c, v);
                if (fromUser) Settings.setOverride(c.key, v);
            }

            @Override
            public void onStartTrackingTouch(SeekBar s) { }

            @Override
            public void onStopTrackingTouch(SeekBar s) { }
        });
        parent.addView(c.text);
        parent.addView(c.bar);
        ctls.add(c);
    }

    private void showValue(Ctl c, double v) {
        String s = (c.step >= 1) ? String.format(Locale.US, "%.0f", v) : String.format(Locale.US, "%.1f", v);
        c.text.setText(c.label + ": " + s + c.unit);
    }

    private void syncSliders() {
        Map<String, Double> m = Settings.resolved();
        for (Ctl c : ctls) {
            Double v = m.get(c.key);
            double val = v == null ? 0.0 : v;
            val = Math.max(c.min, Math.min(c.max, val));
            c.bar.setProgress((int) Math.round((val - c.min) / c.step));
            showValue(c, val);
        }
    }

    private void toggleService() {
        if (VoiceService.running) {
            startService(new Intent(this, VoiceService.class).setAction(VoiceService.ACTION_STOP));
            return;
        }
        ArrayList<String> need = new ArrayList<>();
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            need.add(Manifest.permission.RECORD_AUDIO);
        }
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            need.add(Manifest.permission.POST_NOTIFICATIONS);
        }
        if (!need.isEmpty()) {
            requestPermissions(need.toArray(new String[0]), REQ_PERM);
            return;
        }
        startForegroundService(new Intent(this, VoiceService.class));
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] results) {
        super.onRequestPermissionsResult(code, perms, results);
        if (code != REQ_PERM) return;
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            startForegroundService(new Intent(this, VoiceService.class));
        } else {
            statusView.setText("Sem permissão do microfone");
        }
    }

    private static int pct(double db) {
        return (int) Math.max(0, Math.min(100, (db + 60.0) / 60.0 * 100.0));
    }

    private void refresh() {
        boolean run = VoiceService.running;
        startBtn.setText(run ? "Parar" : "Iniciar");
        statusView.setText(VoiceService.status);
        Dsp.Meters m = VoiceService.meters;
        inBar.setProgress(run ? pct(m.inDb) : 0);
        outBar.setProgress(run ? pct(m.outDb) : 0);
        if (run) {
            String nr = m.calibrating ? " | calibrando ruído…" : (m.hasProfile ? " | ruído calibrado" : "");
            infoView.setText(String.format(Locale.US, "Compressão: %.1f dB | Gate: %s | Nivelador: %+.1f dB%s",
                    m.grDb, m.gateOpen ? "aberto" : "fechado", m.agcDb, nr));
        } else {
            infoView.setText("");
        }
        if (!Settings.record() && swRecord.isChecked()) swRecord.setChecked(false);
        boolean active = isModuleActive();
        moduleView.setText(active ? "Módulo LSPosed: ATIVO" : "Módulo LSPosed: não detectado");
        moduleView.setTextColor(active ? 0xFF3DDC97 : 0xFFFFB020);
    }

    @Override
    protected void onResume() {
        super.onResume();
        ui.post(tick);
    }

    @Override
    protected void onPause() {
        ui.removeCallbacks(tick);
        super.onPause();
    }
}
