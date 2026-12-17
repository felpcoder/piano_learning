Faça uma **auditoria de conformidade** do tutor de piano em `/home/user_poc/piano_learning/` e entregue os
resultados em **3 níveis**. Os itens **URGENTES você corrige sozinho, sem esperar por mim**; os outros dois níveis
você só reporta.

## Regras que valem acima de tudo
- **Nada sai desta máquina** (regra global em `~/.claude/CLAUDE.md`). Pesquisa na web só com termos genéricos;
  nada de publicar, enviar, Artifact, gist, agente remoto. O relatório é **arquivo local**.
- `../musicas/` é **só leitura** (pasta do aluno). `../midi_from_video/` e `../validacao_audio/` estão **fora do
  escopo**: não leia a fundo, não altere.
- O exercício pedido é a régua (ver memória `avaliador-rigoroso`): nada de "quase" ao julgar se algo está conforme.

## Escopo
1. **`tutor/`** inteiro: `CLAUDE.md`, `processo-aula.md`, `README.md`, `catalogo-habilidades.md`, `ementa.md`/`ementa.json` (se já existirem), `config.json`, `piano`,
   `scripts/*.py`, `web/*`, `exercicios/` (habilidades, peças, técnica), `planos/`, `catalogo/`,
   `progresso.json`/`progresso.md`, `historico/` (incl. `_modelo.md`), `gravacoes/`, `prompts/`.
2. **`musicas/`** (só leitura): níveis `0_iniciante 1_facil 2_medio 3_dificil 4_especialista`, `LEIAME.md`,
   `_fontes.tsv`, pares MIDI × PDF, obras com movimentos em subpasta.
3. **Memórias do Claude** em `~/.claude/projects/-home-user-poc-piano-learning/memory/` (`MEMORY.md` + arquivos).

## O que "estar nos conformes" quer dizer
**A. Documentação × código coerentes**
- Todo comando, opção, caminho, endpoint e critério citado em `CLAUDE.md`, `processo-aula.md`, `README.md` e nas
  memórias existe de fato no código (`./piano -h`, `./piano <cmd> -h`, `scripts/`), e vice-versa (o que o código
  faz e o professor precisa saber está documentado).
- `processo-aula.md` é o processo oficial: nada nos outros docs, no modelo do histórico ou nas memórias pode
  contradizê-lo (ex.: aula diária sem dever de casa, D1–D5, gravação da aula ainda "a implementar").
- Mapa da pasta e lista de níveis em `CLAUDE.md`/`README.md` batem com as pastas reais.

**B. Dados e processo de aula**
- `catalogo/catalogo.json` + `catalogo/pecas/` refletem a pasta `musicas/` **atual** (todas as peças, todos os
  níveis, sem órfãos). **`0_iniciante` é nível oficial** e deve ser reconhecido pelo catálogo, pelos filtros
  (`--nivel`), pelos docs e pela escadinha (começar por ele).
- `exercicios/habilidades.json` × `catalogo-habilidades.md` × `ementa.json` × `progresso.json`/`progresso.md`: mesmos IDs, níveis/semanas e
  critérios; toda `habilidade` citada em planos e peças existe (ex.: `LEI-PV1` usada nos planos).
- `planos/*.json` validam (`./piano planos --validar`), apontam para fontes/trechos que existem e seguem o formato
  descrito no topo de `scripts/planos.py` (campo `aula`, ids).
- `progresso.md` é exatamente o que `scripts/progresso.py` gera a partir de `progresso.json` (regenere numa cópia e
  compare).
- `config.json`: caminho do Python do Windows existe; portas configuradas aparecem em `./piano portas`; latência
  (hoje 0 ms em tudo) — reporte se nunca foi calibrada.
- `musicas/`: `LEIAME.md` e `_fontes.tsv` batem com os arquivos (cada peça listada existe e vice-versa; PDF ao lado
  do MIDI onde o LEIAME promete; MIDIs abrem sem erro).

## Como verificar
- Rode `python3 scripts/testes.py` (tem de passar 100%) e `./piano planos --validar`.
- **O piano estará ligado**: pode rodar `./piano portas` e `./piano portas --teste 5` para confirmar que o
  ambiente MIDI funciona. Não abra a página e um comando de terminal ao mesmo tempo (a página segura a porta).
- Para qualquer coisa que **grave** resultados, use uma **cópia do `tutor/` no scratchpad** com `--simular`, para
  não sujar `gravacoes/`.
- **As gravações de 2026-12-12 em `gravacoes/` foram testes do sistema, não aula.** Não registre nada delas no
  progresso/histórico e não as aponte como inconsistência de "aula sem registro". Se elas atrapalham algo
  (ex.: `./piano resumo`, `ultimo.txt`), reporte como Importante, sem apagar.
- Anote, para cada achado, a **evidência exata** (arquivo:linha, comando e saída).

## Os 3 níveis
| Nível | Critério | O que você faz |
|---|---|---|
| 🔴 **URGENTE** | Quebra ou desvia a aula (comando/documentação que leva o professor a errar), dá avaliação/registro errado, perde ou corrompe dados, viola "nada sai da máquina", ou contradiz `processo-aula.md` | **Corrige agora, sozinho**, dentro de `tutor/` e das memórias |
| 🟠 **IMPORTANTE** | Inconsistência que confunde ou atrapalha, mas não quebra a aula | Só reporta, com a correção proposta |
| 🟢 **MELHORIA** | Cosmético, organização, sugestão | Só reporta |

### Como corrigir os URGENTES
1. **Antes de qualquer edição**: `cd tutor && git init` (se ainda não for repositório), crie um `.gitignore`
   razoável (não versionar `gravacoes/*.mid`, caches) e faça um commit "estado antes da auditoria". Repositório
   **só local**: nunca adicione remoto nem faça push.
2. Corrija só dentro de `tutor/` e das memórias. Em `musicas/` nada muda: se o problema está lá, vira
   Importante com a sugestão para eu fazer.
3. `progresso.md` não se edita à mão: regenere pelo script. Não edite plano já executado: crie outro com `id` novo.
4. Depois de cada grupo de correções: `python3 scripts/testes.py` e `./piano planos --validar`. Se algo quebrar,
   desfaça (`git checkout`) e rebaixe o item para Importante explicando por quê.
5. Commit final "correções urgentes da auditoria" (mensagem em português, listando os itens).
6. Memórias: corrija as que contradizem os docs/código; atualize `MEMORY.md` se o índice mudar.

## Pistas já encontradas (confirme; não assuma)
- `musicas/0_iniciante/` tem 10 peças (+ "Parabéns" em `1_facil`), mas o catálogo só tem 6 `popular-*` e os docs
  listam só `1_facil … 4_especialista`.
- `historico/_modelo.md` ainda tem seção **"Dever de casa"** (o processo diz que não existe).
- `config.json` com latência 0 em todos os modos.
- Plano `primeira-leitura-do-sol` sem `aula` ligada ("aula -").

## Entrega
- **Relatório HTML local** em `tutor/auditoria/2026-12-12.html` (use a data do dia): página simples, sem recursos
  externos (nada de CDN/fontes da web), com: resumo no topo (contagem por nível), uma tabela por nível
  (achado · evidência · arquivo:linha · ação), e para os Urgentes o que foi mudado + hash do commit + resultado
  dos testes. Inclua uma seção **"Não verificado"** com o que não deu para checar e por quê.
- No chat: resumo curto (contagem por nível, o que foi corrigido, os 3 Importantes mais relevantes) e o caminho
  do HTML.
