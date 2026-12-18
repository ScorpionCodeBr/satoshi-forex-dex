# Cauda 301 roteada: a perna de mint é uma armadilha, a saída está construída (2026-12-17)

[English](route301-exit-only-council-2026-12-17.md) — cópia de
leitura; em qualquer conflito, o inglês governa.

Conselho, critérios fixados antes de contar. Só emulação: desenho,
motor e simulações, NÃO um produto; sem dinheiro real, sem mainnet.
A seção 42 recusou a 301 no router de swap pelo nome e deixou
"rotear uma liquidação de gap mais o seu saque para um mint novo"
como mecanismo novo, não construído. Este registro examina esse
mecanismo, prova que a forma anunciada não deve existir e constrói
a forma segura em `prototype/route301.py` (11 testes,
`prototype/tests/test_route301.py`). O integrador numera a seção do
DECISIONS.md; GATES, RULER e DECISIONS não são tocados aqui, e
nenhum percentual se move só com este registro.

Critérios: (1) a obrigação de seguro, o dedutível e o haircut
nunca são contornados nem rederivados de outro jeito; (2) nenhuma
pausa decidida é enfraquecida, corrida ou evadida; (3) nenhum
dinheiro é inventado — escrow não é proceeds, nenhum top-up externo
é implícito; (4) a rota adiciona exatamente 0 sats à sequência
manual, fronteira medida; (5) atômica, versionada, replay falha
fechado; (6) a saída de um holder nunca é bloqueada pela
contabilidade da própria rota.

## Por que gap+saque+mint novo não deve existir

Fixture em todo o texto: 2x, US$ 10,000 com BTC a 90,000 (P0
9,000,000 cents), vault inteiro 22,222,222 sats, floor 4,500,000.

**Não se financia.** Abaixo do floor o vault vale menos que o face,
então o colateral do usuário de um mint novo do mesmo face mais a
taxa de mint excede estritamente os proceeds — nas duas classes, de
um cent abaixo do floor até -80%, travado por teste. A -60%
(3,600,000): colateral 27,777,777 + taxa 27,777 contra proceeds de
22,222,222, déficit de 5,583,332 sats. O único top-up à vista é o
saque, e o saque não é dinheiro gastável do holder: a seção 19 paga
o ledger de escrow de liquidação dos holders, nunca quem chama, e
não existe pagamento de escrow por holder. Logo, a rota anunciada
ou inventa gastabilidade do escrow, ou encolhe o face em silêncio
(a -60% os proceeds financiam menos de US$ 8,000), ou exige top-up
externo — nada disso é a rota prometida.

**As pausas decididas proíbem exatamente a perna de mint.** Qualquer
saque pausa o mint da moeda até um post-mortem
(`cap_ladder.check_mint`, SOL-12.3); um breaker pausa o mint em
qualquer tier. Uma rota atômica, portanto, ou recusa sempre que
importa, ou contorna a pausa. O conselho também achou a costura que
uma rota ingênua exploraria: o `draw()` do keeper composto não
registra a pausa da escada — a evidência é uma chamada manual
separada — então gap+saque+mint num fôlego só mintaria dentro do vão
entre o saque e a sua evidência, legal pelo código e contra a
decisão. Essa costura agora está fechada em toda saída roteada, e
nomeada para o caminho manual abaixo.

**Re-alavancagem em série de um fundo fino e por ordem de chegada.**
Na meta de 5% o fundo guarda 555,555 sats por vault do fixture; o
shortfall a -60% é 5,416,668 sats (owed 27,777,778, dedutível
138,888), 9.75x essa fatia. O saque do ledger é por ordem de
chegada, min(fundo, shortfall), de uso único e final — não o haircut
pro-rata do fundo de coorte pré-assinado (seção 43): dez obrigações
idênticas contra um fundo na meta pagam 5,416,668, depois 138,882,
depois 0, onde o pro-rata pagaria 555,555 a cada uma. Re-mintar sem
fricção a preços de crash compõe o problema: um re-mint de US$ 7,900
a -60% paga 10,972 sats de prêmio novo ao fundo e, num segundo -60%,
apresenta uma obrigação de 10,697,919 sats ao mesmo fundo. A pausa é
a defesa decidida; uma rota deve impô-la, não corroê-la.

