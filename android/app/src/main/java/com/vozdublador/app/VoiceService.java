package com.vozdublador.app;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.AudioTrack;
import android.media.MediaRecorder;
import android.os.Build;
import android.os.IBinder;

import java.io.File;

/**
 * Modo "Estúdio" (sem root): captura o microfone, passa pela cadeia de dublador e devolve
 * nos fones (monitor) e/ou grava em WAV. NÃO altera o que outros apps ouvem do microfone.
 */
public class VoiceService extends Service {
    static final String ACTION_STOP = "com.vozdublador.app.STOP";
    private static final String CHANNEL = "voz_dublador";
    private static final int NOTIF_ID = 1;

    static volatile boolean running;
    static volatile String status = "Parado";
    static volatile Dsp.Meters meters = new Dsp.Meters();
    static volatile double latencyMs;
    static volatile boolean calibrateRequest;
    static volatile boolean clearProfileRequest;

    private volatile boolean stopFlag;
    private Thread worker;

    @Override
    public IBinder onBind(Intent intent) { return null; }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_STOP.equals(intent.getAction())) {
            stopFlag = true;
            if (worker == null || !worker.isAlive()) {
                stopSelf();
            }
            return START_NOT_STICKY;
        }
        if (worker != null && worker.isAlive()) return START_NOT_STICKY;
        Settings.init(this);
        try {
            startInForeground();
        } catch (RuntimeException e) {
            status = "Erro: não foi possível iniciar o serviço (" + e.getMessage() + ")";
            stopSelf();
            return START_NOT_STICKY;
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            status = "Erro: permissão do microfone negada";
            stopSelf();
            return START_NOT_STICKY;
        }
        stopFlag = false;
        worker = new Thread(this::loop, "voz-audio");
        worker.setPriority(Thread.MAX_PRIORITY);
        worker.start();
        return START_NOT_STICKY;
    }

    @Override
    public void onDestroy() {
        stopFlag = true;
        super.onDestroy();
    }

    @SuppressWarnings("deprecation")
    private void startInForeground() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL, "Voz Dublador", NotificationManager.IMPORTANCE_LOW));
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        PendingIntent stop = PendingIntent.getService(this, 1,
                new Intent(this, VoiceService.class).setAction(ACTION_STOP),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification n = new Notification.Builder(this, CHANNEL)
                .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setContentTitle("Voz Dublador ativo")
                .setContentText("Processando o microfone")
                .setContentIntent(open)
                .addAction(android.R.drawable.ic_media_pause, "Parar", stop)
                .setOngoing(true)
                .build();
        if (Build.VERSION.SDK_INT >= 30) {
            startForeground(NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
        } else {
            startForeground(NOTIF_ID, n);
        }
    }

    private void loop() {
        AudioRecord rec = null;
        AudioTrack track = null;
        WavWriter wav = null;
        File wavFile = null;
        String error = null;
        running = true;
        status = "Iniciando…";
        try {
            int sr = 48000;
            int minRec = AudioRecord.getMinBufferSize(sr, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            if (minRec <= 0) {
                sr = 44100;
                minRec = AudioRecord.getMinBufferSize(sr, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            }
            if (minRec <= 0) throw new IllegalStateException("formato de áudio não suportado");
            rec = new AudioRecord(MediaRecorder.AudioSource.MIC, sr, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT, Math.max(minRec, Dsp.BLOCK * 2 * 8));
            if (rec.getState() != AudioRecord.STATE_INITIALIZED) {
                throw new IllegalStateException("microfone indisponível (outro app usando?)");
            }
            int minTrack = AudioTrack.getMinBufferSize(sr, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT);
            track = new AudioTrack.Builder()
                    .setAudioAttributes(new AudioAttributes.Builder()
                            .setUsage(AudioAttributes.USAGE_MEDIA)
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                            .build())
                    .setAudioFormat(new AudioFormat.Builder()
                            .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                            .setSampleRate(sr)
                            .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                            .build())
                    .setBufferSizeInBytes(Math.max(minTrack, Dsp.BLOCK * 2 * 4))
                    .setTransferMode(AudioTrack.MODE_STREAM)
                    .setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY)
                    .build();

            Dsp.Engine engine = new Dsp.Engine(sr, Settings.resolved());
            int seen = Settings.version.get();
            short[] in = new short[Dsp.BLOCK];
            short[] out = new short[Dsp.BLOCK];
            double[] x = new double[Dsp.BLOCK];
            int tick = 0;

            rec.startRecording();
            track.play();
            status = "Ativo";

            while (!stopFlag) {
                int got = 0;
                while (got < Dsp.BLOCK && !stopFlag) {
                    int r = rec.read(in, got, Dsp.BLOCK - got);
                    if (r < 0) throw new IllegalStateException("erro ao ler o microfone (" + r + ")");
                    got += r;
                }
                if (stopFlag) break;

                int v = Settings.version.get();
                if (v != seen) {
                    seen = v;
                    engine.setParams(Settings.resolved());
                }
                if (calibrateRequest) {
                    calibrateRequest = false;
                    engine.startCalibration(2.0);
                }
                if (clearProfileRequest) {
                    clearProfileRequest = false;
                    engine.clearNoiseProfile();
                }

                for (int i = 0; i < Dsp.BLOCK; i++) x[i] = in[i] / 32768.0;
                engine.process(x, 0, x, 0, Dsp.BLOCK);
                for (int i = 0; i < Dsp.BLOCK; i++) {
                    long s = Math.round(x[i] * 32768.0);
                    out[i] = (short) Math.max(-32768, Math.min(32767, s));
                }

                if (Settings.monitor()) track.write(out, 0, Dsp.BLOCK);

                if (Settings.record()) {
                    if (wav == null) {
                        wavFile = new File(getCacheDir(), "gravacao.wav");
                        wav = new WavWriter(wavFile, sr);
                    }
                    wav.write(out, Dsp.BLOCK);
                } else if (wav != null) {
                    finishRecording(wav, wavFile);
                    wav = null;
                }

                if (++tick >= 19) {
                    tick = 0;
                    meters = engine.readMeters();
                    latencyMs = engine.latencyMs();
                }
            }
        } catch (Throwable t) {
            error = "Erro: " + t.getMessage();
        } finally {
            try {
                if (wav != null) finishRecording(wav, wavFile);
            } catch (Throwable ignored) {
                // sem ação
            }
            if (rec != null) {
                try { rec.stop(); } catch (Throwable ignored) { /* já parado */ }
                rec.release();
            }
            if (track != null) {
                try { track.stop(); } catch (Throwable ignored) { /* já parado */ }
                track.release();
            }
            Settings.setRecord(false);
            running = false;
            if (error != null) {
                status = error;
            } else if (!status.startsWith("Gravação")) {
                status = "Parado";
            }
            meters = new Dsp.Meters();
            stopForeground(Service.STOP_FOREGROUND_REMOVE);
            stopSelf();
        }
    }

    private void finishRecording(WavWriter wav, File file) {
        try {
            wav.close();
            String where = WavWriter.publish(this, file);
            status = "Gravação salva em " + where;
            //noinspection ResultOfMethodCallIgnored
            file.delete();
        } catch (Throwable t) {
            status = "Erro ao salvar a gravação: " + t.getMessage();
        }
    }
}
