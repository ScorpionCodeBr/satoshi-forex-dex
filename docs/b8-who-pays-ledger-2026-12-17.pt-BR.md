# B8 — ABM de estresse com ledger completo de quem paga (2026-12-17)

Só emulação: cenários declarados, sem dinheiro real, sem rede.
Código: `scripts/who_pays_abm.py` (estende `scripts/abm_stress_sim.py`;
`simulate.py` intocado), testes `prototype/tests/test_who_pays_abm.py`
(12). Reproduzir: `python3 scripts/who_pays_abm.py --paths 300`
(semente 20261217). Preço de cenário do BTC: 100.000 unidades — todo
número de L1 escala linearmente com preço e taxa, inversamente com o
nocional do cofre. Passos diários; funding constante por célula e pago
após ruína (teto da renda do HP); oferta constante.

## 1. Taxas de mineração L1, das formas reais de transação

Vsize derivado das formas de `prototype/sfd-vault/src/tx.rs` e travado
por teste na CET assinada medida em Rust (154 vB): funding 2-in/3-out
255 vB (um input P2TR por lado, troco dos dois lados; declarado), CET
154, CET de piso 111, roll com top-up 3-in/1-out 226, roll com saque
2-in/2-out 212. CET + roll = 366–380 vB, em torno do orçamento de
~370 vB do whitepaper. **Quem paga é o HP**: a taxa da CET sai da parte
do HP (o usuário paga só a falta no piso), a do roll está dentro do
top-up do HP ou sai do saque dele; as partes do funding são termos
explícitos de quem chama (50/50 declarado aqui).

Consequência, medida num ano de preço plano com rolls semanais (52
rolls, funding de 3%): mineradores levam 403 bp do nocional num cofre
de 10.000 a 20 sat/vB, contra 240 bp da parte de funding do HP — **o
HP perde 161 bp com preço plano, antes de qualquer risco de BTC**.
Nocional de equilíbrio do HP só para mineração: 16.701 a 20 sat/vB /
3% de funding; 6.263 a 8%; 83.506 a 100 sat/vB / 3%; 250.519 a
300 sat/vB / 3%. Um cofre de 1.000 paga 4.034 bp/ano a mineradores a
20 sat/vB. Rolls semanais em L1 são produto de cofre grande; cofres
pequenos precisam de batching/omnibus, ciclos mais longos ou repasse
da taxa — os números não permitem fingir o contrário.

## 2. Jornada inteira, pagador por linha

Ano plano, cofre de 10.000, 20 sat/vB, funding de 3% (unidades): o
detentor paga funding 300,0 (20% fundo / 80% HP), taxas de roll do
protocolo 52,0 (1 bp semanal, 50% fundo / 50% keeper), mint 10,0 +
redeem 10,0 (60% fundo / 40% LP), sua parte de mineração do funding
2,6 — total 374,5 bp. O HP paga mineradores 400,8 (CET 163,2 + rolls
235,0 + funding 2,6). Ao lado, não somado: o erro de grid da CET tem
média zero, no máximo 25 bp de preço por liquidação em r=1; taxa M8
esperada de quem é honesto: 0,08 bp por mint/redeem a 60% de vol do
BTC, 6,0 bp a 120%. Saída pela AMM cotada na pool real de
`prototype/amm.py` (TVL 1M, padrões de gênese): custo total 5,0 bp a
0,1% do TVL, 6,0 a 1%, 15,0 a 10%, 29,8 a 25%, 85,1 a 40% (slippage
80,1 + taxa ~5).

## 3. Churn, corrigido; tempo até o fundo de 5%

**Definição: churn c é de um lado só** — nocional mintado por ano /
oferta média; com oferta estável resgata-se o mesmo c, logo o volume
que paga taxa é 2c·oferta. O "10x" do ABM base era o total dos dois
lados (c = 5); lê-lo como um lado dobra a renda de mint/redeem.
Segunda correção: o fundo recebe **60%** das taxas de mint/redeem
(50% direto + 20% da outra metade), não os 50% que o ABM base
creditava.

Renda do fundo por 100 de oferta/ano: 1,08 com c=1/swap 10x, 1,96 com
c=5/swap 50x, 2,56 com c=10/swap 50x (estabilidade 0,60, roll 0,26 em
todos). Tempo do zero até 5%, caminhos encadeados com saques, 300
caminhos: base c=1/swap 10x mediana 3,86 anos (92% em 10 anos);
c=5/swap 50x 2,33 anos (99%); bear c=1/swap 10x mediana 4,97 anos e só
62% em 10 anos — um fundo em BTC num bear pode simplesmente nunca
chegar. Crescimento da oferta afastaria a meta; não modelado.

## 4. Haircut além do fundo (por 100 de oferta, fundo de 5% em BTC)

Um fundo de 5% cobre um gap 2x só até **−51,46%** (bisseção, não
citação); 10% compra só −52,62%. A −55% haircut 7,25 (recuperação
92,25%); −60%: 17,50 (82,00%; seria preciso fundo de 48,8%); −70%:
38,00 (61,50%); −80%: 58,50 (41,00%). A classe 1,5x (lock 2xN) aguenta
até −67,38%; −70% haircut 8,00, −80% 38,50. O fundo é franquia e um
pouco mais, não seguro de gap; o gatilho de roll e a classe de
colateral são a proteção real, e qualquer afirmação além disso é
falsa.

## 5. HP sob estresse, todos os custos dentro (cofre de 10.000, 300 caminhos)

O P&L do HP é dominado pela exposição longa alavancada e sem hedge em
BTC, não pelas taxas do mecanismo — dito para o arrasto das taxas ser
lido direito. Base, funding de 3%, 20 sat/vB: média −0,2% do lock,
mediana −3,9%, p5 −214%, P(líquido<0) 51%, mineradores 3,95% do
nocional, top-ups brutos em média 384% do lock. A 100 sat/vB,
mineradores 19,8% do nocional e média −15,9% mesmo no base; funding
de 12% ainda deixa média de −8,7% a 100 sat/vB. Bear 3%/20: média
−82,5%, p5 −366%, top-ups 522% do lock. Bull 3%/20: média +121%.
Liquidações fora da faixa ([0,5x, 2,0x] rompida entre checagens
diárias) ocorreram em 0,33% dos caminhos bear, 0% no resto em
resolução diária — **não existe CET ali on-chain**; o modelo trava na
divisão da fronteira mais saque do fundo e conta isso. É um modelo
econômico do resultado pretendido, não prova de liquidação.

## Conservação

Satoshis inteiros, cada linha pagador → recebedor; asserts em todo
caminho: sats somam zero entre usuário/HP/cofre/fundo/keeper/LP/
mineradores/externo, fluxos em moeda somam zero a preços
contemporâneos, o cofre termina vazio. A compensação do fundo fica
como caixa do usuário e nunca subsidia o top-up do HP (o roll gasta só
os outputs da CET).

## Limites

Cenários declarados de preço/taxa/churn/volume, não medições; classe
2x no ledger (1,5x no ABM base + tabela de haircut); fundo pro-rata no
ledger do cofre só com renda atribuível ao cofre; funding constante,
sem elasticidade de demanda, sem custo de hedge ou de capital do HP,
sem imposto. Nada aqui prova demanda, liquidez, ou que um HP apareça
nesses termos — a seção 1 diz que, em tamanhos pequenos,
racionalmente não apareceria.