**A fronteira já paga um penhasco.** Sete dias depois, resgatar no
floor rende líquidos 22,193,608 sats (taxa de 10 bp de 22,222,
payable de estabilidade de 6,392 liquidado dos proceeds); um cent
abaixo, a saída de gap paga os 22,222,222 inteiros, taxa dispensada,
payable registrado sem pagamento — um penhasco medido de 28,614 sats
por empurrar um print um cent além do floor, crescendo com o
payable. Isso é política pré-existente do engine (seções 19/37),
declarada aqui, não corrigida aqui; anexar uma posição segurada nova
ao lado sacado dele pagaria as pessoas para coletá-lo. Ao contrário
da cauda 302, cuja fronteira é plana em 0 sats (seção 42), a da 301
não é, e nenhum documento pode afirmar o contrário.

Formas contadas. **(A) Gap+saque+mint atômico.** Rejeitada acima,
quatro vezes. **(B) Rota nenhuma.** Rejeitada: mantém aberta a
costura saque/pausa, deixa o holder montar três chamadas num crash,
e o saque por ordem de chegada passa a premiar quem automatiza em
privado. **(C) Rota só de saída, mint admitido só onde não existem
obrigação nem pausa, escolhida.**

## O que está construído

`Route301` sobre um keeper composto que precisa carregar uma escada
de caps (sem ela a pausa é inaplicável e a rota se recusa a existir).
Cotação primeiro, só a partir das rondas assinadas apresentadas:
proceeds do vault inteiro, owed, dedutível, shortfall, o fundo
agora, coberto-para-escrow e haircut descoberto nomeados em separado
— escrow nunca dentro dos proceeds. A execução é atômica por ensaio
num clone (a disciplina do router): `gap_settle` pelo keeper
composto (a obrigação derivada lá, nunca afirmada aqui), depois, se
e só se o shortfall for positivo, o saque de uso único por
referência e a pausa da escada na mesma sequência registrada. A pausa
é registrada em max(agora, último evento da escada para a moeda),
então um evento manual da escada com data futura nunca bloqueia uma
saída.

Um mint novo é admitido num caso exato: shortfall zero (a banda do
dedutível — no fixture, preços de 4,477,501 a 4,499,999, cerca de 50
bp abaixo do floor), sem breaker, escada ainda não pausada, mesma
moeda (uma perna em outra moeda evadiria uma pausa por moeda e é
trabalho do router de swap), vault pré-aberto sem mint, rondas
distintas, financiável só pelos proceeds, cap de oferta ainda julgado
pelo mint composto sobre a oferta pós-queima. Provado: US$ 9,000 a
floor-1, colateral 20,000,004, taxa 20,000, leftover 2,202,218.
Qualquer outro mint — após qualquer shortfall positivo, por menor ou
mais financiável que seja, sob breaker, já pausado, em outra moeda,
do mesmo face, financiado pelo escrow — recusa a rota inteira antes
do booking, pelo nome, ronda não queimada; quem chama reapresenta só
a saída, e a mesma ronda então sai. Uma saída sob breaker em si
funciona com ronda de tier stress e ainda registra a sua pausa. A
rota adiciona exatamente 0 sats à sequência manual, travado por
teste.

O replay é versionado (`route_version` 1, do código, nunca entrada de
quem chama) e falha fechado: o keeper composto carrega pelo seu
próprio loader estrito, e cada entrada da rota precisa se amarrar a
uma sequência contígua e não reivindicada de pernas compostas no
único padrão legal — gap, mais saque e pausa se e só se sacado, mais
mint só se não sacado — com a obrigação recomputada da entrada do
seguro, escrow e haircut somando o shortfall, aritmética do mint
fechando só sobre os proceeds. Testes hostis: coberto inflado em um
sat, escrow contrabandeado para os proceeds, pausa retirada da
reivindicação, mint reivindicado numa saída sacada, versão 2,
shortfall zerado, as mesmas pernas reivindicadas duas vezes — todos
recusados mesmo com a cadeia recomputada.

## Resto honesto

O saque do ledger continua por ordem de chegada e final; rotear
equaliza o gatilho, mas não cria direito pro-rata fora de uma coorte,
e a corrida acima é um resto real, não resolvido aqui. O `draw()`
manual composto ainda não registra a própria pausa da escada — só a
saída roteada fecha essa costura; ligá-la ao próprio `draw()` muda as
formas do journal composto e pertence a uma decisão de integração. O
escrow ainda não é pagável por holder. O penhasco de fronteira de
28,614 sats está medido, não removido; removê-lo significa revisitar
a dispensa da taxa ou o payable não pago, decisão do autor e do
conselho, não desta fatia. A capacidade bonded de HP não está composta
aqui, então o mint de shortfall zero prova cap, pausa e
financiabilidade, não que um HP real case um mint em crash. Recusas de
booking no clone de ensaio não registram evidência de recusa, uma
diferença declarada em relação ao router de swap. Sem transação L1,
sem transporte, um keeper, um processo.
