# Rascunho de ementa (antes da investigação) — NÃO ESTÁ EM VIGOR

> **Arquivado em 2026-12-13.** Este calendário foi escrito antes de o aluno tocar uma nota, por isso **não vale**.
> A ementa de verdade é escrita depois da aula de investigação, a partir da fronteira medida em cada área, e só
> vale quando o aluno aprova (`ementa.md` + `ementa.json`; ver `processo-aula.md`). Este arquivo fica só como
> referência de formato e de ideias de sequência. As habilidades, níveis e critérios estão em
> `catalogo-habilidades.md`.

# Ementa — 3 meses (12 semanas + 1 de folga)

**Aluno:** iniciante, quase terminando o *Piano Course* de Leila Fletcher, Livro 1. Piano digital via USB.
**Prática:** ~1 h/dia, com dias curtos ou sem prática (a ementa prevê versões de 20 e 5 minutos).
**Objetivos do trimestre:** (1) ler partitura nas claves de Sol e Fá, (2) tocar músicas, (3) técnica e ritmo.

## Como esta ementa funciona

- **Domínio manda, calendário sugere.** A semana indica quando um conteúdo é *liberado*. Só avançamos o
  núcleo da semana seguinte quando o núcleo da atual já foi aprovado ao menos uma vez. Atrasou? A semana 13
  é folga/reposição (e as festas de fim de ano caem nas semanas 2–3).
- **Cada habilidade tem um ID** (ex.: `ESC-01`). O catálogo completo, com o comando de treino e os
  critérios numéricos que o avaliador confere, está em `exercicios/habilidades.json`
  (`./piano ver ESC-01` mostra um item). O estado de cada uma está em `progresso.md`.
- **Estados:** novo → em estudo → revisão → **dominado**. *Dominado* = critério cumprido em 4 dias
  diferentes ao longo de pelo menos uma semana (repetição espaçada: revisões em 1, 2, 4, 7, 14 e 30 dias) — é o
  estado que `progresso.py` calcula. A habilidade só conta como **fechada** para avançar quando também cumpre
  D4 + D5 a frio (`processo-aula.md`).
- **Medições** (feitas pelo `./piano`, a partir do MIDI):
  - *notas*: certas, erradas (com compasso/tempo), faltando, extras;
  - *tempo*: BPM real × alvo, desvio de cada nota em relação ao pulso (ms), desvio máximo, regularidade,
    aceleração ao longo do exercício, hesitações (paradas), e — com o clique do script — atraso/adiantamento
    em relação ao metrônomo;
  - *dinâmica*: velocity média, irregularidade (CV%), contraste p/f, crescendo, equilíbrio entre as mãos;
  - *articulação*: legato (a nota dura até a próxima) e staccato (≤ 60% do valor);
  - *mãos juntas*: assincronia entre MD e ME; *acordes*: notas "espalhadas";
  - *dedilhado*: o MIDI não vê dedos; o avaliador aponta atrasos/saltos de volume nas passagens do polegar.
- **Tolerâncias de referência:** ±40 ms = perfeito, ±80 ms = bom, ±120 ms = aceitável.

## Metas do trimestre (mensuráveis)

| Área | Meta ao fim da semana 12 |
|---|---|
| Leitura | Pauta dupla Fá2–Sol5 + suplementares (Lá3–Dó6, Dó2–Mi4) com acidentes: ≥ 90–95% de acerto, ≤ 1,5–2,5 s por nota; sequências de 4 notas a ≤ 1,5 s/nota (`LEI-01…07`) |
| Ritmo | Níveis 1–6 dominados (≥ 85% dos ataques a ±80 ms, 0 faltas/extras); 7–8 em estudo; pulso interno estável sem metrônomo (`RIT-00…08`, `RIT-ECO`) |
| Escalas | Dó, Sol, Ré, Fá maior e Lá menor (natural/harmônica) 1 oitava mãos juntas; Dó e Sol 2 oitavas mãos juntas ♩=72 |
| **Meta-escala** | **Dó maior, 2 oitavas, mãos juntas, ♩=80 em colcheias: 0 erros, desvio médio ≤ 35 ms, máx ≤ 90 ms, assincronia ≤ 25 ms, irregularidade de volume ≤ 15%, em 3 dias diferentes** (`ESC-META`) |
| Arpejos | Dó, Sol, Fá, Lá m 1 oitava mãos separadas; Dó e Sol 2 oitavas ♩=60 colcheias (`ARP-01…03`) |
| Acordes | Tríades da escala, inversões de Dó/Fá/Sol, cadência I–IV–V7–I em Dó, Sol e Fá ♩=72 mãos juntas (`ACO-01…05`) |
| Independência | Legato × staccato simultâneos, movimento contrário, melodia ≥ 8 de velocity acima do acompanhamento, ritmos diferentes entre as mãos (`IND-01…05`) |
| Repertório | Livro 1 concluído; Ode à Alegria mãos juntas; 1–2 peças do Livro 2; peça com anacruse; **Minueto em Sol (Petzold) c. 1–16 mãos juntas ♩=80** (`REP-01…06`) |

