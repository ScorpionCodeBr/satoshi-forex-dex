# Runbook do operador da Fase 1 do SFD (WP7)

[English](runbook.md) · Leitor novo? Comece pelo
[manual](../MANUAL.pt-BR.md); este arquivo é o procedimento do operador para a
execução registrada na Signet e para a repetição dela.

Regra de diretório de trabalho (um defeito real de uma edição anterior, que
misturava raízes silenciosamente): cada bloco abaixo indica onde ele roda.
Caminhos `scripts/…` são a partir da raiz do repositório; `cli.py`, `wp5.py`
e `preflight.py` são a partir de `prototype/`. Quando um bloco não diz
`cd`, ele continua no diretório do bloco anterior.

Somente Signet. Nenhuma transação na mainnet, nenhum BTC real, nenhum token. Este
runbook é escrito para que um segundo operador possa repetir a execução da Fase 1
do zero: um vault SATUSD e um vault SATEUR, um oráculo,
rolagem manual (PHASE1_PLAN.md). Passos que ainda não podem rodar estão marcados como
**PENDING**, com o bloqueio exato — nada aqui transforma uma meta
em resultado. A aceitação do WP7 ("um leitor que não construiu o
protótipo consegue financiar, liquidar e rolar um vault seguindo apenas este
runbook") **não** é reivindicada até que as rolagens do WP6 tenham rodado na
cadeia (previstas para 2026-12-22; o financiamento/liquidação do WP5 rodou em 2026-12-15, bloco
335268) e um segundo operador as tenha repetido.

## 0. Preflight — o WP5 pode começar?

```bash
cd prototype
python3 preflight.py        # exit 0 = pronto, exit 3 = não pronto
```

Verifica ferramentas (`bitcoind`/`bitcoin-cli`/`cargo`/`rustc`), o
portão de financiamento (ambas as carteiras >= 241,111 sats confirmados via API
pública; mempool nunca conta), a reprodução do ledger e a presença da chave do oráculo
(modo 0600, segredo nunca lido). A corroboração é um quórum de dois de três
entre explorer A, explorer B e explorer C
(2026-12-15): quaisquer dois respondendo validamente e concordando passam; uma resposta
solitária ou qualquer discordância, não. Toda leitura carrega um
User-Agent explícito (`sfd-prototype/0.1 (Signet chain view)`):
explorer C responde HTTP 403 ao agente padrão Python-urllib do urllib
e 200 a um cliente identificado
(2026-12-15). Um endpoint cujas rotas de vinculação (`/tx/*`) falham
no transporte ainda corrobora por concordância -- explorer C
serve address/utxo/tip/block-height, mas suas rotas `/tx/*`
travam (2026-12-15) -- desde que pelo menos um membro do quórum tenha
concluído as leituras de vinculação (`bound_sources`); concordância sem
nenhuma visão vinculada nunca é lida como pronta, e o detalhe de financiamento nomeia
cada entrada de `endpoint_errors`. Em 2026-12-15, ambas as carteiras
detêm exatamente 241,111 sats confirmados cada uma (distribuição do faucet
confirmada no bloco 335210 da Signet) e o preflight completo sai com
0 (`ready_for_wp5: true`, ponta 335238: explorer A vinculado,
explorer C concordando, explorer B esgotou o tempo). Observe que a
execução leva ~200 s enquanto explorer B e as rotas de vinculação do explorer C
esgotam o tempo ao longo das suas tentativas. Todo o resto
está verde.

## 1. Ambiente (WP1)

```bash
cd ..                                   # raiz do repositório
python3 scripts/check_signet_env.py     # ferramentas, nó, APIs públicas
bitcoind -daemon                        # Signet; bloco 0 / 0 peers é
                                        # esperado nesta VM (saída P2P
                                        # bloqueada) — o nó
                                        # é carteira + assinante offline,
                                        # a visão da cadeia é a API pública
bitcoin-cli -signet loadwallet sfd-user
bitcoin-cli -signet loadwallet sfd-hp
```

Carteiras (somente endereços públicos; nunca registre material privado):

| Carteira | Endereço |
|---|---|
| `sfd-user` | `tb1qg2zq3lc0jrzmsyq0wtrw59l775nvpx9kwl4sy2` |
| `sfd-hp` | `tb1q297wdy88t4d3k0a5cmgzlnl0hey7cftxkcrly6` |

Modo de falha encontrado: depois de uma reinicialização da VM, o daemon está fora do ar e as
carteiras estão descarregadas; `bitcoind -daemon` e depois `loadwallet` restauram
ambas (o carregamento da carteira pode levar minutos — o erro RPC -28 "Loading
wallet…" significa espere, não falha).

## 2. Financiamento (WP1, **feito em 2026-12-14**)

Cada carteira precisa de 241,111 sats (231,111 de garantia: 111,111 SATUSD
+ 120,000 SATEUR, mais um orçamento de taxa de 10,000 sats) e agora detém
exatamente isso, um UTXO confirmado por carteira, vindo da transação de
distribuição confirmada no bloco 335210. As opções de faucet e o
histórico de falhas do Turnstile estão em `WP1_ENVIRONMENT.md`. Verifique a
visão corroborada com:

```bash
cd prototype
python3 cli.py chain-status   # exit 0 somente quando ambas as carteiras estão prontas
python3 cli.py chain-utxos    # conjuntos de UTXOs corroborados para o
                              # PSBT de financiamento (exit 0 somente quando ambas as
                              # carteiras estão prontas em UTXOs confirmados e
                              # concordados; nunca copie outpoints à mão
                              # de um explorador)
```

Escala de reserva se o financiamento travar: vaults de US$ 10 / €10 (23,111 sats de
garantia por carteira). A matemática do pagamento é invariante à escala
(`simulate.py`); só os valores mudam.

## 3. Rodada do oráculo (WP3)

Procedimento completo em `oracle/RUNBOOK.md`. Forma curta:

```bash
cd prototype/oracle && python3 attest.py attest   # a partir da raiz do repositório   # escreve runs/attestation-*.json
python3 attest.py verify runs/attestation-<stamp>.json \
    --pubkey 40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738
```

Verifique prontamente: uma rodada mais velha que a janela de frescor de 600 s
falha corretamente. Um arquivo de parada (`runs/halt-*.json`, exit 2) significa que nenhuma
assinatura foi emitida e nada pode ser liquidado naquela rodada.

Anúncio DLC (WP3/WP5, `oracle/dlc.py`): antes do financiamento, o
oráculo publica um anúncio assinado **por vault** — segredo de nonce novo
por vault, guardado com a chave do oráculo fora do repositório
(modo 0600), chaves comprimidas de y par no anúncio. As
partes pré-assinam toda a grade de CETs sob os pontos por resultado daquele anúncio
e detêm o reembolso assinado antes de transmitir o
financiamento. Na liquidação, o oráculo revela `s_m` somente para o passo
atestado, por meio de `dlc.attest` com o arquivo de registro de nonces usados
(fora do repositório): o registro queima o nonce, registrando o
resultado e o segredo de atestação, antes de a revelação sair do
processo, e recusa qualquer atestação diferente sob ele — duas
revelações sob um nonce recuperam a chave do oráculo, que é também por que
SATUSD e SATEUR nunca compartilham um nonce. Destrua cada segredo de nonce
depois da sua única atestação. Se a saída da atestação for perdida
depois da queima, `dlc.recover_attestation(announcement,
registry_path)` relibera a atestação registrada idêntica,
sem nenhum segredo necessário (reverificada contra o anúncio); ela
nunca pode produzir um resultado diferente.

## 4. Emissão, liquidação, rolagem — ledger de ensaio (WP4, funciona hoje)

Primeiro fixe a chave do oráculo no ledger — emissão/liquidação/rolagem atestadas
recusam sem uma fixação e recusam qualquer outro assinante (uma chave por chamada
se fixaria sozinha):

```bash
cd prototype
python3 cli.py --ledger ledger/sfd.jsonl pin-oracle \
    --oracle-pubkey 40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738
python3 cli.py --ledger ledger/sfd.jsonl mint --currency EUR \
    --p0-cents <attested BTC/EUR cents> \
    --attestation oracle/runs/attestation-<stamp>.json \
    --oracle-pubkey 40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738 \
    --user-pubkey <66 hex> --hp-pubkey <66 hex>
python3 cli.py --ledger ledger/sfd.jsonl status
python3 cli.py --ledger ledger/sfd.jsonl settle --vault-id <64 hex> \
    --attestation oracle/runs/attestation-<stamp>.json \
    --oracle-pubkey 40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738
python3 cli.py --ledger ledger/sfd.jsonl roll --vault-id <64 hex> \
    --attestation oracle/runs/attestation-<stamp>.json \
    --oracle-pubkey 40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738
python3 cli.py --ledger ledger/sfd.jsonl cross-check
```

O P0 da emissão deve ser exatamente igual ao preço atestado; um P0 de fixture
afirmado pelo operador precisa de `--operator-p0` e fica rotulado assim para sempre.
A rolagem imprime a recarga do HP antes de qualquer coisa ser registrada (102,857
sats no vault SATEUR do protótipo a −30%). Esta camada não constrói nenhuma
transação, não assina nada, não transmite nada; `--broadcast` é
recusado explicitamente.

### 4.1 Replay executável, sem operador (adicionado pela C6)

O bloco acima é a forma do operador; os placeholders dele não rodam
do zero, uma rodada gravada é recusada como velha sem `--now`, o
`cross-check` recusa se não houver um cofre USD **e** um EUR
fechados, e um roll é recusado se não estiver vencido (vencimento
ou +-30%) — tudo achado executando, na fatia C6. Este replay usa as
rodadas assinadas já na árvore, `--now`/`--created-at` históricos
(replay rotulado, nunca preço vivo) e duas chaves públicas só de
teste (o gerador da curva e o dobro dele; nunca use para nada real).
Medido em 2026-12-17: EUR 240.588 sats/lado, USD 224.165 sats/lado,
ambos liquidados no passo CET 103, desvio do cross-check 0 bps
dentro da tolerância de 50 bps. Um roll desses cofres é
corretamente recusado como não vencido; a aritmética do roll é
provada pelas suítes e pelo ensaio regtest, não por este replay.

```bash
cd prototype
K=40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738
U=0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798
H=02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5
A1=oracle/runs/attestation-2026-12-15T054748Z.json
A2=oracle/runs/attestation-2026-12-15T113553Z.json
python3 cli.py --ledger ledger/replay.jsonl pin-oracle --oracle-pubkey $K
python3 cli.py --ledger ledger/replay.jsonl mint --currency EUR --p0-cents 4156483 --attestation $A1 --oracle-pubkey $K --user-pubkey $U --hp-pubkey $H --now 1797313668 --created-at 1797313668
python3 cli.py --ledger ledger/replay.jsonl mint --currency USD --p0-cents 4460987 --attestation $A1 --oracle-pubkey $K --user-pubkey $U --hp-pubkey $H --now 1797313668 --created-at 1797313668
python3 cli.py --ledger ledger/replay.jsonl status
# settle with the vault_id each mint printed (EUR, then USD):
python3 cli.py --ledger ledger/replay.jsonl settle --vault-id <EUR vault_id> --attestation $A2 --oracle-pubkey $K --now 1797334553
python3 cli.py --ledger ledger/replay.jsonl settle --vault-id <USD vault_id> --attestation $A2 --oracle-pubkey $K --now 1797334553
python3 cli.py --ledger ledger/replay.jsonl cross-check
```

## 5. Aceitação na cadeia (WP5 feito em 2026-12-15; rolagens do WP6 previstas para 2026-12-22)

As moedas chegaram (§2) e a visão corroborada da cadeia está verde
(preflight com exit 0, 2026-12-15 -- veja §0). A aceitação começou em
2026-12-15: tx de financiamento do SATUSD
4963b6b7c41a12720a47a72681c4b1ed304d0f9ef69234b5d69382389b0ffe47
verificada (P0 44,609.87, emissão de US$ 49.56, 111,096 sats/lado),
transmitida em 2026-12-15 07:35 -03 via explorer A
(registrada no estado, already-known false) e confirmada no
bloco 335263 da Signet (`confirm-funding`, três fontes
concordando). Nunca
confie apenas em /tx/<txid>/status para a transmissão: ele
responde confirmed:false também para txids inexistentes. O SATEUR
foi então construído contra o troco do financiamento (129,815 sats por
lado -- uma primeira tentativa afirmando 129,915 passou pela configuração,
pela assinatura e pelo record-funding e foi rejeitada pela rede
na transmissão, de modo que a configuração agora verifica cada especificação de UTXO na cadeia
antes de construir, e `wp5.py discard` recupera uma
configuração nunca transmitida): P0 BTC/EUR 42,139.01, emissão de EUR 50.56,
119,983 sats/lado, txid de financiamento
03b08ea2a308f274cc2399af3899ef0630d522b1b4bfb5a35248f7d685840776
transmitido via explorer A e confirmado no bloco 335267 da Signet
(`confirm-funding --currency EUR`, três fontes
concordando). Ambos os vaults foram então liquidados em uma rodada do oráculo
(2026-12-15T113553Z: TWAP BTC/USD 45,323.66, EUR/USD
1.073320, BTC/EUR derivado 42,227.54, divergência cruzada de
0.66 bps): SATUSD no passo 103 pagando usuário 109,455 / HP 112,537
sats líquidos (CET
c602dfe443987e5420fe57a483e66d32b3f5c81044c307b2483a7db593d4041c),
SATEUR no passo 100 pagando usuário 119,984 / HP 119,782 sats líquidos
(CET
54fe9e8e7acd29f08cc3451fca79ba792cff8b9903751fccc37ce009cdf848b0),
ambos transmitidos via explorer A, vistos na mempool na
leitura corroborada vinculada, e confirmados no bloco 335268 da Signet
(`confirm-cet` em cada um, 2 confirmações, três fontes
concordando; ambos os vaults `cet-confirmed`). A ida e volta do WP5
está fechada na cadeia; o próximo passo é a rolagem manual.

Driver (2026-12-15, `prototype/wp5.py` +
`sfd-vault/src/bin/wp5_setup.rs`): a escala da taxa de projeto
(US$ 100 / EUR 100 a BTC/USD 90,000) não cabe nas carteiras financiadas
a um preço atestado real (~44,775 em 2026-12-15: a
emissão de US$ 100 sozinha precisaria de ~223,000 sats por lado), de modo que o WP5
emite no P0 atestado escalado para os tetos de garantia de 111,111 / 120,000 sats
(~US$ 49.75 / EUR 49.75 àquele preço). Por vault,
em sequência (ambos os vaults compartilham um UTXO de carteira cada um; construa a
segunda configuração contra o troco do primeiro financiamento depois que ele
confirmar):

```bash
cd prototype
cargo build --offline --bin wp5_setup
python3 oracle/attest.py attest        # P0s atestados novos
python3 wp5.py plan --p0-usd-cents <twap> --p0-eur-cents <derived>
python3 cli.py chain-utxos             # UTXOs/scripts corroborados
python3 wp5.py setup --currency USD --p0-cents <twap> \
    --user-utxo <txid:vout:value:script> --hp-utxo <...> \
    --user-change-script <hex> --hp-change-script <hex>
# estado, chaves, anúncio, arquivo de configuração: ~/.config/sfd-wp5-run (0600)
# a configuração primeiro verifica ambas as especificações de UTXO na cadeia (leitura
# corroborada vinculada: tx anterior confirmada, aquele vout pagando exatamente
# o script/valor afirmado, não gasto) -- nunca copie um valor de UTXO
# à mão de um hex de tx/explorador: um valor errado por 100 sats
# assina bem e só falha na transmissão
# uma configuração recusada (p. ex. UTXO abaixo da garantia + parcela da taxa)
# remove os arquivos por vault que ela criou, de modo que corrija a entrada e
# rode a configuração de novo; arquivos órfãos de configuração parcial recusam pelo nome --
# inspecione/remova-os à mão, nunca sobrescreva um nonce cujo
# anúncio já possa ter sido compartilhado
# uma configuração construída que nunca foi transmitida (entrada errada, preço
# velho) é recuperada explicitamente, nunca editando o estado à mão:
python3 wp5.py discard --currency EUR   # recusa depois de transmitida
python3 wp5.py status   # resumo somente de leitura + próximo passo do operador;
# somente campos da lista de permissões -- nunca imprime hex de tx, o PSBT de
# financiamento, scripts nem o segredo de atestação guardado em state.json, de modo que
# é seguro colá-lo em um log; verifique-o antes de adivinhar qual
# comando vem a seguir
bitcoin-cli -signet -rpcwallet=sfd-user walletprocesspsbt <psbt>
bitcoin-cli -signet -rpcwallet=sfd-hp walletprocesspsbt <psbt>
bitcoin-cli -signet combinepsbt '[...]'   # depois finalizepsbt
python3 wp5.py record-funding --currency USD --tx-hex <finalized hex>
# verifica a tx finalizada contra a configuração acordada (entradas/saídas/taxas
# exatas, cada witness) e a marca como verificada/
# aguardando transmissão (não transmitida); depois transmita o
# hex registrado (controlado pelo estado; um 400 de already-known em uma republicação
# depois de um resultado desconhecido registra em vez de falhar; o POST
# nunca confirma -- somente a leitura vinculada abaixo confirma), espere a
# confirmação e registre-a:
python3 wp5.py broadcast --currency USD --what funding
python3 wp5.py confirm-funding --currency USD
# leitura corroborada vinculada da cadeia (quórum, confirmada, conjuntos completos de
# entradas/saídas, cabeçalho/sequências exatos, vout 0 não gasto;
# expectativas derivadas da configuração) -> funding-confirmed;
# uma visão não pronta recusa e deixa o estado inalterado
python3 wp5.py complete --currency USD --p1-cents <settlement twap>
# recusa antes de confirm-funding (atestar queima o nonce do
# oráculo; verificada-mas-nunca-transmitida não basta); registra
# a CET completada no estado, repetição com o mesmo preço
# retorna o registro, preço diferente recusa; imprime o
# hex da CET completada; transmita-a, espere a confirmação e
# registre a liquidação -- uma CET completada-mas-nunca-transmitida (ou um
# gasto de reembolso em vez disso) não está liquidada:
python3 wp5.py broadcast --currency USD --what cet
python3 wp5.py confirm-cet --currency USD
# saída por reembolso (o oráculo nunca atesta / preço fora da grade):
# broadcast --what refund recusa antes do vencimento + 1 dia
# (o locktime do reembolso) e contra um vault não confirmado ou liquidado;
# uma vez publicado, complete recusa (nenhuma queima de nonce contra um
# gasto conflitante), e confirm-refund registra a saída
# terminal pela mesma leitura vinculada (outpoint de financiamento na entrada, garantia
# menos a parcela da taxa para cada script de pagamento na saída, locktime
# vencimento+carência, sequência 0xfffffffe) -> refund-confirmed;
# o que confirmar primeiro entre CET/reembolso é a saída e a
# outra confirmação então recusa
python3 wp5.py roll-plan --currency EUR
# WP6 (2026-12-15): somente de leitura, recarga exata do HP + formato + data de
# vencimento para um vault cet-confirmed (SATEUR: 500 sats para o script de
# pagamento do HP à taxa de rolagem de 300 sats, devida somente no vencimento,
# epoch 1797938074 -- liquidado ao par, dentro da banda de +-30%;
# SATUSD é o formato de saque, excesso do HP de 2,784 sats, de modo que ele
# não tem recarga para financiar). Financie a saída exata da recarga com
# o driver, nunca construindo uma transação à mão (o erro nomeado do operador na
# rolagem manual): tome a especificação do UTXO de troco do HP
# (txid:vout:value:script) da visão corroborada da cadeia --
# para o vault SATEUR vivo, essa é a saída de troco do HP da
# tx de financiamento EUR -- nunca copie um valor de um explorador:
python3 wp5.py topup-setup --currency EUR --change-utxo <txid:vout:value:script>
# somente um vault cet-confirmed no formato de recarga, somente uma vez (um segundo
# topup-setup recusa nomeando o status registrado); o UTXO de
# troco é verificado na cadeia primeiro (confirmado, script/valor
# exatos, não gasto) antes de qualquer escrita no estado, e o
# restante de volta para o script de troco deve superar o limite de poeira de 330 sats
# ou ele recusa com os números. Imprime o
# resumo registrado da recarga, incluindo o PSBT BIP 174 (saída 0:
# os 500 sats exatos para o script de pagamento do HP; saída 1: troco
# de volta; --fee-sats tem padrão 200). O PSBT carrega o
# UTXO de troco como witnessUtxo, que é contra o que o nó de carteira do bloco 0
# assina, como o PSBT de financiamento. Assine-o somente na carteira do HP,
# finalize e registre o hex finalizado:
bitcoin-cli -signet -rpcwallet=sfd-hp walletprocesspsbt <psbt_b64>
bitcoin-cli -signet finalizepsbt <signed psbt>
python3 wp5.py record-topup --currency EUR --tx-hex <finalized hex>
# verifica a tx finalizada exatamente contra o registro
# (versão 2, locktime 0, o único outpoint de troco na sequência
# final, witness não vazia, taxa implícita exatamente a
# taxa registrada, saídas exatamente [500 sats para o script de pagamento do HP,
# troco de volta] em ordem); qualquer divergência recusa pelo
# nome, estado inalterado. A mesma tx de novo retorna o registro,
# uma tx diferente depois do registro recusa. Depois transmita o
# hex registrado e registre a confirmação na leitura vinculada:
python3 wp5.py broadcast --currency EUR --what topup
python3 wp5.py confirm-topup --currency EUR
# leitura corroborada vinculada da cadeia (quórum, confirmada, o único
# outpoint de troco na entrada, saídas exatas na saída, cabeçalho/sequência
# exatos, saída 0 não gasta) -> recarga confirmada, especificação do UTXO
# guardada no estado. Este financiamento pode rodar a qualquer momento depois da
# liquidação; a rolagem em si é devida somente no vencimento, epoch
# 1797938074, quando roll-setup consome a especificação confirmada por
# padrão (passe --topup-utxo somente para sobrescrever explicitamente):
python3 wp5.py roll-setup --currency EUR
# controlado pelo vencimento; recarga e ambas as saídas de pagamento da CET reverificadas como
# confirmadas/não gastas na cadeia primeiro; anúncio novo do oráculo,
# grade de CETs reaberta + reembolso pré-assinados, rolagem assinada registrada
# no estado. A perna SATUSD liquidada no passo 103 é o
# formato de saque (excesso do HP de 2,784 sats, nenhuma recarga para financiar):
python3 wp5.py roll-setup --currency USD
# mesmo portão de vencimento e verificação de pagamento; o roll-withdraw-setup
# em Rust retorna o excesso exato como saída 1
# para o script de pagamento do HP. Depois, qualquer um dos formatos:
python3 wp5.py broadcast --currency EUR --what roll
python3 wp5.py confirm-roll --currency EUR
# leitura corroborada vinculada da cadeia (entradas exatas por formato --
# ambos os pagamentos da CET, mais a recarga -- saídas exatas --
# vault reaberto, mais o saque do HP -- cabeçalho/sequências
# exatos, saída reaberta não gasta) -> roll-confirmed, o
# vault reaberto está vivo
# saída por reembolso, em vez de uma rolagem (o oráculo nunca atestou): somente
# no/depois do locktime do reembolso (vencimento + 1 dia); a transmissão
# recusa antes e contra um vault não confirmado ou liquidado
python3 wp5.py broadcast --currency USD --what refund
python3 wp5.py confirm-refund --currency USD
# leitura corroborada vinculada da cadeia (quórum, confirmada, o único
# outpoint de financiamento na entrada, garantia menos a parcela da taxa para cada script de pagamento
# na saída, locktime vencimento+carência, sequência 0xfffffffe)
# -> refund-confirmed, a saída terminal. (Uma edição anterior deste
# runbook imprimiu o comentário de confirmação da CET sob este
# comando e omitiu a linha de transmissão; corrigido em 2026-12-17.)
```

Essa sequência é o que rodou: ambos os vaults foram financiados a partir das duas
carteiras e liquidados em uma rodada do oráculo (registro acima); os pagamentos na cadeia
são comparados com `simulate.py` (tolerância de 1 satoshi mais as
taxas documentadas), cada txid é verificado por meio da API pública,
e a verificação cruzada do WP6 (EUR/USD implícito dentro de 0.5%) mais as
rolagens manuais vencem no vencimento, 2026-12-22 — uma observação
datada, não um resultado reivindicado aqui. A construção da transação de financiamento
existe desde 2026-12-13 (`funding_psbt` em
`sfd-vault/src/tx.rs`: PSBT BIP 174 a partir de UTXOs de carteira, saída 0
fixada como a saída de financiamento, garantia por lado + parcelas explícitas da taxa,
recusas de UTXO duplicado e de troco-poeira); os passos do operador em torno dela são assiná-la em ambas as carteiras
(`walletprocesspsbt`), combinar, finalizar, verificar a
transação finalizada com `verify_final_funding_tx` (tx acordada
rederivada, cada witness verificada — nunca transmita um retorno do finalizador
que não tenha passado por isso), transmitir via
API pública, verificar cada txid transmitido com
`python3 cli.py chain-tx <txid>` (exit 0 somente quando ambos os
endpoints concordam exatamente e a tx está confirmada; taxa e
confirmações rederivadas, nunca olhadas por cima em um explorador) --
para a transação de financiamento, adicione `--expect-vout 0
--expect-script <vault scriptPubKey hex> --expect-value-sats
<2*C>`, de modo que exit 0 também prove que a saída 0 paga o script acordado do vault
no valor acordado; para cada outra verificação de aceitação
(CET, reembolso, rolagem, financiamento com troco), repita
`--expect-output <vout>:<scriptPubKey hex>:<value sats>` uma vez
por saída, de modo que exit 0 prove o conjunto completo de saídas -- um
segundo pagamento desviado ou uma saída extra não nomeada sai com
código diferente de zero; do mesmo modo, repita `--expect-input
<vin>:<prev txid>:<prev vout>:<scriptPubKey hex>:<value sats>`
uma vez por entrada, de modo que exit 0 também prove que as moedas acordadas foram
gastas (CET/reembolso: o único outpoint de financiamento; financiamento: os
UTXOs de carteira acordados) -- uma entrada errada ou extra queimada na
taxa sai com código diferente de zero; e vincule também o cabeçalho --
`--expect-version 2 --expect-locktime <0 for funding/CET/roll,
maturity locktime for a refund>` mais `--expect-sequence
<sequence>` uma vez por entrada, em ordem de vin (`0xffffffff`
financiamento/CET/rolagem, `0xfffffffe` reembolso) -- de modo que um reembolso antecipado
sob locktime 0 / sequência final, ou um financiamento/CET sinalizando RBF,
saia com código diferente de zero -- e,
antes de qualquer transmissão de CET/reembolso, `chain-tx <funding-txid>
--require-unspent-vout 0`, provando que a saída de financiamento ainda está
não gasta, e a transmissão da CET — uma CET finalizada recebida
da contraparte (ou de outra máquina) deve primeiro passar por
`verify_completed_cet` para o passo atestado (CET acordada
rederivada, witness verificada — nunca transmita um hex de liquidação
que não tenha passado por isso). O construtor de CET é o
mesmo arquivo (137 vB não assinada / 154 vB assinada, sighash BIP-341
verificado de duas maneiras). Registre cada txid no ledger e neste
arquivo.

## 6. Suíte de testes (rode antes de confiar em qualquer mudança)

```bash
python3 simulate.py                                   # exit 0
python3 scripts/audit_currency_math.py                # 167 verificações, 0 falhas (2026-12-17)
(cd prototype && cargo test --offline)                # 165 funções #[test] em Rust contadas no código-fonte (2026-12-18 integração das correções finais; rode as suítes pesadas de coorte em release -- um setup de coorte em debug é cerca de 293 CPU-segundos contra 38,5 em release, DECISIONS 38); NÃO deixa target/debug/wp5_setup (C6)
(cd prototype && cargo build --offline --bin wp5_setup)  # exigido pelo portão abaixo
SFD_REQUIRE_WP5_BIN=1 python3 -m unittest discover -s prototype/tests  # 1280 testes contados a partir da raiz do repositório (2026-12-18, 0.11.3: +7 regressões de streaming/fail-fast do ledger, +4 de progresso do cap-ladder, portão do binário incluído)
python3 -m unittest discover -s prototype/oracle/tests # 539 testes contados a partir da raiz do repositório (2026-12-18, 0.11.2: +1 regressão de fronteira de aninhamento profundo)
python3 -m unittest discover -s tests                  # 113 testes da raiz (simulate/matemática do whitepaper independentes mais as regressões de superfície dos portões) (2026-12-17; os 14 defeitos isolados do simulate.py estão corrigidos e suas regressões passam em força total, fatia B9 fechada); omitido aqui até a passagem de correção de 2026-12-17
```

A ordem importa. Os 24 testes de ida e volta de configuração/conclusão do WP5 precisam do
binário `wp5_setup` em Rust: em uma árvore nova, eles costumavam ser pulados silenciosamente
(24 dos pulos na execução do modo difícil de 2026-12-17 eram exatamente
estes), e um binário deixado de uma construção mais velha era aceito só pela
existência, de modo que a suíte podia passar contra código Rust que não estava mais
na árvore. Agora um binário ausente ou velho (mais velho que os códigos-fonte
Rust) pula com o motivo nomeado, e
`SFD_REQUIRE_WP5_BIN=1` -- como escrito acima -- transforma qualquer um dos dois em uma
falha ruidosa. Esses 24 são lentos (uma grade completa de CETs por configuração) e
precisam de um `TMPDIR` espaçoso; um tmpfs `/tmp` de 512 MB encheu e os fez falhar
com `No space left on device` em 2026-12-17, o que é um
limite de ambiente, não uma aprovação.

As contagens acima não são impressões mantidas à mão:
`python3 scripts/check_docs_sync.py` (a partir da raiz do repositório)
rederiva a contagem de verificações da auditoria rodando-a, as contagens em Python
por descoberta de unittest e a contagem em Rust a partir das funções `#[test]`
no código-fonte, e falha se este arquivo declarar qualquer outra coisa — ele
passou 114/114 quando esta edição foi verificada (2026-12-17, regressões da C6 incluídas),
incluindo as verificações de paridade do manual e de comandos documentados que ela adiciona. Uma contagem de descoberta
não é uma aprovação: somente uma suíte que você realmente rodou, com o seu código de saída, é
evidência, e um pulo nunca é uma aprovação. Rode as suítes em Python a partir
da raiz do repositório, como escrito acima: vários testes do oráculo importam
`prototype.*`, de modo que rodar a descoberta de dentro de `prototype/` não é
a invocação documentada (a linha do cargo é um subshell exatamente por esse
motivo). A primeira construção com cargo precisa dos crates em
`prototype/Cargo.lock` já no cache local do cargo ou de acesso à rede
para buscá-los; `--offline` então prova que nenhuma rede adicional
é usada. A aceitação completa do zero por um leitor seguindo somente o
manual é a fatia C6 de `V1_RULER.md` e não é reivindicada aqui.

## 7. Notas da Fase 2 (decisões registradas em DECISIONS.md)

- O oráculo de limiar deve preservar: formato de atestação, janelas de TWAP de 1 hora
  (TWAP de 15 minutos em uma hora de estresse, DECISIONS.md §3), regra de 0.5%
  para valor atípico/descarte, parada em divergência — sob **duas chaves de grupo
  FROST distintas** (normal 5-de-7, estresse 6-de-7), cada nível com a
  sua própria grade de CETs e um DKG de nonce novo por evento de vault
  (PHASE1_PLAN.md WP7). CETs de estresse são finais no vencimento,
  as normais em vencimento+3,600 s (janela de prioridade L1 de uma hora, não
  imposição absoluta de 6-de-7).
- Primeiro pool AMM SATEUR/SATUSD, projeto híbrido (decisão do autor
  2026-12-07; gênese A = 25, faixa CL de 50 bps escalada pela volatilidade, divisão de taxa
  80/20/0, reservas 50/50 — DECISIONS.md §§8–9). O SATBRL desde então foi liquidado e rolado em regtest
  com um oráculo de teste (`regtest/SATBRL.md`, fatia A11 da régua); isso é
  um ensaio, não um feed vivo nem uma paridade.
- Decidido desde que este runbook foi rascunhado (DECISIONS.md §§1–36 nesta
  edição; o arquivo em si é a autoridade, não esta lista;
  `spec/params.json`): o alvo de rollup decidido (DECISIONS.md seção 1; nomes fora por convenção), BULL2 por moeda e classe,
  negociabilidade controlada pelo pool omnibus (§2 conforme alterado pelo §21), atraso do oráculo (§3), taxa de rolagem do protocolo de 1 bp com
  divisão de 50% seguro / 50% keeper (§5), pausa de swap do disjuntor (§10),
  cadência de recentragem/pagamento do keeper (§§11, 14–15), regras de
  reivindicação/saque do seguro (§§12–13, 16–19), ponto médio da PTAX (§20), economia de auditoria (§§21-22, Fase 2,
  candidatos desativados). Ainda em aberto: ordem de lançamento, implantação/auditoria,
  imposição L1 absoluta do nível de estresse, construção omnibus/Tier-2
  (SOL-09 decidido no §23: Tier 1 bilateral por enquanto; a construção é um
  limite pós-v1.0, não uma decisão pendente).
