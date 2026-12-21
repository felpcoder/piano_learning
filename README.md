# Tutor de piano

## Começar uma aula
1. Ligue o piano (cabo USB no Windows).
2. Abra o Claude Code nesta pasta (`tutor/`) e diga: **"estou pronto pra aula"**.
3. O professor revisa seu histórico, faz os testes a frio, conduz a aula (tudo acontece dentro dela, sem dever de casa) e registra tudo.

Os exercícios de leitura (notas, ritmo, primeira vista) rodam numa **página no navegador**: `./piano web`.
A página abre sozinha, desenha a partitura e mostra a avaliação. Ela só existe nesta máquina
(endereço `127.0.0.1`), nada vai para a internet. Nas sessões que o professor abre, ele recebe o resultado
sozinho quando você termina (a página avisa "O professor já recebeu o resultado"); fora delas, diga "pronto".

## Página de leitura (`./piano web`)
- **Leitura: notas + ritmo.** Uma partitura nova a cada rodada. O metrônomo conta 1 compasso (na tela,
  "1 e 2 e 3 e 4 e" quando há colcheias; senão, só os números) e você toca com o clique. Enquanto
  você toca, a partitura fica parada e sem cor (desde 2026-12-19; antes havia um cursor): o tempo vem só do som. Vale
  também para ritmo, técnica e peça. Se a partitura não couber na tela, ela aparece menor; e a
  página rola sozinha para centralizar o exercício a cada partitura nova. No fim, cada nota fica colorida: verde no tempo, amarela/laranja fora do tempo, vermelha errada,
  cinza faltou. Embaixo de cada nota aparece quantos ms ela ficou longe do clique; notas a mais aparecem com ✕.
  A barra sob a nota mostra quanto ela devia durar (cinza) e quanto você segurou (azul), com o percentual; vermelha, com número, se soltou
  cedo ou segurou demais.
- **Só notas.** Sem tempo: a nota azul é a da vez; acertou, avança; errou, fica até acertar (conta como erro).
- **Só ritmo.** Qualquer tecla, só o ritmo conta.
- **Técnica.** Escala, arpejo, pentacorde, cadência, inversões e tríades, com a partitura, os dedos (MD em cima,
  ME embaixo), staccato e dinâmica. O resultado mostra também mãos juntas (qual mão atrasa), legato, volume,
  passagem do polegar e cada critério (✓/✗). É o mesmo exercício de `./piano escala|acordes`.
- **Teoria no piano.** "Toque um semitom acima de Mi", "a tríade de Ré menor", "a escala de Ré maior pela
  fórmula": você responde tocando. Errou, a página diz o que era e por quê, e a pergunta fica até acertar.
  No terminal: `./piano teoria --tipos passo,triade`.
- **Peça.** Um trecho (`5-8`) de uma peça de `exercicios/pecas/`, com uma mão ou as duas.
- Nos planos do professor, uma etapa pode **subir o ♩ sozinha**: 3 rodadas limpas → +4; 2 falhas → −4;
  só vale aprovado no ♩ alvo.
- Teclas: **N** nova partitura · **Espaço** tocar (e repetir a mesma) · **Esc** parar.
- **Tecla do piano = Espaço/Enter**: a tecla mais grave do piano (**Lá0**) faz o papel do Espaço na página e do
  Enter nos comandos de terminal, para não tirar a mão do teclado. Ela não conta como nota (nem no exercício,
  nem na gravação da aula). Outra tecla: `"tecla_comando": <nº MIDI>` em `config.json` (`null` desliga).
- **Sessões salvas**: toda rodada e toda sessão ficam em `gravacoes/`; na aba "Sessões salvas" você reabre
  qualquer rodada e vê a partitura com o resultado. "Encerrar sessão e salvar" fecha o resumo da sessão
  (trocar de exercício ou desligar a página também salva).
- **Aulas** (aba): cada aula feita, mais nova primeiro. Clique numa e veja o que rolou: números da aula, a
  **linha do tempo** (sessões coloridas por veredito, cada exercício ✓/✗ — clique abre a partitura com o resultado —,
  notas por minuto e mensagens), o **registro do professor** (`historico/AAAA-MM-DD.md`), os **blocos** com as
  rodadas, a conversa e o resumo automático. Só leitura. Link direto: `#aula=gravacoes/AAAA-MM-DD/aula-HHMM.json`.
- Desligar: botão **Encerrar** na página (ou Ctrl+C no terminal).
- **Gravação da aula**: com a aula ligada, o topo da página mostra "● Gravando a aula". Tudo o que você toca
  fica gravado do começo ao fim (inclusive entre os exercícios). Os exercícios de terminal (`escala`, `tocar`,
  `treino`…) funcionam com a página aberta: o piano passa por ela (o topo mostra "⌨ Terminal usando o piano").
