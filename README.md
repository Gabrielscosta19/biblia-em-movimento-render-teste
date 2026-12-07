# Cachoeira — teste combinado (Blender, 5 s) — CENA v14 RECOMPOSTA

Teste de 5 segundos (150 quadros, 854×480, 30 fps nativos) de uma cachoeira
em vale em U vulcânico islandês, feito combinando os melhores métodos já
provados no projeto Bíblia em Movimento — sem criação 100% por IA:

- **Terreno real:** DEM Copernicus GLO-30 da Islândia (Skógafoss) → heightmap
  16 bits + ruído fractal + vale em U esculpido.
- **Modelos escaneados CC0 (Poly Haven):** rochas e penhascos reais.
- **Cachoeira:** plano curvo com shader Cycles animado (fluxo, espuma,
  faixas de quebra, névoa na base).
- **Névoa:** Mist pass + compositor (sem volumetria real — é o que custa caro)
  + 38 puffs irregulares de névoa à deriva (sem cartões retangulares).
- **Luz + grade:** HDRI overcast + sol suave, AgX Punchy, Color Balance,
  Glare Fog Glow, vinheta, grão no ffmpeg.
- **IA com parcimônia:** só o denoise OIDN. Nenhuma imagem/vídeo gerado por IA.

## Cena v14 (recomposta em 06/12 ~19:56 — ESTA é a cena do pacote)

A versão anterior deste pacote (montada 06/12 22:03) continha a cena ANTIGA,
rejeitada pelo Gabriel ("uma vala com um lençol branco e nevoa quadrada"):
câmera a 130 m, 40 mm, 4 cartões retangulares de névoa, lago plano, rio até
y=-150. O pacote foi RECONSTRUÍDO em 07/12 com a cena v14 recomposta.
NÃO suba as partes antigas (SHA 199e9907...).

- Vale em U aberto (meia-largura 30 m no lábio → 135 m em y=-200).
- Câmera (0, -118, 18), 35 mm, push-in 118 m → 92 m ao longo dos 150 quadros.
- Cachoeira ~1/4 da largura do quadro.
- Rio contínuo até y=-260, fluindo em direção à câmera.
- 38 puffs irregulares de névoa (MistBase 22 + MistMid 8 + FogPuff 8);
  nenhum cartão retangular, nenhum lago plano, nenhuma rocha flutuante.
- PBR triplanar no terreno (corrige o estiramento vertical da projeção plana).
- 74 objetos; 43 imagens empacotadas no .blend.
- Quadro 1 verificado localmente (46,6 s): vale aberto, queda central,
  rio contínuo — os 3 problemas nomeados pelo Gabriel estão resolvidos.
  Resíduos honestos: o tiling do terreno ainda repete nas paredes e a queda
  ainda é uma lâmina branca bastante uniforme; o rio ainda é liso num still.

## O que tem neste pacote (total ~144 MB)

| Arquivo | Tamanho | Para quê |
|---|---|---|
| `cena_cachoeira.blend.part-aa` … `part-ag` | 7 × ≤20 MB | O `.blend` v14 dividido (ver abaixo) |
| `render_anim.py` | 1,3 KB | Renderiza uma faixa de quadros (Cycles 8 + OIDN) |
| `build_scene.py` | 44 KB | Reconstrói a cena v14 do zero (reprodutível) |
| `assets/heightmap_cachoeira.png` | 112 KB | Heightmap 16 bits do cânion (usado pelo build) |
| `.github/workflows/render-cachoeira.yml` | ~3 KB | Workflow do GitHub Actions |
| `README.md` | — | Este arquivo |

O `.blend` é autocontido (texturas e modelos empacotados com `pack_all()`),
≈ 144 MB. SHA256 do `.blend` remontado (v14):

```
d00ad61cbaf3fdcc6e38e44f26ebf9cf25ea3d622da1389abe7174fa720f5f30
```

## Por que o .blend está dividido

O GitHub recusa arquivo único acima de 25 MB no upload pela interface web
e acima de 100 MB no `git push`. O `.blend` (144 MB) foi dividido com:

```
split -b 20M cena_cachoeira.blend cena_cachoeira.blend.part-
```

O workflow remonta com `cat cena_cachoeira.blend.part-* > cena_cachoeira.blend`
e confere o SHA256. Localmente é só fazer o mesmo `cat`.

## Como rodar (GitHub Actions)

1. Suba todos os arquivos deste pacote para o repositório público
   `biblia-em-movimento-render-teste` (raiz do repo).
2. Aba **Actions** → **Render Cachoeira (Blender Cycles CPU)** → **Run workflow**.
3. Informe `start_frame` (padrão 1) e `frame_count` (padrão 150 = 5 s).
4. O job baixa o Blender 4.0.2 oficial (tenta `download.blender.org`;
   se falhar, usa o espelho NLUUG `ftp.nluug.nl`), renderiza a faixa e
   **codifica o MP4 dentro do job com ffmpeg** — os PNGs nunca são enviados
   como artefato (150 PNGs estourariam a cota de 500 MB).
5. Baixe o artefato `cachoeira-5s-f1-n150` (MP4, 5 s, 30 fps).

## Custo medido (local, CPU desta VM)

- Quadro 1 da v14: **46,6 s** a 854×480, Cycles 8 amostras + OIDN
  (pico de RAM 1.245 MB — cabe num runner).
- 150 quadros ≈ **115–150 min** de runner por clipe de 5 s
  (a ~47–60 s/quadro; o workflow tolera até 300 s/quadro e 360 min/job).
- No repositório **privado** isso conta na franquia (~2.000 min Linux/mês).
- No repositório **público** os minutos Linux são gratuitos e, segundo a
  documentação, ilimitados — **é exatamente isso que este teste vai verificar
  na prática** (além do limite de 6 h por job e 20 jobs concorrentes).

## Status

- Cena v14 construída e verificada localmente (quadro 1 visto, 14 rodadas
  de build/correção; recomposição do vale em 06/12 ~19:56).
- **Nada aqui foi enviado ao GitHub ainda** — o upload é manual, pelo navegador.
- Licenças: tudo CC0 (Poly Haven) ou próprio. Nenhum arquivo Megascans
  (não pode ir para repo público). Blender e Godot são gratuitos.
