# Satoshi Forex DEX (SFD) — Toda Fiat, Lastreada em Bitcoin, Negociável 24/7

**Protocolo:** Satoshi Forex DEX
**Tokens:** SATX — 1 SATX = 1 unidade da moeda fiat X. SATUSD = US$ 1, SATEUR = € 1, SATBRL = R$ 1, SATJPY = ¥ 1, SATGBP = £ 1, e assim por diante.
**Posição do provedor de hedge:** BULL2 — uma posição 2x comprada em BTC, por cofre.
**Status:** Projeto v0.3.0 (2026-12-17, `CHANGELOG.pt-BR.md`) — desenho, motor e simulações na régua fechada de `V1_RULER.pt-BR.md`, NÃO um produto: adoção zero, sem liquidez viva, estabilidade/peg reais não provados, não implantado, não auditado, nenhum token existe, nenhum fundo real. Mainnet só com decisão expressa nova do dono.
**Idioma:** português. Versão em inglês americano: [WHITEPAPER.md](WHITEPAPER.md).
**Antecessor:** Satoshi Dollar (SATD) — este paper generaliza o SATD de uma moeda (USD) para toda moeda fiat e acrescenta o Forex DEX. O SATD passa a ser o SATUSD, um membro da família SATX.

> **Nota datada de superação, 2026-12-17 (achado do C7).** O corpo
> abaixo é texto v0.3.0 e está duas gerações atrás do desenho atual:
> não tem baldes de coorte, não tem CETs de cauda e não declara o
> escopo Tier-1 bilateral da v1.0 como decidido. Quem manda hoje é
> `V1_RULER.pt-BR.md` (35/37 fatias = 94,6% da v1.0, ao lado de 40,8%
> da visão completa; C7/C8 abertos, `GATES_C7_C8.pt-BR.md`),
> `DECISIONS.md` (até a seção 38: caudas por cofre, enumeração
> completa de coorte) e `CHANGELOG.pt-BR.md` (desenho 0.10.0). Onde
> este corpo e esses arquivos discordarem, esses arquivos ganham. A
> reescrita completa é item aberto nomeado do C7; esta nota não é a
> reescrita, e o corpo deliberadamente não foi renumerado. Desenho,
> motor e simulações, NÃO um produto — adoção zero, sem liquidez viva,
> estabilidade/peg reais não provados.

## Resumo

O Satoshi Forex DEX generaliza o cofre do Satoshi Dollar para qualquer moeda
fiat e transforma a família de tokens fiat lastreados em bitcoin num
mercado de câmbio que nunca fecha.

Cada token SATX é 1 unidade da moeda X, lastreado por bitcoin travado num
cofre DLC no Bitcoin L1, com as mesmas regras que lastreavam o dólar: trava
Taproot 2-de-2 (usuário + provedor de hedge), oráculo de limite 5-de-7,
rolagem de 7 dias, rolagem antecipada a ±30% e fundo de seguro. Só o preço
de referência muda por moeda.

Sobre os tokens, o SFD é um DEX com dois caminhos de execução:

1. **Arbitragem por cunhagem/resgate** — queime SATX por BTC, cunhe SATY
   com esse BTC, pela taxa cruzada do oráculo. Sem pool, sempre disponível,
   taxa total de 0,20%.
2. **Pools AMM** — pools de liquidez concentrada SATX/SATY centrados na
   taxa do oráculo, para trocas instantâneas com taxa de 0,05%.

O resultado é um mercado de câmbio aberto 24/7/365, com liquidação
atômica, sem spread de banco e sem IOF na troca on-chain em si, com pares
cruzados diretos sem perna forçada em dólar, e que permite a qualquer um —
não só a bancos — manter, proteger e trocar qualquer fiat. A confiança
residual é a mesma do SATD e é declarada abertamente: um conjunto de
oráculos 5-de-7 e a correção do código DLC / ZK / BitVM.

Este paper é um documento de projeto, não uma oferta de investimento nem
consultoria financeira, jurídica ou tributária.

---

## 1. O mercado

O mercado de câmbio é o maior mercado financeiro da Terra, por uma ordem
de grandeza.

| Fato (Pesquisa Trienal do BIS, abril de 2025) | Valor |
|---|---|
| Giro médio diário de câmbio OTC | **US$ 9,6 trilhões** (US$ 9,5 trilhões na revisão final de dezembro de 2025) |
| Variação vs abril de 2022 (US$ 7,5 trilhões) | **+28%** em três anos |
| Giro anual implícito | ~**US$ 3,5 quatrilhões** |
| Giro de câmbio vs PIB mundial | ~**30x** (12x em 1992) |
| Giro à vista (spot) | **US$ 3,0 trilhões/dia, 31%** do total |
| Swaps cambiais | **US$ 4,0 trilhões/dia, 42%** |
| Contratos a termo (forwards) | **US$ 1,8 trilhão/dia, 19%** |
| Participação do USD (um lado dos negócios) | **89,2%** |
| Participação do EUR | **28,9%** |
| Participação do JPY | **16,8%** |
| Participação do GBP | **10,2%** |
| Participação do CNY | **8,5%** (era 7,0% em 2022) |
| Moedas de mercados emergentes, juntas | **29%, recorde** |
| Par mais negociado, EUR/USD | **21,2%, ~US$ 2,0 trilhões/dia** |
| USD/JPY | **14,3%, ~US$ 1,4 trilhão/dia** |
| USD/CNY | **8,1%** |
| Bancos / jurisdições participantes | mais de 1.100 bancos e dealers, 52 jurisdições |

Fontes: BIS, *Triennial Central Bank Survey of Foreign Exchange and OTC
Derivatives Markets in 2025* (setembro de 2025) e *BIS Quarterly Review*,
dezembro de 2025, "Global FX markets when hedging takes centre stage".
As participações somam 200% porque todo negócio envolve duas moedas.

Três fatos importam para este projeto. Primeiro, o mercado à vista — o
produto que o usuário comum precisa — é de US$ 3 trilhões por dia, então
mesmo uma fatia on-chain minúscula é um mercado grande. Segundo, as moedas
de mercados emergentes já são 29% do giro e são exatamente as moedas que
os bancos pior atendem: spreads largos, pouca liquidez de fim de semana,
taxas altas. Terceiro, o mercado cresceu 28% em três anos enquanto seu
modelo de acesso não mudou em nada: bancos, corretoras, horário comercial,
liquidação em dois dias.

## 2. O problema: um mercado de US$ 9,6 trilhões com horário de funcionamento

### 2.1 Ele fecha

O câmbio fecha na sexta à noite (cerca de 22h UTC) e reabre no domingo à
noite. O Bitcoin não fecha. Uma crise, um resultado eleitoral, uma surpresa
de banco central ou uma guerra não espera segunda-feira — mas o preço pelo
qual um pequeno detentor consegue de fato negociar, sim. Os gaps de fim de
semana são uma perda real e recorrente para quem não pode negociar quando
a notícia sai, e os spreads alargam muito fora do horário comercial, mesmo
em dias de semana.

### 2.2 Ele cobra por tamanho

O mesmo negócio EUR/USD custa a uma empresa ~0,05–0,10% de spread e a um
usuário de varejo 1–3%, mais taxas. No Brasil, uma compra no exterior no
cartão carrega **IOF de 3,5%** (Decreto 6.306/2007, art. 15-B, com a redação
do Decreto 12.499/2025), além do spread do banco. Uma conversão de
US$ 10.000 com spread de 2% + IOF de 3,5% custa **US$ 550** antes de
qualquer tarifa de remessa — 5,5% para mover o próprio dinheiro através
de uma fronteira. O pedágio não é uma lei da natureza. É o preço da
intermediação.

### 2.3 Ele liquida na confiança, em dois dias

Um negócio de câmbio à vista fechado hoje tipicamente liquida em D+2, por
bancos correspondentes. Um lado paga, o outro pode falhar antes de entregar
— risco Herstatt, nome da falência do Bankhaus Herstatt em 1974. O CLS Bank
o mitiga para grandes membros, a um custo, e só para membros. Todos os
outros arcam com ele, ou pagam alguém que arca.

### 2.4 Ele exige um banco para entrar

Sem conta, sem negócio. Sem permissão, sem hedge. Um exportador que quer
travar uma taxa, um freelancer pago em euros que vive em reais, uma família
que recebe remessas — todos precisam passar pelo cadastro, pelas taxas,
pelos horários e, em muitos países, pelos controles de capital de um banco.
O mercado é aberto para instituições e fechado, na prática, para pessoas.

### 2.5 As alternativas on-chain até agora são permissionadas ou sem lastro

- **StableFX da Circle (Arc, 2026):** câmbio on-chain 24/7, preço por
  cotação (RFQ), liquidação atômica — no ar na mainnet da Arc desde
  22 de setembro de 2026 (mainnet da Arc em 16 de setembro de 2026) —
  mas para instituições aprovadas, numa chain de empresa, trocando
  stablecoins de reserva fiat (USDC, EURC e tokens parceiros como BRLA
  e JPYC) que um emissor pode congelar. A própria documentação da
  Circle lista USDC/EURC como o par de troca ao vivo; os tokens
  parceiros estão ativos ou em integração. Ela moderniza o câmbio para
  bancos. Não remove o banco.
- **Synths da Synthetix (sUSD, sEUR, sJPY…):** provaram que o câmbio
  on-chain funciona, com preço por oráculo e zero slippage — mas com
  lastro num pool de dívida cripto volátil, não em bitcoin num DLC, e com
  histórico de estresse no pool de dívida e no oráculo.
- **AMMs Curve / Stabull:** trocas eficientes entre stablecoins, mas os
  próprios tokens são stablecoins de reserva fiat. A camada de câmbio é
  descentralizada; o lastro, não.

Nenhuma delas é lastreada em bitcoin, sem permissão e com autocustódia ao
mesmo tempo. Essa lacuna é este projeto.

## 3. A generalização: de SATD para SATX

### 3.1 O teorema, em um parágrafo

O cofre do Satoshi Dollar não depende do dólar. Ele depende de três
entradas: um valor cunhado `M` na moeda X, um preço `P0` do bitcoin na
moeda X e um provedor de hedge disposto a ficar do outro lado. Troque USD
por qualquer X, troque o preço BTC/USD por um preço BTC/X, e o mesmo cofre,
a mesma fórmula de pagamento, a mesma rolagem e o mesmo fundo de seguro
produzem um token que vale exatamente 1 unidade de X. Nada mais muda. Essa
é toda a generalização — e é por isso que uma auditoria do cofre cobre
todas as moedas, e um projeto de pool de liquidez serve todos os pares.

### 3.2 Definição

Para cada moeda fiat X com código ISO 4217 (USD, EUR, BRL, JPY, GBP, CHF,
CNY, AUD, CAD, MXN, ZAR, KRW, INR, …):

- **SATX** é um token no rollup ZK. **1 SATX = 1 unidade de X**, por
  construção do cofre abaixo, não por promessa de um emissor.
- Cunhar `M` SATX trava `C = M / P0` BTC do usuário e o mesmo `C` BTC de
  um provedor de hedge (HP), onde `P0` é BTC/X na cunhagem. Total travado
  `T = 2C` BTC, no valor de `2M` na moeda X na entrada.
- Na liquidação ao preço `P1` (BTC/X), o usuário recebe `M / P1` BTC
  (no valor exato de `M` na moeda X) e o HP recebe o resto.
- O pagamento do HP é uma **posição 2x comprada em BTC na moeda X**:
  `retorno do HP = 2 * (P1 / P0 - 1)`.
- Faixa `[0,5x, 2,0x] P0`, rolagem a cada 7 dias, rolagem antecipada a ±30%,
  TWAP de 1 hora (TWAP de 15 minutos numa hora de estresse, DECISIONS.md §3)
  e um oráculo de limiar com **duas chaves de grupo FROST distintas** —
  normal 5-de-7 e estresse 6-de-7, cada uma com sua própria grade de CETs —
  mais um DKG de nonce novo por evento de cofre em cada nível, porque uma
  assinatura agregada FROST sob uma única chave não prova quantos operadores
  assinaram e não completa uma CET pré-assinada (PHASE1_PLAN.md WP7). A
  matemática do cofre é idêntica à do SATD (§4–§6 do whitepaper do Satoshi
  Dollar, incorporado por referência); a construção do oráculo com duas
  chaves é a correção da Fase 2 à redação antiga de chave única.
- **SATUSD é o SATD renomeado.** Sem mudança de projeto; o cofre do dólar
  é o primeiro cofre SATX.

**Regimes de preço usados abaixo (datados, ilustrativos — leia antes de
comparar seções).** As seções de moedas foram projetadas em dias
diferentes e **não** compartilham um único preço de BTC: as §3.3–§3.6
usam a base de projeto BTC/USD US$ 90.000; as §3.7–§3.13 usam o nível
então ao vivo de US$ 47.500; a §3.14 usa o fechamento de 9 de dezembro
de 2026, US$ 49.342,13. Os cruzamentos em EUR usam o EUR/USD
ilustrativo de 1,08 em todo o documento, enquanto as tabelas oficiais
citadas nas mesmas seções implicam cerca de 1,0846–1,0863, uma
diferença sistemática de 0,39%–0,81%. Os números históricos são
mantidos como projetados e rotulados por regime aqui, em vez de
reescritos em silêncio; onde um número é recalculado, a conta é
mostrada no lugar. Os parâmetros vigentes do protocolo estão em
`spec/params.json` (DECISIONS.md §§1–20).

### 3.3 Exemplo — SATEUR, verificado por simulação

Cunhe **€ 10.000 SATEUR**. Taxas ilustrativas (não são cotações ao vivo):
BTC/USD US$ 90.000, EUR/USD 1,08, logo BTC/EUR = 90.000 / 1,08 =
**€ 83.333,33**.

O usuário trava 0,120000 BTC, o HP trava 0,120000 BTC. Total 0,240000 BTC
(€ 20.000).

| Preço BTC P1 | Variação | Usuário recebe | HP recebe | Retorno do HP |
|---|---|---|---|---|
| € 75.000,00 | -10% | 0,133333 BTC = € 10.000 | 0,106667 BTC = € 8.000 | -20,0% |
| € 91.666,67 | +10% | 0,109091 BTC = € 10.000 | 0,130909 BTC = € 12.000 | +20,0% |
| € 41.666,67 | -50% | 0,240000 BTC = € 10.000 | 0,000000 BTC = € 0 | -100,0% |
| € 166.666,67 | +100% | 0,060000 BTC = € 10.000 | 0,180000 BTC = € 30.000 | +200,0% |

O usuário fica em € 10.000 dentro da faixa. O HP absorve toda a
volatilidade, com alavancagem 2x, exatamente como no cofre do dólar.
Simulação: `simulate.py` reproduz todas as linhas acima.

### 3.4 Por que um só colateral para todas as moedas importa

- **Sem fragmentação de confiança.** O usuário não precisa aprender um
  novo custodiante, ponte ou emissor por moeda. O cofre é o mesmo.
- **Eficiência de capital.** O BTC do HP pode proteger um cofre em dólar,
  em euro ou em real; o protocolo direciona a liquidez de HP para a moeda
  onde a taxa de estabilidade é maior.
- **As taxas cruzadas são aritmética, não um mercado a criar.** A taxa
  SATEUR/SATUSD é `(BTC/USD) / (BTC/EUR)`. Se os dois pegs se mantêm, o
  cruzamento se mantém. Um pool dá velocidade e profundidade; não é o que
  torna o cruzamento verdadeiro.

### 3.5 SATBRL: a primeira moeda emergente, projetada (dezembro de 2026)

O SATBRL é a moeda onde o custo bancário é maior e a vantagem é mais
fácil de medir — por isso o roteiro o coloca em segundo, logo depois
de SATUSD e SATEUR. Esta seção é o seu projeto completo: matemática
do cofre, preço de referência e prova de custo. Todos os números são
verificados por `simulate.py`.

**Cofre.** Cunhe **R$ 10.000 SATBRL**. Taxas pesquisadas, datadas de
8 de dezembro de 2026 (não são cotações ao vivo): BTC/USD US$ 90.000,
USD/BRL 5,68, logo BTC/BRL = 90.000 × 5,68 = **R$ 511.200**.

O usuário trava 0,019562 BTC, o HP trava 0,019562 BTC. Total 0,039124 BTC
(R$ 20.000).

| Preço BTC P1 | Variação | Usuário recebe | HP recebe | Retorno do HP |
|---|---|---|---|---|
| R$ 460.080,00 | -10% | 0,021735 BTC = R$ 10.000 | 0,017388 BTC = R$ 8.000 | -20,0% |
| R$ 562.320,00 | +10% | 0,017783 BTC = R$ 10.000 | 0,021340 BTC = R$ 12.000 | +20,0% |
| R$ 255.600,00 | -50% | 0,039124 BTC = R$ 10.000 | 0,000000 BTC = R$ 0 | -100,0% |
| R$ 1.022.400,00 | +100% | 0,009781 BTC = R$ 10.000 | 0,029343 BTC = R$ 30.000 | +200,0% |

O mesmo cofre, o mesmo retorno 2x do HP, a mesma faixa — só a moeda
mudou. Esse é o ponto da §3.1, agora demonstrado para uma terceira
moeda.

**Preço de referência — a PTAX como preço de liquidação.** O BRL tem
algo que a maioria das moedas não tem: uma taxa de referência do banco
central com construção publicada e resistente a manipulação. O Banco
Central do Brasil publica a PTAX todo dia útil, pela Resolução BCB
45/2020: quatro pesquisas de 2 minutos com dealers credenciados, com
início aleatório dentro das janelas 10:00–10:10, 11:00–11:10,
12:00–12:10 e 13:00–13:10 (horário de Brasília), descartando as duas
maiores e as duas menores cotações de cada lado; a PTAX do dia é a média
das quatro pesquisas, publicada por volta das 13:05. A diferença entre
a PTAX de compra e de venda é mínima (média de 0,012% em julho de
2026), então o próprio preço de referência quase não custa nada. A
perna se vincula ao **ponto médio** exato dos dois lados
(DECISIONS.md §20): nenhuma das partes do cofre é um dealer comprando
ou vendendo dólares na fixação — o usuário tem direito a um valor
fixo em BRL e o provedor de hedge fica com o resíduo —, então um lado
sozinho entregaria a uma das partes uma renda sistemática de meio
spread (cerca de 0,6 bps) em cada liquidação e rolagem. Os dois lados
são entradas obrigatórias; um lado ausente ou um par invertido recusa
pelo nome.

O projeto do DLC segue o precedente do próprio mercado: as NDFs de real
liquidam em dinheiro pela PTAX. Assim, os cofres SATBRL liquidam e rolam
pela taxa BTC/BRL baseada na PTAX, e a cunhagem/resgate entre os
preços de referência usa o BTC/BRL à vista ao vivo do conjunto de
exchanges (§5). A regra é curta: **a PTAX fixa o valor devido; uma
cotação ao vivo move o dinheiro.** A PTAX é uma média diária de cotações
passadas — ninguém negocia nela — então é o número certo para escrever
num contrato e o número errado para executar. Usá-la como preço de
referência também deixa o SATBRL legível para as instituições que já
liquidam derivativos de BRL contra ela.

**Prova de custo, à taxa de dezembro de 2026.** US$ 10.000 → BRL a
USD/BRL 5,68: a rota do banco (2% de spread + 3,5% de IOF) entrega
líquidos **R$ 53.676,00**; a rota do AMM do SFD entrega **R$ 56.771,60**;
a rota de cunhagem/resgate entrega **R$ 56.686,46**. A economia é a
mesma de US$ 545,00 da §6, agora **+R$ 3.095,60** à taxa atual. E o
próprio número de 3,5% de IOF foi reverificado em dezembro de 2026: o
Decreto 12.499/2025 fixa 3,5% sobre o câmbio de saída em geral, em
vigor desde 11 de junho de 2025 e restabelecido por liminar do Supremo
Tribunal Federal em 16 de julho de 2025 (ADC 96, mérito ainda pendente);
remessas com finalidade de investimento pagam 1,10% e o câmbio de
entrada 0,38%. A comparação da §6 está atualizada, não defasada.

**Checagem de volatilidade.** A faixa de 30 dias do USD/BRL até
8 de dezembro de 2026 foi 5,5108–5,9490, isto é, −2,98% a +4,74% em
torno de 5,68. Um mês de movimentos reais cabe dentro de ±5%, bem
dentro do gatilho de rolagem de ±30%. Para o SATBRL, a rolagem é
movida pelo BTC, não pelo real — o risco extra do HP em relação a um
cofre SATUSD é a deriva do próprio real, medida em poucos pontos
percentuais por mês, não o movimento 2x do BTC. O cruzamento EUR/BRL
às taxas de dezembro de 2026 é 6,1344, então 10.000 SATEUR → SATBRL
entregam líquidos R$ 61.313,33 no caminho do AMM.

O que falta para o SATBRL é implementação, não projeto: o protótipo
Signet da Fase 1 (§10) e a sua própria revisão de diversidade de
oráculos antes de qualquer lançamento.

### 3.6 SATJPY: a terceira moeda mais negociada, projetada (dezembro de 2026)

O SATJPY é a primeira moeda da cauda longa da Fase 5 — e aquela em que
o banco é mais barato, o que é exatamente por que ele é o teste de
esforço honesto do projeto. O iene é a terceira moeda mais negociada
do mundo (16,8% do giro global de câmbio, Pesquisa Trienal do BIS,
abril de 2025) e o USD/JPY é o segundo par mais negociado (14,3%,
~US$ 1,4 trilhão/dia). Se o SFD ainda vence onde o banco é melhor, a
proposta de valor não depende de o banco ser ruim. Esta seção é o seu
projeto completo: matemática do cofre, preço de referência e prova de
custo. Todos os números são verificados por `simulate.py`.