- **Sessão do professor** (topo da página): o professor deixa roteiros prontos em `planos/` (aparecem na lista
  sozinhos, sem F5). Na aula ele mesmo abre a sessão na sua tela (`./piano professor abrir`): é só apertar
  **Espaço**. Fora da aula, você escolhe, clica em **Começar sessão** e a página conduz: etapa por etapa, rodada por rodada (cada rodada é uma partitura nova;
  **Espaço** gera a próxima e **Espaço** de novo toca), com o comentário do professor em cada etapa. No fim:
  **sessão APROVADA ou REPROVADA** pelos critérios do professor, com o motivo. "Abandonar" salva como interrompida.
- **Aula**: cada sessão fica ligada a uma aula (data). Com a aula gravando, tudo o que termina vai para ela
  sozinho; sem gravação, vale o seletor "Aula" no topo; nas "Sessões salvas" dá para trocar a aula de qualquer sessão.
- **Antes da partitura** aparece o que é o exercício e "Como fazer": leia antes, experimente devagar sem valer
  (o que você toca antes do Espaço não conta) e só então Espaço.
- **Nota certa mostra o nome embaixo** (no resultado e no "Só notas", assim que você acerta); o que você tocou
  errado continua em cima, em vermelho.

## Comandos (`./piano <comando> -h` para todas as opções)
| Comando | O que faz |
|---|---|
| `./piano web` | Abre a página de leitura no navegador (partitura de verdade, resultado colorido, sessões salvas); `--aula` já começa gravando a aula. Com uma página já aberta, não abre outra: usa a existente |
| `./piano aula iniciar\|encerrar\|status\|recente [--s 30] [--desde 14:32]` | Gravação da aula inteira (precisa da página aberta; `encerrar` só a partir de 45 min, antes só com `--forcar --motivo`); `recente` mostra o que você tocou agora há pouco |
| `./piano planos [--validar]` | Lista as sessões do professor (`planos/`) e como foi cada uma |
| `./piano professor abrir <id>` | O professor abre um plano direto na sua tela (sem F5): você só aperta Espaço. `--exercicio '<etapa JSON>'` abre um exercício avulso; `--substituir` troca o plano em andamento |
| `./piano professor aguardar [--ate fim_sessao\|fim_rodada] [--timeout 900] [--json]` | Espera você terminar a sessão (ou a rodada) e mostra o resultado, sem você precisar avisar |
| `./piano professor status` | O que a página está fazendo agora: plano, etapa, rodadas, ♩, aula gravando |
| `./piano teoria --tipos passo,triade` | Teoria respondida no piano (tom/semitom, intervalos, tríades M/m, escala pela fórmula) |
| `./piano sessao <arquivo> --aula AAAA-MM-DD --comentario "..."` | Liga uma sessão gravada a uma aula e/ou anota comentário do professor |
| `./piano portas [--teste 10]` | Lista as portas MIDI; com `--teste`, mostra as notas que você toca |
| `./piano calibrar [--click som\|piano]` | Mede o atraso do clique para medir seu timing com justiça (faça 1×) |
| `./piano notas --faixa sol-basica` | Leitura: nota na pauta → toque a tecla. Modos: `--modo pauta\|nome\|tecla\|sequencia`; `--faixa` sol-basica, fa-basica, dupla-basica, sol-ampla, fa-ampla, central, dupla-ampla; `--acidentes` |
| `./piano leitura --faixa sol-basica --nivel 2` | Leitura à primeira vista: uma partitura curta (notas + ritmo) aparece, o metrônomo conta e você toca; avalia nota certa **e** tempo certo, marcando cada nota na partitura |
| `./piano ritmo --nivel 2` | Leitura rítmica com metrônomo (toque qualquer tecla). `--modo eco`: ouça e repita |
| `./piano escala --tom G --maos MD --bpm 60` | Escala/arpejo/pentacorde (`--tipo`), `--maos MD\|ME\|MJ`, `--oitavas 2`, `--figura e` (colcheia) |
| `./piano acordes --tipo cadencia --maos MJ` | Cadências (`--progressao "I IV V7 I"`), `--tipo inversoes\|triades`, `--estilo quebrado` |
| `./piano tocar ode-alegria-mj [--compassos 1-4] [--so-mao MD] [--bpm 60]` | Toca uma peça de `exercicios/` e avalia |
| `./piano treino ESC-01` | Treino oficial de uma habilidade do catálogo, com os critérios dela |
| `./piano capturar [--bpm 80] --nome recital1` | Gravação livre (.json + .mid); o relatório mostra hesitações, recomeços, andamento ao longo, volume e mãos (estimadas) |
| `./piano perfil-erros` · `./piano historico --exercicio "Escala de Sol"` · `./piano aulas` | Memória do desempenho (o que se repete, tentativas e tendência, últimas aulas) |
| `./piano buscar "pergunta" [--tipo …] [--nivel …]` · `./piano indexar` | Busca local no material (offline), com a fonte `arquivo:seção` |
| `./piano memoria` · `./piano reconstruir` · `./piano resumo-aula` | Atualizar/refazer o banco derivado; resumo da aula (o `aula encerrar` já gera) |
| `./piano comparar <A.json> <B.json>` | Antes × depois: o que melhorou, piorou, ficou igual (também na página: Sessões salvas → ⇄ Comparar com…) |
| `./piano transcrever <captura> --nome minha-peca --compasso 3/4` | Cria a peça a partir do que você tocou com clique (para conferir com o livro em `./piano ver`) |
| `./piano ver ESC-01` / `./piano ver ode-alegria-mj` | Mostra a habilidade, ou a peça na pauta com dedilhado, sem tocar |
| `./piano ultimo` / `./piano resumo --desde 2026-12-01` | Último resultado / tabela de tudo que você praticou |
| `./piano progresso hoje` | O que revisar hoje (repetição espaçada) |

