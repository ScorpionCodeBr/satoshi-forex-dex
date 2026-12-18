# Desvio da grade vs dedutível do fundo — conselho (resto 4 da C8, 2026-12-17)

[English](grid-deductible-council.md)

Offline, emulação rotulada e cenários declarados apenas; sem dinheiro
real, mainnet ou token. Números: `scripts/council_grid_deductible.py`
(P0 90.000, face 10.000, código ligado varrido a cada US$ 1;
candidatas em emulação). Regressão: `tests/test_grid_deductible_council.py`.

## Primeiro, o erro de categoria

O dedutível de 50 pb (`insurance.GAP_DEDUCTIBLE_BPS`,
`gap_obligation_sats`) age **só abaixo do piso**, onde a cauda 301 paga
o cofre inteiro e nenhum CET de grade é escolhido. O desvio da grade
ocorre **só dentro da banda**, onde o CET mais próximo liquida e o
fundo nunca é chamado: é transferência bilateral entre holder e hedge
provider, positiva ou negativa conforme o preço cai entre os passos. A
frase da DECISIONS 19 de que o dedutível "absorve o ruído da grade"
estava errada no mecanismo, não só no tamanho — nenhum dedutível, de
qualquer tamanho, absorve ruído dentro da banda. A frase é superada
pela DECISIONS 39; a regra de primeira perda de 50 pb em si fica.

## Critérios, fixados antes de contar

K1 o mecanismo age onde a perda ocorre. K2 pior desvio do holder
dentro da banda de no máximo 50 pb da face, nas duas classes. K3
nenhuma transferência sistemática sem preço (média com sinal perto de
zero, ou pagador e pb/ano precificados contra o funding). K4 nenhuma
confiança nova nem portador no L1 (o fundo não tem, DECISIONS 35, resto
3 da C8). K5 número de CETs e custo de setup sem alta material,
conservação exata, tabela inteira determinística que uma segunda
linguagem possa fixar. K6 cofres legados mantêm a própria grade,
versionada.

## Medido (ligado, a cada US$ 1)

| classe | pior | média | média abs | só-perda/liquidação | pior na banda de roll [0,7;1,3]P0 |
|---|---|---|---|---|---|
| 2x | **-50,4 pb** (p1 45.221, passo 1) | -0,43 | 11,56 | 5,99 pb | 35,7 pb |
| 1.5x | **+83,0 pb** (p1 30.249, passo 0) | -0,00 | 14,93 | 7,47 pb | 39,7 pb |

O pior exato por intervalo do 2x é 50,0 pb; os 50,4 ligados são o
arredondamento duplo legado em pb deslocando a borda de seleção — um
seletor v2 tem de decidir nos pontos médios exatos da tabela fixada.
O passo relativo de uma grade linear cresce quando o preço cai, então
o pior fica no piso, exatamente onde o holder menos pode pagar.

## Todas as opções contadas, quem paga

- **A dedutível por classe (51/84 pb) e B dedutível = medido + teto —
  rejeitadas, K1.** A -70% (1.5x), um dedutível de 84 pb move 125.926
  sats do haircut do holder para a primeira perda do holder (devido
  37.037.038 = colateral 33.333.333 + dedutível 311.111 + fundo
  555.555 + haircut 2.837.039; a 50 pb, 185.185 e 2.962.965): o holder
  paga mais no crash, o fundo só é poupado se o buraco fosse alcançá-lo,
  e os 83,0 pb dentro da banda não mudam um ponto-base.
- **C linear mais fina — rejeitada, K5.** No máximo 50 pb exige 501
  CETs de grade na 1.5x (+200, +66% de pré-assinatura e anúncio por
  cofre, toda semana) e ainda põe o pior no piso.
- **D só tolerância declarada — adotada como interina, não como
  correção.** Até a v2 estar ligada, a superfície honesta é: tolerância
  de liquidação dentro da banda de 50,4 pb (2x) / 83,0 pb (1.5x),
  bilateral, o fundo não cobre. Sozinha, falha K2.
- **F arredondamento a favor do holder — rejeitado, K3.** +25,8/+28,7
  pb sistemáticos por liquidação ao holder, pagos pelo provider: cerca
  de 1.342/1.492 pb/ano a 52 liquidações semanais contra 240 pb/ano de
  funding do provider (80% de 300 pb). Nenhum provider assina isso;
  precificar no funding multiplicaria a taxa declarada.
