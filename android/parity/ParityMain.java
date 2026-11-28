import com.vozdublador.app.Dsp;
import com.vozdublador.app.Presets;

import java.io.*;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.Map;

/** Lê a mesma entrada que o Python, processa cada preset e grava a saída (float64 LE). */
public class ParityMain {
    static double[] readF64(String path) throws IOException {
        byte[] b = Files.readAllBytes(Paths.get(path));
        ByteBuffer bb = ByteBuffer.wrap(b).order(ByteOrder.LITTLE_ENDIAN);
        double[] x = new double[b.length / 8];
        for (int i = 0; i < x.length; i++) x[i] = bb.getDouble();
        return x;
    }

    static void writeF64(String path, double[] x) throws IOException {
        ByteBuffer bb = ByteBuffer.allocate(x.length * 8).order(ByteOrder.LITTLE_ENDIAN);
        for (double v : x) bb.putDouble(v);
        Files.write(Paths.get(path), bb.array());
    }

    public static void main(String[] a) throws Exception {
        String dir = a[0];
        int sr = Integer.parseInt(a[1]);
        int chunk = Integer.parseInt(a[2]);
        double[] in = readF64(dir + "/in.f64");
        String[] names = Presets.names();
        for (int idx = 0; idx < names.length; idx++) {
            Map<String, Double> p = Presets.get(names[idx]);
            Dsp.Engine e = new Dsp.Engine(sr, p);
            if (p.get("nr_amount") > 0) e.startCalibration(0.5);
            double[] out = new double[in.length];
            for (int i = 0; i + chunk <= in.length; i += chunk) e.process(in, i, out, i, chunk);
            writeF64(dir + "/out_" + idx + ".f64", out);
        }
        System.out.println("java ok " + names.length + " presets");
    }
}
