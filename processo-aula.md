# Processo da aula — v1

> Como uma aula funciona do começo ao fim. O `CLAUDE.md` aponta para cá; onde divergirem, **vale este arquivo**.
> Fora do escopo daqui: o acompanhamento visual do progresso (vai ser um processo próprio, depois).

## Ideia central

1. **Primeiro a investigação, depois a ementa.** O **catálogo de habilidades** (`catalogo-habilidades.md`) diz
   *o que* pode ser cobrado, por área e nível, sem calendário. A **ementa** (`ementa.md` + `ementa.json`) diz
   *quando* cada assunto entra e quais são as metas do trimestre. Ela só é escrita **depois da Aula 1
   (investigação)**, a partir da fronteira medida, e só vale quando o aluno aprova. Daí em diante a ementa é a
   programação.
2. **Aula todo dia, ~1 h. Tudo acontece dentro da aula** — não existe dever de casa separado. Se algo precisa
   de mais tempo, ele ocupa as próximas aulas.
3. **Objetivos em dois níveis**:
   - **micro** = uma habilidade do catálogo que está na ementa (`LEI-01`, `ESC-01`…) num degrau da escada de saturação;
   - **macro** = o núcleo de uma semana / o critério de saída do mês na ementa.
4. **Avançar rápido não pula assunto: aprofunda o assunto.** Se passa fácil, o exercício do mesmo assunto fica
   mais difícil até achar o limite.
5. **Avança quando o exercício deixa de ser significativo**: o aluno já faz o exercício mais difícil daquele
   nível e o que sobra é só variação do mesmo. Antes disso, não.
6. **Faz até conseguir.** Não há limite de tempo para um assunto; há um **aproveitamento mínimo** para passar de
   etapa (micro e macro). O que muda enquanto não passa é o caminho (isolar, baixar o ♩, variar o material), não a régua.
7. **O exercício pedido é a régua.** Tocou outra coisa, não vale — nem "quase".
8. **Tudo é gravado**: a aula inteira e, separados, cada exercício.

---

## Gatilho

O aluno abre o Claude Code em `tutor/` e diz **"estou pronto pra aula"** (ou "aula de piano", "vamos ter aula").

- Nenhuma aula registrada → **Aula 1: Investigação**.
- Senão → **Aula regular**.
- Aula interrompida no meio fica registrada como **interrompida** (com o que foi feito). A próxima é **uma aula
  nova**, que começa pela preparação normal — não "retoma".

---

## Gravação da aula

- Ao começar a aula, o professor liga a **gravação da aula inteira**: todo o MIDI que o aluno toca do início ao
  fim (inclusive entre exercícios), em `gravacoes/AAAA-MM-DD/aula-HHMM.mid` + `.json`.
- Os exercícios continuam gravados **separados**, como hoje (`gravacoes/AAAA-MM-DD/*.json` + `.mid`).
- Com isso, quando o aluno perguntar "o que eu fiz agora?", o professor lê o trecho recente da gravação da aula.

