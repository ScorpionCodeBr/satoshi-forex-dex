> **Snapshot arquivado (2026-12-17).** Este é o antigo
> `DECISIONS_PENDING.pt-BR.md` longo: as grades de evidência e a
> narrativa de implementação por trás de decisões já decididas nas
> seções 5 e 8-19 de `DECISIONS.md`. Nada abaixo é lista aberta. A
> lista aberta curta atual é `../DECISIONS_PENDING.pt-BR.md`; os
> itens decididos estão em `../DECISIONS.md`; as fatias de trabalho,
> em `../V1_RULER.pt-BR.md`.

# Parâmetros da pool da Fase 2 — decisões 1–4 e a divisão de reservas decididas

Estado: **as decisões 1–3 foram decididas pelo conselho
em 2026-12-16, por delegação do dono do projeto, e
revistas no mesmo dia por ordem dele de repensar do
zero; o registro atual, os votos, os dissensos e os
gatilhos de reabertura estão na seção 8 do DECISIONS.md**
(a seção 7 é a primeira decisão, mantida como histórico).
Resultados atuais, para par major: **A = 25**, **faixa
CL de 50 bp, escalada pela volatilidade do par na
gênese** (faixa = clamp(25, 50*(vol/8%)², 200) bp;
A = 10 acima de 11% de vol), **divisão de taxas 80/20/0
LP/seguro/protocolo até o fundo de seguro atingir a meta
de 5%**, quando a divisão reabre. Os padrões de gênese,
a regra de volatilidade e a contabilidade da divisão
estão implementados em `prototype/amm.py`,
`prototype/bound_amm.py`, `prototype/composed.py` e
`prototype/insurance.py`. A evidência da revisão é a
seção "Pool re-examination" do `simulate.py` (pool
composta, centro velho); a grade abaixo é a evidência do
primeiro conselho. **A divisão de reservas entre as
sub-pools — o gatilho de reabertura nº 1 da seção 8 —
foi decidida pelo conselho no mesmo dia: CL 50% /
stableswap 50% das reservas de gênese por moeda
(DECISIONS.md seção 9**, votos 2-1-1, risco dissentindo
por 40% e custo do usuário por 60%), implementada como
`amm.GENESIS_CL_RESERVE_SHARE_PERCENT` e
`amm.genesis_reserves()` sobre a evidência da
"Reserve-split sweep" do `simulate.py`; uma divisão
explícita de quem chama continua valendo e replayando
como si mesma.
**A decisão 4 (swaps durante o circuit breaker) foi
delegada pelo dono em 2026-12-16 e decidida pelo
conselho no mesmo dia: pausar até uma recentragem de
nível de estresse, com depósitos LP pausando junto
(DECISIONS.md seção 10**, votos 3-1, risco dissentindo
pela pausa da hora cheia), implementada em
`prototype/bound_amm.py`, `prototype/router.py` e
`prototype/composed.py`. O
material abaixo fica como a evidência sobre a qual o
conselho votou. Preparado em 2026-12-16 para o dono do
projeto. Todos os números das
tabelas abaixo são impressos pela seção "Decision grid" de
`simulate.py` (SATEUR/SATUSD, pool de US$ 1,000,000,
equilibrada, taxa do oráculo 1.08 USD/EUR, slippage bruto
da taxa de swap de 5 bp salvo quando a linha diz o
contrário); nenhum foi digitado de outra fonte. Cada
desenho é precificado isolado sobre os US$ 1M inteiros — a
divisão das reservas da pool híbrida entre as duas
sub-pools fazia parte da mesma decisão aberta de gênese
(desde então decidida: 50/50, DECISIONS.md seção 9),
então estes são números de comparação, não uma alocação
de gênese. As recomendações estão rotuladas como
recomendações; onde o conselho decidiu diferente, o
registro é a seção 7 do DECISIONS.md.

## Já decidido (não reaberto aqui)

- **AMM híbrida** (WHITEPAPER.md seção 4.5): liquidez
  concentrada (CL) recentrada pelo oráculo como caminho
  principal de execução, uma pool stableswap estilo the stableswap design
  como reserva para trades maiores que a faixa CL, e o
  caminho mint/redeem como última retaguarda.
- **Taxa de swap de 5 bp** (0.05%, WHITEPAPER.md seção
  4.2), tirada da saída bruta.
- **Renda do fundo de seguro**: 50% das taxas de
  mint/redeem mais 20% da taxa de estabilidade, rumo a
  uma meta de 5% do suprimento. Os outros 50% das taxas
  de mint/redeem são alocados pela decisão 3 abaixo
  (80/20/0, DECISIONS.md seção 8).
- **Taxa de protocolo de rolagem de 1 bp** do colateral
  sucessor por lado, paga pelo lado do usuário, no máximo
  uma vez a cada 7 dias por linhagem de cofre, dividida
  com piso de 50% para o fundo de seguro e o resto para o
  keeper que executou (DECISIONS.md seção 5).

## Decisão 1 — amplificação A da stableswap (decidido, revisto: A = 25)

A perna stableswap é a reserva, não o caminho principal.
A maior cota mais perto da taxa do oráculo nos trades
normais, e paga mais perto do valor do oráculo a um
vendedor unilateral que drena a pool — o subsídio de
drenagem. O fluxo tóxico abaixo é uma venda única de
EUR 400,000 na pool equilibrada; "extraído" é o USD pago
e "falta" é a distância até o valor dessa venda pelo
oráculo.

