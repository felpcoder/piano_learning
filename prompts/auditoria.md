# Auditoria do tutor de piano — prompt geral

> **Como usar:** diga "rode `prompts/auditoria.md`" (ou cole este arquivo). Serve para qualquer data: não há nada
> aqui preso a uma auditoria passada. Se quiser apontar algo, preencha **"Pistas desta vez"** no fim antes de rodar.
> Se o pedido disser **"só listar"**, não corrija nada: tudo vira relatório.

Faça uma **auditoria completa** do tutor de piano em `/home/user_poc/piano_learning/tutor/`, com duas saídas:

1. **Bugs e desvios** (o que está errado hoje), em 3 níveis. Os 🔴 **Urgentes você corrige sozinho**, sem esperar
   por mim; os 🟠 e 🟢 você só reporta, com a correção proposta.
2. **Perspectivas** (o que falta): features para a aula e ferramentas para quem conduz e mantém o tutor.
   **Só proposta**, com evidência; nada é implementado nesta tarefa.

## Regras que valem acima de tudo
- **Nada sai desta máquina** (regra global em `~/.claude/CLAUDE.md`). Pesquisa na web só com termos genéricos
  (nunca dados do aluno, nomes de arquivos, números, trechos de código). Nada de publicar, Artifact, gist,
  upload, agente remoto ou sessão na nuvem. O relatório é **arquivo local**.
- `../musicas/` é **só leitura** (pasta do aluno). `../midi_from_video/` e `../validacao_audio/` estão **fora do
  escopo**: não leia a fundo, não altere.
- **Não atrapalhe uma aula.** Antes de qualquer coisa que use o piano ou a página, rode `./piano aula status` e
  `./piano professor status`. Aula gravando ou plano em andamento → só checagens estáticas, e o resto vai para
  "Não verificado". Não encerre página nem processo que você não abriu.
- **Registro de aula é histórico, não rascunho.** Não edite nem apague: gravações (`gravacoes/`), históricos de
  aulas já dadas (`historico/AAAA-MM-DD.md`), resumos (`historico/resumos/`), planos já executados, conversas
  (`conversa-*.jsonl`). `progresso.json` só muda por `./piano progresso …`; `memoria.db` só por
  `./piano memoria|reconstruir` (que fazem backup). Registro errado é **achado**, com a correção proposta.
- **O exercício pedido é a régua** (memória `avaliador-rigoroso`): "quase conforme" é não conforme.
- Tudo que **grava** resultado roda numa **cópia do `tutor/` no scratchpad** (sem `modelos/` e `.venv-busca/`:
  use link simbólico se precisar da busca), com `--simular` quando for a página.
- Cada achado leva a **evidência exata**: `arquivo:linha`, comando e saída (ou o trecho da gravação/histórico).

## Passo 0 — Ponto de partida
1. Leia: `CLAUDE.md` (regras e mapa da pasta), `processo-aula.md`, `conduta-exercicios.md`,
   `catalogo-habilidades.md`, `ementa.md` (se existir) e as memórias
   (`~/.claude/projects/-home-user-poc-piano-learning/memory/`: `MEMORY.md` + arquivos).
2. Abra o **relatório mais recente** em `auditoria/`. Liste os achados que ficaram abertos e as perspectivas
   propostas: esta auditoria dá o status de cada um (resolvido · continua · piorou · descartado pelo aluno).
3. `git log` desde o commit desse relatório: o que mudou é onde procurar primeiro. A varredura de invariantes
   (Parte 1) continua completa.
4. `git status`: mudanças não commitadas que não são suas ficam fora dos seus commits (anote no relatório).
5. Aulas reais desde a última auditoria (`historico/`, `historico/resumos/`, `gravacoes/<dia>/`, incluindo
   `aula-*.json` e `conversa-*.jsonl`): são a melhor fonte de bugs e de perspectivas. Leia-as.

## Parte 1 — Bugs e desvios

### A. Verificação automática (tem de passar 100%)
- `./verificar.sh` (testes Python, desenho da página, planos válidos; inclui os testes da busca na `.venv-busca`).
- Gerados conferem com a fonte: regenere numa cópia e compare (`progresso.md` via `./piano progresso md`;
  catálogo via `./piano catalogo`: 0 erros, todos os MIDIs, sem órfãos em `catalogo/pecas/`).
