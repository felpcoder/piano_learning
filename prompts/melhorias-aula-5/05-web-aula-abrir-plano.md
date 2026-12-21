# Feature: abrir a página da aula já com um plano (`./piano web --aula --plano <id>`)

Implemente em `/home/user_poc/piano_learning/tutor/`. Leia antes o `CLAUDE.md` do projeto (partes "Gravação da
aula inteira" e "Canal professor → página") e `conduta-exercicios.md` (registro `aquecido_antes`).

## Por quê
A aula começa pelos testes a frio (D5), e qualquer nota tocada depois de a gravação da aula começar conta como
`aquecido_antes`, o que invalida o teste. Hoje são dois passos: `./piano web --aula` (a página abre e já grava)
e, depois, `./piano professor abrir <plano>`. Entre os dois o aluno vê a página "vazia" e às vezes toca. Na aula
4 (2026-12-20) ele tocou 10 notas nesse intervalo, e os dois testes a frio perderam a validade. Na aula 5 só deu
certo porque o professor avisou no chat antes de abrir a página.

## O que fazer
1. `./piano web --aula --plano <id>` (e `--comentario "…"`, como no `professor abrir`): abre a página, liga a
   gravação da aula e abre o plano **na mesma operação**, de modo que a 1ª coisa que o aluno vê já é a 1ª
   partitura do plano com o selo da conduta (ex.: 🧊 a frio). Use a mesma validação e as mesmas recusas do
   `professor abrir` (plano inválido = a página nem abre, com o motivo).
2. Enquanto a página carrega e antes de o plano aparecer, mostre um aviso visível "Teste a frio em seguida: não
   toque" quando a 1ª etapa for `a_frio` (ou um aviso neutro "Aguarde o professor" nos outros casos).
3. **Uma página só** continua valendo: com outra página viva, `--aula --plano` liga a gravação nela (como hoje),
   abre o plano nela e imprime o endereço (código 0). Se ela estiver no meio de uma rodada, recuse como o
   `professor abrir` recusa.
4. Não mude o registro `aquecido_antes` nem a regra da conduta: o objetivo é fechar a brecha, não afrouxar a
   régua.
5. Documente no `CLAUDE.md` e no `processo-aula.md` (preparação da aula: abrir com o plano a frio) e no `--help`.

## Pronto quando
- Com `--simular`, `./piano web --aula --plano <plano a frio de teste> --sem-abrir`: a 1ª resposta da API de
  estado já traz o plano aberto, sem nenhum instante com a página "vazia" e gravando.
- O caso "página já aberta" e o caso "plano inválido" têm testes em `scripts/testes.py` (porta própria; se medir
  tempo real, `@serial`).
- `./verificar.sh` passa. **Um commit** só desta feature, mensagem em português (ex.: `página: web --aula --plano
  abre já com o plano`). Sem push.

## Regras
- Nada sai desta máquina; o servidor continua só em 127.0.0.1. Não mexa em `../midi_from_video/` nem em
  `../musicas/`. Não edite registros de aula.
- Antes de testar com o piano de verdade: `./piano aula status` e `./piano professor status`. Aula gravando =
  não mexa na página (use `--simular` e outra porta).