**Como funciona.** No Windows a entrada do piano só abre em um processo de cada vez, então a gravação vive
**dentro da página** (`./piano web`), que é quem segura o piano durante a aula inteira:
1. Preparação: abrir a página **com o piano já ligado** (`./piano web --aula`, em segundo plano, já começa
   gravando; ou `./piano web` e depois `./piano aula iniciar`). Conferir com `./piano aula status`.
   **Com testes a frio** (o normal): escreva antes o plano a frio e abra **já com ele** —
   `./piano web --aula --plano <id-a-frio> [--comentario "…"]`: a gravação e o plano ficam prontos na mesma
   operação, a 1ª coisa que o aluno vê é a 1ª partitura com o selo 🧊 (enquanto carrega: "Teste a frio em seguida:
   não toque"). Sem isso, entre o `web --aula` e o `professor abrir` a página fica "vazia" gravando e qualquer
   nota conta como `aquecido_antes` (aula 4: 10 notas nesse intervalo invalidaram os dois testes a frio).
2. Durante a aula, **tudo** passa pela página: as rodadas dela e também os comandos de terminal
   (`escala acordes tocar treino capturar notas ritmo leitura calibrar portas --teste`), que recebem as notas
   da página em vez de abrir o piano (avisam "piano pela página aberta"). O relatório e a gravação separada de
   cada exercício são os mesmos de antes; o clique (`--click som|piano|visual|nenhum`) continua igual.
   Enquanto um comando de terminal usa o piano, a página não começa rodada (e vice-versa).
3. "O que eu fiz agora?" → `./piano aula recente` (últimos 30 s), `--s 90`, ou `--desde 14:32 [--ate 14:35]`:
   cada ataque com horário, Δ ms do anterior, notas, velocity e duração; acordes juntos (com o espalhamento);
   pedal; e as marcas de início/fim de exercício com o arquivo do exercício e se foi aprovado. `--json` dá tudo.
4. Blocos com plano: o professor escreve o plano e roda `./piano professor abrir <id>` — a sessão aparece na
   tela do aluno (sem F5), pronta; o aluno só aperta Espaço. O professor espera o fim com
   `./piano professor aguardar` (em segundo plano), que devolve o veredito e o relatório: o aluno não precisa
   dizer "pronto". `./piano professor status` mostra onde a página está.
   Terminado o plano, com a aula gravando, Lá0/Espaço não começa nada ("Aguarde o próximo exercício do professor");
   só o botão Tocar repete o exercício. Uma rodada fora de plano sem nenhuma nota não impede o `professor abrir`.
5. **A conversa da aula acontece na página** (pedido do aluno, 2026-12-14): depois do "estou pronto pra aula"
   no chat, tudo o que o professor diria ao aluno — abertura, instruções, teoria, lembretes, feedback de bloco,
   detalhe, fechamento — vai pelo `./piano professor dizer` (painel "Professor" à direita). O aluno responde
   **pelo piano** (Lá0 = ✅ Pronto quando há pergunta pendente, senão Espaço · Si♭0 = ❓ Não entendi · Si0 = 🔁
   Repete/explica · Dó1 = ⏸ Pausa), pelos botões ou digitando. Mantenha sempre um `./piano professor aguardar`
   rodando em segundo plano: ele acorda com qualquer mensagem do aluno (e com fim de rodada/sessão). O chat fica
   para começar a aula e para emergências (página caída etc.). Log: `gravacoes/AAAA-MM-DD/conversa-HHMM.jsonl`.
6. Fechamento: `./piano aula encerrar` (estado **encerrada**), antes de fechar a página.
   **Trava de 45 min** (pedido do aluno, 2026-12-20): `aula encerrar` antes de 45 min de aula é recusado
   ("faltam X min"; `./piano aula status` mostra quanto falta) — continue a aula até lá. Só se o **aluno pedir**
   para parar antes: `./piano aula encerrar --forcar --motivo "o que ele disse"` (o motivo fica gravado na
   aula). Nunca feche a página para contornar a trava. `"aula_min_min"` no `config.json` muda o mínimo.
7. **Uma página só**: `./piano web` com outra página viva não abre a segunda nem toca no piano; com `--aula`
   liga a gravação na página existente. **Sessões ligadas sozinhas**: enquanto a aula grava, tudo o que termina
   (planos, avulsos, sessões livres, rodadas, exercícios de terminal pela página) grava `"aula"` = id da aula gravando (`"aula N - AAAAMMDD"`: N = nº da aula, dado ao ligar a gravação; aula
   vazia ou `"descartada": true` não ganha número);
   plano com outra data escrita mantém a dele (o `professor abrir` avisa). `aula status` / `professor status`
   mostram a linha do piano: "piano: ok · última nota HH:MM"; "sem sinal desde HH:MM (porta aberta, nenhuma nota
   recebida)"; ou "a porta … sumiu" (cabo ou piano desligado).
8. Se a página fechar com a aula gravando (Encerrar, Ctrl+C) a aula vira **interrompida**; se o processo cair,
   o que estava gravado é recuperado e marcado **interrompida** na próxima vez que a página abrir. Em ambos os
   casos a próxima é **uma aula nova** (arquivo novo). Interrompida **sem nenhuma nota** fica marcada `"vazia": true`
   e não conta como aula (nem em `./piano aulas`, memória ou "nenhuma aula registrada → investigação").

