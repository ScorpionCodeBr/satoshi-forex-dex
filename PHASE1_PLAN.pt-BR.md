# Plano de Implementação da Fase 1 — Protótipo DLC na Signet (SFD)

## 0. Propósito

Construir os primeiros cofres SFD que de fato funcionam: um cofre
SATUSD e um cofre SATEUR na Signet do Bitcoin, atestados por um único
oráculo, com rolagem manual. A Fase 0 provou a aritmética no papel e
na simulação (`simulate.py`, 149 verificações, saída 0). A Fase 1
prova a mesma aritmética na testnet do Bitcoin, com transações DLC
reais, uma assinatura real do oráculo e uma rolagem manual real —
ainda sem nenhum valor real em lugar nenhum.

Este plano é um documento de trabalho. Ele não afirma que o protótipo
já rodou. Cada número nele é citado do `WHITEPAPER.md` /
`simulate.py` (ambos verificados) ou marcado como meta a ser medida.

## 1. O que a Fase 1 prova

1. **A matemática de pagamento (§3.3) se reproduz na Signet.** Cada
   linha do exemplo trabalhado do SATEUR — e as mesmas linhas para o
   SATUSD — liquida na cadeia com os pagamentos que o `simulate.py`
   prevê, dentro de 1 satoshi.
2. **A taxa cruzada é aritmética, não um mercado (§3.4).** A taxa
   SATEUR/SATUSD implícita nos dois cofres é igual ao EUR/USD do
   oráculo dentro do limite de 0,5% de outlier da §5. Nenhum pool é
   necessário para tornar o cruzamento verdadeiro.
3. **A rolagem manual funciona, incluindo o aporte do HP.** No
   gatilho de rolagem antecipada de −30% (ou aos 7 dias, o que vier
   primeiro) o cofre antigo fecha, um novo cofre abre no preço novo,
   e o HP financia a diferença do próprio bolso: 0,00102857 BTC no
   cofre protótipo do SATEUR.
4. **Um único oráculo pode atestar as duas pernas.** Um oráculo
   publica BTC/USD e EUR/USD; o DLC liquida sobre o atestado. Esta é
   a simplificação do protótipo para o oráculo 5-de-7 FROST da Fase 2
   — não é o desenho de produção, e o plano diz isso onde importa.
5. **O caminho de financiamento é real.** O protótipo é financiado
   por uma faucet pública da Signet, o que limita o seu tamanho e
   força a decisão de escala no WP2.

## 2. Escopo

**No escopo:**

- 1 cofre SATUSD + 1 cofre SATEUR, DLC de oráculo único, rolagem
  manual.
- Escala do protótipo: cunhar US$ 100 em SATUSD e €100 em SATEUR
  nas taxas de projeto (BTC/USD 90.000, EUR/USD 1,08, BTC/EUR
  83.333,33). Todos os números do protótipo estão verificados no
  `simulate.py` (seção do protótipo, PHASE1_PLAN.md WP2).
- Oráculo: uma chave de operador, publicando BTC/USD e EUR/USD com
  TWAP de 1 hora para liquidação/rolagem.
- Driver em CLI + livro-razão local em JSON registrando cada estado
  dos cofres.
- Runbook cobrindo todo o ciclo de vida, para que um segundo operador
  possa repetir a execução.

**Fora do escopo (fases posteriores ou decisões do dono do projeto — nada
decidido aqui):**

- Pool AMM (Fase 2, primeiro pool SATEUR/SATUSD, desenho híbrido já
  decidido pelo dono do projeto em 2026-12-07).
- Oráculo de limiar / FROST 5-de-7 (Fase 2).
- Rolagem automática (Fase 2).
- SATBRL ou qualquer outra moeda (Fase 2 para o SATBRL; a largura
  está congelada pelo plano de gargalos de 2026-12-09 — nenhum desenho
  de moeda nova neste loop).
- Escolha de rollup, BULL2 (negociável vs contabilidade interna),
  ordem de lançamento das moedas — decisões do dono do projeto, não tocadas
  por este plano.
- Forwards (§4.4, Fase 4), auditorias, mainnet (Fase 3).

## 3. Pré-requisitos e ferramentas