- `./piano memoria` numa cópia: gravações inválidas e **divergências** entre o veredito gravado e o avaliador
  atual. Divergência é achado (diga qual vale e por quê).

### B. Documentação × código
- Todo `./piano <cmd> [sub] --opção`, caminho, endpoint e critério citado em `CLAUDE.md`, `processo-aula.md`,
  `conduta-exercicios.md`, `README.md`, `catalogo-habilidades.md`, `historico/_modelo.md`, prompts vigentes e
  memórias existe de fato (`./piano -h`, `./piano <cmd> -h`, `scripts/`, `web/`). Comandos e opções nos `.md`
  vigentes o `./verificar.sh` já confere (`t_docs_citam_comandos_e_opcoes_que_existem`); à mão ficam as
  memórias, caminhos, endpoints e critérios. E o contrário: o que o código faz e o professor precisa saber está
  documentado.
- Mapa da pasta e lista de níveis batem com as pastas reais.
- **Hierarquia**: `processo-aula.md` > `CLAUDE.md` > o resto. Nada em docs, modelo do histórico, mensagens da
  página, código ou memórias contradiz o processo nem as decisões do aluno registradas nas memórias.
- Prompts em `prompts/` já executados estão marcados como tal? Algum ainda manda fazer o que já existe?

### C. Dados e coerência
- `exercicios/habilidades.json` × `catalogo-habilidades.md` × `ementa.json`/`ementa.md` × `progresso.json`:
  mesmos IDs, níveis/semanas e critérios. Toda habilidade citada em planos, peças, scripts e página existe.
- `planos/*.json`: validam, fontes e trechos existem, seguem o formato do topo de `scripts/planos.py`; planos de
  aula ligados à aula certa.
- **Cada aula registrada** tem gravação da aula, histórico, resumo e registros no progresso. O que foi
  registrado bate com o que as gravações mostram (aprovado só se a sessão foi aprovada **no exercício pedido**,
  no ♩ alvo). Gravação órfã, sem aula, com tipo/nome estranho → achado.
- `config.json`: Python do Windows existe; portas aparecem em `./piano portas`; latência calibrada (qual modo,
  quando) e coerente com o clique em uso.
- `musicas/`: `LEIAME.md` e `_fontes.tsv` batem com os arquivos; MIDIs abrem; PDF onde o LEIAME promete.
- Memórias: nenhuma desatualizada ou contraditória com docs/código/outras memórias; `MEMORY.md` lista
  exatamente os arquivos que existem.

### D. Caça a bugs de comportamento (além da conformidade)
- **Das aulas reais**: algo travou, foi refeito, teve contorno manual, mensagem confusa, veredito estranho,
  reclamação do aluno? Reproduza numa cópia (com `--simular`) e ache a causa.
- **Avaliador** em casos de borda, sempre contra o pedido: uma nota só, pausa no início, anacruse, pedal, acorde
  arpejado, mãos que dividem notas, ♩ fora da faixa, nota extra no fim, clique × pulso próprio.
- **Página** com `--simular`: abrir plano pelo canal do professor, rodada, abandonar, conversa pela página
  (teclas graves), encerrar aula, cair e reabrir. Erros com mensagem clara; nenhum recurso externo.
- **Robustez**: arquivo faltando ou corrompido, aula interrompida, dois processos ao mesmo tempo, relógio do WSL.
- **Nada sai da máquina, no código**: servidor só em `127.0.0.1` com checagem de `Host`; nenhuma chamada de rede
  (procure `http`, `urllib`, `requests`, `socket`, CDN em `web/`); busca offline e sem telemetria.
- Código morto ou caminho que reintroduz conceito abolido pelo processo.

### Os 3 níveis
| Nível | Critério | O que você faz |
|---|---|---|
| 🔴 **URGENTE** | Quebra ou desvia a aula (comando/doc que leva o professor a errar), dá avaliação ou registro errado, perde ou corrompe dados, viola "nada sai da máquina", ou contradiz `processo-aula.md` / decisão do aluno | **Corrige agora, sozinho** (`tutor/` e memórias) |
| 🟠 **IMPORTANTE** | Inconsistência que confunde ou atrapalha, mas não quebra a aula; ou Urgente cuja correção depende de decisão do aluno | Só reporta, com a correção proposta |
| 🟢 **MELHORIA** | Cosmético, organização, limpeza | Só reporta |