| A | slip EUR 10k (bp) | slip EUR 100k (bp) | slip EUR 250k (bp) | extraído (US$) | falta (US$) | % do oráculo | USD restante |
|---|---|---|---|---|---|---|---|
| 25 | 4.24 | 44.13 | 143.78 | 411,642 | 20,358 | 95.29 | 88,358 |
| 50 | 2.14 | 22.36 | 73.98 | 420,194 | 11,806 | 97.27 | 79,806 |
| 100 | 1.08 | 11.25 | 37.54 | 425,499 | 6,501 | 98.50 | 74,501 |
| 250 | 0.43 | 4.52 | 15.15 | 429,211 | 2,789 | 99.35 | 70,789 |
| 500 | 0.22 | 2.26 | 7.60 | 430,568 | 1,432 | 99.67 | 69,432 |
| 1000 | 0.11 | 1.13 | 3.81 | 431,274 | 726 | 99.83 | 68,726 |

Referência externa: a documentação da the stableswap design descreve A
alto (500–10,000) como justo perto do peg, com queda
brusca longe dele, e A baixo (10–100) como uma curva
gradual (the stableswap design documentation).
Aquelas pools defendem um peg entre dois tokens que devem
valer o mesmo; esta pool precifica uma taxa de câmbio que
se move de verdade e recentra num oráculo, então um
centro velho ou errado é exatamente o estado em que um A
alto mais paga.

**Recomendação (não é decisão): A = 100.** É o primeiro
valor da grade cujo slippage em EUR 100,000 mais a taxa
de 5 bp vence a retaguarda mint/redeem de 20 bp, então a
reserva é de fato utilizável nesse tamanho; A = 50
(22.36 bp antes da taxa) já perde para a retaguarda. Ir
além compra pouco onde importa e paga mais ao vendedor
tóxico: A = 100 → A = 1000 economiza 0.97 bp em
EUR 10,000 e 10.12 bp em EUR 100,000, e paga US$ 5,775 a
mais a um vendedor tóxico de EUR 400,000. Fluxo normal é
trabalho da perna CL; o trabalho da perna stableswap é
transbordamento sem subsídio de drenagem, e A = 100 é
onde essas duas leituras se cruzam.

## Decisão 2 — faixa CL, meia-largura em bp (decidido, revisto: 50 bp, escalada por vol)

A faixa é [centro/(1+r), centro*(1+r)] com
r = bps/10000, como em `prototype/amm.py`. Um erro do
oráculo igual à meia-largura põe o preço verdadeiro na
borda da faixa — a pool fica de um lado só e esgotada
naquela direção; metade desse erro já descentra a pool
por metade da faixa. A parada por divergência do cruzado
é 0.5% (50 bp): "margem até a parada" é 50 bp menos a
faixa, então margem positiva significa que a borda da
faixa é atingida esse tanto de bp antes de a parada poder
disparar, e margem negativa significa que a parada
dispara antes, dentro da faixa. **Correção (2026-12-16,
revisão adversarial, DECISIONS.md seção 7): as colunas de
margem até a parada comparam grandezas diferentes.** A
parada de 50 bp mede divergência entre fontes do oráculo,
não erro do centro contra o preço verdadeiro — um
movimento genuíno de 50 bp com as fontes concordando não
dispara parada nenhuma, e uma divergência de fontes de
50 bp com o centro correto dispara. As colunas ficam como
evidência impressa, mas "metade da banda da parada" está
aposentado como justificativa e não deve ser citado.

| faixa (bp) | slip EUR 10k (bp) | slip EUR 100k (bp) | preenchimento máx. (EUR) | preenchimento máx. (US$) | borda inferior (bp) | borda superior (bp) | borda % da parada | margem até a parada (bp) |
|---|---|---|---|---|---|---|---|---|
| 5 | 0.05 | 0.54 | 463,079 | 500,125 | 5.00 | 5.00 | 10 | 45 |
| 10 | 0.11 | 1.08 | 463,194 | 500,250 | 9.99 | 10.00 | 20 | 40 |
| 25 | 0.27 | 2.69 | 463,541 | 500,625 | 24.94 | 25.00 | 50 | 25 |
| 50 | 0.54 | 5.38 | 464,119 | 501,248 | 49.75 | 50.00 | 100 | 0 |
| 100 | 1.07 | 10.71 | 465,272 | 502,494 | 99.01 | 100.00 | 200 | -50 |

O erro do oráculo que descentra cada faixa por metade
dela mesma: faixa de 5 bp → 2.50 bp, faixa de 10 bp →
5.00 bp, faixa de 25 bp → 12.50 bp, faixa de 50 bp →
25.00 bp, faixa de 100 bp → 50.00 bp; o erro que esgota
cada faixa é a própria faixa, nas bordas da tabela.

A capacidade quase não se move com a faixa — a pool
guarda os mesmos US$ 500,000 de cada lado de qualquer
jeito, então concentração compra preço, não tamanho. O
que a faixa troca de verdade é slippage contra quanto
erro do oráculo ou atraso do centro a pool absorve antes
de ficar de um lado só.

**Recomendação (não é decisão): 25 bp.** Em EUR 100,000
o slippage dela (2.69 bp) continua bem abaixo da taxa de
5 bp, então a taxa, e não a faixa, é o custo principal do
usuário; e ela tolera um erro de oráculo de 25 bp —
metade da banda de parada — antes do esgotamento, onde a
faixa de 10 bp do shoot-out esgota em 10 bp, só 20% da
banda de parada. Alargar 10 bp → 25 bp custa 1.62 bp a
mais de slippage em EUR 100,000 e multiplica a tolerância
a erro do oráculo por 2.5x. Em 50 bp a borda da faixa e a
parada coincidem, então a pool pode ficar totalmente de
um lado só antes de qualquer parada; em 100 bp o
slippage em EUR 100,000 (10.71 bp) sozinho passa da taxa
de swap e a parada dispara na metade da faixa,
desperdiçando a outra metade.

## Decisão 3 — divisão de taxas (decidido, revisto: 80/20/0 até a meta do fundo)

