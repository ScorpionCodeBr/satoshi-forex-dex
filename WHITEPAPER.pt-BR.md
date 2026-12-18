# Satoshi Forex DEX (SFD) — Cofres de moeda fiduciária com colateral em bitcoin, e o mercado que eles poderiam virar

**Protocolo:** Satoshi Forex DEX (SFD)
**Versão do desenho:** 0.11.1 (2026-12-18, `CHANGELOG.md`; um patch --
parâmetros inalterados, uma correção menor de código e os dispatches
hospedados medidos). Este corpo foi reescrito para a 0.10.0 e
costurado ao conselho de fechamento (DECISIONS 53); o texto v0.3.0 que ele substitui vive no histórico
do git.
**O que existe:** cofres DLC bilaterais, não fungíveis, de Nível 1, para USD,
EUR e BRL — desenho, motor e simulações na régua fechada de `V1_RULER.md`,
**NÃO um produto**. Adoção zero, sem liquidez viva, estabilidade/peg real não
provados, sem token, sem mainnet, sem auditoria independente, sem fundos
reais. Mainnet ou dinheiro real só com decisão expressa nova do autor.
**Idioma:** português brasileiro. Inglês: [WHITEPAPER.md](WHITEPAPER.md).

## Resumo

Um cofre SFD é um contrato entre duas partes na L1 do Bitcoin. Um usuário que
quer `M` unidades de exposição fiduciária e um provedor de hedge (HP) que quer
bitcoin comprado com alavancagem travam bitcoin num DLC Taproot 2-de-2; a
atestação de um oráculo sobre o preço BTC/moeda completa exatamente uma
transação de liquidação pré-assinada (CET). Dentro da faixa de colateral, o
usuário recebe `M` em bitcoin ao preço atestado, antes de taxas e até o
arredondamento da grade e de satoshis; o HP fica com o resto. Fora da faixa, a
divisão **trava no limite (clamp)**: abaixo do piso, o cofre inteiro vai para o
usuário (ainda valendo menos que o valor de face); acima do teto, paga a
divisão do teto. Nenhuma cauda cria colateral, e nenhuma frase deste documento
significa "você sempre recebe o valor de face de volta".

A v1.0 é esse cofre bilateral, em três caminhos de atestação (oráculo único,
limiar/threshold, coorte), mais um motor e um mercado emulados que testam
contabilidade e incentivos num só processo. A visão original — tokens SATX
fungíveis, uma DEX de câmbio 24/7 com pools e forwards — não está construída;
é um limite pós-v1.0 condicionado a evidência (DECISIONS.md seção 23), e este
documento mantém os dois separados em cada seção. Preço de moeda fiduciária é
dado externo, então o SFD é de confiança minimizada, nunca sem confiança; a
seção 4.4 diz a confiança de cada caminho exatamente.

Este documento é um desenho, não uma oferta de investimento nem recomendação
financeira, jurídica ou tributária.

## 1. Estado, em duas réguas

### 1.1 Os dois números, sempre juntos

| Régua | Progresso | Denominador |
|---|---|---|
| **v1.0** (`V1_RULER.md`) | **37/37 fatias fechadas = 100%** (condição da DECISIONS 53 cumprida em 2026-12-18: o primeiro push hospedado foi inexequível e o C7 reabriu em 36/37, depois o push corrigido em `17d4fe4` foi verde em `ci.yml` e `regtest.yml`, job a job em `GATES_C7_C8.pt-BR.md`) | Desenho bilateral, não fungível, de Nível 1, para USD/EUR/BRL — desenho, motor e simulações alcançáveis offline, em regtest/Signet e em emulação rotulada. Parcial conta zero. |
| **Visão completa, Fases 0–5** (`ROADMAP.md`) | **40,8%** | Tudo o que o roteiro promete, incluindo auditorias independentes, mainnet guardada, anos de operação limpa e as moedas da cauda longa. Pesos e aritmética no `README.md`; entrega parcial conta 0,5. |

A distância entre os números é o ponto: uma régua de laboratório fechada ao
lado de uma visão muito maior. O conselho de fechamento (DECISIONS 53,
2026-12-18) fechou o C8 e fechou o C7 condicionado à CI hospedada; o
primeiro push foi inexequível, o C7 reabriu em 36/37 pelo próprio
gatilho dessa condição, e o push corrigido em `17d4fe4` foi verde nos
dois workflows, então a condição foi cumprida, não dispensada. Os restos julgados, e os limites nomeados que
ficam, estão em `GATES_C7_C8.pt-BR.md`. Fechar a régua do laboratório moveu a
visão completa em exatamente nada.

### 1.2 O que a v1.0 é, e o que não é

A v1.0 é cofres DLC diretos entre a chave do usuário e um provedor de hedge,
mais emulação contábil. **Nenhum SATX transferível é emitido contra eles**,
porque um detentor secundário não tem a chave do cofre e não pode co-assinar os
rolls semanais nem uma saída na L1 (DECISIONS.md seção 23). SATX fungível de
Nível 2, rolls omnibus, autocustódia passiva e BULL2 negociável são limites
pós-v1.0 honestos, reabertos só com evidência: uma ponte madura e verificável ou
demanda demonstrada, mais os portões da seção 23. Onde este documento diz
SATUSD, SATEUR ou SATBRL, quer dizer um cofre daquela moeda, não um token que
alguém possa deter ou negociar. As moedas posteriores (seções 3.6–3.14) são
desenhos no papel, fora da v1.0.

## 2. O problema

### 2.1 Um mercado com horário de funcionamento

O câmbio move cerca de US$ 9,6 trilhões por dia (pesquisa trienal de bancos
centrais, abril de 2025; Apêndice B) e ainda fecha nos fins de semana, precifica
por tamanho, liquida por bancos correspondentes em dias e exige um banco para
entrar. Spreads de varejo e, em algumas jurisdições, tributos sobre a operação
ficam por cima: no Brasil, o Decreto 12.499/2025 fixa 3,5% de IOF sobre o câmbio
de saída em geral para pessoas físicas. As alternativas on-chain até aqui são
permissionadas (stablecoins de emissor que podem ser congeladas, só instituições
aprovadas) ou sem lastro (exposição sintética sem direito a colateral). Um cofre
com colateral em bitcoin cuja matemática é agnóstica de moeda é um laboratório
crível para exposição fiduciária 24/7, em autocustódia, e cruzamentos diretos.
Se ele pode virar mercado depende das partes não provadas nomeadas nas seções 9 e
10: economia do provedor de hedge sob estresse, independência do oráculo,
fungibilidade sem perder a saída, e auditorias. Negociar on-chain não removeria
obrigações tributárias ou de declaração onde você vive; isto não é recomendação
tributária.

## 3. O cofre

### 3.1 Definição