**Cofre.** Cunhe **¥ 1.000.000 SATJPY** — ¥ 10.000 são cerca de
US$ 62, pouco demais para um exemplo resolvido; ¥ 1.000.000 é o valor
redondo, cerca de US$ 6.225. Taxas pesquisadas, datadas de 8 de
dezembro de 2026 (não são cotações ao vivo): BTC/USD US$ 90.000,
USD/JPY 160,65, logo BTC/JPY = 90.000 × 160,65 = **¥ 14.458.500**.

O usuário trava 0,069163 BTC, o HP trava 0,069163 BTC. Total 0,138327 BTC
(¥ 2.000.000).

| Preço BTC P1 | Variação | Usuário recebe | HP recebe | Retorno do HP |
|---|---|---|---|---|
| ¥ 13.012.650,00 | -10% | 0,076848 BTC = ¥ 1.000.000 | 0,061479 BTC = ¥ 800.000 | -20,0% |
| ¥ 15.904.350,00 | +10% | 0,062876 BTC = ¥ 1.000.000 | 0,075451 BTC = ¥ 1.200.000 | +20,0% |
| ¥ 7.229.250,00 | -50% | 0,138327 BTC = ¥ 1.000.000 | 0,000000 BTC = ¥ 0 | -100,0% |
| ¥ 28.917.000,00 | +100% | 0,034582 BTC = ¥ 1.000.000 | 0,103745 BTC = ¥ 3.000.000 | +200,0% |

O mesmo cofre, o mesmo retorno 2x do HP, a mesma faixa — só a moeda
mudou. Esse é o ponto da §3.1, agora demonstrado para uma quarta
moeda. Um detalhe próprio do iene: o JPY é uma moeda de zero casas
decimais pela ISO 4217 (sem unidade fracionária), então os valores de
SATJPY são em ienes inteiros — não há poeira sub-iene para arredondar.

**Preço de referência — o fix WMR das 16h de Londres como preço de
liquidação.** Ao contrário do BRL, o iene não tem uma taxa de
referência do banco central com construção publicada e resistente a
manipulação: o Banco do Japão publica uma taxa do mercado de Tóquio, e
a prática contábil e tributária japonesa usa o TTM de cada banco — o
ponto médio da sua própria tabela TTS/TTB, com a tabela do MUFG,
fixada uma vez por dia por volta das 11:00, horário de Tóquio, como
padrão. A tabela de um só banco não é um preço de referência para um
DLC. A resposta do próprio mercado é o fix WMR das 16h de Londres,
administrado pela FTSE Russell (Refinitiv Benchmark Services (UK)
Ltd), regulado pela FCA e designado benchmark crítico em 2024: para
as 21 moedas de negociação, incluindo o USD/JPY, as operações
executadas são amostradas a cada segundo na EBS, na LSEG Matching e
na Currenex ao longo de uma janela de cinco minutos, 15:57:30–
16:02:30, horário de Londres, e a mediana das ofertas de compra e de
venda define o fix; a janela foi ampliada de 60 segundos para 300 em
fevereiro de 2015, por recomendação do Conselho de Estabilidade
Financeira de 2014. Os derivativos de câmbio já liquidam contra ele.
Assim, os cofres SATJPY liquidam e rolam pela taxa BTC/JPY baseada no
WMR, e a cunhagem/resgate entre os preços de referência usa o BTC/JPY
à vista ao vivo do conjunto de exchanges (§5). A regra é a mesma da
PTAX: **o fix fixa o valor devido; uma cotação ao vivo move o
dinheiro.** O fix é publicado por volta das 16:15 de Londres — 01:15
do dia seguinte em Tóquio — o que serve a uma rolagem diária; ele é
um benchmark do setor privado, não uma taxa do banco central, e o
whitepaper diz isso claramente.

**Prova de custo, à taxa de dezembro de 2026.** US$ 10.000 → JPY a
USD/JPY 160,65: a rota do banco converte pela TTB dos megabancos —
¥ 1,00 abaixo do ponto médio, cerca de 0,62% em um sentido (quadro dos
megabancos, 8 de dezembro de 2026: TTB ¥ 159,40/159,55 contra ponto
médio ¥ 160,40/160,55) — e paga a tarifa de recebimento de ¥ 1.500
sobre uma transferência em moeda estrangeira convertida para iene.
Recalculado sobre o quadro citado (correção, 2026-12-17: um rascunho
anterior aplicou o spread de ¥ 1,00 à taxa da seção, 160,65, e usou
TTB 159,65, subestimando a economia em ¥ 2.500):
US$ 10.000 × ¥ 159,40 = ¥ 1.594.000, menos a tarifa de ¥ 1.500,
entrega líquidos **¥ 1.592.500**; a rota do AMM do SFD entrega
**¥ 1.605.696,75** (US$ 10.000 × 160,65 × (1 − 0,0005)); a rota de
cunhagem/resgate entrega **¥ 1.603.288,61**. A economia é
¥ 1.605.696,75 − ¥ 1.592.500 = **+¥ 13.196,75**, cerca de
**US$ 82,14** (13.196,75 / 160,65). Esta era a menor economia do whitepaper na época — o Japão não tem
IOF, e o USD/JPY tinha o spread mais apertado dos megabancos entre todos
os pares SATX na época — e o whitepaper a mantém visível em vez de escondê-la:
até a melhor rota de fintech para esse par (cerca de 0,4–0,7%
no total) custa aproximadamente dez vezes a taxa do AMM do SFD, e
ainda corre sobre trilhos bancários com uma espera de 2–5 dias do
SWIFT por trás. Para o JPY, o SFD vence menos no preço e mais no
acesso 24/7.

**Checagem de volatilidade.** A faixa de 30 dias do USD/JPY até
5 de dezembro de 2026 foi 158,15–160,82, isto é, −1,56% a +0,11% em
torno de 160,65. Um mês de movimentos reais cabe dentro de ±2%, bem
dentro do gatilho de rolagem de ±30%. Como no BRL, a rolagem é movida
pelo BTC, não pelo iene — e o iene é a mais calma das quatro moedas
projetadas até aqui: ele também é a moeda clássica de financiamento
do carry trade, e é por isso que manter exposição ao iene sem uma
conta em um banco japonês já é, por si só, o caso de uso. O cruzamento
EUR/JPY às taxas de dezembro de 2026 é 173,502, então 10.000 SATEUR →
SATJPY entregam líquidos ¥ 1.734.152,49 no caminho do AMM.

O que falta para o SATJPY é implementação, não projeto: o protótipo
Signet da Fase 1 (§10) e a sua própria revisão de diversidade de
oráculos antes de qualquer lançamento.

### 3.7 SATGBP: a quarta moeda mais negociada, projetada (dezembro de 2026)

O SATGBP é a segunda moeda da cauda longa da Fase 5 — e a primeira
cujo preço de liquidação é uma taxa diária à vista do banco central.
A libra é a quarta moeda mais negociada do mundo (10,2% do giro
global de câmbio, Pesquisa Trienal do BIS, abril de 2025, tabelas
finais de junho de 2026) e o GBP/USD — o "Cable", nome do cabo
telegráfico transatlântico que um dia transmitia os seus preços — é
o quarto par mais negociado (7,6%, ~US$ 715 bilhões/dia). A história
da libra nessa pesquisa é a estranha: a sua fatia caiu de 12,9% em
2022 para 10,2% em 2025 não porque ela tenha negociado menos — o giro
diário ficou estável em cerca de US$ 967 bilhões — mas porque tudo ao
redor cresceu 27%. Esta seção é o seu projeto completo: matemática do
cofre, preço de referência e prova de custo. Todos os números são
verificados por `simulate.py`.

**Uma nota sobre a base do BTC antes.** As seções 3.3–3.6 usam BTC/USD
US$ 90.000, a base de projeto herdada do whitepaper original do
Satoshi Dollar. Em 8 de dezembro de 2026 o preço ao vivo do BTC é de
cerca de US$ 47.500 (faixa do dia US$ 46.065–48.720) — aproximadamente
a metade da base de projeto. Esta seção é precificada no nível ao
vivo. As proporções do cofre são idênticas em qualquer nível de
preço — só os valores em BTC mudam — então a nota não muda nada no
projeto; ela corrige o registro, e mostra o projeto funcionando ao
preço que o mercado realmente imprimiu naquele dia.

**Cofre.** Cunhe **£ 10.000 SATGBP** — cerca de US$ 13.000 à taxa de
dezembro de 2026, o valor redondo. Taxas pesquisadas, datadas de 8 de
dezembro de 2026 (não são cotações ao vivo): BTC/USD US$ 47.500,
GBP/USD 1,30, logo BTC/GBP = 47.500 / 1,30 = **£ 36.538,46**.

O usuário trava 0,273684 BTC, o HP trava 0,273684 BTC. Total 0,547368 BTC
(£ 20.000).

| Preço BTC P1 | Variação | Usuário recebe | HP recebe | Retorno do HP |
|---|---|---|---|---|
| £ 32.884,62 | -10% | 0,304094 BTC = £ 10.000 | 0,243275 BTC = £ 8.000 | -20,0% |
| £ 40.192,31 | +10% | 0,248804 BTC = £ 10.000 | 0,298565 BTC = £ 12.000 | +20,0% |
| £ 18.269,23 | -50% | 0,547368 BTC = £ 10.000 | 0,000000 BTC = £ 0 | -100,0% |
| £ 73.076,92 | +100% | 0,136842 BTC = £ 10.000 | 0,410526 BTC = £ 30.000 | +200,0% |

O mesmo cofre, o mesmo retorno 2x do HP, a mesma faixa — só a moeda
mudou. Esse é o ponto da §3.1, agora demonstrado para uma quinta
moeda. Um detalhe próprio da libra: o GBP é cotado ao contrário dos
outros pares SATX até aqui — o mercado cota GBP/USD (libras por dólar
invertidas), então a taxa do cofre é uma divisão, BTC/GBP = BTC/USD ÷
GBP/USD, e não uma multiplicação. A aritmética é a mesma; o sentido
vale ser declarado para que ninguém inverta por hábito.

**Preço de referência — a taxa diária à vista do Banco da Inglaterra
como preço de liquidação.** A libra tem o que o iene não tem: uma taxa
de referência do banco central com tabela publicada. O Banco da
Inglaterra publica taxas diárias à vista de câmbio contra a libra em
seu Banco de Dados Estatístico Interativo, a cada dia útil de Londres
por volta das 16:00, horário de Londres, cobrindo 23 moedas, cotadas
como moeda estrangeira por £ 1 (a série do USD é XUDLUSS). O valor
publicado é fixo depois de impresso — nunca se move após a publicação
— que é exatamente a propriedade que um preço de liquidação de DLC
precisa, e é a taxa que a prática tributária e contábil do Reino Unido
já cita. A nuance honesta, declarada claramente como no WMR: o
próprio Banco diz que estas são taxas à vista, não taxas oficiais —
uma leitura diária de mercado, não um fix regulado com construção
publicada e resistente a manipulação como a PTAX ou o WMR. Como
construção, ela é mais fraca que qualquer um dos dois; como
instituição, é mais forte — é a tabela do próprio banco central,
citável para sempre. Assim, os cofres SATGBP liquidam e rolam pela
taxa BTC/GBP baseada no BoE, e a cunhagem/resgate entre os preços de
referência usa o BTC/GBP à vista ao vivo do conjunto de exchanges
(§5). A regra é a mesma da PTAX e do WMR: **o fix fixa o valor
devido; uma cotação ao vivo move o dinheiro.** A publicação das 16:00
de Londres serve a uma rolagem diária. E o GBP/USD também é uma das
21 moedas de negociação do WMR, então o fix WMR das 16h de Londres é
a segunda fonte natural para a revisão de diversidade de oráculos do
SATGBP — um ponto para a Fase 1, não uma decisão tomada aqui.

**Prova de custo, à taxa de dezembro de 2026.** US$ 10.000 → GBP a
GBP/USD 1,30: a rota do banco paga a margem dos grandes bancos de
rua do Reino Unido — de 2,5% a 4% entre os grandes bancos em 2026
(Barclays ~2,75–3,5%, HSBC ~2,9%, Lloyds ~3,25%, NatWest ~3%),
modelada aqui em 3,0% mais uma tarifa fixa de £ 15 — convertendo a
1,339 e entregando líquidos **£ 7.453,26**; a rota do AMM do SFD
entrega **£ 7.688,46**; a rota de cunhagem/resgate entrega
**£ 7.676,93**. A economia é **+£ 235,20**, cerca de
**US$ 305,76**. A melhor rota de fintech para esse par (Wise, cerca
de 0,41% + US$ 1,70 no total em cotações ao vivo verificadas em
novembro–dezembro de 2026) entrega cerca de £ 7.659,46 — aproximadamente
oito vezes a taxa do AMM do SFD, e ainda sobre trilhos bancários,
liquidando pelo Faster Payments em vez de atomicamente, 24/7, no
Bitcoin. Para o GBP, o SFD vence no preço e no acesso ao mesmo tempo:
o banco não é nem tão barato quanto o do Japão nem tão caro quanto o
do Brasil, e a economia cai no meio da faixa do whitepaper.

**Checagem de volatilidade.** A faixa de 30 dias do GBP/USD até
7 de dezembro de 2026 foi 1,2918–1,3503, isto é, −0,63% a +3,87% em
torno de 1,30. A libra caiu 3,38% no mês — a maior variação das cinco
moedas projetadas até aqui, movida pela perna do dólar — e mesmo assim
um mês de movimentos reais cabe dentro de ±4%, bem dentro do gatilho
de rolagem de ±30%. Como no BRL e no JPY, a rolagem é movida pelo
BTC, não pela libra. O cruzamento EUR/GBP às taxas de dezembro de
2026 é 0,8308, então 10.000 SATEUR → SATGBP entregam líquidos
£ 8.303,54 no caminho do AMM.

O que falta para o SATGBP é implementação, não projeto: o protótipo
Signet da Fase 1 (§10) e a sua própria revisão de diversidade de
oráculos antes de qualquer lançamento.

### 3.8 SATCHF: a sexta moeda mais negociada, projetada (dezembro de 2026)

O SATCHF é a terceira moeda da cauda longa da Fase 5 — e a primeira
cujo preço de liquidação é uma taxa das 11h de um banco central, e a
moeda que um dia moveu o tamanho de toda a banda de rolagem em um só
dia. O franco é a sexta moeda mais negociada do mundo (6,3% do
volume global de FX, BIS Triennial Survey, abril de 2025, tabelas
finais de junho de 2026 — 6,4% na divulgação preliminar de setembro
de 2025), cerca de US$ 601 bilhões por dia, acima dos 5,2% de 2022;
USD/CHF é o quinto par mais negociado (4,8%, ~US$ 455 bilhões/dia),
60% acima de 2022. A história do franco nessa pesquisa é o oposto da
libra: sua participação subiu enquanto o mercado crescia, e ele
ultrapassou tanto o dólar australiano quanto o canadense. Esta seção
é o seu projeto completo: matemática do cofre, preço de referência e
prova de custo. Todos os números são verificados pelo `simulate.py`.

**Cofre.** Cunhe **CHF 10.000 SATCHF** — cerca de US$ 11.682 à taxa
de dezembro de 2026, o número redondo. Taxas pesquisadas, datadas de
8 de dezembro de 2026 (não são cotações ao vivo): BTC/USD US$ 47.500
(o nível ao vivo, o mesmo da §3.7), USD/CHF 0,856, então BTC/CHF =
47.500 × 0,856 = **40.660**.

O usuário trava 0,245942 BTC, o HP trava 0,245942 BTC. Total 0,491884
BTC (CHF 20.000).

| Preço do BTC P1 | Variação | Usuário recebe | HP recebe | Retorno do HP |
|---|---|---|---|---|
| 36.594,00 | -10% | 0,273269 BTC = CHF 10.000 | 0,218615 BTC = CHF 8.000 | -20,0% |
| 44.726,00 | +10% | 0,223584 BTC = CHF 10.000 | 0,268300 BTC = CHF 12.000 | +20,0% |
| 20.330,00 | -50% | 0,491884 BTC = CHF 10.000 | 0,000000 BTC = CHF 0 | -100,0% |
| 81.320,00 | +100% | 0,122971 BTC = CHF 10.000 | 0,368913 BTC = CHF 30.000 | +200,0% |

O mesmo cofre, o mesmo retorno 2x do HP, a mesma faixa — só a moeda
mudou. Esse é o ponto da §3.1, agora mostrado para uma sexta moeda.
Um detalhe específico do franco: o CHF é cotado no mesmo sentido que
USD/BRL e USD/JPY — francos por dólar — então a taxa do cofre é uma
multiplicação, BTC/CHF = BTC/USD × USD/CHF, e o cruzamento EUR/CHF
= EUR/USD × USD/CHF. A aritmética é a mesma; o sentido vale ser
dito para ninguém dividir por hábito. Note também a própria taxa:
USD/CHF 0,856 está no extremo do ano — a máxima de 52 semanas foi
0,85619 em 7 de dezembro de 2026, então o projeto é precificado com
o franco no seu ponto mais fraco contra o dólar no ano (mínima de 52
semanas 0,76038, 26 de janeiro de 2026; USD/CHF subiu 12,6% no ano).
O projeto funciona em qualquer nível; a nota registra onde o nível
estava.

**Preço de referência — as taxas das 11h do SNB como preço de
liquidação.** O franco tem o que a libra tem e o iene não tem: uma
tabela de referência de banco central com construção publicada. O
Banco Nacional Suíço publica taxas do franco das 11h em todos os
dias úteis para o euro, o dólar, a libra e o iene — taxas calculadas
pelo SNB com base nas taxas BFIX da Bloomberg, publicadas com quatro
casas decimais. A tabela fica fixa depois de publicada, que é
exatamente a propriedade que um preço de liquidação de DLC precisa, e
é a taxa que a prática fiscal e contábil suíça já cita — o arquivo do
SNB remonta a 1914, um dos registros oficiais de taxas de câmbio mais
longos que existem. A nuance honesta, dita com a mesma clareza que
no caso do Banco da Inglaterra: o SNB publica essas taxas "apenas
para fins informativos" — uma leitura diária de mercado, não um
fixing regulado com construção publicada resistente a manipulação,
como a PTAX ou o WMR. Como construção, é mais fraco que os dois;
como instituição, é mais forte — é a tabela do próprio banco central,
citável para sempre. A sua própria tabela de 8 de dezembro de 2026
traz 1 USD = 0,8555 CHF e 1 EUR = 0,9281 CHF, dentro de 0,06% dos
0,856 usados aqui (o cruzamento EUR/CHF que ela implica é 0,9281,
contra o cruzamento de projeto 0,92448 — a diferença de 0,39% é o
EUR/USD ao vivo, cerca de 1,0849, contra a base de projeto de 1,08
do documento). Assim, os cofres SATCHF liquidam e rolam pela taxa
BTC/CHF baseada no SNB, e a cunhagem/resgate entre fixações usa o
BTC/CHF à vista ao vivo do conjunto de exchanges (§5). A regra é a
mesma que para a PTAX, o WMR e o BoE: **o fix fixa o valor devido;
uma cotação ao vivo move o dinheiro.** A publicação das 11h serve
para uma rolagem diária. E USD/CHF também é uma das moedas
negociadas do WMR, então o fix WMR das 16h de Londres é a segunda
fonte natural para a revisão de diversidade de oráculos do SATCHF —
um ponto para a Fase 1, não uma decisão tomada aqui.

**Prova de custo, à taxa de dezembro de 2026.** US$ 10.000 → CHF a
USD/CHF 0,856: a rota do banco paga o ágio publicado do UBS — o
maior banco da Suíça cobra 1,70% no à vista de moedas principais até
CHF 25.000 (1,60% até 50.000, 1,40% até 100.000, 0,40% acima de CHF
1.000.000, conforme sua tabela de dezembro de 2025), mais uma taxa
de CHF 5 por pagamento ao exterior — convertendo a 0,84145 e
entregando líquidos **CHF 8.409,48**; a rota do AMM da SFD entrega
líquidos **CHF 8.555,72**; a rota de cunhagem/resgate entrega
líquidos **CHF 8.542,89**. A economia é de **+CHF 146,24**, cerca de
**US$ 170,84**. A melhor rota fintech para esse par (Wise, cerca de
0,45% + US$ 1,70 no total, em cotações ao vivo verificadas em
dezembro de 2026) entrega cerca de CHF 8.520,02 — aproximadamente
nove vezes a taxa do AMM da SFD, e ainda sobre trilhos bancários,
liquidando pelo sistema bancário em vez de atomicamente, 24/7, no
Bitcoin. Para o CHF, a SFD vence em preço e em acesso ao mesmo tempo:
o banco não é tão barato quanto o do Japão nem tão caro quanto o do
Brasil, e a economia cai perto da ponta baixa da faixa do documento —
o franco é o quarto banco mais barato do documento, depois da coroa norueguesa, do iene e da coroa sueca — empatado com os 1,7% do ANZ —,
porque os bancos suíços publicam o ágio e ele é menor que o das
grandes redes do Reino Unido.

