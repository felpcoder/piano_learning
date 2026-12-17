Corrija o tutor de piano em `/home/user_poc/piano_learning/tutor/` para que **tudo o que acontece durante uma aula
gravando fique ligado a essa aula automaticamente**, sem o professor precisar lembrar de nada.

## Contexto
- Leia primeiro: `CLAUDE.md`, `processo-aula.md` (seção "Gravação da aula") e `README.md`. Regra absoluta: **nada
  sai desta máquina** (servidor só em 127.0.0.1; nada publicado/enviado).
- A página (`./piano web`, `scripts/web.py`) segura o piano e grava a aula (`E.hub.aula`, arquivos
  `gravacoes/AAAA-MM-DD/aula-HHMM.json`). O professor abre exercícios na tela do aluno com
  `./piano professor abrir <plano>` ou `./piano professor abrir --exercicio '<json>'` (função `professor_abrir`
  em `scripts/web.py`), e os resultados viram `gravacoes/.../*_plano-sessao-*.json`, com o campo `"aula"`.
- `memoria.py`, `./piano aulas`, `./piano resumo-aula` e o `aula encerrar` usam esse campo `"aula"` para saber
  o que pertence a cada aula.

## O que aconteceu (Aula 1, 2026-12-13)
1. **Sessões avulsas sem aula.** Das 15 sessões do dia, as 10 abertas com `professor abrir --exercicio` ficaram com
   `"aula": null` (aparecia "aula -"), mesmo com a aula gravando. Só os planos de arquivo, que traziam
   `"aula": "2026-12-13"` escrito, ficaram ligados. Em `professor_abrir`, o avulso usa `par.get("aula")`, que vem
   vazio. Tive de ligar uma a uma com `./piano sessao <arquivo> --aula 2026-12-13`.
2. **Habilidade perdida no avulso.** Mandei `"habilidade": "LEI-01"` **dentro** do JSON do `--exercicio`. Foi
   ignorada: só a flag `--habilidade` é lida. A sessão ficou com "habilidade -", e os critérios da habilidade não
   valeram (só os que repeti em `criterios`).
3. **Página duplicada roubou o piano.** Rodei `./piano web --aula` com uma página já aberta. A 2ª avisou "já existe
   uma página aberta", mas **subiu mesmo assim**, abriu o piano e começou a gravar outra aula. A 1ª ficou sem receber
   notas, em silêncio (0 notas em 2 testes), e só voltou fechando tudo e reabrindo. Sobraram 2 gravações de aula
   vazias (`aula-1543`, `aula-1543-2`). Matar o wrapper no WSL **não** matou o `python.exe` no Windows.

## O que deve passar a acontecer
1. **Ligação automática.** Enquanto houver uma aula gravando, toda sessão que terminar (plano de arquivo, avulso,
   `--substituir`, sessões que o aluno começa sozinho na página e exercícios de terminal que passam pela página)
   grava `"aula": <data da aula gravando>`, a menos que o plano traga outra data explícita. Defina a regra
   num lugar só (ex.: `aula_atual()` = data da aula gravando, senão `E.aula`, senão null) e use em todos os
   caminhos. Sem aula gravando, mantenha o comportamento atual.
   Se o plano trouxer uma data **diferente** da aula gravando, vale a do plano, com aviso no `professor abrir`.
2. **Habilidade no avulso.** `--exercicio` aceita `"habilidade"` (e `"degrau"`) no próprio JSON, igual à flag.
   Se vierem os dois e forem diferentes, recusa com mensagem clara.
3. **Uma página só.** `./piano web` com outra página viva no estado do servidor (porta respondendo):
   - **não** abre a 2ª e **não** toca no piano;
   - com `--aula`: liga a gravação **na página existente** (o mesmo que `./piano aula iniciar`) e abre o navegador
     nela; se a existente já grava, só informa;
   - imprime o endereço e sai com código 0.
   Se o estado aponta para um processo morto, limpa e segue normal.
4. **Página sem piano visível.** Se a página está aberta mas não recebeu nenhuma nota com a porta aberta (ou perdeu
   a porta), `./piano aula status` e `./piano professor status` dizem isso em uma linha ("piano: sem sinal desde
   15:44"), para o professor perceber antes de culpar o aluno.
5. **Aulas vazias.** Aula interrompida com 0 notas não conta como aula em `./piano aulas`, na memória nem no
   gatilho "nenhuma aula registrada → investigação". O arquivo fica, marcado `"vazia": true`.

## Restrições
- Não mude o formato dos arquivos de forma incompatível: só acrescente campos. Gravações antigas continuam lidas.
- Não altere nada em `../midi_from_video/` nem em `../musicas/`.
- Não reescreva as 10 sessões de 2026-12-13: já foram corrigidas à mão.
- Atualize `CLAUDE.md` / `processo-aula.md` só onde o comportamento mudou (ex.: tirar o "lembre de pôr `aula` no
  plano", explicar o `web` com página já aberta).

## Testes
- Acrescente em `scripts/testes.py` (página simulada): (a) avulso aberto com aula gravando → sessão com `aula`
  do dia; (b) sem aula gravando → `null`; (c) plano com outra data → a do plano + aviso; (d) `habilidade` no JSON
  do avulso chega à sessão; (e) 2º `web --aula` com página viva → não abre porta, liga a gravação na existente;
  (f) aula vazia fora de `aulas`/memória.
- Rode `python3 scripts/testes.py` e `node web/testes.js` antes de qualquer commit. Não faça commit sem eu pedir.