> Sobre "escala de Dó a 80 BPM em semicolcheias": são 5,3 notas por segundo, nível de 6–9 meses para quem
> está saindo do Livro 1. Neste trimestre a meta é ♩=80 em **colcheias** (2,7 notas/s) com qualidade de
> timing; semicolcheias a ♩=60–80 entram como desafio do próximo trimestre.

## Rotina diária

A aula é **diária, ~1 h, e tudo acontece dentro dela** (não existe dever de casa). A divisão dos blocos, a escada
de saturação D1–D5 e o aproveitamento mínimo estão em `processo-aula.md` — onde esta ementa divergir, vale ele.

**Como subir o andamento:** comece a 60–70% do alvo. Três tentativas limpas seguidas → +4 a +6 BPM.
Duas falhas seguidas → volte 4–6 BPM. Nunca "atropele" um erro: pare, isole, conserte devagar.

---

## Mês 1 — Fundamentos: leitura nas duas claves, pulso estável, Dó e Sol

**Objetivos macro:** ler as notas de Dó3 a Sol5 sem contar linhas; manter o pulso com e sem metrônomo;
escala de Dó mãos juntas; tocar a Ode à Alegria mãos juntas.

### Semana 1 — Diagnóstico e base
| Área | Conteúdo | Treino | Critério de domínio |
|---|---|---|---|
| Diagnóstico (1ª aula) | Calibrar o clique; mini-testes de leitura, ritmo, escala e 1 peça do Livro 1 | `./piano calibrar`, `notas`, `ritmo`, `escala`, `capturar` | Define o que já está dominado e ajusta a ementa |
| Leitura | Clave de Sol Dó4–Sol5; notas-guia (Dó central, Sol4 = linha da clave, Dó5); nomes das teclas | `treino LEI-01`, `treino LEI-NOMES` | 95% e ≤ 2,0 s/nota; nomes 100% e ≤ 1,5 s |
| Ritmo | Semibreve, mínima, semínima; pulso interno | `treino RIT-01`, `treino RIT-00` | ≥ 85% a ±80 ms, 0 faltas |
| Técnica | Pentacordes de Dó e Sol, legato, peso igual nos dedos | `treino TEC-01` | 0 erros, desvio ≤ 40 ms, legato ≥ 80%, CV ≤ 20% |
| Escalas | Dó maior 1 oitava, mãos separadas; passagem do polegar; tom/semitom (T T S T T T S) | `treino ESC-01` | ♩=60 colcheias, 0 erros, desvio ≤ 40 ms, máx ≤ 100 ms |
| Teoria | Tom e semitom no teclado, respondendo tocando (página: modo Teoria) | `treino TEO-01` | ≥ 90% certas de primeira, ≤ 4 s |
| Repertório | Concluir as últimas peças do Livro 1 (`REP-01`) | `capturar` / JSON da peça | Sem parar, ≤ 1 nota errada |

