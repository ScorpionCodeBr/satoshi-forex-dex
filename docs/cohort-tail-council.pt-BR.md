# Caudas da coorte: decisão de conselho com números (2026-12-17)

Estado: decidido pelo conselho interno e implementado em
emulação no mesmo dia; o integrador numera em `DECISIONS.md`.
Só Signet/teste. Sem mainnet, sem dinheiro real, sem token.
Esta é a metade de coorte do achado adversarial do C8 de que a
liquidação fora da banda não existia no L1; a metade por cofre
é frente própria, e as duas pagam o mesmo clamp, para uma mesma
queda nunca liquidar de dois jeitos.

## O defeito, em sats

Um cofre de coorte pré-assinava só os buckets cujo representante
está na banda da classe. Nos protótipos em USD (US$ 100 a
BTC/USD 90.000, exemplos declarados): banda 2x buckets
3072..3349, 1.5x 2990..3349. O bucket 3071, um bucket abaixo do
piso 2x, não completava nada, então o refund devolvia a cada um
o seu colateral: o usuário recebia 111.111 de 222.222 sats onde
o bucket 3072 pagava 221.194. No 1.5x o penhasco era 222.222 de
333.333. −60% (bucket 3026) e −70% (2969) eram resultados de
refund, não as linhas com clamp que a economia modelava; acima
do teto, o refund entregava ao usuário todo o upside que o
provedor de hedge tinha comprado. Um print de oráculo perto da
borda valia um suborno de toda a parte da contraparte — 50,0%
do cofre 2x, 66,7% no 1.5x (`scripts/cohort_tail_options.py`,
racionais exatos).

## Critérios, fixados antes de contar

1. Completude: todo preço que um oráculo pode atestar completa
   exatamente um CET por tier; nenhuma borda move mais que um
   passo da grade; o refund deixa de ser resultado de liquidação.
2. Nenhum penhasco novo de confiança ou de vivacidade: nenhuma
   revelação extra cuja ausência mata a liquidação, nenhum
   preço de referência que uma coorte possa recusar numa semana
   volátil, nenhum par de eventos que possa discordar.
3. Privacidade agnóstica de cofre mantida, de preferência
   melhorada: o oráculo não aprende nenhum cofre, e tamanhos não
   devem vazar classe nem entrada.
4. Custo recorrente por roll, medido: CPU de pré-assinatura,
   portão de recebimento, armazenamento, rede, para usuário e
   provedor.
5. Custo dos operadores: DKGs de nonce e queimas únicas por
   coorte.
6. Implementação e testabilidade no código existente.
7. Taxas de rede e quem paga cada linha.

## Custos unitários medidos

`prototype/sfd-vault/examples/cohort_tail_bench.rs`, release,
CPU de processo na máquina de referência compartilhada (o relógio
de parede lá mede vizinhos): pré-assinatura MuSig2 de duas partes
incluindo agregação 3,489–3,500 ms/CET, portão de recebimento
sem segredos 0,324–0,347 ms/CET, nos planos então vigentes de
278/360 CETs. Debug custa 26,6–26,7 ms/CET, o que precifica a
suíte de testes, não uma carteira. Armazenamento é a codificação
SFDC real, 69 bytes por CET mais 202 fixos; rede 98 bytes por
CET por parte (66 de nonces + 32 de parcial), sem cabeçalhos.
Exatamente um CET confirma em qualquer forma: 154 vB com duas
saídas, 111 vB na cauda de piso de saída única (3.080 / 2.220
sats a 20 sat/vB), taxa da parte do provedor, do total do
usuário só onde essa parte é poeira. As formas, portanto, não
diferem em taxas de rede.

## As opções, contadas

Por tier, salvo dito; dois tiers e um refund por cofre.
Assinatura e portão são CPU-segundos por cofre, as duas partes e
a agregação incluídas (mais ou menos metade por parte). DKGs são
cerimônias de nonce por tier por coorte. Saída completa:
`scripts/cohort_tail_options.py`.