**Verificação de volatilidade — e o precedente de 2015.** A faixa
USD/CHF de 30 dias até 7 de dezembro de 2026 foi 0,81276–0,85619,
isto é, −5,05% a +0,02% em torno de 0,856. O franco variou 5% no mês
— a maior variação das seis moedas projetadas até aqui, movida pela
perna do dólar e pela divergência de política monetária (a taxa de
juros do SNB está em 0,00% desde 20 de junho de 2025, com a próxima
decisão em 10 de dezembro de 2026 e expectativa de manutenção
enquanto o Fed sobe) — e mesmo assim um mês de movimentos reais cabe
dentro de ±5%, bem dentro do gatilho de rolagem de ±30%. Como no BRL,
no JPY e na GBP, a rolagem é movida pelo BTC, não pelo franco. Mas o
franco carrega o único precedente que testa a própria banda: em 15 de
janeiro de 2015 o SNB abandonou o piso de EUR/CHF 1,20 que mantinha
desde 2011, e o EUR/CHF caiu para cerca de 0,85 no intradia —
aproximadamente 30% em um só dia. O franco já moveu o tamanho de
toda a banda de rolagem em uma sessão. A banda é calibrada para um
movimento que essa moeda de fato já fez, e um cofre SATCHF aberto
naquele dia teria rolado — não quebrado — porque a faixa do DLC
[0,5x, 2,0x] o contém e a rolagem é a resposta projetada, não um modo
de falha. Esse é o teste de esforço honesto, e é por isso que o
franco pertence ao documento. O cruzamento EUR/CHF às taxas de
dezembro de 2026 é 0,92448, então 10.000 SATEUR → SATCHF entregam
líquidos CHF 9.240,18 no caminho do AMM.

O que falta para o SATCHF é implementação, não projeto: o protótipo
Signet da Fase 1 (§10) e a sua própria revisão de diversidade de
oráculos antes de qualquer lançamento.

### 3.9 SATAUD: a sétima moeda mais negociada, projetada (dezembro de 2026)

O SATAUD é a quarta moeda da cauda longa da Fase 5 — e a primeira
cujo preço de liquidação é uma taxa das 16h de um banco central, e a
primeira precificada no fundo da sua própria faixa recente. O dólar
australiano é a sétima moeda mais negociada do mundo (6,1% do volume
global de FX, BIS Triennial Survey, abril de 2025, tabelas finais de
junho de 2026 — 6,4% em 2022), cerca de US$ 582 bilhões por dia;
AUD/USD é o sexto par mais negociado (4,9%, ~US$ 467 bilhões/dia).
A história do dólar nessa pesquisa é um rebaixamento: ele caiu da
sexta para a sétima posição, ultrapassado pelo franco — a moeda da
§3.8 — enquanto sua participação caía 0,3 ponto com o mercado
crescendo 27%. Esta seção é o seu projeto completo: matemática do
cofre, preço de referência e prova de custo. Todos os números são
verificados pelo `simulate.py`.

**Cofre.** Cunhe **AUD 10.000 SATAUD** — cerca de US$ 6.576 à taxa
de dezembro de 2026, o número redondo. Taxas pesquisadas, datadas de
8 de dezembro de 2026 (não são cotações ao vivo): BTC/USD US$ 47.500
(o nível ao vivo, o mesmo da §3.7 e da §3.8), AUD/USD 0,6576, então
BTC/AUD = 47.500 / 0,6576 = **72.232,36**.

O usuário trava 0,138442 BTC, o HP trava 0,138442 BTC. Total 0,276884
BTC (AUD 20.000).

| Preço do BTC P1 | Variação | Usuário recebe | HP recebe | Retorno do HP |
|---|---|---|---|---|
| 65.009,12 | -10% | 0,153825 BTC = AUD 10.000 | 0,123060 BTC = AUD 8.000 | -20,0% |
| 79.455,60 | +10% | 0,125856 BTC = AUD 10.000 | 0,151028 BTC = AUD 12.000 | +20,0% |
| 36.116,18 | -50% | 0,276884 BTC = AUD 10.000 | 0,000000 BTC = AUD 0 | -100,0% |
| 144.464,72 | +100% | 0,069221 BTC = AUD 10.000 | 0,207663 BTC = AUD 30.000 | +200,0% |

O mesmo cofre, o mesmo retorno 2x do HP, a mesma faixa — só a moeda
mudou. Esse é o ponto da §3.1, agora mostrado para uma sétima moeda.
Um detalhe específico do dólar australiano: o AUD é cotado no sentido
inverso ao do CHF, do JPY e do BRL — dólares por dólar australiano,
não dólares australianos por dólar — então a taxa do cofre é uma
divisão, BTC/AUD = BTC/USD / AUD/USD, e o cruzamento EUR/AUD =
EUR/USD / AUD/USD. A aritmética é a mesma; o sentido vale ser dito
para ninguém multiplicar por hábito. Note também a própria taxa:
AUD/USD 0,6576 está no extremo do ano — a mínima de 52 semanas foi
0,65499 em 7 de dezembro de 2026, então o projeto é precificado com
o dólar australiano no seu ponto mais fraco contra o dólar no ano
(máxima de 52 semanas 0,72777, 5 de maio de 2026; AUD/USD caiu 5,12%
no mês, 1,06% no ano). O projeto funciona em qualquer nível; a nota
registra onde o nível estava.

**Preço de referência — as taxas de câmbio diárias do RBA como preço
de liquidação.** O dólar australiano tem o que a libra, o franco e o
iene têm em formas diferentes: uma tabela de referência de banco
central com construção publicada. O Reserve Bank of Australia publica
taxas de câmbio diárias em cada dia útil — exceto feriados públicos e
bancários de Nova Gales do Sul — para o dólar americano e cerca de 18
outras moedas, mais o índice ponderado pelo comércio, com base nas
taxas de mercado por volta das 16h de Sydney (tabela estatística
F11.1). A tabela fica fixa depois de publicada, que é exatamente a
propriedade que um preço de liquidação de DLC precisa, e é a taxa que
a prática fiscal australiana já cita — o Australian Taxation Office
usa as taxas do RBA em suas próprias tabelas desde 1º de janeiro de
2020. A nuance honesta, dita com a mesma clareza que no caso do Banco
da Inglaterra e do SNB: o RBA descreve suas taxas como "indicações
do valor de mercado" e afirma que elas "não devem ser usadas para
fins regulatórios ou comerciais" — uma leitura diária de mercado, não
um fixing regulado com construção publicada resistente a manipulação,
como a PTAX ou o WMR. Como construção, é mais fraco que os dois;
como instituição, é mais forte — é a tabela do próprio banco central,
citável para sempre. A sua própria tabela de 8 de dezembro de 2026
traz 1 AUD = 0,6561 USD e 1 AUD = 0,6040 EUR, dentro de 0,23% dos
0,6576 usados aqui (o cruzamento EUR/AUD que ela implica é 1,65563,
contra o cruzamento de projeto 1,64234 — a diferença de 0,81% é o
EUR/USD ao vivo, cerca de 1,0863, contra a base de projeto de 1,08
do documento). Assim, os cofres SATAUD liquidam e rolam pela taxa
BTC/AUD baseada no RBA, e a cunhagem/resgate entre fixações usa o
BTC/AUD à vista ao vivo do conjunto de exchanges (§5). A regra é a
mesma que para a PTAX, o WMR, o BoE e o SNB: **o fix fixa o valor
devido; uma cotação ao vivo move o dinheiro.** A publicação das 16h
serve para uma rolagem diária. E AUD/USD também é uma das moedas
negociadas do WMR, então o fix WMR das 16h de Londres é a segunda
fonte natural para a revisão de diversidade de oráculos do SATAUD —
um ponto para a Fase 1, não uma decisão tomada aqui.

**Prova de custo, à taxa de dezembro de 2026.** US$ 10.000 → AUD a
AUD/USD 0,6576 (1,52068 AUD por dólar): a rota do banco paga o ágio
monitorado do Commonwealth Bank — o maior banco da Austrália cobra
2,5% no AUD/USD (benchmark BER de taxas monitoradas, atualizado em
9 de dezembro de 2026: CommBank 0,6421 contra um mid-market de
0,6585; 4,4% em média nos 35 corredores em AUD que ele acompanha),
com a taxa de transferência digital isenta para transferências
elegíveis — convertendo a 1,48266 AUD por dólar e entregando
líquidos **AUD 14.826,64**; a rota do AMM da SFD entrega líquidos
**AUD 15.199,21**; a rota de cunhagem/resgate entrega líquidos **AUD
15.176,41**. A economia é de **+AUD 372,57**, cerca de **US$ 245,00**.
A melhor rota fintech para esse par (Wise, 0,28% + US$ 0,52 na sua
tabela de preços empresarial de USD→AUD, verificada em dezembro de
2026; 0,45% em uma cotação ao vivo de AUD→USD coletada em 7 de
dezembro de 2026) entrega cerca de AUD 15.163,44 — aproximadamente
cinco vezes e meia a taxa do AMM da SFD, e ainda sobre trilhos
bancários, liquidando pelo sistema bancário em vez de atomicamente,
24/7, no Bitcoin. Para o AUD, a SFD vence em preço e em acesso ao
mesmo tempo: o banco é o quinto mais caro do documento, depois do
Brasil, do México, do Canadá e do Reino Unido, e a economia cai perto do topo da faixa do
documento — a quinta maior em dólares, depois do real, do peso, do loonie e da libra —
porque os ágios de varejo dos quatro grandes bancos são largos mesmo
num par principal.

**Verificação de volatilidade — precificado na mínima.** A faixa
AUD/USD de 30 dias até 8 de dezembro de 2026 foi 0,65758–0,69234,
isto é, −0,00% a +5,28% em torno de 0,6576. A taxa de projeto está
exatamente na mínima de 30 dias: o dólar australiano caiu 5% em um
mês, e um mês de movimentos reais ainda cabe dentro de ±5,3%, bem
dentro do gatilho de rolagem de ±30%. Como no BRL, no JPY, na GBP e
no CHF, a rolagem é movida pelo BTC, não pelo dólar australiano. Mas
o dólar australiano carrega a sua própria nota honesta: ele é a
clássica moeda de commodities — exportações de minério de ferro,
carvão e GNL precificadas em dólares, então seus termos de troca se
movem com os preços das commodities e com a China — e ele está caindo
enquanto seu banco central aperta: o RBA manteve a taxa básica em
4,85% em 8 de dezembro de 2026, máxima em 18 anos após cinco altas
no ano (3,60% para 4,85%), com desemprego e inflação ambos em 4,9%,
e a moeda ainda assim marcou a mínima do ano. Juros altos não a
seguraram; a perna do dólar e o sentimento de risco fizeram o
movimento. O cruzamento EUR/AUD às taxas de dezembro de 2026 é
1,64234, então 10.000 SATEUR → SATAUD entregam líquidos AUD 16.415,15
no caminho do AMM.

O que falta para o SATAUD é implementação, não projeto: o protótipo
Signet da Fase 1 (§10) e a sua própria revisão de diversidade de
oráculos antes de qualquer lançamento.

### 3.10 SATCAD: a oitava moeda mais negociada, projetada (dezembro de 2026)

O SATCAD é a quinta moeda da cauda longa da Fase 5 — e a primeira
cujo preço de liquidação é uma média diária em vez de um fix de um
instante, e uma com a segunda menor largura de faixa de 30 dias do
documento até aqui (1,96% da taxa de projeto; só os 1,66% do iene
são mais estreitos). O dólar canadense é a oitava moeda mais negociada do mundo
(5,8% do volume global de FX, BIS Triennial Survey, abril de 2025,
tabelas finais de junho de 2026 — 6,2% em 2022), cerca de US$ 552
bilhões por dia; USD/CAD é o quinto par mais negociado (5,3%, ~US$
504 bilhões/dia). A história do loonie nessa pesquisa é o mesmo
rebaixamento do dólar australiano na §3.9: ele caiu da sétima para a
oitava posição, ultrapassado pelo franco — a moeda da §3.8 —
enquanto sua participação caía 0,4 ponto com o mercado crescendo 27%.
Esta seção é o seu projeto completo: matemática do cofre, preço de
referência e prova de custo. Todos os números são verificados pelo
`simulate.py`.

**Cofre.** Cunhe **CAD 10.000 SATCAD** — cerca de US$ 7.015 à taxa
de dezembro de 2026, o número redondo. Taxas pesquisadas, datadas de
8 de dezembro de 2026 (não são cotações ao vivo): BTC/USD US$ 47.500
(o nível ao vivo, o mesmo da §3.7, da §3.8 e da §3.9), USD/CAD
1,4256, então BTC/CAD = 47.500 × 1,4256 = **67.716,00** — um número
redondo exato, uma coincidência dos dois níveis, não uma escolha de
projeto.

O usuário trava 0,147676 BTC, o HP trava 0,147676 BTC. Total 0,295351
BTC (CAD 20.000).

| Preço do BTC P1 | Variação | Usuário recebe | HP recebe | Retorno do HP |
|---|---|---|---|---|
| 60.944,40 | -10% | 0,164084 BTC = CAD 10.000 | 0,131267 BTC = CAD 8.000 | -20,0% |
| 74.487,60 | +10% | 0,134251 BTC = CAD 10.000 | 0,161101 BTC = CAD 12.000 | +20,0% |
| 33.858,00 | -50% | 0,295351 BTC = CAD 10.000 | 0,000000 BTC = CAD 0 | -100,0% |
| 135.432,00 | +100% | 0,073838 BTC = CAD 10.000 | 0,221513 BTC = CAD 30.000 | +200,0% |

O mesmo cofre, o mesmo retorno 2x do HP, a mesma faixa — só a moeda
mudou. Esse é o ponto da §3.1, agora mostrado para uma oitava moeda.
Um detalhe específico do loonie: o CAD é cotado como o CHF, o JPY e
o BRL — loonies por dólar, não dólares por loonie — então a taxa do
cofre é uma multiplicação, BTC/CAD = BTC/USD × USD/CAD, e o
cruzamento EUR/CAD = EUR/USD × USD/CAD. A aritmética é a mesma; o
sentido vale ser dito para ninguém dividir por hábito. Note também a
própria taxa: USD/CAD 1,4256 está 0,90% abaixo da máxima de 52
semanas de 1,43848 (22 de novembro de 2026), então o projeto é
precificado com o loonie perto do seu ponto mais fraco contra o dólar
no ano (mínima de 52 semanas 1,34818, 29 de janeiro de 2026; USD/CAD
subiu 5,74% no ano). O projeto funciona em qualquer nível; a nota
registra onde o nível estava.

**Preço de referência — a taxa de câmbio diária do Banco do Canadá
como preço de liquidação.** O loonie tem o que a libra, o franco, o
iene e o dólar australiano têm em formas diferentes: uma tabela de
referência de banco central com construção publicada — mas a do
Canadá é um animal diferente. Desde 1º de maio de 2017, o Banco do
Canadá publica uma única taxa de câmbio diária indicativa por moeda,
uma vez por dia até as 16h30 do horário do leste: uma média diária, a
média aparada das cotações indicativas da LSEG coletadas a cada
minuto das 8h às 16h (horário do leste), para 26 moedas (as antigas
taxas de meio-dia e de fechamento foram descontinuadas nessa data). A
taxa fica fixa depois de publicada, que é exatamente a propriedade
que um preço de liquidação de DLC precisa. A nuance honesta, dita com
a mesma clareza que no caso do Banco da Inglaterra, do SNB e do RBA:
o Banco afirma que suas taxas são "apenas indicativas e não se
destinam a servir de referência para a execução de operações de
câmbio" — uma leitura diária de mercado, não um fixing regulado com
construção publicada resistente a manipulação, como a PTAX ou o WMR.
Mas a construção em si é sem dúvida a mais forte das tabelas diárias
deste documento: uma média aparada ao longo de oito horas de cotações
minuto a minuto não pode ser empurrada por uma única impressão, como
pode um instantâneo das 16h. O trade-off é no sentido oposto — uma
média diária não é um instantâneo de nenhum momento, então um cofre
que liquida por ela liquida pelo movimento médio do dia, não pelo
preço em nenhum instante. A sua própria tabela de 8 de dezembro de
2026 traz 1 USD = 1,4256 CAD — a própria taxa de projeto, então, para
o SATCAD, o preço de liquidação e a taxa de projeto são o mesmo
número, e o cruzamento EUR/CAD que ela implica é 1,53965. Assim, os
cofres SATCAD liquidam e rolam pela taxa BTC/CAD baseada no BoC, e a
cunhagem/resgate entre fixações usa o BTC/CAD à vista ao vivo do
conjunto de exchanges (§5). A regra é a mesma que para a PTAX, o WMR,
o BoE, o SNB e o RBA: **o fix fixa o valor devido; uma cotação ao
vivo move o dinheiro.** A publicação das 16h30 serve para uma
rolagem diária. E USD/CAD também é uma das moedas negociadas do WMR,
então o fix WMR das 16h de Londres é a segunda fonte natural para a
revisão de diversidade de oráculos do SATCAD — um ponto para a Fase 1,
não uma decisão tomada aqui.

**Prova de custo, à taxa de dezembro de 2026.** US$ 10.000 → CAD a
USD/CAD 1,4256 (C$ 14.256 brutos): a rota do banco paga a taxa
publicada do Royal Bank of Canada — o maior banco do Canadá publicou
1,3816 CAD por dólar americano na manhã de 8 de dezembro de 2026,
3,13% abaixo da taxa de mercado, mais uma taxa de C$ 45 por
transferência internacional — convertendo a 1,3816 e entregando
líquidos **C$ 13.771,00**; a rota do AMM da SFD entrega líquidos
**C$ 14.248,87**; a rota de cunhagem/resgate entrega líquidos
**C$ 14.227,50**. A economia é de **+C$ 477,87**, cerca de
**US$ 335,21**. A melhor rota fintech para esse par (Wise, taxa de
US$ 35,28 na sua cotação de USD→CAD verificada em 8 de dezembro de
2026) entrega cerca de C$ 14.218,66 — aproximadamente cinco vezes a
taxa do AMM da SFD, e ainda sobre trilhos bancários, liquidando pelo
sistema bancário em vez de atomicamente, 24/7, no Bitcoin. Para o
CAD, a SFD vence em preço e em acesso ao mesmo tempo: o RBC está
perto da ponta cara dos cinco bancos comparados naquele dia — o
National Bank foi o melhor, a 2,28% abaixo do mercado, o Scotiabank
o pior, a 3,17%, a média 2,77% — e a economia cai perto do topo da
faixa do documento, a terceira maior em dólares depois do real e do peso mexicano,
porque até a taxa mais barata dos Big Five ainda está mais de 2% fora
do mercado.

**Verificação de volatilidade — perto do mês mais calmo do documento.** A
faixa USD/CAD de 30 dias até 8 de dezembro de 2026 foi 1,41054–
1,43848, isto é, −1,06% a +0,90% em torno de 1,4256. Um mês de
movimentos reais cabe dentro de ±1,1% — a segunda menor largura de
faixa de 30 dias até aqui, 1,96% da taxa de projeto, atrás só do
iene, com 1,66% (a largura de uma faixa não é a sua maior distância
de um lado só) — bem dentro do gatilho de rolagem de ±30%. Como no BRL, no JPY, na GBP, no CHF e no AUD, a
rolagem é movida pelo BTC, não pelo loonie. Mas o loonie carrega a
sua própria nota honesta: ele é a clássica petromoeda — o petróleo
bruto é a maior exportação do Canadá, então seus termos de troca se
movem com o preço do petróleo — e ele está caindo enquanto seu banco
central aperta: o Banco do Canadá manteve a taxa overnight em 2,50%
em 8 de dezembro de 2026 após subir 25 pontos-base em 28 de outubro
(sua primeira alta desde julho de 2023; prime 4,70%), com uma segunda
alta para 2,75% amplamente esperada na decisão do dia seguinte, e a
moeda ainda assim estava perto da mínima do ano. Juros altos não a
seguraram; o petróleo fez o movimento — o WTI fechou perto de US$
81,28 em 8 de dezembro após quatro quedas seguidas com a oferta
robusta, e o Western Canadian Select, o petróleo pesado que os
produtores canadenses de fato vendem, estava em US$ 59,09 em 7 de
dezembro, um desconto de US$ 22,50 em relação ao WTI. O cruzamento
EUR/CAD às taxas de dezembro de 2026 é 1,53965, então 10.000 SATEUR
→ SATCAD entregam líquidos C$ 15.388,78 no caminho do AMM.

O que falta para o SATCAD é implementação, não projeto: o protótipo
Signet da Fase 1 (§10) e a sua própria revisão de diversidade de
oráculos antes de qualquer lançamento.

### 3.11 SATNZD: a décima quinta moeda mais negociada, projetada (dezembro de 2026)

O SATNZD é a sexta moeda da cauda longa da Fase 5 — e a menor
participação das nove moedas projetadas até aqui, e a primeira
precificada na sua própria mínima de 52 semanas. O dólar
neozelandês é a décima quinta moeda mais negociada do mundo (1,5%
do volume global de FX, BIS Triennial Survey, abril de 2025,
tabelas finais de junho de 2026 — 1,7% em 2022), cerca de US$ 147
bilhões por dia; NZD/USD é o décimo quarto par mais negociado
(1,2%, ~US$ 119 bilhões/dia, dos quais US$ 43 bilhões à vista). A
história do kiwi nessa pesquisa é o mesmo rebaixamento lento do
dólar australiano na §3.9 e do loonie na §3.10: ele caiu de 1,7%
para 1,5% enquanto o mercado crescia 27%. Mas o kiwi completa algo
que as outras duas não completam: ele é a última do conjunto do G10
projetada na época — USD, EUR, JPY, GBP, CHF, AUD, CAD e agora NZD
estão todos projetados, e só a coroa sueca e a coroa norueguesa
seguiam sem projeto (projetadas desde então, na §3.12 e na §3.13).
Esta seção é o seu projeto completo: matemática
do cofre, preço de referência e prova de custo. Todos os números são
verificados pelo `simulate.py`.

