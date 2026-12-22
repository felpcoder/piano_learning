# Catálogo de habilidades

**O que é:** a lista de tudo o que o curso pode cobrar, organizada por **área** e por **nível**, com o critério
numérico de domínio e o jeito de treinar cada item. **Não tem calendário.**

**O que não é:** a ementa. A ementa diz *em que semana* cada habilidade entra e quais são as metas do
trimestre. Ela é escrita **depois da aula de investigação** (Aula 1), a partir da fronteira medida em cada área,
e só vale quando o aluno aprova (`ementa.md` + `ementa.json`; ver `processo-aula.md`).

Na investigação, o catálogo é o **mapa da sondagem**: em cada área começa no nível 1, sobe enquanto passa, e
a fronteira é o primeiro nível em que falha duas vezes.

## Como o catálogo funciona

- **Cada habilidade tem um ID** (ex.: `ESC-01`). Os dados completos, com os critérios numéricos que o
  avaliador confere, estão em `exercicios/habilidades.json` (`./piano ver ESC-01` mostra um item). O estado de
  cada uma está em `progresso.md`.
- **Nível** é a ordem pedagógica *dentro da área* (1 = mais básico). Itens com o mesmo nível podem ser feitos
  em paralelo. O nível não diz quando: isso é da ementa.
- **Estados:** novo → em estudo → revisão → **dominado**. *Dominado* = critério cumprido em 4 dias diferentes
  ao longo de pelo menos uma semana (repetição espaçada: revisões em 1, 2, 4, 7, 14 e 30 dias) **e** D4 aprovado
  **e** D5 aprovado a frio num dia depois do D4. O que a investigação mostrar que já se sabe fica "dominado
  provisório" até passar a frio numa aula seguinte. A habilidade conta como **fechada** para avançar com D4 + D5
  a frio (`processo-aula.md`), mesmo antes de completar os 4 dias.
- **Medições** (feitas pelo `./piano`, a partir do MIDI):
  - *notas*: certas, erradas (com compasso/tempo), faltando, extras;
  - *tempo*: BPM real × alvo, desvio de cada nota em relação ao pulso (ms), desvio máximo, regularidade,
    aceleração ao longo do exercício, hesitações (paradas) e, com o clique do script, atraso/adiantamento
    em relação ao metrônomo;
  - *dinâmica*: velocity média, irregularidade (CV%), contraste p/f, crescendo, equilíbrio entre as mãos;
  - *articulação*: legato (a nota dura até a próxima) e staccato (≤ 60% do valor);
  - *duração*: toda nota tocada segurada pelo valor escrito (`duracao_min_pct` ≥ 85%, padrão em ritmo, leitura, técnica e peça; não vale no "Só notas");
  - *mãos juntas*: assincronia entre MD e ME; *acordes*: notas "espalhadas";
  - *dedilhado*: o MIDI não vê dedos; o avaliador aponta atrasos/saltos de volume nas passagens do polegar.
- **Tolerâncias de referência:** ±40 ms = perfeito, ±80 ms = bom, ±120 ms = aceitável.
- **Como subir o andamento:** comece a 60–70% do alvo. Três tentativas limpas seguidas → +4 a +6 BPM. Duas
  falhas seguidas → volte 4–6 BPM. Nunca "atropele" um erro: pare, isole, conserte devagar.

## Exercícios disponíveis (e as variações de cada um)

- **Só notas** (página, modo "Só notas"; terminal: `./piano notas`): a nota aparece na pauta e você toca.
  - faixa (clave de Sol, de Fá, central, pauta dupla, com linhas suplementares) ou De/Até livres;
  - acidentes: nenhum · ♯/♭ soltos · armaduras de Sol, Ré, Lá, Mi, Fá, Si♭ e Mi♭ maior;
  - saltos: só vizinhas · até 3ª · 4ª · 5ª · 6ª · 8ª;
  - **juntas**: só notas soltas · algumas duplas · algumas duplas e triplas · só duplas · duplas e triplas ·
    só triplas. Dupla = intervalo harmônico da escala (3ª, 5ª, 6ª, 8ª, às vezes 2ª, 4ª, 7ª). Tripla = tríade
    da escala, no estado fundamental ou invertida. As teclas do grupo têm de ser tocadas **juntas** (até
    0,35 s entre a primeira e a última) e têm de ser **exatamente** as do grupo: nota a mais, a menos ou trocada
    é erro, e o grupo fica na tela até você acertar;
  - no terminal também: `--modo nome` (nome → tecla), `--modo tecla` (desenho do teclado → tecla),
    `--modo sequencia` (2–4 notas por vez), `--foco` (pesa as notas que mais erra).
