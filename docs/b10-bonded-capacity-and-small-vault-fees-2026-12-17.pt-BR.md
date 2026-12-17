# B10: registro de capacidade caucionada do HP e o conselho das taxas de mineração em cofres pequenos

Data: 2026-12-17. Modo hard, fatia B10, uma sub-fatia coerente
fechada: o registro de capacidade caucionada do Hedge Provider que
as seções 21/25 do DECISIONS.md nomearam como pré-requisito 1, mais
a decisão do conselho interno que a seção 30 deixou aberta,
implementada como regra com preço. Só emulação: cenários
declarados, chaves de teste, visão de cadeia falsa e rotulada nos
testes, sem dinheiro real, sem rede, sem mainnet.

Código: `prototype/hp_capacity.py`, `prototype/mining_fee_pass_through.py`,
`scripts/council_small_vault_fees.py`, 20 testes em
`prototype/tests/test_hp_capacity.py`. Todo número do conselho é
medido rodando o ledger quem-paga em satoshis inteiros do B8
(conservação afirmada em todo caminho), preço de cenário do BTC de
100.000 unidades de moeda, funding de 3%, 400 caminhos por célula
estocástica.

## A pergunta do conselho e os números

Seção 30: num ano de preço parado com roll semanal a 20 sat/vB, os
mineradores levam 401 bp do nocional de um cofre de 10.000 do HP,
contra os 240 bp da fatia de funding dele; o HP perde 161 bp antes
de qualquer risco de BTC. Três respostas candidatas foram
precificadas.

**A. Nocional mínimo do cofre — rejeitado como resposta.** O
equilíbrio é 16.701 a 20 sat/vB, 83.506 a 100, 250.519 a 300; um
mínimo em que o HP fica com ao menos metade do funding é o dobro
disso, e o dial de 0,25%/ano de mineração da seção 22 implica
160.332 a 20 sat/vB nas formas medidas. Pior: um mínimo é fixado a
uma taxa de rede e vivido a outra — um cofre exatamente no
equilíbrio a 20 sat/vB faz o HP perder 960 bp/ano quando o mercado
vai a 100, e a cláusula de anterioridade significa que o cofre
conforme fica enquanto o HP sangra ou recusa o roll: encolhimento
pela porta dos fundos. Um mínimo duro também exclui o detentor que
pagaria de boa vontade o custo verdadeiro, para proteger um HP que
continua desprotegido num pico.

**C. Ciclo de roll mais longo — rejeitado para a v1.0, com gatilho
de reabertura nomeado.** Preço parado, cofre de 10.000: rolls de 28
dias cortam os mineradores de 403 para 107 bp a 20 sat/vB e o HP
fica positivo (+136 bp). Mas a 100 sat/vB o HP de 28 dias ainda
perde 282 bp: ciclo mais longo não resolve pico de taxa, só muda o
tamanho em que o pico morde. Estocasticamente (cenário de baixa,
gatilho de ±30% mantido), 28 dias eleva a probabilidade de uma
liquidação fora da faixa num ano de 0,5% para 2,5% — o strike fica
velho dentro da banda do gatilho, então o mesmo salto começa mais
perto do piso — com haircut médio de 2,7 para 8,4 bp e cerca de
481 bp quando acontece. O ABM confere o gatilho todo dia, o que
favorece mais os ciclos longos; um gatilho real precisa de keeper
vivo e HP coassinando, e a duração do ciclo é também o vencimento
do oráculo, a liquidação do funding e a cadência do keeper, então
um ciclo para cofres pequenos fragmenta os quatro. Trocar margem
de segurança por economia de taxa que ainda falha num pico é a
troca errada enquanto existe resposta que não toca parâmetro de
segurança nenhum. Gatilho de reabertura: vivacidade do gatilho e
percentis de taxa medidos numa testnet viva, com a cauda
precificada no intervalo de checagem medido, não diário.

