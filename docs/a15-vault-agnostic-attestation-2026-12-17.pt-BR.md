# A15 — o vazamento do id do cofre: decomposição em dígitos medida, faixas de coorte construídas

[English](a15-vault-agnostic-attestation-2026-12-17.md) ·
2026-12-17 · Auditoria C6/M4 · Decisão: `DECISIONS.md` seção 33 ·
Números: `scripts/a15_digit_vs_cohort.py` · Código:
`prototype/oracle/cohort_attestation.py` (15 testes)

Só desenho e protótipo — sem dinheiro real, sem mainnet, sem
oráculo vivo, adoção zero.

## O vazamento

O `dlc.py` amarra o id do cofre em toda mensagem de resultado. O
oráculo, portanto, anuncia um evento por cofre, sabe exatamente
qual cofre está atestando e pode censurar aquele cofre de forma
seletiva enquanto atende todo o resto. A auditoria (C6, médio)
propôs o M4: decomposição em dígitos no estilo dlcspecs, para um
atestado numérico genérico liquidar milhares de cofres sem revelar
identidades.

## O que os números dizem

Computados, não citados (`scripts/a15_digit_vs_cohort.py`; cofre de
301 passos em [0,5x, 2,0x] como decidido, preços de entrada de
exemplo declarados, não dados de mercado):

| Desenho | CETs/nível/cofre | DKGs de nonce, dois níveis |
|---|---|---|
| Evento atual por cofre | 301 | 2 por cofre |
| Dígitos, preço absoluto em dólares (18 dígitos) | 2.932 | 36 por coorte |
| Dígitos, preço absoluto em reais (20 dígitos) | 3.373 | 40 por coorte |
| Dígitos, preço absoluto em centavos de dólar (25) | 4.349 | 50 por coorte |
| Dígitos sobre o índice da faixa (13 dígitos) | 278 | 26 por coorte |
| **Faixas geométricas enumeradas de 50 bp (construído)** | **278** | **2 por coorte** |

Decompor o preço absoluto explode a contagem de CETs porque cada
intervalo de pagamento constante precisa da própria cobertura de
prefixos diádicos (até 12–22 prefixos por passo). A vantagem real
dela — um oráculo servindo curvas de pagamento arbitrárias de
terceiros — é generalidade que o SFD nunca usa: aqui a curva é uma
grade fixa. Decompor o índice da faixa mantém a contagem de CETs,
mas ainda paga 13 cerimônias de nonce e 13 queimas únicas por nível
pela mesma liquidação que a enumeração alcança com uma de cada. Com
100 cofres por coorte, o desenho por cofre precisa de 200 DKGs de
nonce, dígitos sobre o índice 26, enumeração 2.

## O que foi construído

Um anúncio por coorte (moeda, vencimento) em agenda permanente,
**sem id de cofre** — o verificador recusa o campo de saída. O
oráculo atesta um fato público: em qual faixa geométrica global de
50 bp (ancorada em um centavo, fronteiras racionais exatas,
representante no ponto médio) caiu o preço de liquidação. A
mensagem de resultado de 32 bytes nomeia só evento, moeda,
vencimento e faixa, com domínio separado da mensagem por cofre.
Cada cofre da coorte pré-assina os próprios ~278 CETs (faixas cujo
representante está em [0,5x, 2,0x] do preço de entrada; nenhum CET
fora da faixa, exatamente a semântica e o reembolso de hoje) sob os
mesmos pontos adaptadores por faixa. Um segredo revelado liquida a
coorte inteira; recusar atestar censura todo mundo visivelmente ou
ninguém.

Erro entre preço atestado e verdadeiro: cerca de 0,25% em toda
parte, contra 0,5% no piso e 0,125% no teto da grade aritmética. A
disciplina de uma revelação por nonce é a mesma queima durável do
`dlc.py` (trava exclusiva, fsync, reemissão da mesma faixa, faixa
diferente recusada — duas revelações recuperam a chave do oráculo,
com coorte ou sem).

Provado por teste: quatro cofres sem relação (preços de entrada,
valores e totais diferentes) que o oráculo nunca viu liquidam todos
na única revelação, e em nenhuma faixa vizinha; preços exatos de
fronteira; conservação e alcance de cada plano; adulteração, chaves
erradas, registro malformado e um id de cofre de carona, tudo
recusado.