- **Leitura à primeira vista** (página, modo "Leitura"; terminal: `./piano leitura`): partitura curta e sempre
  nova, com metrônomo. Vale a **nota certa no momento certo**. Mesmas faixas, acidentes, saltos e **juntas**
  (só na página) do "Só notas", mais nível rítmico 1–8, compasso (4/4, 3/4, 2/4) e número de compassos.
- **Só ritmo** (página; terminal: `./piano ritmo`): `--modo ler` (o padrão aparece numa grade com a contagem)
  e `--modo eco` (o padrão toca escondido e você repete). Níveis 1–8 introduzem as figuras aos poucos.
- **Técnica** (página, modo "Técnica"; terminal: `./piano escala` / `./piano acordes`): escala, arpejo e
  pentacorde em qualquer tom, maior ou menor, 1–2 oitavas, MD/ME/juntas, movimento paralelo ou contrário,
  figura, articulação e dinâmica; cadências, inversões e tríades da escala.
- **Teoria no piano** (página; terminal: `./piano teoria`): tom/semitom, intervalos, tríades maior/menor
  (invertidas opcional), escala pela fórmula. Você responde tocando.
- **Peça** (página; terminal: `./piano tocar`): trecho de compassos, uma mão só, ♩ do exercício.
- **Trechos da pasta de músicas** (`../musicas/`, em planos da página): notas, ritmo, leitura, melodia, baixo,
  melodia + baixo, mãos juntas.

## Repertório sugerido (além do Livro 1 e 2 da Leila Fletcher)
- *Ode à Alegria* (Beethoven, arranjo simples), já em `exercicios/pecas/`.
- *When the Saints Go Marching In* (tradicional): anacruse, notas longas.
- *Minueto em Sol*, BWV Anh. 114 (Petzold, do Caderno de Anna Magdalena Bach).
- Para leitura à primeira vista: Bartók, *Mikrokosmos* vol. 1 (nº 1–20), e Czerny op. 599 (primeiros números).
- Cantigas populares em posição de 5 dedos (*Ciranda, cirandinha*, *Marcha soldado*) para tocar de ouvido.

## Habilidades por área

Gerado de `exercicios/habilidades.json` por `./piano progresso md` (nova habilidade:
`./piano progresso adicionar <ID> --nome "..." --area <área> --nivel N --criterio "..." --treino "..."`).

<!-- tabela gerada por progresso.py: não edite abaixo desta linha -->

### Leitura de notas