### Semana 2 — Clave de Fá e pausas
| Área | Conteúdo | Treino | Critério |
|---|---|---|---|
| Leitura | Clave de Fá Fá2–Dó4; notas-guia (Fá3 = linha da clave, Dó3) | `treino LEI-02` | 95%, ≤ 2,0 s |
| Ritmo | Pausas de semínima e mínima | `treino RIT-02` | ≥ 80% das rodadas aprovadas |
| Acordes | Tríade maior/menor (4+3 / 3+4 semitons); tríades da escala de Dó em bloco | `treino ACO-01` | 0 erros, notas juntas (≤ 40 ms) |
| Teoria | Montar tríade maior/menor em qualquer tom pela fórmula (4+3 / 3+4), respondendo tocando | `treino TEO-02` | ≥ 90% certas de primeira, ≤ 4 s |
| Técnica | Legato × staccato numa mão (pentacorde) | `escala --tipo pentacorde --articulacao staccato` | staccato ≥ 80% |
| Escalas | Dó maior: consolidar ♩=60 | `treino ESC-01` | idem S1 |
| Repertório | Ode à Alegria — MD (posição de Dó; semínima pontuada + colcheia) (`REP-02`) | `tocar ode-alegria-md` | ♩=80, 100% notas, desvio ≤ 50 ms |