Para valor de face `M` na moeda X ao preço de entrada `P0` (BTC/X, TWAP de 1
hora), o usuário trava `C = M / P0` BTC e o HP trava a parte da sua classe
(seção 3.2) numa única saída DLC Taproot 2-de-2. As duas partes pré-assinam, com
assinaturas adaptadoras, uma CET por resultado anunciado do oráculo, mais um
reembolso com timelock. O oráculo revela exatamente um segredo de resultado;
essa revelação completa exatamente uma CET, que qualquer parte pode transmitir
sozinha. Dentro da faixa, a liquidação paga ao usuário `M / P1` BTC ao preço
atestado `P1`, antes de taxas, até o arredondamento da grade e de satoshis; o HP
recebe o resto. O cofre deve rolar a cada 7 dias, ou antes a ±30% (seção 4.5),
para um sucessor ao novo preço, de modo que a faixa se reancore antes de um
movimento comum chegar à borda. Um roll precisa de uma
co-assinatura do lado do usuário a cada 7 dias (ou de um delegado): armazenamento frio passivo não é
propriedade da v1.0.

Um só colateral para todas as moedas é a generalização: só o feed de preço muda
por moeda, cofres de moedas diferentes são independentes, e a contabilidade do
seguro é por moeda. É também o risco compartilhado: uma queda do bitcoin atinge
todas as moedas de uma vez, e a perna BTC/USD é comum a todo cruzamento.

### 3.2 Classes, a grade e o clamp contínuo

Existem duas classes. **2x:** cada lado trava `C`, total `2C`, faixa
[0,5x, 2,0x] de `P0`; a posição do HP é comprada 2x. **1,5x** (DECISIONS.md
seção 21): o HP trava `2C`, total `3C`, piso `P0/3`, teto 2,0x — mais colateral
sob o mesmo valor de face, a um custo de funding maior para alguém; a parte de
funding do HP sobre o travado cai pela metade (1,20% contra 2,40% a 300 pb/ano,
`V1_RULER.md` B10). A classe 1,5x é termos e grade de biblioteca mais emulação de
diário num só processo, com um bucket de coorte 1,5x confirmado em regtest; o
driver WP5 continua só 2x, e não existe capital vivo de HP para nenhuma classe.

Por cofre, os resultados anunciados são uma grade de 301 passos pela faixa
**mais duas caudas: 303 CETs por nível** (DECISIONS.md seção 37). O passo **301**,
preço estritamente abaixo do preço do passo 0, paga o cofre inteiro ao usuário,
HP 0, dito diretamente como total/0. O passo **302**, preço estritamente acima do
preço do passo 300, paga exatamente a divisão do teto. `price_bps` carrega
sentinelas (0 e 4.294.967.295 — ilimitado abaixo/acima, nunca um preço e nunca um
gatilho de roll); os preços de fronteira em si ainda liquidam os passos 0/300, e
um centavo fora liquida a cauda, centavo a centavo nas duas classes. Um anúncio
anterior às caudas é outro evento, com outro id de conjunto, e falha fechado,
nunca atualizado em silêncio. A conservação usuário + HP = total vale para todos
os 303 resultados, nas duas classes. Um roll a partir de uma cauda é recusado pelo
nome em toda parte: o preço real é desconhecido, só a fronteira, então nenhum
sucessor pode ser precificado a partir dela — liquide a cauda e reabra em termos
novos.

As caudas existem porque uma passagem adversarial reproduziu a ausência delas
(`GATES_C7_C8.md`): no exemplo da seção 3.3, −50,0% pagava 100% do valor de face
e −50,1% não tinha CET, então o reembolso pagava 49,9% do valor de face — cerca
de 50 pontos por uma impressão de 0,1%, um incentivo direto a suborno no piso; a
+100,1% o reembolso entregava ao usuário BTC valendo 200,1% do valor de face.
Depois das caudas, mesmo exemplo, percentual do valor de face àquele preço, antes
de taxas (DECISIONS.md seção 37): 2x a −50,1% paga 22.222.222 sats ao usuário
(99,80%, era 49,90% pelo reembolso); −60% 80,00% (era 40,00%); +100,1% a divisão
do teto 5.555.556 / 16.666.666 (100,05%, era 200,10%); 1,5x a −70% 33.333.333 sats
(90,00%, era 30,00%); 1,5x a +100,1% 5.555.556 / 27.777.777. Contínuo nas duas
fronteiras, sem penhasco — e ainda um clamp, não o peg: abaixo do piso o cofre
vale menos que o valor de face, e acima do teto o usuário ganha além do valor de
face (125% a +150%) enquanto o ganho do HP tem teto, o que um HP precifica no
funding.

A quantização da grade é real e medida. Na grade linear legada v1, varrido a
cada US$ 1, o pior desvio do valor de face exato é **50,4 pb a 2x e 83,0 pb a
1,5x**, além da franquia de 50 pb do fundo de seguro — que é primeira perda só
de gap e nunca encontra o desvio dentro da faixa (DECISIONS.md seção 39). A
grade v2 de razão constante adotada está agora fiada, versionada (cofres v1
ficam com as suas linhas bit a bit; a v2 é uma escolha explícita amarrada no
id do cofre): as mesmas 301 CETs mais as caudas, os mesmos centavos de
fronteira, peg exato, seletor por ponto médio exato, e medida no código fiado
a cada US$ 1 no pior de **23,2 pb (2x) e 30,0 pb (1,5x)**, dentro do critério
de 50 pb, médias com sinal +0,02/+0,04 pb, desvio absoluto médio honestamente
sem mudança (11,55/14,93 pb). De um jeito ou de outro o desvio é bilateral e o
fundo não o cobre. A borda antecipada da v2 é a imagem do seletor dos preços
de gatilho (DECISIONS.md seção 47: passo 73 precificado 6,02 pb de P0 dentro
da linha, declarado, sem buraco e sem clamp), e as duas liquidações v2 estão
gastas em regtest 12/12.

### 3.3 Exemplo — rodado do código

Cofre em USD, valor de face **US$ 10.000**, `P0` = US$ 90.000/BTC (ilustrativo, não
é cotação). Números produzidos em 2026-12-17 por `prototype/lifecycle.py`; taxas
de `spec/params.json`. Cada lado trava **11.111.111 sats**; total 22.222.222 sats.
A taxa de cunhagem de 0,10% do lado do usuário é 11.111 sats; taxas de minerador
da L1, funding e spread não estão nesta tabela.