O ambiente Signet é compartilhado com os protótipos do SATD e do
Satoshi Mirror. Estado no momento da escrita (2026-12-10, registrado
em `prototype/WP1_ENVIRONMENT.md`):

| Item | Estado |
|---|---|
| `python3` 3.12.3, `bitcoind`/`bitcoin-cli` v32.1.0, `cargo`/`rustc` 1.100.1 | Presentes (checagem: `python3 scripts/check_signet_env.py` — verde, inclusive com `PATH` limpo) |
| Nó local (`bitcoind -daemon`, Signet) | Rodando, preso no bloco 0 — a saída P2P (porta 38333) está bloqueada nesta VM. O nó funciona como carteira e assinador offline; a visão da cadeia vem de uma API pública. |
| APIs públicas | As APIs Signet da `blockstream.info` e da `mempool.space` respondem (altura 334559 na checagem); a mempool.space expirou duas vezes na mesma manhã — tratá-la como instável, manter os dois endpoints. |
| Carteiras `sfd-user`, `sfd-hp` | Criadas, carregadas, sem fundos (0,00000000 BTC). Endereços em `prototype/WP1_ENVIRONMENT.md`. |
| Moedas da faucet | **Ainda não recebidas — o bloqueador imediato.** Precisa de navegador (captcha Turnstile). Ver WP1. |
| Biblioteca DLC | Avaliada em 2026-12-10 (compartilhada com a execução do SATD — mesma toolchain, mesmo desenho Taproot da especificação): o `rust-dlc` 0.8 não compila de ponta a ponta aqui (o `dlc-manager` falha no rustc 1.100.1 via `lightning` 0.0.125) e sua maquinaria de CETs é ECDSA, não a Schnorr da especificação. Nenhuma escolha de biblioteca feita; o protótipo de assinatura adaptadora Schnorr está pronto em 2026-12-10 (`sfd-vault/src/adaptor.rs`, 7 testes — ver WP2). Ver `~/workspace/satoshi-dollar/prototype/RUST_DLC_EVALUATION.md`. |

Registro da instalação e evidências do bloqueio de saída P2P:
`~/workspace/satoshi-dollar/prototype/SIGNET_ENV_SETUP.md`.

## 4. Layout do repositório

```
satoshi-forex/
  WHITEPAPER.md / WHITEPAPER.pt-BR.md   # especificação (Fase 0, pronta)
  ROADMAP.md                             # Fases 0–5 (Fase 1 = este plano)
  PHASE1_PLAN.md / PHASE1_PLAN.pt-BR.md  # este plano
  simulate.py                            # todos os números, incl. seção do protótipo
  scripts/
    audit_currency_math.py               # checagem cruzada independente em Decimal (§§3.5–3.14)
    check_signet_env.py                  # checagem de ambiente do WP1 (+ --self-test)
  prototype/
    WP1_ENVIRONMENT.md                   # registro de estado do WP1
    Cargo.toml                           # workspace Rust (WP2)
    sfd-vault/                           # WP2: termos dos cofres, grade de CETs, chaves MuSig2, assinaturas adaptadoras (construído, 22 testes)
      src/terms.rs cet.rs keys.rs adaptor.rs lib.rs
    README.md                            # estado do protótipo + números
    oracle/                              # WP3: serviço de atestação (a construir)
    cli.py                               # WP4: driver do ciclo de vida (a construir)
    ledger/                              # WP4: livro-razão local em JSON (a construir)
    runbook.md                           # WP7: runbook do operador (a construir)
```

## 5. Pacotes de trabalho

### WP1 — Ambiente Signet

**Estado: ferramentas verdes, nó no ar, carteiras criadas, faucet
pendente.**

1. Rodar o `bitcoind` em modo Signet (feito — rodando, bloco 0, 0
   pares) ou conectar a um RPC público da Signet (fallback em uso
   para a visão da cadeia).
2. Gerar chaves de testnet novas para o usuário e para o provedor de
   hedge, localmente (feito — carteiras `sfd-user` / `sfd-hp`,
   endereços em `prototype/WP1_ENVIRONMENT.md`). Chaves de testnet
   novas, nunca reutilizadas em mainnet, nunca com valor real.
   Registrar só chaves públicas e endereços — nunca chave privada,
   seed phrase ou arquivo de carteira.