### Como corrigir os Urgentes
1. **Uma correção = um commit** (regra do `CLAUDE.md`), só com os arquivos dela, depois de `./verificar.sh`
   passar. Mensagem em português: `auditoria AAAA-MM-DD: <o que corrigiu>`. Sem push (não há remoto).
2. Bug de código ganha **teste** junto (falha antes, passa depois), em `scripts/testes.py` ou `web/testes.js`.
3. Gerados se regeneram pelo script, nunca à mão. Plano executado não se edita: crie outro com `id` novo.
4. Se `./verificar.sh` quebrar, ou a correção pedir decisão do aluno (critério, dado de aula, algo em
   `musicas/`), desfaça (`git checkout -- <arquivos>`) e rebaixe para 🟠, explicando por quê.
5. Memórias: corrija as desatualizadas ou contraditórias e mantenha o `MEMORY.md` em dia.

## Parte 2 — Perspectivas: features e ferramentas
Só proposta. **Toda ideia precisa de evidência** de onde ela vem; nada de lista genérica de "seria legal".

**Onde procurar:**
- O que aconteceu nas aulas: tempo gasto por bloco, onde o professor contornou algo à mão, pedidos e reclamações
  do aluno (históricos, resumos, conversa da página).
- Metas e catálogo: habilidade sem exercício, sem medição ou com critério que o avaliador não mede; degrau
  D1–D5 sem variação disponível.
- Lacunas já escritas (`analise-lacunas-*.md`, `plano-*.md`) e o que ficou pendente nelas.
- Atrito do professor: comandos repetidos em toda aula, passos manuais sujeitos a erro, informação que ele
  precisa e não tem num comando só.
- Atrito de manutenção: teste lento ou faltando, diagnóstico difícil, logs, organização da pasta.

**Três grupos:**
1. **Aula e aluno** — exercícios, página, avaliação, motivação. O acompanhamento visual do progresso é um
   processo que o aluno vai definir: proponha, não presuma.
2. **Professor (Claude)** — comandos e ferramentas que reduzem erro ou tempo de condução da aula.
3. **Manutenção** — testes, verificação, observabilidade, organização.

**Para cada ideia:** problema que resolve (com evidência) · proposta · valor (alto/médio/baixo) · esforço
(P/M/G) · riscos e limites (nada sai da máquina, offline, MIDI só no Python do Windows, latência do som do PC,
a régua do avaliador) · próximo passo.

**Respeite decisões já tomadas** (memórias, relatórios anteriores, `memory/ideias-descartadas.md` se existir):
ideia que o aluno já recusou só volta se algo mudou, e dizendo o que mudou.

**Top 3**: as três que você faria primeiro, cada uma com um **mini-brief pronto para virar prompt** (como os de
`prompts/`): objetivo, onde mexer, o que não pode quebrar, como saber que está pronto.

## Entrega
- **Relatório HTML local** em `tutor/auditoria/AAAA-MM-DD.html` (data do dia; se já existir, sufixo `-2`).
  Página simples, sem recursos externos (nada de CDN ou fonte da web), com:
  1. resumo no topo: contagem por nível, número de perspectivas, testes antes e depois;
  2. status dos achados e perspectivas da auditoria anterior;
  3. uma tabela por nível (achado · evidência · arquivo:linha · ação ou correção proposta); nos 🔴, o que mudou,
     hash do commit e resultado do `./verificar.sh`;
  4. Perspectivas nos 3 grupos + Top 3 com mini-brief;
  5. **Não verificado**: o que não deu para checar e por quê;
  6. **Como foi feito**: os comandos principais.
- O relatório vai num **commit próprio** (`auditoria AAAA-MM-DD: relatório`), depois dos commits das correções.
- **No chat**: contagem por nível, o que foi corrigido (com hash), os 3 Importantes mais relevantes, o Top 3 de
  perspectivas e o caminho do HTML.

## Pistas desta vez (opcional)
- (nada)