Uma pergunta de divisão cobre duas pilhas de taxas: a
taxa de swap de 5 bp e os 50% sem destinação das taxas
de mint/redeem (5 bp de cada mint e 5 bp de cada redeem).
A parte do LP é o primeiro número de cada divisão.
Premissas impressas pela grade: TVL da pool
US$ 1,000,000, suprimento US$ 1,000,000, meta do seguro
de 5% do suprimento = US$ 50,000. Anos até a meta conta
só a parte do seguro vinda da taxa de swap — exclui a
renda do seguro já decidida (50% das taxas de
mint/redeem, 20% da taxa de estabilidade, metade da taxa
de rolagem), então é um teto do tempo, não uma previsão.
O APR do LP é bruto, antes de perdas com fluxo tóxico e
custos de recentragem.

Volume anual de swaps de 10x o TVL = US$ 10,000,000;
pilha de taxas de 5 bp = US$ 5,000/ano:

| LP/seguro/protocolo | LP (US$/ano) | APR do LP | seguro (US$/ano) | anos até a meta | protocolo (US$/ano) |
|---|---|---|---|---|---|
| 100/0/0 | 5,000 | 0.50% | 0 | nunca | 0 |
| 70/20/10 | 3,500 | 0.35% | 1,000 | 50.00 | 500 |
| 50/30/20 | 2,500 | 0.25% | 1,500 | 33.33 | 1,000 |
| 50/50/0 | 2,500 | 0.25% | 2,500 | 20.00 | 0 |

Volume anual de swaps de 50x o TVL = US$ 50,000,000;
pilha de taxas de 5 bp = US$ 25,000/ano:

| LP/seguro/protocolo | LP (US$/ano) | APR do LP | seguro (US$/ano) | anos até a meta | protocolo (US$/ano) |
|---|---|---|---|---|---|
| 100/0/0 | 25,000 | 2.50% | 0 | nunca | 0 |
| 70/20/10 | 17,500 | 1.75% | 5,000 | 10.00 | 2,500 |
| 50/30/20 | 12,500 | 1.25% | 7,500 | 6.67 | 5,000 |
| 50/50/0 | 12,500 | 1.25% | 12,500 | 4.00 | 0 |

Volume anual de swaps de 200x o TVL = US$ 200,000,000;
pilha de taxas de 5 bp = US$ 100,000/ano:

| LP/seguro/protocolo | LP (US$/ano) | APR do LP | seguro (US$/ano) | anos até a meta | protocolo (US$/ano) |
|---|---|---|---|---|---|
| 100/0/0 | 100,000 | 10.00% | 0 | nunca | 0 |
| 70/20/10 | 70,000 | 7.00% | 20,000 | 2.50 | 10,000 |
| 50/30/20 | 50,000 | 5.00% | 30,000 | 1.67 | 20,000 |
| 50/50/0 | 50,000 | 5.00% | 50,000 | 1.00 | 0 |

A metade sem destinação de mint/redeem, num exemplo
ilustrativo de US$ 10,000,000 de mints mais
US$ 10,000,000 de redeems por ano (10x o suprimento para
cada lado), é US$ 10,000/ano para dividir do mesmo jeito:
100/0/0 dá LP US$ 10,000, seguro US$ 0, protocolo US$ 0;
70/20/10 dá LP US$ 7,000, seguro US$ 2,000, protocolo
US$ 1,000; 50/30/20 dá LP US$ 5,000, seguro US$ 3,000,
protocolo US$ 2,000; 50/50/0 dá LP US$ 5,000, seguro
US$ 5,000, protocolo US$ 0.

Referência externa: as pools Stableswap-NG da the stableswap design
fixam no código uma parte de admin de 50% das taxas de
negociação. A opção mais próxima aqui no que tira do LP
é 50/50/0, mas a metade que não é do LP iria para o
fundo de seguro, não para um admin do protocolo; todas
as opções acima tiram menos dos LPs que esse precedente,
exceto as duas linhas de LP de 50%, que empatam com ele.

**Recomendação (não é decisão): 70/20/10 para as duas
pilhas de taxas.** Com volume baixo nenhuma divisão torna
o APR do LP atraente (0.50% mesmo em 100/0/0 sob volume
de 10x), então a divisão não conserta um problema de
volume e não deve sacrificar a parte do LP tentando; com
volume de 50x, 70/20/10 paga aos LPs 1.75% de APR e
ainda acrescenta US$ 5,000/ano ao seguro só dos swaps,
por cima da renda já decidida dele, e dá ao protocolo
modestos US$ 2,500/ano. A divisão 100/0/0 nunca alimenta
o seguro pelos swaps e deixa o protocolo sem nada; as
linhas de LP de 50% cortam pela metade o incentivo do LP
para acelerar um fundo que já tem três rendas decididas.
Se o volume de lançamento se mostrar na ponta de 200x, a
mesma divisão pode ser revista com números reais antes
de qualquer valor estar em risco.

## Decisão 4 (menor) — swaps durante o circuit breaker (decidido: pausar até recentragem de estresse)

O breaker (movimento do BTC maior que 20% em 1 hora)
pausa a emissão por 1 hora e exige 6 de 7 assinaturas
para liquidação (WHITEPAPER.md seção 5). O whitepaper
não diz nada sobre swaps na AMM. As opções abaixo são o
material sobre o qual o conselho votou; a decisão, os
votos, o dissenso e os gatilhos de reabertura estão na
seção 10 do DECISIONS.md. Opções:

- **Continuar no último centro.** Os swaps seguem
  disponíveis exatamente quando os usuários mais querem
  sair, mas o centro está velho por construção, a emissão
  — metade da arbitragem mint/redeem que limita o desvio
  da pool — está pausada, e a coluna do subsídio de
  drenagem da decisão 1 é a forma do que um vendedor
  rápido tira dos LPs nesse estado.