Arquivos em `gravacoes/AAAA-MM-DD/`: `aula-HHMM.json` (eventos com tempo desde o início da aula, marcas,
resumo; reescrito a cada ~15 s), `aula-HHMM.jsonl` (salvo a cada ~1 s enquanto grava; some ao fechar) e
`aula-HHMM.mid` (tudo o que foi tocado, a partir do início da aula). `./piano resumo` mostra a aula numa linha.

---

## Aula 1 — Investigação

Objetivo: achar **onde está a fronteira** do aluno em cada área. Não é aula de conteúdo.
Duração esperada **30–40 min** (aluno iniciante, com o Livro 1 feito há ~1 ano: esperar ferrugem; começar baixo).

| # | Etapa | O que acontece | Saída |
|---|---|---|---|
| 1 | Conversa (3 min) | Como as aulas funcionam; o que acha mais difícil hoje (**não perguntar o clique**: é sempre o do PC, `som`) | Preferências registradas |
| 2 | Equipamento (3 min) | `portas --teste`, `calibrar` (clique do PC) | Latência calibrada |
| 3 | Sondagem adaptativa (~20–25 min) | Em cada área, começa no **nível 1 do catálogo**. **Passou → sobe um nível. Falhou → confirma uma vez.** Para na 2ª falha do mesmo nível. Rodadas curtas | **Fronteira** por área |
| 4 | Mapa (3 min) | O que já sabe (dominado provisório), onde está a fronteira de cada área, o que mais pesou | Mapa registrado no histórico |
| 5 | Ementa (depois da aula) | O professor escreve a ementa **a partir do mapa** (ver abaixo) e apresenta ao aluno | `ementa.md` + `ementa.json`, aprovados pelo aluno |

Sondagem de leitura à primeira vista: etapas com `"conduta": "primeira_vista"` (`conduta-exercicios.md`).

**Áreas sondadas:** clave de Sol · clave de Fá · notas juntas (duplas/triplas, LEI-08) · ritmo (níveis 1→8) · pulso interno · pentacorde/escala de Dó
(mãos separadas → juntas, ♩ subindo) · leitura à primeira vista com trecho da pasta `../musicas/`.

O que a investigação mostrar como já sabido fica **"dominado provisório"**: vira dominado só depois de passar
**a frio** numa aula seguinte. Falhou a frio → volta para "em estudo", sem drama.

### Escrever a ementa (depois da investigação)

- **Ponto de partida de cada área = a fronteira medida**, não o nível 1. Abaixo da fronteira: só confirmação a
  frio (D5) nas primeiras aulas, não semanas de conteúdo.
- **Ritmo das semanas**: 12 semanas + 1 de folga. Distribua os níveis do catálogo a partir da fronteira,
  respeitando a ordem de níveis dentro de cada área e o que uma área precisa da outra (ex.: escala mãos juntas
  depois de mãos separadas; leitura à primeira vista com colcheias depois do ritmo nível 4).
- **Metas do trimestre**: escolhidas pelo que a investigação mostrou (nem fáceis demais, nem impossíveis). Cada
  meta aponta para IDs do catálogo e tem critério numérico.
- **Repertório**: peças do nível que ele mostrou (pasta `../musicas/` e livros), não do nível presumido.
- Formato: `ementa.md` (texto: metas, semana a semana, critérios de saída de cada mês; o rascunho antigo em
  `referencia/ementa-rascunho-pre-investigacao.md` serve de modelo de formato) e `ementa.json`
  (`{"inicio", "aprovada_em": null, "base": "historico/<data da investigação>.md", "semanas": {"<ID>": N}}`).
  Confira com `./piano progresso ementa`.
- **Só vale quando o aluno aprova**: apresente a ementa (resumo por área: de onde parte, aonde chega, metas) e,
  com o "ok" dele, rode `./piano progresso ementa --aprovar`. Até lá, a Aula 2 é revisão a frio do que ficou
  "dominado provisório" e continuação da sondagem onde ficou incompleta.
- Habilidade que falta no catálogo (ex.: algo que a investigação mostrou): acrescente com
  `./piano progresso adicionar` antes de usá-la na ementa.

---

## Aula regular (~60 min)

Divisão típica — o professor ajusta pelo próprio juízo e pela meta da semana:

| Bloco | Min | Conteúdo |
|---|---|---|
| 0. Preparação | — | silenciosa, antes de falar |
| 1. Abertura | 2 | agenda do dia |
| 2. Aquecimento | 5 | algo já dominado, lento |
| 3. Revisão de dificuldades | até 18 (≤ 30%) | testes a frio, dificuldades abertas, revisões espaçadas |
| 4. Assunto do dia (escada) | 20–25 | objetivos micro da semana |
| 5. Leitura + ritmo com músicas | 8–10 | planos da página, escadinha na pasta `../musicas/` |
| 6. Repertório | 5–8 | peça escolhida pelo professor |
| 7. Fechamento | 3 | feedback por objetivo, registro |

**Prioridade entre as áreas:** juízo do professor, guiado pela meta da semana e pelo que está mais atrasado.

### 0. Preparação (silenciosa)
`progresso hoje` · último `historico/` · **`./piano perfil-erros`** (o que se repete nas últimas aulas: ajuda a
escolher o foco da revisão de dificuldades; "dados insuficientes" não é tendência) · `./piano aulas` (últimos
resumos) · `portas` · `catalogo` · escrever o plano dos testes a frio e ligar a gravação **já com ele**
(`./piano web --aula --plano <id-a-frio>` com o piano ligado; `./piano aula status`).
Monta: objetivos micro/macro do dia, **testes a frio** devidos, **dificuldades abertas**.

### 1. Abertura
Uma linha sobre ontem (o que ficou aberto) e a agenda de hoje com os objetivos micro.

### 3. Revisão de dificuldades (até ~30% da aula)
1. **Testes a frio** (D5) do que passou de D4 na aula anterior e do "dominado provisório": **uma** tentativa, sem aquecer.
   Etapa com `"conduta": "a_frio"` e `"degrau": "D5"` (regras em **`conduta-exercicios.md`**): a página bloqueia o
   Ouvir e o "de novo" e grava se ele tocou antes (ou aqueceu na aula). A frio com a conduta violada **não conta
   como D5** (fica "dados insuficientes para retenção"; repita a frio noutra aula). Vários testes a frio podem ir no
   mesmo plano: um não conta como aquecimento do outro, mas notas tocadas entre eles contam.
2. **Dificuldades abertas**: isola o ponto exato (2 compassos, 3 notas, uma figura), corrige devagar, devolve ao contexto.
3. **Revisões espaçadas** vencidas (1, 2, 4, 7, 14, 30 dias).

**Regressão** (algo dominado falhou a frio, ou a revisão piorou): volta para "em estudo" e **a aula inteira vira
revisão** do básico — nada novo naquele dia. Um **parcial** num degrau novo (D2 com o D1 já aprovado) não é
regressão: o que ele já passou continua valendo e o degrau volta na aula seguinte.

### 4. Assunto do dia — escada de saturação
Cada objetivo micro sobe por 5 degraus. A velocidade é do aluno; a régua não muda.

| Degrau | Nome | O que muda | Ex.: leitura clave de Sol | Ex.: escala de Dó |
|---|---|---|---|---|
| D1 | Básico | Critério do catálogo no exercício padrão | 25 notas Dó4–Sol5, ≥ 95%, ≤ 2,0 s | MS ♩=60 colcheias, 0 erros, ≤ 40 ms |
| D2 | Variação | Mesmo conteúdo, **material novo** | Sequências de 4 notas; trecho de música da pasta | Começar do meio; staccato; outra oitava |
| D3 | Pressão | **Mais rápido / menos apoio** | ≤ 1,3 s/nota | ♩ +20%; clique só na contagem |
| D4 | Integração | **Misturado com outro assunto** — o exercício mais difícil do nível | Notas + ritmo à primeira vista num trecho de música | Mãos juntas, com crescendo |
| D5 | Retenção | **A frio, em outro dia** | Passa D2 de primeira | Passa D3 de primeira |

**Movimento dentro da aula:**
- Passou **de primeira** → sobe um degrau na hora.
- 3 tentativas limpas seguidas → sobe.
- 2 falhas seguidas → desce um passo **dentro** do degrau (−4 a −6 BPM, trecho menor, mão separada) e reconstrói.
- Travou no mesmo degrau → vira **dificuldade aberta** e volta no bloco 3 das próximas aulas — **até passar**.
  Cada nova tentativa usa material novo (não decorar o exercício).