3. Financiar as duas carteiras pela faucet da Signet (ABERTO — precisa
   de navegador). A `signetfaucet.com` dá 1.000–10.000 sats por pedido
   (formulário web + captcha Turnstile, sem API utilizável por linha
   de comando); alternativas `alt.signetfaucet.com`,
   `signetfaucet.bublina.eu.org` e a faucet do Discord da Babylon
   (0,00102 sBTC por endereço). Necessidade de financiamento por
   carteira: **0,00241111 BTC** (0,00231111 BTC de colateral + 0,0001
   BTC de orçamento de taxas) — cerca de 25 pedidos por carteira a
   10.000 sats, ou 3 pedidos da Babylon por carteira (verificado no
   `simulate.py`). Acumular ao longo de vários dias se o limite por
   pedido apertar.
4. Enviar uma transação de teste entre as duas carteiras e confirmá-la
   (ABERTO — precisa de moedas primeiro; transmitir pela API pública
   se o nó local continuar sem sincronizar).

**Escala de fallback:** se o financiamento travar, reduzir o
protótipo para US$ 10 / €10 (0,00023111 BTC de colateral por carteira
— 4 pedidos a 10.000 sats). A matemática de pagamento é invariante à
escala (verificado no `simulate.py`); só os valores mudam.

**Aceite:** as duas carteiras têm moedas da faucet; um pagamento
simples confirma na Signet; o operador consegue inspecionar qualquer
transação pela API pública.

### WP2 — Termos dos cofres e geração de CETs

**Estado: crate de cofres pronta em 2026-12-10 (`prototype/sfd-vault`,
22 testes Rust, clippy + fmt limpos).** `VaultTerms` em satoshis
inteiros (id do cofre com a moeda marcada, para um cofre SATUSD e um
SATEUR nunca colidirem) e a grade de CETs de 301 para os dois cofres
do protótipo reproduzem cada linha de liquidação da seção 3.3 dentro
de 1 satoshi do `simulate.py` (SATUSD: 123.457 / 98.765 a −10%,
101.010 / 121.212 a +10%, 222.222 / 0 no piso de −50%, 55.556 /
166.666 no teto de +100%; SATEUR: 133.333 / 106.667, 109.091 /
130.909, 240.000 / 0, 60.000 / 180.000). A agregação de chaves MuSig2
é independente da ordem e rejeita conjuntos vazios (os mesmos dois
achados do protótipo do Satoshi Mirror). O aporte da rolagem manual é
calculado na crate: 102.858 sats no cofre SATEUR a −30% (0,00102858
BTC, dentro de 1 sat do valor 0,00102857 BTC do `simulate.py`) e
95.238 sats no cofre SATUSD. O erro de grade da CET mais próxima
reproduz o pior caso da §5.5 do whitepaper (0,50% no piso) pelo lado
Rust para os dois cofres. Uma nota de arredondamento em centavos: o
P0 inteiro do SATEUR é 8.333.333 centavos de euro (centavo mais
próximo de 83.333,333...), então o cruzamento implícito pelos dois
P0s inteiros é 1,08000004, não exatamente 1,08 — um artefato de 4e-8,
muito dentro da tolerância de 0,5% do cruzamento do WP6.

A avaliação da biblioteca está pronta e é compartilhada com a
execução do SATD (mesma toolchain, mesmo desenho Taproot da
especificação — ver
`~/workspace/satoshi-dollar/prototype/RUST_DLC_EVALUATION.md`): o
`rust-dlc` 0.8 não compila de ponta a ponta aqui e sua maquinaria de
CETs é ECDSA, não Schnorr, então não é um vai. Nenhuma escolha de
biblioteca é feita. O protótipo de assinatura adaptadora Schnorr
está pronto em 2026-12-10 (`sfd-vault/src/adaptor.rs`, 7 testes, o
mesmo desenho de código do `satd-vault/src/adaptor.rs` da execução do
SATD): as duas partes assinam de forma adaptadora a CET de +10% de
cada cofre sob a chave agregada MuSig2, cifrada sob o ponto
adaptador do oráculo; a assinatura adaptadora verifica, adaptar com
o segredo do oráculo produz uma assinatura Schnorr BIP-340 válida, e
o par revela o segredo do oráculo. A assinatura do SATUSD não
verifica contra a mensagem do SATEUR (mesmo degrau, id de cofre
diferente — a marca da moeda está no hash), e mover o pagamento em
um satoshi quebra a mensagem. A mensagem assinada ainda é a mensagem
protótipo da CET (SHA-256 da codificação canônica da CET), não o
sighash BIP-341 da transação da CET: o próximo passo do WP2 é o
construtor manual de CETs que assina o sighash real, depois o WP3
(serviço do oráculo).