- **G fundo reembolsa perdas dentro da banda — rejeitada, K3+K4.** O
  holder fica com os ganhos, então é opção de mão única: só-perda de
  6,40/7,11 pb por liquidação na banda de roll, cerca de 333/370 pb/ano
  semanal, contra 60 pb/ano de funding do fundo (20% de 300) — e o
  fundo não tem portador no L1 para pagar. (Cenários de preço uniforme;
  no par vale a mesma ordem, pois o passo no par é de cerca de 50 pb da
  face.)
- **E grade de razão constante (geométrica), mesmo número — adotada.**
  301 CETs de grade + caudas 301/302, peg e pontas exatos, intervalos
  150/150 (2x) e 184/116 (1.5x) abaixo/acima do peg, preços fixados em
  ppm de P0 (hashes das tabelas travados no teste de regressão; nenhum
  float decide liquidação). Medido em emulação: **pior exato de 23,2 pb
  (2x) e 30,0 pb (1.5x)**, o mesmo na banda de roll, médias com sinal
  +0,02/+0,04 pb, conservação por construção, zero CETs, CPU, bytes ou
  confiança a mais. Preço honesto: o desvio absoluto médio não cai
  (11,55/14,93 pb) — a grade geométrica gasta os passos no pior caso,
  não na média. Precedente neste código: a tabela de coorte já é
  geométrica (razão 201/200, representante +25 pb, pior de cerca de 25
  pb a qualquer preço), então a grade por cofre era a exceção.

## Decisão e o que resta aberto

DECISIONS 39. O dedutível fica em 50 pb, só primeira perda do gap. A
grade v2 geométrica é o desenho adotado, **ainda não ligado**: a fatia
aberta nomeada é termos de grade versionados (versão da grade nos
termos/id do cofre, cofres legados liquidando na v1), a tabela ppm
fixada e o seletor de ponto médio exato no lifecycle em Python, anúncios
do oráculo, CET em Rust, caminhos de limiar e driver WP5, emenda da
especificação, vetores entre linguagens e uma liquidação em regtest
perto do piso 1.5x. O caminho de coorte não precisa de nada. O resto 4
da C8 está **decidido, não fechado**, até essa fatia pousar e ser
reverificada; a tolerância interina D acima é a superfície declarada.
Adoção zero, sem liquidez viva, peg real não provado.

## Fiado (2026-12-17, fatia da grade v2; integração do ciclo 2)

Versionado em todo lugar onde a grade por cofre é nomeada: `grid_version`
nos termos e no id do cofre (byte de etiqueta 0x02 na v2; a v1 não tem
byte, então ids, linhas e o seletor legado de arredondamento duplo ficam
bit a bit, e a v1 continua todo padrão), a tabela ppm fixada uma vez por
linguagem, o seletor por ponto médio exato (um preço exatamente num ponto
médio leva o passo menor, nas duas linguagens), anúncios de oráculo único
e de limiar, sessões de operador de nível, os caminhos de
livro-razão/motor/keeper/roteador/seguro, CET/limiar/roll em Rust e o
driver WP5 (os modos de coorte recusam o token — a tabela de coorte é a
sua própria grade geométrica). Os centavos de fronteira são os centavos da
v1 nas duas versões, então as caudas 301/302 continuam as mesmas bordas;
versões desconhecidas, booleanas ou em texto falham fechado. Vetores entre
linguagens fixam as 303 linhas, três ids de cofre v2 e os bytes do
descritor. Na integração, a cotação v2 do roteador (DECISIONS 42) foi
passada pela versão de grade fixada e travada por um teste de costura.

Medido no código fiado, a cada US$ 1 (P0 90.000, face 10.000): pior da v2
**+23,2 pb a 2x** (135.001 preços) e **+30,0 pb a 1,5x** (150.001), K2
(50 pb, nas duas classes) atendido; médias com sinal +0,02/+0,04 pb,
absoluto médio 11,55/14,93 pb — sem mudança, como o conselho disse. A
tolerância declarada agora é por versão: **v1 50,4/83,0 pb, v2 23,2/30,0
pb, bilateral de um jeito ou de outro**, e o fundo não cobre nenhuma das
duas.

Resto exato, não escondido: **a liquidação antecipada na v2 não está
fiada** — o construtor em Rust recusa termos v2 pelo nome (as bordas de
gatilho são índices de passo da v1, e a exatamente 0,7x P0 o seletor 2x da
v2 nomeia o passo 73, precificado além da linha de gatilho, então a borda é
escolha de conselho, não aritmética); o gatilho de roll em Rust se desloca
falhando fechado por cerca de 10 pb de preço nessa borda; **ainda não há
liquidação v2 em regtest**. O resto 4 do C8 está fiado, não fechado por si
mesmo. Desenho, motor e simulações — não um produto.