| BTC na liquidação | Você recebe | Provedor recebe | Leitura |
|---|---|---|---|
| US$ 45.000 (−50%, piso) | 22.222.222 sats | 0 | Valor de face, exatamente no piso |
| US$ 63.000 (−30%) | 15.873.016 sats | 6.349.206 sats | Valor de face; gatilho de roll antecipado |
| US$ 81.000 (−10%) | 12.345.679 sats | 9.876.543 sats | Valor de face, antes de taxas |
| US$ 90.000 (sem mudança) | 11.111.111 sats | 11.111.111 sats | Os dois inteiros |
| US$ 99.000 (+10%) | 10.101.010 sats | 12.121.212 sats | Valor de face; provedor ganha 2x o movimento |
| US$ 180.000 (+100%, teto) | 5.555.556 sats | 16.666.666 sats | Valor de face no topo da grade |
| US$ 36.000 (−60%, gap, cauda 301) | 22.222.222 sats = **US$ 8.000 (80% do valor de face, antes de fundo/taxas)** | 0 | Cofre inteiro ao usuário; a falta é real |

O EUR é o mesmo cofre com um feed BTC/EUR; cofres em USD e EUR foram financiados e
liquidados na Signet sob uma rodada de oráculo, as duas CETs confirmadas no bloco
335268 (2026-12-15, desenho anterior às caudas). Isso prova o caminho do protótipo
numa rede de teste, não um peg.

### 3.4 Os desenhos por moeda, condensados e auditados

As seções 3.5–3.14 mantêm a aritmética auditada de cofre de cada moeda projetada,
às suas taxas pesquisadas e datadas (dezembro de 2026, não são cotações ao vivo).
A pesquisa mais longa de feed, custo e volatilidade do corpo v0.3.0 vive no
histórico do git; todo número derivado continua afirmado por `simulate.py` e
recomputado de forma independente por `scripts/audit_currency_math.py` (167
verificações, Apêndice A). As comparações de custo nesses scripts são aritmética
de modelo contra cotações datadas — não há AMM viva, não há liquidez viva e não há
rota que alguém possa tomar hoje; por exemplo, a comparação datada do JPY dá
líquidos ¥ 1.592.500 pela rota do banco contra uma economia modelada de
+¥ 13.196,75, o que prova aritmética, não um preço em oferta. Só o BRL está na
v1.0 (regtest, seção 9); o resto são desenhos de moedas posteriores, cada uma
precisando da sua própria revisão de diversidade de oráculo antes de qualquer
lançamento. "Valor de face" abaixo é um valor de cofre, não um token emitido.

### 3.5 SATBRL: a primeira moeda emergente, projetada (dezembro de 2026)

**Estado:** na v1.0; cofre liquidado e rolado em regtest (23/23, fixes sintéticos de ponto médio da PTAX; sem feed vivo, sem conjunto de limiar, sem peg real provado).

**Cofre.** Valor de face **R$ 10.000 SATBRL**. Taxas pesquisadas, datadas de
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

### 3.6 SATJPY: a terceira moeda mais negociada, projetada (dezembro de 2026)

**Estado:** desenho de moeda posterior, fora da v1.0; nenhum cofre, oráculo ou liquidez existe.

**Cofre.** Valor de face **¥ 1.000.000 SATJPY** — ¥ 10.000 são cerca de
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

### 3.7 SATGBP: a quarta moeda mais negociada, projetada (dezembro de 2026)

**Estado:** desenho de moeda posterior, fora da v1.0; nenhum cofre, oráculo ou liquidez existe.

**Cofre.** Valor de face **£ 10.000 SATGBP** — cerca de US$ 13.000 à taxa de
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

### 3.8 SATCHF: a sexta moeda mais negociada, projetada (dezembro de 2026)

**Estado:** desenho de moeda posterior, fora da v1.0; nenhum cofre, oráculo ou liquidez existe.

**Cofre.** Valor de face **CHF 10.000 SATCHF** — cerca de US$ 11.682 à taxa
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

### 3.9 SATAUD: a sétima moeda mais negociada, projetada (dezembro de 2026)

**Estado:** desenho de moeda posterior, fora da v1.0; nenhum cofre, oráculo ou liquidez existe.

**Cofre.** Valor de face **AUD 10.000 SATAUD** — cerca de US$ 6.576 à taxa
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

### 3.10 SATCAD: a oitava moeda mais negociada, projetada (dezembro de 2026)

**Estado:** desenho de moeda posterior, fora da v1.0; nenhum cofre, oráculo ou liquidez existe.

**Cofre.** Valor de face **CAD 10.000 SATCAD** — cerca de US$ 7.015 à taxa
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

### 3.11 SATNZD: a décima quinta moeda mais negociada, projetada (dezembro de 2026)

**Estado:** desenho de moeda posterior, fora da v1.0; nenhum cofre, oráculo ou liquidez existe.

**Cofre.** Valor de face **NZ$ 10.000 SATNZD** — cerca de US$ 5.401 à taxa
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

### 3.12 SATSEK: a décima terceira moeda mais negociada, projetada (dezembro de 2026)

**Estado:** desenho de moeda posterior, fora da v1.0; nenhum cofre, oráculo ou liquidez existe.

**Cofre.** Valor de face **kr 10.000 SATSEK** — cerca de US$ 966 à taxa de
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

### 3.13 SATNOK: a décima sexta moeda mais negociada, projetada (dezembro de 2026)

**Estado:** desenho de moeda posterior, fora da v1.0; nenhum cofre, oráculo ou liquidez existe.

**Cofre.** Valor de face **kr 10.000 SATNOK** — cerca de US$ 1.014 à taxa de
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

### 3.14 SATMXN: a décima quarta moeda mais negociada, projetada (dezembro de 2026)

**Estado:** desenho de moeda posterior, fora da v1.0; nenhum cofre, oráculo ou liquidez existe.

