package com.vozdublador.app;

import java.util.HashMap;
import java.util.Map;
import java.util.TreeMap;

/** Serialização simples "chave=valor;chave=valor" dos parâmetros (independe de idioma/locale). */
final class Codec {
    private Codec() {}

    static String encode(Map<String, Double> m) {
        StringBuilder sb = new StringBuilder();
        for (Map.Entry<String, Double> e : new TreeMap<>(m).entrySet()) {
            sb.append(e.getKey()).append('=').append(e.getValue().doubleValue()).append(';');
        }
        return sb.toString();
    }

    static Map<String, Double> parse(String s) {
        HashMap<String, Double> out = new HashMap<>();
        if (s == null) return out;
        for (String tok : s.split(";")) {
            int i = tok.indexOf('=');
            if (i <= 0) continue;
            try {
                out.put(tok.substring(0, i), Double.parseDouble(tok.substring(i + 1)));
            } catch (NumberFormatException ignored) {
                // ignora entrada inválida
            }
        }
        return out;
    }
}
