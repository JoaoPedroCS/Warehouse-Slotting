# Deadlock da frota (visual)

Notas da investigação do travamento dos robôs na simulação 3D (`visual/src/robo.ts`).

**Estado em 2026-12-02: corrigido no `robo.ts` local e validado na varredura completa (54 de 54 corridas limpas, 0 colisões), pronto para commit.** O site (slotting.joaopedrocs.tech) ainda roda o código antigo até o próximo deploy.

## O problema

Robôs ficam parados para sempre (ou por minutos de simulação), mesmo depois do commit `93b5a23`, que prometia corrigir isso. Aparece no layout `cross_aisle` (o `aisles` ficou limpo depois das correções) e em qualquer velocidade (1×, 4×, 16×).

## Por que ninguém via

Os testes antigos só exigiam "≥ 8 pedidos concluídos em 1200 s". Um travamento que dura minutos passa nisso. Para reproduzir, usei um detector: **nenhum robô pode ficar sem progresso por mais de 90 s**. Uma fila atrás de ~8 coletas no mesmo ponto leva ~35 s (observado: um robô faz várias coletas seguidas no mesmo endereço e os de trás esperam), então acima de 90 s é deadlock e abaixo disso é só fila.

Rodei vários `dt` (0,01 a 0,3) e `dt` com jitter (como num navegador real), até 20000 s de simulação por corrida. Os travamentos são raros (um a cada ~1 h de simulação, uns 4 min a 16×) e dependem do `dt`, por isso passaram batido.

## Causas encontradas (em ordem) e correções aplicadas em `robo.ts`

1. **Contador de espera zerado.** Em `andar()`, o robô bloqueado só pela checagem da pose final (`estaLivre`, margem 10 mm) tinha `esperando` zerado e depois somado de novo, então nunca passava de ~0,05. O detector de ciclo (`resolverCicloDeBloqueio`) só considera travado quem tem `esperando >= 1,5 s`, via `travados.size < 2` e não fazia nada. *Corrigido: um único `bloqueado`, incluindo a pose final.*
2. **Ninguém do ciclo conseguia recuar.** Um robô coletando não recua, e outro tinha um robô colado atrás (espaço de recuo 0). O resolvedor só olhava membros do ciclo. *Corrigido: quem espera atrás do ciclo também é candidato (o fim da fila recua primeiro).*
3. **Recuo curto em laço.** O resolvedor escolhia por rodízio, mesmo com pouco espaço. O robô recuava um pouco, voltava depois da pausa de 2 s e o ciclo se refazia. *Corrigido: prefere quem tem mais espaço (até 2400 mm), rodízio só no empate.*
4. **Recuo invadia a vaga de quem está se reposicionando.** Defeito já existente, exposto pela correção 3 (colisão em dt=0,1 e 0,2, e depois travamento por sobreposição: dois robôs a 1200 mm, menos que o comprimento de 1512 mm, bloqueando um ao outro para sempre). O recuo checava só o corpo *atual* do outro robô, não o destino dele. *Corrigido: `obstaculosDeRecuo()` inclui o destino de quem está em "reposicionando".*
5. **Inanição (*starvation*) na escolha de quem recua e bloqueio por `pausaRecuo`.** Nos dois casos restantes (`dt=0,05` com jitter e `dt=0,016`), o robô que precisava recuar para desfazer o anel tinha ~2175–2250 mm de espaço, mas `candidatos.sort` priorizava `Math.min(esp, 2400)` antes do rodízio: assim, outro robô (do ciclo ou da fila atrás dele, em `alcanca`) com `esp >= 2400` era escolhido repetidamente para sempre. Além disso, `pausaRecuo > 0` impedia membros do ciclo de recuarem logo após um robô de `alcanca` abrir espaço atrás deles. *Corrigido: rastreia tentativas sem progresso (`recuosSemProgresso`, zerado após avançar 500 mm ou mudar de fase), prioriza quem ainda não tentou no travamento atual, dá preferência a folga boa (>= 1500 mm) e a membros do ciclo (`noCiclo`), desempata por LRU (`seqRecuo`), escala o recuo até 6000 mm quando um mesmo robô precisa tentar de novo, e não bloqueia o resolvedor quando outro robô está apenas em `pausaRecuo`.*

## Resultados medidos (20000 s por corrida, limite de 90 s parado, 0 colisões)

Estado final com as correções 1 a 5:

| Conjunto | Resultado |
|---|---|
| 20 valores de `dt` sem jitter (0,01 a 0,3) | **40 de 40** corridas limpas (2 layouts por `dt`: `cross_aisle` e `aisles`), 0 colisões |
| 7 valores de `dt` com jitter (0,016 a 0,267) | **14 de 14** corridas limpas, 0 colisões |

Medições anteriores (para referência):

| Conjunto | Resultado |
|---|---|
| Código original (HEAD), 8 corridas (2 layouts × 4 `dt`), 3000 s, limite de 20 s | 8 de 8 falharam (inclui filas longas, não só deadlock) |
| Código original (HEAD), mesmas 8 corridas, 6000 s, limite de 60 s | 1 de 8 falhou (`cross_aisle`, `dt`=0,05, t≈2658) |
| Só com a correção 1, 26 corridas, 12000 s, limite de 90 s | 3 de 26 falharam |
| Correções 1 a 4 (antes da correção 5), 20 `dt` sem jitter + 7 `dt` com jitter | 39 de 40 e 13 de 14 limpas |

O limite de 90 s é o que separa fila de deadlock.

## Tentativa que regrediu (descartada)

Três mudanças juntas:

- Escolher o recuo que "libera quem espera", avaliando uma pose hipotética do robô recuado contra a frente de quem espera.
- Segurar o robô recuado até o beneficiado andar 2,5 m (limite 12 s).
- Subir o recuo máximo de 3 m para 6 m.

Resolveu o caso do `dt`=0,05 com jitter, mas piorou o resto: 15 de 40 corridas sem jitter e 3 de 14 com jitter falharam, contra 1 e 1 antes. Revertida.

Dentro dessa tentativa havia um achado correto que vale guardar: a pose hipotética usava o *heading atual* do robô (vertical, na parada de coleta), mas ao recuar ele gira para a direção do trecho (horizontal), que ocupa mais espaço em x (756 mm contra 558 mm). Isso fazia a checagem dizer "livre" quando o corpo real ainda bloqueava. Se essa ideia voltar, a pose hipotética deve usar a direção do trecho no ponto de recuo.

Não isolei qual das três mudanças causou a regressão, porque foram medidas juntas.

## Lições

- Mudar várias coisas por vez escondeu qual ajuste ajudava. Testar **uma variante por vez** contra o mesmo conjunto de `dt`.
- O sweep completo é lento (~30 min em série). Rodar um processo por `dt` em paralelo (12 núcleos) reduz para poucos minutos.
- Corrigir um ciclo pode expor outro defeito latente (a correção 3 expôs a 4). Convém rodar o conjunto inteiro de `dt` depois de cada mudança.
- O problema de fundo é que as regras de ceder (mesmo sentido = esperar, id menor = passa, barreira ≤ 600 mm = ambos esperam) misturam critérios, então surgem ciclos. O resolvedor por recuo é um remendo; uma ordem de prioridade única eliminaria os ciclos, mas é uma mudança maior.

## Teste de regressão

A suíte permanente em `visual/test/frota-sem-deadlock.test.ts` cobre `cross_aisle` com `dt` = 0,03, 0,04, 0,07 e `dt` = 0,05 com jitter, exigindo 0 colisões e tempo máximo sem progresso < 90 s.
