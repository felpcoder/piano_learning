# Feature: escala em outra oitava e começando do meio

Implemente em `/home/user_poc/piano_learning/tutor/`. Leia antes o `CLAUDE.md` do projeto e, em
`processo-aula.md`, a tabela da escada de saturação (D1–D5).

## Por quê
O D2 de escalas é "mesmo conteúdo, **material novo**", e o `processo-aula.md` dá os exemplos "começar do meio;
staccato; outra oitava". O comando `escala` só oferece o staccato (`--articulacao`). Na aula 5 o D2 da escala de
Sol virou staccato, que junta um assunto novo (articulação) à escala recém-aprendida: o aluno fez curto **ou** no
tempo, nunca os dois. Faltam as duas variações que mudam só o material.

## O que fazer
1. **`--oitava N`**: a oitava da primeira nota (`escala --tom G --maos MD --oitava 5` começa no Sol5). Sem a
   opção, o comportamento atual. Fora da extensão do piano (Lá0–Dó8) ou de um limite razoável que você
   escolher para a mão = erro claro.
2. **`--inicio G`**: começar no grau `G` da escala (1–7). Sobe uma oitava a partir dessa nota até a mesma nota
   em cima e desce de volta (com `--oitavas 2`, duas oitavas). Ex.: `escala --tom G --inicio 5` = Ré Mi Fá♯ Sol
   Lá Si Dó Ré e volta. `--inicio 1` = o comportamento atual, idêntico (inclusive dedos e relatório).
3. **Regra de dedilhado do `--inicio`** (decisão do professor, não invente outra): **o dedo fica preso à nota**.
   Cada nota usa o dedo que ela tem no dedilhado padrão **contínuo** de 2 oitavas daquela escala e mão (o
   padrão do meio, sem o 5º dedo dos extremos). Ex.: Dó maior MD começando no Sol: Sol2 Lá3 Si4 Dó1 Ré2 Mi3 Fá1
   Sol2, e na descida os mesmos dedos. Funções a olhar: `dedilhado_escala` em `scripts/teoria.py`, chamada por
   `scripts/exercicios.py` (perto da linha 83).
4. Vale com `--maos MD|ME|MJ`, com `--figura`, `--articulacao`, `--dinamica` e `--oitavas`. Se alguma
   combinação não fizer sentido (ex.: `--movimento contrario` com `--inicio` ≠ 1), recuse com mensagem clara.
5. As opções têm de chegar a **todos** os caminhos que usam o mesmo texto de comando: terminal (`./piano
   escala`), `./piano ver "escala …"`, a página e os planos (`{"modo": "tecnica", "comando": "escala …"}`),
   e a avaliação (passagens do polegar, legato etc. continuam medidas). O título do exercício diz a variação
   (ex.: "… — começando no Ré" / "… — Sol5").
6. Documente as opções no `CLAUDE.md` (onde falam de técnica e escalas) e no `--help`.

## Pronto quando
- `./piano ver "escala --tom G --maos MD --inicio 5"` mostra notas e dedos certos pela regra acima. Confira e
  cite no commit 3 casos: Dó MD início 5, Sol ME início 4, Dó MJ `--oitava 5`.
- Um plano de exemplo com `--inicio` e outro com `--oitava` passam no `./piano planos --validar`. Não deixe
  esses planos em `planos/`: use fixture de teste ou apague depois.
- Testes em `scripts/testes.py` (notas, dedos, título, `--inicio 1` idêntico ao atual, erros de extensão).
- `./verificar.sh` passa. **Um commit** só desta feature, mensagem em português (ex.: `escala: --oitava e
  --inicio (variações de D2)`). Sem push.

## Regras
- Nada sai desta máquina (pesquisa na web só com termos genéricos, ex.: "scale fingering starting on any degree").
- Não mexa em `../midi_from_video/` nem em `../musicas/`. Não edite registros de aula.
- Antes de abrir página ou piano: `./piano aula status` e `./piano professor status`. Aula gravando = não mexa.
