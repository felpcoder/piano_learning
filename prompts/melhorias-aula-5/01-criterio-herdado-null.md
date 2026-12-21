# Bug: a etapa de um plano não consegue tirar um critério herdado da habilidade

Corrija em `/home/user_poc/piano_learning/tutor/`. Leia antes o `CLAUDE.md` do projeto.

## O que aconteceu (aula 5, 2026-12-21)
Eu quis um D2 da ESC-02 (escala de Sol, mãos separadas) em **staccato**. A ESC-02 tem `legato_min_pct: 80` nos
critérios do catálogo (`exercicios/habilidades.json`). O plano tinha `"habilidade": "ESC-02"` e, na etapa:

```json
{"exercicio": {"modo": "tecnica", "comando": "escala --tom G --maos MD --figura e --bpm 60 --articulacao staccato"},
 "criterios": {"legato_min_pct": null, "staccato_min_pct": 80}}
```

`./piano planos --validar` recusou: "o critério legato_min_pct não tem como ser medido: o exercício não tem notas
em legato". Para dar a aula, tirei a `habilidade` do plano e copiei a régua da ESC-02 à mão na etapa. Resultado:
as 12 rodadas de staccato (`planos/2026-12-21-sol-staccato.json`) **não aparecem na memória como ESC-02**.

## Causa provável (confira)
- `scripts/web.py`, `novo_exercicio` (perto da linha 361–372): junta critérios do exercício + habilidade +
  `par["criterios"]` e **logo em seguida** checa se legato/staccato têm notas para medir.
- `scripts/web.py`, `_exercicio_do_plano` (perto da linha 1590–1607): os `criterios` **da etapa** só entram
  **depois** de `novo_exercicio`, tarde demais para a checagem.
- `scripts/planos.py`, `validar` (perto da linha 212): monta `par` só com `exercicio` + `habilidade`. Os
  `criterios` da etapa nem entram na construção.
- `scripts/avaliador.py`, `_checar`: com `alvo` = `None` a comparação (`v >= alvo`) quebraria ou reprovaria.

## O que fazer
1. **`null` num critério = tirar aquele critério** (vale em etapa de plano, no `exercicio`, no avulso
   `professor abrir --exercicio` e no `--criterios` do terminal). A remoção acontece **antes** da checagem de
   articulação e de chegar ao avaliador: o dicionário final de critérios não tem a chave.
2. Os `criterios` da etapa entram no exercício no mesmo ponto em que a página monta a rodada **e** em que a
   validação monta o exercício, para os dois concordarem (o que valida é o que roda).
3. Critério desconhecido continua dando erro; `null` numa chave que não existe na habilidade é aceito sem efeito.
4. A sessão continua gravando a `habilidade` da etapa (ESC-02 no exemplo). A lista de critérios do relatório não
   mostra o critério tirado.
5. Documente no cabeçalho de `scripts/planos.py` e no `CLAUDE.md` (parte de planos): "`null` tira um critério
   herdado da habilidade".

## Pronto quando
- O plano do exemplo acima, **com** `"habilidade": "ESC-02"`, passa no `./piano planos --validar`, roda na página
  (teste com `--simular`), e a sessão gravada tem `habilidade: ESC-02` e não tem `legato_min_pct` nos critérios.
- Testes novos em `scripts/testes.py`: validação, montagem pela página, avulso, terminal (`--criterios`) e o
  avaliador sem a chave. Os testes que já existem continuam passando sem afrouxar nada (inclusive o que exige
  recusar `legato_min_pct` sem notas de legato quando **não** há `null`).
- `./verificar.sh` passa. **Um commit** só desta correção, mensagem em português (ex.: `planos: null na etapa
  tira um critério herdado da habilidade`). Sem push.

## Regras
- Nada sai desta máquina (pesquisa na web só com termos genéricos). Não mexa em `../midi_from_video/` nem em
  `../musicas/`.
- Não edite registros de aula (`gravacoes/`, `historico/`, planos já executados, `progresso.json`, `memoria.db`).
  O plano `2026-12-21-sol-staccato` fica como está.
- Antes de abrir página ou piano: `./piano aula status` e `./piano professor status`. Aula gravando = não mexa.
