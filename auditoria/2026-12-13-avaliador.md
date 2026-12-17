# Revisão do avaliador: altura, tempo, duração e completude (13/12/2026)

Arquivo revisado: `scripts/avaliador.py`. Os exercícios com tempo (ritmo, leitura, escala, acordes, técnica e
peça) passam por ele. O modo "Só notas" e a teoria têm regra própria, conferida antes.

Como foi feito:
- 20 casos sintéticos, cada um com um defeito só: uma nota atrasada, mínima solta cedo, tudo atrás do clique,
  pedal, aceleração e assim por diante.
- Reavaliação das 46 gravações reais de hoje (ritmo, leitura, escala), comparando o que o avaliador diz com o
  que os eventos MIDI mostram.

## Como ele decide hoje

| Etapa | Regra atual |
|---|---|
| Nota tocada | `on` → `off` da mesma tecla. Repetir a tecla fecha a anterior. Canal 10 (clique) fica de fora. |
| Qual tocada é qual escrita | Alinhamento de sequência (Needleman-Wunsch). Altura certa vale +4. A distância no tempo desconta até 2 pontos. Altura errada só casa até ½ tempo. |
| Tempo | Reta "tempo × posição" pelas notas certas, com um segmento novo a cada pausa (hesitação). Desvio = resíduo (pulso próprio). Com clique, mede também o desvio contra o clique. |
| Veredito de tempo | Ritmo e leitura: contra o clique, `pct_bom` ≥ 85% (até 80 ms). Escala, acordes, técnica e peça: só pelo pulso próprio. |
| Duração | Valor escrito × tempo segurado, no ♩ real. Pode soltar até min(40% do valor, ½ tempo) antes e segurar até min(35%, ¼ tempo) depois. Pedal e staccato não são medidos. |
| Completude | Nota escrita sem par = faltou. Tocada sem par = extra. A gravação termina ½ compasso depois do fim e 1,5 tempo sem tocar. |

## Achados, do mais grave ao menos grave

### 1. Altura pesa mais que tempo no pareamento (grave, aconteceu hoje)
Gravação `162229_leitura-web`: a partitura é `r/h D4/q E4/q | G4/h r/q E4/q`. Você tocou **Mi Fá Lá … Mi**
exatamente nos tempos 2, 3, 4 e 7: leu uma linha acima, com o ritmo perfeito.

O avaliador casou o seu Mi do tempo 2 com o Mi escrito no tempo 3. O resultado:
- Ré "faltou";
- Mi "ok", com **−1016 ms**;
- Sol "errada";
- Lá "extra";
- `pct_bom` 0%.

A verdade é outra: 3 alturas erradas, ritmo 100% no lugar.

O mesmo defeito aparece no sentido oposto: uma nota de altura certa, mas 1 a 1,5 tempo fora do lugar, conta
como "certa". Na leitura isso **aprova** (casos L1 e L7: 9 de 10 dentro de 80 ms já passam os 85%).

**Proposta:** com clique, a posição no tempo manda. Uma tocada só casa com a escrita se estiver a menos de
metade da subdivisão local (por exemplo, ±½ tempo nas semínimas e ±¼ nas colcheias). Fora disso, é "nota fora
do lugar", que conta como erro (como faltou + extra) e não como "ok, atrasada". O alinhamento usa a grade do
clique, não a reta ajustada às próprias notas.

### 2. Escala, acordes, técnica e peça ignoram o clique no veredito (grave, aconteceu hoje)
Caso sintético P1: a peça inteira 150 ms atrás do clique, regular, sai aprovada com desvio 0 ms.

Nas suas escalas de hoje, a mediana contra o clique ficou em +65, +12, −56, +84 e +90 ms:
- `161758_escala-web` foi **aprovada** com **102 ms** médios contra o clique;
- o pulso próprio ficou em 24 ms.

Não é latência: o ritmo de hoje ficou centrado no clique (±20 ms), com a mesma latência calibrada. Você estava
mesmo atrás do clique.

**Proposta:** quando o clique tocou do começo ao fim (sem `--so-contagem`), o veredito de tempo usa o clique.
Critério padrão: `metronomo_desvio_medio_max_ms` 60, mais o máximo por nota. O pulso próprio continua no
relatório como "regularidade". Sem clique (metrônomo do celular), fica como hoje.

### 3. Uma nota atrasada "contamina" as seguintes (médio)
Caso P6: uma única nota 0,9 tempo atrasada, o resto perfeito. O avaliador abre um segmento novo nela e calcula
o deslocamento pela média. Resultado: as 7 notas seguintes, perfeitas, aparecem com −65 a −94 ms, e a rodada
reprova em 3 critérios. O relatório culpa as notas erradas.

**Proposta:**
- Só abrir um segmento novo se pelo menos 2 notas seguintes mantiverem o deslocamento. Uma nota isolada é
  "nota fora", não pausa.
- Calcular o deslocamento pela mediana.

### 4. A tolerância em ms não depende do andamento (médio)
A janela de "bom" é sempre 80 ms:
- R1: colcheias a ♩=120, cada uma ±70 ms (28% da colcheia, bem audível) → 100% "bom", aprovado;
- R2: mínimas a ♩=40, +85 ms (6% da mínima) → 0% "bom", reprovado.

**Proposta:**
- janela = o menor entre o valor fixo e uma fração do intervalo até a nota vizinha;
- bom ≤ min(80 ms, 15%);
- perfeito ≤ min(40 ms, 8%);
- abaixo de ~25 ms não se pune.