**Metrônomo** (`--click`): `som` (PC), `piano` (o clique sai no próprio piano — bom com fone), `visual`, ou
`nenhum` (use o do celular: o avaliador deduz seu pulso, mas não mede contra o clique). O padrão fica em `config.json`.

Tudo o que você toca fica em `gravacoes/AAAA-MM-DD/` (avaliação em `.json` e a performance em `.mid`); a aula
inteira em `aula-HHMM.json` + `.mid`.
Nada sai deste computador.

## Arquivos
`CLAUDE.md` (instruções do professor) · `catalogo-habilidades.md` (habilidades por área e nível) · `ementa.md` (só depois da investigação) · `progresso.md` (estado de cada habilidade) ·
`historico/` (uma página por aula) · `exercicios/` (peças e catálogo de habilidades) · `scripts/` (código) ·
`config.json` (Python do Windows, portas, latência).

## Técnico
- O WSL não vê o MIDI USB; `./piano` chama o Python do **Anaconda no Windows**
  (`C:\Users\felp\AppData\Local\anaconda3\python.exe`, com mido 1.3.3 + python-rtmidi 1.5.8).
  O Python 3.14 (`C:\Python314`) não tem pacote pronto do python-rtmidi.
- Antes de commitar: `./verificar.sh` (testes Python em paralelo, desenho da partitura, planos válidos; ~1,5
  min). Para iterar num assunto: `python3 scripts/testes.py -k ouvir -k conduta` (só os testes com esses trechos
  no nome; `-x` para na 1ª falha, `--tempos` mostra os mais lentos, `--lista` lista os nomes, `-v` mostra os
  relatórios, `-j 6` em 6 processos). Desenho da partitura sem navegador: `node web/testes.js`. O verificar
  também confere que todo `./piano <comando> --opção` citado nas instruções (`CLAUDE.md`, processo, conduta,
  README, catálogo, modelo do histórico, prompts vigentes) existe.
- Arquivo que guarda estado (gravação, sessão, progresso, config, plano, catálogo, resumo) se grava por
  `scripts/arquivos.py` (`gravar_json`/`gravar_texto`: temporário + `os.replace`, nunca fica pela metade se o
  processo cair). O teste `t_escritas_persistentes_sao_atomicas` recusa `write_text`/`json.dump` direto.
- Gravação da aula e ponte do piano: `scripts/aula.py`. A página (único processo com o piano aberto) repassa
  cada nota, com o instante exato (`perf_counter`, o mesmo relógio para todos os processos no Windows), aos
  comandos de terminal por `127.0.0.1` (long-poll em `/api/terminal/eventos`); `.servidor.json` diz em que
  porta ela está. Teste sem piano: `./piano web --simular`.


## Músicas como fonte de exercícios
- Os exercícios saem da sua pasta `../musicas/` (`0_iniciante`, `1_facil`, `2_medio`, `3_dificil`, `4_especialista`). O tutor só lê.
- `./piano catalogo` relê a pasta e monta `catalogo/catalogo.json`; `--nivel iniciante` (ou facil, medio…) filtra; `--mostrar <id>` mostra os trechos.
- O professor monta os planos com trechos (`"fonte": {"musica": ..., "voz": ..., "compassos": "1-4"}`), em escadinha.
- Na página, **🔊 Ouvir (O)** toca o exercício antes de você tentar.