| forma (2x / 1.5x) | CETs/tier | assinar s | portão s | guardado B | rede B/parte | DKG | completa? |
|---|---|---|---|---|---|---|---|
| status quo, só banda | 278 / 360 | 1,95 / 2,52 | 0,19 / 0,25 | 38.566 / 49.882 | 54.488 / 70.560 | 1 | não: penhasco do refund |
| banda estendida [P0/10, 10 P0] | 923 | 6,46 | 0,64 | 127.576 | 180.908 | 1 | não: mesmo penhasco em sats, movido |
| **enumeração completa 0..5500** | **5.501** | **38,51** | **3,82** | **759.340** | **1.078.196** | **1** | **sim** |
| janela [ref/8, 4 ref] + 2 caudas | 698 | 4,89 | 0,48 | 96.526 | 136.808 | 1 | sim, se a banda couber |
| segundo evento grosso, pior banda | 421 / 503 | 2,95 / 3,52 | 0,29 / 0,35 | 58.300 / 69.616 | 82.516 / 98.588 | 2 | sim, dois eventos |
| decomposição em dígitos, 13 bits | 294 / 382 | 2,06 / 2,67 | 0,20 / 0,27 | 40.774 / 52.918 | 57.624 / 74.872 | 13 | sim |
| escada de limiares | ordem do grosso | — | — | — | — | 61–77 | dominada |

O que o oráculo atesta em cada uma: na enumeração completa, a
mesma mensagem de bucket de hoje, limitada à tabela fixada (o
bucket 0 é um centavo, o 5500 é 821.152.920.986 centavos, então
o clamp agrega só preços além dessas bordas, no split com
clamp). Na janela: uma mensagem, mas o anúncio ganha um bucket
de referência e dois resultados de cauda agregados. No grosso:
um segundo nonce atestando um bucket grosso (m ≈ 72–91 buckets
finos na pior posição da banda, não a sorte de alinhamento do
protótipo), CETs finos até as fronteiras grossas, CETs grossos
fora. Nos dígitos: 13 nonces atestando os bits do índice do
bucket, CETs da banda mais 16–22 prefixos diádicos de cauda. A
escada de limiares precisa de um nonce por limiar onde o evento
grosso precisa de um: dominada, rejeitada sem linha própria de
custos.

## Decisão: enumeração completa na v1.0

Todo cofre de coorte assina todos os 5.501 buckets por tier: a
banda nos seus representantes exatamente como antes, abaixo do
piso o total inteiro ao usuário, acima do teto o split do teto
(55.556/166.666 sats no protótipo 2x, 55.556/277.777 no 1.5x).
O bucket atestado é limitado à tabela e a camada de mensagem
recusa bucket além dela, então nenhum preço nomeia um bucket que
nenhum cofre assinou.

Por quê, contra os critérios. É a única forma completa sem
superfície nova de confiança, vivacidade ou reconciliação (1,
2): um nonce, uma revelação, formato do anúncio intacto, nenhum
preço de referência. A privacidade melhora (3): todo cofre de
toda classe e entrada agora assina, guarda e envia exatamente a
mesma contagem e os mesmos tamanhos em bytes, onde as contagens
de banda, grosso e dígitos vazam classe e posição da banda. O
custo dos operadores não muda (5): 6 DKGs de nonce por dia em
três moedas e dois tiers, contra 12 no grosso e 78 nos dígitos.
Ela passa pela camada de transações de comprimento variável,
portões e codificação existentes (6), e é por isso que pôde ser
implementada e provada, não só desenhada, nesta rodada.

O preço é o critério 4, e é real: uns 19 CPU-segundos por parte
por roll semanal na máquina de referência, 759.340 bytes
guardados, uns 1,08 MB por parte na rede — mais ou menos 8–19
vezes as alternativas. Um provedor com 10.000 cofres de coorte
assina umas 53 CPU-horas por semana e guarda 7,6 GB; um keeper
com um blob guarda 759 KB. Isso é tolerável, não grátis, e um
celular barato não foi medido aqui: não existe hardware físico
neste projeto, então tempo de celular é limite não medido, não
um número que este documento inventa. Quem paga: cada parte a
própria CPU, armazenamento e rede; a parte do provedor
presumivelmente entra no preço do funding dele (não medido); os
operadores nada de novo; os mineradores o único CET que
confirma, como antes.