**Cofre.** Cunhe **NZ$ 10.000 SATNZD** — cerca de US$ 5.401 à taxa
de dezembro de 2026, o número redondo. Taxas pesquisadas, datadas de
8 de dezembro de 2026 (não são cotações ao vivo): BTC/USD US$ 47.500
(o nível ao vivo, o mesmo da §3.7, da §3.8, da §3.9 e da §3.10),
NZD/USD 0,5401, então BTC/NZD = 47.500 / 0,5401 = **87.946,68**.

O usuário trava 0,113705 BTC, o HP trava 0,113705 BTC. Total 0,227411
BTC (NZ$ 20.000).

| Preço do BTC P1 | Variação | Usuário recebe | HP recebe | Retorno do HP |
|---|---|---|---|---|
| 79.152,01 | -10% | 0,126339 BTC = NZ$ 10.000 | 0,101071 BTC = NZ$ 8.000 | -20,0% |
| 96.741,34 | +10% | 0,103368 BTC = NZ$ 10.000 | 0,124042 BTC = NZ$ 12.000 | +20,0% |
| 43.973,34 | -50% | 0,227411 BTC = NZ$ 10.000 | 0,000000 BTC = NZ$ 0 | -100,0% |
| 175.893,35 | +100% | 0,056853 BTC = NZ$ 10.000 | 0,170558 BTC = NZ$ 30.000 | +200,0% |

O mesmo cofre, o mesmo retorno 2x do HP, a mesma faixa — só a moeda
mudou. Esse é o ponto da §3.1, agora mostrado para uma nona moeda.
Um detalhe específico do kiwi: o NZD é cotado como a GBP, o EUR e o
AUD — dólares por kiwi, não kiwis por dólar — então a taxa do cofre
é uma divisão, BTC/NZD = BTC/USD / NZD/USD, e o cruzamento EUR/NZD
= EUR/USD / NZD/USD. A aritmética é a mesma; o sentido vale ser dito
para ninguém multiplicar por hábito. Note também a própria taxa:
NZD/USD 0,5401 está 0,74% acima da mínima de 52 semanas de 0,53611
(3 de dezembro de 2026), então o projeto é precificado com o kiwi no
seu ponto mais fraco contra o dólar no ano (máxima de 52 semanas
0,60927, 28 de janeiro de 2026; NZD/USD caiu 6,69% no ano). O projeto
funciona em qualquer nível; a nota registra onde o nível estava.

**Preço de referência — a tabela B1 do Reserve Bank of New Zealand
como preço de liquidação.** O kiwi tem o que a libra, o franco, o
iene, o dólar australiano e o loonie têm em formas diferentes: uma
tabela de referência de banco central com construção publicada — mas
a da Nova Zelândia é a mais honesta sobre o que é. O Reserve Bank
publica taxas de câmbio diárias do dólar neozelandês contra 17
moedas (sua série estatística B1), junto com o índice ponderado pelo
comércio, cada dia útil por volta das 15h no horário da Nova
Zelândia. Desde 1º de maio de 2015, as taxas são os fixes das 14h
da WM/LSEG, da Associação de Mercados Financeiros da Nova Zelândia
— uma construção real de fix, produzida pela mesma casa que produz
os fixes do WMR, não um instantâneo tirado pelo próprio banco. A
taxa fica fixa depois de publicada, que é exatamente a propriedade
que um preço de liquidação de DLC precisa. A nuance honesta, dita com
a mesma clareza que no caso do Banco da Inglaterra, do SNB, do RBA e
do Banco do Canadá: a tabela é uma leitura diária de mercado
publicada por um banco central, não um fixing regulado com construção
publicada resistente a manipulação, como a PTAX ou o próprio WMR — o
fix das 14h da WM é um fix comercial, e o RBNZ o republica em vez de
regulá-lo. Mas a construção é sem dúvida a mais limpa das tabelas
diárias deste documento: um fix das 14h da casa do WMR é o mais
próximo que uma tabela de banco central chega de um fix WMR sem ser
um. A sua própria tabela de 8 de dezembro de 2026 traz 1 NZD =
0,5401 USD — a própria taxa de projeto, então, para o SATNZD, o preço
de liquidação e a taxa de projeto são o mesmo número, e o cruzamento
EUR/NZD que ela implica é 1,99963. Assim, os cofres SATNZD liquidam
e rolam pela taxa BTC/NZD baseada no RBNZ, e a cunhagem/resgate entre
fixações usa o BTC/NZD à vista ao vivo do conjunto de exchanges
(§5). A regra é a mesma que para a PTAX, o WMR, o BoE, o SNB, o RBA
e o BoC: **o fix fixa o valor devido; uma cotação ao vivo move o
dinheiro.** A publicação das 15h serve para uma rolagem diária. E
NZD/USD também é uma das moedas negociadas do WMR, então o fix WMR
das 16h de Londres é a segunda fonte natural para a revisão de
diversidade de oráculos do SATNZD — um ponto para a Fase 1, não uma
decisão tomada aqui.

**Prova de custo, à taxa de dezembro de 2026.** US$ 10.000 → NZD a
USD/NZD 1,851509 (NZ$ 18.515,09 brutos): a rota do banco paga a taxa
publicada do ANZ Bank New Zealand — o maior banco do país não
publica uma margem padrão única, mas a taxa de compra do seu quadro
de transferência internacional de dinheiro ficou 1,67–1,71% abaixo
da taxa oficial do RBNZ nos quadros de 9–10 de dezembro de 2026
(compra 1,8139/1,8132 contra a oficial 1,8448), modelada aqui em
1,7% abaixo da oficial, com taxa de transferência digital de NZ$ 0
(tabela de taxas do ANZ em vigor a partir de 1º de dezembro de
2026) — convertendo a 1,7% abaixo da oficial e entregando líquidos
**NZ$ 18.200,33**; a rota do AMM da SFD entrega líquidos
**NZ$ 18.505,83**; a rota de cunhagem/resgate entrega líquidos
**NZ$ 18.478,08**. A economia é de **+NZ$ 305,50**, cerca de
**US$ 165,00**. A melhor rota fintech para esse par (Wise, 0,31% +
US$ 7,34 com financiamento por conta bancária, verificada em
dezembro de 2026, aplicada à taxa do RBNZ de 8 de dezembro) entrega
cerca de NZ$ 18.444,10 — aproximadamente cinco vezes a taxa do AMM
da SFD, e ainda sobre trilhos bancários, liquidando pelo sistema
bancário em vez de atomicamente, 24/7, no Bitcoin. Para o NZD, a SFD
vence em preço e em acesso ao mesmo tempo: a economia cai no meio da
faixa do documento, a sétima maior em dólares, porque a margem de
1,7% do ANZ é mais fina que as margens dos bancos canadense,
britânico e australiano neste documento — só os bancos da coroa norueguesa, do iene e da coroa sueca são mais
baratos — e ainda assim o AMM a supera em NZ$ 305,50.

**Verificação de volatilidade — perto da ponta fraca do seu
próprio ano.** A faixa NZD/USD de 30 dias até 8 de dezembro de 2026
foi 0,53611–0,56496, isto é, −0,74% a +4,60% em torno de 0,5401. Um
mês de movimentos reais cabe dentro de ±4,6% — mais larga que os
±1,1% do loonie, mas bem dentro do gatilho de rolagem de ±30%. A
taxa de projeto está 0,74% acima da sua mínima de 52 semanas, perto
da ponta fraca do seu próprio ano, embora o franco (0,02% da sua
ponta fraca) e o dólar australiano (0,40%) estejam mais perto das
deles. Como
no BRL, no JPY, na GBP, no CHF, no AUD e no CAD, a rolagem é movida
pelo BTC, não pelo kiwi. Mas o kiwi carrega a sua própria nota
honesta: ele é a clássica moeda do leite — o leite é a maior
exportação da Nova Zelândia, NZ$ 23,8 bilhões em 2024, 34% das
exportações de mercadorias, com cerca de 95% da produção de leite
exportada — e ele está caindo enquanto seu banco central aperta: o
Reserve Bank manteve a Taxa Oficial de Juros (OCR) em 2,75% em 8 de
dezembro de 2026 e subiu 25 pontos-base para 3,00% no dia seguinte,
sua terceira alta desde o início do conflito no Oriente Médio, com
pico projetado de cerca de 3,50% no fim de 2027 e inflação anual
esperada em 4,3% no trimestre de dezembro. Juros altos não o
seguraram; o preço do leite e o apetite por risco fizeram o
movimento — o kiwi ponderado pelo comércio havia caído cerca de 5%
desde setembro, e o NZD/USD cerca de 7,9% desde o Relatório de
Política Monetária de setembro. O cruzamento EUR/NZD às taxas de
dezembro de 2026 é 1,99963, então 10.000 SATEUR → SATNZD entregam
líquidos NZ$ 19.986,30 no caminho do AMM.

O que falta para o SATNZD é implementação, não projeto: o protótipo
Signet da Fase 1 (§10) e a sua própria revisão de diversidade de
oráculos antes de qualquer lançamento.

### 3.12 SATSEK: a décima terceira moeda mais negociada, projetada (dezembro de 2026)

O SATSEK é a sétima moeda da cauda longa da Fase 5 — e a única
moeda do top 20 da pesquisa do BIS cujo volume caiu. A coroa sueca
é a décima terceira moeda mais negociada do mundo (1,7% do volume
global de FX, BIS Triennial Survey, abril de 2025, tabelas finais
de junho de 2026 — 2,2% em 2022), cerca de US$ 158 bilhões por
dia; USD/SEK é o décimo terceiro par mais negociado (1,1%, ~US$
102 bilhões/dia). A história da coroa nessa pesquisa é única neste
documento: todas as outras moedas do top 20 cresceram, algumas em
dois dígitos, e a coroa encolheu 5,4% em dólares (US$ 167 bilhões
para US$ 158 bilhões) enquanto o mercado crescia 27%. Mas a coroa
completa algo que nenhuma outra moeda deste documento completa: com
ela, nove das dez moedas do G10 estão projetadas — USD, EUR, JPY,
GBP, CHF, AUD, CAD, NZD e agora SEK — e a §3.13 completa o
conjunto com a NOK. Esta seção é o seu projeto completo: matemática do
cofre, preço de referência e prova de custo. Todos os números são
verificados pelo `simulate.py`.

**Cofre.** Cunhe **kr 10.000 SATSEK** — cerca de US$ 966 à taxa de
dezembro de 2026, o número redondo. Taxas pesquisadas, datadas de
8 de dezembro de 2026 (não são cotações ao vivo): BTC/USD US$
47.500 (o nível ao vivo, o mesmo da §3.7, da §3.8, da §3.9, da §3.10
e da §3.11), USD/SEK 10,3554, então BTC/SEK = 47.500 × 10,3554 =
**491.881,50**.

O usuário trava 0,020330 BTC, o HP trava 0,020330 BTC. Total
0,040660 BTC (kr 20.000).

| Preço do BTC P1 | Variação | Usuário recebe | HP recebe | Retorno do HP |
|---|---|---|---|---|
| 442.693,35 | -10% | 0,022589 BTC = kr 10.000 | 0,018071 BTC = kr 8.000 | -20,0% |
| 541.069,65 | +10% | 0,018482 BTC = kr 10.000 | 0,022178 BTC = kr 12.000 | +20,0% |
| 245.940,75 | -50% | 0,040660 BTC = kr 10.000 | 0,000000 BTC = kr 0 | -100,0% |
| 983.763,00 | +100% | 0,010165 BTC = kr 10.000 | 0,030495 BTC = kr 30.000 | +200,0% |

O mesmo cofre, o mesmo retorno 2x do HP, a mesma faixa — só a moeda
mudou. Esse é o ponto da §3.1, agora mostrado para uma décima
moeda. Um detalhe específico da coroa: a SEK é cotada como o BRL, o
JPY e o CAD — coroas por dólar, não dólares por coroa — então a
taxa do cofre é uma multiplicação, BTC/SEK = BTC/USD × USD/SEK, e o
cruzamento EUR/SEK = EUR/USD × USD/SEK. A aritmética é a mesma; o
sentido vale ser dito para ninguém dividir por hábito. Note também
a própria taxa: USD/SEK 10,3554 está 0,79% abaixo da máxima de 52
semanas de 10,43792 (3 de dezembro de 2026), então o projeto é
precificado com a coroa no seu ponto mais fraco contra o dólar no
ano (mínima de 52 semanas 8,7385, 26 de janeiro de 2026; USD/SEK
subiu 11,59% no ano, 12,25% no acumulado do ano). O projeto funciona
em qualquer nível; a nota registra onde o nível estava.

**Preço de referência — a taxa do Riksbank como preço de
liquidação, e a taxa não é do Riksbank.** A coroa tem o que nenhuma
outra moeda deste documento tem: uma tabela de referência de banco
central cujo próprio banco diz que não define as taxas. Desde 27 de
novembro de 2023, as taxas de câmbio publicadas pelo Sveriges
Riksbank são definidas pelo Banco Central Europeu — o procedimento
diário de concertação, normalmente por volta das 14:10 (horário da
Europa Central) — e convertidas pelo Riksbank para taxas contra a
coroa sueca, publicadas cada dia útil sueco às 16:15. São taxas
médias de mercado, e o Riksbank afirma com clareza que são apenas
indicativas e "não devem ser usadas para fins transacionais". A
nuance honesta, dita com a mesma clareza que no caso do Banco da
Inglaterra, do SNB, do RBA, do Banco do Canadá e do RBNZ: o banco
central da Suécia não produz fixação própria — ele republica a de
Frankfurt — e o USD/SEK nem é cotado diretamente pelo BCE, ele é
derivado como EUR/SEK dividido por EUR/USD. Mas a taxa fica fixa
depois de publicada às 16:15, que é exatamente a propriedade que um
preço de liquidação de DLC precisa, e a construção é a mais
transparente das tabelas diárias deste documento: um horário
nomeado, um procedimento nomeado, um administrador nomeado. A sua
própria tabela de 8 de dezembro de 2026 traz 1 USD = 10,3554 SEK —
a própria taxa de projeto, então, para o SATSEK, o preço de
liquidação e a taxa de projeto são o mesmo número. Uma consequência
da derivação vale ser dita, porque o documento calcula cada
cruzamento a partir do seu EUR/USD de projeto de 1,08: o EUR/SEK
oficial de 8 de dezembro de 2026 é 11,2315, o que implica EUR/USD
1,0846, então o cruzamento EUR/SEK do documento (11,183832) fica
0,42% abaixo da tabela oficial. Essa é a mesma convenção de todos
os cruzamentos anteriores deste documento, e a diferença é registrada
aqui em vez de escondida. Assim, os cofres SATSEK liquidam e rolam
pela taxa BTC/SEK baseada no Riksbank, e a cunhagem/resgate entre
fixações usa o BTC/SEK à vista ao vivo do conjunto de exchanges
(§5). A regra é a mesma que para a PTAX, o WMR, o BoE, o SNB, o RBA,
o BoC e o RBNZ: **o fix fixa o valor devido; uma cotação ao vivo
move o dinheiro.** A publicação das 16:15 serve para uma rolagem
diária. E USD/SEK também é uma das moedas negociadas do WMR, então
o fix WMR das 16h de Londres é a segunda fonte natural para a
revisão de diversidade de oráculos do SATSEK — um ponto para a Fase
1, não uma decisão tomada aqui.

**Prova de custo, à taxa de dezembro de 2026.** US$ 10.000 → SEK a
USD/SEK 10,3554 (kr 103.554,00 brutos): a rota do banco paga o
quadro à vista do SEB — o Skandinaviska Enskilda Banken, um dos
maiores bancos da Suécia, publica taxas avista para pagamentos e
transferências, atualizadas a cada meia hora em dias de negociação;
o seu quadro de USD capturado em 8 de dezembro de 2026 às 20:52 UTC
trazia compra 10,2664, venda 10,4187, um spread de 1,47% contra a
oficial 10,3554. O cliente vende dólares, então o banco compra a
10,2664 — 0,86% abaixo da oficial, a terceira margem bancária mais fina
deste documento (depois dos 0,28% da coroa norueguesa e dos 0,62% do iene; ANZ 1,7%, UBS 1,70%, CommBank 2,5%, RBC 3,13% são mais largas),
sem taxa de transferência separada modelada: a taxa do quadro avista
carrega o custo — convertendo à taxa de compra e entregando líquidos
**kr 102.664,00**; a rota do AMM da SFD entrega líquidos
**kr 103.502,22**; a rota de cunhagem/resgate entrega líquidos
**kr 103.347,00**. A economia é de **+kr 838,22**, cerca de
**US$ 80,95**. A melhor rota fintech para esse par (Wise, 0,30% +
US$ 7,60 com financiamento por transferência bancária — um ajuste de
dois pontos a partir de cotações de dezembro de 2026 pela API de
comparação da Wise: US$ 10,59 sobre US$ 1.000, US$ 15,07 sobre US$
2.500, US$ 22,55 sobre US$ 5.000, todas à taxa média de mercado —
aplicada à taxa do Riksbank de 8 de dezembro) entrega cerca de
kr 103.164,64 — aproximadamente sete vezes e meia a taxa do AMM da
SFD, e ainda sobre trilhos bancários, liquidando pelo sistema
bancário em vez de atomicamente, 24/7, no Bitcoin. Para a SEK, a SFD
vence em preço e em acesso ao mesmo tempo: a economia cai em oitavo
lugar em dólares no documento, a terceira menor, à frente só do iene e da coroa norueguesa
— porque os 0,86% do SEB são a terceira margem bancária mais fina do documento, depois dos 0,28% da coroa norueguesa e dos 0,62% do iene — e
ainda assim o AMM a supera em kr 838,22.

**Verificação de volatilidade — a segunda maior largura de faixa
de 30 dias do documento até então.** A faixa USD/SEK de 30 dias até 8 de dezembro de 2026
foi 9,76198–10,43792, isto é, −5,73% a +0,80% em torno de 10,3554.
Um mês de movimentos reais cabe dentro de ±5,8% — 6,53% da taxa de
projeto de largura, atrás só do real, com 7,71%, mas bem dentro do
gatilho de rolagem de ±30%. Como no BRL, no JPY, na GBP, no CHF, no AUD, no
CAD e no NZD, a rolagem é movida pelo BTC, não pela coroa. Mas a
coroa carrega a sua própria nota honesta: ela é a clássica moeda de
exportação industrial — veículos, máquinas e equipamentos de
telecomunicações dominam as exportações da Suécia, então seus termos
de troca se movem com a demanda mundial por manufaturados — e ela
está caindo enquanto seu banco central aperta: o Riksbank elevou sua
taxa básica para 2,00% em 4 de novembro de 2026, sua primeira alta em
três anos, com nova alta esperada no próximo ano, e a coroa ainda
assim marcou seu nível mais fraco do ano um mês depois — USD/SEK
subiu 4,73% em um mês (a coroa em si caiu 4,52%: uma moeda vale
1/(1+x) depois que o par dela sobe x) e 12,25% no acumulado do ano. Juros altos não
a seguraram; o apetite por risco e o dólar fizeram o movimento — a
mesma história do kiwi, do dólar australiano e do loonie, só que com
a terceira margem bancária mais fina do documento. E a história é instrutiva:
de setembro de 2023 a janeiro de 2024, o Riksbank vendeu US$ 8
bilhões e € 2 bilhões contra coroas, protegendo cerca de um quarto
das suas reservas cambiais de SEK 430 bilhões e mantendo a proteção
por meio de swaps de câmbio — oficialmente gestão de risco,
amplamente lida como intervenção disfarçada depois que o EUR/SEK
atingiu 11,9872 em 18 de setembro de 2023, seu nível mais fraco já
registrado, a um triz de 12 — e a coroa ainda passou 2026 caindo até o seu nível
mais fraco do ano. O banco central mais antigo do mundo (1668) também
não conseguiu segurá-la vendendo dólares. O cruzamento EUR/SEK às
taxas de dezembro de 2026 é 11,183832, então 10.000 SATEUR → SATSEK
entregam líquidos kr 111.782,40 no caminho do AMM.

O que falta para o SATSEK é implementação, não projeto: o protótipo
Signet da Fase 1 (§10) e a sua própria revisão de diversidade de
oráculos antes de qualquer lançamento.

### 3.13 SATNOK: a décima sexta moeda mais negociada, projetada (dezembro de 2026)

O SATNOK é a oitava moeda da cauda longa da Fase 5 — e a última
moeda do G10. A coroa norueguesa é a décima sexta moeda mais
negociada do mundo (1,3% do volume global de FX, BIS Triennial
Survey, abril de 2025, tabelas finais de junho de 2026 — 1,7% em
2022), cerca de US$ 127 bilhões por dia; USD/NOK é um dos vinte
pares mais negociados (0,9%, ~US$ 83 bilhões/dia). A história da
coroa nessa pesquisa é a mesma demissão lenta da coroa sueca na
§3.12 e do kiwi na §3.11: o volume ficou praticamente estável em
dólares (cerca de US$ 127 bilhões, o mesmo de 2022) enquanto o
mercado crescia 27%, então sua participação caiu 0,4 ponto. Mas a
coroa completa algo que nenhuma outra moeda deste documento completa:
com ela, as dez moedas do G10 estão projetadas — USD, EUR, JPY, GBP,
CHF, AUD, CAD, NZD, SEK e agora NOK. Esta seção é o seu projeto
completo: matemática do cofre, preço de referência e prova de custo.
Todos os números são verificados pelo `simulate.py`.

**Cofre.** Cunhe **kr 10.000 SATNOK** — cerca de US$ 1.014 à taxa de
dezembro de 2026, o número redondo. Taxas pesquisadas, datadas de
8 de dezembro de 2026 (não são cotações ao vivo): BTC/USD US$
47.500 (o nível ao vivo, o mesmo da §3.7, da §3.8, da §3.9, da §3.10,
da §3.11 e da §3.12), USD/NOK 9,8612, então BTC/NOK =
47.500 × 9,8612 = **468.407,00**.