**Aproveitamento mínimo para passar de etapa:**
- **Micro** (degrau): o critério do degrau cumprido no exercício pedido (todas as partes, no ♩ alvo). Para
  degraus medidos em rodadas: **≥ 80% das rodadas aprovadas** na sessão e a última aprovada.
- **Micro** (habilidade fechada): D4 aprovado **e** D5 aprovado a frio em outro dia.
- **Macro** (semana): todos os objetivos micro **centrais** da semana fechados; os não-centrais pelo menos em D2
  com o aproveitamento acima. Só então o núcleo da semana seguinte abre.
- **Avançar antes do calendário** é permitido quando o macro passou **e** os exercícios deixaram de ser
  significativos (o aluno faz o D4 com folga e o que resta é só variação).

### 5. Leitura + ritmo com músicas
Planos da página (`./piano web`), trechos da pasta `../musicas/` em escadinha
(notas → ritmo → meia frase → frase → ME → melodia+baixo → MJ). Separa **nota errada** × **fora do tempo**.

### 6. Repertório
O professor escolhe a peça (nesta fase). Um trecho de 2–4 compassos por vez; termina com uma passada inteira.

### 7. Fechamento
1. **Feedback por objetivo** (formato abaixo).
2. Registro no progresso: resultado, **degrau atingido** (`--degrau`; sem ele o D4 e o D5 não contam para
   "dominado"), dificuldades abertas.
3. `historico/AAAA-MM-DD.md` com os objetivos micro/macro, os testes a frio de amanhã e a gravação da aula
   (escreva **antes** de encerrar: o resumo automático cita o que estiver aí como "[dito na aula]").
4. `./piano aula encerrar` (o arquivo `aula-HHMM.json` vai para o histórico; só a partir de **45 min** de aula —
   planeje os blocos para o fechamento cair depois disso). Logo depois, sozinho: memória
   atualizada, resumo em `historico/resumos/AAAA-MM-DD-HHMM.md` (≤ 15 linhas, tags) e índice da busca. Se algo
   disso falhar, a aula já está encerrada; o motivo fica em `logs/pos-aula.log`.

---

## Feedback

- **Por bloco**, alto nível: no fim de cada bloco, 2–4 linhas — passou ou não, o número que importa, a prioridade.
  Nada de comentário a cada tentativa. Antes de falar, `./piano historico --exercicio "<parte do título>"` para
  comparar com as tentativas anteriores ("desvio 62 → 38 ms desde terça"); com menos de 3 tentativas não há
  tendência — diga só o de hoje.
- **Detalhe só quando o aluno pedir** no meio da aula ("o que eu errei agora?", ou ❓ Não entendi logo depois de
  um feedback): o professor lê a gravação do exercício (`./piano ultimo --json`) e/ou o trecho da aula
  (`./piano aula recente`) e responde com a evidência exata.
- **Na página**: feedback de bloco = `./piano professor dizer "<2–4 linhas>" --tipo feedback`, com o detalhe já
  pronto em `--detalhe "..."` (o aluno abre "ver detalhe" se quiser). Explicação de conceito = `--tipo teoria`;
  lembrete curto que deve ficar à vista durante a rodada = `--tipo lembrete` (fixa no cartão do exercício).
- **No fechamento, um feedback por objetivo**:
  - **micro** — `ESC-01 · D3 → passou`: número, o que falta, próximo degrau/alvo;
  - **macro** — `Semana 2 · 3/5 objetivos centrais fechados`: o que falta para fechar a semana e a previsão.

---

## Ritmo da programação

| Situação | O que o professor faz |
|---|---|
| **No ritmo** | Segue a ementa semana a semana. |
| **Adiantado** | Abre a semana seguinte só se o macro passou e os exercícios deixaram de ser significativos. Senão, aprofunda (D2–D4, músicas mais difíceis). |
| **Atrasado 1 semana** | Normal. Consolida; a semana 13 da ementa é a folga. |
| **Atrasado ≥ 2 semanas** | **Volta a revisar o básico** — sem isso o aluno esquece e não adianta avançar. O calendário da ementa é deslocado, não se cortam itens. A decisão fica registrada no histórico. |
| **Dias sem aula** | Na volta, revisão e testes a frio antes de qualquer coisa nova (> 3 dias: aula inteira de revisão). |