Cofres do protótipo (taxas de projeto da WHITEPAPER.md §3.3):

| Cofre | Cunhagem | P0 | Por lado | Total travado |
|---|---|---|---|---|
| SATUSD | US$ 100 | BTC/USD 90.000 | 0,00111111 BTC | 0,00222222 BTC |
| SATEUR | €100 | BTC/EUR 83.333,33 | 0,00120000 BTC | 0,00240000 BTC |

Linhas de liquidação (verificadas no `simulate.py`, mesmos percentuais
da §3.3):

| Movimento do BTC | Usuário recebe | HP recebe | Retorno do HP |
|---|---|---|---|
| −10% | a cunhagem (US$ 100 / €100) | 80% da cunhagem | −20,0% |
| +10% | a cunhagem | 120% da cunhagem | +20,0% |
| −50% | a cunhagem (o cofre inteiro) | 0 | −100,0% |
| +100% | a cunhagem | 300% da cunhagem | +200,0% |

Grade de CETs: passos de 0,5% sobre o intervalo do DLC [0,5x, 2,0x]
de P0 — 301 resultados por cofre, a mesma grade do SATD. O limite de
erro de quantização está verificado para os dois cofres do SFD na
crate: 0,50% no pior caso no degrau do piso, 0,25% no peg, 0,125% no
teto, erro absoluto médio de 0,116% (SATD PHASE1_PLAN / WHITEPAPER
§5.5) — não citar a afirmação antiga de "no máximo 0,25%", que
estava errada.

Antes de construir sobre uma biblioteca DLC, avaliá-la contra os
vetores da §3.3: a biblioteca precisa reproduzir cada linha de
liquidação acima dentro de 1 satoshi, ou o WP2 cresce (código próprio
de CETs). Este é o primeiro teste do WP2 porque uma biblioteca que
não reproduz os vetores invalida tudo o que vem depois.

**Aceite:** tabelas de CETs dos dois cofres geradas e conferidas
contra as linhas do `simulate.py` dentro de 1 satoshi; avaliação da
biblioteca registrada com um vai/não-vai.

### WP3 — Serviço de atestação de oráculo único

**Estado: não construído.**

- O oráculo publica dois preços por rodada: BTC/USD (direto — mediana
  do conjunto de exchanges da §5: Binance, Coinbase, Kraken,
  Bitstamp) e EUR/USD (cruzamento — taxa de referência do euro do BCE
  + mediana de dois feeds comerciais de FX, rejeição de outlier de
  0,5% conforme a §5).
- Preços de liquidação e rolagem usam o **TWAP de 1 hora** (§5, §8).
- O oráculo assina a mensagem de resultado da CET correspondente ao
  preço de liquidação (atestação DLC padrão: o oráculo nunca detém
  fundos; o contrato impõe o pagamento). Uma chave de operador para o
  protótipo — esta é a simplificação deliberada da Fase 1,
  substituída pelo FROST 5-de-7 na Fase 2. A chave é uma chave de
  testnet nova; sua chave pública fica registrada no runbook, sua
  chave privada nunca.
- O EUR/USD do oráculo e o cruzamento implícito nos cofres são
  comparados no WP6; uma divergência além de 0,5% interrompe a
  liquidação daquela rodada e é registrada, não contornada.

**Aceite:** o serviço produz um atestado assinado para um preço
declarado; a assinatura verifica contra a chave pública registrada; o
preço atestado confere com uma checagem independente (mediana das
exchanges para o BTC/USD, referência do BCE para o EUR/USD) dentro de
0,5%.

### WP4 — Driver de ciclo de vida em CLI e livro-razão local

**Estado: não construído.**