O usuário trava 0,021349 BTC, o HP trava 0,021349 BTC. Total
0,042698 BTC (kr 20.000).

| Preço do BTC P1 | Variação | Usuário recebe | HP recebe | Retorno do HP |
|---|---|---|---|---|
| 421.566,30 | -10% | 0,023721 BTC = kr 10.000 | 0,018977 BTC = kr 8.000 | -20,0% |
| 515.247,70 | +10% | 0,019408 BTC = kr 10.000 | 0,023290 BTC = kr 12.000 | +20,0% |
| 234.203,50 | -50% | 0,042698 BTC = kr 10.000 | 0,000000 BTC = kr 0 | -100,0% |
| 936.814,00 | +100% | 0,010674 BTC = kr 10.000 | 0,032023 BTC = kr 30.000 | +200,0% |

O mesmo cofre, o mesmo retorno 2x do HP, a mesma faixa — só a moeda
mudou. Esse é o ponto da §3.1, agora mostrado para uma décima
primeira moeda. Um detalhe específico da coroa: a NOK é cotada como
o BRL, o JPY, o CAD e a SEK — coroas por dólar, não dólares por
coroa — então a taxa do cofre é uma multiplicação, BTC/NOK = BTC/USD
× USD/NOK, e o cruzamento EUR/NOK = EUR/USD × USD/NOK. A aritmética
é a mesma; o sentido vale ser dito para ninguém dividir por hábito.
Note também a própria taxa: USD/NOK 9,8612 está 7,81% acima da
mínima de 52 semanas de 9,14688 (11 de maio de 2026) e 3,73% abaixo
da máxima de 52 semanas de 10,24306 (17 de dezembro de 2025), então
o projeto é precificado no meio da faixa do seu próprio ano — nem
numa mínima como o kiwi, nem numa máxima como a coroa sueca (USD/NOK
subiu 3,61% no mês, caiu 2,32% no ano). O projeto funciona em
qualquer nível; a nota registra onde o nível estava.

**Preço de referência — a taxa do Norges Bank como preço de
liquidação, e a taxa é uma taxa média, não um preço de transação.**
A coroa tem o que a coroa sueca tem de outra forma: uma tabela de
referência de banco central com uma construção publicada — mas a da
Noruega é a mais explícita sobre o que ela não é. O Norges Bank
publica taxas de câmbio diárias de cerca de 40 moedas em cada dia
útil: taxas médias, o ponto médio entre as taxas de compra e venda
no mercado interbancário num dado momento, baseadas nas taxas de
mercado observadas por volta das 14:15 (horário da Europa Central),
publicadas por volta das 16:00 (horário da Europa Central). O banco
diz com clareza que as taxas "servem apenas como indicação e não
vinculam o Norges Bank nem outros bancos". A nuance honesta, dita
com a mesma clareza que no caso do Banco da Inglaterra, do SNB, do
RBA, do Banco do Canadá, do RBNZ e do Riksbank: a tabela é uma
leitura diária de mercado publicada por um banco central, não um fix
regulado com uma construção publicada e resistente a manipulação como
a PTAX ou o próprio WMR. E o próprio valor em USD é derivado: o
USD/NOK 9,8612 da tabela é igual ao EUR/NOK 10,6955 da concertação
do BCE do mesmo dia dividido pelo EUR/USD 1,0846 — a mesma derivação
da taxa em USD da SEK na §3.12. Uma consequência da derivação vale
ser dita, porque o documento calcula cada cruzamento a partir do seu
EUR/USD de projeto de 1,08: o EUR/NOK oficial de 8 de dezembro de
2026 é 10,6955, o que implica EUR/USD 1,0846, então o cruzamento
EUR/NOK do documento (10,650096) fica 0,42% abaixo da tabela oficial
— a mesma diferença de 0,42% da SEK, porque ambas derivam do mesmo
EUR/USD implícito de 1,0846. Essa é a mesma convenção de todos os
cruzamentos anteriores deste documento, e a diferença é registrada
aqui em vez de escondida. Mas a taxa fica fixa depois de publicada
por volta das 16:00, que é exatamente a propriedade que um preço de
liquidação de DLC precisa. A sua própria tabela de 8 de dezembro de
2026 traz 1 USD = 9,8612 NOK — a própria taxa de projeto, então,
para o SATNOK, o preço de liquidação e a taxa de projeto são o mesmo
número. Assim, os cofres SATNOK liquidam e rolam pela taxa BTC/NOK
baseada no Norges Bank, e a cunhagem/resgate entre fixações usa o
BTC/NOK à vista ao vivo do conjunto de exchanges (§5). A regra é a
mesma que para a PTAX, o WMR, o BoE, o SNB, o RBA, o BoC, o RBNZ e o
Riksbank: **o fix fixa o valor devido; uma cotação ao vivo move o
dinheiro.** A publicação por volta das 16:00 serve para uma rolagem
diária. E USD/NOK também é uma das moedas negociadas do WMR, então
o fix WMR das 16h de Londres é a segunda fonte natural para a
revisão de diversidade de oráculos do SATNOK — um ponto para a Fase
1, não uma decisão tomada aqui.

**Prova de custo, à taxa de dezembro de 2026.** US$ 10.000 → NOK a
USD/NOK 9,8612 (kr 98.612,00 brutos): a rota do banco paga o quadro
de transferência do DNB — o DNB, o maior banco da Noruega, define
suas taxas de transferência (overførsel) uma vez por dia às 09:00;
seu quadro de USD de 8 de dezembro de 2026 trazia compra 9,8340,
venda 9,9280, um spread de 0,95% contra a oficial de 9,8612. O
cliente vende dólares, então o banco compra a 9,8340 — 0,28% abaixo
da oficial, a margem bancária mais fina deste documento (os 0,86%
do SEB eram a mais fina), sem taxa de transferência separada
modelada: a taxa do quadro carrega o custo, a mesma convenção da SEK
— convertendo à taxa de compra e entregando líquidos
**kr 98.340,00**; a rota do AMM da SFD entrega líquidos
**kr 98.562,69**; a rota de cunhagem/resgate entrega líquidos
**kr 98.414,87**. A economia é de **+kr 222,69**, cerca de
**US$ 22,58**. A melhor rota fintech para esse par (Wise, 0,39% numa
única cotação de dezembro de 2026 — US$ 27,10 sobre US$ 7.000 à taxa
média de mercado, com financiamento por transferência bancária —
aplicada à taxa do Norges Bank de 8 de dezembro) entrega cerca de
kr 98.230,23 — menos que o banco. Essa é a primeira moeda deste
documento em que o banco supera a melhor rota fintech, e isso
acontece porque a margem de 0,28% do DNB é mais fina que a taxa de
0,39% da Wise: a vantagem da fintech desaparece quando a margem do
banco é mais fina que a sua taxa. Para a NOK, a SFD vence em preço e
em acesso ao mesmo tempo, mas pela menor margem do documento — a
economia cai em último lugar em dólares, à frente de nada, porque o
DNB é o banco mais barato do documento — e ainda assim o AMM a
supera em kr 222,69, e supera a Wise em kr 332,46.

**Verificação de volatilidade — a menor economia do documento.** A
faixa USD/NOK de 30 dias até 8 de dezembro de 2026 foi
9,38746–9,95737, isto é, −4,80% a +0,98% em torno de 9,8612. Um mês
de movimentos reais cabe dentro de ±4,9% — mais larga que os ±1,1%
do loonie e os ±4,6% do kiwi, mas bem dentro do gatilho de rolagem
de ±30%. Como no BRL, no JPY, na GBP, no CHF, no AUD, no CAD, no
NZD e na SEK, a rolagem é movida pelo BTC, não pela coroa. Mas a
coroa carrega a sua própria nota honesta: ela é a clássica moeda do
petróleo — petróleo e gás foram 22,7% do valor agregado da Noruega e
cerca de 57% das suas exportações de mercadorias em 2025, e o gás
norueguês forneceu mais de 30% do consumo de gás da União Europeia
e do Reino Unido em 2025, fazendo da Noruega a maior fornecedora de
gás da Europa — e ela está caindo enquanto seu banco central aperta
e o petróleo fica perto de US$ 98 o barril: o Norges Bank manteve
sua taxa básica em 4,50% em 8 de dezembro de 2026 (subiu 25
pontos-base em 24 de setembro, sua segunda alta do ciclo; próxima
decisão em 17 de dezembro), com o Brent a US$ 98,28 o barril em 1º
de dezembro, 53% acima do ano anterior — e a coroa ainda assim caiu
3,48% em um mês (USD/NOK subiu 3,61%). Juros altos e petróleo alto não a seguraram; o
apetite por risco e o dólar fizeram o movimento — a mesma história
do kiwi, do dólar australiano, do loonie e da coroa sueca, só que com
a margem bancária mais fina do documento e a menor economia. E a
história é instrutiva no sentido contrário: a Noruega guardou o
dinheiro do petróleo em vez de gastá-lo — o Fundo Governamental de
Pensão Global, o maior fundo soberano do mundo, valia
NOK 22.014 bilhões em 30 de setembro de 2026, cerca de
US$ 2,2 trilhões, com cerca de 1,5% de todas as ações listadas do
mundo, e a regra fiscal permite ao orçamento gastar só cerca de 3%
dele por ano (2,8% no orçamento de 2026). O país que melhor geriu
uma bonança de petróleo ainda assim não consegue segurar sua moeda
subindo os juros. O cruzamento EUR/NOK às taxas de dezembro de 2026
é 10,650096, então 10.000 SATEUR → SATNOK entregam líquidos
kr 106.447,71 no caminho do AMM.

O que falta para o SATNOK é implementação, não projeto: o protótipo
Signet da Fase 1 (§10) e a sua própria revisão de diversidade de
oráculos antes de qualquer lançamento.

### 3.14 SATMXN: a décima quarta moeda mais negociada, projetada (dezembro de 2026)

O SATMXN é a nona moeda da cauda longa da Fase 5 — e a primeira
projetada depois que o conjunto do G10 foi concluído, e a segunda
moeda de mercado emergente depois do SATBRL. O peso mexicano é a
décima quarta moeda mais negociada do mundo (1,6% do volume global
de FX, cerca de US$ 153 bilhões por dia — comunicado do Banxico
sobre o BIS Triennial Survey, abril de 2025; a tabela líquida
(net-net) traz 1,55%, US$ 147 bilhões), subindo da décima sexta
posição (1,5%, ~US$ 114 bilhões) em 2022, uma alta de 35% no volume
enquanto o mercado crescia 27%; USD/MXN é um dos vinte pares mais
negociados (1,5%, ~US$ 140 bilhões/dia). O peso é a moeda
latino-americana mais negociada e a terceira entre os mercados
emergentes, depois do renminbi e da rúpia; 82% do seu volume acontece
fora do México, e o volume local é de cerca de US$ 28 bilhões por
dia. Esta seção é o seu projeto completo: matemática do cofre, preço
de referência e prova de custo. Todos os números são verificados pelo
`simulate.py`.

**Cofre.** Cunhe **Mex$ 10.000 SATMXN** — cerca de US$ 506,10 à taxa
de dezembro de 2026, o número redondo. Taxas pesquisadas, datadas de
9 de dezembro de 2026 (não são cotações ao vivo): BTC/USD
US$ 49.342,13 (fechamento diário do BTC/USDT na Binance, Finnhub —
a primeira seção precificada pelo fechamento do dia em vez de um
nível redondo ao vivo; o BTC está 3,88% acima do nível de
US$ 47.500 usado na §3.7–§3.13, depois de um dia de
US$ 46.830,64–49.499,00; ao vivo, no momento da redação,
~US$ 50.200), USD/MXN 19,7590, então BTC/MXN =
49.342,13 × 19,7590 = **974.951,15**.

O usuário trava 0,010257 BTC, o HP trava 0,010257 BTC. Total
0,020514 BTC (Mex$ 20.000).

| Preço do BTC P1 | Variação | Usuário recebe | HP recebe | Retorno do HP |
|---|---|---|---|---|
| 877.456,03 | -10% | 0,011397 BTC = Mex$ 10.000 | 0,009117 BTC = Mex$ 8.000 | -20,0% |
| 1.072.446,26 | +10% | 0,009324 BTC = Mex$ 10.000 | 0,011189 BTC = Mex$ 12.000 | +20,0% |
| 487.475,57 | -50% | 0,020514 BTC = Mex$ 10.000 | 0,000000 BTC = Mex$ 0 | -100,0% |
| 1.949.902,29 | +100% | 0,005128 BTC = Mex$ 10.000 | 0,015385 BTC = Mex$ 30.000 | +200,0% |

O mesmo cofre, o mesmo retorno 2x do HP, a mesma faixa — só a moeda
mudou. Esse é o ponto da §3.1, agora mostrado para uma décima
segunda moeda. Um detalhe específico do peso: o MXN é cotado como o
BRL, o JPY, o CAD, a SEK e a NOK — pesos por dólar, não dólares por
peso — então a taxa do cofre é uma multiplicação, BTC/MXN = BTC/USD
× USD/MXN, e o cruzamento EUR/MXN = EUR/USD × USD/MXN. A aritmética
é a mesma; o sentido vale ser dito para ninguém dividir por hábito.
Note também a própria taxa: USD/MXN 19,7590 está 17,22% acima da
mínima de 52 semanas de 16,85701 (3 de setembro de 2026) e 1,03%
abaixo da máxima de 52 semanas de 19,9656 (7 de dezembro de 2026),
então o projeto é precificado perto do topo do seu próprio ano,
perto — mas não no — peso mais fraco do ano (USD/MXN subiu 6,4% no
mês, o peso em si caiu 6,0%, 13,71% em seis
meses, 9,07% no ano). O projeto funciona em qualquer nível; a nota
registra onde o nível estava.

**Preço de referência — o FIX do Banxico como preço de liquidação,
e o FIX é uma taxa de liquidação legal com uma defasagem de dois
dias.** O peso tem o que nenhuma outra moeda deste documento tem:
uma taxa de banco central que de fato liquida obrigações por força
de lei. O Banco de México determina o FIX em cada dia útil como uma
média das cotações do mercado atacadista de câmbio para operações
com liquidação em 48 horas; ele informa o FIX a partir das 12:00
(horário da Cidade do México), publica-o no Diario Oficial de la
Federación um dia útil depois da determinação, e a taxa liquida
obrigações denominadas em dólares pagáveis no México no dia seguinte
a essa publicação (Circular 3/2012, Título III, Capítulo V; série
SF43718 do SIE). A nuance honesta, dita com a mesma clareza que no
caso do Banco da Inglaterra, do SNB, do RBA, do Banco do Canadá, do
RBNZ, do Riksbank e do Norges Bank: o FIX é uma média atacadista,
não um preço de transação — mas, ao contrário de todas as outras
tabelas deste documento, ele não é "apenas indicativo": é a taxa que
a lei nomeia para liquidar dívidas em dólares no México. O problema
é o calendário. O FIX tem três datas, e elas não são o mesmo dia: o
FIX determinado em 9 de dezembro de 2026 é 19,7590 — a própria taxa
de projeto, então, para o SATMXN, o preço de liquidação e a taxa de
projeto são o mesmo número — mas ele é publicado no Diario Oficial
em 10 de dezembro e liquida obrigações pagáveis em 11 de dezembro;
o FIX que liquidou obrigações em 9 de dezembro foi 19,8195,
determinado em 7 de dezembro. Ou seja, um cofre que liquida "pelo
FIX" liquida por um preço determinado dois dias antes. Esse é o fix
mais lento do documento — PTAX, WMR, BoE, SNB, RBA, BoC, RBNZ,
Riksbank e Norges Bank publicam todos no mesmo dia em que
determinam — e o projeto de oráculo tem de escolher: aceitar o FIX
de T−2 como preço de liquidação (o valor devido é fixado por lei; o
dinheiro continua se movendo pela taxa ao vivo, a regra do
documento), ou usar a taxa de fechamento do dia (tipo de cambio de
cierre de jornada, metodologia alterada em 1º de novembro de 2021,
publicada por volta das 14:10) como complemento no mesmo dia. Isso é
um ponto para a Fase 1, não uma decisão tomada aqui. Conferências em
9 de dezembro: o fechamento OANDA da Finnhub foi 19,8117 (+0,27%
acima do FIX), a referência do BCE 19,7963, e a taxa de fechamento
do próprio Banxico 19,7740 — o FIX fica dentro de 0,27% de três
leituras independentes. E USD/MXN também é uma das moedas
negociadas do WMR, então o fix WMR das 16h de Londres é a segunda
fonte natural para a revisão de diversidade de oráculos do SATMXN.
A determinação por volta das 12:00 e a publicação no dia seguinte
servem para uma rolagem diária, com a defasagem de dois dias
carregada abertamente no projeto.

**Prova de custo, à taxa de dezembro de 2026.** US$ 10.000 → MXN a
USD/MXN 19,7590 (Mex$ 197.590,00 brutos): a rota do banco paga o
quadro de balcão (ventanilla) do BBVA México — o BBVA México, o
maior banco do México, publica um preço de compra e um de venda
para dólares; seu quadro de 9 de dezembro de 2026, lido às 15:37,
trazia compra 18,9100, venda 20,0600, um spread de 5,90% contra o
FIX. O cliente vende dólares, então o banco compra a 18,9100 —
4,30% abaixo do FIX, a margem bancária mais larga deste documento
(os 3,13% do RBC eram a mais larga), sem taxa de transferência
separada modelada: a taxa do quadro carrega o custo, a mesma
convenção da SEK e da NOK — convertendo à taxa de compra e
entregando líquidos **Mex$ 189.100,00**; a rota do AMM da SFD
entrega líquidos **Mex$ 197.491,21**; a rota de cunhagem/resgate
entrega líquidos **Mex$ 197.195,02**. A economia é de
**+Mex$ 8.391,21**, cerca de **US$ 424,68**. A melhor rota fintech
para esse par (Wise, 0,68% numa cotação ao vivo de novembro de 2026
— US$ 67,57 sobre US$ 10.000 à taxa média de mercado, índice Glide
True Cost, 21 de novembro de 2026 — aplicada ao FIX de 9 de
dezembro) entrega cerca de Mex$ 196.254,88 — melhor que o banco por
uma margem larga, mas ainda Mex$ 1.236,32 abaixo do AMM (a partir
dos líquidos exatos, não da diferença dos arredondados). Ao
contrário da NOK, o banco não supera a Wise aqui: a fintech vence o
banco, e a SFD vence os dois. Para o MXN, a SFD vence em preço e em
acesso ao mesmo tempo, pela segunda maior economia em dólares do
documento, depois do real — porque o spread de balcão é largo mesmo
na moeda de mercado emergente mais negociada do mundo. A faixa entre
os bancos mostra que a escolha do BBVA não é seletiva: em
7 de dezembro, o Banamex comprava dólares a 19,22, o BBVA a 18,86,
o Banorte a 18,65 e o Banco Azteca a 18,50 (El Imparcial) — os 18,91
do BBVA em 9 de dezembro ficam na mesma faixa, e até a melhor compra
daquele dia, os 19,22 do Banamex, estava 3,49% abaixo do FIX
determinado naquele dia (19,9158).

**Verificação de volatilidade — a segunda maior largura de faixa
de 30 dias do documento.** A faixa USD/MXN de 30 dias até 9 de dezembro de 2026
foi 18,4197–19,8515 (fechamentos diários, OANDA da Finnhub, 9 de
novembro–9 de dezembro de 2026), isto é, −6,78% a +0,47% em torno de
19,7590. Um mês de movimentos reais cabe dentro de ±6,8% — 7,25%
da taxa de projeto de largura, atrás só do real, com 7,71%, mas bem
dentro do gatilho de rolagem de ±30%. Como no BRL, no JPY, na GBP,
no CHF, no AUD, no CAD, no NZD, na SEK e na NOK, a rolagem é movida
pelo BTC, não pelo peso. Mas o peso carrega a sua própria nota
honesta: ele está caindo enquanto seu banco central corta os juros e
o Fed sobe — o Banxico cortou sua taxa básica para 6,25% em
5 de novembro de 2026 (−25 pontos-base; próxima decisão em
17 de dezembro), enquanto o Federal Reserve subiu 25 pontos-base em
9 de dezembro de 2026, o dia deste projeto — a imagem espelhada da
coroa norueguesa e da coroa sueca, que caíram enquanto seus bancos
centrais subiam os juros. E os analistas estavam atrás do movimento:
a pesquisa de novembro do Banxico com economistas do setor privado
colocou a mediana da previsão para o fim de 2026 em 18,93 pesos por
dólar, elevada de 18,39 — a taxa real é 19,76. O dólar ganhou 17,2%
sobre o peso desde a mínima de setembro (16,85701 em 3 de setembro),
e a taxa de projeto fica 1,03% abaixo da máxima do ano (19,9656 em
7 de dezembro). Cortar os juros com o Fed subindo também não o
segurou; o dólar fez o movimento — a mesma história do kiwi, do
dólar australiano, do loonie, da coroa sueca e da coroa norueguesa,
só que com a margem bancária mais larga do documento e a segunda
maior economia em dólares. O cruzamento EUR/MXN às taxas de dezembro
de 2026 é 21,33972, então 10.000 SATEUR → SATMXN entregam líquidos
Mex$ 213.290,50 no caminho do AMM.

O que falta para o SATMXN é implementação, não projeto: o protótipo
Signet da Fase 1 (§10) e a sua própria revisão de diversidade de
oráculos antes de qualquer lançamento — incluindo a defasagem de dois
dias do FIX, que a revisão precisa resolver.

