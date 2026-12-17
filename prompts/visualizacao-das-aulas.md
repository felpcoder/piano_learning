Implemente a **aba "Aulas"** na página do tutor de piano em `/home/user_poc/piano_learning/tutor/`: um lugar
para abrir rápido **uma aula já feita** e ver **o que rolou nela**, sem abrir arquivo nenhum na mão.

## Contexto
- Leia primeiro: `CLAUDE.md` (regras que não mudam, mapa da pasta) e `processo-aula.md` (seção "Gravação da aula").
  Regra absoluta: **nada sai desta máquina** — servidor só em 127.0.0.1, nada publicado, sem bibliotecas
  carregadas da internet (HTML/JS/CSS puros, como o resto de `web/`).
- O aluno prefere ver tudo na página (`./piano web`), com visual de verdade, não texto cru no terminal.
- Hoje a página tem as abas **Praticar** e **Sessões salvas**. "Sessões salvas" é uma lista corrida de sessões
  (mais nova primeiro), sem agrupar por aula, e com um visor à direita (partitura + resultado, ▶ Ouvir a
  gravação, ⇄ Comparar). Não há como ver uma aula como um todo.

## Onde estão os dados de uma aula (leia o código para confirmar)
- `gravacoes/AAAA-MM-DD/aula-HHMM.json`: a gravação inteira — `id` ("aula N - AAAAMMDD"), `inicio`, `fim`,
  `duracao_s`, `estado`, `resumo` (`notas`, `exercicios`, `extensao`, `arquivos_exercicios`…), `eventos` (MIDI com
  `t` em segundos desde o início) e `marcas` (`aula_inicio`, `exercicio_inicio`/`exercicio_fim` com `arquivo` e
  `aprovado`, `registro` de sessão, `mensagem` da conversa professor↔aluno, `aula_fim`), todas com `t` e `hora`.
- Quais aulas contam: `planos.aulas_gravadas()` (ignora vazias/descartadas e `_testes/`).
- Sessões da aula: `gravacoes/*/*sessao*.json` com `"aula"` = id da aula (`web.listar_sessoes()` já monta os
  cartões; `plano-sessao` traz etapas, veredito, motivos, rodadas com `arquivo`).
- `historico/AAAA-MM-DD.md`: o registro escrito pelo professor (blocos, objetivos, observações, próxima aula).
- `historico/resumos/AAAA-MM-DD-HHMM.md`: o resumo automático do encerramento.

## O que construir
1. **Aba "Aulas"** na barra (entre Praticar e Sessões salvas). Link direto: `#aulas` e `#aula=<arquivo da aula>`.
2. **Lista de aulas** à esquerda, mais nova primeiro. Cada cartão: "Aula N", data com dia da semana, duração,
   exercícios (aprovados/total), sessões, notas tocadas, e o título do histórico quando houver.
3. **Detalhe da aula** à direita, nesta ordem:
   - **Cabeçalho** com números grandes: duração, notas, exercícios ✓/total, sessões aprovadas/total, extensão.
   - **Linha do tempo** (SVG desenhado no JS, eixo em minutos da aula): barras de atividade (notas por minuto),
     faixas das sessões coloridas por veredito (aprovada/reprovada/interrompida), um tique por exercício (✓/✗,
     clicável → abre a gravação no visor) e pontos das mensagens da conversa. Passar o mouse mostra o que é.
   - **Registro do professor**: o `historico/AAAA-MM-DD.md` renderizado (títulos, listas, tabelas, negrito,
     `código`) — é o "o que rolou" em alto nível. Sem histórico: dizer que não há.
   - **Blocos**: as sessões da aula em ordem cronológica, com horário de início–fim, veredito, etapas e os botões
     das rodadas (mesmos cartões de "Sessões salvas", sem o seletor de aula).
   - **Conversa** (recolhida): as mensagens professor↔aluno com horário.
   - **Resumo automático** (recolhido): o `historico/resumos/…md` renderizado.
   - **Visor**: clicar numa rodada ou num tique mostra partitura + resultado com ▶ Ouvir e ⇄ Comparar — reutilize o
     visor existente (não duplique a lógica).
4. API local nova (GET, só leitura): `/api/aulas` (lista) e `/api/aulas/detalhe?arquivo=…` (tudo do detalhe).
   Valide o caminho (só `gravacoes/*/aula-*.json`; nada fora de `gravacoes/`/`historico/`). Não use `/api/aula`
   (já é o status da gravação em curso). Não mande os `eventos` crus: mande as notas por minuto já contadas.

## Regras
- Só leitura: a aba não grava nem altera nada em `gravacoes/`, `historico/` ou `progresso`.
- Markdown renderizado com o texto **escapado** antes (nada de HTML injetado pelo conteúdo dos arquivos).
- Funciona com a aula 1 (sem `id` gravado no arquivo) e a 2, e com uma aula ainda gravando (sem `fim`).
- Testes em `scripts/testes.py` com uma raiz temporária (não leia as aulas reais nos testes): lista ignora
  vazia/descartada/_testes; detalhe junta sessões da aula, conta notas por minuto, acha histórico e resumo;
  caminho fora de `gravacoes/` é recusado. `./verificar.sh` tem de passar.
- Confira o visual com screenshot (Edge headless contra um servidor `--simular` apontado para uma cópia em
  scratchpad, para não sujar `gravacoes/`). Documente a aba no `CLAUDE.md` (parte da página) e no `README.md`.
- Feche com um commit só desta tarefa (código + docs + este prompt), sem dados de aula.