| Nível | ID | Habilidade | Critério de domínio | Como treinar |
|---|---|---|---|---|
| 1 | LEI-01 | Leitura — clave de Sol, Dó4 a Sol5 | 25 notas: ≥ 95% de acerto e tempo médio ≤ 2,0 s por nota | `./piano notas --faixa sol-basica --n 25` |
| 1 | LEI-NOMES | Teclas pelo nome (qualquer oitava), sem olhar o desenho do teclado | 20 nomes: 100% de acerto e tempo médio ≤ 1,5 s | `./piano notas --modo nome --de C3 --ate C6 --n 20` |
| 2 | LEI-02 | Leitura — clave de Fá, Fá2 a Dó4 | 25 notas: ≥ 95% de acerto e tempo médio ≤ 2,0 s | `./piano notas --faixa fa-basica --n 25` |
| 3 | LEI-03 | Leitura — pauta dupla (Fá2 a Sol5) e notas-guia | 30 notas misturando as claves: ≥ 95% e tempo médio ≤ 2,0 s | `./piano notas --faixa dupla-basica --n 30` |
| 3 | LEI-PV1 | Leitura à primeira vista com ritmo — clave de Sol (Dó4–Sol4, semínimas e mínimas) | 6 partituras de 2 compassos a ♩=60, nunca vistas: ≥ 80% das rodadas com 0 notas erradas e ≥ 85% das notas a ±80 ms do clique | `./piano leitura --de C4 --ate G4 --nivel 2 --saltos 2 --bpm 60 --rodadas 6` |
| 4 | LEI-07 | Leitura por intervalos (2ª a 5ª): ler o desenho, não nota a nota | 15 pares de notas: ≥ 90% e tempo médio ≤ 1,8 s por nota | `./piano notas --modo sequencia --seq 2 --faixa dupla-basica --n 15` |
| 5 | LEI-08 | Notas juntas na pauta: duplas (intervalos harmônicos) e triplas (tríades e inversões) | 12 grupos (duplas e triplas, clave de Sol): ≥ 90% certos de primeira e tempo médio ≤ 3,0 s por grupo | página: `{"modo": "notas", "faixa": "sol-basica", "juntas": "23", "n": 12}` |
| 6 | LEI-04 | Linhas suplementares — Lá3 a Dó6 (Sol) e Dó2 a Mi4 (Fá) | 20 notas em cada clave: ≥ 90% e tempo médio ≤ 2,5 s | `./piano notas --faixa sol-ampla --n 20`; `./piano notas --faixa fa-ampla --n 20` |
| 6 | LEI-PV2 | Leitura à primeira vista com ritmo — clave de Fá (Dó3–Sol3) e Sol (Dó4–Dó5), com colcheias | 6 partituras por clave a ♩=60: ≥ 80% das rodadas com 0 notas erradas e ≥ 85% a ±80 ms | `./piano leitura --de C3 --ate G3 --nivel 4 --saltos 2 --bpm 60 --rodadas 6`; `./piano leitura --de C4 --ate C5 --nivel 4 --saltos 3 --bpm 60 --rodadas 6` |
| 7 | LEI-05 | Acidentes (# e b) e armaduras de Sol, Ré e Fá maior | 25 notas com acidentes na pauta dupla: ≥ 90% e tempo médio ≤ 2,5 s; nomear as armaduras sem erro | `./piano notas --faixa dupla-basica --acidentes --n 25` |
| 8 | LEI-06 | Leitura de sequências (4 notas por vez, à primeira vista) | 10 sequências de 4 notas na pauta dupla: ≥ 90% e tempo médio ≤ 1,5 s por nota | `./piano notas --modo sequencia --seq 4 --faixa dupla-basica --n 10` |
| 8 | LEI-PV3 | Leitura à primeira vista com ritmo — 4 compassos, pontuadas e saltos até 5ª | 6 partituras de 4 compassos a ♩=66 (Sol: Dó4–Sol5; Fá: Fá2–Dó4): ≥ 80% das rodadas com 0 notas erradas e ≥ 85% a ±80 ms | `./piano leitura --faixa sol-basica --nivel 5 --saltos 4 --compassos 4 --bpm 66 --rodadas 6`; `./piano leitura --faixa fa-basica --nivel 5 --saltos 4 --compassos 4 --bpm 66 --rodadas 6` |

### Ritmo

| Nível | ID | Habilidade | Critério de domínio | Como treinar |
|---|---|---|---|---|
| 1 | RIT-00 | Pulso interno: manter o andamento depois que o metrônomo para | 4 compassos de semínimas a ♩=72 só com a contagem: ≥ 85% dos ataques a ±80 ms do pulso original, 0 faltas | `./piano ritmo --padrao 'x/q x/q x/q x/q \| x/q x/q x/q x/q \| x/q x/q x/q x/q \| x/q x/q x/q x/q' --bpm 72 --rodadas 3 --so-contagem` |
| 1 | RIT-01 | Ritmo nível 1 — semibreve, mínima, semínima (4/4) | 6 padrões de 2 compassos a ♩=70: ≥ 80% das rodadas aprovadas (cada uma: ≥ 85% dos ataques a ±80 ms, 0 faltas/extras) | `./piano ritmo --nivel 1 --bpm 70 --rodadas 6` |
| 2 | RIT-02 | Ritmo nível 2 — pausas de semínima e mínima | 6 padrões a ♩=70: ≥ 80% das rodadas aprovadas | `./piano ritmo --nivel 2 --bpm 70 --rodadas 6` |
| 3 | RIT-03 | Ritmo nível 3 — mínima pontuada; 3/4 e 2/4 | 6 padrões a ♩=72: ≥ 80% das rodadas aprovadas | `./piano ritmo --nivel 3 --bpm 72 --rodadas 6` |
| 4 | RIT-04 | Ritmo nível 4 — colcheias | 6 padrões a ♩=72: ≥ 80% das rodadas aprovadas | `./piano ritmo --nivel 4 --bpm 72 --rodadas 6` |
| 5 | RIT-05 | Ritmo nível 5 — semínima pontuada + colcheia | 6 padrões a ♩=72: ≥ 80% das rodadas aprovadas | `./piano ritmo --nivel 5 --bpm 72 --rodadas 6` |
| 6 | RIT-06 | Ritmo nível 6 — pausa de colcheia, contratempo e síncope | 6 padrões a ♩=72: ≥ 80% das rodadas aprovadas | `./piano ritmo --nivel 6 --bpm 72 --rodadas 6` |
| 7 | RIT-ECO | Ditado rítmico (eco): ouvir 1 compasso e repetir | 6 padrões de nível 4 a ♩=72: ≥ 80% das rodadas aprovadas | `./piano ritmo --modo eco --nivel 4 --compassos 1 --bpm 72 --rodadas 6` |
| 8 | RIT-07 | Ritmo nível 7 — semicolcheias | 6 padrões a ♩=60: ≥ 80% das rodadas aprovadas | `./piano ritmo --nivel 7 --bpm 60 --rodadas 6` |
| 9 | RIT-08 | Ritmo nível 8 — colcheia pontuada + semicolcheia; tercinas | 6 padrões a ♩=60: ≥ 80% das rodadas aprovadas | `./piano ritmo --nivel 8 --bpm 60 --rodadas 6` |

### Teoria no piano

| Nível | ID | Habilidade | Critério de domínio | Como treinar |
|---|---|---|---|---|
| 1 | TEO-01 | Tom e semitom no teclado (responder tocando) | 20 perguntas de tom/semitom acima/abaixo: ≥ 90% certas de primeira e ≤ 4 s para responder | `./piano teoria --tipos passo --n 20` |
| 2 | TEO-02 | Tríade maior e menor (4+3 / 3+4) em qualquer tom, responder tocando | 12 tríades M/m em estado fundamental, 3 notas juntas: ≥ 90% certas de primeira e ≤ 4 s para responder | `./piano teoria --tipos triade --qualidades M,m --n 12` |

### Técnica (5 dedos)

| Nível | ID | Habilidade | Critério de domínio | Como treinar |
|---|---|---|---|---|
| 1 | TEC-01 | Pentacordes (5 dedos) de Dó e Sol, legato, mãos separadas | ♩=60 em colcheias, cada mão: 0 erros, desvio médio ≤ 40 ms, legato ≥ 80%, irregularidade de volume ≤ 20% | `./piano escala --tipo pentacorde --tom C --maos MD --figura e --bpm 60 --articulacao legato`; `./piano escala --tipo pentacorde --tom C --maos ME --figura e --bpm 60 --articulacao legato`; `./piano escala --tipo pentacorde --tom G --maos MD --figura e --bpm 60 --articulacao legato`; `./piano escala --tipo pentacorde --tom G --maos ME --figura e --bpm 60 --articulacao legato` |
| 2 | TEC-02 | Pentacordes de Fá, Ré e Lá menor, mãos juntas | ♩=66 em colcheias: 0 erros, desvio médio ≤ 40 ms, assincronia ≤ 30 ms | `./piano escala --tipo pentacorde --tom F --maos MJ --figura e --bpm 66 --articulacao legato`; `./piano escala --tipo pentacorde --tom D --maos MJ --figura e --bpm 66 --articulacao legato`; `./piano escala --tipo pentacorde --tom A --modo menor --maos MJ --figura e --bpm 66 --articulacao legato` |

### Escalas e arpejos

| Nível | ID | Habilidade | Critério de domínio | Como treinar |
|---|---|---|---|---|
| 1 | ESC-01 | Escala de Dó maior, 1 oitava, mãos separadas | ♩=60 em colcheias, MD e ME: 0 erros, desvio médio ≤ 40 ms, máx ≤ 100 ms, 0 hesitações, BPM ±6%, legato ≥ 80%, volume (CV) ≤ 20% | `./piano escala --tom C --maos MD --figura e --bpm 60`; `./piano escala --tom C --maos ME --figura e --bpm 60` |
| 2 | ESC-02 | Escala de Sol maior, 1 oitava, mãos separadas | ♩=60 em colcheias, MD e ME: mesmos critérios da ESC-01 | `./piano escala --tom G --maos MD --figura e --bpm 60`; `./piano escala --tom G --maos ME --figura e --bpm 60` |
| 3 | ESC-03 | Escala de Dó maior, 1 oitava, mãos juntas | ♩=60 em colcheias: 0 erros, desvio médio ≤ 45 ms, assincronia média ≤ 30 ms, 0 hesitações | `./piano escala --tom C --maos MJ --figura e --bpm 60` |
| 4 | ESC-04 | Escalas de Ré e Fá maior, 1 oitava, mãos separadas | ♩=60 em colcheias, cada mão: 0 erros, desvio médio ≤ 40 ms (atenção ao Fá# e Dó# de Ré; ao Sib e dedo 4 da MD em Fá) | `./piano escala --tom D --maos MD --figura e --bpm 60`; `./piano escala --tom D --maos ME --figura e --bpm 60`; `./piano escala --tom F --maos MD --figura e --bpm 60`; `./piano escala --tom F --maos ME --figura e --bpm 60` |
| 5 | ESC-05 | Lá menor (natural e harmônica), 1 oitava, mãos separadas | ♩=60 em colcheias, cada mão e cada forma: 0 erros, desvio médio ≤ 40 ms | `./piano escala --tom A --modo menor --maos MD --figura e --bpm 60`; `./piano escala --tom A --modo menor --maos ME --figura e --bpm 60`; `./piano escala --tom A --modo menor-harmonica --maos MD --figura e --bpm 60`; `./piano escala --tom A --modo menor-harmonica --maos ME --figura e --bpm 60` |
| 6 | ARP-01 | Arpejos de Dó e Sol maior, 1 oitava, mãos separadas | ♩=60 em colcheias, cada mão: 0 erros, desvio médio ≤ 45 ms | `./piano escala --tipo arpejo --tom C --maos MD --figura e --bpm 60`; `./piano escala --tipo arpejo --tom C --maos ME --figura e --bpm 60`; `./piano escala --tipo arpejo --tom G --maos MD --figura e --bpm 60`; `./piano escala --tipo arpejo --tom G --maos ME --figura e --bpm 60` |
| 6 | ESC-06 | Escala de Sol maior, 1 oitava, mãos juntas | ♩=66 em colcheias: 0 erros, desvio médio ≤ 40 ms, assincronia ≤ 30 ms | `./piano escala --tom G --maos MJ --figura e --bpm 66` |
| 7 | ESC-07 | Dó e Sol maior, 2 oitavas, mãos separadas | ♩=72 em colcheias, cada mão: 0 erros, desvio médio ≤ 40 ms, passagens do polegar sem atraso > 40 ms | `./piano escala --tom C --oitavas 2 --maos MD --figura e --bpm 72`; `./piano escala --tom C --oitavas 2 --maos ME --figura e --bpm 72`; `./piano escala --tom G --oitavas 2 --maos MD --figura e --bpm 72`; `./piano escala --tom G --oitavas 2 --maos ME --figura e --bpm 72` |
| 8 | ARP-02 | Arpejos de Fá maior e Lá menor, 1 oitava, mãos separadas | ♩=60 em colcheias, cada mão: 0 erros, desvio médio ≤ 45 ms | `./piano escala --tipo arpejo --tom F --maos MD --figura e --bpm 60`; `./piano escala --tipo arpejo --tom F --maos ME --figura e --bpm 60`; `./piano escala --tipo arpejo --tom A --modo menor --maos MD --figura e --bpm 60`; `./piano escala --tipo arpejo --tom A --modo menor --maos ME --figura e --bpm 60` |
| 9 | ESC-08 | Dó e Sol maior, 2 oitavas, mãos juntas | ♩=72 em colcheias: 0 erros, desvio médio ≤ 40 ms, assincronia ≤ 30 ms | `./piano escala --tom C --oitavas 2 --maos MJ --figura e --bpm 72`; `./piano escala --tom G --oitavas 2 --maos MJ --figura e --bpm 72` |
| 10 | ARP-03 | Arpejos de Dó e Sol maior, 2 oitavas, mãos separadas | ♩=60 em colcheias, cada mão: 0 erros, desvio médio ≤ 45 ms, passagem do polegar sem atraso > 40 ms | `./piano escala --tipo arpejo --tom C --oitavas 2 --maos MD --figura e --bpm 60`; `./piano escala --tipo arpejo --tom C --oitavas 2 --maos ME --figura e --bpm 60`; `./piano escala --tipo arpejo --tom G --oitavas 2 --maos MD --figura e --bpm 60`; `./piano escala --tipo arpejo --tom G --oitavas 2 --maos ME --figura e --bpm 60` |
| 10 | ESC-09 | Ré e Fá maior e Lá menor harmônica, 1 oitava, mãos juntas | ♩=66 em colcheias: 0 erros, desvio médio ≤ 40 ms, assincronia ≤ 30 ms | `./piano escala --tom D --maos MJ --figura e --bpm 66`; `./piano escala --tom F --maos MJ --figura e --bpm 66`; `./piano escala --tom A --modo menor-harmonica --maos MJ --figura e --bpm 66` |
| 11 | ESC-META | Dó maior, 2 oitavas, mãos juntas, ♩=80 em colcheias | 0 erros, desvio médio ≤ 35 ms, máx ≤ 90 ms, assincronia ≤ 25 ms, volume (CV) ≤ 15%, BPM ±5%, 0 hesitações — em 3 dias diferentes | `./piano escala --tom C --oitavas 2 --maos MJ --figura e --bpm 80` |

### Acordes e cadências

| Nível | ID | Habilidade | Critério de domínio | Como treinar |
|---|---|---|---|---|
| 1 | ACO-01 | Tríades da escala de Dó (I, ii, iii, IV, V, vi) em bloco | ♩=60 em mínimas, MD e ME: 0 erros, notas do acorde juntas (espalhamento ≤ 40 ms), desvio ≤ 50 ms | `./piano acordes --tipo triades --maos MD --bpm 60`; `./piano acordes --tipo triades --maos ME --bpm 60` |
| 2 | ACO-02 | Inversões das tríades de Dó, Fá e Sol (MD) | ♩=60 em mínimas: 0 erros, espalhamento ≤ 35 ms, 0 hesitações; saber nomear cada inversão | `./piano acordes --tipo inversoes --tom C --maos MD --bpm 60`; `./piano acordes --tipo inversoes --tom F --maos MD --bpm 60`; `./piano acordes --tipo inversoes --tom G --maos MD --bpm 60` |
| 3 | ACO-03 | Cadência I–IV–V–I em Dó (MD com inversões + baixo na ME) | ♩=60 em mínimas, 2 vezes seguidas: 0 erros, assincronia ≤ 35 ms, espalhamento ≤ 35 ms | `./piano acordes --tipo cadencia --progressao 'I IV V I' --tom C --maos MJ --bpm 60` |
| 4 | ACO-04 | Cadência I–IV–V7–I em Dó, Sol e Fá (mãos juntas) | ♩=72 em mínimas, nos três tons: 0 erros, assincronia ≤ 30 ms, espalhamento ≤ 30 ms | `./piano acordes --tipo cadencia --progressao 'I IV V7 I' --tom C --maos MJ --bpm 72`; `./piano acordes --tipo cadencia --progressao 'I IV V7 I' --tom G --maos MJ --bpm 72`; `./piano acordes --tipo cadencia --progressao 'I IV V7 I' --tom F --maos MJ --bpm 72` |
| 5 | ACO-05 | Acompanhamento em acorde quebrado na ME (I–IV–V7–I) | ♩=72 em colcheias, Dó e Sol: 0 erros, desvio médio ≤ 40 ms, volume uniforme (CV ≤ 20%) | `./piano acordes --tipo cadencia --progressao 'I IV V7 I' --tom C --maos ME --estilo quebrado --bpm 72`; `./piano acordes --tipo cadencia --progressao 'I IV V7 I' --tom G --maos ME --estilo quebrado --bpm 72` |

### Independência, dinâmica e articulação

| Nível | ID | Habilidade | Critério de domínio | Como treinar |
|---|---|---|---|---|
| 1 | IND-01 | Independência: legato numa mão, staccato na outra | ♩=72: 0 erros, legato ≥ 80% e staccato ≥ 80% corretos, assincronia ≤ 40 ms | `./piano tocar legato-staccato-C` |
| 2 | IND-02 | Movimento contrário (pentacordes de Dó e Sol) | ♩=66 em colcheias: 0 erros, assincronia ≤ 30 ms, desvio médio ≤ 45 ms | `./piano escala --tipo pentacorde --tom C --maos MJ --movimento contrario --figura e --bpm 66`; `./piano escala --tipo pentacorde --tom G --maos MJ --movimento contrario --figura e --bpm 66` |
| 3 | IND-03 | Dinâmica: p × f e crescendo/diminuendo audíveis | Pentacorde de Dó: subida p / descida f com diferença ≥ 8 de velocity; cresc e dim com variação ≥ 10 | `./piano escala --tipo pentacorde --tom C --maos MD --figura q --bpm 72 --dinamica p-f`; `./piano escala --tipo pentacorde --tom C --maos ME --figura q --bpm 72 --dinamica f-p`; `./piano escala --tom C --maos MD --figura q --bpm 72 --dinamica cresc-dim` |
| 4 | IND-04 | Equilíbrio: melodia (MD) forte, acompanhamento (ME) suave | Pentacorde mãos juntas e Ode à Alegria: MD ≥ 8–10 de velocity acima da ME, sem perder o tempo | `./piano escala --tipo pentacorde --tom C --maos MJ --figura q --bpm 72 --dinamica md-forte`; `./piano tocar ode-alegria-mj` |
| 5 | IND-05 | Ritmos diferentes entre as mãos (colcheias × notas longas) | ♩=60: 0 erros, desvio médio ≤ 50 ms, assincronia ≤ 40 ms, 0 hesitações | `./piano tocar ritmos-diferentes-C` |

### Repertório

| Nível | ID | Habilidade | Critério de domínio | Como treinar |
|---|---|---|---|---|
| 1 | REP-01 | Leila Fletcher, Livro 1 — concluir as últimas peças | Cada peça restante do início ao fim, no andamento indicado, sem parar e com ≤ 1 nota errada (avaliada em aula com ./piano capturar ou um JSON da peça) | em aula |
| 2 | REP-02 | Ode à Alegria (Beethoven) — MD, depois mãos juntas | ♩=80: 100% das notas, desvio médio ≤ 50 ms, 0 hesitações; mãos juntas com melodia mais forte | `./piano tocar ode-alegria-md`; `./piano tocar ode-alegria-mj` |
| 3 | REP-03 | Leila Fletcher, Livro 2 — primeiras peças (escolhidas em aula) | Peça do início ao fim no andamento combinado: ≥ 97% das notas, desvio médio ≤ 60 ms, 0 hesitações, dinâmicas audíveis | em aula |
| 4 | REP-04 | Peça com anacruse e síncope simples (sugestão: 'When the Saints', tradicional) | ♩=90: ≥ 97% das notas, desvio médio ≤ 60 ms, entrada da anacruse no lugar certo | em aula |
| 5 | REP-05 | Minueto em Sol (Petzold) — c. 1–8 MD → mãos juntas c. 1–16 | ♩=80: c. 1–16 mãos juntas, 100% das notas, desvio médio ≤ 45 ms, 0 hesitações, em 3 dias diferentes | `./piano tocar minueto-sol-petzold-md` |
| 6 | REP-06 | Peça livre escolhida pelo aluno (motivação) | Definido em aula conforme a peça | em aula |
