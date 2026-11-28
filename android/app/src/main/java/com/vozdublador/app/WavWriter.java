package com.vozdublador.app;

import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/** Grava WAV 16 bits mono e depois publica o arquivo na pasta Músicas/VozDublador. */
final class WavWriter {
    private final RandomAccessFile f;
    private final int sampleRate;
    private final byte[] cache = new byte[32768];
    private int cached;
    private long dataBytes;

    WavWriter(File file, int sampleRate) throws IOException {
        this.sampleRate = sampleRate;
        f = new RandomAccessFile(file, "rw");
        f.setLength(0);
        f.write(new byte[44]);
    }

    void write(short[] s, int n) throws IOException {
        for (int i = 0; i < n; i++) {
            if (cached + 2 > cache.length) flush();
            cache[cached++] = (byte) (s[i] & 0xFF);
            cache[cached++] = (byte) ((s[i] >> 8) & 0xFF);
        }
        dataBytes += 2L * n;
    }

    private void flush() throws IOException {
        if (cached > 0) f.write(cache, 0, cached);
        cached = 0;
    }

    void close() throws IOException {
        flush();
        ByteBuffer h = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN);
        h.put(new byte[]{'R', 'I', 'F', 'F'});
        h.putInt((int) (36 + dataBytes));
        h.put(new byte[]{'W', 'A', 'V', 'E', 'f', 'm', 't', ' '});
        h.putInt(16);
        h.putShort((short) 1);
        h.putShort((short) 1);
        h.putInt(sampleRate);
        h.putInt(sampleRate * 2);
        h.putShort((short) 2);
        h.putShort((short) 16);
        h.put(new byte[]{'d', 'a', 't', 'a'});
        h.putInt((int) dataBytes);
        f.seek(0);
        f.write(h.array());
        f.close();
    }

    /** Copia o WAV para Músicas/VozDublador e devolve um texto com o local. */
    static String publish(Context ctx, File src) throws IOException {
        String name = "VozDublador_" + new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(new Date()) + ".wav";
        if (Build.VERSION.SDK_INT >= 29) {
            ContentResolver r = ctx.getContentResolver();
            ContentValues v = new ContentValues();
            v.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
            v.put(MediaStore.MediaColumns.MIME_TYPE, "audio/wav");
            v.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_MUSIC + "/VozDublador");
            Uri uri = r.insert(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, v);
            if (uri == null) throw new IOException("MediaStore recusou o arquivo");
            try (OutputStream os = r.openOutputStream(uri); InputStream is = new FileInputStream(src)) {
                if (os == null) throw new IOException("sem saída");
                copy(is, os);
            }
            return "Músicas/VozDublador/" + name;
        }
        File dir = ctx.getExternalFilesDir(Environment.DIRECTORY_MUSIC);
        if (dir == null) throw new IOException("sem armazenamento externo");
        File dst = new File(dir, name);
        try (OutputStream os = new java.io.FileOutputStream(dst); InputStream is = new FileInputStream(src)) {
            copy(is, os);
        }
        return dst.getAbsolutePath();
    }

    private static void copy(InputStream is, OutputStream os) throws IOException {
        byte[] b = new byte[16384];
        int n;
        while ((n = is.read(b)) > 0) os.write(b, 0, n);
    }
}