## 4. O Forex DEX: dois caminhos de execução

### 4.1 Caminho A — Arbitragem por cunhagem/resgate (sempre disponível, sem pool)

Para trocar SATX → SATY:

1. Queime `A` SATX no rollup.
2. O cofre fecha ao TWAP atual de BTC/X; você recebe `A / P_X` BTC.
3. Cunhe SATY com esse BTC ao TWAP atual de BTC/Y; você recebe
   `A * (P_Y / P_X)` SATY, menos as taxas.

A taxa cruzada implícita é `P_Y / P_X`. Para EUR → USD com as taxas
ilustrativas: `P_USD / P_EUR = 90.000 / 83.333,33 = 1,08`.
Logo € 10.000 → US$ 10.800 brutos.

Taxas neste caminho: resgate 0,10% + cunhagem 0,10% = **0,20%** no total.
Em € 10.000 → US$ 10.800 brutos, o líquido é **US$ 10.778,41**.
Mais lento que um pool (duas operações de cofre), mas sempre disponível,
mesmo para um par sem pool. É também a arbitragem que mantém todo pool
honesto: se um pool cota pior que a taxa de cunhagem/resgate por mais que
a diferença de taxas, arbitradores cunham e resgatam contra ele até
corrigir.

### 4.2 Caminho B — Pools AMM (instantâneo, 0,05%)

Pools de liquidez concentrada SATX/SATY, centrados na taxa cruzada do
oráculo, recentrados automaticamente conforme a taxa do oráculo se move.
Uma troca é uma transação no rollup: instantânea, atômica, taxa de 0,05%.

Trocas (taxas ilustrativas: EUR/USD 1,08, USD/BRL 5,40, EUR/BRL 5,832):

| Troca | Bruto | Taxa 0,05% | Líquido |
|---|---|---|---|
| 10.000 SATEUR → SATUSD | US$ 10.800,00 | US$ 5,40 | **US$ 10.794,60** |
| 10.000 SATUSD → SATBRL | R$ 54.000,00 | R$ 27,00 | **R$ 53.973,00** |
| 10.000 SATEUR → SATBRL (direto) | R$ 58.320,00 | R$ 29,16 | **R$ 58.290,84** |

A troca direta EUR/BRL importa: no câmbio tradicional, EUR/BRL costuma
ser roteado EUR → USD → BRL, pagando dois spreads. Aqui é uma troca, uma
taxa. O caminho AMM supera o caminho de cunhagem/resgate em US$ 16,19 na
troca de € 10.000 → dólar acima (10.794,60 vs 10.778,41) — por isso os
pools existem — mas o caminho de cunhagem/resgate é a retaguarda que
limita o quanto um pool pode se desviar.

Provedores de liquidez ganham a taxa de 0,05% (fatia de 80% do LP na
divisão de taxas, DECISIONS.md §8) mais uma parte atribuída das taxas
de cunhagem/resgate. As faixas dos pools são estreitas por projeto (um
par de stablecoins se move devagar), então a eficiência de capital é
alta — e o risco do LP **não** é o mesmo de manter qualquer um dos
tokens: numa saída unilateral o pool termina com ~100% do token sendo
vendido (teste de estresse da §4.5), então o LP está vendido na opção
de despeg/fluxo tóxico e paga perda-versus-rebalanceamento contra um
centro defasado. O fundo de seguro cobre o peg do detentor, não as
perdas do LP.

### 4.3 Liquidação atômica

Os dois caminhos liquidam atomicamente no rollup: os dois lados de uma
troca se completam na mesma transação, ou nenhum se completa. Não há D+2,
banco correspondente ou janela Herstatt. A finalidade é a finalidade do
rollup (menos de um segundo a segundos, conforme o rollup), ancorada no
Bitcoin.

### 4.4 Contratos a termo: hedge, não só à vista

O mercado à vista é de US$ 3 trilhões por dia; os contratos a termo são
mais US$ 1,8 trilhão, e os swaps, US$ 4 trilhões. Um mercado de câmbio
sem contratos a termo serve turistas, não exportadores. Os contratos a
termo do SFD são DLCs com data futura de liquidação:

- Um exportador que espera € 100.000 em 90 dias trava EUR/BRL à taxa de
  hoje, ilustrativamente 5,832, para liquidação em 90 dias: R$ 583.200
  garantidos.
- Se o preço à vista na liquidação for 6,20, o exportador recebe
  R$ 583.200 em vez de R$ 620.000 — o custo da certeza. Se for 5,40,
  recebe R$ 583.200 em vez de R$ 540.000 — o hedge pagou.
- O contrato a termo é um DLC entre o hedger e um HP, com a mesma trava
  2-de-2 e liquidação por oráculo, mais um prêmio pago ao HP pelo
  compromisso de 90 dias. Sem chamadas de margem — mas leia o preço em
  colateral dessa frase: para limitar o pior caso dentro da faixa do
  DLC, **o hedger trava 2x o valor travado em BTC na origem e o HP
  trava 1x** (a assimetria [0,5x, 2,0x]: o hedger está vendido na
  moeda, então ela dobrar machuca o dobro do que cair pela metade
  ajuda; `prototype/forwards.py`). Para o exemplo de € 100.000, são
  cerca de € 200.000 em BTC travados pelo exportador para proteger
  € 100.000 — o custo de capital é o principal limite do produto, não
  uma nota de rodapé.
- **A taxa garantida vale só dentro de [0,5x, 2,0x]** do preço de
  exercício (e do preço inicial do BTC para a perna de conversão).
  Fora dessa banda o pagamento é limitado ao valor da fronteira: a
  garantia quebra assimetricamente em movimentos extremos, entregando
  o pagamento da fronteira em vez do valor travado. Rolagens a ±30%
  reancoram a faixa antes do vencimento, e uma rolagem pode exigir
  **aportes** de qualquer lado quando o colateral recalculado do
  sucessor passa do pagamento daquele lado no contrato antigo
  (movimentos combinados de câmbio + BTC tornam o aporte maior que
  qualquer perna sozinha). "Sem chamadas de margem" significa sem
  chamadas *intradiárias* dentro da banda; não significa sem capital
  adicional numa rolagem.

Os contratos a termo são lançados depois que o mercado à vista for provado
(veja o roteiro, §10). São o recurso que transforma o SFD de um local de
trocas numa ferramenta de tesouraria.

### 4.5 Disputa de projeto do AMM (simulação, dezembro de 2026)

A seção 4.2 propõe liquidez concentrada recentrada no oráculo contra
um invariante stableswap. A disputa abaixo simula os dois no mesmo
pool, para que a decisão pudesse ser tomada com números, e não por
gosto. Ela é mantida como o registro datado da evidência: o híbrido
foi adotado (2026-12-07, §12 item 5) e seus parâmetros de gênese foram
depois decididos em DECISIONS.md §§8–11 — stableswap A = 25, faixa CL
de 50 pb de meia-largura escalada pela volatilidade do par, divisão de
taxas 80/20/0 (LP/seguro/protocolo), reservas de gênese 50% CL / 50%
stableswap, trocas pausando durante um disjuntor até uma recentragem
no nível de estresse (DECISIONS.md §10). O A = 100/1000 e a faixa de
±0,1% da própria disputa são entradas da simulação, não os termos de
gênese adotados.

Configuração: pool SATEUR/SATUSD, TVL de US$ 1.000.000, balanceado
(US$ 500.000 de cada lado), taxa do oráculo 1,08 USD/EUR. Quatro
projetos: StableSwap com A = 100 (valor de referência de Egorov, 2019),
StableSwap com A = 1000 (estilo 3pool), liquidez concentrada (CL)
recentrada no oráculo com toda a liquidez numa única faixa de ±0,1% em
torno da taxa do oráculo, e produto constante (estilo Uniswap v2) como
base de comparação. O slippage está em pontos-base contra a taxa do
oráculo, bruto da taxa de protocolo de 0,05%, que é idêntica para todos
os projetos. Simulação: `simulate.py`, seção "AMM shoot-out" — cada
número abaixo é calculado lá, nenhum foi digitado.

| Venda de EUR | StableSwap A=100 | StableSwap A=1000 | CL ±0,1% | Produto constante |
|---|---|---|---|---|
| € 1.000 | 0,11 pb | 0,01 pb | 0,01 pb | 21,55 pb |
| € 10.000 | 1,08 pb | 0,11 pb | 0,11 pb | 211,43 pb |
| € 100.000 | 11,25 pb | 1,13 pb | 1,08 pb | 1776,32 pb |
| € 250.000 | 37,54 pb | 3,81 pb | 2,70 pb | 3506,49 pb |
| € 500.000 | 948,01 pb | 767,43 pb | **esgotado** | 5192,31 pb |

Três leituras. Primeiro, para tamanhos comuns (até € 250.000, um quarto
do pool), os três projetos sérios ficam a poucos pontos-base um do outro
— a escolha quase não importa para o fluxo de varejo — e a base de
produto constante fica muito atrás em todos os casos, então está fora.
Segundo, a CL é a mais barata dentro da sua faixa, mas tem um teto
rígido: a faixa de ±0,1% absorve no máximo **463.194 EUR** de fluxo
unilateral — cerca de todo o lado em EUR do pool — e depois não resta
nenhum USD. Uma troca de € 500.000 simplesmente não se completa dentro
da faixa. Terceiro, o stableswap nunca falha, mas se degrada drenando:
a € 500.000 o pool está quase sem USD e o slippage é de 7–9%.

Teste de estresse — um fluxo unilateral de € 400.000, depois mais
€ 100.000:

| Projeto | Slippage da 1ª troca | Slippage da 2ª troca | Preço marginal após o fluxo | USD restante |
|---|---|---|---|---|
| StableSwap A=100 | 150,49 pb | 4138,09 pb | 0,9729 | US$ 74.501 |
| StableSwap A=1000 | 16,80 pb | 3769,97 pb | 1,0660 | US$ 68.726 |
| Produto constante | 4635,19 pb | 7420,77 pb | 0,3108 | US$ 268.240 |
| CL ±0,1% | 4,31 pb | **esgotado** (só 63.194 EUR cabem) | — | — |

Esta é a assimetria central. Um stableswap de A alto continua cotando
perto do peg enquanto está sendo drenado: após o fluxo de € 400.000, o
StableSwap A=1000 ainda mostra preço marginal de 1,0660 com apenas
US$ 68.726 no pool. Se o fluxo for uma corrida de despeg — traders
saindo de um token que acreditam estar quebrando — o pool vende seus
bons dólares a preços próximos do peg até ficar vazio. A CL faz o
oposto: dá a execução mais barata na primeira troca (4,31 pb) e depois
trava. O esgotamento é uma proteção quando o fluxo é tóxico, e uma
falha quando o fluxo é uma troca legítima grande, que o caminho de
cunhagem/resgate (§4.1) precisa então absorver.

Duas ressalvas honestas. A simulação coloca *toda* a liquidez da CL
numa única posição de ±0,1%; a liquidez real do Uniswap v3 é
fragmentada em muitas faixas, então o slippage real da CL é pior que o
da tabela — comparações on-chain (Spark, 2026) colocam a Curve à frente
do v3 a partir de US$ 100.000 (≈0,01% vs 0,03–0,05%), o inverso da
pequena vantagem da CL idealizada aqui. E a disputa assume que a taxa
do oráculo está correta; se o próprio oráculo estiver errado, a faixa
da CL fica centrada no preço errado e a curva plana do stableswap é a
forma mais segura.

Precedente para a ideia de recentragem: o CryptoSwap (v2) da Curve já
concentra liquidez em torno de um preço que se move, usando um oráculo
interno de EMA, e só rebalanceia quando as taxas acumuladas cobrem o
custo da mudança — então a recentragem não sangra os LPs a cada tick.
O projeto de CL recentrada no oráculo do SFD usaria a mesma proteção,
com o oráculo externo de limiar (duas chaves de grupo FROST, §5) no lugar da EMA interna.

Decisão (o responsável pelo projeto, 7 de dezembro de 2026): o híbrido foi adotado — CL
como caminho primário de execução (mais barata para o fluxo normal,
trava rígida contra fluxo tóxico), um pool stableswap como retaguarda
para trocas maiores que a faixa da CL, e o caminho de cunhagem/resgate
(§4.1) como última retaguarda. Justificativa, a partir dos números
acima: nenhum projeto domina sozinho, então o híbrido aproveita a
execução barata da CL dentro da faixa e sua trava rígida contra fluxo
tóxico, mais a capacidade do stableswap de completar grandes trocas
legítimas que esgotariam a faixa da CL.

## 5. Oráculo: um preço de BTC, muitos cruzamentos de câmbio

O problema do oráculo cresce com a lista de moedas, então o projeto o
divide em dois:

1. **BTC/X para pares líquidos** (USD, EUR, JPY, GBP, BRL, …): BTC/X à
   vista direto do mesmo conjunto de exchanges do SATD (Binance, Coinbase,
   Kraken, Bitstamp, mais uma exchange local onde o par é líquido, por
   exemplo uma exchange brasileira para BTC/BRL). Mediana, TWAP de 1 hora,
   rejeição de outliers de 1%, assinatura de limiar sob duas chaves de
   grupo FROST (normal 5-de-7, estresse 6-de-7; veja abaixo).
2. **BTC/X para pares finos, via cruzamento:** `BTC/X = BTC/USD × USD/X`,
   onde USD/X vem da taxa de referência do banco central (referência do
   euro do BCE, H.10 do Fed, PTAX do Banco Central do Brasil e
   equivalentes) mais a mediana de dois provedores comerciais de dados de
   câmbio. O cruzamento é calculado de forma independente por cada oráculo;
   uma fonte a mais de 0,5% da mediana é descartada naquela rodada. O
   projeto do preço de referência do BRL — a PTAX como preço de
   liquidação, o preço à vista ao vivo entre os preços de referência —
   está desenvolvido por completo na §3.5.

Os preços de liquidação e rolagem usam o TWAP de 1 hora — encurtado
para os últimos 15 minutos da hora quando o movimento de 1 hora passa
de 20% (estritamente maior; DECISIONS.md §3, Fase 2) — e a recentragem
do AMM usa um TWAP de 5 minutos, para que um pool não seja arrastado
por uma única cotação. Disjuntor: um movimento de BTC maior que 20% em
1 hora (TWAP hora a hora contra o TWAP da hora anterior) pausa a
cunhagem por 1 hora e exige o nível de estresse para a liquidação.

**Duas chaves de grupo, não uma (correção).** "5-de-7, 6-de-7 sob
estresse" não pode ser uma única chave FROST: uma assinatura agregada
sob uma única chave de grupo não prova quantos operadores assinaram, e
uma agregada FROST não completa uma CET pré-assinada, porque seus
fatores de vínculo fazem o nonce agregado depender da mensagem e do
subconjunto de assinantes. Cada nível tem, portanto, sua **própria
chave de grupo FROST** (normal 5-de-7, estresse 6-de-7, fixadas nos
termos do cofre), sua própria grade disjunta de 301 pontos de CET e um
**DKG de nonce novo por evento de cofre em cada nível** — tanto a
chave do nível quanto o nonce do evento são compartilhados por limiar,
ninguém detém nenhum dos dois (PHASE1_PLAN.md WP7). O nível é provado
por qual chave fixada verifica. Locktimes assimétricos (auditoria de 2026-12-17):
as CETs de estresse são finais no vencimento, as normais só no
vencimento+3.600 s (vencimento+1 h, comprometido no sighash), de modo
que o nível 6-de-7 tem uma janela de prioridade de uma hora em L1 e
nenhum nível liquida antes do vencimento. O CSV relativo foi rejeitado
com prova (não atrasa nada num cofre de ~1.008 blocos). Limite honesto:
janela de prioridade, não imposição absoluta do 6-de-7 — o script não
vê o estado do disjuntor, então depois da janela uma CET 5-de-7 volta
a ser válida se nenhuma CET de estresse confirmou; a imposição absoluta
é trabalho pós-v1.0. CET de piso: quando a parte do HP não cobre a taxa
acordada mais 330 sats de dust, a saída do HP é omitida e o usuário
recebe 2C menos o déficit da taxa (no passo 0, 2C menos no máximo a
taxa acordada inteira), de modo que a CET de -50% é retransmissível;
confirmado em regtest. Uma variante TRUC/Pay-to-Anchor paga pelo keeper
foi medida e é opção, não o padrão.

**Fixings diários vs o TWAP de 5 minutos (limite, declarado
abertamente).** Para pares cuja perna de câmbio é um fixing diário de
banco central (GBP, CHF, AUD, CAD, NZD, SEK, NOK, MXN entre as seções
projetadas — um fixing por dia útil, e no caso mexicano um fix
juridicamente vinculante determinado dois dias bancários antes de
liquidar obrigações), um TWAP de 5 minutos dessa perna é constante por
~24 horas, e por 48–60 horas num fim de semana. A perna em BTC ainda
se move, então o cruzamento se move — mas a perna de câmbio não, e o
centro do AMM pode estar defasado contra a taxa de câmbio verdadeira
exatamente quando os mercados reabrem ou uma notícia quebra num fim de
semana. "24/7" na §6 significa, portanto, que o local nunca fecha,
**não** que todo par cote uma taxa de câmbio fresca às 3h de um
domingo. A mitigação existe só como sobretaxa de fim de semana opt-in na
emulação (25-50 bp, sexta 21:30 a domingo 22:30 UTC, desligada por
padrão; sem alargamento de faixa CL construído). Até ser adotada ao
vivo e medida, o fluxo de fim de
semana nesses pares é adversamente selecionado contra os LPs por
construção.

Risco residual, declarado abertamente: o conjunto de oráculos é o ponto
de confiança de todas as moedas ao mesmo tempo. Um conluio 5-de-7 sobre o
BTC/USD (o nível normal) corrompe todos os cofres SATX; um conluio sobre um cruzamento de
câmbio corrompe só os cofres daquela moeda. Diversificar operadores,
jurisdições e fontes de dados por moeda, portanto, não é acabamento — é o
modelo de segurança.

## 6. Vantagens — investigadas, com números

1. **Local 24/7/365, com uma ressalva de fixing.** O mercado nunca
   fecha: um detentor pode sair ou se proteger às 3h da manhã de um
   domingo com a mesma taxa de protocolo de uma terça. O que não
   desaparece é o calendário de fixings de câmbio: para pares de
   fixing diário, a perna de câmbio é o fix do último dia útil durante
   todo o fim de semana (§5), então o preço de domingo pode estar
   defasado na perna de câmbio mesmo com a perna em BTC ao vivo.
2. **Liquidação atômica, sem risco Herstatt.** D+2 e bancos correspondentes
   viram uma transação. A falha da contraparte durante a janela de
   liquidação é impossível por construção.
3. **Sem spread de banco.** Taxa de troca do protocolo de 0,05% (AMM) ou
   0,20% (cunhagem/resgate). Spreads de varejo de 1–3% não são competidos
   — são removidos.
4. **Sem IOF cobrado na troca on-chain.** O protocolo não cobra IOF,
   porque nenhuma operação de câmbio bancária ocorre na troca. (Isto é
   uma afirmação sobre o que o protocolo cobra, não consultoria
   tributária: quando você converte SATX para fiat numa conta bancária,
   os impostos da sua jurisdição — incluindo o IOF na perna bancária,
   quando aplicável — podem incidir. Veja §9 e RISKS.md.)
5. **Cruzamentos diretos, sem desvio pelo dólar.** EUR/BRL, JPY/BRL,
   EUR/JPY são negociados direto à taxa cruzada, pagando uma taxa em vez
   de dois spreads. No câmbio tradicional, a maioria dos cruzamentos
   exóticos é precificada via USD justamente porque a liquidez direta é
   fina.
6. **Qualquer fiat, com as mesmas regras.** As moedas de mercados
   emergentes são 29% do giro global e as piores atendidas pelos bancos.
   SATBRL, SATMXN, SATZAR, SATINR têm o mesmo cofre que o SATUSD. A
   cauda longa não é um detalhe; é onde a vantagem é maior.
7. **Autocustódia e sem desbancarização.** O SATX vive na sua carteira.
   Sem conta para congelar, sem corretora para travar a negociação, sem
   Estado para desbancarizá-lo no nível do protocolo. O resgate é em BTC,
   não numa promessa de banco.
8. **A taxa de protocolo do microcâmbio é minúscula; o custo total
   decide.** Uma remessa de US$ 50 paga 0,05% de taxa de protocolo
   (US$ 0,03, arredondado) no caminho AMM, não uma tarifa de
   US$ 25–50 — **se** os dois lados já tiverem saldos no rollup. Abrir/
   rolar um cofre em L1 (~370 vB, cerca de 7.400 sats a 20 sats/vB ≈
   US$ 3,52 com BTC a US$ 47.500) ou pagar spreads de entrada/saída
   fiat por remessa dominaria um ticket de US$ 50; veja a tabela de
   custos em duas colunas abaixo.