Comandos: `mint` (construir + financiar os dois cofres), `status`
(estados dos cofres a partir do livro-razão + visão da cadeia pela API
pública), `settle` (fechar um cofre no preço atestado pelo oráculo),
`roll` (fechar + reabrir no preço novo, com o aporte do HP calculado
e exibido antes de assinar). Cada comando acrescenta ao livro-razão
local em JSON: id do cofre, moeda, cunhagem, P0, colateral por lado,
atestados do oráculo usados, ids de transação, pagamentos resultantes.
O livro-razão é a trilha de auditoria do WP5/WP6; não guarda chaves
privadas.

**Aceite:** o ciclo de vida completo roda pela CLI sem elaboração
manual de transações; o livro-razão reconstrói cada estado de cofre a
partir dos próprios registros.

### WP5 — Execução de aceite de ponta a ponta na Signet

**Estado: não executado (bloqueado nas moedas da faucet do WP1).**

1. Financiar os dois cofres a partir das duas carteiras (0,00231111
   BTC por carteira de colateral + taxas).
2. Deixar o oráculo atestar um preço de liquidação; liquidar os dois
   cofres.
3. Comparar os pagamentos on-chain com as linhas do `simulate.py`: o
   usuário recebe exatamente o valor da cunhagem em BTC no preço
   atestado; o HP recebe o restante. Tolerância: 1 satoshi, mais as
   taxas on-chain documentadas.
4. Registrar cada id de transação no livro-razão e verificar cada um
   pela API pública (o nó local não consegue vê-los enquanto não
   sincronizar).

**Aceite:** os dois cofres liquidam na Signet; os pagamentos conferem
com a simulação dentro de 1 satoshi; cada transação é inspecionável
pela API pública. Este é o critério de sucesso do ROADMAP: cada linha
da WHITEPAPER.md §3.3 e §4.2 se reproduz na Signet.

### WP6 — Demonstração de taxa cruzada e rolagem

**Estado: não executado.**

1. Liquidar o SATEUR e o SATUSD sobre atestados da mesma rodada do
   oráculo; calcular o cruzamento implícito (BTC/USD) / (BTC/EUR) e
   comparar com o EUR/USD do oráculo. Passa: dentro de 0,5% (limite da
   §5).
2. Executar uma rolagem manual no cofre SATEUR no gatilho de rolagem
   antecipada de −30% (ou aos 7 dias, o que vier primeiro): fechar a
   P1 = 58.333,33, o usuário fica com €100 (0,00171429 BTC), o HP fica
   com €40 (0,00068571 BTC, −60,0%), reabrir a P1 com 0,00171429 BTC
   por lado, o HP aporta **0,00102857 BTC** da própria carteira.
   Verificar o valor do aporte on-chain.

**Aceite:** cruzamento dentro de 0,5%; rolagem executada com o aporte
exato que a simulação prevê; nenhuma perda por arredondamento além de
1 satoshi por perna.

### WP7 — Runbook, entrega e notas da Fase 2

**Estado: não construído.**

- Runbook (`prototype/runbook.md`): cada comando, cada endereço, cada
  id de transação, o procedimento da faucet, os modos de falha
  encontrados e o que os resolveu — escrito para que um segundo
  operador possa repetir a execução do zero.
- Notas da Fase 2: o que o oráculo FROST 5-de-7 precisa preservar do
  fluxo de oráculo único (formato do atestado, janelas de TWAP, regra
  de outlier), o primeiro pool AMM (SATEUR/SATUSD, desenho híbrido),
  o SATBRL como próxima moeda — tudo como notas, não decisões. A
  escolha de rollup, o BULL2 e a ordem de lançamento ficam abertos
  para o dono do projeto.

**Aceite:** um leitor que não construiu o protótipo consegue
financiar, liquidar e rolar um cofre seguindo só o runbook.

## 6. Sequenciamento e esforço