Rejeitadas, com a razão que decidiu. A banda estendida falha o
critério 1 de saída: o penhasco em sats é idêntico, só mais
longe. Janela mais caudas é barata e de um nonce só, mas a
coorte que um cofre semanal financia foi anunciada 8–22 dias
antes do vencimento, e a entrada precisa estar em ref/4..2·ref
(2x) ou 3·ref/8..2·ref (1.5x): uma queda além disso desde o
anúncio recusa a coorte exatamente na semana volátil em que ela
é querida, e o bucket de referência é discricionariedade do
oráculo no anúncio. O segundo evento grosso é o melhor sucessor
e está pré-desenhado abaixo, mas dobra as cerimônias de nonce,
precisa de uma segunda revelação cuja ausência mata as caudas,
e um par de eventos com bug ou inconsistente torna um CET da
banda e um da cauda completáveis ao mesmo tempo — mitigável por
prioridade de locktime (banda primeiro, cauda depois, refund
por último), mas uma superfície de corrida que a enumeração
completa simplesmente não tem. A decomposição em dígitos é a
mais barata em CETs e a mais cara em cerimônias: 13 DKGs de
nonce, 13 queimas e 13 revelações por tier, a objeção que
DECISIONS 33 já registrou, agora com a vivacidade multiplicada
por 13.

Gatilho de reabertura, pré-registrado: se um custo medido de
aparelho ou de provedor morder — pré-assinatura real em Android
barato acima de dois minutos, assinatura ou armazenamento do
provedor mostrando precificar os cofres de coorte para fora, ou
os 293 CPU-segundos de um setup completo em debug mostrando
travar a verificação na prática — o sucessor é o segundo evento
grosso com m ≈ 72–91, prioridade de locktime e portão de
consistência, recontado então. O topo da tabela é o outro
gatilho: um teto que alcança além do bucket 5500 já recusa pelo
nome, e estender a tabela é decisão versionada, nunca
extrapolação silenciosa.

## O que foi implementado

- Python `cohort_attestation`: `MAX_BUCKET`,
  `attested_bucket_for_price` (com clamp), `clamped_settle_sats`,
  `vault_cet_plan` da tabela inteira, um verificador que recusa
  plano só de banda pelo nome, `bucket_message` recusando
  buckets fora da tabela, `attest` com clamp. Representantes são
  racionais exatos em cache, valores inalterados.
- Rust `cohort.rs`: `clamped_settle_sats` e o plano da tabela
  inteira, vetores da banda fixados nos seus índices;
  `cohort_tx.rs` inalterado no mecanismo, portões e mensagens
  agora da tabela inteira, com um teste de camada de transação
  completando o bucket 3026 (saída única, total menos taxa) e um
  bucket da cauda de teto só da revelação, e uma revelação
  vizinha ainda recusando.
- Driver, contagens do WP5, plano independente do ensaio de
  regtest e os testes fixados atualizados para a tabela inteira;
  o script do A15 ainda mede a banda para a qual foi escrito,
  rotulado.
- Regressão primeiro: `test_cohort_tails.py` falhou no código
  antigo (bucket 3071 ausente) e passa agora — todo bucket
  liquida e conserva, clamps de piso e teto exatos, nenhum salto
  de um bucket alcança 1% do total, planos só de banda e
  adulterados recusam.

## Limites honestos

Só emulação e prova offline: nenhum CET de cauda foi gasto em
regtest nesta rodada (o ensaio deriva o plano da tabela inteira
de forma independente e ainda gasta linhas da banda e do
colchão; um gasto de cauda é a próxima evidência nomeada, e cada
setup em debug que ele constrói agora custa uns 293
CPU-segundos). A conta da suíte, para ninguém descobrir por
timeout: os testes de coorte em Rust constroem três setups
completos, o teste de coorte do WP5 um pelo binário em debug, e
cada chamada de coorte do regtest um — uns 293 CPU-segundos em
debug cada um contra 38,5 em release, antes dos portões.
Adulteração de forma agora recusa só pelo plano, antes de
qualquer reconstrução da tabela inteira, mas setups honestos
pagam inteiro; rodar as suítes pesadas de coorte em release é a
escolha recomendada ao integrador, e uma suíte em debug que
trave na prática é o gatilho de reabertura acima, não uma
surpresa para absorver em silêncio. A conclusão re-deriva o
tier inteiro, então a CPU
de liquidação cresceu com o plano. Quem chama o caminho
threshold precisa limitar o bucket acordado
(`attested_bucket_for_price`); a camada de mensagem recusa
bucket fora da tabela, então esquecer falha fechado, não em
silêncio. O roll antecipado a ±30% continua cooperativo no
caminho de coorte — o achado adversarial 2, não fechado aqui; o
que fechou é que recusa mais queda agora liquida no clamp no
vencimento em vez do refund. Custódia do fundo, adoção,
liquidez viva e estabilidade real do peg continuam limites
pós-v1.0, intocados por esta decisão. 100% de qualquer coisa
aqui significaria o desenho, o motor e as simulações na régua
fechada, não um produto.