## Ligado desde então: camadas de limiar, agenda, grade Rust

No mesmo dia, a estimativa virou prova. O `threshold_cohort.py`
(7 testes) roda as duas camadas — normal 5-de-7, estresse 6-de-7,
chave da camada e nonce de coorte fresco compartilhados por
limiar, anúncios assinados com FROST, verificação por cota, uma
queima por assinante — sobre a mensagem de faixa da coorte: cinco
(seis) cotas agregam no segredo que liquida cofres que os
operadores nunca viram, abaixo do limiar nada agrega nem queima,
cota ruim aborta de forma identificável, o caminho por cofre
recusa anúncios de coorte pela forma, e nenhuma forma carrega id
de cofre. Agenda decidida, não aberta: uma coorte por moeda por
dia UTC, vencimento às 00:00 UTC, anunciada com pelo menos 8 dias
de antecedência, agenda rolante de 14 dias — diária porque o
ciclo do cofre é semanal (DECISIONS 32), então um cofre financiado
em qualquer dia mantém o ciclo de 7 dias; custo de 2 DKGs de
nonce por moeda por dia, com qualquer número de cofres. A metade
Rust (`sfd-vault/src/cohort.rs`, 3 testes) fixa a tabela de
representantes (faixas 0..=5500, regenerada por
`scripts/a15_cohort_table.py`), o plano de CETs do cofre, a
mensagem da faixa e o ponto adaptador, com vetores entre
linguagens contra os racionais exatos do Python (plano de 278
CETs, mensagem e ponto idênticos byte a byte).

## O que isto não prova — a fiação exata que falta

A A15 continua parcial. Falta, exatamente: (1) pré-assinatura de
coorte de tamanho variável na camada de transações Rust, cujas
formas, codificações e verificadores ainda assumem a grade fixa
de 301 passos por cofre; (2) um gasto em regtest de um CET de
coorte completado a partir de cotas de limiar; (3) o driver
escolhendo a coorte na emissão e fixando o `cohort_set_id`; (4) o
transporte por operador do evento de coorte (aqui um processo
segura as sete cotas, como o `TierEvent`). Privacidade, com
precisão: as camadas não aprendem id de cofre, preço de entrada,
valor nem parte, e não censuram um cofre sem censurar a coorte
visivelmente; valores e tempos de financiamento continuam
públicos na cadeia, uma coorte de um cofre só não esconde nada de
quem observa a cadeia, e a faixa é um fato público de preço. Isso
é não poder ser isolado pelo oráculo, não anonimato. Nenhum CET
de cauda foi inventado: liquidar fora de [0,5x, 2,0x] numa divisão
travada mudaria a economia da liquidação e precisa de decisão
própria.

Gatilho de reabertura da decomposição em dígitos: um oráculo que
precise servir curvas de pagamento além da grade fixa do SFD, ou
uma mudança decidida para liquidação de cauda travada, onde a
compressão de intervalos compensa.

## Adendo 2026-12-17 (mais tarde no mesmo dia): a fiação nomeada foi construída

A seção acima fica como escrita; a lista de restante exato dela não
vale mais. A DECISIONS 36 registra o fechamento em emulação:
pré-assinatura de coorte de comprimento variável em Rust
(`cohort_tx.rs`, `SFDC` v1), gastos em regtest de CETs de coorte a
partir de shares de limiar reais incluindo um balde da almofada
1.5x (26/26 verificações), escolha de coorte pelo driver fixando
`cohort_set_id` com o setup do WP5 consumindo o pin, transporte por
operador incluindo DKG Joint-Feldman sem dealer e shares de
atestação, e a banda de coorte 1.5x [P0/3, 2.0x] com vetores
idênticos Rust/Python. Os limites restantes estão nomeados na
DECISIONS 36: emulação, operador de coorte em memória,
complete/roll de coorte no WP5 recusando pelo nome, driver só 2x,
vault-id padronizado não único. A privacidade não muda: o oráculo
não pode isolar um cofre, não anonimato.