### Semana 3 — Pauta dupla e compasso ternário
| Área | Conteúdo | Treino | Critério |
|---|---|---|---|
| Leitura | Pauta dupla Fá2–Sol5, alternando claves | `treino LEI-03` | 95%, ≤ 2,0 s |
| 1ª vista | Partitura de 2 compassos (notas + ritmo) na clave de Sol, tocada com o clique | `treino LEI-PV1` | ≥ 80% das rodadas: 0 erros, ≥ 85% a ±80 ms |
| Ritmo | Mínima pontuada; 3/4 e 2/4 | `treino RIT-03` | ≥ 80% das rodadas |
| Escalas | Sol maior (Fá#) mãos separadas; armadura de Sol | `treino ESC-02` | ♩=60, 0 erros, ≤ 40 ms |
| Independência | MD legato × ME staccato e vice-versa | `treino IND-01` | legato e staccato ≥ 80%, assincronia ≤ 40 ms |
| Repertório | Ode à Alegria — mãos juntas, melodia por cima | `tocar ode-alegria-mj` | 100% notas, 0 hesitações |

### Semana 4 — Mãos juntas e colcheias (fechamento do mês 1)
| Área | Conteúdo | Treino | Critério |
|---|---|---|---|
| Leitura | Intervalos 2ª–5ª pelo desenho (linha-linha, linha-espaço) | `treino LEI-07` | 90%, ≤ 1,8 s/nota |
| Ritmo | Colcheias ("1 e 2 e") | `treino RIT-04` | ≥ 80% das rodadas |
| Escalas | Dó maior mãos juntas | `treino ESC-03` | ♩=60, 0 erros, assincronia ≤ 30 ms |
| Independência | Movimento contrário (pentacordes) | `treino IND-02` | assincronia ≤ 30 ms |
| **Recital 1** | Gravar Ode (MJ) + 1 peça do Livro 1; comparar com o diagnóstico | `capturar --nome recital1` | Sem parar; registro em `historico/` |

**Critério de saída do mês 1:** LEI-01/02 e RIT-01/02 em revisão ou dominados; ESC-01 dominado; ESC-03 aprovado ao menos 1×; Ode mãos juntas aprovada.

---

## Mês 2 — Mãos juntas e harmonia

**Objetivos macro:** ler com linhas suplementares e acidentes; escalas de Ré, Fá e Lá menor; inversões e
cadência I–IV–V–I; dinâmica e equilíbrio entre as mãos; começar o Livro 2.

### Semana 5 — Linhas suplementares e inversões
| Área | Conteúdo | Treino | Critério |
|---|---|---|---|
| Leitura | Suplementares: Lá3–Dó6 (Sol) e Dó2–Mi4 (Fá); o Dó central nas duas claves | `treino LEI-04` | 90%, ≤ 2,5 s |
| Ritmo | Semínima pontuada + colcheia | `treino RIT-05` | ≥ 80% das rodadas |
| 1ª vista | Partituras com colcheias, claves de Fá e de Sol | `treino LEI-PV2` | idem LEI-PV1 |
| Escalas | Ré maior (Fá#, Dó#) e Fá maior (Sib; MD 1-2-3-4) mãos separadas | `treino ESC-04` | ♩=60, 0 erros, ≤ 40 ms |
| Técnica | Pentacordes de Fá, Ré e Lá m mãos juntas | `treino TEC-02` | assincronia ≤ 30 ms |
| Acordes | Inversões (fundamental, 1ª, 2ª) de Dó, Fá e Sol | `treino ACO-02` | 0 erros, espalhamento ≤ 35 ms |
| Repertório | Livro 2 — 1ª peça (escolhida em aula; vira JSON em `exercicios/pecas/`) (`REP-03`) | `tocar <peça>` | ≥ 97% notas, ≤ 60 ms |

### Semana 6 — Acidentes, armaduras e a primeira cadência
| Área | Conteúdo | Treino | Critério |
|---|---|---|---|
| Leitura | Sustenidos/bemóis; armaduras de Sol, Ré e Fá | `treino LEI-05` | 90%, ≤ 2,5 s |
| Escalas | Lá menor natural e harmônica (relativa de Dó; Sol#) | `treino ESC-05` | ♩=60, 0 erros |
| Acordes | Cadência I–IV–V–I em Dó (MD com inversões, baixo na ME) | `treino ACO-03` | assincronia ≤ 35 ms |
| Dinâmica | p × f, crescendo/diminuendo audíveis | `treino IND-03` | contraste ≥ 8 de velocity; cresc ≥ 10 |
| Repertório | Livro 2 — 1ª peça polida; 2ª peça iniciada | `tocar <peça>` | idem |

### Semana 7 — Leitura à primeira vista e equilíbrio
| Área | Conteúdo | Treino | Critério |
|---|---|---|---|
| Leitura | Sequências de 4 notas (primeira vista diária) | `treino LEI-06` | 90%, ≤ 1,5 s/nota |
| 1ª vista | 4 compassos, figuras pontuadas, saltos até 5ª, ♩=66 | `treino LEI-PV3` | idem LEI-PV1 |
| Ritmo | Pausa de colcheia, contratempo, síncope simples | `treino RIT-06` | ≥ 80% das rodadas |
| Escalas | Sol maior mãos juntas; arpejos de Dó e Sol 1 oitava | `treino ESC-06`, `treino ARP-01` | ♩=66 / ♩=60, 0 erros |
| Independência | Melodia forte (MD) × acompanhamento suave (ME) | `treino IND-04` | MD ≥ 8–10 acima da ME |
| Repertório | Peça com anacruse (sugestão: *When the Saints*, tradicional) (`REP-04`) | `tocar <peça>` | anacruse no lugar, ≥ 97% |

### Semana 8 — Duas oitavas e ritmos diferentes (fechamento do mês 2)
| Área | Conteúdo | Treino | Critério |
|---|---|---|---|
| Escalas | Dó e Sol 2 oitavas mãos separadas | `treino ESC-07` | ♩=72, 0 erros, passagens sem atraso > 40 ms |
| Independência | Colcheias na MD × notas longas na ME | `treino IND-05` | ≤ 50 ms, assincronia ≤ 40 ms |
| Ritmo | Ditado rítmico (ouvir e repetir) | `treino RIT-ECO` | ≥ 80% das rodadas |
| **Recital 2** | 2 peças do Livro 2 / Saints + escala de Sol MJ | `capturar --nome recital2` | sem parar |

**Critério de saída do mês 2:** ESC-03/04/05 em revisão; ACO-02/03 aprovados; LEI-04/05 aprovados ao menos 1×; 2 peças novas aprovadas.

---

## Mês 3 — Fluência e repertório

**Objetivos macro:** escalas 2 oitavas mãos juntas; cadências com V7 em três tons; acompanhamento em
acorde quebrado; semicolcheias; Minueto em Sol mãos juntas.

### Semana 9
| Área | Conteúdo | Treino | Critério |
|---|---|---|---|
| Acordes | Cadência I–IV–V7–I em Dó, Sol, Fá | `treino ACO-04` | ♩=72, assincronia ≤ 30 ms |
| Arpejos | Fá maior e Lá menor 1 oitava | `treino ARP-02` | ♩=60, 0 erros |
| Ritmo | Semicolcheias | `treino RIT-07` | ≥ 80% das rodadas a ♩=60 |
| Repertório | Minueto em Sol (Petzold), c. 1–8 MD (`REP-05`) | `tocar minueto-sol-petzold-md` | ♩=80, 100% notas, ≤ 45 ms |

### Semana 10
| Área | Conteúdo | Treino | Critério |
|---|---|---|---|
| Escalas | Dó e Sol 2 oitavas mãos juntas | `treino ESC-08` | ♩=72, assincronia ≤ 30 ms |
| Acordes | Acompanhamento quebrado na ME (I–IV–V7–I) | `treino ACO-05` | ♩=72, CV ≤ 20% |
| Repertório | Minueto c. 1–8 mãos juntas (ME conferida com a partitura); peça livre (`REP-06`) | `tocar …` | 0 hesitações |

### Semana 11
| Área | Conteúdo | Treino | Critério |
|---|---|---|---|
| Escalas | Ré, Fá e Lá m harmônica mãos juntas | `treino ESC-09` | ♩=66, 0 erros |
| Arpejos | Dó e Sol 2 oitavas | `treino ARP-03` | ♩=60, passagem do polegar sem atraso |
| Ritmo | Colcheia pontuada + semicolcheia; tercinas (introdução) | `treino RIT-08` | ≥ 80% das rodadas |
| Repertório | Minueto c. 9–16 | `tocar …` | idem |

### Semana 12 — Avaliação trimestral
| Área | Conteúdo | Treino | Critério |
|---|---|---|---|
| Meta | Dó maior 2 oitavas mãos juntas ♩=80 | `treino ESC-META` | ver *Metas do trimestre* |
| Revisão | Todos os itens vencidos | `progresso.py hoje` | — |
| **Recital final** | Minueto c. 1–16 MJ + Ode + 1 do Livro 2 + escalas | `capturar --nome recital-final` | sem parar, ≥ 97% |
| Plano | Relatório do trimestre e plano dos próximos 3 meses | — | — |

### Semana 13 — Folga / reposição
Para recuperar atrasos (férias, viagens) ou consolidar o que ficou em "em estudo".

---

## Referências de estilo dos exercícios

- **Leitura de notas** (no estilo dos exercícios de identificação do musictheory.net): `./piano notas`
  - `--modo pauta`: nota na pauta → tocar a tecla (Note Identification, respondendo no piano)
  - `--modo nome`: nome da nota → tocar em qualquer oitava (Keyboard Reverse Identification)
  - `--modo tecla`: tecla marcada no desenho do teclado → tocar
  - `--modo sequencia`: 2–4 notas por vez (leitura de intervalos / primeira vista)
  - opções: clave (Sol/Fá/dupla), faixa de notas, linhas suplementares, acidentes, número de questões.
    Erros voltam 2–3 questões depois, e é preciso tocar a nota certa antes de seguir.
- **Leitura à primeira vista com ritmo** (junta os dois anteriores): `./piano web` (página com a partitura
  desenhada, recomendado) ou `./piano leitura` (no terminal)
  - uma partitura curta e sempre nova aparece na tela: pauta com o tempo na horizontal, contagem e grade rítmica;
    o metrônomo conta um compasso e você toca. Vale a **nota certa no momento certo**: o resultado marca
    cada nota embaixo da partitura (✓ + ~ x no tempo, ✗ nota errada, F faltou).
  - opções: `--faixa` ou `--de/--ate`, `--nivel` (o mesmo nível rítmico de `ritmo`), `--saltos`, `--compassos`,
    `--partitura '…'` (uma partitura fixa na DSL); `[r]` repete a mesma partitura.
- **Ritmo** (no estilo dos treinadores "toque o ritmo" e "chamada e resposta" do 4four.io): `./piano ritmo`
  - `--modo ler`: o padrão aparece numa grade com a contagem; você toca qualquer tecla junto com o clique
  - `--modo eco`: o padrão toca (escondido) e você repete no compasso seguinte
  - níveis 1–8 introduzem as figuras aos poucos (ver `exercicios.py`, `NIVEIS_RITMO`)

## Repertório sugerido (além do Livro 1 e 2 da Leila Fletcher)
- *Ode à Alegria* (Beethoven, arranjo simples) — já em `exercicios/pecas/`.
- *When the Saints Go Marching In* (tradicional) — anacruse, notas longas.
- *Minueto em Sol*, BWV Anh. 114 (Petzold, do Caderno de Anna Magdalena Bach) — meta do trimestre.
- Alternativas para leitura à primeira vista: Bartók, *Mikrokosmos* vol. 1 (nº 1–20) e Czerny op. 599 (primeiros números).
- Cantigas populares em posição de 5 dedos (*Ciranda, cirandinha*, *Marcha soldado*) para tocar de ouvido.