### 5. 85% de "bom" deixa passar uma nota com qualquer erro de tempo (médio)
Numa frase de 7 notas, uma pode estar 1 tempo inteiro fora e a rodada aprova. Isso se resolve junto com o
item 1: "fora do lugar" vira erro, e os 85% passam a valer só para precisão fina (dentro do lugar).

### 6. Notas na contagem e depois do fim viram "extras" e reprovam (baixo, aconteceu hoje)
- `160226_ritmo-web`: uma nota tocada e segurada durante a contagem → 1 extra → reprovada. As 4 notas do
  exercício estavam certas.
- `161138`, `161301` e `161348` (ritmo no terminal): você continuou tocando depois do fim. Foram 8, 18 e 20
  "extras".

**Proposta:** relatar à parte ("tocou durante a contagem", "continuou N notas depois do fim"):
- antes do 1º tempo: vale como "tocou antes" (conduta), não como erro da música;
- depois do fim: 1 erro ("não parou"), não N.

### 7. Duração: a regra é razoável, com dois furos
Números reais de hoje (silêncio entre soltar uma nota e tocar a próxima, sem pedal):

| Exercício | p10 | Mediana | p90 |
|---|---|---|---|
| Ritmo (♩70–72) | 74 ms | **230 ms** (≈ 73% da semínima soando) | 322 ms |
| Leitura (♩50–60) | −48 ms | 155 ms | 359 ms |
| Escala | −172 ms (encavala) | −27 ms | 13 ms |

Apertar o corte das semínimas para 250 ms de silêncio reprovaria 9 rodadas de ritmo que hoje passam. Esse
desvio é articulação (tecla repetida exige soltar), não duração errada. **Manter a regra das semínimas.**

Furos:
- **Notas longas soltas cedo demais.** A mínima a ♩=60 pode soltar até 500 ms antes (meio tempo de silêncio,
  audível). Proposta: para notas de mínima ou mais, silêncio até min(½ tempo, 350 ms).
- **Pedal desliga a medida, e o critério passa sozinho.** Caso P7: pedal o tempo todo, todas as notas soltas a
  40% → aprovado, duração "não medida". Proposta: com pedal, medir a duração que **soa** (até soltar a tecla ou
  o pedal, o que vier depois) e cobrar pelo menos o lado "curta". Se nada puder ser medido, o relatório diz isso
  em vez de dar ✓.
- Detalhe: a duração usa o ♩ real seu. Com clique, deveria usar o ♩ do clique, que é o que você tinha de seguir.

### 8. O que está certo (conferido)
- **Altura:** nota trocada, faltando, a mais e acorde fora de ordem (reparo de 35 ms) estão corretos.
- **Notas fantasmas:** 18 de 598 notas foram muito curtas ou fracas, e as que viraram extra hoje eram notas
  reais (velocity 25, 558 ms). Não precisa de filtro.
- **Aceleração:** detectada corretamente. Caso P5: ♩ 80 → 94, reprovada pelo ♩. No ritmo do terminal
  (`161301`), o avaliador viu certo que você acelerou: do +12 ms ao −395 ms contra o clique em 4 compassos.
- **Última nota:** a gravação espera ½ compasso e 1,5 tempo sem tocar. Uma semibreve final segurada não é
  cortada.
- **"Só notas":** "certa = de primeira depois do último acerto". A regra já era essa.

## Ordem sugerida
1. Itens 1 + 5: tempo manda no pareamento, e "fora do lugar" vira erro.
2. Item 2: clique no veredito de escala, técnica e peça.
3. Item 3: ajuste robusto (sem contaminar).
4. Item 4: janelas proporcionais ao andamento.
5. Itens 6 e 7: contagem e fim à parte, notas longas e pedal.

Cada item ganha teste com o caso sintético daqui e com a gravação real correspondente.

Mudar o avaliador muda o veredito de gravações antigas. A memória já trata isso: vale o veredito gravado, e a
divergência aparece em `./piano memoria`. Antes de mexer, reavalio as 46 gravações de hoje e listo quais
mudariam de aprovada para reprovada, e vice-versa.

## Implementado (13/12, com o ok do aluno)
Os itens 1 a 7 foram implementados, com um teste por item (`t_avaliador_*` em `scripts/testes.py`). Um deles usa
como caso fixo a leitura real das 16:22.

Decisão do aluno no meio da implementação: **o clique é sempre a régua**, inclusive no `--so-contagem` (a grade
segue em silêncio). Só sem grade nenhuma (`--click nenhum`) vale o pulso próprio, e o relatório avisa "SEM clique".
O clique padrão é o do PC (`som`) e não se pergunta mais.

Antes × depois nas 38 gravações de hoje com tempo:
- **Aprovada → reprovada:**
  - escalas 161447, 161634 e 161758: atrás ou adiantado do clique (média 56 a 102 ms).
- **Reprovada → aprovada:**
  - ritmo 160226: a nota tocada na contagem não conta mais como "a mais".
- **Mesmo veredito, descrição corrigida:**
  - leitura 162229: agora são 3 erradas no lugar certo, em vez de "faltou + −1016 ms";
  - ritmo no terminal: "não parou" vale 1 erro, em vez de 8 a 20 notas a mais;
  - escalas desmontadas: viram "fora do lugar".

Na memória vale o veredito gravado; as diferenças aparecem em `./piano memoria` como divergência.
