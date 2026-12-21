# Melhorias levantadas na aula 5 (2026-12-21)

> **Como usar:** cole um arquivo por vez no ambiente que faz as modificações (ou diga "rode
> `prompts/melhorias-aula-5/01-…md`"). Cada prompt é independente e termina com **um commit só dele**.
> Rode **um de cada vez, nesta ordem**: vários mexem em `scripts/piano.py` e `scripts/web.py`, e em paralelo
> os commits podem conflitar.

| # | Arquivo | O quê | Tipo | Por que importa |
|---|---|---|---|---|
| 1 | `01-criterio-herdado-null.md` | Etapa de plano poder **tirar** um critério herdado da habilidade (`null`) | bug | Sem isso, variação de articulação (staccato numa habilidade de legato) fica fora da memória da habilidade |
| 2 | `02-escala-oitava-e-inicio.md` | Escala em **outra oitava** e **começando do meio** | feature | São as variações de D2 de escala previstas no `processo-aula.md`; hoje só há staccato |
| 3 | `03-perfil-erros-padroes.md` | `perfil-erros` com **padrões de comportamento** | feature | O padrão mais importante da aula 5 (1ª rodada adiantada) não apareceu; o que apareceu foi ruído |
| 4 | `04-catalogo-notas-do-trecho.md` | `catalogo --mostrar <id> --notas`: as **notas** de cada compasso | feature | Para escrever lembretes e escolher primeira vista sem repetir material |
| 5 | `05-web-aula-abrir-plano.md` | `./piano web --aula --plano <id>`: abrir a página **já com o plano** | feature | Fecha a brecha em que o aluno toca antes do teste a frio (invalidou os da aula 4) |
| 6 | `06-dizer-stdin-duplo.md` | `professor dizer - --detalhe -`: erro claro em vez de perder o detalhe | bug pequeno | O detalhe sumiu em silêncio numa mensagem da aula 5 |

Decidido na aula 5 e **fora** desta lista: largada em falso (o aluno entra antes e para) conta como rodada
reprovada e a regra de andamento desce normalmente. A régua não muda com o metrônomo já batendo.