**B. Repasse da taxa de mineração com teto — adotado.** O detentor
reembolsa as taxas de mineração de CET e roll do HP a cada roll,
com teto na taxa que está no compromisso de capacidade assinado do
HP e combinada na abertura. Preço parado, cofre de 10.000, 20
sat/vB: HP de −161 para +237 bp/ano, detentor de 375 para 773
bp/ano no total. A 100.000 a sobretaxa é 40 bp; a 1.000 é 3.983
bp, que é o preço honesto de um cofre bilateral em L1 com roll
semanal nesse tamanho, cotado antes da cunhagem em vez de
subsidiado por um HP que não apareceria. O teto é o mecanismo: o
HP coassina o roll e influencia a taxa paga, então acima do teto
cada satoshi é dele — pagar minerador a mais custa a quem escolheu
a taxa. A taxa da transação de funding continua termo explícito de
abertura, nunca repassada. Detentor que não paga a sobretaxa
liquida e a oferta encolhe (seção 25); nenhuma forma de transação
L1 muda, porque a sobretaxa é uma linha de liquidação no roll.

Limites da resposta adotada, declarados: o custo total do sistema
não muda — o repasse move um custo fixo para quem escolheu o
tamanho do cofre, não torna cofre pequeno barato, e tamanhos de
varejo continuam pertencendo a desenhos de lote/rollup travados
pela seção 23. A proteção é só tão boa quanto o teto que o HP
oferece e o detentor aceita; teto baixo deixa o risco de pico com
o HP, teto alto cota ao detentor um pior caso alto. Rolls
antecipados podem somar liquidações além da contagem programada: o
teto limita a taxa, nunca a contagem. Nenhuma elasticidade de
demanda é modelada, então nada aqui prova que um detentor pagará
773 bp, só que um HP pode racionalmente oferecer o cofre se um
pagar.

Isso emenda a seção 22(4): o nocional mínimo de abertura vira
divulgação de custo cotada (sobretaxa projetada em bp do nocional,
antes da cunhagem) em vez de trava dura, sobre os números novos do
B8/B10. Os pisos técnicos de dust nos termos L1 não mudam.

## O registro de capacidade caucionada

Um compromisso é assinado em BIP340 sobre moeda, classe,
capacidade, outpoint da caução, validade, sequência e teto de taxa
de mineração, com conjunto exato de campos. O UTXO da caução é
conferido por uma visão de cadeia injetada no registro e de novo a
cada reserva: não gasto, do dono da chave que assinou, confirmado,
valendo ao menos a trava que a capacidade implica (100% do
nocional para 2x, 200% para 1,5x). Sem visão de cadeia, sem
registro. Um outpoint lastreia no máximo um compromisso vivo;
sequências são estritamente crescentes; revogação é assinada e
preserva os cofres existentes. Utilização é reservado sobre
capacidade caucionada viva por moeda e classe; sem capacidade viva
é cunhagem pausada, não 0%. A taxa de funding de uma reserva é a
taxa pós-reserva na curva com teto decidida — a demanda marginal
paga a utilização que cria — e além da capacidade a cunhagem
pausa, nunca uma taxa além de 12%.

O que ele não prova: um UTXO de caução no Bitcoin de hoje é prova
de fundos no momento da checagem, não trava com slash. O HP pode
mover as moedas no bloco seguinte a qualquer checagem; reconferir
na reserva estreita a janela, não a fecha. A saída 2-de-2 do cofre
financiado continua sendo o único colateral que garante um
detentor, e um HP que cauciona para deprimir a taxa e vai embora
paga em capital mostrado, não em slash. A caução cobre a trava,
não os top-ups futuros. O argumento de preço tem de vir da rodada
autenticada do oráculo no motor ligado; o registro anota o preço
usado em cada checagem. Contabilizar uma oferta 1,5x não liga o
cofre 1,5x.

## O que resta no B10, exatamente

1. Ligação do acúmulo no journal: a taxa com kink e a sobretaxa
   dentro do journal do engine/insurance, com o replay recalculando
   a utilização a partir do estado do registro sem alargar a
   checagem de falsificação da taxa de governança de 800 bp (seção
   25). O registro e a regra agora existem; o motor ainda não os
   importa.
2. Campo de spot assinado na rodada v2 do oráculo, depois a taxa de
   divergência M8 (frente do oráculo, conjuntos exatos de campos).
3. A classe 1,5x na grade CET do ciclo de vida, no journal do
   engine e nos termos L1.
4. Regressões da ligação acima, quando ligada.

O B10 continua parcial. Esta rodada fechou o primeiro
pré-requisito dele e o item aberto de conselho, não a fatia.
