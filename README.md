<p align="center">
  <img src="assets/banner.png" alt="Voz Dublador" width="100%">
</p>

<p align="center">
  <a href="https://github.com/EPLS21/voz-dublador/actions/workflows/tests.yml"><img src="https://github.com/EPLS21/voz-dublador/actions/workflows/tests.yml/badge.svg" alt="testes"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-3ddc97" alt="Windows 10/11">
  <img src="https://img.shields.io/badge/Python-3.10%2B-5aa9ff" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/licen%C3%A7a-MIT-8d94a5" alt="MIT">
</p>

# Voz Dublador

Programa para **Windows** que pega o som do seu microfone, passa por uma **cadeia de estúdio de dublagem/locução** (EQ, compressor, de-esser, gate, limitador) e entrega a voz já tratada para o **Discord, jogos, lives e qualquer app** — tudo em tempo real. Ainda tem uma pilha de **efeitos de voz** (pitch, robô, rádio militar, reverb, eco, chorus…) e **presets** prontos.

> Honestidade: o programa melhora timbre, volume e brilho, e tira ruído, mas **não troca o seu microfone nem a acústica do quarto**. O resultado fica muito mais próximo de dublagem, não idêntico a um estúdio profissional.

---

## Instalar (3 minutos)

**1. Python 3.10+** — baixe em [python.org/downloads](https://www.python.org/downloads/) e na primeira tela marque **"Add python.exe to PATH"**.

**2. Instalar o Voz Dublador** — escolha um jeito:

- **Jeito rápido** (cola no PowerShell):
  ```powershell
  irm https://raw.githubusercontent.com/EPLS21/voz-dublador/main/install.ps1 | iex
  ```
- **Jeito manual:** botão verde **Code → Download ZIP**, extraia e dê dois cliques em **`INSTALAR.bat`**.

O instalador baixa os componentes, cria o atalho **"Voz Dublador"** na Área de Trabalho (com ícone) e avisa se faltar o cabo virtual.

**3. Cabo de áudio virtual (grátis)** — instale o **[VB-Cable](https://vb-audio.com/Cable/)** (execute `VBCABLE_Setup_x64.exe` como administrador e reinicie o PC). Ele cria o "microfone virtual" que o Discord e os jogos vão usar.

## Usar

1. Abra **Voz Dublador**. Em **Microfone** escolha o seu microfone; em **Saída** escolha **`CABLE Input (VB-Audio Virtual Cable)`** (ele já tenta escolher sozinho).
2. Clique em **▶ INICIAR** e fale — a barra *Entrada* deve chegar perto do amarelo, sem bater no vermelho.
3. No **Discord → Configurações → Voz e vídeo**:
   - **Dispositivo de entrada:** `CABLE Output (VB-Audio Virtual Cable)`
   - **Desligue:** Supressão de ruído, Cancelamento de eco, Controle de ganho automático e Sensibilidade automática (senão o Discord estraga a voz já tratada).
4. Nos jogos e outros apps: escolha `CABLE Output` como microfone.
5. Quer se ouvir? Marque **"Ouvir minha voz"** e escolha seus **fones** (use fones, ou dá microfonia).

**Atalhos globais (funcionam com o jogo aberto):** `F7` efeitos liga/desliga · `F8` voz original (bypass) · `F9` mutar.

---

## Como a voz é tratada

```mermaid
flowchart LR
    A[Microfone] --> B[Ganho]
    B --> C[Filtro de graves<br/>HPF 24 dB/oit]
    C --> D[Redução de ruído<br/>espectral]
    D --> E[Noise gate]
    E --> F[Nivelador<br/>automático]
    F --> G[EQ 6 bandas]
    G --> H[De-esser]
    H --> I[Compressor]
    I --> J[Saturação<br/>calor]
    J --> K[Efeitos]
    K --> L[Limitador]
    L --> M[CABLE Input<br/>Discord / jogos]
```

| Etapa | Para que serve |
|---|---|
| **Filtro de graves** | Corta ruído de mesa, vento e "pop" do P/B (abaixo de ~90 Hz). |
| **Redução de ruído** | Subtrai ventilador/ar-condicionado; dá para **calibrar** com 2 s de silêncio. |
| **Noise gate** | Fecha o microfone nas pausas (teclado, respiração) sem cortar as palavras. |
| **Nivelador** | Mantém a voz sempre no mesmo volume, mesmo se você se afastar ou gritar. |
| **EQ de 6 bandas** | Corpo nos graves, tira a "lama" (≈300 Hz), dá presença (≈3,5 kHz) e "ar" (≈11 kHz). |
| **De-esser** | Domina o "SSS" que o compressor e o brilho deixam mais agudo. |
| **Compressor** | Deixa a voz firme e constante, com cara de locução. |
| **Saturação** | Um pouco de calor/harmônicos, tipo fita analógica. |
| **Limitador** | Teto em −1 dBFS: nada estoura nem distorce no Discord. |

<p align="center">
  <img src="assets/eq_curve.png" alt="Curva de EQ dos presets" width="85%">
</p>

### Antes e depois

<p align="center">
  <img src="assets/antes_depois.png" alt="Antes e depois" width="85%">
</p>

Medido com um sinal sintético de teste (`tests/test_dsp.py`) processado pelo motor real: a voz sobe de **−21,3 para −18,4 dBFS RMS** (nível de locução), o ruído nas pausas cai de **−56 para −71 dBFS** e o pico fica sob **−1 dBFS**. Em uma voz real os números mudam, mas o comportamento é o mesmo.

---

## Presets

| Voz de estúdio | Voz com efeito |
|---|---|
| **Dublador Pro** (padrão) | **Rádio Militar (walkie-talkie)** |
| Dublador Grave (trailer) | Telefone Antigo |
| Locutor de Rádio FM | Megafone |
| Podcast Limpo | Robô |
| Gamer Claro (anti-ruído) | Demônio · Gigante · Esquilo (agudo) |
| Natural (leve) | Alienígena · Caverna |

Todo preset é só um ponto de partida: mexa nos controles e use **Salvar como…** para criar os seus (aparecem com ★).

## Desempenho

Medido no ambiente de testes: a cadeia completa "Dublador Pro" usa cerca de **5 % de um núcleo** e, com **todos os efeitos ligados**, cerca de **13 %**. O motor em si não adiciona atraso (só a redução de ruído, ~5 ms, e o pitch, ~20 ms); a latência total depende do driver de áudio e aparece no rodapé do programa. Se ouvir estalos, mude **Latência** para *Equilibrada* ou *Segura*.

## Problemas comuns

| Sintoma | O que fazer |
|---|---|
| "Não consegui abrir o áudio" | Troque a **API de áudio** (WASAPI ↔ MME) e feche apps que usem o microfone em modo exclusivo. |
| Ninguém me ouve no Discord | Confirme `CABLE Output` no Discord e `CABLE Input` aqui. Teste com o **F8** (bypass). |
| Eco / microfonia | Use fones, ou desmarque "Ouvir minha voz". |
| Voz "picotada" | Use o gate com menos redução, ou suba a **Soltura/Espera**. |
| Ruído de ventilador | **Calibrar ruído** (2 s em silêncio) + intensidade 40–60 %. |
| "Faltam componentes" | Rode o **`INSTALAR.bat`** de novo. |
| Qualquer erro estranho | Veja `%APPDATA%\VozDublador\erro.log`. |

## Limitações conhecidas

- O **pitch** é granular (rápido e leve): ótimo para voz de monstro/robô/esquilo; em mudanças pequenas (±2 semitons) soa natural, em grandes mostra artefatos.
- A interface foi validada por testes automáticos e simulação, mas **ainda precisa de mais testes em PCs reais** — se algo falhar, abra uma *issue* com o `erro.log`. Capturas de tela são bem-vindas!
- Só Windows na prática (depende do cabo virtual). Em Linux/macOS o motor roda, mas faltam os atalhos de instalação.

## Para desenvolvedores

```
dsp.py            motor de áudio (numpy + scipy), sem placa de som → testável offline
presets.py        presets embutidos
audio_io.py       PortAudio (sounddevice): dispositivos, stream duplex, monitor
voz_dublador.py   interface (tkinter)
tests/            testes do DSP e teste de fumaça da interface (sem Tk/áudio)
tools/            gerador das imagens e scripts do instalador
```

```bash
pip install numpy scipy
python tests/test_dsp.py          # 10 testes do motor (pitch, gate, de-esser, ruído, velocidade…)
python tests/test_app_smoke.py    # interface com dublês de Tk e de áudio
python tools/make_assets.py       # regenera as imagens (precisa de matplotlib e pillow)
```

Quer um `.exe` sem instalar Python? Em **Actions → "gerar-exe (experimental)" → Run workflow** o GitHub empacota um `VozDublador.exe` com PyInstaller.

## Licença

[MIT](LICENSE) — use, modifique e compartilhe à vontade.