- **Pausar os swaps pela hora do breaker.** Os LPs ficam
  protegidos enquanto não dá para confiar no centro; os
  usuários perdem o caminho da pool por essa hora e
  mantêm liquidação/resgate sob o nível elevado.
- **Pausar até uma recentragem de nível de estresse.** Os
  swaps voltam assim que uma rodada `amm_rate` de 6 de 7
  recentra a pool — a AMM vinculada já exige o nível de
  estresse para recentrar durante um breaker —, então a
  pausa dura só enquanto dura o centro velho.

**Recomendação (adotada pelo conselho, DECISIONS.md
seção 10): pausar até uma recentragem de nível de
estresse.** Isso amarra a pausa ao defeito de verdade
(um centro que ninguém assina no nível normal), e não ao
relógio, e reaproveita a regra de nível já implementada
para a recentragem. Depósitos LP pausam pelo mesmo
gate; saque e reivindicações de taxas nunca pausam.

## O que continua aberto

As decisões 1–4 e a divisão de reservas entre as
sub-pools estão decididas e implementadas como padrões
de gênese, contabilidade da divisão e o gate de pausa
do breaker (DECISIONS.md seções 8–10); a emulação, o
roteador e as rolagens WP6 na cadeia (devidas nos
vencimentos de 2026-12-22) não são afetados. A, a faixa, a divisão de
reservas e a divisão de taxas reabrem juntos com lag do
centro / LVR / volume medidos (revisão obrigatória a
US$ 250k de TVL ou seis meses, seção 8, gatilho 2); o
o pagamento das reivindicações do LP agora está
desenhado e implementado (`amm.py` `claim_lp_fees`:
accrual da fatia do LP por fee-per-share, liquidação no
depósito/saque, claim depois da saída total; nenhuma
economia nova -- a divisão é a seção 8), exposto pela
camada bound (`bound_amm.py` `claim_lp_fees`) e pelo
keeper composto (`composed.py` `claim_pool_lp_fees`),
registrado por espelho/fatia de modo que um claim em
bypass falha no replay, e deliberadamente não pelo
router (nenhuma rota para escolher); o pagamento do
claim do seguro agora também está desenhado e
implementado (`amm.py` `claim_insurance_fees`: seguro
acumulado da divisão em aberto pago em espécie por
moeda, quem chama não recebe nada então nenhuma
autorização de quem chama é inventada nem necessária,
claims zero/segundo recusam inteiros), exposto pela
camada bound (`bound_amm.py` `claim_insurance_fees`) e
pelo keeper composto (`composed.py`
`claim_pool_insurance_fees`), registrado por
espelho/fatia de modo que um claim em bypass falha no
replay, e deliberadamente não pelo router (nenhuma rota
para escolher), sem gate de breaker no claim (recusar
prenderia taxas do fundo; a pausa de swaps/depósitos é a
decisão 4, DECISIONS.md seção 10). Creditar esse pagamento em espécie agora
também está desenhado e implementado (`credit_in_kind` do
`insurance.py`: um livro-razão em centavos por moeda
segregado do fundo em sats, conservação exata, créditos
zero/negativos/malformados/desconhecidos recusam
inteiros; o `claim_pool_insurance_fees` do `composed.py`
credita cada pagamento positivo atomicamente na mesma
fatia do journal, com o replay exigindo creditado ==
pago por moeda e journals legados anteriores ao crédito
carregando sem mudanças). Sacar contra esse saldo em
espécie agora está decidido e implementado pela seção
19 do DECISIONS.md (abaixo): o `draw_in_kind` nomeia
só uma obrigação de gap registrada no journal, paga o
resíduo não coberto em centavos ao p1 atestado depois
do saque em sats, parcialmente para o escrow de
liquidação de holders, tiro único; creditado == saldo
+ sacado por moeda e um saque em bypass falha no
replay do composed). A fatia do seguro da
metade sem destinação das taxas de mint/redeem agora
também pode ser reivindicada para o próprio fundo
(`claim_unallocated_insurance` do `insurance.py`, exposto
pelo `composed.py` registrado por fatia como o `draw`: a
divisão decidida 80/20/0 da metade sem destinação
acumulada já creditada menos o total já reivindicado,
sats dos dois lados e o fundo como destinatário, e
quem chama não recebe nada (quem dispara em produção,
em que cadência e pagamento, está decidido na seção 17
do DECISIONS.md, abaixo); claims de moeda
desconhecida e com nada a reivindicar recusam inteiros,
um claim em bypass falha no replay do composed, e o
claim não trava na meta de 5% -- reabrir a divisão na
meta é governança). O resto do keeper da taxa de
rolagem decidida de 1 bp agora também pode ser
reivindicado para fora do accrual por keeper que
executou (`claim_keeper_fees` do `insurance.py`,
exposto pelo `composed.py` registrado por fatia como o
`draw`: rolagem e step registram um `keeper_id`
opcional -- None ou uma string não vazia, qualquer
outra coisa recusando inteira antes de qualquer
accrual, registro ou journal -- e o resto credita o
bucket desse keeper, com nenhuma identidade (toda
entrada de journal anterior à atribuição incluída,
carregando inalterada) contando como não atribuído; um
claim move todo o resto acumulado de um bucket para o
seu livro-razão de pagos e para o `keeper_paid_sats`
acumulado, creditado == reivindicável + pago por bucket
e por moeda, os buckets mais o não atribuído somando
exatamente os totais coletivos, e não nomear keeper
reivindica só o bucket não atribuído -- não existe
varredura coletiva do accrual atribuído, então o
comportamento anterior à atribuição é preservado
exatamente onde ele se aplicava. Quem chama não recebe
nada e não existe argumento de valor, então nenhum
claim parcial existe (disparo, prova do beneficiário
e cadência consultiva são a seção 17 do DECISIONS.md,
abaixo); claims de moeda desconhecida, identidade
malformada e com nada a reivindicar recusam inteiros,
uma identidade de keeper ou valor forjado falha no
replay mesmo com hashes recalculados, e um claim em
bypass falha no replay do composed. Creditado/
reivindicável/pago por keeper e os ids de keeper
conhecidos são accessors públicos de reporting
(`keeper_*_sats_for`, `keeper_ids`, espelhados pelo
`composed.py` via `_report`). A identidade é uma
afirmação registrada de quem chama, não autenticada
aqui: quem pode disparar o claim de um keeper, o que
prova o beneficiário e em que cadência estão decididos
na seção 17 do DECISIONS.md, abaixo). O resto do
hedge provider da taxa de estabilidade paga agora
também pode ser reivindicado para fora do accrual por
hedge provider (`claim_hp_fees` do `insurance.py`,
exposto pelo `composed.py` registrado por fatia como o
`draw`: o redeem e um swap de backstop registram um
`hp_id` opcional -- None ou uma string não vazia,
qualquer outra coisa recusando inteira antes de
qualquer accrual, registro ou journal -- e o resto
credita o bucket desse hedge provider, sem identidade
(toda entrada de journal anterior à atribuição
incluída, carregando inalterada) contando como não
atribuído; um claim move todo o resto acumulado de um
bucket para o seu livro-razão de pagos e o
`hp_paid_sats` acumulado, creditado == reivindicável +
pago por bucket e por moeda, os buckets mais o não
atribuído somando exatamente os totais coletivos, e não
nomear hedge provider reivindica só o bucket não
atribuído -- sem varredura coletiva do accrual
atribuído, então o comportamento anterior à atribuição
é preservado exatamente onde ele se aplicava. Quem
chama não recebe nada e não existe argumento de valor,
então nenhum claim parcial existe (disparo, prova do beneficiário
e cadência consultiva são a seção 17 do DECISIONS.md,
abaixo); claims de moeda desconhecida,
identidade malformada e com nada a reivindicar recusam
inteiros, uma identidade de hedge provider ou valor
forjado falha no replay mesmo com hashes recalculados,
e um claim em bypass falha no replay do composed.
Creditado/reivindicável/pago por hedge provider e os
ids de hedge provider conhecidos são accessors públicos
de reporting (`hp_*_sats_for`, `hp_ids`, espelhados
pelo `composed.py` via `_report`). A identidade é uma
afirmação registrada de quem chama, não autenticada
aqui: quem pode disparar o claim de um hedge provider,
o que prova o beneficiário e em que cadência estão
decididos na seção 17 do DECISIONS.md, abaixo). A
fatia do LP da metade sem destinação
das taxas de mint/redeem agora também é atribuída a
detentores individuais da pool e reivindicável por
detentor (DECISIONS.md seção 13, conselho interno
2026-12-16, 3-0: um acumulador fee-per-share em sats
só no `composed.py` -- o `insurance.py` não aprende
shares, o `amm.py` não aprende sats -- credita cada
detentor conhecido no evento de mint/redeem, direto ou
perna do backstop, sobre o total de shares com a
gênese travada stranded; incrementos pré-pool/fora do
par vão para um bucket exato não atribuído, nunca
retro-atribuídos; depósito/saque liquidam antes de
ajustar a dívida de recompensa, então um depositante
tardio ganha zero do passado e um detentor que saiu
mantém o claim; snapshot no claim -- um depósito
flash de 9x a pool capturando 90% da fatia acumulada
de US$ 8.000/ano no cenário da seção 8, LPs que
saíram com 0 -- e coletivo até o rollup -- APR de LP
realizado de 2,00% de 2,80%, prêmio just-in-time
crescendo -- foram rejeitados, e wash mint/redeem
paga 20 bp para recapturar no máximo 8 bp. O
`claim_unallocated_lp_for(holder, currency)`
reivindica todo o reivindicável do detentor pelo
claim parcial interno do `insurance.py` no shape de
journal inalterado, registrado por fatia; quem chama
não recebe sats, o reivindicável se move para o
livro-razão de pagos do detentor, e a identidade é
uma afirmação de quem chama até identidade
autenticada/rollup. O coletivo
`claim_unallocated_lp(currency)` é restrito só ao
bucket exato não atribuído -- nunca reivindicável de
detentor, nunca o resíduo gênese-travada/poeira do
índice, que ainda pode se atribuir em fluxo futuro e
fica stranded; sem pool aberta, o bucket é toda a
fatia em aberto e o claim coletivo legado fica
inalterado. Conservação por moeda: alocação == pago
a detentores + reivindicável de detentores + não
atribuído + pago coletivo. Claims de detentor
desconhecido/malformado, moeda desconhecida e com
nada a reivindicar recusam inteiros, e um claim
forjado ou em bypass falha no replay do composed
mesmo com hashes recalculados). Dimensionar esse saldo em espécie contra a
oferta agora também está desenhado e implementado só
como reporting (`in_kind_coverage_bps` do
`insurance.py` -- centavos contra centavos da mesma
moeda, nenhum preço necessário -- e o hipotético
`coverage_bps_including_in_kind`, espelhados pelo
`composed.py` via `_report`; nenhum dos dois trava
qualquer transição, claim, saque ou meta, e o
`coverage_bps` continua excluindo o saldo em espécie).
Os totais acumulados creditados por trás desses claims
agora também são públicos só como reporting
(`keeper_credited_sats`, `hp_credited_sats`,
`unallocated_credited_sats` e
`unallocated_insurance_claimed_sats` do `insurance.py`,
espelhados pelo `composed.py` via `_report`: creditado
== reivindicável + pago por moeda, e para a metade sem
destinação creditado == saldo + seguro reivindicado +
LP pago, então a conservação é auditável de fora sem o
dict bruto de saldos; nenhuma transição, claim, saque
ou trava os usa, e nenhuma cadência ou autorização é
inventada ou implicada). O histórico
acumulado de shortfall do fundo por trás do
`draw_count` agora também é público só como reporting
(`drawn_sats`, `uncovered_sats` e
`stability_unpaid_sats` do `insurance.py`, espelhados
pelo `composed.py` via `_report`: drawn + uncovered ==
a soma de todos os shortfalls de `draw()` por moeda,
sendo o total não coberto o valor registrado do
haircut pro-rata (cuja alocação por holder agora está
decidida e é calculada só como reporting, DECISIONS.md
seção 18, abaixo), e a estabilidade não paga o
acumulado de payable menos pago nas liquidações de
redeem/gap -- nunca uma obrigação sacável (seção 19);
nenhuma transição, claim, saque ou trava os usa). Quanto do LP outstanding do
pool é reivindicável por holders conhecidos agora
também é público só como reporting (`lp_claimable_total`
do `amm.py`, somado sobre todo holder conhecido,
incluindo os que saíram e não aparecem mais no
`lp_holders`, e `lp_unattributed`, o resto do LP
outstanding -- a porção travada do genesis (stranded)
mais o arredondamento do acumulador ainda não
atribuído -- então `lp_outstanding ==
lp_claimable_total + lp_unattributed` por moeda,
espelhados pelo `bound_amm.py` e pelo `composed.py`
como `pool_lp_claimable_total()` /
`pool_lp_unattributed()`; nenhuma transição, claim ou
trava os usa, e nada redistribui ou varre o restante
não atribuído -- nenhuma política para a porção
travada stranded é decidida ou implicada).
O que continua fatias nomeadas posteriores:
um pagamento do protocolo só se um
orçamento de protocolo não zero for decidido (a fatia é
0% hoje, então não existe mecanismo de claim); (quem
dispara o claim do seguro em produção agora está
decidido, DECISIONS.md seção 16, conselho interno
2026-12-16, 3-0 em quem/pagamento/cadência e 2-1 contra
uma trava de enforcement, com dissenso do assento de
risco: qualquer um, sem permissão e sem pagamento --
sem bounty, sem recorte de fatia, quem chama continua
não recebendo nada -- o dever em produção pegando
carona no processo keeper de recentragem, verificado
quando ele avalia uma recentragem e pelo menos uma vez
ao dia, devido a 10.000 centavos quote de valor
reivindicável à taxa do centro registrada ou a um
acúmulo não reivindicado de 30 dias, julgado de forma
consultiva pelo `insurance_claim_policy.py` via
`insurance_claim_due` / `pool_insurance_claim_due` e
sem travar nada, então um claim abaixo do limiar em
qualquer idade, durante um breaker inclusive, continua
aplicando, e quem executa um `draw_in_kind` reivindica
antes se precisar; no cenário base a fatia acumula
cerca de US$ 19,18/dia, o limiar liga a cada 5,2 dias
para cerca de 70 claims/ano custando US$ 7-70/ano a
US$ 0,10-1,00 por claim, o atraso não custa cobertura
porque em espécie conta zero (seção 12), e spam se
autofinancia -- claims zerados recusam sem registrar
nada e cada centavo depois do primeiro precisa de
cerca de 5 centavos de fees de swap; reabertura na
revisão gate-2 da seção 8 com custo de transação,
latência do claim, uso do draw e crescimento do
journal medidos); e o disparo, a prova do beneficiário
e a cadência dos claims atribuídos agora também estão
decididos (DECISIONS.md seção 17, conselho interno
2026-12-16, 3-0: o resto de rolagem do keeper que
executou, o resto de estabilidade do hedge provider, a
fatia do detentor do LP sem destinação, o bounty do
keeper de recentragem e a fatia do seguro sem
destinação para o fundo são disparados sem permissão e
sem pagamento, só o bucket inteiro, quem chama não
controlando nem valor nem destino e não recebendo nada
-- nenhum bounty, que tiraria uma fatia do beneficiário
e convidaria farming; o beneficiário normalmente
dispara ele mesmo e arca com o custo da transação, e o
claim do seguro sem destinação pega carona sem
pagamento no processo do keeper de recentragem como na
seção 16, exceto que esses sats contam para a
cobertura depois de reivindicados. A autenticação
vincula a identidade ao destino de pagamento no rollup,
não ao disparo de cada claim: a identidade, no fundo, é
o destino/chave pública vinculado na primeira
creditação ou antes dela, registro/mudança exige
assinatura com separação de domínio da chave de
identidade mais prova de controle do novo destino, sob
mudança com timelock/dois passos e cancelamento, claims
durante a janela pagando o destino antigo; um claim de
produção sem vínculo recusa e continua reivindicável,
nunca movendo para o livro de pagos nem para quem
disparou, e buckets não atribuídos não têm beneficiário
e ficam até serem vinculados ou a governança decidir,
buckets legados de string ficando só no livro de pagos
até serem vinculados por uma credencial de ganho. Claim
assinado só pelo próprio foi rejeitado (chave quente,
aprisionamento por liveness/perda de chave, superfície
de replay/phishing, autentica quem vinculou a string,
não quem ganhou), assim como um mínimo imposto
(aprisiona poeira de saída/encerramento, sem idade
registrada, bypass por forja em formato legado); um
mínimo/opt-out definido pelo beneficiário é preferência
de produção permitida, não trava de protocolo. A
cadência é consultiva e não trava nada -- um claim
abaixo do limiar continua aplicando, journals/replay
inalterados: devido a 100.000 sats reivindicáveis para
os claims em sats (0,001 BTC, US$ 47,50-90 entre os
níveis de BTC do paper/do desenho, em torno dos US$ 50
da cadeira de economia, onde um custo de claim de US$
0,10-1,00 é 0,2-2%) ou 5.000 centavos da moeda de
cotação de valor no centro registrado para o keeper de
recentragem, ou numa idade máxima sem reivindicar de
30 dias -- 365 dias para o detentor do LP sem
destinação, porque um detentor de 0,1% acumula US$
8/ano na base e forçar claims mensais queima mais de
12% -- julgado pelo `attributed_claim_policy.py` via
`recentre_keeper_claim_due` /
`pool_recentre_keeper_claim_due` / `keeper_claim_due` /
`hp_claim_due` / `unallocated_insurance_claim_due` /
`unallocated_lp_claim_due_for`, idade como afirmação de
quem chama e zero nunca devido. Na base os
profissionais chegam a US$ 50 em 7,02 (keeper de
rolagem, US$ 2.600/ano) / 7,60 (hedge provider de 10%,
US$ 2.400/ano de US$ 24.000 no total) / 13,04 dias
(bucket de recentragem US$ 1.400/ano), mensais de US$
216,67 / US$ 200 / US$ 116,67 com um claim de US$ 1 a
0,46/0,50/0,86%; o seguro sem destinação acumula US$
2.000/ano (US$ 50 em 9,13 dias, 40 claims/ano, carona
US$ 4-40/ano). Limites honestos: o protótipo não pode
impor o vínculo de destino, então até o registro do
rollup existir os claims são movimentos de livro, não
pagamento, a identidade do evento de ganho continua uma
string afirmada por quem chama (superfície de
forja/squatting a montante), e o disparo sem permissão
pode forçar o momento; reabertura na revisão gate-2 da
seção 8 ou antes em dano por claim forçado, fraude de
destino, inchaço ou saldos inativos, limiar a 50-100x o
custo de transação medido. A atribuição em si continua
a seção 13; o fluxo que nunca usou a pool é pago aos
detentores da pool pela divisão da seção 8 como
decidida, com sua objeção registrada -- a seção 13
atribui, não re-decide).
A alocação do haircut por holder agora também está
decidida (DECISIONS.md seção 18, conselho interno
2026-12-16, 3-0 na regra, desempate por hash sobre
lexicográfico 2-1 com o dissenso da cadeira de
implementação registrado: os sats não cobertos de um
saque alocados por maior resto com soma exata sobre o
snapshot de holders do momento do evento -- pisos
`U * b_i // S`, o resíduo abaixo do número de holders
um sat para cada maior resto exato, desempate por maior
saldo e depois SHA256 crescente de
`f"{draw_seq}\0{holder_id}"` -- de modo que as
alocações somam exatamente U com cada holder a menos
de 1 sat do exato, sem mínimo nem isenção para holders
pequenos; o piso sozinho deixaria o resíduo sem
alocação (500 sats sobre 100.000 holders tem piso 0
alocado, e dividir escapa -- a 0,01 sat/centavo os
1.000 sats exatos de um holder de 100.000 centavos
viram piso 0 divididos em 10.000 x 10 centavos) e o
teto superalocaria 200x nesse exemplo, regressivo na
poeira. O snapshot é o saldo no evento de
shortfall/saque somando exatamente o supply daquele
saque, nunca reescalado -- um snapshot posterior vende
a perda a compradores desinformados e recompensa sair
primeiro -- e o valor é o descoberto explícito daquele
saque, nunca acima do total não coberto acumulado da
moeda, para haircuts passados nunca serem
retro-atribuídos. Só reporting: nenhum saldo se move,
nenhum lançamento no journal, nenhum débito (holders
têm centavos, não sats; imposição, se um dia existir,
via escala de resgate, nunca contada em dobro),
calculado por `allocate_haircut_sats` /
`haircut_allocation_sats` do `insurance.py`, espelhado
pelo `composed.py`, medição no `simulate.py`. Limites
honestos: o protótipo não pode impor nem comprometer
por hash o snapshot do momento do evento, e um
snapshot forjado redistribui o haircut inteiro -- por
isso nunca debitar sobre ele; o carry-forward
fracionário está adiado (precisa de estado no journal);
reabertura na revisão gate-2 da seção 8 ou antes se
débito/imposição for desenhado, existir registro
autenticado ou o carry fracionário for necessário).
A autorização e a prova de `draw` / `draw_in_kind`
agora também estão decididas (DECISIONS.md seção 19,
conselho interno 2026-12-16, 2-1 nos pontos
contestados com dissensos registrados: o evento de gap
registrado no journal autoriza, nunca uma pessoa --
gatilho permissionless e não pago, quem chama fornece
só a referência da obrigação, moeda/valor/destino
derivados do journal; a única obrigação sacável em
sats é o shortfall de peg do holder numa liquidação
de gap abaixo do piso do CET, devido =
ceil(queimado * 10^8 / p1), franquia first-loss do
holder de 50 bps, shortfall = max(0, devido -
colateral total - franquia); `stability_unpaid` não é
sacável (circular, garante renda do HP, fabricável);
o coberto paga no escrow de liquidação de holders por
moeda, nunca a quem chama, uso único, descoberto
final; `draw_in_kind` só depois do saque em sats, no
resíduo não coberto em centavos ao p1 atestado,
parcial, tiro único, sem conversão (a seção 12 fica);
lançamentos legados com valor asserido carregam só
como história exata antes do cutover monotônico, e a
API viva de valor asserido acabou. Implementado no
gap_settle do `engine.py`, no `insurance.py` e no
`composed.py` por fatia, medição no `simulate.py`:
vetor do conselho shortfall 4.875.000 sats, fundo na
meta de 5% cobre 1.250.000, descoberto 3.625.000;
supply de EUR 10M / fundo de EUR 500.000 cobre um gap
até -52,75% com a franquia, haircuts de 4,5% a -55% e
14,5% a -60%. Limites honestos: um print falso do
oráculo abaixo do piso fabrica uma obrigação, o
snapshot da seção 18 não é verificável então o escrow
é um livro-razão, não pagamento por holder, a
correlação do BTC torna obrigações simultâneas
prováveis, e obrigações fora do enum de gap não têm
caminho de saque por desenho).
A política de conversão/contagem em espécie agora está
decidida (DECISIONS.md seção 12, conselho interno
2026-12-16: centavos em espécie contam ZERO para
cobertura e para a meta de 500 bps e nunca são
convertidos para sats — risco wrong-way, são o token
da própria moeda segurada, e todo caminho de conversão
credita sats que ninguém pagou, extrai colateral de
cofre a preço de quem chama/oráculo durante um depeg,
ou queima supply que nenhum cofre possui; são gastos
só em espécie, na mesma moeda, via `draw_in_kind`.
Implementado como os acessores oficiais
`decided_coverage_bps` / `coverage_target_met` /
`coverage_shortfall_bps` / `in_kind_counted_cents` no
`insurance.py`, espelhados pelo `composed.py`, com a
medição wrong-way reproduzida no `simulate.py`; os
acessores hipotéticos de face continuam só reporting.
Quem autoriza um `draw_in_kind` e qual obrigação ele
paga estão decididos na seção 19: o resíduo não
coberto de uma obrigação de gap registrada, depois do
saque em sats).
A janela do amm_rate agora está
implementada como especificado (o TWAP de 5 minutos da
seção 5 do whitepaper, exigido para o propósito
`amm_rate` no attestation_v2, em calma ou estresse,
enquanto liquidação/rolagem/mint mantêm a regra de
1 hora / 15 minutos em estresse). A cadência de
recentragem agora está decidida (DECISIONS.md seção 11,
conselho interno 2026-12-16: gatilho soft
clamp(50% da meia-largura CL, 15, 50) bps — 25 bps no
gênesis — idade máxima do centro de 24 h, intervalo
mínimo de 30 min, guarda fees-vs-custo só no gatilho
soft, hard override em min(50, 75% da meia-largura) bps
e, durante breakers, só booking stress-tier;
implementada como o juiz puro
`prototype/recentre_policy.py`, com a medição GBM
reproduzida em `simulate.py`, ligada ao caminho
do keeper como julgamento consultivo —
`BoundAmm.recentre_due()`, espelhado como
`ComposedKeeper.pool_recentre_due()`, deriva o centro,
a meia-largura, a idade do centro e o flag de booking
durante breaker da própria pool e não registra nada em
livro-razão). A imposição da cadência agora também
está decidida e implementada (DECISIONS.md seção 15,
conselho interno 2026-12-16, opção B parcial
antiabuso 3-0, escopo 2-1: `BoundAmm.recentre()`
recusa antes do booking, com o round não queimado e
nada registrado, uma recentragem `breaker_hold` ou
uma ordinária dentro do intervalo mínimo de 30 minutos
abaixo do limiar hard min(50 bps, 75% da
meia-largura); razões devidas pagam pela seção 14, e
`not_due` / `deferred_fees` no intervalo ou depois
dele aplicam pagando 0, preservando o autosserviço do
LP; o replay rejulga entradas no formato atual,
entradas legadas isentas; imposição total e nenhuma
imposição foram ambas rejeitadas, reabertura na
revisão gate-2 da seção 8).
Quem paga aquele keeper agora também está decidido
(DECISIONS.md seção 14, conselho interno 2026-12-16,
unânime: o LP paga, por um bucket pré-financiado
recortado no accrual da fatia do LP das fees de swap
-- termos de gênesis, padrão 5% da fatia do LP e teto
de bounty de 200 centavos da moeda de cotação -- pago
só numa recentragem devida julgada na camada bound a
partir de entradas registradas, o excesso ficando no
bucket como reserva de breaker porque as fees de swap
são zero durante um breaker; a divisão de fees 80/20/0
está inalterada, o recorte fica dentro da fatia do LP
e a linha do tempo do seguro não é tocada.
Implementado em `amm.py`/`bound_amm.py`/`composed.py`
com a medição em `simulate.py`). Autenticar a
identidade do keeper e autorizar a cadência do claim
do keeper estão decididos na seção 17 acima (vínculo
de destino no rollup; cadência consultiva, sem trava);
a própria imposição da cadência está decidida e
implementada (seção 15 acima). A escada
de teto de oferta por moeda da Fase 4 (ROADMAP.md Fases
3-4) agora também está desenhada e implementada
localmente (`prototype/cap_ladder.py`) e ligada de
forma opt-in ao caminho de mint composto (2026-12-16:
uma escada de início limpo entregue ao keeper barra o
mint e a perna de mint do backstop com base em valores
equivalentes em USD fornecidos por quem chama,
registrados e re-julgados no replay; código de
protótipo, não o teto imutável de mainnet da Fase 3,
cujas auditorias e mainnet continuam futuras e
dependentes do dono): suas escolhas de desenho
rotuladas -- "6 meses" como metade de um ano de 365
dias, relógio limpo reiniciando no post-mortem, um nível
por promoção, sem rebaixamento -- são escolhas de
implementação reabribíveis registradas no módulo, sem
esperar ninguém. Nada aqui
está esperando o dono do projeto hoje.

## Limites honestos deste material

Desenhos isolados numa pool ilustrativa (a divisão de
reservas da híbrida em si é a varredura da seção 9, com
seus próprios limites registrados); uma taxa de oráculo
(1.08) e uma
forma de fluxo tóxico (uma venda única de EUR 400,000);
cenários de volume são cenários, não previsões; o APR do
LP é bruto de perdas com fluxo tóxico, custos de
recentragem e gás; anos até a meta isola a parte da taxa
de swap como dito acima. Só simulação e desenho: nenhum
token, nenhuma implantação, nenhum fundo real.