9. **Dinheiro programável.** Folha de pagamento na moeda do trabalhador,
   DCA automático entre moedas, regras de tesouraria em código ("se EUR/BRL
   cruzar 6,00, proteja 50%"), contratos a termo que se liquidam sozinhos.
   O câmbio vira uma chamada de função, não uma ligação para uma mesa.
10. **Lastro transparente, em tempo real.** O BTC de cada cofre está no
    Bitcoin L1, verificável por qualquer um, a qualquer momento. Compare
    com a divulgação trimestral de reservas de um banco. A prova de lastro
    é uma consulta, não um relatório.
11. **Hedge para quem precisa.** Um exportador, um importador, um estudante
    no exterior, uma família dividida entre dois países — todos enfrentam
    risco cambial hoje e quase nenhum consegue comprar um contrato a termo
    num banco. Os contratos a termo do SFD (§4.4) são o mesmo contrato,
    sem ticket mínimo nem gerente de relacionamento.
12. **Componibilidade.** O SATX é um token: pode ser emprestado, usado como
    colateral, transmitido por streaming ou fracionado, no mesmo rollup,
    sem sair do sistema. Um dólar, um euro e um real viram peças de Lego
    na mesma carteira.
13. **Sem spread de dealer no fim de semana — mas veja a ressalva de
   fixing.** A taxa do protocolo não alarga na sexta à noite; ela é um
   parâmetro, não uma função do medo de um dealer. O preço central em
   pares de fixing diário ainda pode estar defasado no fim de semana
   (§5), o que é um limite de precisão de preço, não uma taxa — e uma
   sobretaxa de fim de semana para esses pares é uma proposta sob
   avaliação (§9), não adotada.
14. **Uma auditoria, todas as moedas.** A matemática do cofre não depende
    da moeda (§3.1). Auditar o cofre uma vez audita o mecanismo para todos
    os SATX. Moedas novas são um preço de referência e um conjunto de
    parâmetros, não um novo sistema confiável.

### Comparação de custo — US$ 10.000, USD → BRL (ilustrativo, duas colunas)

Custo de protocolo é o que o SFD cobra. Custo total fiat-a-fiat é o
que uma pessoa que começa e termina em dinheiro de banco realmente
paga; os dois nunca devem ser citados como um número só.

| Rota | Custo de protocolo | Custo total fiat-a-fiat (absoluto) | Líquido recebido |
|---|---|---|---|
| Banco: 2% de spread + 3,5% de IOF (Brasil, câmbio em cartão/dinheiro) | — | US$ 550,00 (5,50%), bruto de qualquer tarifa de remessa | R$ 51.030,00 a 5,40* |
| SFD AMM, os dois lados já no rollup | US$ 5,00 (0,05%) | US$ 5,00 + gás do rollup (variável, ainda não mensurável) + qualquer spread de entrada/saída realmente pago | R$ 53.973,00 antes de gás/rampas |
| SFD cunhagem/resgate (caminho do cofre) | US$ 20,00 (0,20%) | US$ 20,00 + taxas de mineração L1 de abertura/rolagem (~370 vB por rolagem; 7.400 sats a 20 sats/vB ≈ US$ 3,52 com BTC a US$ 47.500, ≈ US$ 6,66 a US$ 90.000) + gás do rollup + rampas | R$ 53.892,00 antes de L1/gás/rampas |
| Qualquer rota SFD, se a saída fiat for tributada como câmbio bancário | como acima | some o imposto aplicável na perna bancária — por exemplo, IOF de 3,5% sobre US$ 10.000 seria US$ 350,00, apagando a maior parte da economia | depende de jurisdição/canal |

\* Taxas ilustrativas (USD/BRL 5,40); os spreads de banco variam por
banco, valor e canal. Leia em dinheiro absoluto: a economia de
protocolo contra a rota do banco é US$ 545,00 sobre US$ 10.000 antes
de gás, taxas L1, spreads de rampa e qualquer imposto na perna
bancária; cada um desses é uma dedução real e variável, e em tickets
pequenos o custo fixo em L1 domina (ticket de US$ 50: US$ 0,03 de taxa
de protocolo vs ≈US$ 3,52 por uma rolagem L1 nas premissas
declaradas). Este documento não afirma uma economia total até gás,
rampa e imposto serem medidos para uma rota concreta.

## 7. Taxas e seguro, por moeda

As taxas são idênticas para todo SATX (iguais às do SATD):

| Taxa | Alíquota |
|---|---|
| Cunhagem | 0,10% |
| Resgate | 0,10% |
| Troca AMM | 0,05% |
| Taxa de estabilidade ao HP | 1–8% ao ano, padrão 3%, algorítmica conforme a liquidez de HP |
| Taxa de rolagem do protocolo | 0,01% (1 pb) do colateral sucessor por rolagem, paga pelo lado do usuário, no máximo uma vez a cada 7 dias por linhagem de cofre; piso de 50% para o fundo de seguro daquela moeda, o restante para o keeper que executou a rolagem (DECISIONS.md §5) |
| Taxas de mineração L1 (não são receita do protocolo) | Financiamento, liquidação e cada rolagem semanal são transações Bitcoin L1 (~370 vB por rolagem; 7.400 sats a 20 sats/vB). Pagas aos mineradores, variáveis com o mercado de taxas, e maiores que a taxa de rolagem do protocolo de 1 pb em taxas altas |
| Prêmio de contrato a termo | Definido pela concorrência entre HPs por vencimento (contratos a termo lançados na Fase 4) |

Para € 10.000 SATEUR em 30 dias: cunhagem € 10,00 + estabilidade
€ 24,66 + resgate € 10,00 = **€ 44,66** — a mesma aritmética do SATD,
em euros. Manter a posição através das rolagens adiciona a taxa de
rolagem do protocolo: 1 pb por rolagem, no máximo uma vez a cada
7 dias, ou seja, no máximo € 1,00 por semana sobre € 10.000 (teto de
0,52%/ano) — não as pernas de cunhagem/resgate de 0,10%, que uma
rolagem não cobra de novo.

**Rolagens semanais precisam do usuário (ou de um delegado) online.**
Uma rolagem fecha e reabre um DLC 2-de-2 em L1, então precisa da
co-assinatura do lado do usuário a cada 7 dias (ou no gatilho de
±30%). Custódia fria passiva não rola sozinha: um usuário offline além
do vencimento cai no caminho de reembolso com timelock, não num cofre
rolado. Rolagem delegada/em lote é uma proposta de projeto sob
avaliação (§9), não uma propriedade do projeto atual; milhares de
cofres também significam milhares de transações L1 semanais competindo
por espaço de bloco.

O seguro é **por moeda**, não compartilhado entre moedas: cada SATX tem
seu próprio fundo com meta de 5% da oferta daquela moeda, mantido em BTC
num cofre DLC separado com o mesmo conjunto de oráculos, financiado por
50% das taxas de cunhagem/resgate daquela moeda + 20% da sua taxa de
estabilidade. Fundos por moeda isolam uma falha da perna de câmbio de
uma moeda; eles **não** isolam o risco compartilhado dominante — toda
moeda compartilha o colateral em BTC e a perna BTC/USD do oráculo,
então um crash com gap do BTC atinge todos os fundos ao mesmo tempo, e
um gap de −60% cria um déficit várias vezes a meta de 5%. Se o fundo
de uma moeda se esgotar, o déficit é compartilhado proporcionalmente
pelos detentores daquela moeda apenas, no resgate — transparente,
declarado antecipadamente, nunca socializado entre moedas.

## 8. Parâmetros (v0.3.0 — iguais para todo SATX)

| Parâmetro | Valor |
|---|---|
| Colateral por lado | 100% do valor cunhado (200% no total travado) |
| Faixa do DLC | [0,5x, 2,0x] P0 |
| Ciclo de rolagem | 7 dias |
| Gatilho de rolagem antecipada | ±30% de P0 |
| Limite do oráculo | Duas chaves de grupo FROST: normal 5-de-7, estresse 6-de-7, cada uma com sua grade de CETs + DKG de nonce por evento (§5) |
| TWAP do oráculo | 1 hora (liquidação/rolagem), 15 minutos numa hora de estresse (DECISIONS.md §3); 5 minutos (recentragem do AMM) |
| Disjuntor | >20% em 1 hora: cunhagem pausa 1 hora, liquidação no nível de estresse, trocas/depósitos do AMM pausam até uma recentragem no nível de estresse (DECISIONS.md §10) |
| Gênese do AMM (par maior) | Híbrido CL + stableswap; A = 25, faixa CL de 50 pb de meia-largura escalada por volatilidade, reservas 50/50, divisão de taxas 80/20/0 LP/seguro/protocolo (DECISIONS.md §§8–9) |
| Taxa de cunhagem / resgate | 0,10% cada |
| Taxa de troca AMM | 0,05% |
| Taxa de estabilidade | 1–8% ao ano, padrão 3% |
| Taxa de rolagem do protocolo | 1 pb do colateral sucessor, o lado do usuário paga, ≤1 cobrança / 7 dias / linhagem, 50% fundo de seguro / 50% keeper executor |
| Meta do seguro | 5% da oferta daquela moeda |
| Janela de saída forçada | 7 dias |
| Tetos de oferta (por fase, por moeda) | US$ 100 mil equiv. → US$ 1 mi → US$ 10 mi (veja §10) |

## 9. Riscos

| Risco | Probabilidade | Mitigação |
|---|---|---|
| Conluio 5-de-7 no oráculo (BTC/USD) | Baixa, mas o principal risco residual | Oráculos independentes, chaves e preços públicos, 6-de-7 sob estresse, pausa para disputa; corrompe todas as moedas de uma vez, então este conjunto tem o requisito de diversidade mais forte |
| Conluio/erro do oráculo num cruzamento de câmbio | Baixa–média | Cruzamento a partir de taxa de referência de banco central + 2 fontes comerciais, rejeição de outliers de 0,5%; corrompe só aquela moeda |
| Crash relâmpago >50% em <1h, antes da rolagem | Baixa | Rolagem antecipada a ±30%, TWAP de 1h, fundo de seguro de 5% por moeda, desconto proporcional como último recurso |
| Liquidez de HP seca para uma moeda | Média | Taxa de estabilidade sobe para 8% ao ano automaticamente; cunhagem pausa naquela moeda, resgate fica aberto; outras moedas não são afetadas |
| Pool AMM fino para um par exótico | Média no lançamento | Caminho de cunhagem/resgate sempre disponível como retaguarda; pools são lançados em ordem de liquidez (§10), não todos de uma vez |
| Bug de implementação DLC / Taproot | Média | Biblioteca DLC em Rust, 2 auditorias independentes, verificação formal da matemática de pagamento, bug bounty, tetos por fase |
| Bug no rollup ZK / BitVM2 ou censura do sequenciador | Média | Saída forçada para L1 em 7 dias; o rollup não guarda BTC; o DLC ainda exige a assinatura do oráculo |
| SATX perde o peg em mercados secundários se o resgate for lento | Baixa | Resgate on-chain e sem permissão; arbitragem em §4.1; taxa de resgate de só 0,10% |
| Regulatório / tributário | Incerto, varia por jurisdição | Sem fiat, sem banco, sem emissor guardando fundos de usuários; cunhagem/resgate/troca é uma interação com contrato inteligente. **Manter ou trocar SATX não remove obrigações tributárias ou de reporte onde você mora.** Revisão jurídica e tributária por jurisdição antes de qualquer lançamento público. Este paper não é consultoria jurídica ou tributária. |
| O governo de uma moeda restringe seu mercado de câmbio | Média para algumas moedas | O protocolo não pode ser desligado por moeda por um governo, mas as rampas de saída locais podem. Usuários nessa jurisdição enfrentam a lei local; o protocolo não promete acesso a fiat nessa jurisdição. |

Registro completo de riscos: [RISKS.md](RISKS.md).

**Resultado do conselho (2026-12-17, DECISIONS.md seções 21-22).** As
propostas antes listadas aqui foram julgadas com evidência baseada em
agentes e aritmética racional exata: funding do HP com kink e teto
(3% até teto duro de 12%, a cunhagem pausa além dele), uma classe de
cofre 1,5x, uma taxa de divergência anti-TWAP e a negociabilidade do
BULL2 condicionada ao pool omnibus de HP foram adotados como parâmetros
da Fase 2, com código candidato desligado por padrão; tranche
subordinada em BTC, funding sem teto de 30-50%, termo de taxa por
volatilidade e precificação pelo pior entre spot e TWAP foram
rejeitados com números; rolagens em lote/delegadas e SATX fungível de
Nível 2 continuam não construídos por decisão (DECISIONS.md seção 23:
Nível 1 bilateral, não fungível por ora), e a
sobretaxa de fim de semana existe só como opt-in na emulação. Nada aqui
está vivo, prova solvência ou autoriza mainnet; os limites honestos
das seções 4.4, 5, 6 e 7 valem até as construções existirem e serem
medidas.

## 10. Roteiro (proposto)

- **Fase 0 — Especificação + simulação (agora):** este whitepaper, o
  manifesto, `simulate.py` (cofre multi-moeda + trocas cruzadas +
  comparação de custo). Sem fundos, sem testnet.
- **Fase 1 — Protótipo DLC na Signet:** cofres SATUSD + SATEUR, DLC com
  oráculo único, rolagem manual, 1 cofre por moeda, sem valor real.
  Provar a matemática de pagamento e a aritmética da taxa cruzada na
  testnet do Bitcoin.
- **Fase 2 — Oráculo de limite + testnet de rollup:** oráculo FROST de
  dois níveis (chaves de grupo normal 5-de-7 / estresse 6-de-7, §5) com
  cruzamentos BTC/USD e EUR/USD, rolagem automática, cunhagem/resgate
  na testnet do alvo de rollup decidido (Citrea, DECISIONS.md §1),
  primeiro pool AMM (SATEUR/SATUSD). Testnet pública, bug bounty. Acrescentar o SATBRL em seguida — a moeda onde o
  custo bancário é maior e a vantagem é mais fácil de medir.
- **Fase 3 — Auditoria + mainnet guardada:** 2 auditorias independentes +
  verificação formal das fórmulas de pagamento e de taxa cruzada. Teto de
  oferta de US$ 100.000 equivalentes por moeda, em código imutável. BTC
  real, usuários reais, limitado. SATUSD e SATEUR primeiro.
- **Fase 4 — Escalar só com evidência:** 6 meses sem saque do fundo de
  seguro e sem perda de peg >1% por >1 hora, por moeda → teto de
  US$ 1.000.000 para aquela moeda. Mais 6 meses limpos → teto de
  US$ 10.000.000. Qualquer saque do seguro pausa a escalada daquela moeda
  até um post-mortem público. Os contratos a termo (§4.4) são lançados
  nesta fase, depois que o mercado à vista for provado.
- **Fase 5 — Cauda longa:** SATJPY, SATGBP, SATCHF, SATCAD, SATAUD,
  SATNZD, SATSEK, SATNOK, SATMXN, depois SATZAR, SATKRW, SATINR, em
  ordem de liquidez, cada um
  com sua própria escada de tetos e sua própria revisão de diversidade
  de oráculos. Projeto do SATJPY concluído em dezembro de 2026 (§3.6,
  verificado em `simulate.py`): liquidação pelo fix WMR das 16h,
  matemática do cofre, prova de custo a USD/JPY 160,65. Projeto do
  SATGBP concluído em dezembro de 2026 (§3.7, verificado em
  `simulate.py`): liquidação pela taxa diária à vista do Banco da
  Inglaterra, matemática do cofre a BTC/GBP 36.538,46 no nível ao vivo
  do BTC (US$ 47.500), prova de custo a GBP/USD 1,30 (banco
  £ 7.453,26 vs AMM £ 7.688,46). Projeto do SATCHF concluído em
  dezembro de 2026 (§3.8, verificado em `simulate.py`): liquidação
  pelas taxas das 11h do SNB (calculadas a partir do BFIX da
  Bloomberg), matemática do cofre a BTC/CHF 40.660 no nível ao vivo
  do BTC (US$ 47.500), prova de custo a USD/CHF 0,856 (banco
  CHF 8.409,48 vs AMM CHF 8.555,72) — o franco é a moeda que um dia
  moveu ~30% em um dia (remoção do piso em 15 de janeiro de 2015),
  o teste de esforço honesto da banda de rolagem de ±30%. Projeto do
  SATAUD concluído em dezembro de 2026 (§3.9, verificado em
  `simulate.py`): liquidação pelas taxas de câmbio diárias do RBA
  (16h de Sydney, tabela F11.1), matemática do cofre a BTC/AUD
  72.232,36 no nível ao vivo do BTC (US$ 47.500), prova de custo a
  AUD/USD 0,6576 (banco AUD 14.826,64 vs AMM AUD 15.199,21 —
  economia de +AUD 372,57, cerca de US$ 245,00, a quinta maior do
  documento). O dólar australiano é a primeira seção precificada no
  fundo da sua própria faixa de 30 dias, caindo 5% em um mês enquanto
  o RBA mantinha a taxa básica na máxima em 18 anos de 4,85%. Projeto
  do SATCAD concluído em dezembro de 2026 (§3.10, verificado em
  `simulate.py`): liquidação pela taxa de câmbio diária do Banco do
  Canadá (média diária, média aparada das cotações da LSEG das 8h às
  16h (horário do leste), publicada até as 16h30 (horário do leste)),
  matemática do cofre a BTC/CAD 67.716,00 no nível ao vivo do BTC
  (US$ 47.500), prova de custo a USD/CAD 1,4256 (banco C$ 13.771,00
  vs AMM C$ 14.248,87 — economia de +C$ 477,87, cerca de US$ 335,21,
  a terceira maior do documento). O loonie é a primeira seção cujo
  preço de liquidação é uma média diária em vez de um fix de um
  instante, e perto do mês mais calmo do documento (segunda menor
  largura de faixa, atrás do iene): uma faixa de 30 dias de
  −1,06% a +0,90%. Projeto do SATNZD concluído em dezembro de 2026
  (§3.11, verificado em `simulate.py`): liquidação pela tabela B1 do
  Reserve Bank of New Zealand (fix das 14h da WM/LSEG, publicado
  por volta das 15h no horário da Nova Zelândia), matemática do cofre
  a BTC/NZD 87.946,68 no nível ao vivo do BTC (US$ 47.500), prova de
  custo a NZD/USD 0,5401 (banco NZ$ 18.200,33 vs AMM NZ$ 18.505,83 —
  economia de +NZ$ 305,50, cerca de US$ 165,00, a sétima maior do
  documento). O kiwi é a primeira seção precificada na sua própria
  mínima de 52 semanas, 0,74% acima da mínima do ano. Projeto do
  SATSEK concluído em dezembro de 2026 (§3.12, verificado em
  `simulate.py`): liquidação pela taxa do Riksbank/BCE (concertação
  diária do BCE por volta das 14:10 (horário da Europa Central),
  publicada pelo Riksbank às 16:15), matemática do cofre a BTC/SEK
  491.881,50 no nível ao vivo do BTC (US$ 47.500), prova de custo a
  USD/SEK 10,3554 (banco kr 102.664,00 vs AMM kr 103.502,22 —
  economia de +kr 838,22, cerca de US$ 80,95, a oitava maior do
  documento). A coroa é a primeira seção liquidada por uma taxa que o
  seu próprio banco central não produz, e, até então, a segunda
  maior largura de faixa de 30 dias do documento, atrás do real:
  −5,73% a +0,80%. Projeto do SATNOK concluído
  em dezembro de 2026 (§3.13, verificado em `simulate.py`):
  liquidação pela taxa do Norges Bank (taxas médias diárias baseadas
  nas taxas de mercado por volta das 14:15 (horário da Europa
  Central), publicadas por volta das 16:00 (horário da Europa
  Central) — o próprio valor em USD derivado da concertação do BCE,
  EUR/NOK / EUR/USD, a mesma derivação da SEK), matemática do cofre
  a BTC/NOK 468.407,00 no nível ao vivo do BTC (US$ 47.500), prova
  de custo a USD/NOK 9,8612 (banco kr 98.340,00 vs AMM kr 98.562,69
  — economia de +kr 222,69, cerca de US$ 22,58, a menor do
  documento). A coroa norueguesa é a primeira seção em que o banco
  supera a melhor rota fintech (a margem de 0,28% do DNB é mais fina
  que a taxa de 0,39% da Wise), e a última do conjunto do G10: as
  dez moedas do G10 agora estão projetadas. Projeto do SATMXN
  concluído em dezembro de 2026 (§3.14, verificado em `simulate.py`):
  liquidação pelo FIX do Banxico (média das cotações atacadistas para
  liquidação em 48 horas, anunciado a partir das 12:00 no horário da
  Cidade do México — o FIX determinado em 9 de dezembro é 19,7590,
  mas liquida obrigações em 11 de dezembro, o fix mais lento do
  documento), matemática do cofre a BTC/MXN 974.951,15 no fechamento
  do BTC de 9 de dezembro (US$ 49.342,13), prova de custo a USD/MXN
  19,7590 (banco Mex$ 189.100,00 vs AMM Mex$ 197.491,21 — economia de
  +Mex$ 8.391,21, cerca de US$ 424,68, a segunda maior do documento).
  O peso é a primeira seção precificada pelo fechamento do dia em vez
  de um nível redondo ao vivo, a primeira cujo fix é uma taxa de
  liquidação legalmente vinculante com uma defasagem de dois dias, e
  a segunda maior largura de faixa de 30 dias do documento, atrás
  do real: −6,78% a +0,47%.
  Protótipo e revisão de diversidade de oráculos ainda pendentes. Sem mais
  escalada sem uma segunda auditoria após qualquer mudança relevante
  no conjunto de oráculos, no rollup ou na biblioteca DLC.

## 11. Comparação

| | SFD (este projeto) | StableFX da Circle | Synths da Synthetix | Curve / Stabull |
|---|---|---|---|---|
| Lastro | BTC em DLC no L1 | Reservas fiat no emissor | Pool de dívida SNX | Stablecoins de reserva fiat |
| BTC sai do L1? | Não | n/d (sem BTC) | Não (outro colateral) | n/d |
| Custodiante / emissor pode congelar? | Não | Sim, o emissor | Não, mas há risco do pool de dívida | Sim, no emissor do token |
| Sem permissão? | Sim | Não — instituições aprovadas | Sim | Sim (para trocar) |
| Qualquer fiat? | Sim, mesmo cofre por moeda | Só tokens parceiros | Só synths listados | Só stablecoins listadas |
| Liquidação atômica 24/7 | Sim | Sim | Sim | Sim |
| Cruzamentos diretos sem perna em USD | Sim | Via RFQ | Sim | Via pools |
| Contratos a termo | Planejado (§4.4) | Não (liquidação à vista) | Não | Não |
| Governança / admin | Nenhuma, imutável | Empresa | Token de DAO | DAO / empresa |
| Em produção? | Não — só projeto | Sim — mainnet da Arc em 22 de set. de 2026, só instituições aprovadas | Sim | Sim |

## 12. Decisões — decididas e ainda em aberto

1. **Nome / tickers:** confirmado por o responsável pelo projeto em 07/12/2026 — Satoshi Forex DEX (SFD); tokens SATX. SATUSD substitui SATD.
2. **Escolha do rollup: decidida — Citrea** (DECISIONS.md §1,
   2026-12-15), sobre o candidato de reserva e sobre um rollup BitVM2
   próprio. A interface agnóstica de rollup é mantida; os portões de
   reavaliação (incidente na ponte, saída forçada não demonstrável em
   testnet, entre outros) estão registrados em DECISIONS.md §1. Isso
   decide a prova da ponte e o alvo de implantação, não a matemática
   do DLC ou do cruzamento.
3. **BULL2: decidido — negociável, um token por moeda** (DECISIONS.md
   §2, 2026-12-15), emitido 1:1 apenas contra cofres financiados, a
   partir da Fase 2. Transferir o token não transfere as chaves de
   contraparte do DLC — o HP de registro mantém as obrigações de
   aporte e rolagem. Esse desacoplamento é um limite de risco moral
   registrado; qualquer redesenho (funding dinâmico, pool omnibus,
   tranches) é decisão do conselho com evidência de simulação, não
   adotado aqui (veja a nota de proposta na §9).
4. **Ordem de lançamento das moedas:** SATUSD + SATEUR primeiro é a
   proposta, SATBRL em segundo para a prova da vantagem de custo. O
   projeto do SATBRL está concluído (dezembro de 2026, §3.5); seu
   protótipo Signet e a revisão de diversidade de oráculos ainda estão
   pendentes. O projeto do SATJPY também está concluído (dezembro de
   2026, §3.6), como a primeira moeda da Fase 5 — o teste de esforço
   honesto, já que o banco é mais barato nela. O projeto do SATGBP
   também está concluído (dezembro de 2026, §3.7), como a segunda
   moeda da Fase 5 — a primeira liquidada por uma taxa diária à vista
   do banco central, e a primeira seção precificada no nível ao vivo
   do BTC (US$ 47.500) em vez da base de projeto de US$ 90.000 usada
   nas §3.3–§3.6. O projeto do SATCHF também está concluído
   (dezembro de 2026, §3.8), como a terceira moeda da Fase 5 — a
   primeira liquidada por uma taxa das 11h de um banco central (SNB,
   a partir do BFIX da Bloomberg), e a moeda que um dia moveu ~30%
   em um dia (remoção do piso em 15 de janeiro de 2015), o teste de
   esforço honesto da banda de rolagem de ±30%. O projeto do SATAUD
   também está concluído (dezembro de 2026, §3.9), como a quarta
   moeda da Fase 5 — a primeira liquidada por uma taxa das 16h de um
   banco central (taxas de câmbio diárias do RBA, tabela F11.1), a
   sétima moeda mais negociada após o rebaixamento da sexta posição,
   e a primeira seção precificada no fundo da sua própria faixa de
   30 dias. O projeto do SATCAD também está concluído (dezembro de
   2026, §3.10), como a quinta moeda da Fase 5 — a primeira liquidada
   por uma média diária (taxa de câmbio diária do Banco do Canadá,
   média aparada das cotações da LSEG das 8h às 16h (horário do
   leste), publicada até as 16h30 (horário do leste)), a oitava moeda
   mais negociada após o rebaixamento da sétima posição, e perto do
   mês mais calmo do documento (segunda menor largura de faixa,
   atrás do iene), uma faixa de 30 dias de −1,06% a +0,90%. O projeto do SATNZD
   também está concluído (dezembro de 2026, §3.11), como a sexta moeda da Fase 5 — a
   primeira liquidada pela tabela B1 do Reserve Bank of New Zealand (fix das 14h da
   WM/LSEG), a décima quinta moeda mais negociada, e a primeira seção precificada na
   sua própria mínima de 52 semanas. O projeto do SATSEK também está concluído
   (dezembro de 2026, §3.12), como a sétima moeda da Fase 5 — a primeira liquidada por
   uma taxa que o seu banco central republica em vez de produzir (concertação diária
   do BCE por volta das 14:10 (horário da Europa Central), publicada pelo Riksbank às
   16:15), a décima terceira moeda mais negociada e a única moeda do top 20 cujo volume
   caiu na pesquisa do BIS, e a segunda maior largura de faixa de
   30 dias do documento até então, atrás do real. O projeto do SATNOK também está concluído (dezembro de
   2026, §3.13), como a oitava moeda da Fase 5 — a primeira liquidada
   por uma taxa média diária (Norges Bank, taxas de mercado por volta
   das 14:15 no horário da Europa Central, publicada ~16:00, o número
   em USD derivado da concertação do BCE EUR/NOK / EUR/USD), a décima
   sexta moeda mais negociada, a menor economia do documento (cerca
   de US$ 22,58) e a última do conjunto G10 projetada. O projeto do
   SATMXN também está concluído (dezembro de
   2026, §3.14), como a nona moeda da Fase 5 — a primeira liquidada
   pelo FIX do Banxico (média das cotações atacadistas para liquidação
   em 48 horas; o FIX determinado em 9 de dezembro de 2026 é 19,7590,
   mas liquida obrigações em 11 de dezembro, o fix mais lento do
   documento), a décima quarta moeda mais negociada e a moeda
   latino-americana mais negociada, e a primeira seção precificada
   pelo fechamento do dia em vez de um nível redondo ao vivo, com a
   segunda maior largura de faixa de 30 dias do documento, atrás
   do real, −6,78% a +0,47%. Se
   contribuidores da comunidade de outra moeda chegarem primeiro, a
   ordem pode mudar — o cofre não se importa.
5. **Projeto do AMM: decidido — híbrido adotado** pelo responsável
   pelo projeto em 07/12/2026 com base na evidência da disputa da §4.5
   (CL primária + stableswap de retaguarda + cunhagem/resgate como
   última retaguarda; nenhum projeto dominava — CL mais barata na
   faixa, mas travando em ~€ 463.000 de fluxo unilateral num pool de
   US$ 1 milhão, stableswap de A alto cotando perto do peg enquanto
   drenado). Parâmetros de gênese decididos depois em DECISIONS.md
   §§8–11: A = 25, faixa CL de 50 pb escalada por volatilidade, divisão
   de taxas 80/20/0, reservas 50/50, pausa de trocas no disjuntor até
   recentragem no nível de estresse, cadência de recentragem com
   gatilho de 25 pb / idade máxima do centro de 24 h. O atraso do
   oráculo (TWAP de estresse de 15 minutos), a taxa de rolagem do
   protocolo de 1 pb, as regras de saque/reivindicação do seguro e o
   ponto médio da PTAX estão igualmente decididos em DECISIONS.md §§3,
   5, 12–20; `spec/params.json` é o índice de parâmetros.
6. **Construir ou publicar como proposta primeiro?** O padrão do SATD /
   BTCDOWN foi: whitepaper + simulação em público, convidar
   contribuidores. O mesmo padrão serve aqui, com tetos por fase e
   auditorias antes de qualquer BTC real. Ainda em aberto no sentido
   de que nenhuma decisão de implantação, auditoria ou lançamento foi
   tomada; nada neste documento autoriza mainnet ou fundos reais.

---

## Apêndice A — fórmulas

```
C  = M / P0                trava do usuário e do HP (BTC), por moeda X
T  = 2C                    total travado (BTC)
Usuário(P1) = M / P1       BTC para o usuário na liquidação
HP(P1)   = T - M / P1      BTC para o HP na liquidação
Retorno do HP = 2 * (P1 / P0 - 1)
Gatilho de rolagem: |P / P0 - 1| >= 0,30
Faixa: 0,5 * P0 <= P1 <= 2,0 * P0
Taxa cruzada SATX -> SATY: P_Y / P_X     (BTC/Y dividido por BTC/X)
  ex. EUR -> USD: 90.000 / 83.333,33 = 1,08
  ex. EUR -> BRL: BTC/BRL / BTC/EUR = 486.000 / 83.333,33 = 5,832
Troca AMM líquida: bruto * (1 - 0,0005)
Troca por cunhagem/resgate líquida: bruto * (1 - 0,001) * (1 - 0,001)
Taxa de estabilidade (30d): M * 0,03 * 30 / 365
Invariante StableSwap (n=2, saldos com escala de preço):
  A*4*(x+y) + D = 4*A*D + D^3/(4*x*y)
Liquidez concentrada na faixa [pa, pb], preço p:
  x = L*(1/raiz(p) - 1/raiz(pb)), y = L*(raiz(p) - raiz(pa))
  fluxo unilateral máximo antes do esgotamento: L*(1/raiz(pa) - 1/raiz(pb)) - x
Slippage (pb) = (taxa do oráculo - preço de execução) / taxa do oráculo * 10.000
```

**Verificação — checagem cruzada independente (dezembro de 2026).**
O `simulate.py` verifica cada número derivado nas §§3.5–3.14. Uma
segunda checagem independente, `scripts/audit_currency_math.py`,
recomputa os mesmos números a partir das taxas pesquisadas, com
aritmética Decimal e sem nenhum código compartilhado com o
`simulate.py`: 167 verificações nas dez seções projetadas (§§3.5–§3.14; executado em 2026-12-17, saída 0) (taxas de
cofre, valores travados, tabelas de liquidação, provas de custo,
economias em moeda local e em dólares, cruzes em EUR, valores líquidos
AMM de EUR → X, faixas de 30 dias, posições de 52 semanas), 0 falhas.
A auditoria existe porque a taxa de cofre do SATSEK foi publicada
errada — BTC/SEK 4.586,98, dividindo por USD/SEK em vez de
multiplicar — e foi corrigida para 491.881,50 após o upload; a auditoria
confere a direção da divisão/multiplicação, e todos os demais valores
derivados, nas dez seções.

## Apêndice B — referências

- Bank for International Settlements (2025), *Triennial Central Bank
  Survey of Foreign Exchange and Over-the-counter (OTC) Derivatives
  Markets in 2025*, setembro de 2025 — giro de câmbio de US$ 9,6 trilhões/dia,
  abril de 2025. https://www.bis.org/statistics/rpfx25.htm
- BIS Quarterly Review, dezembro de 2025, "Global FX markets when hedging
  takes centre stage" — giro final de US$ 9,5 trilhões/dia, participações
  por moeda, divisão por instrumento.
- Whitepaper do Satoshi Dollar v0.1 (ScorpionCodeBr/satoshi-dollar),
  WHITEPAPER.md §4–§6 — cofre DLC, oráculo, rolagem, taxas. Incorporado
  por referência para o cofre SATX.
- Circle, StableFX na Arc (2026) — câmbio on-chain institucional, RFQ +
  liquidação atômica, permissionado. No ar na mainnet da Arc em
  22 de setembro de 2026 (mainnet da Arc em 16 de setembro de 2026).
  Usado em §2.5 / §11 como contraponto permissionado.
- Banco Central do Brasil, Resolução BCB 45/2020 — construção da PTAX:
  quatro pesquisas diárias com dealers, descartando as duas maiores e
  as duas menores cotações, a PTAX do dia como média das quatro
  pesquisas, publicada por volta das 13:05, horário de Brasília. Usada
  na §3.5 como preço de liquidação do SATBRL.
- FTSE Russell, *WMR FX Benchmarks methodology* (v30, janeiro de 2026) —
  taxas de fechamento das 16h de Londres: janela de cinco minutos
  15:57:30–16:02:30, amostragem de um segundo das operações executadas
  para as 21 moedas de negociação, mediana das ofertas de compra e de
  venda; regulado pela FCA, benchmark crítico desde 2024. Usada na
  §3.6 como preço de liquidação do SATJPY.
- Banco da Inglaterra, *Statistical Interactive Database — daily spot
  exchange rates* — publicado a cada dia útil de Londres por volta das
  16:00, horário de Londres, 23 moedas contra a libra, cotadas como
  moeda estrangeira por £ 1 (série do USD XUDLUSS); fixo depois de
  publicado, nunca revisado. O Banco afirma que são taxas à vista, não
  taxas oficiais. Usado na §3.7 como preço de liquidação do SATGBP.
- Banco Nacional Suíço, *Current interest rates and exchange rates* —
  taxas do franco das 11h publicadas em todos os dias úteis para EUR,
  USD, GBP e JPY; taxas calculadas pelo SNB com base nas taxas BFIX da
  Bloomberg, publicadas com quatro casas decimais, "apenas para fins
  informativos"; taxa de juros do SNB de 0,00% desde 20 de junho de
  2025. Tabela de 8 de dezembro de 2026: 1 USD = 0,8555 CHF,
  1 EUR = 0,9281 CHF. Usado na §3.8 como preço de liquidação do
  SATCHF.
- Reserve Bank of Australia, *Exchange rates — statistical table
  F11.1* — taxas de câmbio diárias publicadas em cada dia útil
  (exceto feriados públicos e bancários de Nova Gales do Sul), com
  base nas taxas de mercado por volta das 16h de Sydney, para o
  dólar americano e cerca de 18 outras moedas, mais o índice
  ponderado pelo comércio; o RBA as descreve como "indicações do
  valor de mercado" e afirma que elas "não devem ser usadas para fins
  regulatórios ou comerciais". O Australian Taxation Office usa as
  taxas do RBA desde 1º de janeiro de 2020. Tabela de 8 de dezembro
  de 2026: 1 AUD = 0,6561 USD, 1 AUD = 0,6040 EUR, TWI 61,3. Taxa
  básica do RBA de 4,85%, mantida em 8 de dezembro de 2026 após
  cinco altas em 2026 (3,60% para 4,85%), máxima em 18 anos. Usado
  na §3.9 como preço de liquidação do SATAUD.
- Bank of Canada, *Daily exchange rates* — uma única taxa de câmbio
  diária indicativa por moeda, publicada em cada dia útil até as
  16h30 do horário do leste, uma média diária: a média aparada das
  cotações indicativas da LSEG coletadas a cada minuto das 8h às 16h
  (horário do leste), para 26 moedas (taxas de meio-dia e de
  fechamento descontinuadas em 1º de maio de 2017); o Banco afirma
  que as taxas são "apenas indicativas e não se destinam a servir de
  referência para a execução de operações de câmbio". Histórico
  diário desde 3 de janeiro de 2017 (API Valet). Tabela de 8 de
  dezembro de 2026: 1 USD = 1,4256 CAD. Taxa overnight de 2,50%
  desde a alta de 25 pontos-base de 28 de outubro de 2026 (primeira
  alta desde julho de 2023; prime 4,70%); próxima decisão em 9 de
  dezembro de 2026, uma segunda alta para 2,75% amplamente esperada
  (pesquisa da Reuters, 24 de 30 economistas). Usado na §3.10 como
  preço de liquidação do SATCAD.
- Reserve Bank of New Zealand, *Exchange rates — tabela estatística
  B1* — taxas de câmbio diárias do dólar neozelandês contra 17
  moedas, mais o índice ponderado pelo comércio, publicadas cada dia
  útil por volta das 15h no horário da Nova Zelândia; desde 1º de
  maio de 2015, as taxas são os fixes das 14h da WM/LSEG, da
  Associação de Mercados Financeiros da Nova Zelândia. Tabela de 8 de
  dezembro de 2026: 1 NZD = 0,5401 USD. Taxa Oficial de Juros (OCR)
  de 2,75% em 8 de dezembro de 2026, elevada em 25 pontos-base para
  3,00% em 9 de dezembro de 2026. Usado na §3.11 como preço de
  liquidação do SATNZD.
- Sveriges Riksbank, *Search interest rates and exchange rates* —
  desde 27 de novembro de 2023, as taxas de câmbio publicadas pelo
  Riksbank são definidas pelo BCE (procedimento diário de
  concertação, normalmente por volta das 14:10 (horário da Europa
  Central)) e convertidas pelo Riksbank para taxas contra a coroa
  sueca; publicadas cada dia útil sueco às 16:15; taxas médias de
  mercado, apenas indicativas, "não devem ser usadas para fins
  transacionais". Tabela de 8 de dezembro de 2026: 1 USD = 10,3554
  SEK, 1 EUR = 11,2315 SEK. Taxa básica do Riksbank de 2,00% desde a
  alta de 25 pontos-base de 4 de novembro de 2026 (primeira alta em
  três anos); próxima decisão em 16 de dezembro de 2026. Usado na
  §3.12 como preço de liquidação do SATSEK.
- Norges Bank, *Exchange rates* — taxas médias diárias de cerca de
  40 moedas, o ponto médio entre as taxas de compra e venda no
  mercado interbancário num dado momento, baseadas nas taxas de
  mercado observadas por volta das 14:15 (horário da Europa
  Central), publicadas cada dia útil por volta das 16:00 (horário da
  Europa Central); o Banco afirma que as taxas "servem apenas como
  indicação e não vinculam o Norges Bank nem outros bancos". O valor
  em USD é igual ao EUR/NOK da concertação do BCE do mesmo dia
  dividido pelo EUR/USD, a mesma derivação da taxa em USD da SEK.
  Tabela de 8 de dezembro de 2026: 1 USD = 9,8612 NOK,
  1 EUR = 10,6955 NOK. Taxa básica do Norges Bank de 4,50% desde a
  alta de 25 pontos-base de 24 de setembro de 2026 (segunda alta do
  ciclo); próxima decisão em 17 de dezembro de 2026. Quadro de
  transferência (overførsel) do DNB, 8 de dezembro de 2026: compra
  de USD 9,8340, venda 9,9280. Usado na §3.13 como preço de
  liquidação do SATNOK.
- Banco de México, *Exchange rate (FIX)* — determinado em cada dia
  útil como uma média das cotações do mercado atacadista de câmbio
  para operações com liquidação em 48 horas; informado a partir das
  12:00 (horário da Cidade do México); publicado no Diario Oficial de
  la Federación um dia útil depois da determinação; usado para
  liquidar obrigações denominadas em dólares pagáveis no México no
  dia seguinte a essa publicação (Circular 3/2012, Título III,
  Capítulo V; série SF43718 do SIE). O FIX determinado em 9 de
  dezembro de 2026 foi 19,7590 (liquida obrigações em 11 de
  dezembro); o FIX que liquidou obrigações em 9 de dezembro foi
  19,8195 (determinado em 7 de dezembro). Conferências em 9 de
  dezembro de 2026: fechamento OANDA da Finnhub 19,8117, referência
  do BCE 19,7963, taxa de fechamento do Banxico 19,7740. Taxa básica
  do Banxico de 6,25% desde o corte de 25 pontos-base de 5 de
  novembro de 2026; próxima decisão em 17 de dezembro de 2026.
  Quadro de balcão do BBVA México, 9 de dezembro de 2026: compra de
  USD 18,9100, venda 20,0600. Usado na §3.14 como preço de liquidação
  do SATMXN.
- Documentação da Synthetix — fiat sintético (sUSD, sEUR, sJPY) e modelo
  de pool de dívida.
- Egorov, M. (2019), *StableSwap — efficient mechanism for
  Stablecoin liquidity* — o invariante StableSwap e o valor de
  referência A = 100. https://curve.fi/files/stableswap-paper.pdf
- Adams, H. et al. (2021), *Uniswap v3 Core* — liquidez concentrada,
  reservas virtuais, eficiência de capital de até 4000x em relação à
  v2. https://uniswap.org/whitepaper-v3.pdf
- Documentação da Curve, *CryptoSwap Exchange: Overview* e
  *Understanding CryptoSwap* — peg dinâmico via oráculo interno de
  EMA, rebalanceamento só quando as taxas cobrem o custo.
  https://docs.curve.finance/developer/amm/legacy/cryptoswap-overview
- Spark (2026), *Stablecoin AMMs Compared* — comparação de slippage
  on-chain: a US$ 100.000, Curve ~0,01% vs Uniswap v3 0,03–0,05%; a
  US$ 1.000.000, Curve 0,01–0,02% vs v3 0,05–0,10%.
  https://www.spark.money/tools/stablecoin-automated-market-maker-comparison
- Brasil, Decreto 6.306/2007, art. 15-B, com a redação do Decreto
  12.499/2025 — IOF de 3,5% sobre operações de câmbio para pessoas físicas
  (compras no exterior no cartão, câmbio em espécie, cartões pré-pagos de
  viagem, remessas), em vigor desde 11 de junho de 2025, restabelecido por
  liminar do Supremo Tribunal Federal em 16 de julho de 2025 (ADC 96,
  mérito pendente); 1,10% para remessas com finalidade de investimento,
  0,38% sobre o câmbio de entrada. Reverificado em dezembro de 2026.

## Aviso legal

Isto é um documento de projeto, não uma oferta de investimento nem
consultoria financeira, jurídica ou tributária. Os tokens SATX não existem
como tokens implantados. Nenhum fundo deve ser enviado para nenhum endereço
que afirme ser SATX. O projeto não foi auditado. Os números são simulações
sob premissas declaradas — incluindo taxas de câmbio ilustrativas (EUR/USD
1,08, USD/BRL 5,40) que não são cotações ao vivo — não são garantias.
Trocar tokens on-chain não remove obrigações tributárias ou de reporte na
sua jurisdição.
