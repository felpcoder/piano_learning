# O que o professor vai pedir × o que o app já faz — revisão de 2026-12-13

Critério: só entra o que um professor **normalmente pede** e que **vai aparecer nas próximas aulas** (ementa,
semanas 1–4: o aluno está começando). Base: `ementa.md`, `processo-aula.md`, `habilidades.json`, `scripts/`, `web/`.

## Pedidos das semanas 1–4 que o app já atende
| O professor pede… | Já existe |
|---|---|
| "Que nota é essa?" nas claves de Sol e de Fá, na pauta dupla e pelo nome da tecla | `notas` (pauta/nome/tecla/sequência), página modo notas (LEI-01…03, LEI-NOMES) |
| "Bate esse ritmo", "segura o tempo sem o metrônomo" | `ritmo` níveis 1–4, `--so-contagem` (RIT-00…04) |
| "Lê e toca esses 2 compassos" | página modo leitura, trechos de `../musicas/` (LEI-PV1) |
| Pentacorde, escala de Dó/Sol, legato × staccato, movimento contrário | `escala`, `treino` (TEC-01, ESC-01…03, IND-01/02) |
| Tríades de Dó em bloco | `acordes --tipo triades` (ACO-01) |
| "Mão direita só", "c. 5–8", "mais devagar", "de novo" | `tocar --so-mao --compassos --bpm` (pergunta "de novo?" a cada passada) |
| "Escuta antes de tocar" | botão Ouvir na página |
| "O que você fez agora?" | `aula recente`, `ultimo --json` |

## O que falta agora (semanas 1–4)

### 1. Técnica e peça **na página** (usado todo dia desde a semana 1)
- **Pedido:** TEC-01, ESC-01, ACO-01 e a Ode à Alegria (semanas 1–3) são diários, e o professor pede "olha a
  pauta e o dedilhado e toca".
- **Hoje:** só rodam no terminal, com a pauta em texto, que o aluno rejeitou. Por isso os planos (que são a
  forma de conduzir os blocos) não conseguem ter um bloco de técnica nem de repertório.
- **Fazer:** um modo `tecnica` (escala/arpejo/pentacorde/acordes) e um modo `peca` (`exercicios/pecas`, com
  compassos e uma mão só), com partitura, dedilhado e o mesmo relatório do terminal. Aceitos nos planos,
  com a regra de andamento da ementa (3 limpas → +4 BPM; 2 falhas → −4 BPM) numa etapa.

### 2. Teoria respondida no piano (semanas 1–2)
- **Pedido:** a semana 1 tem "tom/semitom (T T S T T T S)" e a semana 2 tem "tríade maior/menor (4+3 / 3+4)".
  O professor pergunta "monta a escala de Ré pela fórmula", "faz um semitom acima de Mi", "tríade menor de Lá".
- **Hoje:** ACO-01 só cobre as tríades **fixas** da escala de Dó; nada pergunta tom/semitom nem constrói a
  partir de outra nota. Dá para decorar sem entender.
- **Fazer:** um modo `teoria` na página: pergunta aleatória → o aluno responde tocando (tom/semitom,
  intervalo, tríade M/m em qualquer nota, escala maior pela fórmula). Mede acerto e tempo, como em `notas`.

### 3. Peças do livro (semana 1 em diante: REP-01; semana 5: REP-03)
- **Pedido:** "toca a peça do livro que você está estudando".
- **Hoje:** as peças da Leila Fletcher não estão no app (protegidas: o aluno precisa ditar as notas). Só dá
  para usar `capturar`, cuja análise é fraca: duração, extensão, velocity média. Não aponta paradas,
  recomeços, pulso que acelera nem volume irregular.
- **Fazer:**
  a) uma **análise sem gabarito** em `capturar`: hesitações e recomeços, estabilidade do pulso
     (acelerou/atrasou, onde), CV de volume, MD × ME pelo registro;
  b) **criar a peça tocando**: o aluno toca devagar com o clique, o app gera o JSON da peça, o aluno confere
     com `./piano ver` contra o livro e corrige. Daí em diante a peça é avaliada como qualquer outra. As notas
     vêm do aluno, não inventadas.

### 4. Recital e "escuta você mesmo" (semana 4: Recital 1)
- **Pedido:** a ementa manda "comparar com o diagnóstico". O professor também pede "grava e escuta como ficou".
- **Hoje:** os `.mid` são salvos, mas não há como ouvir a execução pela página nem comparar duas tentativas.
- **Fazer:** **Ouvir a minha gravação** nas Sessões salvas (com o cursor e as marcas) e **antes × depois**
  do mesmo trecho/peça (♩, desvio, erros, hesitações, lado a lado).

## Logo depois (não agora)
| Quando | Pedido | Observação |
|---|---|---|
| Semana 3 (Ode MJ) | "Toca a MD que eu faço a ME" | O PC toca a outra mão no ♩ do exercício. Útil, mas a ementa chega em MJ por mãos separadas → juntas, e isso já existe |
| Semanas 6–7 | Dinâmica e equilíbrio | Já medidos (IND-03/04). Falta só marcar p/f na partitura da página, o que vem junto com o item 1 |
| Semana 8 | Ditado/eco | O eco rítmico existe. O **eco melódico** (ouvido) entra aqui |
| Quando a peça pedir | **Pedal** | O aluno tem pedal e o avaliador já lê o CC64. Não está na ementa de 3 meses: entra quando uma peça do livro ou do nível médio pedir (15 dos 65 MIDIs da pasta têm pedal) |
| Depois do trimestre | Transposição, memorização, cifra, exercícios de dedos, improviso | Pedidos reais de professor, mas fora do que a ementa cobra agora |

## Não é feature
- **Loop A–B**: `tocar --compassos` + "de novo?" já cobre "repete esse trecho"; com o item 1 vira etapa de plano.
- **Subir o ♩ automaticamente** fora da página: isso é o professor aplicando a regra; entra no item 1.
- **Postura e dedilhado real**: o MIDI não vê. Vale perguntar ao aluno no fechamento, e não fingir que mede.

## Ordem sugerida
**1 → 2 → 3 → 4**: o 1 é usado em toda aula a partir de amanhã; o 2 cai na semana 1–2; o 3 já cai na semana 1
(REP-01), mas a parte b) é maior; o 4 precisa estar pronto até a semana 4.
Cada item com testes em `scripts/testes.py` e conferido com `--simular`, numa branch do git local do `tutor/`.