WP1 (a faucet primeiro — todo o resto espera pelas moedas) → WP2
(CETs + avaliação da biblioteca) → WP3 (oráculo) → WP4 (CLI +
livro-razão) → WP5 (execução de aceite) → WP6 (cruzamento + rolagem)
→ WP7 (runbook). A avaliação da biblioteca no WP2 é o primeiro portão
de risco real: se a biblioteca falhar nos vetores da §3.3, o WP2 se
expande antes de o WP3 começar. WP3 e WP4 podem se sobrepor quando o
formato das CETs estiver fixado. Nenhum passo precisa do dono do projeto,
exceto os portões listados na §2 — e a faucet, que precisa de um
navegador, não de uma decisão.

## 7. Riscos e mitigações

| Risco | Probabilidade | Mitigação |
|---|---|---|
| Seca da faucet / limites por pedido (25 pedidos por carteira a 10 mil sats) | Média | Acumular ao longo de dias; alternativa Babylon (3 pedidos por carteira); escala de fallback US$ 10 / €10 (4 pedidos por carteira); nunca usar fundos de mainnet nem moedas de terceiros |
| Nó local nunca sincroniza (saída P2P bloqueada) | Certa nesta VM | API pública para visão da cadeia + transmissão; nó mantido como carteira/assinador; se a política de saída mudar, retestar a sincronização antes de depender dela |
| Instabilidade da API pública (a mempool.space expirou duas vezes numa manhã) | Média | Dois endpoints, ambos sondados pela checagem de ambiente; nunca depender de um só; registrar qual endpoint verificou cada transação |
| Confiança no oráculo único (uma chave atesta as duas pernas) | Alta por desenho (protótipo) | Declarado como só-protótipo em todo lugar; FROST 5-de-7 na Fase 2; divergência além de 0,5% interrompe a liquidação |
| Biblioteca DLC desatualizada ou errada (`rust-dlc` não provado para o SFD) | Média | O WP2 avalia contra os vetores da §3.3 primeiro; vai/não-vai registrado antes de construir sobre ela |
| Erro do operador na rolagem manual (P1 errado, aporte errado) | Média | A CLI calcula o aporte e o exibe antes de assinar; o livro-razão registra cada entrada; o WP6 verifica o valor exato |
| Erro do feed de preço do oráculo numa perna | Baixa–média | Checagem cruzada independente por perna (mediana das exchanges / referência do BCE); regra de outlier de 0,5%; liquidação interrompida na divergência |
| Expansão de escopo para moedas novas | Bloqueada pelo plano de gargalos de 2026-12-09 | Largura congelada: nenhum SATZAR nem outra moeda até o protótipo Signet rodar |

## 8. Critérios de saída (a Fase 1 termina quando todos estes valem)

- [ ] As duas carteiras financiadas pela faucet; pagamento de teste
      confirmado.
- [x] Tabelas de CETs do SATUSD + SATEUR geradas, conferindo com as
      linhas do `simulate.py` dentro de 1 satoshi (crate do WP2,
      2026-12-10 — 22 testes Rust).
- [ ] Serviço de atestação de oráculo único assina e verifica;
      preços atestados conferem com checagens independentes dentro de
      0,5%.
- [ ] Os dois cofres financiados e liquidados na Signet; pagamentos
      conferem com a simulação dentro de 1 satoshi.
- [ ] Cruzamento implícito SATEUR/SATUSD dentro de 0,5% do EUR/USD do
      oráculo.
- [ ] Uma rolagem manual executada com o aporte exato do HP
      (0,00102857 BTC na escala do protótipo).
- [ ] Runbook completo; um segundo operador consegue repetir a
      execução.
- [ ] Nenhuma transação de mainnet, nenhum fundo real, nenhum material
      de chave privada no repositório, no chat ou em qualquer log.

## 9. Nota de verificação

Os números deste plano são verificados, não afirmados: `simulate.py`
com saída 0 (149 verificações, incluindo a seção do protótipo),
`scripts/audit_currency_math.py` passa 167 checagens independentes em
Decimal nos desenhos das moedas, e `prototype/sfd-vault` passa 22
testes Rust (tabelas de CETs dos dois cofres dentro de 1 satoshi do
`simulate.py`, aporte da rolagem dentro de 1 sat, assinaturas
adaptadoras indo e voltando na CET de +10% dos dois cofres). O que a Fase 1
ainda não fez — financiamento, liquidação e rolagem na Signet — está
listado como aberto em cada pacote de trabalho acima. Nada neste
plano promove uma meta a resultado.