**Cofre.** Valor de face **Mex$ 10.000 SATMXN** — cerca de US$ 506,10 à taxa
de dezembro de 2026, o número redondo. Taxas pesquisadas, datadas de
9 de dezembro de 2026 (não são cotações ao vivo): BTC/USD
US$ 49.342,13 (fechamento diário do BTC/USD público —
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

## 4. Três caminhos de atestação

A matemática do cofre é uma; quem atesta, e o que a atestação vaza, tem três
respostas. Elas liquidam o mesmo clamp, então uma queda nunca liquida de dois
jeitos.

### 4.1 Oráculo único

Uma chave de oráculo anuncia o evento por cofre (303 resultados) e revela um
segredo. As rodadas amarram um TWAP, uma parada de cruzamento e um registro de
nonces. É o único caminho que rodou na Signet (USD/EUR, bloco 335268, anterior às
caudas); as suas caudas foram confirmadas em regtest primeiro: 19/19 verificações
(`prototype/regtest/rehearse_tail_cets.py`), onde, no cofre protótipo de US$ 100, a
301 confirmou como uma única saída de 222.022 sats depois da taxa de 200 sats, a
302 como 55.556 / 166.466, e o próprio consenso recusou o segredo de piso/teto na
cauda. A confiança é total naquela única chave: ela pode atestar qualquer
resultado anunciado, ou ficar em silêncio e forçar o reembolso.

### 4.2 Oráculo de limiar (threshold)

Sete operadores sob **duas chaves de grupo FROST distintas**: normal 5-de-7 e
estresse 6-de-7 (BTC move >20% em 1 hora), cada nível com sua própria grade de
CETs disjunta e um DKG de nonce novo por evento de cofre — uma chave só não prova
quantos assinaram. Timelocks absolutos assimétricos: CETs de estresse finais no
vencimento, CETs normais no vencimento+3.600 s — uma janela de prioridade de uma
hora na L1 para o 6-de-7, não imposição absoluta; depois da janela, o 5-de-7 volta
a valer se nenhuma CET de estresse confirmou. Imposição absoluta precisa de
capacidade de covenant que o Bitcoin de produção não tem, e é limite pós-v1.0.
Partes reais de DKG 5-de-7/6-de-7 completaram as CETs dos dois níveis em regtest
(21/21, o consenso rejeitando o segredo do outro nível), a rodada de preço v2 é
assinada por essas partes, consumida falhando fechado pelo motor, e assinada numa
sessão por operador sobre transporte loopback; a vivacidade do oráculo sob
partição/perda/atraso/queda é medida em emulação (DECISIONS.md seção 31: fora do
limite dito, falha fechado e nunca dois preços). **Fronteira:** um só processo
detinha os operadores, então independência não está provada; o limite de viés do
DKG Joint-Feldman e um canal Noise_XX vetado continuam limites reais. As duas
caudas de limiar já foram gastas nos dois níveis em regtest (**49/49**,
`docs/threshold-tail-regtest-2026-12-17.md`): 301/302 sob estresse 6-de-7 dentro
da janela e normal 5-de-7 depois de vencimento + 3.600 s, mais controles de
fronteira genuína, de partes reais de DKG, consenso real, mocktime — sem provar
independência nem rodada viva de preços (o transporte da liquidação antecipada desde então roda processos locais separados, seção 4.5; isso não é independência).

### 4.3 Buckets de coorte

Um anúncio por cofre singulariza o cofre diante do oráculo. O caminho de coorte
(DECISIONS.md seções 33, 36, 38) anuncia um evento sem id de cofre por coorte
(moeda, vencimento), em agenda diária; cada cofre pré-assina a tabela fixada
inteira, **5.501 buckets por nível** (0..5500): a faixa nos seus representantes,
abaixo do piso o total inteiro ao usuário, acima do teto a divisão do teto — o
mesmo clamp da seção 37, um nonce, uma revelação, contagens e tamanhos em bytes
idênticos para cada cofre de cada classe e entrada. A enumeração completa foi
escolhida por um conselho com critérios fixados antes de contar
(`docs/cohort-tail-council.md`); uma faixa estendida foi rejeitada de saída (o
mesmo penhasco, mudado de lugar), e a decomposição em dígitos multiplica as
cerimônias de nonce por 13. O preço medido é real: cerca de 38,5 segundos de CPU de
pré-assinatura de um cofre em release, 759.340 bytes guardados, cerca de 1,08 MB
por parte na rede; um provedor com 10.000 cofres de coorte assina cerca de 53 horas
de CPU por semana e guarda 7,6 GB; montagens em debug custam cerca de 293 segundos
de CPU cada, então suítes de coorte pertencem ao release. Um celular barato não foi
medido — não existe hardware físico neste projeto, então tempo de celular é um
limite não medido. Privacidade, precisamente: não singularização pelo oráculo, não
anonimato — valores de financiamento e tempos continuam públicos. **Fronteira:**
as caudas de coorte estão provadas por regressão em emulação (cada bucket liquida
e conserva, nenhum salto de um bucket chega a 1% do total, planos só de faixa
recusam pelo nome) **e gastas em regtest, 47/47**
(`docs/cohort-tails-regtest-2026-12-17.pt-BR.md`): cauda inferior, cauda superior
e as duas fronteiras de piso (2x e o bucket de poeira 1,5x), cada uma da tabela
completa de 5.501 buckets pré-assinada em release, de partes reais de DKG
5-de-7/6-de-7, o consenso recusando o segredo do bucket vizinho. Borda honesta: só
esses buckets foram gastos — a conservação dos 5.501 é a regressão de biblioteca,
não 5.501 gastos; um só processo, buckets escolhidos, só USD, mocktime.

### 4.4 O modelo de confiança, exatamente por caminho

| Caminho | Você confia em | Você não precisa confiar em | Silêncio / recusa |
|---|---|---|---|
| Oráculo único | Aquela única chave atestar o resultado verdadeiro, a tempo | A contraparte para liquidar: a CET atestada transmite sozinha | Reembolso depois do timelock, o colateral de cada lado |
| Limiar | Que 5-de-7 (6-de-7 na janela de estresse) não conspirem nem compartilhem uma só falha; independência não provada — um só processo em todo ensaio | Qualquer operador sozinho; a contraparte no vencimento | Reembolso; liquidação antecipada fiada e provada em regtest, transporte construído em emulação local (4.5) |
| Coorte | O mesmo conjunto de limiar, mais a tabela fixada; o oráculo não pode singularizar o seu cofre | Qualquer operador sozinho; que o oráculo conheça os seus termos | Reembolso; checkpoint antecipado de coorte gasto em regtest 15/15, transporte em emulação local (4.5); roll a partir de CET de coorte ainda não existe |

Em todo caminho você também confia: no consenso do Bitcoin, na correção deste
código não auditado, na custódia da sua própria chave, e em que o preço atestado
era verdadeiro na sua janela (seção 5). Ninguém guarda o seu bitcoin por você — e
ninguém pode fazer o cofre valer o valor de face abaixo do piso.

### 4.5 Rolls, por caminho

A cada 7 dias, ou antes a ±30%, o cofre deve rolar para um sucessor ao novo preço,
com aritmética exata de complemento ou retirada. Rolls no driver e no keeper estão
fechados em regtest (A8: complemento exato de 95.738 sats a −30% para o cofre
reaberto de 317.460 sats, retirada de 50.782 sats a +30% para 170.940; A13: rolls
co-assinados confirmados, valores lidos de volta das transações confirmadas). O
roll WP6 na Signet que vence em 2026-12-22 é uma observação datada, não um
resultado; se falhar, A8 reabre.

**Por caminho, precisamente (achado do C8).** Um roll precisa de co-assinaturas. No
caminho de oráculo único, recusa ou tempo esgotado liquida a CET atestada sozinha —
corrigido de um anterior "recusa → reembolso", que a −30% pagaria à parte que
recusa 47.719 sats (DECISIONS.md seções 25, 35); liquidação por recusa do HP não é
sem taxa na v1.0. Nos caminhos de limiar e de coorte, as CETs de nível carregam
`lock_time = vencimento` (estresse) ou +3.600 s (normal), então um roll antecipado
a ±30% é **só cooperativo**, e nos drivers fiados uma recusa seguida de queda
maior ainda liquida só no vencimento, no clamp da cauda. **Atualização, no mesmo
dia (DECISIONS.md seção 41, `docs/early-settlement-council.md`):** o mecanismo
que tira a contraparte — nunca o oráculo — dessa saída está decidido, implementado
nas camadas de oráculo e de transação e provado por consenso no caminho de
limiar: um evento antecipado de primeira passagem (de hora em hora; 184/196 CETs
a mais a 2x/1,5x, um DKG de nonce por cofre) cuja CET a −40% confirmou em regtest
cerca de sete dias antes do vencimento, de seis partes reais de DKG, **11/11**, o
consenso recusando a revelação do passo errado; a forma de coorte são checkpoints
de estresse de seis em seis horas. **Fiado no mesmo dia (DECISIONS.md seção 44):**
sessões entre duas partes e a codificação `SFDE`, o keeper agnóstico de cadeia
nomeando o sucessor cooperativo na mesma entrada (cofre novo sem preço numa
cauda), enchimento, o runbook do operador, e o checkpoint de coorte gasto sob
consenso, **15/15** — um checkpoint dentro da faixa não completa nenhuma linha,
cerca de −40% confirmado dias antes do vencimento, abaixo do piso um prefixo de
cauda de 2 dígitos. O ciclo 3 construiu o transporte (DECISIONS.md seção 46): processos de
operador separados, queima com fsync antes de qualquer parte ir ao fio e
recusada de novo depois de SIGKILL, partes criptografadas par a par,
agregação atômica com o slot de escrita única do quadro, um keeper varrendo
o quadro com CPFP só para parte; e a liquidação antecipada na grade v2 na
borda por preço, regtest 12/12 (seção 47). Ainda aberto, por isso o C8 não se
fecha sozinho: o provisionamento não é a cerimônia de DKG, os lotes de nonces
de dígito (84 por dia) e um proponente de reserva não rodam sobre esses
processos, o sucessor é nomeado, não executado, e nenhum operador é
independente — emulação local, uma máquina só. Liquidação antecipada paga; reabrir um
sucessor continua roll cooperativo ou cofre novo.

### 4.6 Reembolso e sobrevivência ao mercado de taxas

O reembolso com timelock é a saída só para silêncio do oráculo: o colateral de cada
lado, que numa queda vale muito menos que o valor de face — silêncio numa queda é
o pior caso, e o desenho diz isso. Os drivers fixam uma carência de 86.400 s, e
desde 2026-12-17 (DECISIONS.md seção 40) esses 86.400 s são o próprio piso do
construtor: +1 s, +3.601 s e +86.399 s recusam pelo nome em Rust e no registro do
keeper em Python, nos três caminhos. A
sobrevivência ao mercado de taxas (DECISIONS.md seção 29) é um construtor simples
de aumento CPFP v2 com teto de taxa obrigatório e recusa além dele, um roll
planejado precificado como a própria filha CPFP, e um ensaio de congestionamento em
regtest em escala emulada. Limites: sem driver vivo de aumento automático, mercado
observado por quem chama, e financiamento de entrada exata sem troco não tem caminho
unilateral de aumento.

## 5. Dados do oráculo

BTC/USD é a mediana de um conjunto público de bolsas à vista; BTC/X líquido usa
spot direto do mesmo conjunto mais um local onde o par é líquido; X fino usa
`BTC/USD × USD/X`, onde USD/X é a mediana da taxa de referência do banco central e
de dois feeds comerciais de câmbio. Rejeição de extremos de 0,5% para cruzamentos,
1% para BTC. TWAPs: 1 hora para liquidação/roll, encurtado para 15 minutos numa
hora de estresse (DECISIONS.md seção 3); 5 minutos para recentrar a AMM no modelo.
O BRL se amarra ao ponto médio exato dos dois lados da PTAX (seção 20): nenhuma
parte é dealer no fix, então qualquer lado sozinho entregaria a uma parte uma renda
sistemática de meio spread; lado faltando ou par invertido recusa pelo nome. A PTAX
fixa o valor devido; uma cotação viva move o dinheiro. Identidades, chaves e feeds
do oráculo devem ser públicos, para qualquer um verificar uma assinatura contra o
preço publicado — mas sete operadores independentes, uma rede real e câmbio
comercial intradiário são limites pós-v1.0, e assinar spot não é verdade de local
de negociação. Um fixing diário contra um TWAP de 5 minutos é um desencontro dito,
não resolvido.

## 6. A camada de mercado é emulação

O motor, a AMM, o roteador, o seguro, a escada de tetos e os forwards rodam como
números de livro-razão num só processo. Eles testam contabilidade e incentivos sob
premissas ditas; não são uma DEX em que alguém possa negociar, e nenhuma cotação
desta seção inclui liquidez viva, porque nenhuma existe.

### 6.1 AMM e roteador, no modelo

Pools híbridas amarradas ao oráculo (DECISIONS.md seções 8–11): liquidez
concentrada recentrada pelo oráculo como perna principal (faixa de gênese de 50 pb
de meia-largura, escalada por volatilidade), stableswap de reserva (A = 25),
cunhagem/resgate como encosto final; reservas de gênese 50% CL / 50% stableswap;
taxa de troca de 0,05%, divisão 80/20/0 LP/seguro/protocolo até o fundo chegar à
meta. Durante um disjuntor (>20% em 1 hora), trocas e depósitos pausam até um
re-centramento de nível de estresse; retiradas e pedidos de taxa nunca pausam. O
roteador cota cofres inteiros e subconjuntos exatos de vários cofres numa escada de
denominações (seção 26, sem pool de amortecimento). A cotação v2 (DECISIONS.md
seção 42) admite a cauda 302 acima do teto exatamente na divisão do teto —
plana, de modo que empurrar um preço além do teto ganha 0 sats — e recusa a 301
pelo nome antes de reservar, porque `gap_settle` é essa saída. Rotear uma
liquidação de gap mais o seu saque para uma cunhagem nova foi contado e
recusado (DECISIONS.md seção 49: não se financia na mesma face, escrow não é
produto, as pausas do saque e do disjuntor, um fundo fino por ordem de
chegada, um penhasco de fronteira medido de 28.614 sats — a fronteira da 301
do livro não é plana; em bruto na L1 ela é); a rota só-de-saída está
construída, e a perna de mint com rombo zero dela foi removida em
2026-12-18 (M5: a banda dedutível re-alavancava 99,9% da face com
seguro novo um centavo acima de um gatilho de pausa de 1 satoshi;
`docs/m5-cliff-and-relever-council-2026-12-18.pt-BR.md`), 0 sats
sobre a sequência manual.
Diários velhos repetem sob a versão 1 bit a bit, e um cofre é cotado na versão
de grade fixada nele. As taxas de cunhagem/resgate são 0,10% cada no
modelo. Uma pool cotando pior que o encosto seria arbitrada — num mercado com
arbitradores, que esta emulação não tem.

### 6.2 Forwards, com teto — nunca "garantidos"

Um forward bilateral é um DLC com data futura de liquidação. Para limitar o pior
caso dentro da faixa, **o hedger trava 2x o valor travado em BTC no início e o HP
trava 1x** (a assimetria [0,5x, 2,0x]); para um hedge de € 100.000, são cerca de
€ 200.000 de BTC travados pelo exportador — o custo de capital é o limite principal
do produto. O exemplo de € 100.000 a EUR/BRL 5,832 tem valor de strike de
R$ 583.200 **dentro da sua faixa de colateral**. É um forward com teto e
colateralizado, não R$ 583.200 garantidos: além da faixa, o pagamento trava no
valor de fronteira, o colateral é em BTC (risco de direção errada), rolls a ±30%
podem exigir complementos de qualquer lado, e "sem chamadas de margem" quer dizer
sem chamadas intradiárias dentro da faixa, não sem capital adicional num roll. O
`simulate.py` imprimir a aritmética do strike prova aritmética, não pagamento.
Forwards são emulação, condicionados a o spot ser provado antes (DECISIONS.md
seção 22).

### 6.3 Roteamento fracionário e a pausa de classe B

O roteamento fracionário (seção 26) é uma escada de denominações mais um roteador
exato de subconjuntos, exato só na unidade da escada, re-escadear no roll não
ligado, cofres de saída pré-abertos com HP casado supostos. A pausa de fim de
semana/velhice de classe B (seção 27) falha fechada em trocas e depósitos, nunca em
retiradas ou pedidos, com gênese larga e taxa de velhice de raiz da idade —
emulação não amarrada: não existe pool de classe B amarrada, rodada de classe B
assinada nem feed de fixing, então relógio e hora do fixing são afirmados por quem
chama. O fator R global foi rejeitado para o Nível 1 com números de conselho (seção
28: sem portador atômico, o corte paga o HP do cofre seguro, uma corrida fabricada,
par quebrado); o candidato continua desligado por teste.

## 7. Economia: um livro-razão, e o único portador que o Bitcoin permite

### 7.1 Fundo, taxas e teto — o limite declarado

**Entre dois estranhos bilaterais continua não havendo portador, e agora isso é
uma prova, não uma lacuna** (DECISIONS.md seção 43): um fundo mútuo aberto sem
confiança precisa de um covenant que o Bitcoin não tem, quem pode assinar um
gasto do fundo ainda não enumerado pode assinar um roubo, e um teto global ou uma
taxa de protocolo compulsória são impossíveis pela mesma razão — dois estranhos
sempre podem financiar um DLC bilateral simples do qual nenhuma regra de consenso
jamais saberá. O que pode existir é um clube, e ele foi construído: o **fundo de
época de coorte segurada fechada**. A custódia é dos membros, n-de-n, caminho de
chave morto, nenhum custodiante para caucionar; os termos segurados v2 pagam as
taxas da época na cadeia, na transação de financiamento; uma sessão antes de
qualquer transmissão fixa a consolidação, um saque por bucket curto travado por
adaptor à mesma atestação de coorte que liquida os cofres (sem pedido, sem fila,
o corte proporcional nas saídas assinadas) e as dissoluções; o teto amarra a
oferta segurada na inscrição e cofres não segurados de jeito nenhum. Regtest
**24/24**, a tabela inteira de 3.071 buckets pré-assinada e recalculada sem
segredo, roubos e um saque duplo recusados pelo consenso. Bordas exatas: o
construtor em Rust e os drivers agora emitem a saída de taxa v2 (DECISIONS.md
seção 48, regtest 18/18, um saque do nível normal gasto na cadeia; 84 sats de
poeira na escala do WP5, então os cofres WP5 entregues recusam seguro pelo
nome), mas a transação de roll não carrega saída de taxa v2, o protocolo de
montagem em pedaços está precificado, não construído, o carrego do ensaio foi
cunhado, não acumulado por anos,
uma época de prêmios é 0,078% de um rombo a −55%, e acumulação contra a vontade
dos membros não é reivindicada. **A cobertura é só no vencimento por
padrão, e sair antes a perde** (DECISIONS.md seção 51, impresso nos
próprios termos segurados): o adversarial final reproduziu um detentor
que pagou o prêmio, liquidou antes numa queda no meio da época e não
recebeu nada quando o preço se recuperou. A indenização foi contada
impossível no teto de membros (subconjuntos de reclamantes); a resposta
opcional é uma tranche antecipada paramétrica, UTXO separado pré-assinado
por banda de checkpoint e pagando pelo índice, não por prova de saída,
com o risco de base dito -- aguentar a queda também recebe, e a primeira
reivindicação transmitida a gasta. Fora de uma época segurada, tudo abaixo é
contabilidade, não dinheiro que alguém possa pedir. No livro-razão: fundo por moeda, meta de 5% da oferta daquela
moeda; teto efetivo `min(nível, max(nível-0, fundo/2,5%))`, de modo que promoção
sem fundo financiado não destrava nada além do teto de arranque (seção 24); taxa de
funding na curva com dobra e teto das seções 21–22, ligada na seção 34 e
indexada em `spec/params.json`: 3% ao ano até 80% de utilização, teto duro de
12% a 100%, sobre o nocional, piso de 20% ao fundo / resto ao HP, a cunhagem
pausando além da utilização cheia em vez de a taxa subir sem limite. A faixa
velha de estabilidade de 1–8% está substituída como taxa — não há piso de 1%
sob a curva, 3% é o nó de base dela, não um padrão escolhível — e os mesmos
números sobrevivem só como outra quantidade: a taxa explícita de governança
de [100, 800] pb do caminho legado de acúmulo (o keeper composto, que não tem
registro com caução, ainda cobra essa taxa e não é funding por utilização),
cujo limite de falsificação de 800 pb no replay nunca é alargado para 1.200;
no motor ligado esse acúmulo legado tem tempo zero depois de um acúmulo de
funding, então os dois nunca cobram em dobro (reconciliado em 2026-12-17,
`docs/router-tail-quote-v2-and-funding-parameters-2026-12-17.pt-BR.md`); taxa de roll de protocolo de
1 pb (0,01%) do colateral do sucessor, o lado do usuário paga, no máximo uma
cobrança por 7 dias por linhagem, teto anual de 0,52%, 50% fundo de seguro / 50%
keeper que executa; repasse de taxa de mineração com teto (seção 32); registro de
capacidade de HP com caução, onde a UTXO de caução é prova de fundos na hora da
checagem, não uma trava confiscável.

O corte (haircut) é quantificado, não escondido (seção 30): um fundo de 5% cobre um
gap 2x só até −51,46%; a −60% a recuperação no livro-razão é 82,00% (80,00% da
cauda do cofre, o resto fundo, dentro de uma época segurada com carrego financiado). A −60% a CET 1,5x ainda
paga ao detentor 100,00% em simulação, a −70% 91,50% contra 61,50% a 2x
(`scripts/b10_class_1_5x_stress.py`). Além do fundo, corte proporcional por maior
resto. O tempo-até-o-fundo no ABM de estresse inclui receita de troca de uma pool
que o Nível 1 não tem — um cenário declarado, dito em voz alta.

### 7.2 Quem paga

O livro-razão de quem-paga nomeia um pagador por linha, e o seu achado duro fica: um
cofre de US$ 10.000 a 20 sat/vB e 3% de funding **faz o HP perder 161 pb a preço
plano**; o valor nocional de equilíbrio das taxas de mineração é 16.701 (seção 30).
O provedor não é lucrativo por construção; cofres pequenos são antieconômicos
naqueles termos, e nenhum parâmetro deste documento encontrou um HP real. A rotatividade
é fixada num só sentido (o fundo recebe 60% de cunhagem/resgate, não 50%). Cenários
declarados não são medições: passos diários, funding e oferta constantes, sem hedge
nem custo de capital do HP.

## 8. Parâmetros (0.11.1, inalterados desde a 0.11.0)

| Parâmetro | Valor |
|---|---|
| Classes | 2x (C + C, faixa [0,5x, 2,0x]) · 1,5x (C + 2C, piso P0/3, teto 2,0x) |
| Resultados por cofre | Grade de 301 passos + caudas 301/302 = 303 CETs por nível; coorte 5.501 buckets por nível |
| Ciclo de roll / gatilho antecipado | 7 dias / ±30% (roll cooperativo; liquidação antecipada unilateral fiada, limiar 11/11, coorte 15/15, grade v2 12/12 em regtest, transporte em emulação local) |
| Oráculo | Único; ou duas chaves de grupo FROST distintas, 5-de-7 normal / 6-de-7 estresse, janela de prioridade de estresse de 3.600 s |
| TWAP | 1 hora; 15 minutos numa hora de estresse; 5 minutos para recentrar a AMM (modelo) |
| Disjuntor | >20% em 1 hora |
| Taxa de cunhagem / resgate | 0,10% cada (livro-razão) |
| AMM (modelo) | A = 25, CL de 50 pb de meia-largura, 50% CL / 50% stableswap, taxa de 0,05%, divisão 80/20/0 |
| Funding | Dobra com teto: 3% ao ano até 80% de utilização, teto duro de 12% a 100%, cunhagem pausa além disso (seções 21–22/34); acúmulo legado de governança [100, 800] pb, outra quantidade |
| Taxa de roll de protocolo | 1 pb, teto de 0,52%, 50% fundo de seguro / 50% keeper (livro-razão) |
| Meta do seguro | 5% da oferta daquela moeda (livro-razão; L1 só dentro de uma época de coorte segurada fechada, seção 43) |
| Carência do reembolso | piso de 86.400 s no construtor (DECISIONS.md seção 40) |
| Tetos de oferta (em fases, por moeda) | US$ 100 mil equiv. → US$ 1 mi → US$ 10 mi, condicionados ao fundo no código, não imutáveis |

`spec/params.json` indexa as seções 1–20 mais o funding (21–22/34); o DECISIONS.md governa depois disso.

## 9. Fronteiras de evidência, honestas

| Afirmação | Evidência | Não provado |
|---|---|---|
| Cofre liquida na cadeia | Signet USD/EUR, bloco 335268 (antes das caudas); consenso em regtest 49/49 | Mainnet, taxas reais, contraparte real |
| Caudas travam continuamente | Oráculo único em regtest 19/19; limiar nos dois níveis 49/49; caudas de coorte 47/47; conservação nos 303 / 5.501 em biblioteca | Operadores independentes, feed vivo escolhendo buckets, caudas na Signet, gap real |
| Partes de limiar completam CETs | Regtest 21/21, partes reais de DKG | Operadores independentes — um só processo os detinha |
| Não singularização de coorte | 5.501 buckets; faixa/almofada em regtest 26/26; caudas 47/47 de tabelas completas | Oráculo vivo; custo em celular; independência dos operadores |
| Rolls | Rolls no driver e no keeper em regtest (A8/A13); liquidação antecipada limiar 11/11, checkpoint de coorte 15/15, grade v2 12/12, processos de operador separados com queima durável em emulação local | Roll na Signet (datado 2026-12-22); lotes de DKG e proponente de reserva sobre esses processos, operadores independentes, sucessor executado |
| Cofre em BRL | Regtest 23/23, fixes sintéticos de ponto médio da PTAX | Feed vivo da PTAX, conjunto de limiar, peg real |
| Motor/AMM/fundo/forwards | Emulação num só processo, replay de diário, ABM de quem-paga; fundo de coorte segurada fechada em regtest 24/24; grade v2 fiada, pior 23,2/30,0 pb a cada US$ 1 | Liquidez, capital de HP, solvência sob gap real, protocolo de montagem do fundo em pedaços, saída de taxa v2 do roll, o penhasco de 28.614 sats da 301 e o saque do livro-razão por ordem de chegada, qualquer portador para estranhos não segurados (provado impossível) |
| Aritmética | `simulate.py` + auditoria independente, 167 verificações | Que números simulados se mantenham em produção |

Contagens e estado de rodadas completas são datados em `GATES_C7_C8.md`; uma suíte
completa rodada numa cabeça não é prova da seguinte, e este documento não fixa
contagens que se movem.

## 10. Riscos e limites pós-v1.0

Riscos centrais: conspiração ou erro do oráculo (BTC/USD corrompe todas as moedas de
uma vez); silêncio do oráculo numa queda (reembolso, só o próprio colateral); um gap
além do piso antes de um roll (clamp mais um fundo finito que só existe dentro de uma época segurada); capital de HP
nunca aparecer, ou secar num mercado de baixa (a cunhagem pausa, o resgate continua
aberto no modelo); bugs de implementação em código DLC não auditado; picos de taxa
contra financiamento de entrada exata; desvio da grade por versão, v1 50,4/83,0 e v2 23,2/30,0 pb (seção 39); incerteza
regulatória e tributária por jurisdição. Registro completo: [RISKS.md](RISKS.md).

Limites pós-v1.0, nunca portões e nunca "esperando": mainnet e dinheiro real (só com
decisão expressa nova do autor); SATX fungível de Nível 2 / omnibus / autocustódia
passiva / BULL2 negociável; cunhagem/resgate em rollup; imposição absoluta do 6-de-7
na L1 além da janela de 3.600 s; sete operadores independentes, rede real, Noise_XX
vetado, câmbio comercial intradiário; auditorias externas independentes e prova
formal; adoção, liquidez viva, capital real de HP/LP, peg e solvência sob gap real;
um teto global, uma taxa compulsória ou qualquer portador do fundo entre estranhos
bilaterais não segurados (provado impossível no Bitcoin de hoje, seção 43 — um
emissor ou um covenant, não uma fatia); capital de subscritores; escala da Fase 4 e moedas da cauda longa da Fase 5
além de USD/EUR/BRL. Os gatilhos estão em `V1_RULER.md`.

## 11. Roteiro

As Fases 0–5 e seus portões duros estão em [ROADMAP.md](ROADMAP.md); os pesos
reproduzíveis por trás dos 40,8% estão no `README.md`. Numa linha cada: especificação
e simulação; protótipo DLC na Signet; oráculo de limiar e testnet de rollup;
auditorias e mainnet guardada; escala só com evidência (meses limpos, tetos de
US$ 1 mi e depois US$ 10 mi, forwards depois do spot); cauda longa. A v1.0 corta
esse roteiro de propósito: fecha o laboratório bilateral e deixa o mercado, o token
e o dinheiro fora, por decisão, não por omissão.

## 12. Decisões

O registro numerado é o [DECISIONS.md](DECISIONS.md); `spec/params.json` indexa as
seções 1–20 (o alvo de rollup decidido e a reserva da DECISIONS.md seção 1,
atraso do oráculo, parâmetros de pool, taxa de roll, ponto médio da PTAX). Nomes de empresas e de locais de negociação ficam fora
deste documento pela convenção do autor; o registro de decisões nomeia o que decidiu.
O BULL2, se um dia existir, é um token por moeda e classe, condicionado à pool
omnibus de HP — transferir o token não transfere as chaves de contraparte do DLC, um
limite de risco moral registrado.

**Resultado do conselho (2026-12-17, DECISIONS.md seções 21-22).** Funding de HP com
dobra e teto (3% até um teto duro de 12%, a cunhagem pausa além dele), uma classe de
cofre 1,5x, uma taxa de divergência anti-TWAP, forwards com teto, uma fatia de taxa
do oráculo desde a gênese e negociabilidade do BULL2 condicionada à pool omnibus
foram adotados; uma tranche subordinada em BTC, funding sem teto de 30–50%, um termo
de taxa de volatilidade e precificação pelo pior foram rejeitados com números. A
seção 23 então fixou o Nível 1 bilateral, não fungível; as seções 24–36 ligaram teto,
roteamento, pausa, mercado de taxas, quem-paga, transporte, coorte e economia; as
seções 37–38 construíram as caudas. O desenho do SATNOK também está concluído no papel
(seção 3.13), como toda moeda posterior aqui: projetada, não construída, não lançada.
Ainda aberto: só a lista curta em `DECISIONS_PENDING.md`, cada item com seu gatilho,
mais os restos C7/C8 em `GATES_C7_C8.md`. Nada aqui autoriza mainnet.

## Apêndice A — fórmulas

```
C = M / P0                       trava do usuário; HP trava C (2x) ou 2C (1,5x)
T = 2C (2x) ou 3C (1,5x)         total travado
Usuário(P1) = clamp(M / P1, divisão do teto, T)   quantizado pela grade na faixa
HP(P1) = T - Usuário(P1)         conservação, todos os 303 resultados / 5.501 buckets
Cauda 301: P1 < piso  -> usuário T, HP 0
Cauda 302: P1 > teto  -> exatamente a divisão do teto
Gatilho de roll: |P / P0 - 1| >= 0,30, ou 7 dias
Cruzamento SATX -> SATY: P_Y / P_X   (ex.: EUR -> BRL: 486.000 / 83.333,33 = 5,832)
Líquido de troca na AMM (modelo): bruto * (1 - 0,0005)
Líquido cunhagem/resgate (modelo): bruto * (1 - 0,001) * (1 - 0,001)
Teto efetivo: min(nível, max(nível-0, fundo / 2,5%))
```

**Verificação.** O `simulate.py` afirma os números derivados das seções 3.5–3.14; o
`scripts/audit_currency_math.py` os recomputa a partir das entradas pesquisadas com
aritmética Decimal e nenhum código compartilhado: 167 verificações, 0 falhas. A
auditoria existe porque a taxa de cofre do SATSEK uma vez saiu errada — BTC/SEK
4.586,98, dividindo em vez de multiplicar — e foi corrigida para 491.881,50; a
correção da simulação não prova nada sobre um peg real.

## Apêndice B — referências

- Pesquisa Trienal de Bancos Centrais sobre Mercados de Câmbio (2025) — giro de
  câmbio de cerca de US$ 9,6 trilhões/dia, abril de 2025.
- Banco Central do Brasil, Resolução BCB 45/2020 — construção da PTAX: quatro
  consultas diárias a dealers, extremos descartados, publicada cerca das 13:05, hora
  de Brasília. Decreto 12.499/2025 — IOF de 3,5% sobre operações de câmbio para
  pessoas físicas, câmbio de saída em geral.
- Taxas diárias de referência de bancos centrais para GBP, CHF, AUD, CAD, NZD, SEK,
  NOK e MXN, e o fix de referência das 16h de Londres para JPY — tabelas e
  metodologias datadas como pesquisadas em dezembro de 2026, registradas no histórico
  do git e no `simulate.py`; vários publicadores dizem que suas taxas são indicativas,
  não referências de transação, o que qualquer revisão de lançamento deve reexaminar.
- Satoshi Dollar (SATD), o desenho de cofre antecessor que este documento generaliza
  de uma moeda para uma família.
- Especificações de DLC, Taproot, MuSig2 e FROST (BIPs e a especificação DLC) —
  assinaturas adaptadoras, resultados enumerados, Schnorr de limiar.

## Aviso

Um desenho e laboratório, não uma oferta de investimento e não recomendação
financeira, jurídica ou tributária. Nenhum token SATX existe. Nada aqui é auditado de
forma independente, implantado em mainnet, ou promessa de que números simulados se
mantenham em produção. Adoção zero, sem liquidez viva, estabilidade/peg real não
provados. Mainnet ou dinheiro real exigiriam decisão expressa nova do autor e os
portões do roteiro. Nunca envie fundos a qualquer endereço que diga ser SATX.
