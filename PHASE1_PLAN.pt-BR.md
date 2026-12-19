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
| APIs públicas | As APIs Signet da `explorer A` e da `explorer B` respondem (altura 334559 na checagem); a explorer B expirou duas vezes na mesma manhã — tratá-la como instável, manter os dois endpoints. |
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
    sfd-vault/                           # WP2/WP5: termos dos cofres, grade de CETs, chaves MuSig2, assinaturas adaptadoras, construtor de CETs, PSBT de financiamento, tx de reembolso, pré-assinatura da grade inteira de CETs, verificação do conjunto recebido, conclusão de CET, construtor/assinador da rolagem + verificação da rolagem recebida, verificação do PSBT de financiamento recebido (construído, 67 testes)
      src/terms.rs cet.rs keys.rs adaptor.rs tx.rs lib.rs
    README.md                            # estado do protótipo + números
    oracle/                              # WP3: serviço de atestação + anúncio/revelação DLC (construído 2026-12-11/13, 39 testes)
    cli.py lifecycle.py tests/           # WP4: driver do ciclo de vida + livro-razão (primeira fatia construída 2026-12-11, 10 testes, só dry-run)
    runbook.md preflight.py              # WP7: runbook do operador + preflight do WP5 (rascunhado 2026-12-12, 10 testes)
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
   de navegador). A `faucet A` dá 1.000–10.000 sats por pedido
   (formulário web + captcha Turnstile, sem API utilizável por linha
   de comando); alternativas `faucet A`,
   `faucet B` e a faucet do a chat platform da a staking-protocol candidate
   (0,00102 sBTC por endereço). Necessidade de financiamento por
   carteira: **0,00241111 BTC** (0,00231111 BTC de colateral + 0,0001
   BTC de orçamento de taxas) — cerca de 25 pedidos por carteira a
   10.000 sats, ou 3 pedidos da a staking-protocol candidate por carteira (verificado no
   `simulate.py`). Acumular ao longo de vários dias se o limite por
   pedido apertar.
4. Enviar uma transação de teste entre as duas carteiras e confirmá-la
   (ABERTO — precisa de moedas primeiro; transmitir pela API pública
   se o nó local continuar sem sincronizar).

**Escala de fallback:** se o financiamento travar, reduzir o
protótipo para US$ 10 / €10 (0,00023111 BTC de colateral por carteira
— 4 pedidos a 10.000 sats). A matemática de pagamento é invariante à
escala (verificado no `simulate.py`); só os valores mudam.

- Fase 2 backstop de mint/redeem ligado ao AMM vinculado
  (2026-12-15): a entrega é assumida (novo
  `prototype/router.py`), enquanto as rolagens WP6 na cadeia
  esperam o vencimento de 2026-12-22. O roteador é dono de
  um pool vinculado mais um engine e cota as duas rotas de
  uma troca EUR/USD: o AMM no seu último centro registrado,
  e o backstop da seção 4.1 composto de dois cofres
  pré-abertos -- resgatar o cofre de entrada inteiro (os
  cofres do engine têm tamanho de mint fixo; não existe
  resgate parcial) e cunhar um cofre de saída pré-aberto e
  ainda não cunhado, cujo tamanho fixo de mint é a saída
  líquida da rota, financiável só se os proventos do
  resgate (perna do usuário na CET mais próxima menos a
  taxa de resgate de 0,10%) cobrirem o colateral de saída
  por lado mais a taxa de mint de 0,10%, com os sats
  restantes registrados como BTC do usuário e fora do
  líquido. Vence o melhor líquido (empate para o AMM);
  quando o AMM não consegue preencher ou entrega abaixo do
  mínimo do chamador -- ou não há pool algum -- o backstop
  executa em vez de a troca falhar. Não existe preço
  fornecido pelo chamador: os valores do backstop são
  cotados das duas rodadas assinadas apresentadas
  (distintas, uma por perna) e valem se e somente se as
  duas se registrarem. A atomicidade vem de pré-checagens
  mais um ensaio da rota inteira num clone do engine: uma
  perna recusada (pausa de mint, nível normal durante
  breaker, replay) é registrada sozinha como evidência, a
  outra perna nunca é apresentada, nada mais muda e nenhuma
  rodada é queimada; falhas de pré-checagem (estado errado
  do cofre, valor diferente do tamanho de mint do cofre,
  CET fora da faixa, proventos que não financiam a saída,
  líquido abaixo do mínimo em todas as rotas) não registram
  nada. Uma recusa de registro do backstop não cai
  silenciosamente para a rota AMM pior -- essa escolha de
  política não está feita. O journal registra as duas
  rodadas, as duas cotações ou recusas exatas, a rota e cada
  valor; `from_dict` rejulga os dois subsistemas,
  reconstrói o estado deles no momento da cotação a partir
  de prefixos dos journals e recalcula as duas cotações e a
  escolha, de modo que valor, cotação, recusa ou rota
  forjados falham ao carregar mesmo com as cadeias de hash
  recalculadas. Limites honestos: emulação em um processo,
  sem rollup/token/fundos reais, sem saldos de carteira do
  usuário modelados, só denominações de cofre inteiro,
  cofre de saída pré-aberto e pré-dimensionado pelo
  chamador, registro é política do keeper, não trava de L1;
  divisão de taxas, A/faixa, cotas de LP e pausa de swaps
  durante breaker seguem abertos e nenhum é decidido aqui.
  Resta: forwards e as decisões de divisão de
  taxas/A/faixa. 14 testes novos.
- Fase 2 keeper de rolagem automática sobre o engine
  emulado (2026-12-15): a rolagem automática do roadmap,
  enquanto as rolagens WP6 na cadeia esperam o vencimento
  de 2026-12-22 (novo `prototype/autoroll.py`). O keeper é
  dono de um engine entregue já montado (o formato de posse
  do roteador: abrir/cunhar por `keeper.engine`), observa um
  cofre aberto existente na geração 0 e avança uma rodada
  assinada por passo. Sem flag de vencimento, a rodada se
  registra como roll_check; um check registrado que atesta o
  gatilho de +-30% ou o vencimento marca a linhagem como
  devida, com a evidência de preço/vencimento registrada, e
  espera uma rodada de liquidação nova -- a rodada do check
  se registrou uma vez no ledger inteiro e não pode também
  liquidar. Com a flag devida, a rodada seguinte rola pelo
  engine para o sucessor determinístico
  `f"{root}#r{generation+1}"`, que vira automaticamente o
  cofre observado (mesma linhagem, geração+1, flag limpa,
  top-ups/excedentes expostos exatamente como o engine os
  calculou, oferta inalterada). Pré-checagens recusam antes
  do registro para nenhuma rodada ser queimada, cada uma
  registrada no journal: colisão do id do sucessor com
  cofre estranho ou pin do ledger de registros
  (roll_refused, continua devido, sem renomear em silêncio),
  preço fora da faixa CET [0,5x, 2,0x] de P0
  (blocked_out_of_range, devido mas não liquidável,
  continua devido), preço revertido para dentro de +-30%
  antes do vencimento (due_lapsed, flag limpa, a mesma
  rodada apresentável de novo como check; cofre vencido não
  caduca e rola dentro da faixa) e colateral de reabertura
  zero. Recusas de registro (nível normal durante breaker,
  replay da rodada do check, rodada malformada) ficam
  registradas como evidência, com a flag inalterada e a
  rodada não queimada. Nenhuma política é inventada: sem
  taxa de rolagem cobrada (a decisão aberta), sem recompensa
  ao keeper, sem cadência imposta -- o chamador apresenta
  as rodadas, e a vivacidade é dele. O journal encadeado
  por hash guarda cada rodada apresentada, os seqs de
  registro/engine consumidos, flags e geração antes/depois,
  sucessor e cada valor; `from_dict` rejulga o engine,
  reconstrói o estado dele em cada passo a partir de
  prefixos do journal e recalcula ação, flags, sucessor e
  valores, de modo que flag, ação, valor ou sucessor
  forjados falham ao carregar mesmo com as cadeias de hash
  recalculadas. Limites honestos: emulação em um processo,
  registro é política do keeper, não trava de L1, a rolagem
  WP6 na cadeia continua Fase 1, top-ups são números de
  ledger, não pagamentos provados, o nome do sucessor é
  local ao keeper, sem deixar de observar nesta fatia, e
  contornar o keeper num cofre observado encalha a
  observação. Resta: forwards e as decisões de divisão de
  taxas/A/faixa. 15 testes novos.
- Fase 2 fundo de seguro emulado + taxa de estabilidade
  (2026-12-15): seções 7/8 do whitepaper ligadas sobre o
  engine emulado (novo `prototype/insurance.py`). O keeper
  é dono de um engine entregue já montado (o formato de
  posse do roteador/rolagem automática: abrir cofres por
  `keeper.engine`, cunhar/resgatar/rolar pelo keeper). O
  fundo é por moeda, nunca reunido: alvo de piso de 5% da
  oferta daquela moeda, financiado por piso de 50% das
  taxas de cunhagem/resgate dela (os outros 50% registrados
  sem alocação -- a divisão do destinatário continua a
  decisão aberta da Fase 2) mais piso de 20% da taxa de
  estabilidade dela; taxas de swap do AMM e taxas de
  rolagem não são roteadas (o whitepaper não diz isso). A
  estabilidade acumula por cofre sobre o colateral do lado
  do usuário em P0, piso(colateral * rate_bps * decorrido /
  (10000 * 365 dias)), batendo com o exemplo da seção 7
  (EUR 10.000 em 30 dias a 3% acumula EUR 24,66 de valor em
  P0); a taxa é entrada do chamador/governança validada em
  [100, 800] bps, padrão 300 -- o algoritmo "algorítmico
  pela liquidez do HP" não é especificado, então nenhum é
  inventado e nenhuma métrica de liquidez do HP é
  modelada. O acúmulo só aumenta o pagável do cofre: fundo
  e HP só são creditados quando a estabilidade é de fato
  paga, no resgate, liquidada do user_net da entrada de
  resgate (pago = min(pagável, user_net), piso de 20% ao
  fundo / resto reclamável pelo HP, não pago registrado
  como falta, user_net_after_stability reportado). Uma
  rolagem acumula o cofre antigo e carrega o pagável para
  o sucessor (continuação, sem liquidar do excedente).
  Saques do fundo pagam coberto = min(fundo, falta) só do
  fundo daquela moeda, descoberto registrado como o valor
  do corte pro-rata, contagem de saques por moeda exposta
  (a Fase 4 pausa a escala depois de qualquer saque).
  Relato: por moeda, fundo/sem alocação/reclamável pelo
  HP, target_cents e coverage_bps a um preço explícito só
  de relato, que não move fundos. Pré-checagens (cofre
  acompanhado aberto, limites da taxa, ordem do checkpoint,
  faixa CET, rolagem devida/id do sucessor novo) levantam
  antes de acumular ou registrar, deixando o estado do
  keeper inalterado; uma recusa de registro deixa o
  checkpoint do acúmulo de pé (o tempo passou), mas não
  roteia, liquida nem carrega nada. O journal encadeado
  por hash guarda cada roteamento/acúmulo/liquidação/
  carregamento/saque com valores, saldos depois e seqs do
  engine consumidos; `from_dict` rejulga o engine, repete
  o journal recalculando cada divisão/acúmulo/liquidação/
  saque e exige cada cunhagem/resgate/rolagem aplicada do
  engine consumida exatamente uma vez, de modo que uma
  transição contornando o keeper ou um valor/taxa/saldo
  forjado falha ao carregar mesmo com as cadeias de hash
  recalculadas. Limites honestos: emulação em um processo,
  o fundo são números de ledger, não o cofre DLC separado
  da seção 7 (essa custódia é implantação da Fase 2),
  registro é política do keeper, não trava de L1, a
  estabilidade só liquida no resgate e carrega na rolagem,
  autorização de saque e alocação do corte por detentor
  não são modeladas, e ainda não há composição com
  roteador/rolagem automática (cada um é dono de um
  engine). Resta: forwards e as decisões de divisão de
  taxas/A/faixa. 16 testes novos.
- Fase 2 composição de keepers, seguro + rolagem
  automática (2026-12-15): os dois keepers acima agora
  compartilham um engine (novo `prototype/composed.py`),
  enquanto as rolagens WP6 na cadeia esperam o vencimento
  de 2026-12-22. Antes desta fatia, uma rolagem automática
  rolava direto por `engine.roll`, de modo que o pagável de
  estabilidade nunca acumulava até o momento da rolagem nem
  carregava para o sucessor, e o journal do seguro -- que
  exige cada cunhagem/resgate/rolagem aplicada do engine
  consumida exatamente uma vez -- não carregava mais. Agora
  cunhar, resgatar, rolar manualmente, acumular e sacar do
  fundo vão pelo keeper de seguro, observar e avançar vão
  pelo keeper de rolagem automática, e um passo devido que
  chega ao registro rola por `InsuranceKeeper.roll` via um
  novo gancho opcional `roll_fn` no keeper de rolagem
  automática (padrão inalterado: a rolagem automática pura
  continua rolando só pelo engine), de modo que o pagável
  acumula até o `now` do passo à sua `rate_bps` explícita
  (a entrada decidida em [100, 800], padrão 300) e carrega
  para o sucessor que o keeper de rolagem automática passa
  a observar. O ciclo completo -- cunhar, observar, passos
  de checagem marcando devido, rolagem automática, resgate
  do sucessor liquidando o pagável carregado mais o novo --
  roda de ponta a ponta. Uma rolagem manual de cofre
  observado é recusada (cofres observados rolam pelo
  passo); resgatar um cofre observado continua permitido,
  com a observação encalhada depois (ainda sem deixar de
  observar). A composição começa limpa (só cofres abertos;
  adotar estado no meio da vida não é aproximado),
  pré-checagens levantam antes de acumular, registrar ou
  lançar em qualquer journal, e uma recusa de registro é
  registrada com o acúmulo de pé, a marca de devido ainda
  posta e nada carregado, repetível com uma rodada nova. O
  journal composto encadeado por hash registra as entradas
  de cada operação, os seqs de registro/engine consumidos,
  o resultado, o valor carregado/pago e as faixas de
  comprimento dos sub-journals; `from_dict` exige os dois
  engines embutidos idênticos, rejulga os dois sub-keepers,
  religa os dois ao engine único e ao gancho de rolagem, e
  repete o journal exigindo que as faixas cubram os dois
  sub-journals exatamente, cada registro referenciado
  exatamente uma vez, cada roll_check do engine consumido
  por um passo de checagem, e cada valor/taxa/marca
  recalculado da fatia que ele alega, de modo que um
  carregamento forjado, um acúmulo com taxa refeita de
  forma consistente, um sub-journal trocado ou uma
  transição contornando a composição falha ao carregar
  mesmo com todas as cadeias de hash recalculadas. Limites
  honestos: emulação em um processo, números de ledger,
  não custódia DLC, registro é política do keeper, não
  trava de L1, ainda sem composição com o roteador (as
  pernas de cunhagem/resgate dele contornariam o seguro do
  mesmo jeito), sem deixar de observar, sem adoção no meio
  da vida. Resta: composição com o roteador e as decisões
  de divisão de taxas/A/faixa. 10 testes novos.
- Fase 2 composição de keepers, pernas do backstop do
  roteador pelo seguro (2026-12-15): o keeper composto
  acima agora também compõe o roteador de swaps quando um
  pool vinculado é entregue (não aberto; aberto e
  recentrado pelo keeper composto com termos explícitos,
  sem padrões de A/faixa), enquanto as rolagens on-chain
  do WP6 esperam a maturidade de 2026-12-22. Antes desta
  fatia, um swap de backstop do roteador resgatava e
  cunhava direto pelo engine, de modo que nenhuma taxa era
  roteada ao fundo de seguro, o pagável de estabilidade do
  cofre de entrada nunca era liquidado, o cofre de saída
  nunca era rastreado como aberto, e o journal do seguro
  não carregava mais. Agora o roteador aceita ganchos
  opcionais `stability_payable_fn`/`leg_fn` (padrão
  inalterado: cotações, entradas e vereditos de um
  roteador simples são exatamente como antes), a cotação
  precifica o pagável após acumular até o `now` do swap à
  sua `rate_bps` explícita -- financiável só se o
  colateral mais a taxa de cunhagem couber no produto do
  resgate após liquidar esse pagável (pago = min(pagável,
  líquido do usuário)), sobra calculada do líquido do
  usuário após a estabilidade, e a cotação em si não
  acumula, registra nem jornaliza nada -- e a execução
  mantém a atomicidade do clone de teste, com as pernas de
  teste rodando num keeper de seguro de teste sobre o
  engine clonado: uma perna de cunhagem recusada (pausa do
  breaker) é apresentada sozinha, de modo que o cofre de
  entrada fica aberto e não queimado e nada acumula nem é
  roteado; uma perna de resgate recusada é apresentada
  sozinha, de modo que seu acúmulo fica de pé e nada é
  liquidado; a outra perna nunca é apresentada, nenhuma
  rodada é queimada, e não há retorno silencioso ao AMM.
  Um backstop aplicado roteia as duas taxas com piso de
  50%, liquida o pagável com piso de 20% ao fundo e o
  resto reivindicável pelo HP, e rastreia o cofre de saída
  como aberto, para ser observado, avançado ou resgatado
  pelo keeper composto; um cofre de entrada observado pode
  sair pelo backstop, deixando a observação encalhada. A
  rota AMM é inalterada e sua taxa de swap fica no pool,
  não roteada ao seguro (o whitepaper não diz isso); a
  estabilidade tornando o backstop não financiável é uma
  recusa do backstop que o AMM ainda pode vencer, e
  nenhuma rota levanta erro sem mudar nada. Erros do
  chamador (taxa inválida, now antes do ponto de acúmulo,
  cofre de entrada não rastreado -- exigido rastreado como
  aberto mesmo quando o AMM vence, pois a cotação sempre
  precifica o backstop contra seu pagável) levantam erro
  antes de registrar, acumular ou jornalizar qualquer
  coisa. Sem pool não há roteador, e o estado composto e
  as entradas do journal são exatamente os da composição
  seguro + rolagem automática. O journal composto registra
  as entradas de cada swap (rodadas, now, taxa), as duas
  cotações ou recusas, a rota, os valores de estabilidade,
  a sobra, os seqs de registro consumidos e as faixas de
  comprimento seguro/rolagem/roteador/vinculado;
  `from_dict` exige todos os engines embutidos idênticos,
  rejulga cada sub-keeper, religa todos ao engine único e
  aos ganchos, e repete exigindo que as faixas cubram cada
  sub-journal exatamente, cada registro do engine e do
  vinculado referenciado exatamente uma vez, o pagável de
  cada swap recalculado do colateral, ponto de acúmulo e
  pagável rastreados ao seu now e taxa explícitos, cada
  swap recotado do estado dos subsistemas no momento da
  cotação, e uma perna recusada retestada como a primeira
  recusa -- um valor, rota, taxa ou ligação forjado, ou uma
  transição contornando a composição (pool aberto,
  recentrado ou trocado por uma referência retida, saída
  cunhada pelo engine), falha ao carregar mesmo com todas
  as cadeias de hash recalculadas. Limites honestos:
  emulação em um processo, números de ledger, não custódia
  DLC, registro é política do keeper, não trava de L1, só
  denominações de cofre inteiro, cofre de saída pré-aberto
  e pré-dimensionado pelo chamador, sem saldos de carteira
  do usuário modelados, pool só abre pelo keeper composto,
  sem deixar de observar, sem adoção no meio da vida, ainda
  sem composição com forwards. Resta: as decisões de
  divisão de taxas/A/faixa. 12 testes novos.

- Fase 4 forwards EUR/USD emulados, adiantados
  (2026-12-15): a seção 4.4 do whitepaper como livro em um
  processo (novo `prototype/forwards.py`); o lançamento
  continua na Fase 4, depois que o spot estiver provado --
  isto prova só a matemática do contrato e a disciplina do
  keeper. Só EUR/USD (largura congelada; o exemplo
  EUR/BRL do paper é ilustrativo, nenhum BRL adicionado).
  O hedger é o formato exportador da seção 4.4, vendendo
  um nocional em EUR a um strike acordado nos prazos do
  roadmap de 7/30/90 dias; a liquidação paga a diferença
  em dinheiro a partir de uma rodada assinada registrada
  (perna EUR/USD atestada para o spot, TWAP BTC/USD para
  converter o lucro a sats, aritmética inteira exata), de
  modo que o produto do spot mais o lucro do forward
  igualam o valor travado do strike para todo spot dentro
  da faixa do DLC. Prêmio e strike são entradas explícitas
  obrigatórias, sem padrão -- o prêmio é definido pela
  competição entre HPs por vencimento e não existe modelo
  de pontos de forward no paper, então nenhum dos dois é
  inventado ou modelado; os termos de início são acordos
  registrados, não registrados a partir de uma rodada
  (registro prova fatos do oráculo, e o contrato nunca usa
  o spot de início), então nenhum propósito novo de
  registro é adicionado: checagem/rolagem/liquidação usam
  os propósitos existentes roll_check / settlement, com
  suas regras de nível no disjuntor e liquidação de uso
  único. O colateral é derivado da faixa CET do engine
  [0,5x, 2,0x] aplicada às duas pernas que movem o
  pagamento (spot contra strike, preço de conversão
  contra o BTC/USD de início): cada lado posta pelo menos
  seu pior caso limitado -- hedger 2x e HP 1x o valor
  travado em sats no início, assimétrico porque o hedger
  está vendido em EUR --, excesso explícito é validado e
  devolvido, e não há chamadas de margem. Fora da faixa o
  pagamento é limitado na fronteira, com a perna limitada
  e a direção sinalizadas, nunca aproximado em silêncio.
  A rolagem de +-30% é uma rolagem real de reancoragem: a
  checagem registra um roll_check e guarda a bandeira/
  evidência de vencimento, a rolagem registra a
  liquidação contra o forward antigo e abre o sucessor
  determinístico `f"{root}#f{generation+1}"` no spot
  atestado, com o mesmo nocional, partes e vencimento (a
  data do hedge não se move), colateral rederivado com
  aportes/excedentes exatos e um prêmio explícito novo;
  nenhuma taxa de rolagem é inventada. Pré-checagens
  (liquidação antecipada, rolagem dentro da banda ou
  no/depois do vencimento, colisão do sucessor) levantam
  antes do registro, de modo que nenhuma rodada é
  queimada; recusas de registro (nível normal durante o
  disjuntor, replay) são registradas no journal com o
  estado inalterado e podem ser tentadas de novo. O
  journal encadeado por hash guarda termos, seqs/hashes
  de registro consumidos, bandeiras e cada valor;
  `from_dict` rejulga o livro de registros, repete o
  journal recalculando colateral, bandeiras, pagamentos e
  aportes a partir das rodadas registradas consumidas, e
  exige cada entrada do livro consumida exatamente uma
  vez, em ordem, de modo que um pagamento/colateral
  exigido/bandeira forjado falha ao carregar mesmo com as
  cadeias de hash recalculadas. Limites honestos:
  emulação em um processo, colateral/prêmio/pagamentos
  são números de ledger, não custódia DLC, registro é
  política do keeper, não trava de L1, nenhum modelo de
  precificação de prêmio ou de pontos de forward, nenhuma
  direção importadora, entradas de início são acordos
  registrados, não provados pelo oráculo; a composição
  com roteador/rolagem automática/seguro vem na próxima
  fatia. Resta: as decisões de divisão de taxas/A/faixa.
  15 testes novos.

- Fase 4 forwards compostos no keeper composto
  (2026-12-15): `ComposedKeeper(eng, bound_pool=None,
  forward_book=None)` agora também compõe o livro de
  forwards acima quando um é entregue em início limpo
  (journal vazio, nenhum forward, ledger de registro
  vazio; um livro não vazio é recusado em vez de adotado
  no meio da vida), enquanto as rolagens on-chain do WP6
  esperam a maturidade de 2026-12-22.
  `open_forward`/`check_forward`/`settle_forward`/
  `roll_forward` delegam pelo keeper composto com todos
  os termos explícitos exatamente como `forwards.py`
  exige -- strike e prêmio são entradas acordadas
  obrigatórias, sem padrão, o prêmio do sucessor numa
  rolagem também, colateral derivado lá (excesso
  explícito validado) -- e nenhum modelo de prêmio,
  modelo de pontos de forward, taxa ou outra política é
  inventado; os acessores de leitura (`forward`,
  `forward_is_due`, `forwards_journal`) espelham os
  acessores do pool. Sem livro, as operações de forward
  recusam e todas as outras operações, entradas do
  journal e o formato serializado são exatamente como
  antes desta fatia. Erros do chamador e recusas de
  pré-checagem (termos inválidos, liquidação antecipada,
  rolagem dentro da faixa de +-30% ou na/após a
  maturidade) levantam erro antes de qualquer coisa ser
  fixada, registrada ou jornalizada em qualquer lugar;
  uma rejeição de registro de forwards é jornalizada
  pelo livro e registrada no journal composto fielmente
  como o resultado recusado, estado inalterado e
  repetível. O journal composto ganha entradas
  `forward_open`/`forward_check`/`forward_settle`/
  `forward_roll` registrando os termos explícitos, o
  resultado, a bandeira/motivo de vencimento, os valores
  de pagamento/complemento, as bandeiras de teto, os seqs
  de fixação/registro consumidos e as faixas de
  comprimento de forwards junto às faixas de
  seguro/rolagem automática (e, com pool,
  roteador/vinculado); `from_dict` carrega o livro de
  forma estrita via `ForwardBook.from_dict` e repete
  exigindo que as faixas cubram cada sub-journal
  exatamente, cada entrada do ledger de registro de
  forwards (fixações e registros) referenciada exatamente
  uma vez, e os valores, bandeiras e ligação de cada
  entrada recalculados da fatia de forwards que ela
  alega -- um valor, bandeira ou ligação forjado, ou uma
  transição feita operando uma referência retida ao livro
  diretamente, falha ao carregar mesmo com todas as
  cadeias de hash recalculadas. Limites honestos:
  emulação em um processo, números de ledger, não
  custódia DLC, registro é política do keeper, não trava
  de L1, o ledger de registro de forwards continua
  separado dos ledgers do engine/vinculado (a mesma
  rodada assinada é um atestado público reutilizável
  entre contratos; o uso único é imposto por
  ledger/finalidade como hoje), sem deixar de observar,
  sem adoção no meio da vida, e o lançamento de forwards
  continua na Fase 4, depois que o spot estiver provado.
  Resta: as decisões de divisão de taxas/A/faixa. 12
  testes novos.
- Fase 2 recompartilhamento proativo de shares sobre o
  transporte autenticado (2026-12-16): a seção 6 do
  DECISIONS.md nomeou o próprio protocolo de
  recompartilhamento como a próxima fatia do oráculo, sobre
  os tipos de transporte reservados para ele, enquanto as
  rolagens on-chain do WP6 esperam a maturidade de
  2026-12-22. O novo
  `prototype/oracle/reshare_transport.py` renova as shares
  de um tier FROST com o mesmo limiar, participantes e chave
  pública de grupo: cada distribuidor distribui um polinômio
  de termo constante zero, transmitindo compromissos de
  Feldman cujo C0 deve ser a identidade (um C0 não-identidade
  é uma tentativa pública de mover a chave do grupo e
  desqualifica o distribuidor, como também contagem errada,
  ponto inválido, contexto divergente ou polinômio todo
  zero), enviando uma subshare confidencial
  `reshare_share` por destinatário (não existe caminho de
  subshare em texto puro ou broadcast), e a rodada de
  reclamações espelha o DKG -- uma reclamação comprovadamente
  falsa desqualifica o reclamante como distribuidor, um
  broadcast `reshare_response` inválido ou ausente
  desqualifica o distribuidor e exclui todo o seu delta. Um
  limite é deliberadamente mais apertado que o do DKG: o
  termo constante de um polinômio delta é zero conhecido,
  então limiar-1 subshares reveladas o reconstroem; se
  subshares carregadas em reclamações falsas mais broadcasts
  de reparo tornassem esse número de subshares distintas de
  um distribuidor públicas, sua contribuição é excluída mesmo
  se ele reparou honestamente. O conjunto qualificado deve
  ter pelo menos `threshold` distribuidores ou a renovação
  aborta com o compartilhamento antigo em vigor (um conjunto
  menor poderia ser todo corrupto e conhecer todo o delta,
  derrotando a renovação; o tier de estresse 6-de-7 tolera no
  máximo uma desqualificação, o normal 5-de-7 no máximo
  duas). As novas shares são a share antiga mais as
  subshares qualificadas, as shares de verificação se
  atualizam em público a partir dos broadcasts, a
  finalização afirma que a chave de grupo fixada não mudou,
  e a sessão vincula lista de operadores, tier, conjunto do
  oráculo, época, chave do grupo, limiar e as shares de
  verificação antigas fixadas, de modo que envelopes
  repetidos entre épocas/tiers/conjuntos falham. Um novo tipo
  broadcast `reshare_complaint` entra no contrato de
  transporte simetricamente ao `dkg_complaint`. Limites
  honestos: a exclusão das shares antigas não pode ser
  provada (a finalização apenas solta as referências do
  objeto operador; quem chama deve excluir as shares antigas
  e trocar de época em conjunto, e conjuntos de limiar
  mistos antigos/novos falham ao assinar em vez de assinar
  sob uma chave errada), uma coalizão de limiar-1 juntando
  subshares pode reconstruir cada delta, suspeita de
  comprometimento ainda exige re-DKG de emergência/rotação
  da chave do tier em vez de recompartilhamento de rotina, a
  rotação de chave de identidade continua indefinida,
  broadcast é endereçado a todos, não acordo bizantino,
  apenas portadora emulada em um processo, e a integração ao
  operador de tier/estado do operador é a próxima fatia.
  Resta: essa integração e as decisões de divisão de
  taxas/A/faixa. 19 testes novos.
- Fase 2 recompartilhamento integrado ao operador de tier
  (2026-12-16): o `TierOperator` agora executa o
  recompartilhamento acima sobre sua chave de tier
  finalizada -- `begin_reshare(epoch=...,
  oracle_set_id=...)` com as duas entradas explícitas (um
  operador de um só tier não consegue derivar o id do
  conjunto do oráculo, que compromete os anúncios dos dois
  tiers, e nenhuma cadência de renovação ou outra política é
  inventada), métodos de fase `reshare_*` espelhando a
  nomenclatura `key_*`/`event_*`, roteamento do `receive`
  por sessão de modo que envelopes de uma época anterior não
  se repetem em nada, e `finalize_reshare` trocando
  atomicamente a share armazenada, as shares de verificação,
  a transcrição e a época de compartilhamento em um único
  snapshot durável (chave pública de grupo afirmada sem
  mudança, referência à share antiga solta; uma gravação que
  falha reverte para o compartilhamento antigo com a rodada
  ainda aberta). O recompartilhamento é só entre eventos --
  recusado enquanto qualquer evento está ativo, e começar um
  evento é recusado enquanto um recompartilhamento está
  aberto -- porque um evento captura o compartilhamento de
  chave sob o qual começou (seu participante, shares de
  verificação e share de atestação todos o usam), então uma
  troca no meio do evento o deixaria preso em um
  compartilhamento misto. As épocas devem exceder toda época
  já começada aqui e são duráveis antes que qualquer envelope
  de recompartilhamento possa sair: um aborto (menos
  distribuidores qualificados que o limiar, ou nenhuma
  subshare válida em mãos) ou um reinício no meio do
  recompartilhamento deixa o compartilhamento antigo em
  vigor, consome a época e nunca retoma a rodada morta; um
  reinício depois da finalização restaura exatamente o novo
  compartilhamento, e um snapshot cuja época de
  compartilhamento, épocas usadas e transcrição divergem
  falha ao carregar (snapshots anteriores ao
  recompartilhamento restauram como o compartilhamento
  original do DKG, época 0). Limites honestos: a exclusão das
  shares antigas continua sem poder ser provada (cópias de
  backup e de rollback de snapshot estão fora do alcance do
  operador), os operadores devem trocar de época em conjunto
  -- um conjunto de assinantes misto antigo/novo falha ao
  agregar, e nenhum recompartilhamento de rotina reúne uma
  troca parcial (os dois compartilhamentos fixam shares de
  verificação diferentes, então suas sessões se rejeitam
  mutuamente); a recuperação é um re-DKG de emergência /
  rotação da chave do tier, como na suspeita de
  comprometimento -- broadcast continua endereçado a todos,
  não acordo bizantino, e a portadora continua apenas
  emulada em um processo. Resta: as decisões de divisão de
  taxas/A/faixa. 10 testes novos.
- Fase 2 rotação de chave de identidade do oráculo
  (2026-12-16): a seção 6 do DECISIONS.md registrou a
  rotação de chave de identidade como um limite separado --
  o recompartilhamento renova as shares, mas nunca corrige
  uma chave de identidade aposentada, e uma mudança de
  roster precisa de uma atualização autenticada assinada
  pela chave antiga e pela nova -- enquanto as rolagens
  on-chain do WP6 esperam o vencimento de 2026-12-22. O novo
  `prototype/oracle/roster_rotation.py` é essa atualização
  como um certificado standalone verificado contra um roster
  fixado, deliberadamente não um tipo de envelope do
  transporte, porque uma rotação muda o `roster_id` e nenhum
  envelope sob qualquer um dos rosters poderia carregá-la
  sem um dos lados rejeitá-la como estranha. O certificado
  nomeia o roster_id antecessor, uma época estritamente
  crescente, o único operador rotacionado, suas chaves
  públicas de identidade antiga e nova e o roster sucessor
  completo; as duas chaves assinam bytes canônicos com
  separação de domínio vinculando cada campo (tags de papel
  separadas), a chave antiga autorizando a entrega e a nova
  provando posse. A verificação é fail-closed contra o
  antecessor fixado: o sucessor difere em exatamente a chave
  daquele operador, mesmo conjunto de operadores (adicionar/
  remover operadores é mudança de composição, recusada),
  chave nova distinta da antiga e sem alias de nenhum outro
  operador, chave antiga conferindo com a entrada do
  antecessor, roster_id sucessor recalculado e as duas
  assinaturas reverificadas na carga, nunca confiando no
  armazenado. Um verificador de cadeia aplica certificados a
  um roster gênese fixado com épocas exatamente +1 por passo
  e cada elo antecessor conferindo com o sucessor anterior,
  de modo que lacunas, replays e reordenações falham e um
  certificado repetido contra um roster posterior é
  recusado; qualquer falha levanta erro sem nada aplicado
  parcialmente. Limites honestos: uma chave antiga
  comprometida pode rotacionar para uma chave de atacante
  (assinatura antiga+nova prova continuidade, não
  legitimidade; suspeita de comprometimento continua sendo
  re-fixação/re-DKG de emergência fora de banda), uma chave
  antiga perdida não consegue rotacionar (nenhum caminho de
  revogação definido), os pares devem adotar a mesma cabeça
  de cadeia em conjunto -- as sessões vinculam o roster_id,
  então rosters mistos se rejeitam mutuamente em vez de
  interoperar em silêncio -- a rotação vale entre
  sessões/eventos, nunca no meio de um evento (a integração
  ao operador de tier é a próxima fatia), entregar o
  certificado a todos é endereçado a todos, não acordo
  bizantino, e tudo é apenas emulado em um processo. Resta:
  essa integração e as decisões de divisão de taxas/A/faixa.
  17 testes novos.
- Fase 2 rotação de identidade integrada ao operador de tier
  (2026-12-16): `TierOperator.apply_roster_rotation` adota
  um certificado acima contra o roster fixado aqui, na
  época de roster exatamente seguinte -- lacuna, replay de
  certificado já aplicado, certificado adulterado ou de
  roster estranho é recusado sem nada mudar. Só entre
  eventos: recusado antes de a chave do tier ser finalizada
  (antes da cerimônia o roster é uma fixação gênese a
  escolher, não uma cadeia a estender), com evento ativo e
  com recompartilhamento aberto, porque toda sessão viva
  vincula o roster sob o qual começou. Rotacionar este
  operador exige seu novo segredo de identidade, conferido
  contra a chave nova do certificado; rotacionar outro
  operador recusa qualquer segredo fornecido, então nenhum
  operador guarda o segredo de outro. A troca é um snapshot
  durável só -- roster gênese, cadeia completa de
  certificados e época de roster persistem juntos e são
  reverificados uns contra os outros na carga (certificado
  removido, gênese substituído ou época/cadeia em desacordo
  falha ao carregar; snapshots pré-rotação restauram com o
  roster como gênese) -- o header do arquivo de estado
  re-vincula ao roster_id sucessor, uma auto-rotação
  recriptografa o estado sob o novo segredo de identidade
  de modo que a chave aposentada não o abre mais, e uma
  falha de save desfaz a troca inteira, vínculo do arquivo
  incluído. A chave do tier nunca se move: após a rotação o
  roster sucessor assina e atesta um evento completo,
  envelopes assinados sob o roster antecessor não replayam
  para nada, e adoção parcial se rejeita mutuamente na
  próxima sessão em vez de interoperar em silêncio. Limites
  honestos herdados: chave antiga comprometida rotaciona
  para chave de atacante (continuidade, não legitimidade),
  chave antiga perdida não rotaciona, sem revogação nem
  mudança de composição, entrega do certificado é
  endereçada a todos e não acordo sobre a cabeça da cadeia,
  rollback de snapshot revive estado pré-rotação, e a
  portadora continua apenas emulada em um processo. Resta:
  as decisões de divisão de taxas/A/faixa. 6 testes novos.
- Fase 2 portadora por socket (2026-12-16): a portadora
  deixou de ser só uma emulação em um processo. O novo
  `prototype/oracle/socket_carrier.py` carrega os mesmos
  envelopes assinados sobre bytes TCP reais em loopback: um
  frame JSON canônico com prefixo de comprimento por envelope,
  com teto bem acima de transport.MAX_PAYLOAD (um anúncio
  acima do teto fecha a conexão antes de o corpo ser lido),
  decodificação estrita (chaves duplicadas, NaN/Infinity,
  topo não-objeto e lixo no fim recusados, nunca reparados),
  um prazo monotônico por frame inteiro para um par
  gota-a-gota não segurar a conexão aberta byte a byte, e um
  teto de conexões por nó com o excedente fechado no accept.
  A portadora não autentica nada por si: o operador receptor
  verifica a assinatura/vínculo de sessão do envelope
  exatamente como em processo, e o ack relata só o que
  receive() retornou ou que ele recusou, nomeando só o tipo
  do erro. `deliver()` espelha o roteamento de
  EmulatedCarrier.submit (broadcast para todo par exceto o
  remetente, dirigido ao seu único destinatário); um par
  inalcançável, que estoura o prazo ou responde lixo é
  relatado por destinatário e nunca bloqueia os outros, e
  nada é retransmitido -- a ausência no prazo da fase segue
  sendo a evidência de desqualificação do protocolo. Uma
  rodada completa de compromissos do DKG do tier roda sobre
  sockets sem ninguém silencioso, e um envelope adulterado é
  recusado pela verificação do próprio operador sobre o fio.
  Limites honestos: só loopback, recusado em código para
  qualquer bind fora de loopback (sete operadores
  independentes numa rede real seguem limite de implantação
  pós-v1.0), sem TLS/Noise -- os tipos confidenciais seguem
  criptografados para um destinatário pela camada de
  envelope, mas metadados são visíveis no fio e a produção
  substitui um canal seguro auditado sob o mesmo vínculo de
  envelope -- sem descoberta de pares, sem sincronização de
  relógio, um envelope por conexão de cliente. Resta: as
  decisões de divisão de taxas/A/faixa. 11 testes novos.
- Fase 2 quadro de avisos autenticado (2026-12-16): o
  broadcast do transporte significava "endereçado a todos",
  não acordo bizantino -- um dealer podia mostrar
  compromissos diferentes a subconjuntos diferentes, e a
  evidência de equivocação só existia para o operador que
  recebesse as duas versões, a suposição de visão comum que
  o DKG/resharing herdava. O novo
  `prototype/oracle/bulletin_board.py` a remove para as
  rodadas postadas: um quadro append-only encadeado por hash,
  vinculado ao roster fixado e a um contexto do chamador (a
  sessão do DKG), cada entrada assinada pela chave de
  identidade do autor no roster sobre JSON canônico com
  separação de domínio vinculando roster, contexto,
  sequência, autor, slot write-once, payload e o hash da
  entrada anterior, a primeira entrada encadeando no id do
  quadro. Repostagem idêntica é idempotente; postagem
  conflitante no mesmo slot é recusada e produz as duas
  entradas assinadas como evidência de equivocação
  verificável só a partir do roster fixado (conflito de outro
  autor é ocupação indevida de slot, recusada do mesmo modo,
  não equivocação). Snapshots são JSON portátil reverificado
  entrada a entrada na importação -- snapshots forjados,
  adulterados, reordenados ou com entrada removida falham --
  e `check_common_view` compara dois snapshots, nomeando a
  primeira sequência divergente de um fork, enquanto visões
  compatíveis por prefixo passam. Ligado à rodada de
  compromissos do DKG atrás de um quadro opcional fornecido
  pelo chamador (sem quadro, o comportamento antigo byte a
  byte): o dealer posta antes de o envelope ser enviado, o
  receptor aceita um envelope de compromisso só quando ele
  confere com a entrada do quadro para o slot daquele dealer,
  uma entrada conflitante pré-postada aborta o broadcast e
  desqualifica sobre a evidência assinada, um compromisso não
  postado não é registrado e está ausente no prazo da fase, e
  um dealer de visão dividida é pego por todo detentor do
  quadro, não só por quem recebeu os dois envelopes; uma
  rodada honesta com quadro finaliza o DKG. Estendido no
  mesmo dia às rodadas de reclamação e resposta: quem reclama
  posta o slot `dkg_complaint:<complainer>:<dealer>` e o
  dealer posta `dkg_response:<dealer>:<complainer>` (só ids
  inteiros do roster, para os nomes de slot nunca colidirem)
  antes de o envelope ser enviado, o receptor aceita só
  envelope que confere com o quadro, envelope divergente é
  equivocação com o payload do quadro valendo como o primeiro
  visto, reclamação não postada não deve reparo e resposta
  não postada deixa a reclamação sem reparo no prazo,
  pré-postagem conflitante aborta só aquele broadcast
  (assinatura própria é equivocação, de outro autor é
  ocupação indevida; o resto do lote de reclamações/respostas
  ainda sai), e reclamações e respostas atrasadas mantêm o
  significado do prazo -- testes de visão dividida em
  reclamação e resposta mostram o quadro pegando o que o
  endereçado-a-todos aceitava, e uma rodada completa de
  reclamação mais reparo finaliza sobre o quadro. Os
  broadcasts de resharing foram postados no quadro na
  fatia seguinte, abaixo. Limites honestos: emulação em um
  processo, sem consenso,
  operador do quadro, disponibilidade, replicação ou prazos
  inventados -- o chamador sincroniza o quadro antes de
  entregar envelopes (postar antes de entregar), a retenção
  segue possível como ausência, o fork segue possível e só é
  detectável comparando snapshots entre operadores, payloads
  são públicos por desenho (nunca uma share privada), e um
  quadro real replicado, operado por partes que desconfiam
  umas das outras, é limite de implantação pós-v1.0. Resta:
  as decisões de divisão de taxas/A/faixa. 13 testes do
  quadro mais 13 testes de reclamação/resposta no quadro.
- Fase 2 quadro de avisos para o resharing (2026-12-16):
  as rodadas de broadcast do resharing agora postam no
  mesmo quadro, atrás de um quadro opcional fornecido pelo
  chamador no `ReshareOperator` (sem quadro, o
  comportamento antigo byte a byte; um quadro fornecido
  precisa vincular este roster com contexto igual ao id da
  sessão de resharing, que já vincula tier, oracle set,
  epoch, chave do grupo e as verification shares antigas
  fixadas, ou a construção recusa). O dealer posta o slot
  `reshare_commitment:<dealer>`, quem reclama posta
  `reshare_complaint:<complainer>:<dealer>` e o dealer posta
  `reshare_response:<dealer>:<complainer>` (só ids inteiros
  do roster, e o prefixo `reshare_` não pode colidir com os
  slots do DKG nem num quadro reutilizado) antes de o
  envelope ser enviado; a rodada privada `reshare_share`
  nunca é postada. A aceitação espelha o DKG: o receptor
  aceita só envelope que confere com o quadro, entrada
  ausente é não-postado e não é registrada (reclamação não
  postada não deve reparo, resposta não postada deixa a
  reclamação sem reparo e o dealer desqualificado no
  finalize), entrada de outro autor desqualifica quem
  ocupou o slot, e envelope divergente é equivocação com o
  remetente desqualificado e o payload do quadro registrado
  como o primeiro visto pelo caminho de registro inalterado
  -- então um C0 não-identidade postado no quadro segue
  desqualificando como tentativa de mover a chave do grupo,
  reclamação falsa segue desqualificando quem reclamou, e
  subshares reveladas seguem contando para o limite de
  revelação de threshold-1. Pré-postagem conflitante aborta
  só aquele broadcast (assinatura própria é evidência de
  equivocação verificável só a partir do roster, de outro
  autor é ocupação indevida; o resto do lote de
  reclamações/respostas ainda sai, e as reclamações devidas
  são julgadas no snapshot do prazo, para a postagem não
  cancelar uma reclamação pendente no mesmo lote),
  repostagem idêntica é idempotente, e reclamações e
  respostas atrasadas mantêm o significado do prazo. Um
  resharing honesto completo sobre o quadro finaliza com a
  chave do grupo imóvel, e um dealer de visão dividida é
  pego por todo detentor do quadro. Limites honestos:
  emulação em um processo, sem consenso, operador do
  quadro, disponibilidade, replicação ou prazos inventados
  -- o chamador sincroniza o quadro antes de entregar
  envelopes (postar antes de entregar), a retenção segue
  possível como ausência no prazo da fase, o fork segue
  possível e só é detectável comparando snapshots entre
  operadores, payloads são públicos por desenho (nunca uma
  subshare privada), o `TierOperator` ainda não liga um
  quadro nem para o DKG nem para o resharing, e um quadro
  real replicado, operado por partes que desconfiam umas
  das outras, é limite de implantação pós-v1.0. Resta: as
  decisões de divisão de taxas/A/faixa. 14 testes novos de
  quadro no resharing.
- Fase 2 quadro de avisos ligado ao `TierOperator`
  (2026-12-16): fechando o limite registrado acima, o
  `TierOperator` agora aceita um `board_factory` opcional
  -- um callable do chamador `(roster, session_id) ->
  BulletinBoard | None` -- e o consulta exatamente uma vez
  por cerimônia viva que executa: o DKG da chave do tier no
  `__init__`, o DKG do nonce do evento no `begin_event` e
  o resharing no `begin_reshare`, com o roster fixado
  naquele momento e o id da sessão da cerimônia como
  contexto do quadro. Retornar None executa aquela
  cerimônia sem quadro, e o padrão `board_factory=None` é
  o comportamento antigo byte a byte. O chamador precisa
  dar a todos os operadores a mesma visão do quadro (um
  quadro compartilhado, ou visões mantidas sincronizadas) e
  sincronizá-lo antes de entregar envelopes (postar antes
  de entregar); operadores misturados com/sem quadro são
  uma falha de vivacidade, pois quem tem o quadro rejeita
  os broadcasts não postados do operador sem quadro. Uma
  factory que levanta exceção, retorna algo que não é um
  quadro, ou retorna um quadro vinculado ao roster/contexto
  errado é recusada como `TierOperatorError` (a exceção da
  própria factory encadeada, não mascarada) antes de
  qualquer coisa ser consumida -- um `begin_event` que
  falha não consome o event_id, um `begin_reshare` que
  falha não consome o epoch, e um `__init__` que falha não
  cria arquivo de estado -- então repetir com uma factory
  corrigida funciona; factory não-callable é recusada de
  imediato. Reconstruções mortas e inertes nunca consultam
  a factory: o DKG da chave reconstruído no caminho de
  restore, o DKG de nonce morto de um evento restaurado, e
  a reconstrução inerte do DKG da chave dentro de
  `apply_roster_rotation` não executam cerimônia alguma, o
  `TierOperator.restore(..., board_factory=...)` só guarda
  a factory para a próxima cerimônia viva, e a primeira
  cerimônia depois de uma rotação é consultada com o
  roster sucessor. Uma cerimônia de chave completa, um DKG
  de nonce de evento e um resharing sobre um quadro
  compartilhado por sessão finalizam com uma só chave
  pública do grupo, anúncios idênticos e a chave do grupo
  imóvel durante o refresh; no nível do tier, um
  compromisso não postado não é registrado e está ausente
  no prazo da fase, e um envelope de compromisso
  divergente é equivocação com o payload do quadro valendo
  como o primeiro visto. Limites honestos: emulação em um
  processo, o chamador sincroniza o quadro antes da
  entrega, a retenção segue possível como ausência, o fork
  só é detectável comparando snapshots entre operadores,
  os broadcasts de assinatura do anúncio e de atestação
  seguem endereçados a todos, não postados no quadro, e um
  quadro real replicado é limite de implantação pós-v1.0.
  Resta: as decisões de divisão de taxas/A/faixa. 6 testes
  novos de quadro no tier operator.
- Fase 2 quadro de avisos para assinatura do anúncio e
  atestação (2026-12-16): fechando o limite registrado
  acima, o `board_factory` agora também é consultado
  exatamente uma vez por tentativa de assinatura do anúncio
  (`open_announcement_signing`, assinante ou observador) e
  uma vez para a sessão de atestação (`open_attestation`),
  com o id daquela sessão como contexto do quadro --
  vinculando hash do anúncio, conjunto de assinantes e
  tentativa, ou hash do anúncio, resultado e conjunto de
  assinantes -- então os slots não colidem entre
  tentativas, eventos, resultados ou conjuntos de
  assinantes. Um assinante posta o slot
  `sign_commitment:<signer>`, depois
  `announcement_share:<signer>`, e a revelação da atestação
  posta `attest_share:<signer>` (só ids inteiros de
  assinante, para os nomes de slot não sofrerem injeção de
  separador), cada um antes de seu envelope ser entregue;
  só é postado material já transmitido em texto claro a
  todos os operadores -- os compromissos públicos de nonce
  de assinatura, a parcela de assinatura FROST do anúncio e
  a parcela de atestação z, cuja revelação a todos é o
  próprio passo do protocolo -- então postar é a mesma
  divulgação do envelope, e parcelas privadas nunca são
  postadas. A aceitação espelha o DKG: entrada ausente é
  não-postado e não é registrada (ausente na agregação),
  entrada de outro autor envenena o invasor de slot
  (squatter) e o envelope é ignorado, e um envelope
  divergente é equivocação com o remetente envenenado e o
  payload do quadro registrado como o primeiro visto pelo
  caminho de registro inalterado, então a agregação recusa
  em vez de escolher um vencedor. Um pré-post conflitante
  aborta só aquele broadcast (assinatura própria é prova de
  equivocação, de outro autor é invasão de slot; o resto da
  rodada ainda sai) com a tentativa/parcela de assinatura
  ou o vínculo de atestação seguindo consumidos ou
  queimados, como no broadcast de compromisso do DKG, e um
  re-post idêntico é idempotente, incluindo a reemissão do
  envelope idêntico de atestação. Uma factory que levanta
  exceção ou retorna um quadro errado é recusada antes de
  qualquer coisa ser consumida -- nenhum número de
  tentativa usado, nenhum vínculo de atestação registrado,
  nenhuma parcela de nonce queimada -- e retornar None (ou
  o padrão sem factory) mantém o comportamento endereçado a
  todos byte a byte. O restore nunca consulta a factory; o
  quadro da atestação não é persistido, então uma sessão
  restaurada julga sem quadro até o chamador reabrir o
  mesmo vínculo, o que consulta a factory uma vez para
  reanexar um quadro e re-posta a revelação idêntica antes
  de reemitir. Uma assinatura de anúncio e uma atestação
  completas sobre quadros compartilhados assinam e agregam
  com verificação. Limites honestos: emulação em um
  processo, o chamador sincroniza o quadro antes da
  entrega, a retenção segue possível como ausência (ausente
  na agregação; assinatura/atestação não têm prazos de fase
  aqui), o fork só é detectável comparando snapshots entre
  operadores, um slot de assinatura invadido mata aquela
  tentativa (repetir com nova tentativa) e um slot de
  atestação invadido mata a revelação daquele evento para o
  assinante invadido, operadores misturados com/sem quadro
  são uma falha de vivacidade, e um quadro real replicado é
  limite de implantação pós-v1.0. Resta: as decisões de
  divisão de taxas/A/faixa. 7 testes novos de quadro de
  assinatura/atestação.
- Fase 2 sincronização de visão do quadro de avisos por
  troca de snapshots (2026-12-16): toda rodada de quadro
  acima pressupunha que o chamador mantém a visão de
  quadro de cada operador sincronizada antes da entrega,
  sem um jeito seguro de fazer isso;
  `BulletinBoard.sync_from` é esse passo. O chamador
  entrega a um quadro atrasado o snapshot de um par (dados
  JSON simples, como cruzariam entre operadores) e cada
  entrada recebida é reverificada a partir do roster
  fixado -- a checagem completa de importação de snapshot:
  vínculo de roster/contexto, participação do autor,
  unicidade de slot write-once, sequência contígua, cadeia
  de hashes e cada assinatura -- antes de qualquer
  mudança, então um snapshot do roster ou contexto errado,
  ou com entrada forjada, adulterada ou removida, é
  recusado por inteiro e nunca aplicado parcialmente. O
  quadro então avança (fast-forward) só quando suas
  entradas são um prefixo exato das do par, anexando o
  sufixo verificado; um snapshot idêntico é um no-op
  idempotente (`already_current`) e um snapshot de prefixo
  mais curto é um no-op que nunca faz o quadro local
  retroceder (`peer_behind`), com o relatório nomeando o
  estado, as entradas adicionadas e a cabeça resultante,
  para o chamador que sincroniza antes da entrega saber
  contra qual estado está julgando os envelopes. Um
  snapshot em fork é recusado com o quadro local inalterado
  e prova assinada anexada (`ForkError`: a sequência
  divergente e as duas entradas assinadas que a reivindicam
  após o mesmo predecessor, também carregadas por
  `check_common_view`), verificável só a partir do roster
  fixado por `verify_fork`; históricos divergentes nunca
  são mesclados e nenhum vencedor é escolhido, e uma
  extensão honesta ainda sincroniza depois de um fork
  recusado. Um slot do sufixo não pode colidir com um slot
  local -- o snapshot do par passou pela unicidade de
  slots em todo o seu histórico e as entradas locais são
  um prefixo exato dele -- e o sufixo ainda é checado antes
  de aplicar, então uma colisão forjada seria recusada por
  inteiro. Limites honestos: emulação em um processo, a
  sincronização é troca de snapshots dirigida pelo
  chamador, não replicação, consenso ou disponibilidade --
  um par ainda pode reter entradas ou reter o próprio fork
  por completo, a retenção segue possível como ausência, e
  um fork só é detectável quando snapshots são de fato
  comparados (uma tentativa de sincronização contra um
  snapshot em fork o expõe como prova); um quadro real
  replicado é limite de implantação pós-v1.0. Resta: as
  decisões de divisão de taxas/A/faixa. 9 testes novos de
  sincronização de quadro.
- Fase 2 busca de snapshot do quadro pelo socket carrier
  (2026-12-16): a sincronização de visão acima ainda
  deixava a troca de snapshots em si para o chamador
  carregar snapshots na mão;
  `prototype/oracle/board_socket.py` é essa busca sobre
  bytes TCP reais. `BoardSnapshotNode` serve um
  `BulletinBoard` somente leitura numa porta loopback,
  reutilizando o enquadramento, os prazos de frame inteiro,
  o bind só-loopback e o teto de conexões do socket
  carrier; o único pedido respondido é exatamente
  `{"v": 1, "request": "board_snapshot"}` (conjunto de
  campos estrito), qualquer outro -- um pedido em forma de
  escrita incluído -- recebe um frame de recusa e
  enquadramento malformado fecha a conexão, então nenhum
  pedido pode postar, alterar ou fazer retroceder o quadro
  servido. A resposta carrega `board.snapshot()` num único
  frame com teto; um snapshot que excederia `MAX_FRAME` é
  respondido `snapshot_too_large` nomeando a contagem de
  entradas e a cabeça em vez de truncar (um snapshot
  parcial falharia na verificação, um prefixo servido
  pareceria uma visão honesta mais curta), com
  sincronização em pedaços/paginada como o limite nomeado
  que levantaria isso, não implementada. `fetch_snapshot`
  valida a resposta estritamente (conjunto de campos,
  versão, estado) e levanta erro em snapshot grande demais,
  recusa, lixo, timeout ou par inalcançável;
  `sync_board_from` é busca mais `sync_from`, então toda
  garantia acima vale inalterada -- roster/contexto errado
  recusado por inteiro, fast-forward só num prefixo exato,
  visões idêntica e de par atrasado são no-op sem
  retrocesso, um par em fork levanta `ForkError` com prova
  verificável e o quadro local inalterado, e uma extensão
  honesta ainda sincroniza depois de um fork recusado.
  Limites honestos: só loopback, sem TLS (payloads do
  quadro são públicos por desenho, mas quem buscou qual
  quadro e quando fica visível no fio), o teto de tamanho
  de um frame sem paginação, e um par ainda pode reter o
  próprio snapshot (a ausência mantém o significado
  existente), servir uma visão velha ou servir um fork --
  o fork aparece como prova na sincronização, a retenção
  segue como ausência; isto não é replicação, consenso ou
  disponibilidade, e um quadro real replicado é limite de
  implantação pós-v1.0. Resta: as decisões de divisão de
  taxas/A/faixa. 11 testes novos de socket de quadro.
- Fase 2 busca paginada de snapshot do quadro
  (2026-12-16): o teto de um frame acima significava que
  um quadro cujo snapshot passasse de `MAX_FRAME` não
  sincronizava pelo socket de jeito nenhum, com
  sincronização em pedaços/paginada como o limite nomeado;
  `board_socket.py` agora pagina. O anúncio
  `snapshot_too_large` (contagem de entradas e cabeça) é o
  vínculo: o cliente pede páginas com exatamente
  `{"v": 1, "request": "board_snapshot_page", "head": ...,
  "entries": ..., "start": ...}` (conjunto de campos
  estrito, bool/float recusados, formas de escrita
  recusadas como antes, então nenhum pedido pode postar,
  alterar ou fazer retroceder o quadro servido), e cada
  resposta carrega quantas entradas inteiras couberem num
  frame, empacotadas pelos tamanhos serializados reais e
  nunca dividindo uma entrada; uma única entrada que não
  cabe num frame é recusada pelo nome
  (`entry_too_large`, inalcançável sob os tetos de
  payload/frame de produção) em vez de truncar ou entrar
  em laço. As páginas são fixadas na cabeça e no total
  anunciados: o nó serve só enquanto as primeiras
  `entries` entradas ainda terminam naquela cabeça e nunca
  além desse prefixo, então entradas anexadas honestamente
  no meio da busca não mudam o resultado -- a busca
  devolve o snapshot anunciado e a próxima busca vê a
  cabeça mais nova --, enquanto cabeça/total que não
  nomeia prefixo nenhum do quadro servido é recusado
  `board_changed` e a busca inteira falha para o chamador
  tentar de novo, nunca devolvendo uma mistura de dois
  estados. `fetch_snapshot` vincula as páginas entre si
  antes de devolver qualquer coisa: cabeça/total batendo
  com o anúncio em toda página, roster/contexto sem
  mudar, cada página começando exatamente onde a anterior
  terminou (páginas duplicadas, sobrepostas, faltantes,
  fora de faixa e sem progresso recusadas), números de
  sequência contíguos, cada entrada encadeando na
  predecessora e a entrada final com hash igual à cabeça
  anunciada; páginas misturadas de um fork, página retida
  ou recusada, ou par fechando no meio da busca fazem a
  busca inteira falhar com o quadro local inalterado, e a
  remontagem é limitada (`MAX_SNAPSHOT_BYTES`, conferido
  contra o total anunciado antes da primeira página) sob
  o timeout de busca inteira do chamador. O dict
  remontado é exatamente o que o caminho de um frame
  devolve, então `sync_from` o reverifica inteiro antes
  de aplicar qualquer coisa -- nenhuma página é aplicada
  sozinha, e quadros pequenos mantêm a troca original de
  um frame byte a byte. Limites honestos: só loopback,
  sem TLS (payloads públicos por desenho, metadados da
  busca e tamanho do quadro visíveis), um par ainda pode
  reter uma página (a busca falha inteira, a ausência
  mantém o significado), servir um prefixo fixado velho
  ou um fork (aparecendo como prova na sincronização), e
  um par velho demais para responder pedidos de página
  ainda não sincroniza snapshot grande demais; isto não é
  replicação, consenso ou disponibilidade, e um quadro
  real replicado é limite de implantação pós-v1.0. Resta:
  as decisões de divisão de taxas/A/faixa. 9 testes novos
  de paginação de socket de quadro.
- Fase 2 material de decisão para os parâmetros abertos
  da pool (2026-12-16): os únicos itens nomeados que
  restam da Fase 2 são as decisões do dono sobre divisão
  de taxas/A/faixa (mais a parte do LP dentro da divisão
  e a pausa de swaps no breaker), e esta rodada os
  quantifica em vez de decidi-los, enquanto as rolagens
  WP6 na cadeia esperam o vencimento de 2026-12-22.
  `simulate.py` ganha uma seção de grade de decisão depois
  do shoot-out da AMM, com todos os números calculados e a
  monotonicidade afirmada (A maior: slippage normal menor,
  extração tóxica maior, menos USD restante; faixa CL mais
  larga: slippage maior, preenchimento máximo um pouco
  maior; divisões conservam 100%). Na mesma pool de US$ 1M
  com oráculo 1.08, cada desenho isolado: A da stableswap
  em {25, 50, 100, 250, 500, 1000} precifica o slippage de
  EUR 10k/100k/250k e uma venda tóxica de EUR 400,000
  (A=100 extrai $425,499 do valor de oráculo de $432,000 e
  deixa $74,501; A=1000 extrai $431,274 e deixa $68,726);
  faixa CL em {5, 10, 25, 50, 100} bp precifica o
  slippage de EUR 10k/100k, o fluxo unilateral máximo
  absorvível (463,079 a 465,272 EUR — a capacidade quase
  não se move, concentração compra preço, não tamanho) e a
  tolerância a erro do oráculo contra a parada de
  divergência do cruzado de 0.5% (50 bp) (uma faixa igual
  ao erro esgota na borda; 25 bp é metade da banda de
  parada, 100 bp deixa a parada disparar dentro da
  faixa); e as divisões de taxas 100/0/0, 70/20/10,
  50/30/20, 50/50/0 (LP/seguro/protocolo) com volume anual
  de swaps de 10x/50x/200x o TVL de US$ 1M dão o APR do LP
  e os anos para a parte do seguro vinda só da taxa de
  swap atingir a meta de 5% do suprimento com suprimento
  de US$ 1M (em 50x, 70/20/10: 1.75% de APR do LP,
  $5,000/ano para o seguro, 10.00 anos isolado; 100/0/0
  nunca), mais a metade sem destinação de mint/redeem
  (5 bp de cada mint e de cada redeem; $10,000/ano com
  $10,000,000 de mints mais $10,000,000 de redeems).
  Novos `DECISIONS_PENDING.md` +
  `DECISIONS_PENDING.pt-BR.md` apresentam o que já está
  decidido (AMM híbrida, taxa de swap de 5 bp, 50% das
  taxas de mint/redeem para o seguro, divisão da taxa de
  rolagem de 1 bp), as três decisões abertas com tabelas
  copiadas da saída da grade, as referências da the stableswap design (A
  alto 500-10,000 justo perto do peg com queda brusca, A
  baixo 10-100 gradual; parte de admin da Stableswap-NG
  fixada no código em 50% das taxas de negociação), uma
  recomendação rotulada para cada uma (A=100, faixa de
  25 bp, divisão 70/20/10 e pausar swaps até uma
  recentragem de nível de estresse durante um breaker) e
  o que acontece se nenhuma for decidida: a gênese da pool
  continua com parâmetros fornecidos por quem chama, sem
  padrões no código, nada trava até o lançamento da pool
  da Fase 2, WP6 não é afetado. Nenhum padrão foi
  acrescentado em lugar nenhum e nenhuma decisão foi
  tomada. Limites honestos: desenhos isolados, não a
  divisão de reservas da híbrida; uma taxa de oráculo e
  uma forma de fluxo tóxico; cenários de volume, não
  previsões; APR do LP bruto de perdas tóxicas e custos
  de recentragem. Resta: as decisões de divisão de
  taxas/A/faixa, agora com material quantificado diante do
  dono. `simulate.py` sai com 0; suítes
  amm/bound_amm/composed passam (18 + 15 + 10 testes).

- Fase 2 cotas de LP para a AMM híbrida (2026-12-16): o
  limite nomeado "cotas de LP e depósito/saque ainda não
  existem" se fecha em `prototype/amm.py`, enquanto as
  rolagens WP6 na cadeia esperam o vencimento de
  2026-12-22 e as decisões de divisão de taxas/A/faixa
  continuam quantificadas e não decididas em
  `DECISIONS_PENDING.pt-BR.md`. As reservas de gênese
  cunham cotas de gênese -- piso do valor total da pool de
  gênese em centavos da moeda de cotação à taxa do
  oráculo, racional exato -- para o `genesis_lp_holder`
  opcional, ou travadas/sem dono mas contadas em
  `total_shares` quando nenhum é nomeado, de modo que
  depósitos posteriores são precificados com justiça e
  ninguém pode sacá-las (a camada bound não nomeia
  titular, então as cotas de gênese de uma pool bound
  ficam travadas; depósito/saque ainda não são expostos
  pelas camadas bound/router). `deposit(holder, base,
  quote)` aloca cada moeda entre as subpools CL e
  stableswap em proporção à participação atual de cada
  subpool no valor total da pool à taxa do oráculo (perna
  CL com piso, poeira de arredondamento para a
  stableswap, pernas somando exatamente o depósito) e
  cunha cotas proporcionais ao valor adicionado sobre o
  valor da pool antes do depósito, com piso; um depósito
  poeira de zero cotas é recusado por inteiro, assim como
  qualquer depósito cuja posição CL ampliada sairia da
  faixa ou deixaria um lado da stableswap não positivo,
  sem mutar nada. `withdraw(holder, shares)` queima as
  cotas e paga a fatia proporcional das reservas de cada
  subpool, com piso por subpool por moeda; titular
  desconhecido, saque acima do saldo e pagamentos poeira
  são recusados por inteiro. Depósito/saque são entradas
  do diário encadeadas por hash com conjuntos exatos de
  campos, a entrada de gênese registra
  `genesis_lp_holder` (nulo quando travadas) e
  `genesis_shares`, e a repetição em `from_dict`
  recalcula cada alocação, cunhagem e pagamento, de modo
  que valores forjados falham ao carregar mesmo com
  hashes recalculados; um diário anterior às cotas de LP,
  sem o campo de gênese, não carrega mais (forma estrita
  do escritor). Limites honestos: emulação em um processo,
  sem rollup/token/fundos reais; os saldos de taxas ficam
  sem destinação na pool e o saque nunca paga taxas,
  porque a divisão entre destinatários das taxas é a
  decisão aberta do dono; sem fechamento de pool nem saída
  total do último LP (um saque que drena um lado da
  stableswap ou esvazia a pool CL é recusado por inteiro);
  cotas de gênese travadas quando nenhum titular é
  nomeado; a regra de alocação do depósito é política de
  emulação, não regra do whitepaper. Resta: as decisões de
  divisão de taxas/A/faixa, e expor depósito/saque pelas
  camadas bound/router. 19 novos testes de LP; suítes
  amm/amm_lp/bound_amm/composed/router passam
  (18 + 19 + 15 + 10 + 12 + 12 + 14 = 100 testes) e
  `simulate.py` sai com 0.
- Fase 2 depósito/saque de LP pela AMM bound
  (2026-12-16): o limite nomeado "depósito/saque ainda não
  expostos pelas camadas bound/router" se fecha na camada
  bound, enquanto as rolagens WP6 na cadeia esperam o
  vencimento de 2026-12-22 e as decisões de divisão de
  taxas/A/faixa continuam com o dono. A camada bound é
  onde as transições de LP vivem coerentemente: ela é dona
  da pool e já registra no diário cada transição da pool
  (gênese, recentragem, swap), o mesmo lugar onde vivem a
  abertura da pool e a recentragem. `open()` aceita um
  `genesis_lp_holder` opcional (padrão nenhum: as cotas de
  gênese ficam travadas/sem dono exatamente como antes,
  então os chamadores existentes -- router, composed --
  não mudam nada; um titular inválido é recusado na
  pré-checagem antes do registro, sem queimar a rodada), a
  entrada de gênese bound agora registra o titular (nulo
  quando travadas) e `genesis_shares`, e
  `deposit(holder, base, quote)` / `withdraw(holder,
  shares)` delegam à pool sem alteração, espelham a
  entrada da pool no diário bound (os dois diários ficam
  1:1, com `pool_journal_seq` nomeando a entrada da pool
  consumida) e retornam um resultado nomeando essa
  entrada; recusas levantam `BoundAmmError`, não mutam
  nada e não registram nada, porque nenhuma rodada é
  apresentada. A precificação do depósito usa o último
  centro registrado, a única taxa que a camada tem; o
  saque paga a fatia proporcional das reservas e nunca
  taxas, que ficam sem destinação aguardando a decisão de
  divisão de taxas; fechamento de pool / saída total do
  último LP continua não desenhado e é recusado por
  inteiro. O comportamento no breaker é decidido
  explicitamente, não em silêncio: se os swaps pausam
  durante um breaker continua sendo a questão não decidida
  do dono e os swaps continuam no último centro
  registrado, então nenhuma pausa de LP é inventada
  também -- esta camada não guarda estado de breaker,
  recusar o saque prenderia as reservas do LP atrás
  exatamente do evento que torna a saída importante, e um
  depósito só adiciona reservas precificadas no mesmo
  centro em que os swaps negociam; se o dono pausar os
  swaps depois, se as transições de LP pausam junto faz
  parte dessa decisão. O router deliberadamente não expõe
  depósito/saque: ele roteia swaps entre a pool e o
  backstop de cunhagem/resgate, e uma transição de LP não
  tem rota para escolher, pernas de cofre nem rodadas para
  registrar, então uma entrada no router seria um segundo
  registro de evidência da mesma transição; transições de
  LP na pool bound entre swaps roteados já são
  contabilizadas pela repetição de prefixo de diário do
  router, que reconstrói a pool no momento da cotação de
  cada swap (agora coberto por teste). A repetição em
  `from_dict` recalcula cada alocação, cunhagem e
  pagamento a partir das entradas registradas, de modo que
  valores de LP forjados, titular/cotas de gênese
  forjados ou um `pool_journal_seq` forjado falham ao
  carregar mesmo com hashes recalculados; um diário bound
  anterior a esta exposição, cuja entrada de gênese não
  tem os campos de titular/cotas, não carrega mais (forma
  estrita do escritor). Limites honestos: emulação em um
  processo, sem rollup/token/fundos reais; taxas sem
  destinação, sem fechamento de pool, gênese travada
  quando nenhum titular é nomeado; o keeper composed
  ainda não expõe transições de LP -- ele registra cada
  transição de subsistema por fatia, então um
  depósito/saque bound dentro de um sistema composed
  falharia na repetição dele, fazendo da exposição de LP
  no composed uma fatia posterior própria, não um desvio.
  Resta: as decisões de divisão de taxas/A/faixa, e a
  exposição de LP no composed. 21 novos testes de LP
  bound; suítes amm/amm_lp/bound_amm/bound_amm_lp passam
  (18 + 19 + 15 + 21 = 73 testes), suítes
  router/composed/composed_router/engine passam
  (54 testes), e `simulate.py` sai com 0.
- Parâmetros da pool da Fase 2 decididos pelo conselho
  (2026-12-16): o dono do projeto delegou as decisões de
  divisão de taxas/A/faixa ao conselho (risco, economia,
  custo do usuário, adversarial) sobre a grade do
  DECISIONS_PENDING.md, revisando só o resultado; o
  registro é a seção 7 do DECISIONS.md. Resultados:
  stableswap **A = 50** (a recomendação da grade, A = 100,
  derrubada por 3 a 1 -- a perna reserva só negocia em
  estados estressados e desbalanceados, onde A = 100 paga
  US$ 5.305 a mais a um vendedor tóxico de EUR 400 mil;
  dissenso do custo do usuário registrado), faixa CL de
  **25 bp** (unanimidade; a justificativa da margem até a
  parada aposentada por comparar grandezas diferentes),
  divisão de taxas **70/30/0 LP/seguro/protocolo até o
  fundo de seguro atingir a meta de 5% ou existir um
  orçamento de protocolo nomeado** (síntese dos votos
  70/20/10, 70/30/0 e divisão por risco; dissensos
  registrados). Implementado junto com a decisão: padrões
  de gênese em `amm.py` / `bound_amm.py` / `composed.py`
  (termos explícitos continuam valendo, os registros
  guardam os valores usados), `fee_split_balances`
  alocando as taxas de swap acumuladas com soma exata
  (poeira de recentragem fora), e
  `unallocated_split_sats` no `insurance.py` alocando a
  metade sem destinação de mint/redeem na mesma divisão
  via `amm.split_fee_amount`, formatos de evidência
  inalterados. A alocação é só contabilidade de direitos:
  nenhum pagamento de direito está desenhado, o saque
  nunca paga taxas, e o direito do seguro na pool não é
  roteado ao keeper de seguro. A pergunta da pausa de
  swaps no breaker não foi delegada e continua aberta; a
  divisão de reservas entre as sub-pools continua sendo
  termo de quem chama e reabre A/faixa com evidência do
  caminho composto. Resta: exposição de LP no composed, a
  regra do breaker e a divisão de reservas. 8 novos
  testes de parâmetros da pool; suítes
  amm/amm_lp/bound_amm/bound_amm_lp/router/composed/
  composed_router/insurance/pool_params passam
  (134 testes) e `simulate.py` sai com 0.
- Fase 2 depósito/saque de LP pelo keeper composto
  (2026-12-16): o limite nomeado "exposição de LP no
  composed" fecha, enquanto as rolagens on-chain do WP6
  aguardam o vencimento de 2026-12-22. O `open_pool`
  ganha o repasse opcional de `genesis_lp_holder`
  (padrão nenhum: as cotas de gênese continuam
  travadas/sem dono exatamente como antes; um titular
  inválido é recusado antes de registrar ou anotar,
  então nenhuma rodada é queimada) e a entrada
  `pool_open` do composed agora registra o titular e
  `genesis_shares`; `deposit_pool(titular, base, quote)`
  / `withdraw_pool(titular, cotas)` delegam à camada
  bound sem mudanças, devolvem o resultado dela e são
  registrados aqui por fatia (entradas `pool_deposit` /
  `pool_withdraw` nomeando `bound_journal_seq`, as
  entradas e os valores principais, com todas as outras
  fatias de sub-diário vazias), com os acessores de LP
  espelhados (`pool_genesis_lp_holder`,
  `pool_total_shares`, `pool_locked_shares`,
  `pool_lp_holders`, `pool_lp_shares`). Recusas -- sem
  pool composta, pool não aberta, titular/valores
  inválidos, titular desconhecido ou saque acima do
  saldo -- levantam `ComposedError` e não alteram nem
  registram nada. O saque paga a fatia proporcional das
  reservas e nunca taxas: a divisão decidida de 70/30/0
  aloca os saldos de taxas como direitos, mas nenhum
  pagamento de direito está desenhado e nenhum é
  inventado aqui; nenhuma trava de LP no breaker é
  inventada tampouco, pelas razões declaradas da camada
  bound, e a pergunta da pausa de swaps no breaker
  continua do dono do projeto, não delegada. O router
  continua deliberadamente sem expor transições de LP
  (nenhuma rota para escolher; uma entrada no router
  duplicaria o registro de evidência). A repetição do
  `from_dict` exige que as fatias de LP cubram o diário
  bound exatamente e que cada entrada/valor registrado
  recalcule a partir da fatia bound que ele declara
  (cujo carregador recalcula alocação, emissão e
  pagamento), então valores de LP forjados ou
  titular/cotas de gênese forjados não carregam mesmo
  com hashes recalculados, e uma transição de LP feita
  por uma referência retida à pool, desviando da
  composição, não carrega; um diário composto anterior
  a esta exposição, cuja entrada `pool_open` não tem os
  campos de titular/cotas, não carrega mais (forma
  estrita do escritor). Limites honestos: emulação em
  um processo, sem rollup/token/dinheiro real; direitos
  sobre taxas alocados, nunca pagos; sem fechamento da
  pool / saída total do último LP; gênese travada
  quando nenhum titular é nomeado. Resta: a decisão da
  pausa de swaps no breaker (do dono, não delegada), a
  divisão de reservas entre as sub-pools e as rolagens
  on-chain do WP6 no vencimento de 2026-12-22. 9 novos
  testes de LP no composed; suítes
  amm/amm_lp/bound_amm/bound_amm_lp/router/composed/
  composed_router/insurance/pool_params/composed_lp
  passam (18 + 19 + 15 + 21 + 14 + 10 + 12 + 17 + 8 +
  9 = 143 testes) e `simulate.py` sai com 0.

- Parâmetros da pool da Fase 2 revistos (2026-12-16, no
  mesmo dia): por ordem do dono de repensar os números do
  conselho do zero, um segundo conselho (risco, economia
  LP/seguro, custo do usuário, adversarial) os reexaminou
  com evidência da pool composta e centro velho
  (`simulate.py` "Pool re-examination"; registro na seção
  8 do DECISIONS.md, substituindo a seção 7). A faixa é o
  botão da seleção adversa — o lucro tóxico esperado cai
  cerca de metade a cada dobra, e o A quase não move o
  fluxo composto — e 25 bp sangrava mais no limite
  superior anualizado de LVR (3,13% do TVL/ano com lag de
  centro de 15 minutos, EUR/USD vol 8%) do que toda a
  pilha bruta de taxas a volume 50x (2,50%). Padrões de
  gênese revistos para par major: **A = 25**, faixa CL de
  **50 bp escalada pela volatilidade do par na gênese**
  (clamp(25, 50*(vol/8%)², 200) bp, A = 10 acima de 11%
  de vol; `amm.genesis_params_for_volatility`, registrada
  como termo de gênese, nunca migrando numa pool viva),
  divisão de taxas **80/20/0 LP/seguro/protocolo até a
  meta do fundo** (o fundo já é financiado pela renda
  decidida; 80/20 atrasa a meta ~3,4 meses no cenário-base
  e sobe o APR do LP de 2,45% para 2,80%). Dissensos e os
  exageros conhecidos do limite de LVR (taxas do atacante,
  spread zero, recentragem grátis, lag de centro não
  medido) estão registrados na seção 8. Resta: a decisão
  da pausa de swaps no breaker (do dono, não delegada), a
  divisão de reservas entre as sub-pools, a especificação
  de cadência/latência do amm_rate, o desenho do pagamento
  dos direitos e as rolagens on-chain do WP6 no
  vencimento de 2026-12-22.
- Unwatch do auto-roll da Fase 2 (2026-12-16): o limite
  honesto nomeado "não há unwatch" fecha, enquanto as
  rolagens on-chain do WP6 aguardam o vencimento de
  2026-12-22. `AutoRollKeeper.unwatch(vault_id)` remove
  uma linhagem atualmente observada e registra a remoção
  no diário com cadeia de hashes como watch/step (raiz,
  geração, a flag de vencimento descartada como
  `due_before`, moeda/valor de emissão/P0/vencimento, o
  status do cofre no engine e os comprimentos dos
  diários do engine/booking); cofres desconhecidos, não
  observados ou com id não-string são recusados sem
  registrar nem alterar nada. Funciona esteja o cofre
  ainda aberto ou não (resgatado/liquidado, ou rolado
  desviando do keeper), então uma observação presa
  (stranded) pode ser limpa; os registros de cofre do
  engine persistem com status e termos, então o unwatch
  exige que o registro exista e registra esse status.
  Dar unwatch num cofre vencido (due) descarta a flag --
  ele não vai rolar automaticamente, responsabilidade de
  quem chama, sem cadência ou política inventada -- e
  depois do unwatch `step`/`is_due` recusam o cofre como
  não observado, enquanto observar de novo o mesmo cofre
  ainda aberto começa uma linhagem nova na geração 0 com
  raiz = vault_id (a pré-checagem de colisão de sucessor
  continua recusando um nome de sucessor derivado que
  uma linhagem anterior ou um cofre estranho já tomou,
  antes do registro, sem queimar a rodada). A repetição
  do `from_dict` recalcula a entrada de unwatch a partir
  do estado da linhagem e do prefixo do engine nos
  comprimentos registrados, então raiz/geração/flag/
  status/termos forjados não carregam mesmo com hashes
  recalculados, um unwatch armazenado de cofre não
  observado falha, os comprimentos seguem monotônicos
  pelas checagens de piso existentes, e diários
  anteriores ao unwatch (só watch/step) carregam sem
  mudanças. O keeper composto expõe
  `unwatch(vault_id)` delegando ao keeper de auto-roll e
  registrando por fatia como o watch (raiz, geração,
  `due_before`, `vault_status` registrados e
  recalculados a partir da fatia de auto-roll; recusas
  levantam `ComposedError` sem alterar nem registrar
  nada): depois do unwatch uma rolagem manual composta
  do cofre volta a ser permitida, a limpeza
  resgatar-observado-e-depois-unwatch funciona, e uma
  entrada de unwatch composta forjada ou um unwatch
  feito por uma referência retida ao auto-roll não
  carrega. Limites honestos: emulação em um processo,
  sem rollup/token/dinheiro real; desviar do keeper
  ainda prende a observação até o unwatch, e uma flag de
  vencimento descartada significa sem rolagem automática
  até observar de novo e uma checagem nova. Resta: a
  decisão da pausa de swaps no breaker (do dono, não
  delegada), a divisão de reservas entre as sub-pools e
  as rolagens on-chain do WP6 no vencimento de
  2026-12-22. 14 novos testes (9 de autoroll + 5 de
  composed); suítes
  autoroll/composed/composed_router/composed_forwards/
  composed_lp/insurance/engine passam (24 + 15 + 12 +
  12 + 9 + 17 + 18 = 107 testes) e `simulate.py` sai
  com 0.

- Divisão de reservas de gênese da Fase 2 decidida
  (2026-12-16): fecha o gatilho de reabertura nº 1 da
  seção 8 do DECISIONS.md — a divisão de reservas entre
  as sub-pools, até aqui um termo de gênese fornecido
  por quem chama, sem padrão, enquanto as rolagens
  on-chain do WP6 esperam o vencimento de 2026-12-22.
  Quantificado antes (`simulate.py` "Reserve-split
  sweep", critérios fixados antes do voto: custo normal
  do usuário vs o backstop de 20 bp, LVR do LP, cauda
  de EUR 400k com mint pausado, capacidade CL,
  simplicidade): nos termos decididos (A = 25, faixa
  50 bp, US$ 1M de TVL, oráculo 1.08, taxa 5 bp),
  varrer a fatia CL de 10–80% move o custo de EUR 100k
  de 30.24 → 11.72 bp, o bound anualizado de LVR (vol
  8%, lag do centro de 15 minutos) de 0.308% → 2.495%
  do TVL/ano, a saída legítima de EUR 400k de 396.5 →
  32.9 bp e o lucro do atacante a erro de centro de
  500 bp de US$ 4,470 → US$ 20,180, toda coluna
  monótona. 40% é a primeira fatia varrida que vence o
  backstop em EUR 100k (18.42 bp; 30% já perde, com
  22.89 bp); 80% quebra a cobertura de taxas do LP no
  bound (2.495% contra os 2.00% da fatia de taxas do LP
  a 50x de volume). O conselho (risco, economia
  LP/seguro, custo do usuário, adversarial) decidiu
  **CL 50% / stableswap 50%** das reservas de gênese
  por moeda, 2-1-1 (economia e adversarial por 50% — o
  joelho das duas curvas, EUR 100k a 15.74 bp e bound de
  LVR de 1.561%, e a divisão sobre a qual a evidência
  da seção 8 foi precificada; risco dissentindo por
  40%, custo do usuário por 60%, ambos registrados com
  suas condições de reteste na seção 9 do DECISIONS.md).
  Implementado só em `amm.py`:
  `GENESIS_CL_RESERVE_SHARE_PERCENT = 50` e
  `genesis_reserves(total_base, total_quote,
  cl_share_percent=50)` retornando os quatro valores
  das sub-pools (perna CL com piso por moeda, resto
  exato na stableswap, somas exatas; validações
  estritas — totais inteiros positivos, fatia inteira
  em [1, 99] com 0/100 recusados porque cada um zeraria
  uma sub-pool, piso que zera uma perna recusado por
  inteiro). Construtor, formato do journal e pools
  existentes intactos, e uma divisão explícita de quem
  chama continua valendo e replayando como si mesma (o
  journal registra os quatro valores, não a fatia).
  `bound_amm.py`, `composed.py` e `router.py`
  deliberadamente não tocados: o open de bound/composed
  já recebe os quatro valores como termos explícitos
  registrados no journal, então quem chama os calcula
  com o helper — um pass-through duplicaria o helper e
  mudaria o formato da evidência sem informação nova; o
  router não tem gênese. A linha velha do header de
  `amm.py` dizendo que o keeper composto ainda não
  expõe LP é corrigida na mesma mudança. Limites
  honestos: os limites de modelo da seção 8 continuam
  (spread externo zero, capital do atacante ilimitado,
  recentragem grátis, lag do centro não medido, volume
  fixo enquanto o preço piora); um tamanho de pool, uma
  taxa, uma forma de cauda, interação com
  deriva/depósito/recentragem não simulada; uma escolha
  de robustez num joelho, não um ótimo medido. Resta: a
  decisão da pausa de swaps no breaker (do dono, não
  delegada — não tocada aqui), o desenho do pagamento
  das reivindicações, a especificação de
  cadência/latência do amm_rate e as rolagens on-chain
  do WP6 no vencimento de 2026-12-22. 9 novos testes de
  parâmetros de pool; suítes amm/amm_lp/bound_amm/
  bound_amm_lp/router/composed/composed_router/
  composed_lp/pool_params/insurance passam (18 + 19 +
  15 + 21 + 14 + 15 + 12 + 9 + 18 + 17 = 158 testes) e
  `simulate.py` sai com 0.


- TWAP de 5 minutos do amm_rate da Fase 2 (2026-12-16):
  o centro da pool agora atesta a janela que a seção 5
  do whitepaper já especificava — "Settlement and roll
  prices use the 1-hour TWAP; the AMM re-centring uses
  a 5-minute TWAP" — em vez de pegar emprestada a
  janela de liquidação. O `attestation_v2.py` ganha
  `AMM_RATE_WINDOW_SECONDS = 300` e a regra de janela
  passa a ser por propósito: o propósito `amm_rate`
  exige exatamente 300s, em calma ou estresse (uma
  rodada amm_rate de 3600s ou 900s é recusada com uma
  falha nomeando a regra dos 5 minutos), enquanto
  liquidação / roll_check / mint mantêm a regra de
  3600s em calma / 900s em estresse sem mudança; o
  breaker continua exigindo o nível de estresse (6 de
  7) para o amm_rate. O `build_round_v2` aceita uma
  seleção de 300s (preço e janela continuam vindo
  juntos da seleção, sem desencontro rótulo/preço), e
  o `stress_twap.select_amm_rate` produz uma a partir
  das amostras por minuto — janela de 5 minutos
  completa mais recente, todo minuto presente, série
  malformada ou com buraco recusa em vez de encurtar.
  No registro, o limite de frescor de 600s mais metade
  da janela limita a idade do ponto médio do centro a
  750s. Mudança estrita de forma só para o amm_rate: um
  registro feito sob a regra velha de 3600/900 agora
  falharia na reavaliação do replay; não existe journal
  de AMM vinculada persistido no repositório. Limites
  honestos: com que frequência o recentre é chamado
  (cadência) e quem paga o keeper continuam não
  especificados — nenhum SLA de cadência inventado — e
  a decisão da pausa de swaps no breaker (do dono, não
  delegada) não é tocada. 9 novos testes (4 de janela
  de atestação, 3 do produtor, 2 de registro na AMM
  vinculada); suítes attestation_v2/booking/
  stress_twap/bound_amm/bound_amm_lp/router/composed/
  composed_router/composed_lp/composed_forwards/
  engine/insurance/autoroll/pool_params passam (23 +
  13 + 23 + 17 + 21 + 14 + 15 + 12 + 9 + 12 + 18 + 17
  + 24 + 18 = 236 testes) e `simulate.py` sai com 0.
- Pagamento do claim de taxas do LP da Fase 2 no nível
  da pool (2026-12-16): o limite nomeado "desenho do
  pagamento das reivindicações" fecha para a fatia do
  LP, enquanto as rolagens on-chain do WP6 aguardam o
  vencimento de 2026-12-22. Só mecanismo de
  contabilidade, nenhuma economia nova: a divisão
  80/20/0 continua a seção 8 do DECISIONS.md, e o valor
  acumulado por swap é o incremento da alocação
  acumulada do LP, então a alocação acumulada exata é
  preservada. Só em `amm.py`, a fatia do LP acumula
  pro-rata às cotas existentes em cada swap por um
  acumulador fee-per-share por moeda (10^18 centavos
  escalados por cota; denominador total_shares, então a
  porção da gênese travada não acumula para ninguém e
  fica presa no saldo de taxas, espelhando as cotas
  travadas). Depósito e saque primeiro liquidam o
  accrual pendente num saldo liquidado por titular,
  depois ajustam a dívida de recompensa (reward debt)
  pela mudança de cotas (o resto sub-centavo carrega na
  dívida), então quem deposita tarde não ganha nada das
  taxas passadas e quem saca todas as cotas mantém o
  claim acumulado. `claim_lp_fees(holder)` paga
  liquidado-mais-pendente em espécie por moeda, zera o
  claim, reduz os saldos de taxas exatamente pelo
  pagamento (fatias de seguro/protocolo e poeira de
  recentragem intocadas) e registra uma entrada
  `claim_lp_fees` (titular, pagamentos, cotas do
  titular/total, saldos de taxas depois); titular
  desconhecido ou claim total zero recusa por inteiro,
  sem alterar nem registrar nada, assim como um segundo
  claim depois do pagamento. `lp_claimable(holder)` e
  `fee_claim_balances` (lp_paid / lp_outstanding /
  seguro e protocolo em aberto) são as visões de
  leitura; `fee_split_balances` mantém a semântica de
  alocação acumulada. Conservação por moeda em todo
  momento: saldo de taxas = poeira sem destinação +
  seguro + protocolo + alocação do LP - LP pago. O
  replay do `from_dict` reexecuta cada claim e compara
  a entrada recalculada exatamente, então um pagamento
  forjado falha mesmo com hashes recalculados; journals
  sem entradas de claim carregam sem mudanças. Limites
  honestos: só no nível da pool -- a exposição pelo
  bound_amm/composed/router é uma fatia nomeada
  posterior, então as taxas de LP de uma pool composta
  ainda não podem ser reivindicadas pelo keeper; o
  pagamento do seguro/protocolo continua sem desenho e
  essas fatias ficam em aberto; a porção travada e a
  poeira do acumulador ficam no LP em aberto; emulação
  em um processo, sem rollup/token/dinheiro real.
  Resta: a decisão da pausa de swaps no breaker (do
  dono, não delegada -- não tocada aqui), a cadência de
  recentragem do amm_rate e quem paga o keeper, o
  pagamento do seguro/protocolo mais a exposição do
  claim no bound/composed e as rolagens on-chain do WP6
  no vencimento de 2026-12-22. 14 novos testes de claim;
  suítes amm/amm_lp/amm_claims/bound_amm/bound_amm_lp/
  router/composed/composed_lp/composed_router/
  composed_forwards/insurance/pool_params passam (18 +
  19 + 14 + 17 + 21 + 14 + 15 + 9 + 12 + 12 + 17 + 18
  = 186 testes) e `simulate.py` sai com 0.
- Exposição do claim de taxas do LP da Fase 2 pelo
  bound/composed (2026-12-16): a fatia nomeada seguinte
  fecha -- um claim dentro de um sistema bound ou
  composto não é mais um bypass que falha no replay. O
  `bound_amm.py` ganha `claim_lp_fees(holder)`, delegando
  à pool sem mudanças exatamente como depósito/saque: a
  entrada da pool é espelhada no journal bound como uma
  entrada `claim_lp_fees` (campos da pool mais
  `pool_journal_seq`, os journals continuam 1:1), as
  recusas (titular desconhecido, claim zero, segundo
  claim, pool não aberta) levantam `BoundAmmError` sem
  alterar nem registrar nada, e `lp_claimable` /
  `fee_claim_balances` são as visões de leitura; o replay
  reexecuta cada claim, então um pagamento forjado falha
  mesmo com hashes recalculados. O `composed.py` ganha
  `claim_pool_lp_fees(holder)` (nomeado junto de
  deposit_pool/withdraw_pool), registrado por fatia como
  uma entrada `pool_claim_lp_fees` cujo titular,
  pagamentos e contagens de cotas precisam recalcular a
  partir da fatia bound, com os acessores
  `pool_lp_claimable` / `pool_fee_claim_balances`; um
  claim feito contornando o keeper por uma referência
  retida à pool falha na carga do composed, como os
  bypasses de depósito/saque já falhavam. O router
  deliberadamente continua sem expor transição de LP nem
  claim (nenhuma rota para escolher, nenhuma perna de
  cofre, nenhuma rodada para registrar; uma entrada no
  router duplicaria a evidência), e um claim na pool
  bound entre swaps roteados é contabilizado pelo replay
  de prefixo do journal dele, agora provado por teste.
  Nenhum gate de breaker é inventado para o claim, pelo
  raciocínio do saque: ele só paga taxas já acumuladas,
  então recusá-lo prenderia taxas ganhas; se os claims
  pausam com os swaps continua parte da decisão não
  decidida do dono sobre a pausa de swaps. Limites
  honestos: o pagamento do seguro/protocolo continua sem
  desenho e essas fatias ficam em aberto; a porção da
  gênese travada e a poeira do acumulador ficam no LP em
  aberto; emulação em um processo, sem
  rollup/token/dinheiro real. Resta: a decisão da pausa
  de swaps no breaker (do dono, não delegada -- não
  tocada aqui), a cadência de recentragem do amm_rate e
  quem paga o keeper, o pagamento do seguro/protocolo e
  as rolagens on-chain do WP6 no vencimento de
  2026-12-22. 14 novos testes de claim (8 bound, 6
  composed); suítes amm/amm_claims/amm_lp/bound_amm/
  bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/
  pool_params passam (18 + 14 + 19 + 17 + 29 + 14 + 15 +
  15 + 12 + 12 + 17 + 18 = 200 testes) e `simulate.py`
  sai com 0.
- Pagamento do claim de taxas do seguro da Fase 2
  (2026-12-16): a fatia de seguro da divisão decidida
  80/20/0 (DECISIONS.md seção 8) agora é paga,
  espelhando o claim do LP, enquanto as rolagens WP6 na
  cadeia esperam o vencimento de 2026-12-22. Nenhuma
  economia nova: o `claim_insurance_fees()` do `amm.py`
  paga a alocação de seguro em aberto -- seguro acumulado
  da divisão menos seguro já pago, por moeda -- em
  espécie (centavos de cada moeda SAT), reduzindo os
  saldos de taxas exatamente pelo pagamento (fatia do LP,
  fatia do protocolo e poeira de recentragem intactas),
  registrado como uma entrada `claim_insurance_fees` com
  os pagamentos, a alocação acumulada de seguro da qual
  foram calculados e os saldos de taxas posteriores, que
  o replay recalcula exatamente, então um pagamento
  forjado falha mesmo com hashes recalculados. Zero em
  aberto recusa inteiro, sem alterar nem registrar nada,
  assim como um segundo claim até novas taxas de swap
  acumularem (o arredondamento da divisão dá o resto ao
  seguro, então até 1 centavo de taxa acumulada gera
  alocação de seguro positiva). Quem chama não recebe
  nada -- o pagamento é para o fundo de seguro, então
  nenhuma autorização de quem chama é inventada nem
  necessária. O `fee_claim_balances` ganha
  `insurance_paid`, e `insurance_outstanding` vira
  alocação menos pago (mudança deliberada de formato; o
  único teste de formato exato foi atualizado);
  conservação por moeda: saldo de taxas = poeira +
  alocação de seguro - seguro pago + alocação do
  protocolo + alocação do LP - LP pago. Journals sem a
  entrada carregam sem mudanças. O `bound_amm.py` expõe
  `claim_insurance_fees()` delegando sem mudanças e
  espelhando a entrada da pool 1:1 (`pool_journal_seq`),
  com `insurance_claimable` como visão de leitura;
  recusas zero/não aberta levantam `BoundAmmError` sem
  alterar nem registrar nada. O `composed.py` expõe
  `claim_pool_insurance_fees()` registrado por fatia como
  uma entrada `pool_claim_insurance_fees` nomeando
  `bound_journal_seq`, pagamentos e alocações
  recalculados a partir da fatia bound, com
  `pool_insurance_claimable`; um claim em bypass por uma
  referência retida à pool falha na carga do composed. O
  router deliberadamente não o expõe (nenhuma rota para
  escolher, mesmo raciocínio do claim do LP), e nenhum
  gate de breaker é inventado (recusar prenderia taxas
  do fundo; a pausa de swaps continua a decisão 4 não
  decidida do dono). Limites honestos: o pagamento sai
  da pool em espécie para a custódia do fundo de seguro
  -- convertê-lo para, ou creditá-lo no, fundo por moeda
  denominado em sats do `insurance.py` não está
  desenhado (as unidades diferem, nenhum preço é
  inventado) e continua uma fatia nomeada posterior; a
  fatia do protocolo é 0% decidida, então não existe
  mecanismo de claim do protocolo (ele sempre recusaria)
  e o pagamento de um orçamento de protocolo não zero é
  uma fatia posterior; quem dispara o claim em produção
  (cadência e pagamento do keeper) não está especificado,
  como o keeper de recentragem; emulação em um processo,
  sem rollup/token/dinheiro real. Resta: a decisão da
  pausa de swaps no breaker (do dono, não delegada), a
  cadência de recentragem do amm_rate e quem paga o
  keeper, o crédito/conversão do pagamento do seguro no
  fundo em sats, o pagamento do protocolo se um orçamento
  não zero for decidido, a cadência/pagamento do keeper
  do claim de seguro e as rolagens on-chain do WP6 no
  vencimento de 2026-12-22. 20 novos testes de claim
  (9 pool, 5 bound, 6 composed); suítes amm/amm_claims/
  amm_lp/bound_amm/bound_amm_lp/router/composed/
  composed_lp/composed_router/composed_forwards/
  insurance/pool_params passam (18 + 23 + 19 + 17 + 34 +
  14 + 15 + 21 + 12 + 12 + 17 + 18 = 220 testes) e
  `simulate.py` sai com 0. README conferido: menciona a
  divisão de taxas só pela linha do DECISIONS.md, não
  está desatualizado.

- Crédito em espécie do seguro da Fase 2 (2026-12-16): a
  metade de crédito do pagamento do seguro agora está
  desenhada sem inventar nenhum preço nem conversão,
  enquanto as rolagens WP6 na cadeia esperam o vencimento
  de 2026-12-22. O `insurance.py` ganha um livro-razão em
  espécie em centavos por moeda, segregado do fundo em
  sats (`credit_in_kind`, `in_kind_cents` /
  `in_kind_credited_cents`): um crédito eleva saldo e
  total creditado exatamente pelo valor, nenhum saldo em
  sats se move, e o saldo em espécie nunca conta para
  `fund_sats`, cobertura ou a meta de 5% e não pode ser
  sacado via draw (só crédito até uma política de
  conversão/gasto ser decidida). Créditos zero, negativos,
  malformados (bool incluído) e de moeda desconhecida
  recusam inteiros, sem alterar nem registrar nada; os
  créditos são registrados como entradas `in_kind_credit`
  que o replay recalcula, então um valor/saldo forjado
  falha mesmo com hashes recalculados, e journals sem a
  entrada carregam sem mudanças. O
  `claim_pool_insurance_fees()` do `composed.py` agora
  credita cada pagamento positivo por moeda no livro
  daquela moeda atomicamente na mesma fatia do journal
  composto (moedas da pool pré-validadas contra o fundo,
  para o crédito não falhar depois do pagamento; um lado
  zero não credita nem registra nada), gravando
  `base/quote_in_kind_credited_cents` iguais aos
  pagamentos; o replay exige que os créditos da fatia do
  seguro sejam iguais aos pagamentos por moeda na ordem
  base/quote, então um crédito forjado ou em bypass falha
  na carga do composed mesmo com todos os hashes
  recalculados, enquanto o formato exato legado anterior
  ao crédito (sem campos de crédito, fatia do seguro
  vazia) continua carregando sem mudanças. Um
  `credit_in_kind` isolado registra o ato como o `draw()`
  e não inventa autorização nem prova de origem; só o
  caminho composto amarra um crédito ao seu pagamento da
  pool. Limites honestos: converter centavos em espécie
  para sats, gastar ou sacar contra eles e contá-los para
  cobertura/meta continuam não desenhados (cada um precisa
  de um preço ou de uma política que ninguém decidiu); a
  fatia do protocolo continua 0% decidida, sem mecanismo
  de claim; quem dispara o claim em produção (cadência e
  pagamento do keeper) não está especificado; emulação em
  um processo, sem rollup/token/dinheiro real. Resta: a
  decisão da pausa de swaps no breaker (do dono, não
  delegada), a cadência de recentragem do amm_rate e quem
  paga o keeper, a política de conversão/gasto em espécie,
  o pagamento do protocolo se um orçamento não zero for
  decidido, a cadência/pagamento do keeper do claim de
  seguro e as rolagens on-chain do WP6 no vencimento de
  2026-12-22. 8 novos testes (5 insurance, 3 composed; 1
  teste composto de claim existente atualizado para a
  fatia de crédito); suítes amm/amm_claims/amm_lp/
  bound_amm/bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/pool_params
  passam (18 + 23 + 19 + 17 + 34 + 14 + 15 + 24 + 12 + 12
  + 22 + 18 = 228 testes) e `simulate.py` sai com 0.

- Saque em espécie do seguro da Fase 2 (2026-12-16): a
  metade de gasto do livro-razão em espécie agora está
  desenhada para o único caso que não precisa de preço
  -- um shortfall denominado em centavos da mesma moeda
  -- enquanto as rolagens WP6 na cadeia esperam o
  vencimento de 2026-12-22. O
  `draw_in_kind(currency, amount_cents)` do
  `insurance.py` é o espelho em espécie do `draw()`:
  debita exatamente o valor do saldo em espécie daquela
  moeda (`in_kind_drawn_cents`, total sacado; creditado
  == saldo + sacado por moeda), nenhum saldo em sats,
  cobertura ou meta de 5% se move, e diferente do
  `draw()` nunca paga parcialmente -- saques zero,
  negativos, malformados (bool incluído), de moeda
  desconhecida e acima do saldo recusam inteiros, sem
  alterar nem registrar nada (nenhum registro de
  descoberto/haircut em espécie é inventado). Os saques
  são registrados como entradas `in_kind_draw` que o
  replay recalcula, então um valor/saldo forjado --
  incluindo um saque acima do saldo com saldos
  consistentes -- falha mesmo com hashes recalculados, e
  journals sem a entrada carregam sem mudanças. O
  `composed.py` expõe `draw_in_kind` registrado por
  fatia nomeando a entrada do seguro, exatamente como o
  `draw`; o replay exige que a fatia bata, então um
  saque em bypass direto no objeto do seguro falha na
  carga do composed. Como o `draw()`, registra o ato e
  não inventa autorização nem prova de shortfall.
  Limites honestos: converter centavos em espécie para
  sats e contá-los para cobertura/meta continuam não
  desenhados (cada um precisa de um preço ou de uma
  política que ninguém decidiu); a fatia do protocolo
  continua 0% decidida, sem mecanismo de claim; quem
  dispara o claim em produção (cadência e pagamento do
  keeper) não está especificado; emulação em um
  processo, sem rollup/token/dinheiro real. Resta: a
  decisão da pausa de swaps no breaker (do dono, não
  delegada), a cadência de recentragem do amm_rate e
  quem paga o keeper, a política de conversão/contagem
  em espécie para cobertura, o pagamento do protocolo
  se um orçamento não zero for decidido, a
  cadência/pagamento do keeper do claim de seguro e as
  rolagens on-chain do WP6 no vencimento de 2026-12-22.
  7 novos testes (4 insurance, 3 composed); suítes
  amm/amm_claims/amm_lp/bound_amm/bound_amm_lp/router/
  composed/composed_lp/composed_router/
  composed_forwards/insurance/pool_params passam (18 +
  23 + 19 + 17 + 34 + 14 + 15 + 27 + 12 + 12 + 26 + 18
  = 235 testes) e `simulate.py` sai com 0.


- Claim do seguro da metade sem destinação da Fase 2
  (2026-12-16): a fatia do seguro da metade sem
  destinação das taxas de mint/redeem -- decidida
  80/20/0 (DECISIONS.md seção 8), mas até agora só
  contabilidade -- agora pode ser reivindicada para o
  próprio fundo, enquanto as rolagens WP6 na cadeia
  esperam o vencimento de 2026-12-22. O destinatário é
  o fundo e a unidade é sats dos dois lados, então
  nenhum preço, política ou autorização de quem chama
  é inventado (quem chama não recebe nada, como no
  `claim_insurance_fees` da pool). O
  `claim_unallocated_insurance(currency)` do
  `insurance.py` move exatamente a fatia em aberto: a
  divisão decidida (`amm.split_fee_amount`, 20% mais o
  resto de arredondamento) da metade sem destinação
  acumulada já creditada (`unallocated_credited_sats`,
  derivada pelo replay dos roteamentos de mint/redeem,
  então journals antigos carregam sem mudanças) menos
  o total já reivindicado
  (`unallocated_insurance_claimed_sats`); um claim
  depois de mais taxas paga só o incremento, o saldo
  sem destinação cai e o fundo sobe nos mesmos sats, e
  o `unallocated_split_sats` agora reporta a alocação
  em aberto somando exatamente o saldo sem destinação
  (idêntico ao de antes enquanto nada é reivindicado).
  Claims de moeda desconhecida e com nada a reivindicar
  (sem taxas ainda, ou um segundo claim sem taxas
  novas) recusam inteiros, sem alterar nem registrar
  nada. Os claims são registrados como entradas
  `unallocated_insurance_claim` que o replay recalcula,
  então um valor/saldo forjado -- e um claim gravado
  quando nada há a reivindicar -- falha mesmo com
  hashes recalculados. O `composed.py` expõe
  `claim_unallocated_insurance` registrado por fatia
  como o `draw`/`draw_in_kind` (além dos acessores
  `unallocated_insurance_claimable_sats` e
  `keeper_claimable_sats`), então um claim em bypass
  direto no objeto do seguro falha na carga do
  composed. O claim não trava na meta de 5%: ele só
  move uma fatia já alocada, e reabrir a divisão na
  meta (seção 8) é governança. Limites honestos: a
  fatia do LP da metade sem destinação continua sem
  pagamento -- o destinatário para fluxo que nunca
  usou a pool continua a objeção em aberto; a fatia do
  protocolo continua 0% decidida, sem mecanismo; quem
  dispara o claim em produção (cadência e pagamento do
  keeper) não está especificado; emulação em um
  processo, sem rollup/token/dinheiro real. Resta: a
  decisão da pausa de swaps no breaker (do dono, não
  delegada), a cadência de recentragem do amm_rate e
  quem paga o keeper, a fatia do LP da metade sem
  destinação, a política de conversão/contagem em
  espécie para cobertura, o pagamento do protocolo se
  um orçamento não zero for decidido, a
  cadência/pagamento do keeper do claim de seguro e as
  rolagens on-chain do WP6 no vencimento de
  2026-12-22. 11 novos testes (7 insurance,
  4 composed); suítes amm/amm_claims/amm_lp/
  bound_amm/bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/
  pool_params passam (18 + 23 + 19 + 17 + 34 + 14 + 19
  + 27 + 12 + 12 + 33 + 18 = 246 testes) e o
  `simulate.py` sai com 0.

- Claim da taxa de rolagem do keeper da Fase 2
  (2026-12-16): o resto do keeper da taxa de rolagem de
  protocolo decidida de 1 bp (DECISIONS.md seção 5,
  piso de 50% para o fundo / resto para o keeper que
  executou) -- até agora só accrual
  (`keeper_claimable_sats` crescia e nunca se movia) --
  agora pode ser reivindicado para fora do accrual,
  enquanto as rolagens WP6 na cadeia esperam o
  vencimento de 2026-12-22. Nenhuma economia nova e
  nenhuma identidade, autorização, cadência ou política
  de pagamento inventada: o
  `claim_keeper_fees(currency)` do `insurance.py` move
  exatamente todo o resto acumulado daquela moeda para
  o livro-razão acumulado `keeper_paid_sats` (o
  reivindicável cai a zero, creditado == reivindicável
  + pago por moeda, conservação exata;
  `keeper_credited_sats` é derivado pelo replay dos
  roteamentos `roll_carry`, então journals antigos
  carregam sem mudanças), quem chama não recebe nada e
  não existe argumento de valor, então nenhum claim
  parcial é desenhado -- como no
  `claim_unallocated_insurance`, o claim só move sats
  já alocados pela divisão decidida. Claims de moeda
  desconhecida e com nada a reivindicar (nenhuma
  rolagem cobrada ainda, ou um segundo claim sem nova
  taxa de rolagem) recusam inteiros, sem alterar nem
  registrar nada; um claim depois de mais rolagens
  cobradas paga só o incremento novo. Os claims são
  registrados como entradas `keeper_fee_claim` que o
  replay recalcula, então um valor/saldo forjado -- e
  um claim gravado quando nada há a reivindicar --
  falha mesmo com hashes recalculados. O `composed.py`
  expõe `claim_keeper_fees` registrado por fatia como
  o `draw` (além do acessor `keeper_paid_sats`), então
  um claim em bypass direto no objeto do seguro falha
  na carga do composed. Limites honestos: o accrual é
  agrupado por moeda e a identidade do keeper que
  executou não é registrada por rolagem, então o
  livro-razão de pagos é coletivo -- atribuí-lo a
  keepers individuais, quem pode disparar o claim e em
  que cadência continuam não especificados e nada aqui
  os inventa; a fatia do LP da metade sem destinação
  continua sem pagamento (objeção em aberto) e a fatia
  do protocolo continua 0% decidida, sem mecanismo;
  emulação em um processo, sem rollup/token/dinheiro
  real. Resta: a decisão da pausa de swaps no breaker
  (do dono, não delegada), a cadência de recentragem do
  amm_rate e quem paga o keeper, a
  atribuição/autorização/cadência por keeper individual
  deste claim, a fatia do LP da metade sem destinação,
  a política de conversão/contagem em espécie para
  cobertura, o pagamento do protocolo se um orçamento
  não zero for decidido, a cadência/pagamento do keeper
  do claim de seguro e as rolagens on-chain do WP6 no
  vencimento de 2026-12-22. 9 novos testes
  (6 insurance, 3 composed); suítes amm/amm_claims/
  amm_lp/bound_amm/bound_amm_lp/router/composed/
  composed_lp/composed_router/composed_forwards/
  insurance/pool_params passam (18 + 23 + 19 + 17 + 34
  + 14 + 22 + 27 + 12 + 12 + 39 + 18 = 255 testes) e o
  `simulate.py` sai com 0.

- Claim da taxa de estabilidade do hedge provider da
  Fase 2 (2026-12-16): o resto do hedge provider da
  taxa de estabilidade paga (piso de 20% para o fundo de
  seguro daquela moeda / resto para o hedge provider)
  -- até agora só accrual (`hp_claimable_sats` crescia
  na liquidação do redeem e nunca se movia) -- agora
  pode ser reivindicado para fora do accrual, enquanto
  as rolagens WP6 na cadeia esperam o vencimento de
  2026-12-22. Nenhuma economia nova e nenhuma
  identidade, autorização, cadência ou política de
  pagamento inventada: o `claim_hp_fees(currency)` do
  `insurance.py` move exatamente todo o resto acumulado
  daquela moeda para o livro-razão acumulado
  `hp_paid_sats` (o reivindicável cai a zero, creditado
  == reivindicável + pago por moeda, conservação exata;
  `hp_credited_sats` é derivado pelo replay dos
  roteamentos de redeem, então journals antigos
  carregam sem mudanças), quem chama não recebe nada e
  não existe argumento de valor, então nenhum claim
  parcial é desenhado -- como no `claim_keeper_fees`, o
  claim só move sats já alocados pela divisão decidida.
  Claims de moeda desconhecida e com nada a reivindicar
  (nenhuma liquidação de estabilidade ainda, ou um
  segundo claim sem nova liquidação) recusam inteiros,
  sem alterar nem registrar nada; um claim depois de
  mais liquidações de estabilidade paga só o incremento
  novo. Os claims são registrados como entradas
  `hp_fee_claim` que o replay recalcula, então um
  valor/saldo forjado -- e um claim gravado quando nada
  há a reivindicar -- falha mesmo com hashes
  recalculados. O `composed.py` expõe `claim_hp_fees`
  registrado por fatia como o `draw` (além do acessor
  `hp_paid_sats`), então um claim em bypass direto no
  objeto do seguro falha na carga do composed. Limites
  honestos: o accrual é agrupado por moeda e nenhuma
  identidade individual do hedge provider é registrada
  por cofre ou redeem, então o livro-razão de pagos é
  coletivo -- atribuí-lo a hedge providers individuais,
  quem pode disparar o claim e em que cadência
  continuam não especificados e nada aqui os inventa; a
  fatia do LP da metade sem destinação continua sem
  pagamento (objeção em aberto) e a fatia do protocolo
  continua 0% decidida, sem mecanismo; emulação em um
  processo, sem rollup/token/dinheiro real. Resta: a
  decisão da pausa de swaps no breaker (do dono, não
  delegada), a cadência de recentragem do amm_rate e
  quem paga o keeper, a
  atribuição/autorização/cadência por keeper individual
  do claim da taxa de rolagem, a
  atribuição/autorização/cadência por hedge provider
  individual deste claim, a fatia do LP da metade sem
  destinação, a política de conversão/contagem em
  espécie para cobertura, o pagamento do protocolo se
  um orçamento não zero for decidido, a
  cadência/pagamento do keeper do claim de seguro e as
  rolagens on-chain do WP6 no vencimento de 2026-12-22.
  9 novos testes (6 insurance, 3 composed); suítes
  amm/amm_claims/amm_lp/bound_amm/bound_amm_lp/router/
  composed/composed_lp/composed_router/
  composed_forwards/insurance/pool_params passam
  (18 + 23 + 19 + 17 + 34 + 14 + 25 + 27 + 12 + 12 + 45
  + 18 = 264 testes) e o `simulate.py` sai com 0.

- Claim da fatia do LP da metade sem destinação da
  Fase 2 (2026-12-16): a fatia do LP (80%) da metade
  sem destinação das taxas de mint/redeem (seção 8 do
  DECISIONS.md, 80/20/0 para as duas pilhas de taxas)
  -- até agora só contabilidade, enquanto a fatia do
  seguro já podia ser reivindicada para o fundo -- agora
  pode ser reivindicada para fora do accrual para um
  livro-razão coletivo de pagos, enquanto as rolagens
  WP6 na cadeia esperam o vencimento de 2026-12-22.
  Nenhuma economia nova e nenhuma atribuição
  individual, autorização, cadência ou política de
  pagamento inventada, e nada distribuído aos detentores
  da pool: o `claim_unallocated_lp(currency)` do
  `insurance.py` move exatamente toda a fatia do LP em
  aberto daquela moeda (a divisão decidida da metade
  sem destinação acumulada já creditada menos o total
  já pago) para o livro-razão acumulado
  `unallocated_lp_paid_sats` (o reivindicável cai a
  zero, alocação == reivindicável + pago por moeda,
  conservação exata; o total pago é derivado pelo
  replay, então journals antigos carregam sem
  mudanças), quem chama não recebe nada e não existe
  argumento de valor, então nenhum claim parcial é
  desenhado -- como no `claim_keeper_fees` e no
  `claim_hp_fees`, o claim só move sats já alocados
  pela divisão decidida. O `unallocated_split_sats`
  agora é a alocação em aberto nas duas fatias (lp e
  seguro cada um ainda reivindicável, protocolo 0),
  somando exatamente o saldo sem destinação qualquer
  que seja a ordem dos claims e idêntico antes de
  qualquer claim. Claims de moeda desconhecida e com
  nada a reivindicar (nenhuma taxa ainda, ou um segundo
  claim sem novas taxas) recusam inteiros, sem alterar
  nem registrar nada; um claim depois de mais taxas de
  mint/redeem paga só o incremento novo, e intercalar
  com o `claim_unallocated_insurance` em qualquer ordem
  conserva exatamente. Os claims são registrados como
  entradas `unallocated_lp_claim` que o replay
  recalcula, então um valor/alocação/saldo forjado -- e
  um claim gravado quando nada há a reivindicar --
  falha mesmo com hashes recalculados. O `composed.py`
  expõe `claim_unallocated_lp` registrado por fatia
  como o `draw` (além dos acessores
  `unallocated_lp_claimable_sats` e
  `unallocated_lp_paid_sats`), então um claim em bypass
  direto no objeto do seguro falha na carga do composed.
  Limites honestos: o accrual é agrupado por moeda e
  nenhum LP individual é registrado contra o fluxo de
  mint/redeem, então o livro-razão de pagos é coletivo
  -- atribuí-lo a LPs individuais (quais LPs, para fluxo
  que nunca usou a pool, continua a objeção em aberto
  registrada), quem pode disparar o claim e em que
  cadência continuam não especificados e nada aqui os
  inventa; a fatia do protocolo continua 0% decidida,
  sem mecanismo, a conversão/contagem em espécie
  continua sem desenho, decisão 4 intocada; emulação em
  um processo, sem rollup/token/dinheiro real. Resta: a
  decisão da pausa de swaps no breaker (do dono, não
  delegada), a cadência de recentragem do amm_rate e
  quem paga o keeper, a
  atribuição/autorização/cadência por keeper individual
  do claim da taxa de rolagem, a
  atribuição/autorização/cadência por hedge provider
  individual do claim de estabilidade, a
  atribuição/autorização/cadência por LP individual
  deste claim, a política de conversão/contagem em
  espécie para cobertura, o pagamento do protocolo se
  um orçamento não zero for decidido, a
  cadência/pagamento do keeper do claim de seguro e as
  rolagens on-chain do WP6 no vencimento de 2026-12-22.
  10 novos testes (7 insurance, 3 composed); suítes
  amm/amm_claims/amm_lp/bound_amm/bound_amm_lp/router/
  composed/composed_lp/composed_router/
  composed_forwards/insurance/pool_params passam
  (18 + 23 + 19 + 17 + 34 + 14 + 28 + 27 + 12 + 12 + 52
  + 18 = 274 testes) e o `simulate.py` sai com 0.

- Reporting de cobertura em espécie da Fase 2
  (2026-12-16): o livro-razão segregado de centavos em
  espécie (creditado e sacado só na mesma moeda) agora
  pode ser dimensionado contra a oferta, só como
  material de decisão, enquanto as rolagens on-chain do
  WP6 esperam o vencimento de 2026-12-22. O
  `in_kind_coverage_bps(currency)` do `insurance.py` é
  floor(centavos em espécie x 10000 / centavos de
  oferta daquela moeda) -- centavos contra centavos da
  mesma moeda, então nenhum preço é necessário e
  nenhum é inventado -- e o
  `coverage_bps_including_in_kind(currency,
  price_cents)` é a soma hipotética se o saldo em
  espécie contasse: floor((centavos do fundo àquele
  preço, pela conversão floor existente do
  `coverage_bps`, mais os centavos em espécie) x 10000
  / oferta), com o preço validado exatamente como no
  `coverage_bps` (inteiro positivo, bool rejeitado);
  os dois reportam None com oferta zero e levantam
  erro em moeda desconhecida/malformada, e o
  `composed.py` espelha os dois via `_report`
  (`ComposedError` em entrada inválida). Só reporting:
  nenhum dos acessores é usado por qualquer transição,
  claim, saque ou trava de meta, o próprio
  `coverage_bps` continua inalterado e excluindo o
  saldo em espécie, e o reporting não altera nem
  registra nada. Limites honestos: converter centavos
  em espécie em sats e se eles contam para
  cobertura/meta continuam política não decidida --
  este recorte não decide nenhuma das duas e não
  inventa preço nem conversão; decisão 4 intocada;
  emulação em um processo, sem rollup/token/dinheiro
  real. Resta: a decisão da pausa de swaps no breaker
  (do dono, não delegada), a cadência de recentragem
  do amm_rate e quem paga o keeper, a
  atribuição/autorização/cadência por keeper individual
  do claim da taxa de rolagem, a
  atribuição/autorização/cadência por hedge provider
  individual do claim de estabilidade, a
  atribuição/autorização/cadência por LP individual do
  claim da fatia do LP da metade sem destinação, a
  política de conversão/contagem em espécie em si, o
  pagamento do protocolo se um orçamento não zero for
  decidido, a cadência/pagamento do keeper do claim de
  seguro e as rolagens on-chain do WP6 no vencimento
  de 2026-12-22. 7 novos testes (5 insurance,
  2 composed); suítes amm/amm_claims/amm_lp/bound_amm/
  bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/
  pool_params passam (18 + 23 + 19 + 17 + 34 + 14 + 30
  + 27 + 12 + 12 + 57 + 18 = 281 testes) e o
  `simulate.py` sai com 0.

- Reporting dos totais creditados da Fase 2
  (2026-12-16): os totais acumulados creditados por
  trás dos mecanismos de claim -- derivados no replay
  para conservação, mas até agora legíveis só pelo dict
  bruto de `balances()` -- agora são acessores públicos
  só de reporting, enquanto as rolagens on-chain do
  WP6 esperam o vencimento de 2026-12-22. O
  `insurance.py` ganha `keeper_credited_sats(currency)`
  e `hp_credited_sats(currency)` (creditado ==
  reivindicável + pago por moeda, conservação exata,
  inalterados por um claim), `unallocated_credited_sats
  (currency)` (a metade sem destinação acumulada já
  creditada; creditado == saldo sem destinação +
  seguro reivindicado + LP pago) e
  `unallocated_insurance_claimed_sats(currency)` (a
  fatia de seguro acumulada reivindicada para dentro do
  fundo; alocação de seguro acumulada == reivindicável
  + reivindicado, espelhando o acessor de LP pago já
  existente); o `composed.py` espelha os quatro via
  `_report` (`ComposedError` em entrada inválida), e
  moeda desconhecida/malformada levanta erro exatamente
  como nos acessores vizinhos. Só reporting: nenhuma
  transição, claim, saque ou trava os usa, o reporting
  não altera nem registra nada, e nenhuma política,
  atribuição, cadência ou autorização é inventada ou
  implicada. Limites honestos inalterados: os totais
  são coletivos por moeda -- atribuição individual de
  keeper/hedge provider/LP, autorização e cadência dos
  claims, a política de conversão/contagem em espécie
  e o pagamento do protocolo continuam não
  decididos/não especificados; decisão 4 intocada;
  emulação em um processo, sem rollup/token/dinheiro
  real. Resta: a decisão da pausa de swaps no breaker
  (do dono, não delegada), a cadência de recentragem
  do amm_rate e quem paga o keeper, a
  atribuição/autorização/cadência por keeper individual
  do claim da taxa de rolagem, a
  atribuição/autorização/cadência por hedge provider
  individual do claim de estabilidade, a
  atribuição/autorização/cadência por LP individual do
  claim da fatia do LP da metade sem destinação, a
  política de conversão/contagem em espécie, o
  pagamento do protocolo se um orçamento não zero for
  decidido, a cadência/pagamento do keeper do claim de
  seguro e as rolagens on-chain do WP6 no vencimento
  de 2026-12-22. 7 novos testes (5 insurance,
  2 composed); suítes amm/amm_claims/amm_lp/bound_amm/
  bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/
  pool_params passam (18 + 23 + 19 + 17 + 34 + 14 + 32
  + 27 + 12 + 12 + 62 + 18 = 288 testes) e o
  `simulate.py` sai com 0.

- Reporting do histórico de shortfall do fundo da Fase 2
  (2026-12-16): o histórico acumulado de shortfall por
  trás do `draw_count` -- acompanhado por moeda, mas até
  agora legível só pelo dict bruto de `balances()` --
  agora são acessores públicos só de reporting,
  enquanto as rolagens on-chain do WP6 esperam o
  vencimento de 2026-12-22. O `insurance.py` ganha
  `drawn_sats(currency)` (a parte coberta acumulada dos
  shortfalls de `draw()`), `uncovered_sats(currency)`
  (a parte não coberta acumulada, o valor registrado do
  haircut pro-rata; drawn + uncovered == a soma de
  todos os shortfalls de `draw()` por moeda) e
  `stability_unpaid_sats(currency)` (o acumulado de
  payable menos pago registrado nas liquidações de
  redeem -- um candidato a shortfall, nunca sacado
  automaticamente, então registrá-lo não dispara saque
  nenhum); o `composed.py` espelha os três via
  `_report` (`ComposedError` em entrada inválida), e
  moeda desconhecida/malformada levanta erro exatamente
  como nos acessores vizinhos. Só reporting: nenhuma
  transição, claim, saque ou trava os usa, o reporting
  não altera nem registra nada, e nenhuma autorização,
  distribuição de haircut, cadência ou política é
  inventada ou implicada. Limites honestos inalterados:
  só o total não coberto é registrado -- a alocação
  pro-rata por holder não é calculada -- quem autoriza
  um saque e que evento prova um shortfall continuam
  questões de governança em aberto, e um shortfall de
  estabilidade não pago é registrado, não coletado de
  ninguém; decisão 4 intocada; emulação em um processo,
  sem rollup/token/dinheiro real. Resta: a decisão da
  pausa de swaps no breaker (do dono, não delegada), a
  cadência de recentragem do amm_rate e quem paga o
  keeper, a atribuição/autorização/cadência por keeper
  individual do claim da taxa de rolagem, a
  atribuição/autorização/cadência por hedge provider
  individual do claim de estabilidade, a
  atribuição/autorização/cadência por LP individual do
  claim da fatia do LP da metade sem destinação, a
  política de conversão/contagem em espécie, o
  pagamento do protocolo se um orçamento não zero for
  decidido, a cadência/pagamento do keeper do claim de
  seguro e as rolagens on-chain do WP6 no vencimento
  de 2026-12-22. 7 novos testes (5 insurance,
  2 composed); suítes amm/amm_claims/amm_lp/bound_amm/
  bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/
  pool_params passam (18 + 23 + 19 + 17 + 34 + 14 + 34
  + 27 + 12 + 12 + 67 + 18 = 295 testes) e o
  `simulate.py` sai com 0.

- Reporting da decomposição do LP outstanding da Fase 2
  (2026-12-16): o `lp_outstanding` misturava o que os
  holders conhecidos podem reivindicar com a porção
  travada do genesis (stranded) e o arredondamento do
  acumulador, e holders que saíram por completo somem
  do `lp_holders` enquanto o claim liquidado deles
  continua reivindicável, então a divisão não era
  auditável de fora; agora é, enquanto as rolagens
  on-chain do WP6 esperam o vencimento de 2026-12-22.
  O `amm.py` ganha `lp_claimable_total` (a soma do
  `lp_claimable` de todo holder conhecido pelo
  mecanismo de claim, holders que saíram incluídos) e
  `lp_unattributed` (o LP outstanding menos esse total:
  a porção travada do genesis mais o arredondamento do
  acumulador ainda não atribuído), então
  `lp_outstanding == lp_claimable_total +
  lp_unattributed` vale por moeda; o `bound_amm.py`
  espelha os dois e o `composed.py` expõe
  `pool_lp_claimable_total()` /
  `pool_lp_unattributed()`, com pool não aberto/sem
  pool recusando como nos acessores vizinhos. Só
  reporting: nenhuma transição, claim ou trava os usa,
  o reporting não altera nem registra nada, e nada
  redistribui ou varre o restante não atribuído.
  Limites honestos inalterados: a porção travada do
  genesis continua stranded como as shares travadas e
  nenhuma política para ela é decidida ou implicada, o
  arredondamento do acumulador ainda pode virar
  reivindicável conforme mais taxas acumulam, e a
  atribuição/autorização/cadência individual dos outros
  claims, a política de conversão/contagem em espécie
  e o pagamento do protocolo continuam não
  decididos/não especificados; decisão 4 intocada;
  emulação em um processo, sem rollup/token/dinheiro
  real. Resta: a decisão da pausa de swaps no breaker
  (do dono, não delegada), a cadência de recentragem do
  amm_rate e quem paga o keeper, a
  atribuição/autorização/cadência por keeper individual
  do claim da taxa de rolagem, a
  atribuição/autorização/cadência por hedge provider
  individual do claim de estabilidade, a
  atribuição/autorização/cadência por LP individual do
  claim da fatia do LP da metade sem destinação, a
  política de conversão/contagem em espécie, o
  pagamento do protocolo se um orçamento não zero for
  decidido, a cadência/pagamento do keeper do claim de
  seguro e as rolagens on-chain do WP6 no vencimento
  de 2026-12-22. 6 novos testes (4 amm_claims,
  1 bound_amm_lp, 1 composed_lp); suítes
  amm/amm_claims/amm_lp/bound_amm/bound_amm_lp/router/
  composed/composed_lp/composed_router/
  composed_forwards/insurance/pool_params passam
  (18 + 27 + 19 + 17 + 35 + 14 + 34 + 28 + 12 + 12 +
  67 + 18 = 301 testes) e o `simulate.py` sai com 0.

- Pausa de swaps no breaker da Fase 2 (2026-12-16): a
  decisão 4, delegada pelo dono ao conselho no mesmo
  dia, está decidida por 3-1 (risco dissentindo pela
  pausa da hora cheia) e implementada: enquanto um
  circuit breaker está ativo, os swaps pausam até o
  centro ser registrado no nível de estresse 6 de 7
  durante um breaker, retomando por no máximo a hora do
  breaker a partir desse registro
  (`bound_amm.BREAKER_CENTRE_MAX_AGE_SECONDS = 3600`);
  depósitos LP pausam pelo mesmo gate (shares
  precificadas num centro velho são um swap sintético),
  saque e as duas reivindicações de taxas nunca pausam
  (não precificam nada). Cotação/swap/depósito recebem o
  contexto do keeper `breaker_active`/`now`, registrado
  em cada entrada (bound, router, composed) e rejulgado
  no replay contra o registro do centro consumido; o
  router cota a perna da AMM sob o mesmo contexto,
  então uma pool pausada é a recusa registrada da AMM e
  a rejeição da pausa de mint do backstop é devolvida,
  nunca um retorno silencioso à pool pausada; entradas
  anteriores à decisão, sem o contexto, carregam
  inalteradas. Registro, votos e gatilhos de reabertura:
  DECISIONS.md seção 10. Limites honestos: o contexto é
  fornecido pelo keeper (um keeper que mente sobre o
  breaker registra uma mentira autoconsistente, o limite
  conhecido do livro de registros de policy, não trava
  L1), um TWAP de estresse num crash ainda pode
  registrar um centro defasado, e a cadência de
  recentragem/quem paga o keeper — agora carregando
  também a disponibilidade dos swaps durante breakers —
  continuam não especificados. Resta: a cadência de
  recentragem do amm_rate e quem paga o keeper, a
  atribuição/autorização/cadência individual dos claims
  de keeper/hedge provider/LP sem destinação, a política
  de conversão/contagem em espécie, o pagamento do
  protocolo se um orçamento não zero for decidido, a
  cadência/pagamento do keeper do claim de seguro e as
  rolagens on-chain do WP6 no vencimento de 2026-12-22.
  7 novos testes (5 bound_amm, 1 router, 1 composed_lp);
  suítes amm/amm_claims/amm_lp/bound_amm/bound_amm_lp/
  router/composed/composed_lp/composed_router/
  composed_forwards/insurance/pool_params passam
  (308 testes) e o `simulate.py` sai com 0.

- Atribuição individual de keeper da Fase 2
  (2026-12-16): o accrual agrupado da taxa de rolagem do
  keeper agora é atribuído por keeper que executou. A
  rolagem do `insurance.py` e a rolagem/step do
  `composed.py` recebem um `keeper_id` opcional (None
  não atribuído -- toda entrada de journal anterior à
  atribuição incluída, carregando inalterada -- ou uma
  string não vazia registrada exatamente como dada; bool,
  não-string, vazia ou só espaços recusa inteira antes
  de qualquer accrual, registro ou journal; num step de
  checagem a identidade é registrada e não usada, como a
  taxa), a entrada `roll_carry` a registra com o saldo do
  bucket depois, e o replay deriva buckets de
  creditado/reivindicável/pago por (moeda, keeper) que
  mais o não atribuído somam exatamente os totais
  coletivos. `claim_keeper_fees(currency,
  keeper_id=None)` reivindica um bucket inteiro para o
  seu livro-razão de pagos; não nomear keeper reivindica
  só o bucket não atribuído -- sem varredura coletiva do
  accrual atribuído, então o comportamento anterior à
  atribuição é preservado exatamente onde ele se
  aplicava e os testes existentes passam sem modificação.
  Quem chama não recebe nada, não existe argumento de
  valor, e os accessors por keeper
  (`keeper_*_sats_for`, `keeper_ids`) são espelhados pelo
  `composed.py` via `_report`; as entradas de
  rolagem/step/claim do composed registram a identidade
  e o replay a confere contra a fatia do insurance no
  mesmo formato (legado só contra legado), então uma
  identidade ou valor forjado falha mesmo com hashes
  recalculados e um claim em bypass falha no load do
  composed. Limites honestos: a identidade é uma
  afirmação não autenticada de quem chama -- quem pode
  disparar o claim de um keeper, o que prova a
  identidade e a cadência do claim continuam não
  especificados, e rolagens registradas sem identidade
  continuam não atribuídas. Resta: a cadência de
  recentragem do amm_rate e quem paga o keeper, a
  autorização/cadência do claim do keeper, a
  atribuição/autorização/cadência individual dos claims
  de hedge provider/LP sem destinação, a política de
  conversão/contagem em espécie, o pagamento do
  protocolo se um orçamento não zero for decidido, a
  cadência/pagamento do keeper do claim de seguro e as
  rolagens on-chain do WP6 no vencimento de 2026-12-22.
  10 novos testes (keeper_attribution); suítes
  insurance/composed/composed_lp/composed_router/
  composed_forwards/autoroll/keeper_attribution passam
  (188 testes) e o `simulate.py` sai com 0.

- Atribuição individual de hedge provider da Fase 2
  (2026-12-16): o accrual agrupado da taxa de
  estabilidade do hedge provider agora é atribuído por
  hedge provider. O redeem do `insurance.py` e o
  redeem/swap do `composed.py` recebem um `hp_id`
  opcional (None não atribuído -- toda entrada de
  journal anterior à atribuição incluída, carregando
  inalterada -- ou uma string não vazia registrada
  exatamente como dada; bool, não-string, vazia ou só
  espaços recusa inteira antes de qualquer accrual,
  registro ou journal; num swap a identidade é
  registrada e não usada quando nenhuma liquidação do
  backstop se aplica, como a taxa, e uma cotação não
  recebe nenhuma porque não liquida nada), a entrada
  `redeem` do insurance a registra com o saldo do bucket
  depois, e o replay deriva buckets de
  creditado/reivindicável/pago por (moeda, hedge
  provider) que mais o não atribuído somam exatamente os
  totais coletivos. `claim_hp_fees(currency,
  hp_id=None)` reivindica um bucket inteiro para o seu
  livro-razão de pagos; não nomear hedge provider
  reivindica só o bucket não atribuído -- sem varredura
  coletiva do accrual atribuído, então o comportamento
  anterior à atribuição é preservado exatamente onde ele
  se aplicava e os testes existentes passam sem
  modificação. Quem chama não recebe nada, não existe
  argumento de valor, e os accessors por hedge provider
  (`hp_*_sats_for`, `hp_ids`) são espelhados pelo
  `composed.py` via `_report`; as entradas de
  redeem/swap/claim do composed registram a identidade
  e o replay a confere contra a fatia do insurance no
  mesmo formato (legado só contra legado), então uma
  identidade ou valor forjado falha mesmo com hashes
  recalculados e um claim em bypass falha no load do
  composed. Limites honestos: a identidade é uma
  afirmação não autenticada de quem chama -- quem pode
  disparar o claim de um hedge provider, o que prova a
  identidade e a cadência do claim continuam não
  especificados, e liquidações registradas sem
  identidade continuam não atribuídas. Resta: a cadência
  de recentragem do amm_rate e quem paga o keeper, a
  autorização/cadência dos claims de keeper/hedge
  provider, a atribuição/autorização/cadência
  individual do claim de LP sem destinação, a política
  de conversão/contagem em espécie, o pagamento do
  protocolo se um orçamento não zero for decidido, a
  cadência/pagamento do keeper do claim de seguro e as
  rolagens on-chain do WP6 no vencimento de 2026-12-22.
  10 novos testes (hp_attribution);
  suítes insurance/composed/composed_router/
  composed_lp/composed_forwards/keeper_attribution/
  hp_attribution passam (174 testes) e o `simulate.py`
  sai com 0.

- Escada de teto de oferta por moeda da Fase 4, adiantada
  (2026-12-16, enquanto as rolagens on-chain do WP6
  aguardam o vencimento de 2026-12-22): a escada das
  Fases 3-4 do ROADMAP (US$ 100.000 equivalentes por
  moeda, 6 meses limpos -- sem saque do fundo de seguro,
  sem depeg >1% por >1 hora -- até US$ 1.000.000, outros
  6 até US$ 10.000.000, qualquer saque pausando a escala
  até um post-mortem público) não tinha código;
  `prototype/cap_ladder.py` é esse motor de evidência
  como módulo local isolado, com journal e replay
  verificado, no formato do forwards.py (journal com
  cadeia de hashes abrindo com entrada de gênese,
  formatos exatos por tipo, replay recalculando cada
  nível/relógio/pausa/teto, então entradas forjadas
  falham mesmo com hashes recalculados). As moedas são
  validadas contra `lifecycle.CURRENCIES`; um depeg
  desqualificante (>100 bps e >3600 s -- exatamente 100
  bps ou exatamente 3600 s continua limpo, registrado
  como evidência observada-mas-limpa) reinicia o relógio
  limpo; um saque pausa e o reinicia, só um post-mortem
  limpa a pausa; o avanço promove um nível por chamada e
  recusa inteiro, sem registrar nada, quando suas
  condições não são atendidas; os tempos de evento são
  monotônicos por moeda e entrada malformada (bool não é
  int) recusa inteira; `check_mint` é uma checagem pura
  de teto sobre centavos equivalentes em USD fornecidos
  por quem chama. Escolhas de desenho rotuladas onde o
  roadmap é silencioso: "6 meses" operacionalizado como
  metade de um ano de 365 dias (15.768.000 s), relógio
  limpo reiniciando no post-mortem, um nível por promoção
  mesmo após dois períodos, avanços que falham não
  registrados e sem rebaixamento (nenhum especificado,
  nenhum inventado -- o teto nunca diminui aqui).
  Limites honestos: isolado, ainda NÃO ligado ao caminho
  de mint (engine/insurance/composed não o consultam; a
  ligação é uma fatia posterior), tempos/fatos de
  saque/depeg são afirmações de quem chama, sem
  autenticação de oráculo, a existência/qualidade do
  post-mortem não é verificada e a conversão para
  equivalente em USD é problema de quem chama. 24 novos
  testes (cap_ladder, valores esperados calculados à
  mão) passam e o `simulate.py` sai com 0.

- Escada de teto de oferta da Fase 3 ligada ao caminho
  de mint composto, opt-in (2026-12-16, enquanto as
  rolagens on-chain do WP6 aguardam o vencimento de
  2026-12-22): o `ComposedKeeper` aceita um
  `cap_ladder` opcional de início limpo (só a entrada
  de gênese; adotar no meio da vida é recusado, como
  pool/livro de forwards); com uma escada composta,
  `mint()`, `swap()` e `quote_swap()` exigem valores
  equivalentes em USD fornecidos por quem chama
  (`current_supply_usd_cents`, `mint_usd_cents` -- num
  swap, o mint de saída potencial do backstop),
  validados como inteiros estritos (bool não é int)
  antes de qualquer acréscimo, booking ou registro, e
  um mint acima do teto do nível atual da moeda do
  cofre recusa inteiro, sem registrar nada em lugar
  nenhum; nenhuma conversão de preço/câmbio é
  inventada. A checagem de teto do swap roda antes da
  escolha de rota, então um mint de backstop acima do
  teto recusa o swap inteiro mesmo se a perna da AMM
  pudesse preencher (conservador), os fatos do teto são
  registrados na entrada do swap em qualquer rota e o
  `_backstop_leg` re-checa os fatos pendentes na
  própria perna de mint; um sucessor de rolagem/step é
  continuação da mesma oferta, não um mint novo, e não
  é checado contra o teto. A evidência da escada é
  registrada pelo keeper composto (`record_cap_draw`/
  `record_cap_depeg`/`record_cap_post_mortem`/
  `advance_cap_tier`), registrada por fatia, então o
  replay ladrilha o journal da escada e re-julga a
  moeda, o nível, o teto e os valores registrados de
  cada entrada de mint/swap contra o nível naquele
  ponto -- nível/teto/moeda forjados, ou valores
  forjados acima do teto, falham no carregamento mesmo
  com hashes recalculados. Sem escada, operações,
  entradas de journal e o formato serializado são
  idênticos byte a byte aos de antes (journals antigos
  carregam sem mudança; fornecer valores de teto sem
  escada recusa em vez de ignorá-los em silêncio).
  Limites honestos: os valores equivalentes em USD e
  os fatos de evidência da escada são afirmações não
  autenticadas de quem chama (um valor forjado para
  baixo dentro do teto é indetectável), a ligação é
  código de protótipo opt-in, não o teto imutável de
  mainnet da Fase 3, e auditorias/mainnet da Fase 3
  continuam futuras e dependentes do dono. Restante:
  rolagens on-chain do WP6 no vencimento de 2026-12-22
  e os portões de auditoria/mainnet da Fase 3. 15 novos
  testes (composed_cap_ladder, valores esperados
  calculados à mão); suítes composed/composed_router/
  composed_forwards/composed_lp/composed_cap_ladder/
  insurance/cap_ladder/router/forwards passam (223
  testes) e o `simulate.py` sai com 0.

- Cadência de recentragem do AMM da Fase 2 decidida e
  julgada em código (2026-12-16, enquanto as rolagens
  on-chain do WP6 esperam o vencimento de 2026-12-22): o
  conselho interno decidiu a cadência que o
  `bound_amm.py` deixava não especificada (DECISIONS.md
  seção 11 — gatilho soft clamp(50% da meia-largura CL,
  15, 50) bps, 25 bps no gênesis; idade máxima do centro
  de 24 h como prazo duro; intervalo mínimo de 30 min;
  guarda fees-vs-custo adiando só o gatilho soft; hard
  override em min(50, 75% da meia-largura) bps ignorando
  guarda e intervalo; durante breakers, nada de
  recentragem de rotina, só booking stress-tier —
  imediato se o centro não foi booked durante o breaker,
  refresh com 1 h de idade ou desvio no gatilho soft,
  reconciliando com a seção 10).
  `prototype/recentre_policy.py` é essa política como
  juiz puro: desvio e limiares exatos em Fraction, recusa
  estrita de entrada malformada (bool não é int, os
  valores da guarda vêm em par ou não vêm), sem
  livro-razão. A medição GBM com seed por trás da
  decisão (passos de 5 minutos, 30 dias, vol 5/8/15%,
  sem saltos — rotulado) está reproduzida em
  `simulate.py` contra as alternativas 15 bps/4 h e
  50 bps/4 h. Limites honestos: naquele ponto ainda não
  ligado ao `bound_amm.py` (a ligação é o próximo
  bullet), toda entrada é afirmação não autenticada
  de quem chama, e quem paga o keeper continua em aberto
  — nenhuma fonte de financiamento inventada, a divisão
  de fees 80/20/0 inalterada. Restante: rolagens on-chain
  do WP6 no vencimento de 2026-12-22 e a especificação de
  quem paga o keeper. 33 novos testes (recentre_policy,
  valores esperados calculados à mão) passam e o
  `simulate.py` sai com 0.
- Juiz de cadência de recentragem da Fase 2 ligado ao
  caminho do keeper (2026-12-16, enquanto as rolagens
  on-chain do WP6 esperam o vencimento de 2026-12-22):
  a próxima fatia nomeada fecha —
  `BoundAmm.recentre_due()` deriva a taxa do centro, a
  meia-largura CL, a idade do centro (`now` menos o
  `booked_at` do booking do centro) e o flag de booking
  durante breaker da própria pool e consulta o
  `recentre_policy.judge`, para o keeper perguntar à
  pool se uma recentragem é devida sem reafirmar fatos
  que a pool já registra; quem chama fornece só a taxa
  de oráculo atual, `now` (sempre exigido, porque a
  idade precisa dele), o flag de breaker e o par
  opcional fees/custo. `ComposedKeeper.pool_recentre_due()`
  espelha seguindo o padrão dos acessores `pool_*`.
  Limites honestos: só consultivo — não registra nada
  em livro-razão, não muta nada e não barra o
  `recentre()`, porque a imposição da cadência (recusar
  uma recentragem antecipada) não foi decidida, então
  nenhuma pool recentra por causa do juiz; a taxa de
  oráculo, `now`, o flag de breaker e os valores de
  fees/custo continuam afirmações não autenticadas de
  quem chama, e quem paga o keeper continua em aberto.
  Entrada malformada de quem chama (`now` bool, `now`
  antes do booking do centro — idade negativa recusada,
  não truncada — metade do par de fees, taxa de oráculo
  não positiva, breaker não bool) recusa por inteiro
  como `BoundAmmError`/`ComposedError`, sem registrar
  nada. Restante: rolagens on-chain do WP6 no
  vencimento de 2026-12-22, imposição da cadência e a
  especificação de quem paga o keeper. 17 novos testes
  (bound_amm_recentre_due, valores esperados calculados
  à mão) passam, a suíte completa do protótipo passa
  (603 testes) e o `simulate.py` sai com 0.
- Conversão/contagem em espécie da Fase 2 decidida
  (2026-12-16, enquanto as rolagens on-chain do WP6
  esperam o vencimento de 2026-12-22): o conselho
  decidiu (DECISIONS.md seção 12) que os centavos em
  espécie segregados contam ZERO para cobertura e
  para a meta de 500 bps e nunca são convertidos para
  sats — são o token da própria moeda segurada (risco
  wrong-way: medido com supply de EUR 10 mi, fundo em
  sats de 300 bps e face em espécie de 200 bps,
  contar a face declara 500 bps enquanto a cobertura
  verdadeira sob depeg de 25/50/90% da mesma moeda é
  450/400/320 bps, e contar a face poderia parar a
  acumulação em sats 4–40 anos antes), e todo caminho
  de conversão credita sats que ninguém pagou, extrai
  colateral de cofre a preço de quem chama/oráculo
  durante um depeg (excesso de 20/50/100 bps do supply
  a depeg de 10/25/50%) ou queima supply que nenhum
  cofre possui. Gastos só em espécie, na mesma moeda
  (`draw_in_kind`, já implementado). Implementado como
  os acessores oficiais `decided_coverage_bps` /
  `coverage_target_met` / `coverage_shortfall_bps` /
  `in_kind_counted_cents` (sempre 0) no
  `insurance.py`, espelhados pelo `composed.py` via
  `_report`; os acessores hipotéticos de face
  continuam só reporting e não barram nada, não existe
  API de conversão, e a medição é reproduzida no
  `simulate.py` com asserts literais. Limites
  honestos: o saldo em espécie pode ficar ocioso ou
  evaporar num depeg (aceito, nunca contado); quem
  autoriza um `draw_in_kind` e qual obrigação na mesma
  moeda ele paga continuam em aberto, como o `draw`;
  reabrir exige sats efetivamente recebidos ou extinção
  pro-rata provada da dívida dos cofres na queima.
  Restante: rolagens on-chain do WP6 no vencimento de
  2026-12-22, imposição da cadência e a especificação
  de quem paga o keeper. 6 novos testes (4 insurance,
  2 composed, literais calculados à mão: 55 sats de
  fundo = 4 bps, 500 centavos em espécie = 504 bps de
  soma hipotética de face, meta ainda não atingida)
  passam, a suíte completa do protótipo passa
  (609 testes) e o `simulate.py` sai com 0.
- Atribuição da fatia do LP da metade sem destinação
  da Fase 2 decidida e implementada (2026-12-16,
  enquanto as rolagens on-chain do WP6 esperam o
  vencimento de 2026-12-22): o conselho decidiu
  (DECISIONS.md seção 13, 3-0) que a fatia do LP da
  metade sem destinação de mint/redeem (80% de 5 bp =
  4 bp do nocional; US$ 8.000/ano = 0,80% APR de
  2,80% total no cenário da seção 8) é atribuída por
  um acumulador fee-per-share em sats no evento de
  mint/redeem, rejeitando snapshot no claim (um
  depósito flash de 9x captura 90% da fatia acumulada,
  um LP que saiu recebe 0) e coletivo até o rollup
  (APR realizado de 2,00%, prêmio just-in-time
  crescendo); wash mint/redeem paga 20 bp para
  recapturar no máximo 8 bp. Implementado como estado
  derivado só no `composed.py` (o `insurance.py` não
  aprende shares, o `amm.py` não aprende sats): índice
  sats-por-share por moeda em escala 10^18, dívida de
  recompensa/liquidado/pago por detentor conhecido
  (gênese mais depositantes, sobrevivendo à saída
  total), incrementos creditados em mint/redeem direto
  e nas pernas do backstop sobre o total de shares com
  a gênese travada stranded, incrementos pré-pool/fora
  do par para um bucket exato não atribuído nunca
  retro-atribuído, depósito/saque liquidando antes do
  ajuste da dívida para um depositante tardio ganhar
  zero do passado. O
  `claim_unallocated_lp_for(holder, currency)`
  reivindica todo o reivindicável do detentor pelo
  claim parcial interno do `insurance.py`
  (0 < valor <= reivindicável, shape de journal
  inalterado; valor integral legado válido), registrado
  por fatia sob um kind novo; quem chama não recebe
  sats -- o reivindicável se move para o livro-razão
  de pagos do detentor, a identidade é uma afirmação
  de quem chama, a transferência real espera identidade
  autenticada/rollup. O coletivo
  `claim_unallocated_lp(currency)` varre só o bucket
  exato, nunca reivindicável de detentor e nunca o
  resíduo gênese-travada/poeira do índice (a poeira
  ainda pode se atribuir em fluxo futuro; varrê-la
  pagaria em dobro), e fica inalterado onde nenhuma
  pool abriu. Conservação por moeda: alocação == pago
  a detentores + reivindicável de detentores + não
  atribuído + pago coletivo. Nenhuma entrada de
  journal existente muda de shape e a atribuição nunca
  é serializada: o replay a recalcula na ordem do
  journal, valores de claim forjados falham mesmo com
  hashes recalculados, journals legados sem pool
  replayam idênticos, e uma varredura coletiva legada
  da era da pool sobre accrual atribuído a detentores
  não carrega mais no composed em vez de pagar em
  dobro. Limites honestos: identidade não autenticada,
  autorização/cadência não especificadas, resíduo
  stranded, fluxo que nunca usou a pool ainda pago aos
  detentores da pool pela seção 8 como decidida.
  Restante: rolagens on-chain do WP6 no vencimento de
  2026-12-22, imposição da cadência e a especificação
  de quem paga o keeper. 17 novos testes
  (unallocated_lp_attribution, literais calculados à
  mão: dois detentores iguais dividem 44 sats 21/21
  com 2 de poeira, depositante tardio 0 do passado,
  saída mantém 21, gênese travada stranded 23, bucket
  pré-pool 44) passam, a suíte completa do protótipo
  passa (626 testes) e o `simulate.py` sai com 0.
- Pagamento do keeper de recentragem da Fase 2
  decidido e implementado (2026-12-16): o conselho
  decidiu (DECISIONS.md seção 14, unânime) que o LP
  paga o keeper de recentragem, porque o LP é o
  beneficiário (centro velho vaza LVR contra a margem
  do LP; o seguro cobre o peg do detentor, não a perda
  do LP; a fatia do protocolo continua 0 pelo gate da
  seção 8), por um bucket pré-financiado recortado da
  fatia do LP das fees de swap no accrual -- termos de
  gênesis registrados na abertura da pool, padrão de
  recorte de 5% da fatia do LP (= 4% das fees de swap)
  e teto de bounty de 200 centavos da moeda de
  cotação; gênesis legado significa recorte 0 para
  sempre, entradas legadas de recentragem carregam com
  keeper None, pagamento 0. Cenário base, corrigido em
  17/12/2026 (validação B9; emenda à seção 14 do
  DECISIONS.md -- os antigos US$ 35k eram as duas
  pilhas de fees e 949/ano misturava duas rodadas de
  cadência): TVL de US$ 1M, fees de swap brutas de
  US$ 25k/ano, bucket de US$ 1.000/ano, cerca de
  US$ 1,13 por recentragem a 888/ano, APR do LP de swap
  de 2,00% -> 1,90% (2,80% -> 2,70% com a fatia sem
  destinação), linha do tempo do seguro inalterada em
  2,17 anos; custo do keeper de US$ 0,10/1 por
  recentragem é coberto (US$ 1 por US$ 112), US$ 5
  (US$ 4.440/ano, 17,8% das fees de swap) não é e
  nenhuma fatia o paga; a 15% de vol (2.847/ano, fees
  fixas) o bucket é de cerca de US$ 0,35 por
  recentragem. O recorte de 5% foi mantido, não elevado
  para restaurar o valor em dólar equivocado. O bounty é min(valor do
  bucket na taxa do centro recém-registrado, teto),
  pro-rata entre as moedas do bucket, centavos com
  piso, o excesso ficando como reserva de breaker (as
  fees de swap são zero durante um breaker, então
  pagar com fees recentes falharia exatamente quando a
  recentragem de estresse que reabre a pool precisa
  ser paga); creditado ao bucket reivindicável do
  keeper registrado, em espécie, e reivindicado por
  inteiro via `claim_recentre_keeper_fees`, nunca
  barrado pelo breaker, conservação exata por moeda.
  Pagamento só numa recentragem devida julgada no
  `bound_amm` a partir de entradas registradas (centro
  antigo, taxa registrada, idade do centro, flags de
  breaker, fees de swap desde o registro derivadas do
  journal, guarda de fees contra o teto) sob a
  semântica do juiz da seção 11; uma recentragem não
  devida ainda se aplica, paga 0 e preserva o bucket
  -- a imposição da cadência em si continua não
  decidida. Exposto pelo bound e pelo composed por
  espelho/fatia (bypass falha no replay composto,
  motivo/entrada/pagamento forjado falha mesmo com
  hashes recalculados); o roteador deliberadamente não
  o expõe. Rejeitados: fatia do seguro (wrong-way,
  18-89% dela), reabertura do protocolo (gate da seção
  8 não atingido), serviço não pago/subsídio cruzado do
  keeper de rolagem, bounty fixo com dívida pagável e
  multiplicador de 3x, recorte escalado por vol
  (adiado), piso de reserva de 10x o teto (candidato a
  reabertura). Limites honestos: a identidade do keeper
  é uma afirmação de quem chama esperando autenticação
  no rollup, no lançamento/com fees perto de zero o
  bucket está vazio, o pagamento é 0 e o auto-serviço
  do LP é o fallback, quem dispara o claim do seguro
  em produção continua em aberto, e a
  autorização/cadência do claim do keeper não está
  especificada. Restante: rolagens on-chain do WP6 no
  vencimento de 2026-12-22, imposição da cadência,
  gatilho do claim do seguro e autenticação de
  identidade. 32 novos testes (recentre_keeper,
  literais calculados à mão: recorte de 39/40
  centavos, pro-rata com teto vinculante 25/24 e 16/16,
  arredondamento cumulativo 0/0/1/1/1/2, todo motivo
  devido pagando e todo motivo não devido pagando 0)
  passam, a suíte completa do protótipo passa (658
  testes) e o `simulate.py` sai com 0.
- Imposição da cadência de recentragem da Fase 2
  decidida e implementada (2026-12-16, enquanto as
  rolagens on-chain do WP6 esperam o vencimento de
  2026-12-22): o conselho decidiu (DECISIONS.md seção
  15, opção B parcial antiabuso 3-0 sobre imposição
  total e nenhuma imposição, escopo 2-1 com dissenso
  do assento de risco) que `BoundAmm.recentre()`
  recusa por inteiro antes do booking --
  `BoundAmmError`, round não queimado, nada registrado
  -- se e somente se um breaker é alegado e o motivo
  do juiz é `breaker_hold` (centro já registrado
  durante este breaker, com menos de 1 hora e abaixo
  do gatilho soft: um refresh só estenderia a janela
  de despausa da seção 10), ou nenhum breaker é
  alegado, a idade do centro está dentro do intervalo
  mínimo de 30 minutos e o desvio está abaixo do
  limiar hard min(50 bps, 75% da meia-largura),
  37,5 bps no gênesis. Todo o resto registra como
  antes: razões devidas pagam pela seção 14, desvio
  hard dentro do intervalo e `breaker_stress` aplicam,
  `not_due` / `deferred_fees` em 1.800s ou depois
  aplicam pagando 0, preservando o autosserviço do LP
  (a imposição total o bloquearia onde a seção 14 o
  nomeia como fallback: TVL de US$ 10k, fees de cerca
  de US$ 350/ano, bucket de cerca de US$ 14/ano, a
  guarda de US$ 2 em cerca de 2,1 dias de fees contra
  a idade máxima do centro de 24 h e um limite de LVR
  de 1,56% do TVL/ano; nenhuma imposição deixa churn
  não pago resetar os relógios de idade do centro e
  do snapshot de fees, queimar rounds de uso único,
  tomar opcionalidade de timing do centro e estender
  a janela de despausa do breaker em passos de menos
  de uma hora). Implementado só no `bound_amm.py`
  (`amm.HybridAmm.recentre` não vinculado e o roteador
  intocados, `open()` de gênesis intocado):
  `_judge_recentre` julga a partir de (taxa,
  breaker_active, now) para o pré-julgamento ao vivo,
  o julgamento na aplicação e o rejulgamento no
  replay compartilharem um caminho, o pré-julgamento
  rodando só com taxa legível e `now` int estrito /
  `breaker_active` bool estrito para preservar a
  precedência de erros de entrada malformada, o replay
  rejulgando as duas condições para entradas no
  formato atual (entradas forjadas/com hashes
  recalculados fora da regra falham ao carregar,
  entradas legadas isentas, nenhum campo novo de
  journal). Limites honestos: tentativas recusadas não
  deixam evidência de auditoria, um round com taxa
  forjada pode levantar o erro de cadência antes de
  sua rejeição de booking ser registrada, o fuzz de
  `now` pelo frescor do TWAP (cerca de 600s) torna a
  fronteira do intervalo difusa, mentir sobre
  `breaker_active` contorna a recusa de hold e pode
  fabricar um bounty `breaker_stress` (buraco
  preexistente da seção 14), um desvio de 25-37,5 bps
  pode esperar até 30 minutos, e griefing de cerca de
  31 minutos continua autofinanciado; reabertura na
  revisão gate-2 da seção 8 (TVL de US$ 250k / seis
  meses) com custo do keeper medido, LVR, erro do
  centro e evidência de churn. Restante: rolagens
  on-chain do WP6 no vencimento de 2026-12-22,
  autenticação da identidade do keeper e autorização
  da cadência do claim do keeper (o gatilho do claim
  do seguro está decidido na próxima entrada). 5 novos
  testes e 4 reescritos
  (recentre_keeper, literais de fronteira calculados
  à mão: recusa em 1.799s com o mesmo round
  registrando e pagando o teto de 200 em 1.800s,
  `not_due` recusado em 60s e aplicando pagando 0 em
  1.800s, `deferred_fees` aplicando pagando 0 em
  1.800s, `breaker_hold` recusado com
  `breaker_stress` por deriva até o gatilho pagando e
  refresh flat em exatamente 3.600s aplicando,
  entradas forjadas dentro do intervalo/`breaker_hold`
  falhando ao carregar, journal legado dentro do
  intervalo carregando, recusa composta não
  registrando nada) passam, a suíte completa do
  protótipo passa (663 testes) e o `simulate.py` sai
  com 0.
- Gatilho do claim do seguro da Fase 2 decidido e
  implementado (2026-12-16, enquanto as rolagens
  on-chain do WP6 esperam o vencimento de 2026-12-22):
  o conselho decidiu (DECISIONS.md seção 16, 3-0 em
  quem/pagamento/cadência, 2-1 contra uma trava de
  enforcement com dissenso do assento de risco) que
  qualquer um dispara o claim do seguro da pool, sem
  permissão e sem pagamento -- sem bounty, sem recorte
  de nenhuma fatia, quem chama continua não recebendo
  nada -- com o dever em produção pegando carona no
  processo keeper de recentragem (verificado quando
  ele avalia uma recentragem e pelo menos uma vez ao
  dia), devido a 10.000 centavos quote de valor
  reivindicável à taxa do centro registrada ou a um
  acúmulo não reivindicado de 30 dias, o que vier
  primeiro. Cenário base (TVL de US$ 1M, fees de swap
  de US$ 25k/ano, como corrigido): a fatia do seguro é
  US$ 5.000/ano, cerca de US$ 13,70/dia, então o limiar
  liga a cada 7,3 dias para cerca de 50 claims/ano
  custando US$ 5-50/ano a US$ 0,10-1,00 por claim
  (0,10-1,00% da fatia, 0,50-5,00% do bucket do keeper
  da seção 14); com TVL de US$ 250k o limiar liga a
  cada 29,2 dias, pouco antes da regra de idade, com
  US$ 10k a fatia é cerca de US$ 50/ano e a varredura
  por idade de 30 dias liga movendo cerca de US$ 4,11
  por mês. O atraso não custa cobertura -- em
  espécie conta zero e nunca é convertido (seção 12),
  o montante outstanding é divulgado pelo
  `insurance_claimable`, e quem executa um
  `draw_in_kind` reivindica antes se precisar --
  então pagar compraria velocidade de que ninguém
  precisa, da fatia wrong-way do próprio fundo ou do
  bucket de recentragem do LP. Implementado como o
  juiz consultivo puro
  `prototype/insurance_claim_policy.py` (valor exato
  em Fraction à taxa do centro, fronteira inclusiva,
  idade como afirmação de quem chama já que os
  journals não registram timestamps de claim), ligado
  como `BoundAmm.insurance_claim_due()` e espelhado
  como `ComposedKeeper.pool_insurance_claim_due()`,
  sem travar nada: um claim abaixo do limiar em
  qualquer idade, durante um breaker inclusive,
  continua aplicando exatamente como antes, formatos
  de journal e replay inalterados, journals legados
  carregando como antes; o claim não é tornado atômico
  dentro do `recentre()` nem de uma rolagem (acoplar
  o booking bound ao crédito em espécie composto, com
  a recusa comum de outstanding zerado dentro, para
  economizar uma chamada). Spam se autofinancia:
  claims zerados recusam sem registrar nada, cada
  centavo depois do primeiro precisa de cerca de 5
  centavos de fees de swap (cerca de US$ 100 de
  nocional a 5 bp), e a cadência honesta registra no
  máximo 250 entradas/ano no cenário base. Limites
  honestos: o dever sem pagamento é política de
  produção, não garantia de código -- se nenhum
  keeper rodar, a fatia espera, divulgada e
  reivindicável por qualquer um; com TVL pequeno e
  custo de transação alto, a varredura por idade
  estica ou o LP se autosserve; quem autoriza o
  `draw_in_kind` continua em aberto, e o gatilho dos
  claims da metade sem destinação e a
  autorização/cadência de todo claim atribuído estão
  decididos na próxima entrada (seção 17); reabertura
  na revisão gate-2 da seção 8 (TVL de US$ 250k / seis
  meses) com custo de transação, latência do claim, uso
  do draw e crescimento do journal medidos. Restante:
  rolagens on-chain do WP6 no vencimento de 2026-12-22
  (autenticação da identidade do keeper e autorização
  da cadência do claim do keeper estão decididas na
  próxima entrada). 8 novos testes
  (literais de fronteira do insurance_claim_policy às
  taxas 3/2 e 1/3, fronteira de idade
  2.591.999/2.592.000 segundos, recusas por entrada
  malformada; fiação bound e composta julgada não
  devida, devida por idade, julgar sem registrar nada,
  claim abaixo do limiar ainda aplicando e creditando
  em espécie, zero nunca devido) passam, a suíte
  completa do protótipo passa (671 testes) e o
  `simulate.py` sai com 0.
- Autorização/cadência/pagamento dos claims atribuídos
  da Fase 2 decididos e implementados (2026-12-16,
  enquanto as rolagens on-chain do WP6 esperam o
  vencimento de 2026-12-22): o conselho decidiu
  (DECISIONS.md seção 17, 3-0) que os cinco claims de
  bucket inteiro em que quem chama não recebe nada --
  resto de rolagem do keeper que executou, resto de
  estabilidade do hedge provider, LP sem destinação por
  detentor, bounty do keeper de recentragem, seguro sem
  destinação para o fundo -- são disparados sem
  permissão e sem pagamento (nenhum bounty: uma
  fatia/imposto sobre o beneficiário e uma superfície
  de farming; o beneficiário normalmente dispara ele
  mesmo e arca com o custo da transação; o claim do
  seguro sem destinação pega carona sem pagamento no
  processo do keeper de recentragem como na seção 16,
  exceto que esses sats contam para a cobertura depois
  de reivindicados), com a autenticação vinculando a
  identidade ao destino de pagamento no rollup, não ao
  disparo de cada claim (destino/chave pública vinculado
  na primeira creditação ou antes dela; registro/mudança
  por assinatura com separação de domínio mais prova de
  controle do novo destino sob mudança com
  timelock/dois passos e cancelamento, claims durante a
  janela para o destino antigo; um claim de produção
  sem vínculo recusa e continua reivindicável, nunca
  para o livro de pagos nem para quem disparou; buckets
  não atribuídos não têm beneficiário e ficam até serem
  vinculados/governança, buckets legados de string só
  no livro de pagos até serem vinculados por uma
  credencial de ganho), numa cadência consultiva que não
  trava nada: devido a 100.000 sats reivindicáveis
  (0,001 BTC, US$ 47,50-90 entre os níveis de BTC do
  paper/do desenho, em torno dos US$ 50 da cadeira de
  economia, onde um custo de claim de US$ 0,10-1,00 é
  0,2-2%) ou 5.000 centavos da moeda de cotação de
  valor no centro registrado para o keeper de
  recentragem, ou num acúmulo não reivindicado de
  30 dias -- um lembrete de 365 dias para o detentor do
  LP sem destinação, porque um detentor de 0,1% acumula
  US$ 8/ano na base e um claim de US$ 1 é 12,5% disso.
  Cenário base (TVL de US$ 1M): keeper de rolagem US$
  2.600/ano (0,5 bp x 52 rolagens semanais, US$ 50 em
  7,02 dias), hedge provider US$ 24.000/ano no total,
  irregular no redeem (fatia de 10% US$ 2.400, 7,60
  dias), bucket de recentragem US$ 1.000/ano (18,25
  dias, US$ 83,33/mês), LP sem destinação US$ 8.000/ano
  no total (detentor de 10% US$ 800, 22,81 dias; 1%
  US$ 80, 228,13 dias), seguro sem destinação US$
  2.000/ano (US$ 50 em 9,13 dias, 40 claims/ano, acúmulo
  de 30 dias US$ 164,38, carona US$ 4-40/ano); valores
  mensais dos profissionais US$ 216,67 / US$ 200 / US$
  83,33, um claim mensal de US$ 1 a 0,46/0,50/1,20%
  daqueles anos.
  Rejeitados: claim assinado só pelo próprio (chave
  quente, aprisionamento por liveness/perda de chave,
  superfície de replay/phishing, autentica quem vinculou
  a string, não quem ganhou) e um mínimo imposto
  (aprisiona poeira de saída/encerramento, sem idade
  registrada, bypass por forja em formato legado); um
  mínimo/opt-out definido pelo beneficiário é
  preferência de produção permitida, não trava de
  protocolo. Implementado como o juiz consultivo puro
  `prototype/attributed_claim_policy.py` (valoração
  exata em Fraction no centro registrado, idade como
  afirmação de quem chama já que os journals não
  registram timestamps, zero nunca devido), ligado como
  `BoundAmm.recentre_keeper_claim_due()`, espelhado como
  `ComposedKeeper.pool_recentre_keeper_claim_due()`,
  mais `keeper_claim_due()` / `hp_claim_due()` /
  `unallocated_insurance_claim_due()` /
  `unallocated_lp_claim_due_for()` sobre os accessors de
  reivindicável existentes (uma identidade None recusa
  inteira: sem beneficiário), sem travar nada: um claim
  abaixo do limiar em qualquer idade continua aplicando
  exatamente como antes, formatos de journal e replay
  inalterados, journals legados carregando como antes.
  Limites honestos: o protótipo não pode impor o vínculo
  de destino, então até o registro do rollup existir os
  claims são movimentos de livro, não pagamento; a
  identidade do evento de ganho continua uma string
  afirmada por quem chama (superfície de forja/squatting
  a montante); o disparo sem permissão pode forçar o
  momento (imposto/contabilidade/poeira/vínculo de
  privacidade), o claim creditando o livro de pagos com
  a transferência real agrupada pelo dono em produção;
  quem autoriza `draw`/`draw_in_kind` e qualquer
  pagamento de protocolo diferente de zero continuam em
  aberto; reabertura na revisão gate-2 da seção 8 (TVL
  de US$ 250k / seis meses) ou antes em dano por claim
  forçado, fraude de destino, inchaço ou saldos
  inativos, limiar a 50-100x o custo de transação
  medido. Restante: rolagens on-chain do WP6 no
  vencimento de 2026-12-22. 16 novos testes (literais de
  fronteira do attributed_claim_policy a
  99.999/100.000 sats e 4.999/5.000 centavos, valoração
  em Fraction às taxas 3/2 e 1/3, fronteiras de idade
  2.591.999/2.592.000 e 31.535.999/31.536.000 segundos,
  zero mas velho nunca devido, recusas por
  bool/float/negativo; fiação bound e composta julgada
  não devida, devida por idade, None/desconhecido/
  malformado recusando inteiro, julgar sem registrar
  nada, claims abaixo do limiar ainda aplicando) passam,
  a suíte completa do protótipo passa (687 testes) e o
  `simulate.py` sai com 0.
- Fase 2 alocação do haircut por holder decidida e
  implementada (2026-12-16, enquanto as rolagens
  on-chain do WP6 aguardam o vencimento de 2026-12-22):
  o conselho decidiu (DECISIONS.md seção 18, 3-0 na
  regra, desempate por hash sobre lexicográfico 2-1 com
  o dissenso da cadeira de implementação registrado)
  que os sats não cobertos de um saque são alocados
  pro-rata por maior resto com soma exata sobre o
  snapshot de holders do momento do evento: pisos
  `U * b_i // S`, o resíduo (abaixo do número de
  holders) um sat para cada maior resto exato, desempate
  por maior saldo e depois SHA256 crescente de
  `f"{draw_seq}\0{holder_id}"`, cada holder a menos de
  1 sat do exato, sem mínimo/isenção para holders
  pequenos. Medido: U = 500 sobre 100.000 holders de
  1.000 centavos tem piso 0 alocado e teto 100.000
  (200x), maior resto exatamente 500; a 0,01 sat/centavo
  os 1.000 sats exatos de um holder de 100.000 centavos
  viram piso 0 divididos em 10.000 x 10 centavos, então
  só o piso é escapado dividindo. O snapshot soma
  exatamente o supply daquele saque (nunca reescalado;
  um snapshot posterior vende a perda a compradores
  desinformados e recompensa sair primeiro) e o valor é
  o descoberto explícito daquele saque, nunca acima do
  total não coberto acumulado da moeda. Só reporting --
  nenhum saldo se move, nenhum lançamento no journal,
  nenhum débito (holders têm centavos, não sats;
  imposição, se um dia existir, via escala de resgate,
  nunca contada em dobro) -- implementado como
  `insurance.allocate_haircut_sats` /
  `InsuranceKeeper.haircut_allocation_sats`, espelhado
  pelo `composed.py` via `_report`, medição no
  `simulate.py`. Limites honestos: o protótipo não pode
  impor nem comprometer por hash o snapshot do momento
  do evento e um snapshot forjado redistribui o haircut
  inteiro, então o valor nunca é debitado; carry-forward
  fracionário adiado (precisa de estado no journal);
  quem autoriza `draw`/`draw_in_kind` continua em
  aberto; reabertura na revisão gate-2 da seção 8 (TVL
  de US$ 250k / seis meses) ou antes se débito/imposição
  for desenhado, existir registro autenticado ou o carry
  fracionário for necessário. Restante: rolagens
  on-chain do WP6 no vencimento de 2026-12-22. 12 novos
  testes (vetor-base e desempates em literais à mão,
  vencedor do hash virando com `draw_seq`,
  independência da ordem de inserção, invariantes de
  soma exata/menos de 1 sat, matriz de recusas de
  validação, journal inalterado, espelho composto)
  passam, a suíte completa do protótipo passa (699
  testes) e o `simulate.py` sai com 0.
- Fase 2 autorização e prova de draw / draw_in_kind
  decididas e implementadas (2026-12-16, enquanto as
  rolagens on-chain do WP6 esperam o vencimento de
  2026-12-22): o conselho decidiu (DECISIONS.md seção
  19, 2-1 nos pontos contestados com dissensos
  registrados) que o evento de gap registrado no
  journal autoriza um saque, nunca uma pessoa: gatilho
  permissionless e não pago, quem chama fornece só a
  referência da obrigação, moeda/valor/destino
  derivados do journal. Uma liquidação de gap (p1
  atestado estritamente abaixo do piso do CET de 0,5x
  P0) fecha o cofre, credita todo o colateral ao lado
  do usuário (HP 0, supply queimado, sem taxa de
  resgate, payable de estabilidade registrado não pago
  inteiro) e deriva a única obrigação sacável em sats:
  devido = ceil(queimado * 10^8 / p1), franquia
  first-loss do holder de 50 bps, shortfall = max(0,
  devido - colateral total - franquia).
  `stability_unpaid` não é sacável (circular; a fatia
  do HP a 8% sobre EUR 10M é EUR 640.000/ano contra um
  fundo-alvo de EUR 500.000). O coberto paga no escrow
  de liquidação de holders por moeda, nunca a quem
  chama, uso único, descoberto final; `draw_in_kind`
  só depois do saque em sats, no resíduo não coberto
  em centavos ao p1 atestado, parcial, tiro único, sem
  conversão (a seção 12 fica). Lançamentos legados com
  valor asserido carregam só como história exata antes
  do cutover monotônico (primeira liquidação de gap ou
  saque no formato atual); a API viva de valor asserido
  acabou. Medido: vetor do conselho shortfall
  4.875.000 sats, fundo na meta de 5% cobre 1.250.000,
  descoberto 3.625.000; supply de EUR 10M / fundo de
  EUR 500.000 cobre um gap até -52,75% com a franquia,
  haircuts de 4,5% a -55% e 14,5% a -60%. Implementado
  no `engine.py` (`gap_settle`), no `insurance.py`
  (obrigação derivada, saques só por referência, livros
  de escrow, replay estrito, cutover) e no
  `composed.py` (espelho por fatia), medição no
  `simulate.py`. Limites honestos: um print falso do
  oráculo abaixo do piso fabrica uma obrigação (risco
  residual do oráculo threshold), o snapshot da seção
  18 não é verificável então o escrow é um livro-razão,
  não pagamento por holder, a correlação do BTC torna
  obrigações simultâneas entre moedas prováveis, e
  obrigações fora do enum de gap não têm caminho de
  saque por desenho; reabertura na revisão gate-2 da
  seção 8 ou antes numa obrigação fabricada, numa
  obrigação separada em centavos, num registro
  autenticado de holders ou em franquia mal precificada
  medida. Restante: rolagens on-chain do WP6 no
  vencimento de 2026-12-22. 18 novos testes
  (`test_gap_draw_authorization.py`; call sites de
  saque existentes migrados para o fluxo só por
  referência ou história legada exata sem afrouxar
  asserções) passam, a suíte completa do protótipo
  passa (717 testes) e o `simulate.py` sai com 0.
- Verificação por propriedades do payout da Fase 3
  preparada localmente (2026-12-16, enquanto as rolagens
  on-chain do WP6 esperam o vencimento de 2026-12-22):
  o novo `scripts/verify_payout_properties.py` confere a
  matemática de payout dos cofres em
  `prototype/lifecycle.py` (colateral, liquidação, grade
  e seleção de CETs, gatilho de rolagem, taxas) e a
  aritmética de cross-rate da seção 3.4 contra a
  especificação da seção 3.2 do whitepaper calculada de
  forma independente em aritmética racional exata
  (`fractions.Fraction`) -- nenhum valor esperado copia
  uma fórmula da implementação. Grade: preços de entrada
  de 1 centavo a 10^15 centavos/BTC, mints de 1 centavo a
  10^12 centavos, todos os passos de CET, preços de
  liquidação dentro e além de [0,5x, 2,0x], incluindo as
  fronteiras exatas 0,5x/0,7x/1,3x/2,0x +-1 centavo.
  Medido: 243.105 verificações, 0 falhas; erro de peg de
  no máximo 0,5 sat sem clamp; a reivindicação exata do
  usuário no piso de 0,5x excede o total travado em no
  máximo 1,98 sats na grade (o limite do floor do
  colateral é <2 sats, então não há achado de shortfall);
  erro de seleção do CET mais próximo de no máximo
  23,53 bps contra meio passo de 25 bps; erro do retorno
  2x do HP dentro do seu limite de arredondamento em
  sats (pior caso 93,5% do limite). Limites honestos:
  verificação por propriedades sobre uma grade não é
  prova formal nem auditoria independente -- as
  auditorias da Fase 3, a verificação formal propriamente
  dita e qualquer passo em mainnet continuam futuros e
  dependentes de decisão do dono; cofres dust cujo
  colateral arredonda para 0 sats são recusados no mint
  e contados à parte, não verificados no payout.
  Restante: rolagens on-chain do WP6 no vencimento de
  2026-12-22. 5 novos testes
  (`test_payout_properties.py`: grade reduzida mais o
  exemplo trabalhado da seção 3.3 como vetores fixos,
  dentro de 1 sat da reivindicação exata da especificação
  e da granularidade de exibição de 100 sats do paper)
  passam, a suíte completa do protótipo passa (722
  testes) e o `simulate.py` sai com 0.
- Verificação por propriedades do AMM da Fase 3 preparada
  localmente (2026-12-16, segunda parte, enquanto as
  rolagens on-chain do WP6 esperam o vencimento de
  2026-12-22): o novo `scripts/verify_amm_properties.py`
  confere a matemática de swap do AMM híbrido em
  `prototype/amm.py` (pernas CL + stableswap, taxa de 5 bps)
  como invariantes no nível da especificação das seções
  4.2/4.5 do whitepaper e das seções 8-10 do DECISIONS.md,
  em aritmética racional exata -- nenhuma fórmula de CL ou
  de stableswap é reimplementada como oráculo de si mesma.
  Propriedades: conservação de entrada/bruto/líquido-taxa,
  taxa = floor(5 bps do bruto), regra dust por perna, saída
  dentro das reservas, hard stop do CL antes de a perna
  stableswap ser usada, preço da perna CL dentro do seu
  range, nenhum dinheiro grátis à taxa do oráculo a partir
  de um pool balanceado, pureza do quote e quote == swap,
  contabilidade exata de reservas/taxas (as reservas de
  saída caem pelo bruto, a taxa é creditada no saldo de
  taxas na moeda de saída e não fica nas reservas),
  atomicidade de recusa e de `min_amount_out`,
  monotonicidade, limites de ida-e-volta e de divisão,
  conservação do split 80/20/0 e dos claims de taxa após
  cada swap, e valor do pool ao oráculo ao longo de
  sequências determinísticas de swaps. Grade: 20
  configurações de pool (balanceado tipo gênesis à taxa
  1,08 com os padrões decididos A = 25 / 50 bps, reservas
  desbalanceadas e de um lado só, pools minúsculos a
  grandes, taxas 0,85-160,00, A 5-1000, range CL 10-200
  bps), valores de 1 centavo a 4x as reservas, nas duas
  direções; recusas contadas à parte, nunca como passes de
  propriedade. Medido: 202.619 verificações, 0 falhas; ganho
  bruto balanceado à taxa do oráculo de no máximo -0,04
  centavos (nunca positivo); idas-e-voltas a partir de pools
  balanceados e de estados alcançáveis pós-baleia e
  pós-recentragem nunca lucram (melhor resultado medido -1
  centavo); dividir ganha no máximo 2 centavos de
  arredondamento, e o limite é atingido (A = 50, range 100
  bps, valor além das reservas); o valor do pool ao oráculo
  nunca cai abaixo do gênesis ao longo das sequências (pior
  delta medido +0,08 centavos). Achados medidos, não
  afirmados para longe: um pool de gênesis artificialmente
  desbalanceado (perna CL centrada ao lado de uma perna
  stableswap fortemente desbalanceada -- um estado que swaps
  sozinhos não alcançam a partir do gênesis balanceado,
  porque o CL roteia primeiro) cota a direção que
  rebalanceia até 66,88 bps melhor que a taxa do oráculo e
  uma ida-e-volta ali lucra 262.344 centavos sobre
  38.500.000 de entrada (arbitragem entre pernas, a
  exposição conhecida a atraso de centro/LVR das seções
  8/10 do DECISIONS.md, não um erro de matemática); o preço
  médio pode melhorar com o tamanho em até 4,59 bps quando
  um trade crescente esgota a perna CL na sua borda e roteia
  para uma perna stableswap ainda cotando perto do peg,
  então preço-médio-piora só é afirmado dentro do limite
  largura-do-range-mais-arredondamento. Limites honestos:
  verificação por propriedades sobre uma grade não é prova
  formal nem auditoria independente -- as auditorias da
  Fase 3, a verificação formal propriamente dita e qualquer
  passo em mainnet continuam futuros e dependentes de
  decisão do dono; a pausa de breaker da seção 10 do
  DECISIONS.md vive no `bound_amm.py`, não nesta camada sem
  vínculo, e não é conferida aqui. Restante: rolagens
  on-chain do WP6 no vencimento de 2026-12-22. 13 novos
  testes (`test_amm_properties.py`: grade reduzida, vetores
  calculados à mão da tabela de taxas da seção 4.2 e das
  seções 8-9, e os dois contraexemplos medidos fixados como
  evidência de regressão) passam, a suíte completa do
  protótipo passa (735 testes) e o `simulate.py` sai com 0.
- Verificação por propriedades do seguro da Fase 3 preparada
  localmente (2026-12-17, terceira parte, enquanto as
  rolagens on-chain do WP6 esperam o vencimento de
  2026-12-22): o novo `scripts/verify_insurance_properties.py`
  confere a matemática do seguro em `prototype/insurance.py`
  (taxa de rolagem do protocolo, taxa de estabilidade,
  obrigação de liquidação por gap, alocação de haircut por
  holder, crédito in-kind) como invariantes no nível da
  especificação das seções 7/8 do whitepaper e das seções 5,
  12, 18, 19 do DECISIONS.md, em aritmética racional exata --
  nenhuma fórmula do seguro é reimplementada como oráculo de
  si mesma; onde uma fórmula da especificação é o oráculo
  (taxa de rolagem de 1 bp com floor, floor do accrual de
  estabilidade, teto do devido / floor da franquia) ela é
  afirmada como limites racionais exatos. Propriedades: taxa
  de rolagem gratuita dentro do intervalo de 7 dias e
  floor(1 bp) fora dele, piso dust em 10.000 sats,
  monotonicidade e limites de divisão das duas taxas, APY de
  estabilidade nos pontos de 1%/3%/8% e o exemplo trabalhado
  da seção 7 do whitepaper, devido do gap cobrindo o valor de
  face queimado com menos de 1 sat de excesso de teto,
  franquia nunca acima de 50 bps do devido, conservação e
  monotonicidade do shortfall em colateral, valor queimado e
  preço atestado, limiar exato de shortfall zero, haircut
  com soma exata e cada holder a menos de 1 sat da fração
  pro-rata exata, residual 0 <= R < número de holders,
  ordenação por maior resto, monotonicidade por saldo,
  determinismo e independência da ordem de inserção,
  invariância de escala, limites de divisão, conservação do
  crédito in-kind, segregação por moeda, nenhum saldo em
  sats se movendo, contagem zero e atomicidade de recusa em
  tudo. Grade: colateral de 0 a toda a oferta de BTC, taxas
  de estabilidade de 0 a 10.000 bps (atravessando e além da
  faixa decidida de 100-800; a função pura não valida a
  faixa, quem valida é o `accrue`), valores queimados de 1 a
  10^12 centavos, preços atestados de 1 a 10^15 centavos/BTC,
  snapshots de holders de 1 a 100.000 holders (iguais,
  baleia/dust e pseudoaleatórios determinísticos); recusas
  contadas à parte, nunca como passes de propriedade.
  Medido: 240.372 verificações, 0 falhas; pior desvio do
  haircut em relação à fração exata de 0,99999 sat; residual
  de até 50/51 dos holders arredondados para cima; dividir
  um holder em até 10.000 holders dust ganha no máximo 1 sat
  (a soma exata remove o escape só-com-floor que a seção 18
  rejeitou). Achados medidos, não afirmados para longe: uma
  linhagem cobrada em t=0 e depois semanalmente é cobrada 53
  vezes dentro da primeira janela de 365 dias (53 bps de um
  colateral constante no primeiro ano, assentando no longo
  prazo de 365/7 = 52,14 cobranças/ano; a seção 5 do
  DECISIONS.md declara um teto de 52 bps/ano); o accrual
  horário de estabilidade arredonda para zero em cofres
  pequenos (100.000 sats de colateral ao padrão de 3% coleta
  0 em um ano de accrual horário contra 3.000 sats com
  accrual anual, e mesmo com 1 BTC o accrual horário perde
  4.080 sats/ano para o arredondamento; o limiar de 1 sat
  horário a 3% é de ~292.000 sats de colateral, então a
  cadência de accrual é uma decisão de arredondamento); em
  exatamente p1 = 0,4975 x P0, onde a aritmética exata se
  cancela (o colateral cobre o devido líquido da franquia de
  50 bps), o floor do colateral, o teto do devido e o floor
  da franquia deixam um shortfall de 2 sats num mint de
  100.000.000 de centavos a P0 9.000.000 -- uma obrigação de
  tamanho dust, mas real, onde a matemática exata diz
  nenhuma. Limites honestos: verificação por propriedades
  sobre uma grade não é prova formal nem auditoria
  independente -- as auditorias da Fase 3, a verificação
  formal propriamente dita e qualquer passo em mainnet
  continuam futuros e dependentes de decisão do dono; um
  `draw_in_kind` bem-sucedido não é exercitado aqui porque
  precisa de uma obrigação de liquidação por gap registrada
  no journal (a fixture de rounds assinados do
  `test_gap_draw_authorization.py`), então a cobertura
  in-kind é conservação/segregação/contagem-zero do crédito
  mais a atomicidade de recusa de draw e draw_in_kind em
  referências malformadas ou desconhecidas. Restante:
  rolagens on-chain do WP6 no vencimento de 2026-12-22. 12
  novos testes (`test_insurance_properties.py`: grade
  reduzida, vetores calculados à mão da seção 7 do
  whitepaper e das seções 5, 18, 19 do DECISIONS.md, e os
  três achados medidos fixados como evidência de regressão)
  passam, a suíte completa do protótipo passa (747 testes) e
  o `simulate.py` sai com 0.
- Verificação por propriedades dos forwards da Fase 3
  preparada localmente (2026-12-17, quarta parte, enquanto as
  rolagens on-chain do WP6 esperam o vencimento de
  2026-12-22): o novo `scripts/verify_forwards_properties.py`
  confere a matemática dos forwards em
  `prototype/forwards.py` (colateral exigido, liquidação em
  dinheiro limitada, gatilho de rolagem de +-30%, validação
  dos termos de abertura, composição do financiamento do
  sucessor na rolagem) como invariantes no nível da
  especificação da seção 4.4 do whitepaper e do desenho
  documentado do módulo, em aritmética racional exata --
  nenhuma fórmula dos forwards é reimplementada como oráculo
  de si mesma; onde uma fórmula da especificação é o oráculo
  (colateral com teto a 2x do hedger / 1x do HP sobre o valor
  travado, floor do pnl) ela é afirmada como limites
  racionais exatos. Propriedades: colateral cobrindo o pior
  caso limitado de cada lado com <1 sat de excesso de teto,
  assimetria 2-para-1 até os tetos, total de 3x o valor
  travado até <2 sats, mínimos dust de 1 sat, monotonicidade
  em nocional/strike/preço de início, limites de divisão e
  de duplicação, conservação da liquidação (prêmio fora do
  split), payouts nunca negativos com exatamente o colateral
  exigido dentro e muito fora do range [0,5x, 2,0x] (sem
  margin calls), pnl limitado pelo colateral exigido do
  outro lado, limites/comportamento do clamp e flags de cap
  por perna e direção, floor e sinal do pnl, valor garantido
  da seção 4.4 exato em termos de USD e dentro do range,
  monotonicidade em spot e preço do BTC, repasse exato do
  colateral excedente, limites de divisão da liquidação,
  fronteiras do gatilho exatas em +-30% (inclusivas),
  composição do motivo de vencimento, identidade de
  financiamento do sucessor na rolagem e a matriz de recusa
  dos termos de abertura. Grade: nocionais de 1 a 10^12
  centavos, strikes de 500.000 a 2.000.000 micro incluindo
  valores ímpares, preços de início do BTC de 3 a 10^12
  centavos, spot de liquidação de 1 micro a 10x o strike e
  preço do BTC de 1 centavo a 10x o de início; recusas
  contadas à parte, nunca como passes de propriedade.
  Medido: 277.027 verificações, 0 falhas; todo arredondamento
  de teto/floor abaixo de 1 sat; payout mínimo 0, atingido
  no canto spot-dobra/BTC-cai-pela-metade; dividir um
  nocional custa no máximo 2 sats no total (1 por lado) de
  colateral extra de teto. Achados medidos, não afirmados
  para longe: a garantia com cap é assimétrica -- quando o
  spot cai a zero o hedger mantém só ~metade do valor
  travado (razão medida até 0,50000025), enquanto a 10x o
  strike seu total é 9x o travado, então o cap limita a
  perda do HP mas não o ganho extraordinário do hedger e só
  o lado de baixo quebra a garantia contra o hedger; o floor
  do pnl favorece o HP em até <1 sat em toda liquidação, e
  num forward dust de 1 centavo (cada lado postando o mínimo
  de 1 sat, colateral total de 40.000x o valor travado em
  sats) um movimento adverso de 1 micro arredonda um pnl
  exato de -5x10^-11 sats para -1 sat, metade do colateral
  total mudando de mãos; rolar a spot 2,00 com o BTC caindo
  pela metade exige um top-up do hedger de 853.333.334 sats
  no exemplo de EUR 100.000 a 1,08, 3,56x sua postagem
  original de 240.000.000 (top-up do HP até 1x a original),
  então uma rolagem num movimento combinado de FX+BTC é uma
  demanda grande de liquidez mesmo que o forward antigo
  nunca sofra margin call; a matemática pura pressupõe
  entradas validadas -- preço de início zero levanta
  ZeroDivisionError em vez de ForwardError, nocional
  negativo devolve colateral exigido negativo e preço de
  liquidação do BTC zero é silenciosamente clampado ao
  limite de 0,5x (a validação vive no open_forward e nos
  rounds registrados). Limites honestos: verificação por
  propriedades sobre uma grade não é prova formal nem
  auditoria independente -- as auditorias da Fase 3, a
  verificação formal propriamente dita e qualquer passo em
  mainnet continuam futuros e dependentes de decisão do
  dono; forwards lançam na Fase 4, depois que o spot estiver
  provado, e as camadas de journal/booking/aplicação da
  rolagem são cobertas pelo `test_forwards.py`, não
  reverificadas aqui. Restante: rolagens on-chain do WP6 no
  vencimento de 2026-12-22. 11 novos testes
  (`test_forwards_properties.py`: grade reduzida, vetores
  calculados à mão da seção 4.4 e do desenho documentado, e
  os achados medidos fixados como evidência de regressão)
  passam e o `simulate.py` sai com 0.
- Verificação por propriedades da escada de caps da Fase 3
  preparada localmente (2026-12-17, quinta parte, enquanto as
  rolagens on-chain do WP6 esperam o vencimento de
  2026-12-22): o novo
  `scripts/verify_cap_ladder_properties.py` confere a escada
  de caps de supply por moeda em `prototype/cap_ladder.py`
  (cap da Fase 3 do ROADMAP de US$ 100.000, escala por
  evidência da Fase 4 para US$ 1.000.000 e US$ 10.000.000)
  como relações no nível da especificação entre o estado
  observado antes/depois -- nenhuma função de transição é
  reimplementada como oráculo de si mesma; caps, o período
  limpo de 182,5 dias e os limiares de depeg entram como
  literais da especificação, e uma recusa só conta quando uma
  condição da especificação para ela valia no estado prévio
  observado, com atomicidade. Cobertura: tempos de promoção
  em torno das duas fronteiras de período limpo e do tier
  máximo para cada moeda (USD/EUR/BRL), grade magnitude x
  duração de depeg em torno de >100 bps / >3600 s a partir
  de estados novo, promovido e pausado por draw,
  draw/post-mortem em cada tier, `check_mint` em torno e
  muito além de cada cap, todas as 8^5 sequências de 5
  eventos mais entrelaçamentos de duas moedas com replay de
  cada journal alcançado, matriz de recusa de entrada
  malformada (bool como int incluído) e tempo não-monotônico,
  e forjas de um campo do journal com a cadeia de hashes
  recalculada; recusas contadas à parte, nunca como passes de
  propriedade. Medido: 1.614.044 verificações, 0 falhas,
  60.267 recusas; tempo mínimo da gênese ao tier máximo de
  exatamente dois períodos limpos (31.536.000 s = 365 dias);
  o cap nunca diminui, a promoção é de exatamente um tier só
  após um período limpo completo, exatamente 100 bps ou
  exatamente 3600 s nunca desqualifica, o `check_mint` nunca
  permite acima do cap do tier e o cap é exatamente
  alcançável, moedas totalmente isoladas. Achados medidos,
  não afirmados para longe: uma promoção atrasada descarta o
  tempo limpo além de um período em vez de acumulá-lo (tier
  máximo atrasado segundo a segundo; um período inteiro de
  atraso significa topo na gênese + 3 períodos); 182 depegs
  diários no quase-limite de exatamente 100 bps durando um
  dia cada nunca zeram o relógio -- o limiar é um penhasco,
  sem acúmulo abaixo dele -- enquanto um depeg
  desqualificante 1 s antes da promoção a atrasa por um
  período inteiro menos 1 s, e um draw então com espera de
  30 dias pelo post-mortem, por um período + 30 dias - 1 s;
  um draw pausa a escala, mas não a cunhagem (mints até o cap
  continuam verdadeiros durante a pausa, tier máximo
  incluído), um segundo draw durante a pausa não exige um
  segundo post-mortem, e a duração de um depeg
  desqualificante não é somada ao relógio reiniciado; forjas
  reencadeadas de campos derivados (tier/relógio/pausa/cap/
  desqualificante, 90 casos) todas falham no replay, mas 8 de
  64 forjas reencadeadas de um campo de entrada e
  alternativas estruturais consistentes com as regras
  (depeg do meio removido, depeg limpo duplicado,
  reordenação entre moedas) carregam como histórias
  alternativas, e um journal prefixo truncado carrega como o
  estado anterior -- a cadeia de hashes ancora consistência,
  não história nem comprimento, contra uma cópia externa. Um
  defeito real achado e corrigido com teste de regressão: o
  `from_dict` aceitava `version=1.0` e o construtor aceitava
  `genesis_at=True`/`1.0` junto a um journal (igualdade do
  Python) contra a forma exata do escritor; ambos agora
  exigem um int de verdade. Limites honestos: verificação
  por propriedades sobre grades e sequências curtas
  exaustivas não é prova formal nem auditoria independente --
  as auditorias da Fase 3, a verificação formal propriamente
  dita, o cap imutável de mainnet e qualquer passo em
  mainnet continuam futuros e dependentes de decisão do
  dono; fatos de draw/depeg/post-mortem e a conversão de
  supply para equivalente em USD são afirmações de quem
  chama. Restante: rolagens on-chain do WP6 no vencimento de
  2026-12-22. 12 novos testes
  (`test_cap_ladder_properties.py`: grade reduzida, vetores
  calculados à mão, achados medidos fixados como evidência
  de regressão) mais o teste de regressão em
  `test_cap_ladder.py` passam (52 testes com
  `test_composed_cap_ladder.py`) e o `simulate.py` sai com 0;
  a suíte completa do protótipo não foi rodada nesta rodada.
- Perna de oráculo SATBRL da Fase 2 prototipada localmente
  (2026-12-17, enquanto as rolagens on-chain do WP6 aguardam
  o vencimento de 2026-12-22): o novo módulo puro
  `prototype/oracle/brl_leg.py` implementa o desenho de feed
  de preços da seção 3.5 do whitepaper -- a PTAX fixa o valor
  devido, uma cotação ao vivo move o dinheiro. O preço de
  liquidação/rolagem é o BTC/BRL derivado da PTAX (centavos
  atestados de BTC/USD x micro de USD/BRL da PTAX, centavos
  exatos em inteiros, metade para o par, sem float no caminho
  derivado; R$ 511.200,00 nas taxas de desenho BTC/USD 90.000
  x USD/BRL 5,68); mint/redeem entre fixações executa na
  mediana spot ao vivo de BTC/BRL (mínimo de 3 venues
  distintas, descarte mediano de 1% reusando
  `oracle.median_discard`). A perna de referência PTAX é
  obrigatória, com checagem de frescor espelhando
  `ecb_reference_failure` (limite de 7 dias rotulado como
  escolha de desenho, sem calendário de feriados brasileiros
  codificado), e divergência derivado-vs-ao-vivo acima do
  limiar cruzado de 0,5% da seção 5 para a perna inteira,
  comparada em inteiros exatos: mediana ao vivo de
  R$ 513.756,00 (fixação +0,5% exatos, 50,00 bps) fica de pé,
  R$ 513.756,01 para. Entradas malformadas (bool, não
  positivas, perna PTAX ausente, venues de menos, fixação
  velha) param com motivos nomeados, espelhando
  `build_round`; nada registra em livro, nada assina, sem
  rede. A revisão de diversidade do oráculo está registrada
  no cabeçalho do módulo: a consulta aparada a dealers da
  PTAX (Res. BCB 45/2020) é independente dos livros de ordens
  das exchanges, agregadores que republicam a PTAX ou um
  print de venue não contam como fontes extras, a PTAX
  sozinha não pode executar mint/redeem (média diária da
  manhã publicada por volta das 13:05 de Brasília, ninguém
  transaciona nela, a fixação do fim de semana é a de
  sexta), e os riscos residuais são o atraso de publicação,
  o vão de fim de semana/feriado, a superfície de um único
  publicador da fixação e a escolha ainda aberta do lado da
  PTAX (compra/venda/ponto médio), que o módulo recebe como
  entrada de quem chama e não decide. Limites honestos: as
  tolerâncias emprestadas das pernas BTC/EUR são inferência
  para spreads de venues BTC/BRL (não medidos, nenhum feed
  ao vivo ligado); o módulo conta nomes distintos de venues e
  não pode verificar independência de operadores; a ligação
  na rodada de atestação (formato v2 inalterado) e no motor,
  um feed ao vivo de PTAX/spot e um cofre SATBRL na Signet
  continuam pendentes. 18 novos testes
  (`prototype/oracle/tests/test_brl_leg.py`: literais
  calculados à mão da seção 3.5, fronteira de divergência dos
  dois lados, PTAX velha/futura/ausente, outlier descartado,
  seleção por finalidade) passam, a suíte do oráculo passa a
  partir da raiz do repo (334 testes), a suíte completa do
  protótipo passa (747 testes) e o `simulate.py` sai com 0,
  com uma seção medida da perna de oráculo SATBRL (liquidação
  R$ 511.200,00, mediana ao vivo R$ 512.000,00, divergência
  15,65 bps).
- Perna SATBRL da Fase 2 ligada na rodada de atestação
  (2026-12-17): o `oracle.build_round` aceita as entradas
  opcionais `ptax_usd_brl_micro`, `ptax_date` e
  `btc_brl_spot_prices`; fornecer qualquer uma delas constrói
  a perna por `brl_leg.build_brl_leg` a partir dos centavos
  atestados de BTC/USD da rodada e a carrega como o campo
  aninhado `brl_leg` da rodada (centavos de liquidação,
  centavos da mediana spot ao vivo, micro/data da PTAX,
  divergência, venues mantidas/descartadas), de modo que o
  `brl_leg.select_price_cents` consome o campo como escrito.
  A `canonical_message` (chaves ordenadas, separadores
  compactos) assina a perna campo a campo; o `verify_round`
  aceita exatamente o conjunto de campos da Fase 1 ou esse
  conjunto mais `brl_leg`, e julga a perna semanticamente:
  formato exato dos subcampos, perna precificada a partir dos
  centavos de BTC/USD desta rodada, centavos de liquidação
  recalculando em inteiros exatos, data da PTAX fresca no
  momento da assinatura, mediana ao vivo dentro do limiar
  cruzado exato de 50 bps (não só o campo de bps arredondado),
  pelo menos 3 venues spot distintas entre mantidas e
  descartadas. As paradas espelham a perna EUR: PTAX velha ou
  menos de 3 venues (pré-condição) não devolve rodada;
  divergência acima de 50 bps devolve a rodada sem assinatura
  com a parada nomeada `brl: ...`. Uma rodada sem entradas
  BRL é byte-idêntica à mensagem canônica anterior à ligação
  (fixada como literal nos testes). Limites honestos,
  inalterados: as entradas vêm de quem chama -- nenhum feed
  ao vivo de PTAX/spot está ligado; qual lado da PTAX
  (compra/venda/ponto médio) o valor em micro vincula continua
  indeciso; o motor ainda não consome o `brl_leg` para
  mint/redeem e o formato da rodada v2 (`attestation_v2.py`)
  está inalterado; um cofre SATBRL na Signet continua
  pendente. 13 novos testes
  (`prototype/oracle/tests/test_brl_round_wiring.py`: literais
  calculados à mão, paradas por divergência/PTAX
  velha/venues de menos, adulteração de cada subcampo BRL,
  formatos malformados da perna falhando limpo, identidade de
  bytes sem BRL) passam, a suíte do oráculo passa a partir da
  raiz do repo (347 testes), a suíte do protótipo passa (747
  testes) e o `simulate.py` sai com 0.
- Motor da Fase 2 consome a perna SATBRL (2026-12-17): a
  rodada v2 agora também carrega a perna --
  `attestation_v2.build_round_v2` aceita as mesmas entradas
  opcionais de PTAX/spot ao vivo que `oracle.build_round` e
  `validate_round_v2` julga um `brl_leg` presente campo a
  campo (a mesma checagem semântica compartilhada), rodadas
  sem entradas BRL byte-idênticas às de antes -- porque o
  livro de booking julga rodadas v2, então uma perna que só
  a rodada v1 pudesse carregar nunca conseguiria bookar. O
  motor emulado (`prototype/engine.py`) abre cofres na moeda
  "BRL" (pin de booking "SATBRL"; `lifecycle.CURRENCIES` e o
  conjunto de moedas do Rust não são ampliados -- só
  emulação no motor) e precifica cada transição BRL a partir
  da perna da rodada bookada via
  `brl_leg.select_price_cents`: mint e redeem na mediana
  spot ao vivo (o P0 de um mint é o preço ao vivo),
  gap-settle e rolagem no preço de liquidação derivado da
  PTAX (uma rolagem vincula tanto a divisão CET de
  fechamento quanto o colateral/P0 de reabertura do sucessor
  à fixação), roll-check registrando e julgando a rolagem
  devida no preço de liquidação ao qual uma rolagem se
  vincularia. Uma rodada BRL sem perna, com perna malformada
  ou preço não positivo levanta erro antes do booking --
  rodada não queimada, nenhuma entrada no diário -- e as
  pré-checagens de faixa CET, abaixo do piso, rolagem devida
  e colateral zero leem o mesmo preço por transição que a
  etapa de aplicação usa; os formatos do diário não mudam e
  o replay recalcula os valores BRL a partir das rodadas
  consumidas (top-up forjado recusado). Preços e formatos do
  diário de USD/EUR ficam intocados. Limites honestos,
  inalterados: entradas vêm de quem chama, nenhum feed ao
  vivo de PTAX/spot; lado compra/venda/ponto médio da PTAX
  indeciso; sem BRL no lifecycle/Rust, sem cofre SATBRL na
  Signet. 9 novos testes
  (`prototype/tests/test_engine_brl.py`: literais calculados
  à mão a BTC/USD 90.000 x PTAX 5,68 = 51.120.000 centavos
  de liquidação vs 51.300.000 ao vivo, mint/redeem ao vivo,
  rolagem/gap-settle/roll-check na liquidação, recusa
  pré-booking sem perna e com perna malformada com a rodada
  ainda utilizável para um cofre USD, moeda desconhecida
  recusada, round-trip de replay e recusa de valor forjado)
  passam, a suíte do protótipo passa (756 testes) e o
  `simulate.py` sai com 0.
- Ampliação de moeda do lifecycle/Rust da Fase 2 (2026-12-17):
  BRL entra em `lifecycle.CURRENCIES` e no conjunto de moedas
  do Rust (`Currency::Brl` em `terms.rs`, byte de marca 0x42
  dos dois lados; o literal entre linguagens do id do cofre
  para os termos SATBRL do protótipo -- mint de R$ 10.000 na
  mediana spot ao vivo de R$ 513.000,00, colateral de
  1.949.317 sats/lado -- está fixado nas duas suítes de
  teste, e `oracle/dlc.vault_id` mais os conjuntos de moeda
  dos anúncios DLC/threshold ampliam junto, para nenhum lado
  nomear uma moeda que o outro recusa). O livro-razão do
  lifecycle, ainda só dry-run, precifica BRL a partir do
  `brl_leg` da rodada verificada via
  `brl_leg.select_price_cents`, o precedente do motor: o P0 de
  um mint atestado precisa ser igual à mediana spot ao vivo
  (um mint na fixação PTAX é recusado), liquidação e rolagem
  se vinculam ao preço de liquidação derivado da PTAX com o
  sucessor reabrindo na fixação, e um mint/liquidação/rolagem
  BRL contra uma rodada sem perna (um formato válido da
  Fase 1 para USD/EUR) ou com perna malformada recusa com um
  `LifecycleError` nomeado antes de qualquer registro -- nunca
  um fallback para o preço USD/EUR; os bytes do livro são
  conferidos inalterados a cada recusa. O contrato do mint
  fixture declarado pelo operador não muda para BRL, os
  formatos do registro de liquidação não mudam (o micro/data
  da PTAX ficam na rodada, que o livro não guarda -- o limite
  de fechamento de USD/EUR), o mint do `cli.py` aceita BRL, o
  cross-check do WP6 continua só USD/EUR explicitamente
  (fechos BRL ignorados, não contados e sem virar recusa) e o
  portão do par WP5 no Rust agora recusa qualquer pareamento
  que não seja um SATUSD + um SATEUR, pelo nome, também em
  builds release (era uma checagem de mesma moeda mais um
  `debug_assert`, que um par USD/BRL teria passado).
  `cap_ladder` e o seguro validam contra
  `lifecycle.CURRENCIES`, então BRL é moeda conhecida lá
  agora; os testes de moeda desconhecida deles passaram para
  JPY. Limites honestos, inalterados: entradas vêm de quem
  chama, nenhum feed ao vivo de PTAX/spot; lado
  compra/venda/ponto médio da PTAX indeciso; sem cofre SATBRL
  na Signet (`wp5.py`/`wp5_setup` continuam USD/EUR -- são o
  driver do par WP5, não o conjunto de moedas); o livro do
  lifecycle continua só dry-run. 10 novos testes
  (`prototype/tests/test_lifecycle_brl.py`: literais
  calculados à mão a BTC/USD 90.000 x PTAX 5,68 = 51.120.000
  centavos de liquidação vs 51.300.000 ao vivo -- passo CET
  99 na liquidação, usuário 1.959.113 / HP 1.939.521, rolagem
  na maturidade com colateral do sucessor 1.956.181 e aporte
  do HP de 16.660, rolagem no gatilho de -30% na fixação de
  35.784.000 -- recusa sem perna e com perna malformada com o
  livro byte-idêntico, cross-check ignorando um fecho BRL,
  moeda desconhecida ainda recusada) mais testes Rust de
  termos/oracle-set/par passam, a suíte do protótipo passa
  (766 testes), a suíte do oráculo passa a partir da raiz do
  repo (347 testes), o `cargo test` passa (110 testes) e o
  `simulate.py` sai com 0.

- Fase 2 lado da PTAX decidido: ponto médio exato
  (2026-12-17, DECISIONS.md seção 20, conselho interno
  3-0): a perna SATBRL se vincula ao ponto médio exato dos
  lados de compra e de venda da PTAX (Res. BCB 45/2020
  arts. 1-4: cotações médias de compra e de venda dos
  dealers), porque nenhuma parte do cofre compra ou vende
  dólares na fixação -- um lado sozinho pagaria a uma das
  partes uma renda sistemática de meio spread (~0,6 bps
  na diferença média de 0,012% da seção 3.5; par de desenho
  compra 5,679660 / venda 5,680340: fixação só-compra
  R$ 511.169,40, ponto médio R$ 511.200,00, só-venda
  R$ 511.230,60). Os dois lados são agora entradas
  obrigatórias nomeadas em todo lugar (`brl_leg`,
  `oracle.build_round`, `attestation_v2.build_round_v2`);
  a liquidação é `btc_usd_cents x (compra + venda) /
  2_000_000` em inteiros exatos (somas ímpares são pontos
  médios exatos de meio micro, carregados como
  `ptax_midpoint_twice_micro`), um lado ausente/malformado
  ou um par invertido (compra acima da venda) para/recusa
  pelo nome, e uma perna legada com um único
  `ptax_usd_brl_micro` ambíguo recusa na seleção, na
  verificação da rodada, no engine (antes do booking) e
  no lifecycle (antes de journalar), em vez de ser
  reinterpretada. WHITEPAPER.md/.pt-BR.md seção 3.5 e
  ROADMAP.md Fase 2 atualizados em sincronia. Limites
  honestos, inalterados: entradas fornecidas pelo chamador,
  sem feed ao vivo de PTAX/spot; sem cofre SATBRL na
  Signet; lifecycle só dry-run. 2 novos testes do oráculo
  mais casos BRL ampliados nas suítes de wiring, engine e
  lifecycle (52 testes BRL) passam, a suíte do oráculo
  passa a partir da raiz do repo (349 testes), a suíte do
  protótipo passa (766 testes) e o `simulate.py` sai com 0
  com a medição da seção 20 afirmada.

- Fase 2 adaptador de feed da PTAX (2026-12-17,
  `prototype/oracle/ptax_feed.py`): as entradas de PTAX da
  perna SATBRL agora têm um adaptador de fonte para o
  serviço OData Olinda do BCB (sem chave;
  `CotacaoDolarDia` para uma data, `MM-DD-YYYY`, `$select`
  fixando `cotacaoCompra`, `cotacaoVenda`,
  `dataHoraCotacao`). O parser é puro e testado offline:
  parsing em Decimal para nenhum float decidir, os dois
  lados convertidos para micro-unidades exatas
  (5,679660/5,680340 -> 5.679.660/5.680.340; precisão
  abaixo do micro recusa pelo nome, nunca arredonda uma
  fixação de liquidação), só o boletim "Fechamento" conta
  quando há tags `tipoBoletim`, duplicatas idênticas
  colapsam enquanto fixações divergentes recusam, um
  payload vazio de fim de semana/feriado é uma recusa
  nomeada de sem-fixação (nunca um preço carregado do dia
  anterior) e uma divergência da data esperada recusa uma
  fixação do dia errado. A saída é exatamente a tripla
  `ptax_buy_usd_brl_micro` / `ptax_sell_usd_brl_micro` /
  `ptax_date` que `build_brl_leg`/`build_round` consomem
  (teste de integração: o par de desenho liquida em
  51.120.000 centavos); `fetch_ptax` recebe um opener
  injetável e nunca é exercitado contra a rede nos
  testes. Limites honestos: o adaptador ainda não está
  ligado ao CLI de atestação, o feed ao vivo de spot
  BTC/BRL e o cofre SATBRL na Signet seguem pendentes, e
  nenhuma resposta ao vivo do Olinda foi buscada pela
  suíte de testes -- o formato do payload é o contrato
  pesquisado em 2026-12-17, testado por fixtures. 20
  novos testes offline passam (`test_ptax_feed.py`,
  literais calculados à mão).
- Fase 2 feed ao vivo de spot BTC/BRL + ligação no
  attest (2026-12-17, `prototype/oracle/btc_brl_feed.py`,
  `attest --with-brl`): o lado ao vivo da perna SATBRL
  agora tem um feed de fonte sobre quatro venues nos
  contratos pesquisados em 2026-12-17 -- tickers v4 do
  venue E (linha `BTC-BRL` por `pair`/`symbol`,
  `last` como string decimal), `ticker/price` de dados
  de mercado da venue A (`BTCBRL`), ticker v3 da venue H
  (`btc_brl`, `success` exatamente true), `ticker/24hr`
  REST v3 da venue G (endpoint público; envelope `data`
  com exatamente uma linha `btcbrl`, string aninhada
  `last_trade.price`; venue I considerada e rejeitada,
  encerrando suas operações de exchange no Brasil) --
  com parsers estritos (chaves JSON duplicadas recusam,
  símbolo/book precisa casar exatamente, o preço precisa
  ser uma string decimal simples sem sinal parseada via
  Decimal, positivo e abaixo de um teto plausível de
  R$ 1 bilhão; linhas correspondentes duplicadas e
  envelopes de erro recusam pelo nome) e agregação
  `(prices, errors)` espelhando
  `oracle.fetch_btc_usd_spot`, opener injetável e, por
  padrão, limitado e sem redirect. O adaptador da PTAX
  é ligado ao lado dele: `ptax_feed.fetch_latest_ptax`
  volta a partir da data atual em America/Sao_Paulo só
  sobre dias sem fixação (`value` vazio agora levanta a
  subclasse nomeada `NoFix`; qualquer outro erro se
  propaga imediatamente, sem passar por cima de um feed
  quebrado), no máximo 7 dias, e um intervalo todo sem
  fixação recusa nomeando o intervalo. No CLI,
  `attest --with-brl` coleta os dois lados pelo
  `attest.collect_brl_inputs` testável unitariamente e
  os passa ao `oracle.build_round`; uma falha de busca
  da PTAX para com evidência de parada (`round: None`),
  sem assinatura, saída 2, enquanto erros de spot são
  impressos como os das outras pernas e menos de 3
  venues para dentro do `build_round`. Sem a flag, o
  CLI não muda. Limites honestos: quatro venues contra
  o mínimo de três da perna -- a falha de uma venue
  ainda atende ao mínimo, duas param a perna BRL -- os
  contratos das venues são fixtures pesquisadas, sem
  nenhuma resposta ao vivo buscada ainda (verificação
  ao vivo pendente), contar nomes de venues não verifica
  por si só a independência dos operadores, e o cofre
  SATBRL na Signet segue pendente. 31 testes offline
  passam no arquivo (`test_btc_brl_feed.py`, literais à
  mão: as taxas de desenho liquidam e fazem mint/redeem
  em 51.120.000 centavos pelo coletor até o
  `build_round`).
- Fase 2 feeds SATBRL verificados ao vivo; venue H
  substituída pela venue F (2026-12-17, substituindo o
  limite de "verificação ao vivo pendente" acima): os
  quatro contratos de venues e o contrato Olinda da
  PTAX foram buscados ao vivo uma vez e responderam
  exatamente nos formatos das fixtures -- Mercado
  Bitcoin, venue A e venue G em torno de
  R$ 259,5 mil-260,6 mil, PTAX com fixação de
  2026-12-16 cotacaoCompra 5,76850 / cotacaoVenda
  5,76910. A venue H, não: o ticker `btc_brl` dela
  respondeu HTTP 400 "Unknown OrderBook btc_brl" (o
  book não existe mais lá), o que deixava só três
  venues vivas, exatamente o mínimo da perna, sem
  redundância. O ticker de mercado v5 da venue F
  (`instId=BTC-BRL`, verificado ao vivo no mesmo dia:
  `code` "0", uma linha em `data`, `instType` SPOT,
  `last` "259800" como string decimal simples) a
  substitui no `btc_brl_feed.py` com o mesmo rigor --
  envelope de erro, code que não é string, zero/duas
  linhas, instrumento errado, tipo não-SPOT e `last`
  que não é string recusam pelo nome -- restaurando
  a venue reserva. Limites honestos: verificar ao
  vivo uma vez não garante que os contratos fiquem
  (a venue H é a prova), contar nomes de venues segue
  sem verificar a independência dos operadores, e o
  cofre SATBRL na Signet segue pendente, com o
  livro-razão do lifecycle só em dry-run. 33 testes
  offline passam no arquivo (`test_btc_brl_feed.py`).
- Fase 2 caminho do cofre SATBRL na Signet preparado
  offline (2026-12-17, `prototype/wp5.py` + `wp5_setup`):
  o que bloqueava um cofre BRL era só a camada WP5 -- a
  tabela de tetos do mint escalado não tinha BRL, o
  `plan` não tinha perna BRL, todo subcomando do
  `wp5.py` limitava `--currency` a USD/EUR e o parser de
  moeda do Rust `wp5_setup` recusava `brl` (setup/
  complete/status, o anúncio DLC e a matemática do
  lifecycle já eram genéricos quanto à moeda). O BRL
  agora entra nos tetos na escala do protótipo -- mint
  de R$ 100 (10.000 centavos) à taxa de desenho da seção
  3.5, BTC/BRL R$ 511.200 (51.120.000 centavos), trava
  floor(10.000 * 1e8 / 51.120.000) = 19.561 sats/lado --
  o `plan` aceita uma perna BRL opcional precificada
  pela mediana spot ao vivo de BTC/BRL (o mint executa
  numa cotação ao vivo; a fixação derivada da PTAX
  vincula a liquidação) e reporta a falta exata por
  carteira contra as carteiras USD/EUR financiadas de
  241.111 sats (250.672 de colateral + 1.500 de taxas às
  taxas de desenho = 11.061 sats/carteira ainda a
  financiar; o teto BRL não estava no dimensionamento
  da faucet, e o plano de dois cofres não muda), todos
  os subcomandos e o parser Rust aceitam BRL como cofre
  separado (o portão do par WP5 segue exigindo um
  SATUSD + um SATEUR e recusa uma perna BRL pelo nome),
  e os registros de setup/complete BRL rotulam as fontes
  de preço da seção 3.5 (P0 mediana spot ao vivo, P1
  fixação derivada da PTAX, ambos fornecidos pelo
  operador -- este driver não busca nem verifica nenhum
  dos feeds; isso continua no `attest --with-brl`).
  Limites honestos: nada foi transmitido e nenhum cofre
  SATBRL rodou na Signet -- financiar um ainda exige
  moedas da faucet nas duas carteiras mais os passos do
  operador no runbook; o livro-razão do lifecycle segue
  só em dry-run. 5 novos testes Python (`test_wp5.py`,
  31 no arquivo: literais calculados à mão à taxa de
  desenho, à mediana ao vivo de R$ 513.000 -- mint
  10.035 no mesmo teto de 19.561 -- e à metade da taxa
  de desenho, totais/orçamento de taxas/falta do plan,
  setup + complete BRL offline na fixação PTAX pelo
  construtor Rust -- passo 99, usuário 19.660 / HP
  19.462 -- e recusa de moeda desconhecida dos dois
  lados) mais 1 novo teste Rust do binário
  (`cargo test` 111 testes) passam, e o `simulate.py`
  sai 0.
- Verificação por propriedades do motor da Fase 3
  preparada localmente (2026-12-17, oitava parte,
  enquanto as rolagens on-chain do WP6 aguardam a
  maturidade de 2026-12-22): o novo
  `scripts/verify_engine_properties.py` confere o motor
  de mint/redeem ligado ao booking em
  `prototype/engine.py` (open/mint/redeem/gap_settle/
  roll_check/roll, seções 3.2/4 do whitepaper, seções
  5/10/19 do DECISIONS.md) como relações em nível de
  especificação -- identidades contábeis, limites de
  piso racionais exatos no colateral e nas taxas de
  0,10%, relações da grade de CETs, monotonicidade,
  viradas exatas de um centavo no piso/teto de CET (P0
  ímpar incluído), nos gatilhos de rolagem de +-30%, na
  maturidade e na fronteira de colateral zero,
  atomicidade das recusas (recusas de pré-checagem não
  registram booking nem journal e não queimam a rodada;
  recusas de booking são registradas e não movem saldo),
  portões de breaker/replay/uso único, seleção de preço
  BRL ao vivo vs. liquidação e replay do journal com
  forjas de campo único com a cadeia recalculada -- sem
  reimplementar nenhuma fórmula do motor como seu
  próprio oráculo; recusas contadas à parte, nunca como
  aprovações de propriedade. Cobertura: grades de
  preço x tamanho x moeda de mint, varredura de redeem
  em [0,5x, 2,0x] de P0, grades de gap/roll/roll-check,
  a matriz completa ação x estado do cofre, matrizes de
  rodada malformada e de perna BRL, grades densas de
  preço de pré-checagem e 62 forjas de journal com
  cadeia recalculada. Medido: 49.562 checagens, 0
  falhas, 47.080 recusas; erro de peg do CET dentro de
  0,5 sat sem clamp (pior 0,499996 sat), distância ao
  CET mais próximo dentro de meio passo da grade
  (limite atingido), todo resto de piso abaixo de
  1 sat. Achados medidos, não afirmados para longe: a
  recuperação do gap é sempre estritamente abaixo do
  valor de face do peg ao preço atestado (99,9999% do
  face um centavo abaixo do piso, 2% do face a 1% de
  P0); as taxas hipotéticas redeem+mint da rolagem são
  cerca de 10x a taxa de protocolo de rolagem de 1 bp
  e o maior top-up de rolagem é metade do novo total
  (no piso de CET, fatia do HP 0); o vencimento da
  rolagem é julgado pelo signed_at da rodada, não pelo
  momento da apresentação; pré-checagens confiam no
  preço apresentado só para recusar cedo, nunca para
  aplicar, e preço negativo/zero recusa antes do
  booking em redeem/roll mas é recusa registrada de
  booking em mint/gap/roll-check; forjas de campos
  derivados com cadeia recalculada falham todas no
  replay, mas substituir outra chave de parte válida
  na entrada de abertura (2 casos) carrega como
  histórico alternativo (o pin do booking ancora o
  conjunto de oráculos, não as chaves das partes) e um
  prefixo journal+booking truncado de forma consistente
  carrega como o estado anterior. Um defeito real
  encontrado e corrigido com testes de regressão: o
  mint não tinha guarda de estado, então um sucessor de
  rolagem (aberto por continuação, com o próprio uso
  único de mint não consumido) podia mintar uma segunda
  vez, dobrando o supply e produzindo um journal que o
  próprio `from_dict` recusava recarregar; mintar um
  cofre não-unminted agora recusa antes do booking.
  Dois defeitos menores corrigidos junto: o caminho de
  reabertura idempotente vazava `booking.BookingError`
  em vez de `EngineError` (chave de parte não-bytes
  vazava `TypeError`) e o `from_dict` aceitava
  `version=1.0`. Limites honestos: verificação por
  propriedades sobre grades não é prova formal nem
  auditoria independente -- as auditorias da Fase 3 e
  qualquer passo em mainnet seguem futuros e dependem
  do dono; saldos são números de livro-razão num
  processo, sem CET concluído, sem transação construída,
  sem rollup, token ou fundos reais; a regra de booking
  é política para keepers honestos, não trava em L1;
  taxas acumulam sem divisão de destinatário e top-ups
  são números de livro-razão que ninguém provou ter
  pago. Restante: rolagens on-chain do WP6 na
  maturidade de 2026-12-22. 11 novos testes
  (`test_engine_properties.py`: grade reduzida, vetores
  calculados à mão, achados medidos pinados como
  evidência de regressão) mais 3 testes de regressão em
  `test_engine.py` passam (41 testes com
  `test_engine_brl.py`) e o `simulate.py` sai 0; a
  suíte completa do protótipo não foi rodada nesta
  rodada.

**Aceite:** as duas carteiras têm moedas da faucet; um pagamento
simples confirma na Signet; o operador consegue inspecionar qualquer
transação pela API pública.

### WP2 — Termos dos cofres e geração de CETs

**Estado: crate de cofres pronta em 2026-12-10, construtor de CETs
pronto em 2026-12-11 (`prototype/sfd-vault`, 35 testes Rust, clippy +
fmt limpos).** `VaultTerms` em satoshis
inteiros (id do cofre com a moeda marcada, para um cofre SATUSD e um
SATEUR nunca colidirem) e a grade de CETs de 301 para os dois cofres
do protótipo reproduzem cada linha de liquidação da seção 3.3 dentro
de 1 satoshi do `simulate.py` (SATUSD: 123.457 / 98.765 a −10%,
101.010 / 121.212 a +10%, 222.222 / 0 no piso de −50%, 55.556 /
166.666 no teto de +100%; SATEUR: 133.333 / 106.667, 109.091 /
130.909, 240.000 / 0, 60.000 / 180.000). A agregação de chaves MuSig2
é independente da ordem e rejeita conjuntos vazios (os mesmos dois
achados do protótipo do Satoshi Mirror). O aporte da rolagem manual é
calculado na crate: 102.857 sats no cofre SATEUR a −30% (exatamente
o valor 0,00102857 BTC do `simulate.py` — o novo lado é o colateral
floor de 171.428 sats, não a parcela arredondada do usuário, 171.429;
uma versão anterior da crate usava a parcela e retornava 102.858,
financiando o cofre reaberto 1 sat acima dos seus termos) e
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
um satoshi quebra a mensagem. O construtor manual de CETs está
pronto em 2026-12-11 (`sfd-vault/src/tx.rs`, 12 testes, o mesmo
desenho de código do `satd-vault/src/tx.rs` da execução do SATD): a
saída de financiamento e as transações das CETs são construídas
sobre o `rust-bitcoin`, o sighash Taproot BIP-341 é calculado de
duas formas (o `SighashCache` da crate `bitcoin` e um preimage
montado à mão, concordando exatamente) e fixado contra o vetor de
teste de carteira do BIP 341, e as duas partes assinam de forma
adaptadora esse sighash sob a chave agregada com o tweak Taproot —
adaptar com o segredo do oráculo produz uma testemunha válida de
caminho de chave para a CET. O tweak é calculado de três formas
(manual, crate `bitcoin`, `musig2`) e as três concordam sobre o
agregado MuSig2 dos dois cofres. O tamanho da CET agora é medido,
não estimado: 137 vB sem assinatura / 154 vB assinada para os dois
cofres (1 entrada de caminho de chave, 2 saídas P2TR). Uma correção
de fixture no caminho: a constante de teste `HP_PK` não era um
ponto da curva (sua coordenada x era um não-resíduo quadrático — a
mesma fixture ruim que a execução do SATD encontrou em 2026-12-10),
corrigida para o 2G real e fixada por um teste de regressão que
deriva as duas chaves de teste dos segredos 1 e 2. Depois vem o WP3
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

**Estado: construído em 2026-12-11 (`prototype/oracle/`, só biblioteca
padrão do Python, 23 testes offline; primeira rodada ao vivo assinada
e verificada no mesmo dia).** BTC/USD é o TWAP de 1 hora das medianas
por minuto (candles venue B/venue C/venue D; spot da venue A tentado
e bloqueado por região, HTTP 451, regra de 3 de 4). EUR/USD é a
mediana da taxa de referência diária do BCE e de dois feeds
comerciais ao vivo (venue C, venue D), rejeição de 0,5%, perna do BCE
obrigatória. BTC/EUR é derivado (BTC/USD / EUR/USD, §3.4); a mediana
spot direta de BTC/EUR é a conferência independente — divergência
acima de 0,5% entre o EUR/USD implícito spot e o atestado para a
rodada sem assinatura. Primeira rodada ao vivo, 2026-12-11 12:08 UTC:
TWAP BTC/USD US$ 46.874,73, EUR/USD 1,082300 (BCE 1,0855 de
2026-12-10, a 0,30% da mediana, mantido), BTC/EUR derivado
€43.310,29, divergência do cruzamento de 0,11 bps, assinatura
verifica. Limitação honesta: a perna do BCE é uma referência diária,
então a perna EUR/USD é uma mediana spot ancorada nela, não um TWAP
de 1 hora; um TWAP intradiário de FX exige feed comercial (compra da
Fase 2, não decidida aqui). Agregadores de taxas de referência
(an ECB-rate aggregator, another reference-rate aggregator) foram testados e excluídos por não serem
independentes da perna do BCE. Chave de teste do oráculo fora do
repositório (`~/.config/sfd-oracle/`, modo 0600); chave pública em
`prototype/oracle/RUNBOOK.md`. Endurecimento do verificador em
2026-12-12 (4 testes a mais do oráculo, 1 teste de integração do
WP4): o `verify_round` dizia conferir o horário da assinatura, mas
nunca conferia, e aceitava janela de TWAP de qualquer tamanho --
uma janela de 60 segundos validamente assinada (um preço spot) ou
de 24 horas (uma média vencida) verificava, o `signed_at` podia ser
0 ou uma semana no futuro (o livro-razão o usa como identidade da
rodada e como horário de criação da rolagem), a mesma venue listada
três vezes cumpria o mínimo de três fontes, e uma divergência de
cruzamento negativa passava pelo limite de parada. Agora o
verificador fixa a janela em exatamente 3.600 s, exige `twap_end
<= signed_at <= agora`, conta venues conhecidas distintas por
perna e exige divergência em [0, 50] bps; o produtor para diante
de janela fora de 1 hora em vez de assiná-la. Depois vem o WP4
(CLI + ledger).
A metade de anúncio/atestação DLC chegou em 2026-12-13
(`prototype/oracle/dlc.py`, 7 testes offline): um anúncio assinado
por evento de liquidação de cofre (chave do oráculo + ponto de nonce
novo, forma comprimida com y par, descritor da grade) e a revelação
por resultado `s_m = k + e_m*x`, que completa exatamente a CET
atestada. Duas restrições são impostas, não só documentadas: uma
revelação por nonce, para sempre, via um registro de nonces usados
que queima o nonce antes da revelação (duas revelações sob um nonce
recuperam a chave do oráculo — medido nos testes — e, como a
mensagem do resultado liga o id do cofre, SATUSD e SATEUR precisam
ser anunciados sob nonces diferentes, ou liquidar os dois vaza a
chave); e chaves com y par, porque o oráculo Python x-only
normaliza a paridade dos segredos enquanto a pré-assinatura Rust usa
a paridade da chave comprimida, então `presign_all_cets` agora recusa
chaves de oráculo/nonce com y ímpar na montagem. O vetor fixado
entre linguagens (SATUSD do protótipo, passo 120) pegou um bug real:
o desafio Rust usava `Scalar::reduce_from`, que no crate `secp` é
`(hash mod (n-1)) + 1`, não o `hash mod n` do BIP 340 — cada ponto
de resultado estava deslocado de exatamente `P` em relação à
revelação de um oráculo DLC padrão, internamente consistente e
silenciosamente incompatível. Corrigido para
`MaybeScalar::reduce_from`; Python e Rust agora concordam byte a
byte em mensagem, ponto de resultado e segredo revelado. Limite do
protótipo registrado: a mensagem de resultado específica do cofre
significa que o oráculo sabe qual cofre está atestando; uma
atestação discreta de resultado-preço (decomposição em dígitos) é
trabalho de desenho da Fase 2. A queima durável do nonce chegou em
2026-12-14 (1 teste de oráculo a mais, 37 no total): a queima
escrevia por um `<registro>.tmp` previsível, sem trava e sem fsync,
então um symlink plantado ali era seguido (alvo sobrescrito, o
registro deixado como symlink para ele), duas atestações
concorrentes podiam ler o livro vazio e revelar as duas sob um
nonce, e uma queda de energia após o rename podia ressuscitar o
livro anterior à queima — cada caso uma segunda revelação
recuperando a chave do oráculo, reproduzido antes da correção.
Ler-checar-escrever agora roda sob flock exclusivo no diretório do
registro, o livro novo vai para um arquivo temporário exclusivo
0600 ali, recebe fsync, é renomeado sobre o registro, e o
diretório recebe fsync; um registro que é ele mesmo um symlink é
recusado de saída. A recuperação da atestação chegou em 2026-12-14 (1 teste de oráculo a mais, 38 no total): a queima registrava só evento/cofre/mensagem e um segundo `attest()` — mesmo para o mesmo resultado — era recusado, então uma queda ou perda da saída depois da queima, com o segredo do nonce destruído como manda o runbook, deixava o cofre preso no timelock de reembolso embora o oráculo tivesse atestado (reproduzido). A queima agora registra o resultado e o segredo de atestação (público depois de revelado; nunca o segredo do oráculo/nonce) antes de a revelação sair do processo, reemitir o mesmo resultado devolve a atestação registrada idêntica, e `recover_attestation` a relibera sem precisar de segredo, reverificada contra o anúncio; um segredo registrado substituído, um resultado cuja mensagem não recomputa, uma queima legada e qualquer resultado diferente são recusados. As escritas exclusivas de chave/evidência chegaram em 2026-12-14 (1 teste de oráculo a mais, 39 no total): o `keygen` checava `exists()` e depois escrevia o segredo com `write_text`, então um symlink pendurado no caminho da chave lia como ausente e o segredo era escrito através do link, o arquivo ficava no modo do umask até um chmod posterior, e um segundo keygen podia substituir a chave cuja metade pública acabara de ser impressa para fixação; a evidência da rodada sobrescrevia numa reexecução no mesmo segundo (tudo reproduzido). A criação agora é a checagem (`O_EXCL|O_NOFOLLOW`, modo 0600 desde o primeiro byte, arquivo e diretório com fsync), a evidência pega o próximo sufixo livre em vez de sobrescrever ou seguir um link plantado, e carregar o segredo recusa arquivo de chave com symlink ou acessível por grupo/outros.

- O oráculo publica dois preços por rodada: BTC/USD (direto — mediana
  do conjunto de exchanges da §5: venue A, venue B, venue C,
  venue D) e EUR/USD (cruzamento — taxa de referência do euro do BCE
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

**Estado: primeira fatia construída em 2026-12-11
(`prototype/cli.py` + `prototype/lifecycle.py`, 10 testes offline,
só dry-run).** O livro-razão JSONL append-only é encadeado por
hash (adulteração detectada na leitura) e reconstrói cada estado de
cofre por replay; a matemática inteira espelha o crate Rust
exatamente (colateral floor, liquidação round-half-up, pagamento
pela CET mais próxima com o desvio de grade registrado). `mint` /
`status` / `settle` / `roll` rodam pela CLI; settle e roll só são
aceitos contra rodada assinada do oráculo que passe no
`oracle.verify_round`, preço fora da faixa de CETs é recusado,
segundo fechamento é recusado, e a rolagem registra o aporte do HP
antes de qualquer assinatura (102.857 sats no cofre SATEUR do
protótipo a −30%, o valor do WP6, com o excesso de 1 sat do usuário
registrado, não descartado). Verificado de ponta a ponta contra o
primeiro atestado ao vivo (2026-12-11: settle dry-run do SATEUR no
BTC/EUR derivado de € 43.310,29, passo CET 4, desvio de grade de
−123 sats). Escopo honesto: esta fatia não constrói transação, não
assina nada e não transmite nada — `--broadcast` é recusado
explicitamente, as entradas registram `mode: dry-run` e ids de
transação nulos. A visão da cadeia somente-leitura chegou em
2026-12-11 (`prototype/chainview.py`, 9 testes offline,
`cli.py chain-status`): saldos confirmado/mempool das duas carteiras
via explorer A com fallback explorer B (fonte registrada,
payloads malformados e queda total falham fechado, fundos em mempool
nunca contam para a prontidão), julgados contra a necessidade de
241.111 sats por carteira; saída 0 só quando as duas carteiras estão
prontas, 3 quando não. Primeira execução ao vivo em 2026-12-11: 0
sats confirmados nas duas carteiras, falta de 241.111 sats em cada —
o bloqueio da faucet segue o mesmo, agora verificável por máquina em
vez de copiado à mão. Segunda fatia construída em 2026-12-12 (mais
7 testes offline, 26 no WP4): o mint é vinculado ao oráculo do
mesmo jeito que settle/roll — com atestado, o P0 tem de ser
exatamente o preço atestado, e um P0 de fixture afirmado pelo
operador é rotulado `operator-asserted-fixture` no livro-razão (a
CLI recusa um sem rótulo); as taxas de mint/redeem (0,10% cada,
whitepaper seção 4.1) são registradas em satoshis junto a cada
mint e liquidação, com o líquido do usuário após a taxa de redeem
(taxa de mint SATEUR 120 sats, SATUSD 111; settle SATUSD a +10%:
bruto 101.010, taxa 101, líquido 100.909), enquanto a divisão da
CET segue bruta — quem recebe a taxa, e se a rolagem cobra as duas
pernas, seguem decisões abertas da Fase 2, registradas, não
adotadas; uma rolagem para cima no gatilho de +30% retira o excesso
do HP (55.385 sats no cofre SATEUR do protótipo); e
`cli.py cross-check` pré-constrói a aritmética do cross implícito
do WP6 sobre o livro-razão (fechamentos SATUSD+SATEUR na mesma
rodada, desvio dentro do limite de 0,5%; rodadas diferentes
recusadas) — um harness offline de consistência, já que o BTC/EUR
é derivado, não o aceite on-chain do WP6, que segue travado nas
moedas da faucet.
Fixação da chave do oráculo em 2026-12-12 (mais 4 testes, 30 no
WP4): a chave do oráculo é fixada no livro-razão
(`cli.py pin-oracle`) antes de qualquer mint/settle/roll atestado,
porque um `--oracle-pubkey` por chamada se autofixa — qualquer
chave nova poderia assinar um preço falso e a verificação
concordaria que o assinante era a chave entregue a ela. Livros sem
fixação e assinantes não fixados são recusados sem mudar o estado,
refixar uma chave diferente é recusado (rotação significa um livro
novo, ou o conjunto FROST da Fase 2), o assinante é registrado em
cada lançamento atestado e `status` sinaliza lançamentos legados
com assinante ausente ou divergente.
Validação das chaves das partes em 2026-12-12 (mais 1 teste no WP4,
32 no total; mais 1 teste Rust, 36 no total): o mint só conferia se
cada chave pública tinha 33 bytes, então a mesma chave dos dois
lados (o 2-of-2 colapsando numa parte só com as duas cotas, capaz
de gastar o cofre sozinha), bytes lixo, prefixo errado e uma
coordenada x fora da curva registravam cofres abertos para os quais
não existe agregado MuSig2 — reproduzido antes da correção. As
duas camadas agora recusam sem mudar o estado (`lifecycle.py`
confere prefixo, x < p e x^3+7 resíduo quadrático, além de usuário
!= HP; `VaultTerms::new` analisa as duas chaves com `secp256k1` e
recusa chaves idênticas), e `status` sinaliza mints anteriores à
proteção ou editados à mão como `invalid_party_key_vaults`.
Re-derivação do registro de mint em 2026-12-13 (mais 2 testes no
WP4, 42 no total incluindo os 8 do preflight): a cadeia de hashes
não torna um registro de mint verdadeiro — inflar colateral/total
10x e recalcular a cadeia repetia limpo e a liquidação pagava ao HP
2.121.210 sats de um cofre de 222.222 sats, reproduzido antes da
correção. Cada registro de mint agora se re-deriva no replay (id do
cofre, colateral, total, maturidade, taxa de mint registrada; mints
duplicados e `rolled_from` sem mint anterior divergem; registros
legados julgados pelos campos que carregam), `status` sinaliza
`mint_record_mismatch_vaults`, settle/roll/cross-check recusam um
cofre divergente, e o replay não quebra mais com registro editado
à mão.
Re-derivação do registro de fechamento em 2026-12-13 (mais 2
testes no WP4, 44 no total): a proteção do mint deixava o registro
de settle/roll confiado como gravado — reescrever o pagamento do
SATUSD para usuário 222.222 / HP 0 e recalcular a cadeia repetia
limpo sem sinalização no status, o cross-check do WP6 ainda
passava, e um segundo fechamento acrescentado à mão sobrescrevia
o primeiro no replay, tudo reproduzido antes da correção. Cada
registro de fechamento agora se re-deriva dos termos do mint e do
preço atestado registrado (moeda, passo/preço/pagamentos do CET,
divisão exata, desvio da grade, taxa de resgate registrada;
assinante igual à chave do oráculo fixada antes do fechamento;
sem segundo fechamento, sem fechamento de cofre sem mint, sem
txid de liquidação alegado em dry-run), e uma rolagem re-deriva
ainda o novo P0/colateral/aporte/excesso e precisa ser seguida
por um mint sucessor que corresponda a eles. `status` sinaliza
`close_record_mismatch_vaults`, o cross-check recusa um
fechamento divergente e o sucessor de uma rolagem divergente não
fecha. Limite honesto: a rodada do oráculo em si não fica gravada
no livro-razão, então isso prova que o registro é internamente a
liquidação que os termos implicam ao preço registrado, não que o
oráculo fixado atestou aquele preço — isso continua sendo o
portão `verify_round` no momento do fechamento.
Re-derivação do registro de pin e da proveniência do mint em
2026-12-13 (mais 2 testes no WP4, 46 no total): o registro de pin
em si ainda era confiado como gravado — `pinned_oracle_pubkey`
retornava o ÚLTIMO registro de pin, então um segundo
`pin-oracle` acrescentado à mão substituía silenciosamente a
raiz de confiança e um mint e um settle atestados por um
atacante eram aceitos (o settle sinalizado só depois, porque a
checagem de fechamento lia o primeiro pin), e um mint fixture
re-rotulado `oracle-attestation` com um txid de financiamento
inventado repetia limpo, tudo reproduzido antes da correção.
Agora o primeiro pin é o pin, um segundo pin ou um pin malformado
(não-ponto) sinaliza `oracle_pin_mismatch_entries` e toda
transição recusa enquanto um existir, fixar uma chave não-ponto é
recusado na escrita, e a proveniência do mint se re-deriva nos
formatos exatos que `mint()` grava (dry-run, sem txid de
financiamento, formatos fixture/atestado/sucessor-de-rolagem com
assinante igual ao pin vigente antes do mint e `signed_at` não
posterior à criação). Mesmo limite honesto dos fechamentos: a
rodada não fica gravada, então um re-rótulo nomeando o pin com
`signed_at` anterior à criação é, internamente ao registro, um
mint atestado.
Re-derivação de registro desconhecido e de formato exato em
2026-12-13 (mais 4 testes no WP4, 50 no total): um registro
acrescentado à mão de um tipo que nenhum escritor emite (um
"transfer" em modo live) repetia invisível, e o mesmo valia para
campos extras num tipo conhecido — um mint editado à mão para
carregar "beneficiary", "live_payout_address" ou até
"private_key" (que o `append()` recusa, mas uma edição à mão que
recomputa a cadeia contorna), tudo reproduzido antes da correção.
Tipos desconhecidos sinalizam `unknown_record_entries`; todo
registro conhecido agora precisa carregar exatamente os campos
que seu escritor emite (campos legados de taxa podem faltar,
nunca sobrar, inclusive no sub-registro de liquidação) ou
sinaliza `unaudited_field_entries`; toda transição recusa
enquanto qualquer um existir, e formatos malformados sinalizam
em vez de derrubar o `status`.
Gate de gatilho de rolagem em 2026-12-13 (mais 2 testes no
WP4, 52 no total): o motivo pelo qual um cofre pode rolar não
era verificado — o whitepaper rola a cada 7 dias com rolagem
antecipada a ±30% do P0 (seções 3.2/9), mas `roll()` aceitava
qualquer preço atestado a qualquer momento, então uma rolagem
a +1% um dia após o mint reabria com P0 novo e vencimento
novo (taxas registradas, não cobradas enquanto essa questão
da Fase 2 está aberta) e o sucessor podia ser datado antes da
atestação, tudo repetindo sem sinalização, reproduzido antes
da correção. Agora a rolagem só é devida no gatilho de ±30%
ou no vencimento/após ele, o sucessor não pode anteceder a
atestação, a re-derivação de fechamento julga os dois (uma
rolagem antecipada acrescentada à mão sinaliza
`close_record_mismatch_vaults` e o sucessor não pode fechar),
e o settle continua a qualquer momento como a saída de resgate
da seção 4.1.
Solidez do livro-razão no preflight em 2026-12-13 (mais 2 testes,
54 no total): o `preflight.py` julgava o livro-razão só pela
cadeia de hashes, então um "transfer" em modo live acrescentado
à mão (cadeia recalculada) repetia limpo e o portão do WP5
considerava o livro-razão ok enquanto toda transição do ciclo
de vida o recusava, reproduzido antes da correção. A checagem
do livro-razão agora exige também todos os flags de `status()`
vazios (re-derivação de mint/fechamento/pin, registros
desconhecidos/não auditados, chaves das partes,
assinante-versus-pin) e nomeia os flags quando bloqueia.
Identidade do portão de financiamento em 2026-12-13 (mais 4
testes, 58 no total): o portão contava endereços, não
carteiras — o mesmo endereço financiado nos dois papéis lia
pronto com metade das moedas (um saldo de 241.111 sats contado
duas vezes), um mapa vazio ou de uma carteira só era
vacuamente pronto, e o preflight confiava no flag `ready`
declarado em vez dos números, tudo reproduzido antes da
correção. `funding_status` agora exige exatamente os papéis
`sfd-user` e `sfd-hp` em dois endereços Signet `tb1`
distintos e com checksum válido (v0 bech32 / v1 bech32m; um
endereço de mainnet, um checksum com erro de digitação ou uma
string em forma de caminho nunca chega à API), um payload
cujos gastos confirmados excedem o financiamento confirmado é
recusado como endpoint quebrado, e o preflight re-deriva a
prontidão dos números confirmado/falta por carteira em vez do
flag.
Consistência do payload de financiamento em 2026-12-13 (mais 3
testes, 61 no total): os próprios números não precisavam ser
possíveis — um payload declarando 241.111 sats financiados em
zero transações e zero saídas financiadas lia pronto, as
contagens de txo da Esplora podiam faltar por completo, a
mempool podia gastar mais saídas e sats do que jamais financiou
o endereço, e o preflight aceitava números do mesmo endereço
nos dois papéis ou de uma fonte inventada, tudo reproduzido
antes da correção. `parse_address_stats` agora exige as duas
contagens de txo, recusa somas sem as saídas (ou saídas sem as
transações) que as carregam, recusa gastos — confirmados, e
confirmados-mais-mempool juntos — acima do financiamento que
poderia pagá-los, e recusa um saldo confirmado acima da oferta
total; o preflight também re-deriva o endereço WP1 de cada
papel, a necessidade exata de financiamento e uma fonte de
endpoint conhecida.
Corroboração de financiamento entre endpoints em 2026-12-13 (mais
3 testes, 64 no total): `address_status` devolvia a primeira
resposta válida, então um endpoint declarando os 241.111 sats
confirmados completos liberava o WP5 enquanto o outro endpoint —
nunca consultado — reportava uma carteira vazia, reproduzido
antes da correção. Agora todos os endpoints são consultados e o
veredito é o menor saldo confirmado que qualquer um deles
reportar, com os números por endpoint carregados em `sources`; o
preflight re-deriva esse mínimo (só endpoints conhecidos,
`source` nomeando um endpoint que o reportou), então um endpoint
divergente não pode mais ficar escondido atrás de um número
declarado maior. Divergência só pode bloquear, nunca financiar.
Portão de corroboração completa em 2026-12-13 (mais 3 testes,
67 no total): o silêncio não bloqueava — um endpoint declarando
a necessidade completa enquanto o outro errava ainda lia pronto
para as duas carteiras, contra a mitigação "nunca depender de
um só" da tabela de riscos, reproduzido antes da correção. Uma
resposta única ainda reporta saldo e falta, mas a prontidão
agora exige que todos os endpoints configurados respondam
validamente (`corroborated`, com `endpoint_errors` nomeando
quem não respondeu), rótulos ou bases de endpoint duplicados
são recusados para que um endpoint listado duas vezes não seja
corroboração, e o preflight re-deriva que `sources` cobre
todos os endpoints conhecidos.
Leitura JSON estrita em 2026-12-13 (mais 1 teste no WP4, 68 no
total; mais 1 teste no oráculo, 31 no total): cada re-derivação
acima julga o registro já interpretado, mas o parser do Python
fica com o último valor em nomes de objeto duplicados (a seção
4 do RFC 8259 deixa esse comportamento imprevisível), então uma
linha do livro-razão carregando `"kind": "transfer"` antes do
pin real carregava como o pin sem nenhuma marcação, e o
registro de nonces usados do oráculo carregando o livro
queimado primeiro e um `"used_nonce_pubkeys": {}` vazio depois
carregava como registro vazio — desqueimando um nonce, após o
que uma segunda revelação recupera a chave do oráculo, ambos
reproduzidos antes da correção. Linhas do livro-razão, arquivos
de atestação do CLI e o registro agora são interpretados de
forma estrita (nomes duplicados em qualquer profundidade e as
constantes não-JSON NaN/Infinity recusados, texto malformado
como erro nomeado, o escritor recusa emitir NaN), e o registro
precisa carregar exatamente o formato do seu escritor, com
chaves de nonce canônicas em minúsculas e y par — uma chave em
maiúsculas nunca casaria com a chave do anúncio que `attest`
procura — e registros-objeto; qualquer outra coisa recusa antes
de qualquer revelação, arquivo intacto.
Interpretação estrita em todas as fronteiras restantes em
2026-12-13 (mais 1 teste no WP4, 69 no total; mais 2 testes no
oráculo, 33 no total): a leitura estrita acima cobria o
livro-razão, os arquivos de atestação do CLI e o registro, mas
os outros bytes a partir dos quais um veredito é julgado ainda
ficavam com o último valor — um payload de endpoint carregando
um `"chain_stats"` vazio primeiro e um financiado depois lia
pronto com exatamente 241.111 sats (os dois endpoints servindo
os mesmos bytes ambíguos corroborariam isso), um ticker
carregando `"last"` duas vezes lia o preço que viesse depois,
`{"last": NaN}` virava um preço NaN que envenenava a mediana
até um fallback NaN, o parser do BCE ficava com o primeiro de
dois cubos USD em silêncio, um arquivo de chave carregando
`"secret_hex"` duas vezes assinava com o segredo que viesse
depois, e o `attest verify` verificava um arquivo com campo
duplicado que o CLI do ciclo de vida recusa (tudo reproduzido).
Payloads de endpoint, feeds de exchanges, o arquivo de chave
do oráculo (formato exato do escritor, segredo de 32 bytes) e
o `attest verify` agora são interpretados de forma estrita; o
parser do BCE exige exatamente um cubo datado e um cubo USD; e
os assinantes canônicos e escritores de atestação recusam
emitir NaN. Um payload ambíguo é um endpoint/fonte que falhou,
nunca um saldo ou um preço.
Formato exato dos artefatos do oráculo e frescor do BCE em
2026-12-13 (mais 2 testes no oráculo, 35 no total): a rodada
carregava `ecb_reference_date`, mas nada julgava o campo, então
uma rodada validamente assinada ancorada numa referência de
2015 (ou nula, ou lixo) verificava limpa, e o mesmo valia para
campos extras, venues descartados inventados e um venue ao
mesmo tempo mantido e descartado; o anúncio também aceitava
campos extras, `event_id` ausente/não-string, `announced_at`
no/após o vencimento e hex em maiúsculas (que `attest` e o
registro de nonces usados comparam com minúsculas, então
verificava limpo e quebrava na hora do uso) — tudo
reproduzido. Rodadas e anúncios agora precisam carregar
exatamente os campos do escritor em forma canônica, os livros
de fontes precisam ser consistentes (venues conhecidos, sem
duplicatas, sem sobreposição mantido/descartado), e a data de
referência do BCE precisa ser uma data real dentro de 7 dias
da assinatura (o BCE publica por volta das 16:00 CET só em
dias úteis TARGET; o maior hiato ordinário é a Páscoa, a taxa
de quinta em vigor na manhã de terça, 5 dias) — o produtor
para numa referência velha em vez de assiná-la. O `attest`
também recusa resultados não inteiros em vez de truncar o
passo 120.9 na revelação do passo 120.
Append durável e exclusivo entrou em 2026-12-14 (3 testes WP4 a
mais, 73 no total): todas as re-derivações acima julgam os
registros depois que eles estão no livro-razão, mas o append em
si era um `open("a")` com buffer, sem lock e sem fsync — dois
processos da CLI carregados do mesmo retrato acrescentavam o
mesmo `seq` encadeado ao mesmo `prev_hash`, bifurcando a cadeia
a ponto de o livro-razão nem carregar mais; um symlink pendurado
plantado no caminho do livro-razão era seguido e a trilha de
auditoria era criada no alvo dele; e uma queda de energia podia
perder o último registro enquanto o operador acreditava que ele
estava gravado (tudo reproduzido). O append agora roda sob um
flock exclusivo no diretório do livro-razão, relê os registros
em disco e recusa a partir de estado velho em vez de bifurcar
(recarregar e repetir a transição), escreve a linha numa única
escrita `O_APPEND|O_NOFOLLOW` (livro-razão novo criado 0600,
livro-razão symlink recusado na carga e no append) e faz fsync
do arquivo e do diretório antes de assumir o registro em
memória. Uma queda no meio da escrita ainda pode rasgar a linha
final; a carga estrita então recusa o livro-razão inteiro em vez
de repetir um histórico parcial.
Portão de forma de caminho no preflight entrou em 2026-12-14
(1 teste WP4 a mais, 74 no total): o preflight do WP5 julgava a
chave do oráculo e o livro-razão com `exists()` + `stat()`, que
seguem links — um symlink para um arquivo de chave 0600 passava
enquanto o `load_secret` o recusa com `O_NOFOLLOW`, um FIFO em
modo 0600 passava enquanto o assinante travaria lendo ele, e um
symlink pendurado no caminho do livro-razão lia como "ausente,
tudo bem antes da primeira cunhagem" enquanto o primeiro append
o recusa (tudo reproduzido). As duas checagens agora usam
`lstat` e recusam symlinks e arquivos não regulares, então o
preflight espelha os portões de carga/append/assinatura que ele
representa e não pode chamar o WP5 de pronto em caminhos que
esses portões vão rejeitar.

Visão corroborada de UTXOs entrou em 2026-12-14 (1 teste WP4 a
mais, 75 no total): o `funding_psbt` recebe UTXOs explícitos da
carteira e seu portão de recebimento diz que esses inputs devem
vir da própria carteira da parte ou da visão corroborada da
cadeia, mas a visão da cadeia só lia saldos — uma visão de
financiamento pronta não carregava nenhum outpoint, valor ou
script para construir, então a única rota do operador era copiar
outpoints à mão de um explorador (reproduzido). O `cli.py
chain-utxos` (`chainview.utxo_status`) é essa fonte: cada
endpoint é perguntado pelas estatísticas do endereço e pelo
conjunto de UTXOs, o conjunto confirmado deve somar e contar
exatamente o saldo confirmado do próprio endpoint, todos os
endpoints devem concordar exatamente no conjunto confirmado, o
scriptPubKey é derivado do endereço (nunca tirado do payload),
UTXOs de mempool são a interseção do que os endpoints veem e
nunca contam para a necessidade, e nenhum outpoint confirmado
pode ser reivindicado pelas duas carteiras. Uma resposta única
ou divergente reporta o conjunto conservador, mas nunca lê
pronto. Checagem ao vivo em 2026-12-14: as duas carteiras
corroboradas em 0 sats confirmados, exit 3 — o bloqueio do
faucet continua o mesmo.

Visão corroborada de transação entrou em 2026-12-14 (3 testes
WP4 a mais, 78 no total): o aceite do WP5 precisa verificar
cada txid pela API pública e, antes de transmitir um CET ou
reembolso, que a saída de financiamento continua não gasta (os
portões Rust de transação completa explicitamente não checam
isso), mas nenhuma ferramenta lia uma transação — `cli.py
chain-tx` não era um comando, então a única rota era olhar um
explorador (reproduzido). O `chainview.tx_status` pergunta a
cada endpoint pela transação, seus outspends e a altura da
ponta; a resposta deve nomear o txid pedido, os inputs devem
ser outpoints distintos e não da própria transação, a taxa deve
re-derivar exatamente como inputs menos outputs, os outspends
devem cobrir exatamente os outputs (um gasto em mempool conta
como gasto, um gastador que é a própria transação recusa) e as
confirmações re-derivam como ponta menos altura do bloco mais
um. Pronto exige que cada endpoint responda e concorde
exatamente na visão canônica, a transação confirmada e qualquer
output de `--require-unspent-vout` (0 para a saída de
financiamento de um cofre) não gasto; uma resposta única ou
divergente reporta a visão conservadora, nunca pronto.
Checagem ao vivo em 2026-12-14: uma transação real da Signet na
ponta 335117 leu corroborada pelos dois endpoints, 1
confirmação, taxa de 17 sats re-derivada, output 0 não gasto,
exit 0; as duas carteiras do SFD continuam em 0 sats, então o
bloqueio do faucet continua o mesmo.

Consistência script/endereço e cronologia do gastador entraram
em 2026-12-14 (mesmos 78 testes WP4, teste de payload malformado
estendido): o `parse_tx` aceitava um output cujo
`scriptpubkey_address` nomeava o sfd-user enquanto seu script
pagava outro programa witness — a visão corroborada podia ler
"troco de volta ao sfd-user" para moedas que o script manda
para outro lugar — e um gastador confirmado na altura 999
contra uma ponta de 105 ainda lia pronto (ambos reproduzidos).
Um endereço presente agora deve re-derivar exatamente do seu
script (P2PKH/P2SH base58check, witness bech32/bech32m; um
script sem forma de endereço, como OP_RETURN, não pode carregar
um), fixado pelo vetor clássico P2PKH de testnet, e por
endpoint um gastador confirmado exige a transação confirmada
na altura do gastador ou abaixo, ela mesma na ponta ou abaixo.
Checagem ao vivo em 2026-12-14: cinco transações reais da
Signet do bloco da ponta leram corroboradas pelos dois
endpoints sob o novo portão; as duas carteiras do SFD continuam
em 0 sats, então o bloqueio do faucet continua o mesmo.

Amarração do output esperado entrou em 2026-12-14 (1 teste WP4
a mais, 79 no total): a corroboração sozinha não dizia que a
transação era a combinada — um output 0 confirmado e não gasto
pagando outro programa Taproot, ou 2*C raspado em um sat, lia
pronto, deixando o operador conferir script e valor contra os
termos do cofre no olho (reproduzido).
`tx_status(expected_output=(vout, scriptpubkey, value_sats))` —
CLI `--expect-vout/--expect-script/--expect-value-sats`, os três
juntos ou recusado — amarra um output ao script e ao valor
combinados; divergência é corroborada, mas nunca pronta, e
expectativas malformadas recusam antes de qualquer endpoint ser
consultado.

Amarração do conjunto exato de outputs entrou em 2026-12-14 (1
teste WP4 a mais, 80 no total): um único output amarrado ainda
não era a transação combinada — um CET cujo pagamento ao usuário
batia exatamente enquanto o pagamento ao HP pagava outro
programa lia pronto, e uma transação de financiamento com o
troco desviado também leria (reproduzido).
`tx_status(expected_outputs=[(vout, scriptpubkey, value_sats),
...])` — CLI `--expect-output VOUT:SCRIPT:VALUE_SATS`, repetido
uma vez por output — precisa nomear todos os outputs
exatamente: mesma quantidade, vouts distintos cobrindo todos os
outputs, cada script e valor exatos, de modo que um segundo
pagamento desviado ou um output extra sem nome é corroborado,
mas nunca pronto. É a forma que o aceite do WP5 usa para CET,
reembolso, roll e financiamento com troco; a forma de um único
output fica para o output de financiamento sozinho, e as duas
formas não podem ser combinadas.

Amarração do conjunto exato de inputs entrou em 2026-12-14 (1
teste WP4 a mais, 81 no total): outputs exatos ainda não diziam
que as moedas combinadas foram gastas — uma transação em forma
de CET pagando os dois pagamentos exatamente enquanto gastava
um UTXO sem relação em vez do outpoint de financiamento lia
pronta, e outra gastando o outpoint de financiamento mais um
input extra de 100.000 sats queimado na taxa também lia (ambos
reproduzidos). `tx_status(expected_inputs=[(vin, prev_txid,
prev_vout, scriptpubkey, value_sats), ...])` — CLI
`--expect-input VIN:PREV_TXID:PREV_VOUT:SCRIPT:VALUE_SATS`,
repetido uma vez por input — precisa nomear todos os inputs
exatamente: mesma quantidade, vins e outpoints distintos
cobrindo todos os inputs, cada script e valor do prevout
exatos, de modo que um input errado ou extra sem nome é
corroborado, mas nunca pronto, e a taxa fica fixada pelos
inputs combinados menos os outputs combinados. O aceite do WP5
o combina com o conjunto de outputs: CET/reembolso nomeiam o
único outpoint de financiamento, o financiamento nomeia os
UTXOs combinados das carteiras.

Amarração do cabeçalho entrou em 2026-12-14 (1 teste WP4 a
mais, 82 no total): inputs e outputs exatos ainda não diziam
que o tempo combinado valeu — uma transação em forma de
reembolso gastando o outpoint de financiamento e pagando os
dois lados exatamente, mas com locktime 0 e sequence final
(`0xffffffff`, que desliga o nLockTime por completo) em vez
do locktime de vencimento combinado e `0xfffffffe`, lia
pronta, um desenrolar antecipado ao par indistinguível na
checagem de aceite do reembolso combinado (reproduzido).
`tx_status(expected_version=..., expected_locktime=...,
expected_sequences=[...])` — CLI `--expect-version`,
`--expect-locktime` e `--expect-sequence` repetível (decimal
ou hex `0x`, uma vez por input na ordem dos vins, conjunto
completo) — amarra o cabeçalho exatamente: versão 2,
locktime 0 e sequences finais para financiamento/CET/roll, o
locktime de vencimento com `0xfffffffe` para um reembolso, de
modo que um reembolso antecipado ou um financiamento/CET
sinalizando RBF é corroborado, mas nunca pronto. Expectativas
malformadas recusam antes de qualquer endpoint ser consultado.

Cronologia de UTXO entrou em 2026-12-14 (1 teste WP4 a mais,
83 no total): a leitura corroborada de UTXOs nunca perguntava
pela ponta, então um UTXO de faucet "confirmado" na altura
999.999.999 — um bloco que nenhuma cadeia alcançou — somava e
contava exatamente com as estatísticas dos dois endpoints e
lia pronto, liberando o WP5 com moedas que ainda não podem
existir (reproduzido). O `address_utxos` agora pergunta a cada
endpoint também pela altura da ponta e reprova esse endpoint
quando um UTXO confirmado está acima dela (a mesma cronologia
que o `tx_status` já exigia de um gastador); as pontas por
endpoint viajam em `tip_heights` para as confirmações
re-derivarem em vez de confiar, e alturas/tempos de bloco fora
de faixa recusam na análise. Checagem ao vivo em 2026-12-14:
os dois endpoints na ponta 335141, as duas carteiras do SFD
corroboradas em 0 sats, exit 3 — o bloqueio do faucet continua
o mesmo.

Vínculo de identidade de bloco entrou em 2026-12-14 (1 teste
WP4 a mais, 84 no total): a cronologia ainda não dizia que os
blocos eram os mesmos blocos — uma transação de faucet
confirmada em duas alturas (suas duas saídas em dois blocos
diferentes), e dois UTXOs numa mesma altura sob dois hashes de
bloco diferentes, somavam e contavam exatamente com as
estatísticas dos dois endpoints e liam pronto (ambos
reproduzidos). Uma altura é um bloco e um txid está em no
máximo um deles, agora amarrado onde quer que status se
encontrem: dentro de um conjunto de UTXOs (confirmado aqui e
mempool ali também recusa), entre as duas carteiras (a
transação que pagou os dois lados está num bloco só) e entre
uma transação e seus gastadores (um gastador na altura da
transação sob outro hash reprova esse endpoint); um input
gastador reivindicado para duas saídas também recusa.
Checagem ao vivo em 2026-12-14: os dois endpoints na ponta
335144, as duas carteiras do SFD corroboradas em 0 sats, exit
3 — o bloqueio do faucet continua o mesmo.

Vínculo de ancestralidade de bloco entrou em 2026-12-14 (1
teste WP4 a mais, 85 no total): a identidade ainda não dizia
que o bloco está na melhor cadeia — um UTXO de faucet
"confirmado" num bloco inventado ou órfão (altura plausível
na ponta ou abaixo dela, qualquer hash hex64) somava
exatamente com as estatísticas dos dois endpoints e lia
pronto, porque ninguém perguntava qual bloco a melhor cadeia
realmente tem naquela altura (reproduzido). Cada (altura,
hash) confirmado distinto — UTXOs, uma transação, seus
gastadores — agora é amarrado à resposta do próprio endpoint
em `/block-height/<altura>` (texto puro, buscado com a mesma
fixação/limite/prazo do JSON); uma divergência reprova esse
endpoint, então um órfão ou corrida de reorg só pode
bloquear. Checagem ao vivo em 2026-12-14: os dois endpoints
na ponta 335146 retornando o mesmo hash da melhor cadeia
para essa altura, as duas carteiras do SFD corroboradas em 0
sats, exit 3 — o bloqueio do faucet continua o mesmo.

Vínculo de conteúdo e inclusão entrou em 2026-12-14 (1 teste
WP4 a mais, 86 no total): a ancestralidade amarrava o hash do
bloco, mas a transação em si era pura alegação — um txid
inventado carregando exatamente os inputs, saídas e cabeçalho
combinados, "confirmado" sob um hash real da melhor cadeia, lia
pronto, porque o conteúdo nunca era hasheado e nenhuma prova de
inclusão era checada (reproduzido). O `tx_status` agora busca a
transação bruta (`/tx/<txid>/hex`): a serialização sem witness
precisa dar, em double-SHA256, o txid pedido e carregar
exatamente versão, locktime, inputs, saídas, tamanho e peso que
o payload JSON alega. Uma transação confirmada também precisa
trazer a prova de Merkle no formato Electrum
(`/tx/<txid>/merkle-proof`) fechando na raiz de Merkle do
cabeçalho do bloco (`/block/<hash>/header`), cujo double-SHA256
é o hash de bloco alegado e cujo timestamp é o horário de bloco
alegado. Scripts/valores dos prevouts não estão na transação
bruta e continuam alegações do endpoint, salvo quando
`expected_inputs` os amarra; uma alegação de "não gasto" é uma
ausência que prova nenhuma amarra, então ali vale a
corroboração. Checagem ao vivo em 2026-12-14: a coinbase e a
última transação (posição 330 de 331) do bloco Signet 335148
leram corroboradas e prontas nos dois endpoints; as duas
carteiras do SFD seguem corroboradas em 0 sats (ponta 335149),
exit 3 — o bloqueio do faucet continua o mesmo.

Vínculo de prevout entrou em 2026-12-14 (1 teste WP4 a mais,
87 no total): conteúdo e inclusão amarravam a transação, mas
os prevouts dela continuavam pura alegação — inflar o prevout
em 100.000 sats e a taxa no mesmo valor re-derivava exato e lia
pronto, então a taxa lançada era o que os endpoints dissessem
que as moedas gastas valiam (reproduzido). O prevout alegado de
cada input agora precisa ser a saída nomeada do conteúdo bruto
da transação anterior (`/tx/<prev_txid>/hex` hasheando para o
prev txid, script e valor exatos; `prevouts_bound` os conta), o
que o consenso já fixa uma vez provada a inclusão desta
transação. Checagem ao vivo em 2026-12-14: a última transação
(posição 245 de 246) do bloco Signet 335151 leu corroborada e
pronta com o prevout amarrado nos dois endpoints; as duas
carteiras do SFD seguem corroboradas em 0 sats (ponta 335151),
exit 3 — o bloqueio do faucet continua o mesmo.

Vínculo de conteúdo e inclusão de UTXO entrou em 2026-12-14
(1 teste WP4 a mais, 88 no total): a ancestralidade amarrava o
hash do bloco, mas o conjunto de UTXOs em si continuava pura
alegação — um txid de faucet inventado carregando exatamente a
necessidade de financiamento, "confirmado" sob um hash real da
melhor cadeia e somando exatamente às estatísticas dos dois
endpoints, lia pronto, então o PSBT de financiamento gastaria
uma moeda que transação nenhuma criou (reproduzido). Cada UTXO,
confirmado e de mempool, agora precisa ser a saída nomeada do
conteúdo bruto da sua transação (`/tx/<txid>/hex` hasheando
para o txid alegado, pagando exatamente o script deste endereço
exatamente o valor alegado; `utxos_bound` os conta), e um UTXO
confirmado também precisa provar inclusão no bloco alegado por
prova de Merkle fechando no cabeçalho desse bloco
(`utxo_inclusions_bound` os conta). Que um UTXO continua não
gasto segue sendo uma ausência que prova nenhuma amarra; ali
valem a corroboração e a reconciliação com as estatísticas.
Checagem ao vivo em 2026-12-14: explorer A na ponta
335154 reporta as duas carteiras do SFD em 0 sats,
explorer B deu timeout, exit 3 — o bloqueio do faucet
continua o mesmo.

Preflight sobre a visão de UTXOs amarrada entrou em 2026-12-14
(1 teste WP4 a mais, 89 no total): o preflight do WP5 ainda se
apoiava no `funding_status` só de saldo, então estatísticas de
endereço inventadas pelos dois endpoints exatamente na
necessidade de 241.111 sats sobre um conjunto de UTXOs vazio
liam pronto para o WP5 enquanto a visão de UTXOs amarrada
recusava essa mesma visão da cadeia de imediato (reproduzido).
O `preflight.py` agora julga o financiamento sobre
`chainview.utxo_status` — a visão da qual o PSBT de
financiamento é construído — e re-deriva o confirmado como a
soma dos UTXOs confirmados, cada um contado em `utxos_bound` e
`utxo_inclusions_bound`, cada carteira no seu próprio endereço
e script, nenhum outpoint nas duas carteiras, uma identidade
de bloco entre as duas, e nenhum UTXO confirmado acima da
ponta de qualquer endpoint que respondeu. Checagem ao vivo em
2026-12-14: o preflight reporta as duas carteiras do SFD em 0
sats com 0 UTXOs amarrados (explorer A na ponta 335157,
explorer B não respondeu), exit 3 — o bloqueio do faucet
continua o mesmo.

Vínculo de conteúdo e inclusão do gastador entrou em 2026-12-14
(1 teste WP4 a mais, 90 no total): os prevouts estavam amarrados,
mas a alegação do gastador continuava pura alegação na outra
direção — um txid gastador inventado contra a saída de
financiamento lia corroborado nos dois endpoints, então "gasto
por este txid" podia nomear uma transação que não gasta nada
(reproduzido). Cada gastador alegado agora precisa gastar
exatamente o outpoint contra o qual é alegado no seu próprio
conteúdo bruto (`/tx/<spender>/hex` hasheando para o txid do
gastador, o input nomeado nomeando este txid:vout;
`spenders_bound` os conta), e um gastador confirmado também
precisa provar inclusão no bloco alegado por prova de Merkle
fechando no cabeçalho desse bloco. Que uma saída continua não
gasta segue sendo uma ausência que prova nenhuma amarra; ali
vale a corroboração. Checagem ao vivo em 2026-12-14: uma
transação Signet no bloco 335160 com uma saída gasta amarrou seu
gastador no explorer A (ponta 335162); o explorer B deu
timeout em todas as leituras, então a visão reportou não
corroborada em vez de pronta — falha fechada com um endpoint só.
As duas carteiras do SFD seguem reportando 0 sats — o bloqueio
do faucet continua o mesmo.

Amarração de UTXO não gasto concluída em 2026-12-14 (mais 1
teste WP4, 91 no total): conteúdo e inclusão amarravam a moeda,
mas nada perguntava se ela ainda está lá — um UTXO confirmado
carregando exatamente a necessidade de financiamento lia pronto
enquanto o próprio `/tx/<txid>/outspends` dos mesmos endpoints
dizia que uma transação do mempool já o gasta, então um índice
de UTXOs defasado liberaria um PSBT de financiamento construído
sobre uma moeda já ida (reproduzido). Cada UTXO listado,
confirmado e do mempool, agora precisa ler não gasto nos
outspends da sua transação naquele endpoint
(`utxos_unspent_bound` os conta, e o preflight do WP5
re-deriva a contagem); uma resposta de gasto contradiz a lista
de UTXOs e derruba aquele endpoint. Não gasto segue sendo uma
ausência que prova nenhuma amarra — isto amarra cada endpoint
a si mesmo, e a corroboração vale no resto. Checagem ao vivo em
2026-12-14: o explorer A na ponta 335164 reporta as duas
carteiras do SFD com 0 sats e 0 UTXOs amarrados, o
explorer B deu timeout, exit 3 — o bloqueio do faucet
continua o mesmo.

Amarração de maturidade de coinbase concluída em 2026-12-14
(mais 1 teste WP4, 92 no total): conteúdo, inclusão e não
gasto amarravam a moeda, mas nada perguntava se ela já pode se
mover — um UTXO de coinbase carregando exatamente a
necessidade de financiamento, com 51 confirmações, lia pronto
enquanto o consenso rejeita gastar uma saída de coinbase até o
bloco do gasto ficar 100 alturas acima do bloco de criação
(`bad-txns-premature-spend-of-coinbase`), então o PSBT de
financiamento seria construído sobre uma moeda que nenhum nó
aceita ainda (reproduzido). Cada UTXO listado agora precisa ser
gastável na ponta daquele endpoint: uma saída de coinbase
confirmada precisa de `COINBASE_MATURITY` (100) confirmações,
um UTXO de mempool em forma de coinbase recusa de imediato, e
moedas comuns de faucet não são afetadas
(`utxos_mature_bound` os conta, e o preflight do WP5
re-deriva a contagem). Checagem ao vivo em 2026-12-14: o
explorer A na ponta 335165/335166 reporta as duas
carteiras do SFD com 0 sats e 0 UTXOs amarrados, o
explorer B deu timeout, exit 3 — o bloqueio do faucet
continua o mesmo.

Amarração de finalidade do locktime concluída em 2026-12-14
(mais 1 teste WP4, 93 no total): a amarração de cabeçalho
fixava o locktime acordado, mas ninguém julgava o bloco
alegado contra ele — uma transação em forma de reembolso
(locktime de vencimento, sequence `0xfffffffe`, expectativas
de cabeçalho exatas) "confirmada" cem blocos antes da altura
do seu locktime lia pronta, uma confirmação que o consenso
nunca produz (`IsFinalTx` não minera transação não final, e um
locktime de altura é a última altura inválida). Cada transação
confirmada que a visão da cadeia amarra — a própria transação,
um gastador alegado, a transação de um UTXO listado — agora
precisa ser final no bloco alegado: locktime de altura abaixo
da altura do bloco, locktime de carimbo de tempo abaixo do
tempo do bloco alegado (o tempo mediano passado abaixo do qual
ele precisa ficar fica abaixo do carimbo do cabeçalho).
Locktime 0 e entradas todas `SEQUENCE_FINAL` não são afetados,
uma transação de mempool não é julgada, e `utxos_final_bound`
conta o lado dos UTXOs para o preflight do WP5 re-derivar.
Checagem ao vivo em 2026-12-14: o explorer A na ponta
335169 reporta as duas carteiras do SFD com 0 sats e 0 UTXOs
amarrados, o explorer B deu timeout, exit 3 — o bloqueio do
faucet continua o mesmo.

Amarração de validade da transação bruta concluída em
2026-12-14 (mais 1 teste WP4, 94 no total): a finalidade julgava
o bloco alegado, mas os caminhos só-brutos nunca julgavam a
própria transação — a transação de um UTXO listado gastando um
prevout duas vezes, uma entrada coinbase ao lado de uma comum,
uma coinbase com scriptSig vazio e saídas somando mais que
toda a oferta (os 241.111 sats da carteira ao lado de uma
segunda saída de `MAX_MONEY`) liam prontos exatamente na
necessidade de financiamento. O `parse_raw_tx` agora aplica as
regras de consenso sem contexto (`CheckTransaction`) a cada
transação bruta que a visão da cadeia amarra — a de um UTXO, a
de um gastador alegado, a de um prevout e a própria transação:
sem entradas duplicadas (`bad-txns-inputs-duplicate`), prevout
nulo só como a única entrada coinbase
(`bad-txns-prevout-null`) com scriptSig de 2..100 bytes
(`bad-cb-length`), e saídas somando no máximo `MAX_MONEY`
(`bad-txns-txouttotal-toolarge`). Os fixtures coinbase de teste
agora carregam um scriptSig real com a altura, em vez do vazio
que o consenso rejeitaria. Checagem ao vivo em 2026-12-14: o
explorer A na ponta 335170 reporta as duas carteiras do
SFD com 0 sats e 0 UTXOs amarrados, o explorer B deu
timeout, exit 3 — o bloqueio do faucet continua o mesmo.

Amarração de serialização e tamanho concluída em 2026-12-14
(mais 1 teste WP4, 95 no total): a validade julgava o conteúdo
da transação, mas não a serialização nem o tamanho — contagens
e comprimentos escritos numa forma CompactSize mais larga que
a necessária (contagem de entradas 1 como `fd0100`, contagem
de saídas 1 como `fe01000000`, comprimento de script na forma
de 9 bytes, contagens e comprimentos de witness não
canônicos), uma transação stripped acima de 1.000.000 de bytes
(sessenta scripts de saída de 20.000 bytes) e uma transação
segwit mais pesada que um bloco inteiro (scriptSig de 900.000
bytes mais item de witness de 1.500.000 bytes) eram aceitas e
podiam ler prontas. O `ReadCompactSize` do Bitcoin Core
rejeita toda codificação não canônica na desserialização, o
`CheckTransaction` rejeita tamanho stripped cujo quádruplo
passa de `MAX_BLOCK_WEIGHT` (`bad-txns-oversize`), e nenhum
bloco contém transação mais pesada que o próprio
`MAX_BLOCK_WEIGHT`; o `parse_raw_tx` agora impõe os três em
cada transação bruta que amarra, com os pisos canônicos e a
fronteira exata de 1.000.000 de bytes / 4.000.000 de peso
ainda aceitos. Checagem ao vivo em 2026-12-14: o
explorer A na ponta 335171 reporta as duas carteiras do
SFD com 0 sats e 0 UTXOs amarrados, o explorer B deu
timeout, exit 3 — o bloqueio do faucet continua o mesmo.

Amarração de altura do coinbase concluída em 2026-12-14
(mais 1 teste WP4, 96 no total): a validade julgava a
transação, mas não a qual bloco um coinbase pertence — desde
o BIP 34, imposto no Signet a partir do bloco seguinte ao
gênese, o scriptSig do coinbase precisa abrir com o push
minimamente codificado da própria altura (`OP_1..OP_16` nas
alturas 1..16), mas um coinbase comprometendo 335.000,
reivindicado confirmado em 335.200, maduro e com conteúdo e
inclusão amarrados, lia pronto exatamente na necessidade de
financiamento. Todo coinbase confirmado que a visão da
cadeia amarra — a transação de um UTXO listado e a própria
transação — agora precisa comprometer exatamente a altura
reivindicada (`bad-cb-height`); o bloco gênese é isento, o
coinbase de um prevout não é julgado (sua altura não é
buscada) e um gastador não pode ser coinbase. Checagem ao
vivo em 2026-12-14: o explorer A na ponta 335176
reporta as duas carteiras do SFD com 0 sats e 0 UTXOs
amarrados, o explorer B deu timeout, exit 3 — o bloqueio
do faucet continua o mesmo.

Amarração de conservação de valor concluída em 2026-12-14
(mais 1 teste WP4, 97 no total): conteúdo, inclusão, não
gasto, maturidade, finalidade e altura do coinbase
amarravam a moeda, mas os caminhos só-brutos nunca
perguntavam o que a transação gastou — a transação de um
UTXO listado pagando exatamente a necessidade de
financiamento a partir de um prevout inventado cujo valor
nunca era buscado lia pronta, e um gastador reivindicado
pagando mais do que vale a saída de financiamento lia
corroborado, embora o consenso não crie dinheiro dentro de
uma transação. Toda transação não-coinbase que a visão da
cadeia amarra bruta — a de um UTXO listado e a de um
gastador reivindicado (a própria transação já re-deriva
sua taxa de prevouts amarrados) — agora só pode nomear
saídas que existem no conteúdo bruto das transações
anteriores, com total de inputs no máximo `MAX_MONEY`
(`bad-txns-inputvalues-outofrange`) e pelo menos o total
de suas saídas (`bad-txns-in-belowout`); um coinbase é
isento (subsídio mais taxas do bloco não são buscados), e
`utxos_value_bound` conta o lado UTXO para o preflight do
WP5 re-derivar. Checagem ao vivo em 2026-12-14: o
explorer A na ponta 335178 reporta as duas carteiras
do SFD com 0 sats e 0 UTXOs amarrados, o explorer B deu
timeout, exit 3 — o bloqueio do faucet continua o mesmo.

Amarração da forma de gasto concluída em 2026-12-14 (mais 1
teste WP4, 98 no total): a conservação de valor amarrava o
que uma transação gasta, mas não como — a transação de um
UTXO listado gastando um prevout P2WPKH em serialização
legada sem witness algum, e a própria transação gastando
um sob witness de um item, liam prontas, embora scriptSig
e witness sejam julgados contra o script do prevout pelo
consenso. Toda entrada cujo script de prevout a visão da
cadeia amarra — a da própria transação, a da transação de
um UTXO listado, a de um gastador reivindicado — agora
precisa carregar a forma BIP 141/341 que esse script
exige: um programa witness nativo, scriptSig exatamente
vazio e o witness de sua versão (v0 de 20 bytes:
exatamente dois itens de no máximo 520 bytes; v0 de 32
bytes: um witnessScript de no máximo 10.000 bytes sob
itens de pilha de no máximo 520; v0 de outros tamanhos
falha de imediato; v1 Taproot de 32 bytes: witness não
vazio), um prevout P2SH cujo scriptSig é um único push de
um programa witness, a forma aninhada das mesmas regras, e
todo outro prevout, campo witness vazio; um coinbase com
serialização witness precisa carregar exatamente o único
valor reservado witness de 32 bytes. A validade da
assinatura não é julgada — a forma é necessária, não
suficiente, e a inclusão é o que coloca a transação num
bloco — e `utxos_spend_shape_bound` conta o lado UTXO para
o preflight do WP5 re-derivar. Checagem ao vivo em
2026-12-14: o explorer A na ponta 335181 reporta as
duas carteiras do SFD com 0 sats e 0 UTXOs amarrados, o
explorer B deu timeout, exit 3 — o bloqueio do faucet
continua o mesmo.

Amarração da forma do witness Taproot concluída em
2026-12-14 (teste da forma de gasto estendido, 98 WP4 no
total): a forma Taproot era a mais fraca das formas de
gasto — qualquer witness não vazio passava, então um
gastador reivindicado da saída de funding sob witness de
um byte, uma "assinatura" de 63 bytes, ou uma pilha de
dois itens cujo bloco de controle tem dez bytes lia
corroborado, embora o BIP 341 defina a pilha exatamente. A
pilha nativa v1 de 32 bytes agora é julgada na forma
completa: um annex (pelo menos dois itens, o último
abrindo 0x50) é posto de lado primeiro; um item restante é
o caminho de chave e precisa ser assinatura de 64 bytes ou
de 65 cujo byte de sighash é um tipo não padrão definido;
dois ou mais itens restantes são o caminho de script e o
último precisa ser bloco de controle de 33 + 32m bytes com
m de no máximo 128. A mesma checagem também recusava um
programa v1 embrulhado em P2SH gasto com witness vazio, que
o BIP 341 deixa sem encargo (só a forma nativa carrega as
regras) — uma recusa excessiva, agora corrigida. A validade
da assinatura e do compromisso do bloco de controle ainda
não é julgada. Checagem ao vivo em 2026-12-14: os dois
endpoints corroboraram a ponta 335183, as duas carteiras do
SFD com 0 sats e 0 UTXOs amarrados, exit 3 — o bloqueio do
faucet continua o mesmo.

Amarração por hash do witness/redeem concluída em
2026-12-14 (teste da forma de gasto estendido, 98 WP4 no
total): a forma não amarrava o conteúdo do witness ao
programa que ele gasta — um prevout P2WPKH gasto sob uma
chave pública cujo HASH160 não é o programa, um prevout
P2WSH cujo witnessScript não gera o programa em SHA256, e
um prevout P2SH cujo redeemScript não gera o hash do
script em HASH160 (ou cujo scriptSig nem é só de pushes)
liam prontos, embora os BIP 16/141 façam desses hashes o
compromisso inteiro. O conteúdo do witness v0 agora é
amarrado por hash ao programa, formas aninhadas incluídas,
e um prevout P2SH exige scriptSig só de pushes cujo último
item gera o hash do script em HASH160 — exatamente um push
quando esse redeemScript é ele mesmo um programa witness.
A validade da assinatura e o compromisso do bloco de
controle Taproot ainda não são julgados. Checagem ao vivo
em 2026-12-14: os dois endpoints corroboraram a ponta
335188, as duas carteiras do SFD com 0 sats e 0 UTXOs
amarrados, exit 3 — o bloqueio do faucet continua o mesmo.

Amarração de tamanho de script/elemento concluída em
2026-12-14 (testes da forma de gasto e de tamanho excessivo
estendidos, 98 WP4 no total): a amarração por hash não
julgava os tamanhos que o consenso limita — um prevout
P2SH gasto revelando um redeemScript de 600 bytes cujo
HASH160 é exatamente o hash do script, um prevout P2PKH
gasto sob um scriptSig empurrando 600 bytes e um gasto
Taproot por caminho de script cuja pilha inicial carrega
um item de 600 bytes liam prontos, embora nenhum elemento
da pilha possa passar de 520 bytes
(`SCRIPT_ERR_PUSH_SIZE`, que é também por que um
redeemScript, empurrado como um elemento só, limita em
520) e um scriptSig ou scriptPubKey legado acima de
10.000 bytes falhe antes de executar
(`SCRIPT_ERR_SCRIPT_SIZE`). Todo gasto amarrado agora é
julgado contra os dois limites, um push truncado no
scriptSig recusa, e o limite da pilha inicial Taproot só
vale para folha tapscript (0xc0) sem opcode OP_SUCCESSx,
pois o BIP 342 deixa o OP_SUCCESSx vencer antes da
checagem de tamanho e outras versões de folha ficam sem
encargo. Scripts de saída não são julgados: criar um
acima de 10.000 bytes é válido no consenso, só gastá-lo
falha. Checagem ao vivo em 2026-12-14: os dois endpoints
corroboraram a ponta 335194, as duas carteiras do SFD com
0 sats e 0 UTXOs amarrados, exit 3 — o bloqueio do faucet
continua o mesmo.

Amarração dos scripts executados entregue em 2026-12-14
(teste de forma de gasto estendido, 98 WP4 no total): a
amarração de tamanho julgava só os contêineres, não os
scripts que o consenso executa — um scriptPubKey de
prevout empurrando 600 bytes (ou carregando um push
truncado, ou 202 operações não-push), um scriptSig de 202
OP_NOPs, um witnessScript P2WSH empurrando 600 bytes e um
tapscript empurrando 600 bytes liam todos prontos, embora
o EvalScript recuse um push truncado
(`SCRIPT_ERR_BAD_OPCODE`) e um push acima de 520 bytes
(`SCRIPT_ERR_PUSH_SIZE`) em todo script que roda —
scriptSig, scriptPubKey, redeemScript, witnessScript,
tapscript — branch executado ou não, e limite um script
legado/SegWit-v0 a 201 operações não-push
(`SCRIPT_ERR_OP_COUNT`). Todo script executado de um
gasto amarrado agora é julgado exatamente nesses termos; o
tapscript não tem limite de operações, e um opcode
OP_SUCCESSx em qualquer ponto dele vence antes de todas
essas checagens (um push truncado antes desse opcode
ainda recusa, um depois não), assim como outras versões
de folha. Checagem ao vivo em 2026-12-14: os dois
endpoints corroboraram a ponta 335196, as duas carteiras
do SFD com 0 sats e 0 UTXOs amarrados, exit 3 — o
bloqueio do faucet continua o mesmo.

Amarração de script nunca-executável entregue em
2026-12-14 (teste de forma de gasto estendido, 98 WP4 no
total): a amarração dos scripts executados julgava só
tamanhos, não se o script pode executar de todo — um
scriptSig carregando OP_CAT, um scriptPubKey de prevout
carregando um OP_ENDIF sozinho ou um
OP_RETURN/OP_RESERVED no nível superior, e um
witnessScript carregando OP_VERIF liam todos prontos. O
EvalScript recusa os quinze opcodes desativados
(`SCRIPT_ERR_DISABLED_OPCODE`) e OP_VERIF/OP_VERNOTIF
(`SCRIPT_ERR_BAD_OPCODE`) antes de perguntar se o branch
executa, recusa um OP_ELSE/OP_ENDIF sem condicional
aberta e uma condicional deixada aberta no fim
(`SCRIPT_ERR_UNBALANCED_CONDITIONAL`), e falha um
OP_RETURN ou palavra reservada no nível superior —
portanto certamente executado; no tapscript os opcodes
desativados e reservados são OP_SUCCESSx e vencem antes,
enquanto OP_VERIF/OP_VERNOTIF, condicionais
desbalanceadas e um OP_CHECKMULTISIG(VERIFY) no nível
superior (desativado ali pelo BIP 342) ainda recusam. O
mesmo opcode dentro de um branch condicional não é
julgado, pois se esse branch executa é assunto da pilha.
Checagem ao vivo em 2026-12-14: os dois endpoints
corroboraram a ponta 335201, as duas carteiras do SFD
ainda com 0 sats, exit 3 — moedas de faucet foram
recebidas num endereço separado e a distribuição delas
para as carteiras do WP5 ainda está pendente.

Amarração de tamanho de pilha entregue em 2026-12-14
(teste de forma de gasto estendido, 98 WP4 no total): a
amarração de script nunca-executável ainda não contava a
pilha — um prevout legado gasto sob um scriptSig de 1.001
pushes OP_0, um prevout P2SH sob 1.001 pushes terminando no
seu redeemScript, um gasto Taproot por caminho de script
carregando 1.001 itens de pilha inicial, e um gasto P2WSH
cujos 1.000 itens iniciais ficam sob um witnessScript só
de pushes liam todos prontos. O EvalScript recusa uma
pilha mais altstack acima de 1.000 elementos depois de
cada opcode (`SCRIPT_ERR_STACK_SIZE`), e o BIP 342 estende
esse teto à própria pilha inicial do tapscript (OP_SUCCESSx
ainda vencendo antes, outras versões de folha sem
encargo). Todo gasto amarrado agora é julgado onde a
contagem é certa sem executar: um scriptSig, redeemScript,
scriptPubKey, witnessScript ou tapscript só de opcodes de
push cujos pushes levam sua pilha inicial conhecida acima
de 1.000, um scriptSig P2SH de mais de 1.000 pushes, e uma
pilha inicial de tapscript acima de 1.000 itens; um script
carregando qualquer outro opcode não é contado, pois o que
ele descarta é assunto da execução. Os fixtures de
scriptSig e scriptPubKey de exatamente 10.000 bytes agora
chegam a esse tamanho em 22 pushes, pois 10.000 pushes
OP_0 cruzam o teto da pilha. Checagem ao vivo em
2026-12-14: explorer A reportou a ponta 335206 com
as duas carteiras do SFD ainda com 0 sats (explorer B
deu timeout nesta leitura), exit 3 — a distribuição das
moedas de faucet para as carteiras do WP5 ainda está
pendente.

Amarração de pilha final entregue em 2026-12-14 (teste de
forma de gasto estendido, 98 WP4 no total): a amarração de
tamanho de pilha ainda não julgava a pilha com que um gasto
termina — um prevout legado cujo scriptPubKey é OP_0, um
scriptPubKey vazio sob um scriptSig vazio, um gasto P2WSH
cujo witnessScript vazio fica sobre dois itens iniciais (ou
cujo witnessScript OP_1 fica sobre um), um gasto Taproot
por caminho de script cujo tapscript OP_1 fica sobre um
item inicial, e um programa witness de versão futura só de
bytes zero liam todos prontos. O consenso termina todo
gasto num item de topo verdadeiro
(`SCRIPT_ERR_EVAL_FALSE`, zero negativo lendo falso), os
BIP 141/342 exigem que a execução SegWit-v0 e tapscript
deixe exatamente um item verdadeiro
(`SCRIPT_ERR_CLEANSTACK`), e o BIP 141 faz falhar todo
programa witness cujo valor CastToBool é zero. Todo gasto
amarrado agora é julgado onde a pilha final é certa sem
executar: um scriptSig, scriptPubKey, redeemScript,
witnessScript ou tapscript só de opcodes de push sobre sua
pilha inicial conhecida, e o próprio valor CastToBool do
programa witness; um script carregando qualquer outro
opcode não é julgado, um tapscript OP_SUCCESSx e uma folha
não-tapscript ficam sem encargo, e um gasto legado pode
deixar itens extras sob um topo verdadeiro. Fixtures que só
passavam pela lacuna (um witnessScript OP_1 sobre um item,
um scriptPubKey de 10.000 bytes terminando em pushes OP_0,
um item inicial de tapscript de 520 bytes sob OP_1, 998
itens P2WSH sob um witnessScript só de pushes) agora
terminam em exatamente um item verdadeiro ou recusam sob
cleanstack. Checagem ao vivo em 2026-12-14:
explorer A reportou a ponta 335208 com as duas
carteiras do SFD ainda com 0 sats (explorer B deu
timeout nesta leitura), exit 3 — a distribuição das moedas
de faucet para as carteiras do WP5 ainda está pendente.

Amarração de execução determinística entregue em
2026-12-14 (teste de forma de gasto estendido, 98 WP4 no
total): a amarração de pilha final julgava só scripts só
de opcodes de push, então um scriptPubKey legado OP_DROP
sobre pilha vazia, OP_0 OP_VERIFY OP_1, OP_1 OP_2
OP_EQUALVERIFY OP_1, um OP_SWAP sobre um item e um
witnessScript P2WSH OP_DROP sem item inicial liam todos
prontos. Pushes, operações de pilha e altstack,
OP_DEPTH, OP_SIZE, OP_EQUAL, OP_VERIFY e
OP_EQUALVERIFY são certos sobre uma pilha inicial
conhecida, então todo gasto amarrado agora os simula de
vez: uma operação numa pilha curta demais para ela
(`SCRIPT_ERR_INVALID_STACK_OPERATION`, o erro próprio
da altstack), OP_VERIFY num topo falso
(`SCRIPT_ERR_VERIFY`), OP_EQUALVERIFY em itens
desiguais (`SCRIPT_ERR_EQUALVERIFY`), um índice de
OP_PICK/OP_ROLL fora da pilha ou acima de 4 bytes, uma
pilha acima do teto de 1.000 elementos no meio do script
e a pilha final certa recusam todos; qualquer outro
opcode — um condicional, uma operação de assinatura —
encerra o julgamento, e um script determinístico que
passa lê pronto. Fixtures que só passavam pela lacuna
(prevouts P2PKH gastos sob scriptSigs vazios, scripts de
201 OP_NOP terminando em pilha vazia ou falsa, 1.000
pushes OP_0 sob um OP_DUP de P2PKH) agora carregam os
pushes ou o final que um gasto real carrega. Checagem ao
vivo em 2026-12-14: explorer A reportou a ponta
335211 e as duas carteiras do WP5 agora têm 241.111 sats
confirmados cada, exatamente a necessidade de funding —
a distribuição do faucet chegou; explorer B deu
timeout nesta leitura, então a visão de funding ainda
não está corroborada pelo segundo endpoint.

Retry de leitura transitória entregue em 2026-12-14
(mais 1 teste WP4, 99 no total): uma falha transitória
de transporte não é uma discordância, mas uma única
leitura com timeout derrubava o endpoint inteiro, então,
com as duas carteiras financiadas exatamente na
necessidade, a corroboração — e o WP5 — esperava o
explorer B responder de primeira de uma VM onde ele
é intermitentemente inalcançável (reproduzido). Cada
leitura da visão da cadeia agora tenta até três vezes
só em falhas transitórias (timeout, reset de conexão,
HTTP 429/5xx, espera curta entre tentativas); redirect,
outro 4xx, corpo grande demais ou slow-drip e URL final
errada são respostas e nunca repetem, cada tentativa
continua fixada, limitada e com prazo, e a prontidão
ainda exige que todos os endpoints respondam e
concordem. Checagem ao vivo em 2026-12-14:
explorer A na ponta 335216, as duas carteiras com
241.111 sats confirmados cada; explorer B deu timeout
em todas as tentativas nesta leitura, então a visão de
funding continua sem corroboração e o WP5 não começou —
o retry remove o cara-ou-coroa quando o endpoint está só
instável, ele não fabrica corroboração enquanto ele está
fora.

Quórum de corroboração dois-de-três entregue em
2026-12-15 (mais 1 teste WP4, 100 no total): o retry não
curou um host simplesmente inalcançável -- o
explorer B deu timeout em todas as tentativas de novo
com as duas carteiras financiadas exatamente na
necessidade, e a regra de todos-os-endpoints manteve o
WP5 esperando esse único host instável. A visão da
cadeia agora pergunta a três endpoints Esplora
independentes (explorer A, explorer B e
explorer C, cuja API Signet foi verificada no mesmo
dia servindo o mesmo bloco genesis e a mesma ponta que
o explorer A) e a corroboração exige um quórum de
dois respondendo validamente e concordando
(`MIN_CORROBORATING_SOURCES`); o preflight re-deriva o
mesmo quórum das fontes registradas. A garantia não
muda -- duas fontes independentes concordando, uma
resposta solitária nunca pronta, qualquer discordância
de quem responde ainda bloqueando -- sem a falha de
disponibilidade de um único host. Checagem ao vivo em
2026-12-15: explorer A na ponta 335227, as duas
carteiras com 241.111 sats confirmados cada em um UTXO
vinculado cada; o explorer B deu timeout e o
explorer C falhou nas leituras de vinculação nesta
rodada (leitura do merkle-proof com timeout; HTTP 403
na leitura chain-utxos), então a visão de financiamento
segue sem corroboração, o preflight sai com código 3 e
o WP5 ainda não começou. O quórum remove o veto de um
único host assim que qualquer segundo endpoint responder
por completo; ele não fabrica corroboração enquanto dois
de três estão fora.

User-Agent explícito no fetch entregue em 2026-12-15
(mais 1 teste WP4, 101 no total): o HTTP 403 do
explorer C acima não era o endpoint fora do ar --
ele responde 403 ao agente padrão Python-urllib do
urllib e 200 a um cliente identificado na mesma URL no
mesmo minuto (reproduzido ao vivo), ou seja, o terceiro
endpoint estava sendo removido silenciosamente do
quórum pelo formato da nossa própria requisição. Toda
leitura da cadeia agora carrega `FETCH_USER_AGENT`
(`sfd-prototype/0.1 (Signet chain view)`, sem dado
pessoal); fixação de URL, limites, prazos, retry e
regras de concordância não mudam. Checagem ao vivo após
a correção: explorer A e explorer C respondem
ambos na ponta 335228 pela própria visão da cadeia. Uma
nova execução completa do preflight nesta rodada passou
do limite de 180 s nos timeouts de retry do
explorer B e não foi repetida, então prontidão
corroborada ainda não é afirmada e o WP5 não começou.

Corroboração por concordância mais uma visão vinculada
entregue em 2026-12-15 (mais 2 testes WP4, 103 no
total): o preflight completo então rodou e ainda saiu
com código 3 e uma só fonte -- e escondia o motivo,
porque o detalhe de financiamento descartava
`endpoint_errors`. A sondagem mostrou o explorer B
dando timeout em toda leitura e o explorer C
respondendo address/utxo/tip/block-height em menos de
um segundo enquanto toda rota `/tx/*` travava além de
15 s e além de 60 s, ou seja, nenhum segundo endpoint
conseguia completar as leituras de vínculo e o quórum
nunca se formava, embora o explorer A vinculasse
o conjunto por completo e o explorer C concordasse
em estatísticas, conjunto de UTXOs, ponta e ancestralidade
do bloco. Uma falha de transporte nas leituras de
vínculo agora rebaixa esse endpoint a somente
concordância (as leituras leves dele ainda precisaram
ser internamente consistentes; um 404 ou qualquer falha
de validação ainda elimina o endpoint), a prontidão
exige quórum concordando mais pelo menos uma visão
totalmente vinculada do conjunto concordado
(`bound_sources`, re-derivado pelo preflight, que
também expõe `endpoint_errors`), e concordância sem
nenhuma visão vinculada nunca lê pronta. A garantia não
muda: as provas de vínculo são criptográficas dado o
hash de ancestralidade que ambos os endpoints
confirmaram, então um conjunto inventado ainda precisa
de dois endpoints listando-o. Checagem ao vivo em
2026-12-15: o preflight sai com código 0,
`ready_for_wp5: true` -- ambas as carteiras com 241.111
sats confirmados em um UTXO vinculado cada,
explorer A vinculado, explorer C concordando
(ponta 335238 em ambos), explorer B em timeout. O
WP5 em si ainda não começou; o próximo passo é a
execução de aceite on-chain.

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

**Estado: executado e fechado na Signet em 2026-12-15 — os
dois cofres financiados, liquidados numa única rodada do
oráculo e `cet-confirmed` no bloco 335268 (ver abaixo); as
moedas chegaram em 2026-12-14 e o preflight corroborado sai
com código 0 (2026-12-15, ver WP4);
construtor do PSBT de financiamento concluído em 2026-12-13
(`sfd-vault/src/tx.rs::funding_psbt`, 5 testes; transação de
reembolso `tx.rs::refund_tx` + `sign_refund_tx`, 4 testes — 45
testes Rust no total, clippy + fmt limpos).** A transação de financiamento não
assinada é construída offline como um PSBT BIP 174: entradas do
usuário primeiro, depois as do HP, saída 0 fixa como a saída de
financiamento (`2 * C` sats para a chave Taproot do cofre — o
outpoint que cada CET gasta), depois o troco de cada lado. Cada
lado precisa cobrir o próprio colateral mais a própria parcela
explícita da taxa (um lado curto é recusado mesmo se o outro
superfinanciar — o cofre é `C + C`), o mesmo UTXO oferecido duas
vezes é recusado (contado duas vezes, ele "financiaria" o cofre
gastando uma só), troco dust abaixo do limiar de relay do script
(P2WPKH 294, P2WSH/P2TR 330 sats) é recusado em vez de construído
não retransmissível, troco de volta para a chave do cofre é
recusado, e cada entrada do PSBT carrega seu `witness_utxo` para
`sfd-user` e `sfd-hp` assinarem cada um as próprias entradas
(`walletprocesspsbt`), combinarem e finalizarem. Sequence final,
sem RBF: uma transação de financiamento substituta mudaria o txid
e invalidaria cada CET assinado por adaptador contra ela. Quem
paga a taxa de financiamento continua sendo a parcela explícita
por lado de quem chama, não um padrão. Assinatura, transmissão e
liquidação ainda esperam pelas moedas.

O driver de aceite agora existe (2026-12-15,
`prototype/wp5.py` + `sfd-vault/src/bin/wp5_setup.rs`, 10 testes).
Achado de premissa: a escala do protótipo acima (cunhar US$ 100 /
EUR 100 às taxas de projeto) não roda a um preço real atestado
longe da taxa de projeto -- a BTC/USD ~44.775 a cunhagem de
US$ 100 precisa de ~223.000 sats de colateral por lado, mais que
os 241.111 sats que cada carteira guarda para os dois cofres, e
liquidar um cofre à taxa de projeto ao preço real cai no piso da
grade (parcela do HP 0, a CET de taxa zero que a conclusão
recusa). O WP5 cunha então ao P0 atestado, com o nocional
reescalado aos tetos de colateral para os quais o financiamento
da torneira foi dimensionado (111.111 / 120.000 sats por lado;
~US$ 49,75 / EUR 49,75 àquele preço, 231.087 sats por carteira,
9.024 sats de folga após o orçamento de taxas). A matemática de
pagamento é invariante à escala; só os valores mudam. O driver
calcula a escala (`wp5.py plan`), constrói todo o setup
pré-transmissão de um cofre -- chaves das partes e anúncio do
oráculo fora do repo (modo 0600), PSBT de financiamento, grade de
CETs pré-assinada, reembolso assinado -- e completa a CET
atestada na liquidação, recusando uma liquidação no piso antes da
queima do nonce. Os dois cofres compartilham um UTXO de carteira
cada, então financiam em sequência: o segundo setup é construído
contra o UTXO de troco do primeiro financiamento depois que ele
confirma. Transmissão e assinatura nas carteiras seguem passos
explícitos do operador (runbook seção 5). O WP5 começou on-chain
em 2026-12-15: P0 atestado BTC/USD 44.609,87 / BTC/EUR
41.564,83 (rodada do oráculo 2026-12-15T054748Z), plano
US$ 49,56 / EUR 49,87, setup SATUSD construído (cofre
2103958e...f2af, colateral 111.096 sats/lado), PSBT de
financiamento assinado pelas duas carteiras, transação
finalizada verificada contra o setup acordado
(`wp5.py record-funding`, `verify_final_funding_tx` em Rust --
entradas/saídas/taxas exatas e cada witness; o runbook nomeava
esse gate mas nenhum comando do operador o alcançava,
reproduzido) txid de financiamento
4963b6b7c41a12720a47a72681c4b1ed304d0f9ef69234b5d69382389b0ffe47
transmitido em 2026-12-15 07:35 -03 via explorer A
(`wp5.py broadcast --currency USD --what funding`, registrado
no estado, already-known false); a leitura vinculada e
corroborada da chain então o viu no mempool
(confirmed:false, corroborated:true) e o `confirm-funding`
recusou até um bloco confirmá-lo -- uma leitura /status do
Esplora responde confirmed:false até para txid inexistente,
então só a leitura vinculada chain-tx prova a transmissão. Enquanto aguarda, o
`wp5.py complete` ganhou o gate de ordem que faltava: ele não
recusava nada antes de atestar, então uma CET podia ser
completada (queimando o nonce do oráculo para um resultado)
antes mesmo de a transação de financiamento ser
assinada/verificada, prendendo o cofre àquele resultado se o
financiamento depois nunca transmitisse; agora ele recusa até o
`record-funding` verificar o financiamento, registra a CET
completada no estado, devolve o registro numa repetição com o
mesmo preço e recusa um preço de liquidação diferente.
Esse gate ainda deixava um financiamento verificado mas nunca
transmitido completar (reproduzido em 2026-12-15, transação
ainda 404 nos três endpoints): a verificação prova que a
transação assinada bate com o setup, não que ela chegou à
rede. O `wp5.py confirm-funding` agora executa a leitura
vinculada e corroborada da chain (quórum, confirmada,
conjuntos completos de entradas/saídas, cabeçalho e sequences
exatos, saída 0 do financiamento não gasta; cada expectativa
derivada do setup registrado) e o `complete` exige o status
resultante `funding-confirmed`. A ponta da liquidação tinha o
mesmo buraco: o `complete` provava que a CET atestada foi
construída, mas nada registrava sua confirmação, então uma CET
completada mas nunca transmitida (ou um gasto de reembolso no
lugar) era indistinguível de um cofre liquidado. O `wp5.py
confirm-cet` agora executa a leitura vinculada e corroborada
da chain (quórum, confirmada, o único outpoint de
financiamento na entrada, scripts de pagamento do usuário/HP
e valores da grade na saída -- parcela do HP menos a taxa da
CET -- cabeçalho/sequence exatos; expectativas derivadas do
setup e do payout) e só então marca o cofre como
`cet-confirmed`; repetições de `complete`/`confirm-funding`
seguem idempotentes depois da liquidação. A transmissão em si
ainda era um POST ad-hoc do operador com hex copiado do estado:
nada a registrava, um re-POST depois de um resultado
desconhecido expunha o 400 already-known do Core como falha
seca, e nada impedia transmitir o reembolso antes do locktime
ou um financiamento que não passou pelo `record-funding`. O
`wp5.py broadcast --what funding|cet|refund` agora transmite só
o hex registrado, a partir do status que prova que seu gate
passou (reembolso em/depois de maturidade+carência), registra
quando/via/already-known sem mudar o status do cofre (só as
leituras vinculadas confirmam), para em qualquer resposta HTTP
em vez de contornar uma rejeição ou aprovação pendente, e só
muda para o próximo endpoint numa falha de transporte. A saída
por reembolso ainda não tinha registro terminal: transmiti-lo
deixava o cofre em `funding-confirmed` para sempre,
indistinguível de um cofre vivo, e o `complete` ainda podia
queimar o nonce do oráculo numa CET cuja entrada o reembolso
já tinha gasto. O `wp5.py confirm-refund` agora executa a
leitura vinculada e corroborada da chain (outpoint de
financiamento na entrada, colateral menos parcela de taxa
para cada script de pagamento na saída, locktime
maturidade+carência, sequence `0xFFFFFFFE`) e marca o cofre
como `refund-confirmed`; o `complete` recusa depois que o
reembolso é transmitido, e o que confirmar primeiro entre
CET/reembolso fecha o outro caminho. O próprio setup
podia encalhar um cofre antes de ele existir: um setup que o
builder Rust recusava (UTXO abaixo do colateral + parcela de
taxa) deixava para trás o nonce do oráculo e o announcement,
e as escritas exclusivas então matavam toda retentativa com
um `FileExistsError` cru (reproduzido em 2026-12-15). Um
setup que falha agora remove os arquivos por cofre que criou
-- nada tinha sido registrado ou transmitido ainda -- então
corrigir a entrada e tentar de novo constrói o cofre com um
nonce novo; arquivos órfãos de um setup parcial interrompido
recusam pelo nome em vez de serem sobrescritos em silêncio,
já que esse announcement pode já ter sido compartilhado. A
própria especificação do UTXO de financiamento ainda era
assertada pelo operador, e todo gate verificava contra a
asserção: construir o SATEUR contra o troco do SATUSD com o
valor lido errado por 100 sats (129.915 assertados, 129.815
na chain) passou pelo setup, pelas duas assinaturas das
carteiras e pelo `record-funding`, e só a rede o rejeitou na
transmissão (`mempool-script-verify-flag-failed` -- as
carteiras tinham assinado o sighash BIP 143 sobre o valor
errado), encalhando um cofre que o setup então recusava
substituir (reproduzido em 2026-12-15). O setup agora prova
cada especificação de UTXO na chain primeiro (leitura
vinculada e corroborada: tx anterior confirmada, saída
naquele vout pagando exatamente o script e o valor
assertados, ainda não gasta) antes de qualquer arquivo por
cofre existir, e o `wp5.py discard` é a recuperação explícita
para um setup nunca transmitido (remove registro + arquivos
de nonce/announcement/setup; recusa depois que uma
transmissão é registrada, já que esse financiamento ainda
pode confirmar) (21 testes WP5). Ao vivo em 2026-12-15:
financiamento do SATUSD confirmado no bloco Signet 335263
(`confirm-funding`, 1 confirmação, três fontes concordando);
o setup ruim do SATEUR foi descartado, o setup com valor
errado então recusou na checagem de chain, e o SATEUR foi
reconstruído a BTC/EUR 42.139,01 atestado (mint EUR 50,56,
119.983 sats/lado, cofre 1f695c50...e400d5) contra os UTXOs
de troco verificados de 129.815 sats, assinado pelas duas
carteiras, verificado pelo `record-funding` e transmitido via
explorer A (txid de financiamento
03b08ea2a308f274cc2399af3899ef0630d522b1b4bfb5a35248f7d685840776,
already-known false; a leitura vinculada o vê na mempool, o
`confirm-funding` recusa até um bloco pousar). O financiamento
do SATEUR então confirmou no bloco Signet 335267
(`confirm-funding`, 1 confirmação, três fontes concordando),
e os dois cofres liquidaram numa única rodada do oráculo
(2026-12-15T113553Z: TWAP BTC/USD 45.323,66, EUR/USD
1,073320, BTC/EUR derivado 42.227,54, divergência do cross
implícito no spot de 0,66 bps, dentro do limiar WP6 de
0,5%): SATUSD no step 103 da grade (+1,50%, preço de grade
45.279,02) pagando usuário 109.455 / HP 112.537 sats líquidos
da taxa CET de 200 sats (txid da CET
c602dfe443987e5420fe57a483e66d32b3f5c81044c307b2483a7db593d4041c),
SATEUR no step 100 (par, preço de grade 42.139,01) pagando
usuário 119.984 / HP 119.782 sats líquidos (txid da CET
54fe9e8e7acd29f08cc3451fca79ba792cff8b9903751fccc37ce009cdf848b0);
as duas CETs transmitidas via explorer A (already-known
false), vistas na mempool na leitura vinculada e
corroborada, e então confirmadas no bloco Signet 335268: o
`confirm-cet` marcou os dois cofres como `cet-confirmed`
(2 confirmações na leitura, três fontes concordando),
fechando o round trip do WP5 on chain — financiamento,
atestação do oráculo e liquidação via CET, nas duas moedas
numa única rodada do oráculo. Os payouts do usuário são o
valor do mint em BTC ao preço de grade arredondado para
cima ao próximo satoshi
(US$ 49,56 a 45.279,02 = 109.454,67 sats; EUR 50,56 a
42.139,01 = 119.983,83 sats), dentro da tolerância de
aceitação de 1 satoshi.
Próximo: o roll manual (aceitação do cross WP6 sobre os
payouts liquidados, depois um cofre rolado com o aporte
do HP). A transação de reembolso
também foi construída em 2026-12-13: a perna de vivacidade do DLC.
Se o oráculo nunca atestar, as CETs nunca podem ser completadas,
então cada cofre é co-assinado na montagem com um reembolso MuSig2
comum que devolve exatamente `C` a cada lado (menos a parcela
explícita da taxa de cada lado, saídas dust recusadas), com
timelock em um `refund_locktime` escolhido por quem chama, bem
depois da atestação esperada (zero recusado então; vinculado à maturidade em 2026-12-14). A sequence da entrada
é `0xFFFFFFFE` (`ENABLE_LOCKTIME`) — a sequence final das CETs
desabilitaria o `nLockTime` e tornaria o reembolso transmissível
imediatamente. A assinatura verifica na montagem sem segredo do
oráculo, antecipar o locktime a invalida, e o tamanho assinado é
os mesmos 154 vB de uma CET. As duas partes precisam ter o
reembolso assinado antes de a transação de financiamento ser
transmitida.

A grade inteira de CETs agora também é pré-assinada na montagem,
2026-12-13 (`tx.rs::presign_all_cets`, 2 testes — 47 testes Rust no
total): as 301 CETs assinadas por adaptador e cada uma verificada
antes do financiamento, porque depois da transmissão do
financiamento uma parte que ainda não co-assinou pode recusar e a
única saída restante é o timelock do reembolso. Cada passo é
criptografado sob seu próprio ponto de resultado do oráculo
`T_m = R + e_m*P` (ponto de nonce anunciado `R`, desafio BIP 340
`e_m` sobre a mensagem do resultado), e o oráculo atesta revelando
só `s_m = k + e_m*x` do passo liquidado — medido: o segredo revelado
do passo 120 completa a CET do passo 120 e não verifica nos passos
0, 119, 121 nem 300. O protótipo de segredo único que isso substitui
completaria todas as CETs da grade ao ser revelado, deixando
qualquer parte transmitir a divisão que mais lhe paga. Limites
registrados: o oráculo precisa anunciar um nonce novo por evento de
liquidação e atestar no máximo uma vez sob ele (duas revelações
recuperam a chave do oráculo; imposto desde 2026-12-13 pelo
registro de nonces usados do WP3 em `prototype/oracle/dlc.py`, com
um nonce separado por cofre), e a CET do piso (parte do HP 0) não carrega taxa e tem
saída do HP de valor zero, então quem paga pelo relay no piso segue
questão aberta do WP5. As sementes de nonce MuSig2 por CET derivam
de sementes secretas por assinante ligadas ao cofre e ao passo,
nunca reusadas entre CETs.

A conclusão da liquidação também está construída, 2026-12-13
(`tx.rs::complete_cet`, 2 testes — 51 testes Rust no total): dada
uma CET pré-assinada e o segredo de atestação revelado pelo
oráculo, ela devolve a transação pronta para broadcast — witness
de key-path anexada e verificada contra a chave agregada com
tweak e o sighash BIP-341 real, sem precisar de cooperação das
partes. Fail-closed: um segredo cujo ponto não é o ponto de
resultado desta CET é recusado pelo nome (passo vizinho, lixo),
uma saída de financiamento que não é o script Taproot deste cofre
ou não cobre saídas + a taxa registrada exatamente é recusada,
uma CET já assinada é recusada, e uma CET sem taxa ou abaixo do
dust é recusada em vez de devolvida como pronta para broadcast —
o que mantém a CET do piso inconcluível até a questão aberta de
quem paga no piso ser decidida. Desde 2026-12-13 a conclusão
também é vinculada ao acordo (68 testes Rust no total): ela
re-deriva a linha da grade, a taxa acordada limitada à parte do
HP, o ponto de resultado do oráculo do passo e a CET reconstruída
para o outpoint de financiamento acordado antes de anexar a
testemunha — antes ela não recebia os termos e checava só a
consistência interna, então uma CET pré-assinada com dez vezes a
taxa acordada, ou a CET do outro cofre entre as mesmas partes,
concluía tão bem quanto a acordada. Medido na CET de +10% do SATUSD
com taxa de 200 sats: 154 vB, usuário 101.010 sats (a linha exata
da seção 3.3), HP 121.212 − 200. Não transmite nada; o WP5
on-chain continua esperando moedas da faucet.

O portão de verificação da parte que recebe também está
construído, 2026-12-13 (`tx.rs::verify_presigned_cets`, 2 testes
— 53 testes Rust no total): a pré-assinatura verifica cada
assinatura adaptadora no processo que detém os segredos das duas
partes, mas a parte que recebe o conjunto detém só a própria
chave, e depois do financiamento uma CET faltante ou errada não
pode ser corrigida. Sem nenhum segredo, o verificador re-deriva
tudo das entradas públicas — exatamente os 301 passos da grade em
ordem, cada payout igual à linha da grade, cada taxa igual à taxa
acordada limitada à parte do HP, cada ponto adaptador igual ao
ponto de resultado do oráculo daquele passo sob as chaves
anunciadas, cada transação igual à CET reconstruída gastando o
outpoint de financiamento acordado, a saída de financiamento a
saída Taproot do próprio cofre por exatamente `2 * C` sats, e
cada assinatura adaptadora verificada contra a chave agregada com
tweak. Recusados em teste: um conjunto de 300 CETs, vizinhos
trocados, um movimento de um satoshi no payout, uma taxa inflada
ou mal reportada, uma saída de transação adulterada, o ponto ou a
assinatura adaptadora do passo vizinho, uma saída de
financiamento a um satoshi de distância, e uma chave de oráculo
anunciada com y ímpar.


O mesmo portão da parte receptora agora cobre o reembolso,
2026-12-13 (`tx.rs::verify_signed_refund`, 2 testes — 55 Rust no
total): o reembolso co-assinado era verificado só no processo com
os dois segredos das partes, então um reembolso errado (locktime
mais cedo, divisão de taxas movida para o outro lado, sequência
final desabilitando o timelock, saída de financiamento do valor
certo sob outro script) só apareceria quando o oráculo ficasse em
silêncio. Sem segredos, o verificador re-deriva a saída de
financiamento (a saída Taproot do próprio cofre por exatamente
`2 * C`), reconstrói o reembolso para o locktime e as taxas
acordados, exige igualdade byte a byte e verifica a assinatura
contra a chave agregada com tweak. Recusados em teste: locktime
mais cedo, taxas movidas/zeradas, movimento de um satoshi no
payout, sequência final, testemunha anexada, saída de
financiamento de outro script, outpoint errado e a assinatura de
reembolso do outro cofre.

A conclusão agora passa por esse portão, 2026-12-13
(`tx.rs::complete_signed_refund`, 2 testes — 57 Rust no total): o
único código que anexava a testemunha do reembolso era o exemplo
regtest, fazendo isso à mão sem verificação, então um reembolso
errado apareceria como rejeição de consenso só depois que o
oráculo ficasse em silêncio — exatamente quando o reembolso é a
única saída. A conclusão roda `verify_signed_refund` primeiro e
só então anexa a testemunha key-path de 64 bytes, preservando
locktime, sequência e saídas (154 vB assinado, os dois cofres);
taxa total zero é recusada em vez de entregue como pronta para
broadcast (não propagaria, espelhando a guarda de piso do
`complete_cet` — um lado pode pagar zero se o outro cobrir a
taxa), assim como locktime acordado mais cedo e redirecionamento
de um satoshi. O exemplo regtest agora conclui seu reembolso por
essa função em vez de anexar a testemunha à mão.

Construtores e assinadores agora estão vinculados aos termos,
2026-12-13 (2 testes — 59 Rust no total): `funding_txout`/
`funding_psbt` confiavam numa chave interna fornecida pelo
chamador, então uma chave estranha (ou de uma só parte) travaria
`2 * C` para outra pessoa com todos os valores parecendo certos, e
`presign_all_cets`, `sign_cet_tx_adaptor_point` e
`sign_refund_tx` assinavam sob quaisquer chaves secretas e saída
de financiamento recebidas — assinaturas que não gastam a saída
deste cofre, descobertas só na liquidação (ou quando o oráculo
ficasse em silêncio) se o portão da parte receptora fosse pulado.
A saída de financiamento agora é derivada só dos termos e
comparada em tudo: chave interna que não é o agregado, segredos
trocados ou estranhos e saída com outro script ou um satoshi a
mais são recusados antes de construir ou assinar qualquer coisa.
`verify_presigned_cets` também passou a ser exportado da raiz do
crate, para a parte receptora conseguir chamar o portão.

O portão de quem recebe agora cobre também o PSBT de
financiamento, 2026-12-13 (`tx.rs::verify_funding_psbt`, 2 testes
— 67 testes Rust no total): o conjunto de CETs, o reembolso e a
rolagem tinham portão de verificação sem segredos, mas o PSBT de
financiamento — a primeira coisa que qualquer carteira assina —
não tinha nenhum, então um PSBT entregue com troco redirecionado,
um satoshi raspado do troco para a taxa, uma saída extra, uma
sequência sinalizando RBF ou um tipo `SIGHASH_SINGLE` pedindo à
carteira que assine menos que a transação inteira chegaria ao
`walletprocesspsbt` sem contestação (a BIP 174 exige que quem
assina confira o que assina contra o que espera). Sem segredos, o
PSBT esperado é re-derivado dos termos, entradas, scripts de
troco e parcelas de taxa combinados, pelo mesmo construtor —
então toda recusa do construtor vale aqui, incluindo a nova
recusa de taxa total zero (um lado pode pagar zero se o outro
cobrir; uma transação de financiamento com taxa zero não
retransmitiria) — e o PSBT recebido precisa ser exatamente igual
a ele: mesma transação não assinada, cada mapa de entrada
carregando só o `witness_utxo` combinado, mapas de saída vazios,
nenhum campo global além da transação não assinada. Qualquer
campo extra (assinatura parcial, tipo de sighash, scripts,
derivações, pares proprietário ou desconhecidos) é recusado em
vez de ignorado, o que faz deste um portão pré-assinatura: os
dois lados verificam o mesmo PSBT não assinado e depois cada um
assina a própria cópia. Limite honesto: o portão prova que o PSBT
gasta exatamente os UTXOs, valores e scripts fornecidos por quem
chama; não prova que eles existem ou estão não gastos, então cada
lado deve tirar as próprias entradas da própria carteira ou da
visão da cadeia corroborada, nunca copiá-las do PSBT recebido.

A própria co-assinatura da montagem agora é bipartida, 2026-12-13
(`tx.rs::begin_vault_signing` / `VaultSigningSession::sign` /
`aggregate_vault_signatures`, 3 testes — 73 testes Rust no total):
`presign_all_cets` e `sign_refund_tx` seguravam os segredos das
duas partes num processo só, então a troca real da montagem —
nenhum lado segura o segredo do outro — não tinha caminho de
código, só portões de recebimento para um conjunto assinado de
algum jeito. Cada parte agora começa uma sessão só com o próprio
segredo (papel conferido contra os termos; saída de
financiamento, paridade do anúncio do oráculo e parâmetros do
reembolso validados antes de qualquer nonce existir), envia 302
nonces públicos (301 passos de CET + reembolso, 66 bytes cada) e
assina parcialmente contra os nonces públicos da contraparte; a
sessão é vinculada aos termos/taxa/reembolso combinados e
re-deriva cada sighash e ponto de resultado, então a única
entrada da contraparte são nonces — um conjunto copiado,
repetido, truncado ou lixo é recusado, e `sign` consome a sessão,
de modo que seus nonces secretos assinam exatamente uma vez. A
agregação não precisa de segredo nenhum: cada parcial é
verificada contra a chave e o nonce da sua parte (a parcial do
passo vizinho, as parciais do usuário apresentadas como do HP,
conjuntos de nonces trocados e uma parcial de CET no lugar do
reembolso são recusados por parte e passo), e o resultado passa
por `verify_presigned_cets` + `verify_signed_refund` antes de ser
devolvido. Os dois cofres executam a troca completa nos testes, e
o CET atestado de +10% e o reembolso concluem a partir do conjunto
agregado (154 vB cada). A semente continua precisando ser
aleatoriedade secreta nova por sessão, como em
`presign_all_cets`.

A troca da montagem agora tem codificação de fio/armazenamento,
2026-12-13 (`tx.rs::encode_vault_pubnonces` /
`decode_vault_pubnonces`, `encode_vault_partial_signatures` /
`decode_vault_partial_signatures`, `encode_presigned_setup` /
`decode_presigned_setup`, 3 testes — 76 testes Rust no total):
os nonces, as parciais e o conjunto pré-assinado agregado
existiam só como valores dentro do processo, então o fluxo
bipartido não podia realmente atravessar entre máquinas, e a
grade pré-assinada não podia ser persistida antes do broadcast
do financiamento — um reinício depois do financiamento perderia
todos os CETs e deixaria só o timelock do reembolso. Mesmo
formato das mensagens de contrato da especificação DLC (uma
assinatura adaptadora por CET mais a assinatura do reembolso, o
recebedor reconstrói o conjunto de transações a partir dos
termos combinados, o financiamento não é transmitido antes de
segurar uma mensagem de assinatura válida), adaptado às
assinaturas adaptadoras MuSig2/Schnorr e sem compatibilidade de
fio com a especificação baseada em ECDSA. Binário de comprimento
exato, magic `SFD1`, um byte de tipo e um cabeçalho vinculando
os bytes a um cofre (e, para nonces/parciais, a um papel de
parte): bytes de outro cofre ou da outra parte, confusão de
tipo, truncamento, bytes sobrando, nonces inválidos ou repetidos
e escalares parciais fora do intervalo são recusados pelo nome.
Tamanhos medidos: nonces 19.970 bytes, parciais 9.702 bytes,
montagem pré-assinada 19.796 bytes. A montagem armazenada
carrega só o que não pode ser re-derivado (301 assinaturas
adaptadoras + a assinatura do reembolso) mais os parâmetros
públicos de reconstrução (chaves do anúncio do oráculo, outpoint
do financiamento, taxa do CET, locktime e cotas de taxa do
reembolso); a decodificação reconstrói pagamentos, transações e
pontos adaptadores a partir dos termos e só devolve o conjunto
depois que `verify_presigned_cets` + `verify_signed_refund` o
aceitam, então assinaturas vizinhas trocadas, um byte corrompido
e adulteração do cabeçalho (taxa, locktime, outpoint) são
recusados na leitura, enquanto o financiamento ainda pode ser
retido. Os testes executam a troca inteira só como bytes e
concluem o CET atestado de +10% e o reembolso a partir do
conjunto recarregado (154 vB cada). Nenhum material secreto na
codificação.

A transação de financiamento finalizada agora tem um portão
pré-broadcast, 2026-12-13 (`tx.rs::verify_final_funding_tx`, 2
testes — 78 testes Rust no total): `verify_funding_psbt` conferia
o PSBT não assinado antes de qualquer carteira assinar, mas a
transação que de fato vai ao broadcast volta de
`walletprocesspsbt` em duas máquinas, `combinepsbt` e
`finalizepsbt`, e nada conferia esse caminho de volta — um troco
redirecionado ou um satoshi raspado para a taxa ali moveria o
txid (calculado sem witnesses) para fora do outpoint contra o
qual a grade inteira de CETs e o reembolso foram pré-assinados,
ou apareceria só como falha de broadcast. Sem segredos, a
transação não assinada acordada é re-derivada e a transação
recebida, sem os witnesses, tem de ser exatamente igual a ela;
cada witness de entrada tem então de gastar de fato o seu UTXO
acordado sob um sighash de compromisso total — P2WPKH (o formato
das carteiras do WP1) exatamente `[assinatura DER || 0x01, chave
pública comprimida]` com hash igual ao programa gasto, low-S,
verificando sobre o sighash BIP 143; P2TR exatamente uma
assinatura de 64 bytes `SIGHASH_DEFAULT` verificando sobre o
sighash BIP 341. Um byte de sighash mais fraco é recusado pelo
nome mesmo quando a assinatura verifica, e qualquer outro
programa witness (P2WSH, versões futuras) é recusado como não
suportado em vez de passar sem verificação. Recusados por teste:
retornos não assinado e meio-assinado, troco redirecionado,
raspa na taxa, sequência RBF, witnesses trocados, chave pública
estranha, byte de sighash `0x83`, entrada P2WSH. Mesmo limite
honesto do portão do PSBT: prova-se que os UTXOs acordados são
gastos como acordado, não que existam ou estejam não gastos.

O CET finalizado agora tem o mesmo portão pré-broadcast,
2026-12-13 (`tx.rs::verify_completed_cet`, 1 teste — 79 testes
Rust no total): `complete_cet` confere o CET que ele mesmo
conclui, mas a transação de liquidação pode chegar como hex cru
da contraparte ou de outra máquina, e nada conferia esse caminho
de volta — o CET de um passo vizinho, um satoshi raspado para a
taxa, um pagamento redirecionado ou um witness de 65 bytes com
byte de sighash explícito apareceria só como rejeição de
consenso, ou como liquidação a um preço que o oráculo nunca
atestou. Sem segredos, o CET acordado é re-derivado dos termos,
do passo atestado da grade, do outpoint de financiamento e da
taxa acordada (limitada à parte do HP; taxa efetiva zero recusada
como não retransmissível, espelhando a guarda de piso do
`complete_cet`); a transação recebida, sem o witness, tem de ser
exatamente igual a ele, e o witness tem de ser exatamente uma
assinatura de 64 bytes `SIGHASH_DEFAULT` verificando sobre o
sighash BIP-341 sob a chave agregada com tweak. Recusados por
teste: alegação de passo vizinho, taxa acordada errada ou zero,
termos de outro cofre, outpoint de financiamento errado, raspa
na taxa, pagamento redirecionado, retorno não assinado, assinatura
corrompida, witness com sighash explícito. Mesmo limite honesto
dos outros portões de transação recebida: prova-se que a
transação é o CET acordado para o passo alegado, não que o
oráculo atestou esse passo nem que a saída de financiamento ainda
esteja não gasta.

O reembolso finalizado agora tem o mesmo portão, 2026-12-13
(`tx.rs::verify_completed_refund`, 1 teste — 80 testes Rust no
total): era o último artefato pronto para broadcast sem conferência
de recebimento sem segredos — `complete_signed_refund` confere o
reembolso que ele mesmo conclui e `verify_signed_refund` confere a
transação não assinada mais a assinatura destacada na montagem, mas
o reembolso concluído é o artefato feito para sobreviver ao
armazenamento e cruzar máquinas, transmitido justamente quando o
oráculo silenciou e ele é a única saída. Uma cópia guardada com
locktime mais cedo, a sequência final que desativa o `nLockTime`,
uma saída redirecionada ou um satoshi raspado apareceria só como
rejeição de consenso — ou como desmonte antecipado. Sem segredos, o
reembolso acordado é re-derivado dos termos, do outpoint de
financiamento, do locktime e das partes de taxa acordados (taxa
total zero recusada como não retransmissível); a transação
recebida, sem o witness, tem de ser exatamente igual a ele, e o
witness tem de ser exatamente uma assinatura de 64 bytes
`SIGHASH_DEFAULT` verificando sobre o sighash BIP-341 sob a chave
agregada com tweak. Recusados por teste, nos dois cofres: locktime
ou divisão de taxa alegados diferentes, taxa zero, outpoint de
financiamento errado, locktime mais cedo ou sequência final
embutidos, raspa na taxa, pagamento redirecionado, retorno não
assinado, assinatura corrompida, witness com sighash explícito,
termos de outro cofre. Mesmo limite honesto: prova-se que a
transação é o reembolso acordado, não que a saída de financiamento
ainda esteja não gasta nem que o locktime já passou.

As duas pernas de financiamento agora também têm portões de par,
2026-12-13 (`tx.rs::verify_funding_psbt_pair` +
`verify_final_funding_tx_pair` sobre um `VaultFundingPlan`
agrupado, 1 teste — 81 testes Rust no total): o WP5 financia os
dois cofres a partir das mesmas duas carteiras, mas cada portão de
cofre único julgava a sua perna isolada, então o mesmo UTXO de
carteira oferecido aos dois cofres passava em todos os portões
duas vezes (troco, taxa e txid diferentes) e ainda assim só uma
transação de financiamento poderia confirmar — a grade inteira de
CETs pré-assinados e o reembolso do outro cofre gastariam um
outpoint que nunca existirá, descoberto só quando o segundo
broadcast falha como gasto duplo, com o colateral do lado preso
travado no cofre confirmado até o locktime do reembolso dele. Cada
perna ainda tem de passar no seu próprio portão (PSBT antes de
assinar, transação finalizada antes do broadcast), e o par tem de
ser dois cofres distintos em duas transações distintas, sem
nenhuma entrada gasta pelas duas pernas e sem nenhuma perna
encadeada nas saídas da outra (uma perna encadeada morre se a irmã
nunca confirmar, enquanto os CETs dela foram pré-assinados contra
o txid dela). Recusados por teste: o par com UTXO compartilhado
nos dois portões com cada perna verificando sozinha, o mesmo cofre
nomeado duas vezes e uma perna gastando a saída de troco da irmã;
um par limpo passa nos dois portões.

As duas montagens pré-assinadas agora têm o mesmo tratamento de
par, 2026-12-13 (`tx.rs::verify_presigned_setup_pair`, 1 teste —
82 testes Rust no total): cada montagem tinha portão isolado,
então um par fatal junto verificava duas vezes. O compartilhamento
fatal é o nonce do oráculo: a mensagem de resultado vincula o id
do cofre, então liquidar os dois cofres sob um nonce anunciado
revela dois segredos de atestação `s_1 = k + e_1*x` e
`s_2 = k + e_2*x` com desafios diferentes, e
`x = (s_1 - s_2) / (e_1 - e_2)` recupera a chave do oráculo —
quem a tiver pode atestar qualquer resultado para qualquer um dos
cofres; o registro de nonces usados do WP3 recusando a segunda
revelação, em vez disso, deixaria esse cofre preso no timelock do
reembolso. Também recusados: as duas montagens gastando o mesmo
outpoint de financiamento (o colateral de um cofre existe, a outra
grade nasce morta — a mesma transação de financiamento em dois
vouts continua sendo financiamento agrupado legítimo), duas chaves
de oráculo diferentes (a Fase 1 é um oráculo anunciando um nonce
novo por cofre; uma segunda chave é um atestador que ninguém
fixou) e o mesmo cofre nomeado duas vezes. Cada perna é
reverificada contra os próprios termos, então uma montagem editada
à mão depois da decodificação também é recusada. Executar depois
de segurar as duas montagens, antes de qualquer broadcast de
financiamento.

Os próprios termos agora são re-derivados em cada construtor,
assinador e portão, 2026-12-13
(`terms.rs::VaultTerms::validate`, 3 testes — 85 testes Rust no
total): os campos de `VaultTerms` são públicos, então os termos
podem chegar clonados-e-editados ou desserializados de uma
contraparte, e antes desta conferência a economia acordada do
SATUSD com `collateral_sats` dobrado passava no financiamento, no
reembolso e na grade de CETs — a saída de financiamento carregava
444.444 sats em vez de 222.222, a parte do usuário a +10% ficava
101.010 (`M / P1` não lê o campo de colateral) e a do HP crescia
121.212 → 343.434, então quem propôs os termos editados ficava com
o excesso inventado na liquidação. Um `vault_id` falso também
passava, vinculando a mensagem de resultado do oráculo e a
derivação de sementes de nonce a um cofre que o oráculo nunca
anunciou, e um `maturity` movido passava junto. `validate`
reconstrói os termos a partir dos campos definidores (partes,
moeda, `P0`, emissão, criação) e recusa qualquer campo derivado
que não re-derive — colateral `floor(M / P0 * 1e8)`, maturidade
`created_at + 7 dias`, o hash do id do cofre — e cada ponto de
entrada chega nele pelos seus pontos de passagem
(`terms_party_keys`, `check_signers_match_terms`, os construtores
de reembolso/rolagem, os codificadores de mensagens da montagem,
os pontos de resultado do adaptador). `VaultTerms::new` também
recusa o que antes embrulhava: colateral além de metade do teto
monetário de 21M BTC (uma emissão enorme a preço de 1 centavo
truncava para um colateral `u64` plausível) e um tempo de criação
cuja maturidade transborda.

Os conjuntos de nonces da rodada 1 dos dois cofres agora são
julgados juntos antes de qualquer sessão assinar, 2026-12-13
(`tx.rs::verify_pubnonce_pair`, 1 teste — 86 testes Rust no
total): cada conferência de nonce parava em um cofre (repetido
dentro de um conjunto, copiado da contraparte, compartilhado entre
as partes na agregação), então o conjunto de nonces públicos do HP
no SATUSD, entregue literalmente à sessão do usuário no SATEUR,
foi assinado parcialmente sem recusa (reproduzido). O WP5 executa
as duas montagens com as mesmas duas chaves de parte, e assinar as
duas pernas sob um nonce secreto MuSig2 com nonces agregados e
sighashes diferentes resolve para a chave secreta daquela parte —
quem a recuperar pode co-assinar qualquer CET, reembolso ou
rolagem de qualquer um dos cofres sozinho. O portão do par de
montagens roda tarde demais para impedir isso (as parciais já
foram trocadas), então os quatro conjuntos da rodada 1 (usuário e
HP, os dois cofres, passos de CET e reembolsos) agora precisam ser
distintos dois a dois, cada conjunto válido por si, o par dois
cofres distintos, conferido antes de chamar `sign` em qualquer
sessão.

Cada portão de par agora também exige que o par seja o próprio
par do WP5, 2026-12-13 (`tx.rs::check_wp5_pair`, compartilhado
pelos portões de par de financiamento, montagem e pubnonces, 1
teste — 87 testes Rust no total): os portões conferiam só que os
ids dos cofres diferem, então um segundo cofre SATUSD (mesmas
partes, criado um segundo depois) pareou com o primeiro e passou
(reproduzido) — as duas pernas em dólar seriam pré-assinadas e
financiadas, o SATEUR nunca seria construído, e o cruzamento do
WP6 ficaria sem perna em euro parecendo completo. Uma perna
SATEUR nomeando outro HP, ou as partes trocadas, também passava,
embora o WP5 financie os dois cofres das mesmas duas carteiras.
O par agora precisa ser um cofre USD e um cofre EUR nomeando a
mesma chave de usuário e a mesma chave de HP, em qualquer ordem.

O par de rolagens do WP6 agora tem portão conjunto, 2026-12-13
(`tx.rs::verify_signed_roll_pair` sobre `VaultRollPlan`, 1 teste
— 88 testes Rust no total): os portões da rolagem recebida
julgavam cada perna sozinha, então o mesmo UTXO de aporte do HP
oferecido às rolagens dos dois cofres passava nas duas
(reproduzido) — as pernas precisam de aportes diferentes, mas
uma taxa de rolagem declarada diferente absorve a diferença
exatamente (o aporte SATEUR de 103.256 sats com taxa 200 é
também o aporte exato do SATUSD com taxa 7.818), e só uma
rolagem poderia confirmar. As duas pernas nomeando um mesmo
txid de CET, e o aporte de uma perna encadeado na rolagem
irmã, passavam do mesmo jeito. Cada perna agora precisa passar
no próprio portão sem segredos (formato de aporte ou de saque,
pares mistos incluídos), o par precisa ser o próprio par do
WP5, as transações de rolagem precisam ser distintas, não
compartilhar nenhum outpoint de entrada, e nenhuma pode gastar
uma saída da outra.

As duas saídas prontas para broadcast agora também têm portão
de par, 2026-12-14 (`tx.rs::verify_completed_cet_pair` sobre
`VaultCetPlan` e `verify_completed_refund_pair` sobre
`VaultRefundPlan`, 1 teste — 89 testes Rust no total): os portões
do CET concluído e do reembolso concluído julgavam cada perna
sozinha, e cada um re-deriva a perna de um outpoint e uma saída
de financiamento declarados que não pode provar que existem na
cadeia, então o mesmo outpoint oferecido aos dois cofres passava
duas vezes, uma sob o valor de financiamento de cada cofre
(reproduzido: os dois CETs de +10% e os dois reembolsos gastando
um mesmo outpoint compartilhado verificavam limpos). Só uma
perna de cada par poderia confirmar; o outro cofre ficaria sem
liquidar — ou, no caminho do reembolso, travado além do
locktime — enquanto as duas partes acreditavam que o par tinha
saído, e a rolagem do WP6 construída sobre a liquidação fantasma
gastaria outpoints de pagamento que nunca existem. Cada perna
agora precisa passar no próprio portão sem segredos, o par
precisa ser o próprio par do WP5, as transações precisam ser
distintas, não compartilhar nenhum outpoint de entrada, e
nenhuma pode gastar uma saída da outra; a mesma transação de
financiamento em dois vouts diferentes continua legítima.

As leituras de rede agora são limitadas e fixadas, 2026-12-14
(`prototype/chainview.py`, `prototype/oracle/oracle.py`,
`scripts/check_signet_env.py`; 70 testes WP4 + 36 do oráculo):
os três buscadores seguiam redirects e liam corpos sem limite,
então um 30x para outro host servindo um payload financiado ou
um preço plausível respondia sob o nome do endpoint ou da
praça, e um corpo de 5 MiB era bufferizado inteiro antes de
qualquer portão de conteúdo rodar (ambos reproduzidos). Os
corpos vivos medidos nesse dia são minúsculos — 272 bytes para
o payload de um endereço nos dois endpoints Signet, 57.176
bytes para o maior feed do oráculo (OHLC de 1 minuto da
venue C), 6 bytes para a altura da ponta — e nenhuma praça ou
endpoint redireciona. Redirects agora recusam, a URL final
precisa ser a URL pedida, e os corpos são lidos em pedaços sob
tetos (64 KiB na visão de cadeia, 1 MiB no oráculo, 64 bytes na
ponta) com prazo total, já que o timeout do socket sozinho é
por recebimento e um gotejamento lento poderia segurar o
portão de financiamento ou a rodada do oráculo abertos
indefinidamente. UTF-8 inválido recusa em vez de decodificar
com substituição. Reverificação ao vivo depois da mudança: os
dois endpoints continuam corroborando as duas carteiras em 0
sats confirmados, faltando 241.111 em cada uma.

Financiamento e saídas agora têm portão juntos, 2026-12-14
(`tx.rs::verify_funding_psbt_setup_pair` e
`verify_final_funding_setup_pair`, 1 teste — 90 testes Rust no
total): o portão do par de financiamento nunca via as
montagens e o portão do par de montagens aceitava quaisquer
outpoints distintos que não pode provar que existem, então uma
grade SATUSD pré-assinada contra a saída de financiamento do
SATEUR (e vice-versa), ou contra um outpoint que nenhuma
transação de financiamento cria, passava em todos os portões
(reproduzido: os dois portões de par passam no vínculo
trocado). Os dois cofres compartilham uma chave agregada, então
a saída trocada até carrega o script certo — só o valor difere
(222.222 contra 240.000 sats) — e o sighash BIP 341 se
compromete com o valor do prevout, então cada CET e o reembolso
falhariam no consenso e o colateral ficaria na saída de
financiamento sem saída do protocolo, só uma reassinatura
cooperativa que qualquer parte poderia recusar. Os portões
combinados rodam o portão do par de financiamento, vinculam
cada montagem à saída 0 da transação de financiamento da
própria perna (a saída que `funding_psbt` fixa) e rodam o
portão do par de montagens contra os termos dos planos de
financiamento, então termos, transação de financiamento e
saídas pré-assinadas não podem ser cruzados entre pernas —
conferido antes de qualquer carteira assinar e de novo antes
de qualquer transação de financiamento ir a broadcast.

Liquidação e rolagens agora também têm portão juntos,
2026-12-14 (`tx.rs::verify_completed_cet_roll_pair`, 1 teste —
91 testes Rust no total): o portão do par de CETs completados
nunca via as rolagens e o portão do par de rolagens aceitava
quaisquer txids de CET distintos que não pode provar que
existem, então rolagens nomeando o CET uma da outra (a rolagem
SATUSD gastando os pagamentos do CET SATEUR e vice-versa), uma
rolagem construída para um passo da grade diferente do CET que
vai confirmar, ou uma rolagem supondo uma taxa de CET diferente
da que o CET completado tomou, passavam em todos os portões
(reproduzido: os dois portões de par passam no vínculo
trocado). Os dois cofres pagam os mesmos dois scripts de
pagamento, então a rolagem trocada até nomeia saídas que
parecem gastáveis — só os valores diferem, e o sighash BIP 341
se compromete com os valores dos prevouts, então a rolagem
falharia no consenso depois de os CETs confirmarem, deixando
os dois pares de pagamento sem rolar enquanto o par parecia
reaberto. O portão combinado roda o portão do par de CETs
completados, vincula cada perna de rolagem ao CET completado
da própria perna (mesmo cofre, passo e taxa de CET, `cet_txid`
exatamente o txid daquele CET) e roda o portão do par de
rolagens, devolvendo os dois termos reabertos — conferido
antes de qualquer CET ir a broadcast.

Rolagens e as saídas dos cofres reabertos também têm portão
juntos, 2026-12-14 (`tx.rs::verify_signed_roll_setup_pair`, 1
teste — 92 testes Rust no total): uma rolagem é a transação de
financiamento do cofre reaberto (a saída 0 é a nova saída
agregada de `2 * C`), então o invariante do financiamento —
nunca financiar o 2-de-2 sem as saídas pré-assinadas contra
aquele outpoint exato — vale de novo na rolagem. O portão do
par de rolagens devolvia os termos reabertos mas nunca via as
montagens deles, e o portão do par de montagens aceitava
quaisquer outpoints distintos, então grades reabertas
pré-assinadas contra a saída da rolagem uma da outra, ou
contra a saída de saque em vez do cofre reaberto, passavam em
todos os portões (reproduzido: os dois portões de par passam
no vínculo trocado). Os dois cofres reabertos compartilham uma
chave agregada — só o valor difere (202.020 contra 218.180
sats no passo de +10%) — e o sighash BIP 341 se compromete
com o valor do prevout, então cada CET e reembolso reaberto
falharia no consenso com o colateral rolado travado e sem
saída do protocolo. O portão combinado roda o portão do par
de rolagens, vincula cada montagem reaberta à saída 0 da
transação de rolagem da própria perna e roda o portão do par
de montagens contra os termos reabertos que as rolagens
re-derivam, devolvendo os dois termos reabertos — conferido
antes de qualquer rolagem ir a broadcast.

O frescor do nonce do oráculo entre gerações também tem
portão, 2026-12-14 (`tx.rs::verify_signed_roll_setup_pair_fresh`,
1 teste — 93 testes Rust no total): o portão do par de
montagens compara só as duas pernas reabertas, então um cofre
reaberto reanunciando o ponto de nonce do oráculo da geração
liquidada passava em todos os portões (reproduzido: o par
rolagem+montagem verifica com os nonces da geração liquidada).
Liquidar o cofre reaberto revelaria um segundo segredo de
atestação sob um nonce só — a mensagem de resultado vincula um
id de cofre diferente, então os desafios diferem — e
`x = (s_1 - s_2) / (e_1 - e_2)` recuperaria a chave do
oráculo, permitindo a qualquer um atestar qualquer resultado
para qualquer cofre reaberto; o registro de nonces usados do
WP3 recusaria a segunda revelação e deixaria o cofre reaberto
no timelock de reembolso. O portão de frescor recebe os pontos
de nonce anunciados de todas as gerações anteriores (as duas
pernas, todas as rolagens até aqui), recusa qualquer repetição
em qualquer perna reaberta — conservadoramente, mesmo sob outra
chave de oráculo, já que um nonce novo está sempre disponível
— e então roda o portão do par rolagem+montagem, conferido
antes de qualquer rolagem ir a broadcast.

O frescor dos pubnonces das partes entre gerações também tem
portão, 2026-12-14 (`tx.rs::verify_pubnonce_pair_fresh`, 1
teste — 94 testes Rust no total): o portão do par de
pubnonces compara só os quatro conjuntos de uma geração, então
a mensagem da rodada 1 da geração liquidada repetida na
montagem reaberta — um backup restaurado, uma seed reusada, a
contraparte devolvendo o conjunto antigo — passava em todos os
portões (reproduzido no teste: o portão do par sozinho aceita
o conjunto repetido). Os CETs reabertos vinculam um id de
cofre, um outpoint de financiamento e sighashes diferentes,
então a segunda parcial sob um nonce secreto MuSig2 só
resolveria a chave secreta daquela parte, permitindo a quem a
recupera co-assinar qualquer CET, reembolso ou rolagem
sozinho. É o gêmeo, do lado das partes, do portão de frescor
do nonce do oráculo, conferido na rodada 1, antes de qualquer
sessão reaberta assinar — na hora da montagem as parciais já
existem e o vazamento já aconteceu. O portão de frescor recebe
os nonces da rodada 1 de todas as gerações anteriores (as duas
partes, as duas pernas, passos de CET e reembolsos), recusa
qualquer repetição, tenha quem tiver usado antes, e qualquer
entrada malformada do registro, e então roda o portão do par
de pubnonces.

O frescor do nonce do oráculo agora também protege a abertura
de um par novo, 2026-12-14
(`tx.rs::verify_presigned_setup_pair_fresh` +
`verify_funding_psbt_setup_pair_fresh` +
`verify_final_funding_setup_pair_fresh`, 1 teste — 95 testes
Rust no total): o portão de frescor acima ficava só no caminho
da rolagem do WP6, então um par novinho aberto depois que o
anterior liquidou sem rolar, reanunciando o nonce do oráculo do
cofre liquidado — um backup do oráculo restaurado, um anúncio
reusado, um operador devolvendo a montagem antiga — passava no
portão do par de montagens e nos dois portões do par
financiamento+montagem (reproduzido no teste). O argumento de
recuperação da chave é o do portão da rolagem: a mensagem de
resultado do cofre novo vincula um id de cofre diferente, então
a atestação dele revelaria um segundo segredo sob um nonce só e
recuperaria a chave do oráculo, ou o registro do WP3 recusaria
a segunda revelação e deixaria o cofre no timelock de
reembolso. Os portões de frescor recebem os pontos de nonce
anunciados de todas as gerações anteriores (as duas pernas,
todas as aberturas e rolagens até aqui), recusam qualquer
repetição em qualquer perna — conservadoramente, mesmo sob
outra chave de oráculo — e então rodam o portão do par do seu
estágio, na montagem, antes de qualquer carteira assinar e
antes de qualquer transação de financiamento ir a broadcast. O
portão da rolagem agora compartilha a mesma checagem de reuso.

O locktime do reembolso agora está vinculado aos termos,
2026-12-14 (`tx.rs::refund_tx`, 1 teste — 96 testes Rust no
total): só um `refund_locktime` zero era recusado, então um
locktime na maturidade ou antes dela — ou um locktime em
altura de bloco abaixo de 500.000.000 que a cadeia já tinha
passado — construía, co-assinava e verificava (reproduzido no
teste). O reembolso então podia ir a broadcast desde o
financiamento, e a parte contra quem o preço se moveu podia
desfazer pelo valor de face e correr contra o CET atestado em
vez de liquidar. A dlcspecs põe o reembolso bem depois da
atestação esperada, e a atestação esperada aqui é a maturidade,
então o locktime precisa ser um timestamp Unix estritamente
depois de `terms.maturity`; locktimes em altura são recusados
de vez, porque este crate é offline e nenhuma altura pode ser
provada depois da maturidade, enquanto um timestamp compara
direto com os termos. O portão fica em `refund_tx`, pelo qual
toda assinatura, verificação de reembolso recebido, conclusão
e armazenamento da montagem reconstroem. O ensaio regtest
mudou junto: mocktime ancorado no `created_at` dos termos,
locktime do reembolso na maturidade mais uma hora, relógio
avançado além dele para a perna de reembolso, 36/36
verificações.

O tempo de criação do cofre reaberto agora está vinculado à
rolagem, 2026-12-14 (`tx.rs::reopened_terms`, 1 teste — 97
testes Rust no total): o `reopened_created_at` não está
comprometido na transação de rolagem e só era conferido por um
id de cofre novo, então uma rolagem podia reabrir o cofre em
1985 (`created_at` 500.000.000, reproduzido no teste). A
maturidade dele e um locktime de reembolso um segundo depois
dela ficam décadas no passado e ainda assim passam no portão
de reembolso acima, então o reembolso reaberto podia ir a
broadcast no momento em que a rolagem confirmasse e a parte
perdedora podia desfazer pelo valor de face. O ledger Python
já recusa um sucessor anterior à atestação e uma rolagem que
não venceu; os construtores, assinadores e portões de
recebimento em Rust agora recusam as mesmas formas só a partir
dos termos (whitepaper seções 3.2/9): o sucessor não pode ser
anterior à criação do cofre liquidado e, dentro da banda de
+-30%, onde a rolagem só vence na maturidade, também não pode
ser criado antes da maturidade. Os passos de gatilho (-30% com
aporte, +30% com saque) continuam roláveis antes. Limite
honesto: o crate não tem o tempo da atestação, então um
sucessor de gatilho datado na criação do cofre liquidado mas
executado na maturidade ainda passa aqui — o portão de
signed-at do ledger continua sendo a checagem autoritativa
para essa lacuna.

A janela do locktime do reembolso agora também tem teto,
2026-12-14 (`tx.rs::refund_tx`, mesmo teste estendido — 97
testes Rust no total): o portão de maturidade acima limitava o
locktime só por baixo, então um locktime dez anos depois da
maturidade construía, co-assinava e verificava (reproduzido no
teste). O reembolso é a única saída quando o oráculo silencia,
então essa forma travava os dois colaterais por uma década sem
saída do protocolo no meio. O locktime agora precisa ficar em
(maturidade, maturidade + 7 dias] — mais um ciclo do cofre
(`REFUND_LOCKTIME_MAX_DELAY_SECONDS` em `terms.rs`); o locktime
natural de maturidade mais um dia de graça e a forma do regtest
de maturidade mais uma hora continuam legais. O portão fica em
`refund_tx`, por onde todo caminho de assinatura, recebimento e
conclusão reconstrói.

Toda a perna on-chain agora está ensaiada em regtest, 2026-12-13
(`prototype/regtest/rehearse_wp5.py` + o exemplo `regtest_cet`,
25 verificações com a perna de rolagem do WP6): um bitcoind
regtest descartável financia o
cofre SATUSD (222.222 sats), o próprio consenso rejeita o CET do
passo 120 (+10%) adaptado com o segredo de atestação do passo
vizinho 121 (`mempool-script-verify-flag-failed`, assinatura
Schnorr inválida), e o CET atestado corretamente confirma
pagando usuário 101.010 / HP 121.012 sats. O cofre SATEUR
(240.000 sats) então exercita o caminho de reembolso: não-final
antes do locktime, aceito nele, confirmado devolvendo 119.900
sats a cada lado sem atestação do oráculo. Uma terceira perna
ensaia a rolagem do WP6 (ver o estado do WP6 abaixo). Os dois cofres
compartilham as chaves de teste das partes, então as duas saídas
de financiamento pagam o mesmo endereço Taproot — o formato da
Fase 1; chaves novas por cofre são uma questão de privacidade da
Fase 2. O regtest prova os formatos e testemunhas sob regras
reais de consenso; não prova nada sobre a Signet, que continua
aguardando moedas da faucet.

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

**Estado: perna do cross feita na Signet em 2026-12-15
(0,66 bps, dentro de 0,5%); rolagem ainda não devida -- os
dois cofres liquidaram dentro da banda de +-30% (SATEUR
passo 100, par; SATUSD passo 103), então as rolagens só
vencem na maturidade (SATEUR epoch 1797938074, SATUSD
1797918628). O caminho do operador agora existe, 2026-12-15:
`wp5.py roll-plan` deriva o aporte exato do HP (SATEUR: 500
sats = reaberto 239.966 + 300 de taxa de rolagem - usuário
119.984 - HP líquido 119.782; o SATUSD é o formato de saque,
excesso do HP de 2.784 sats) e `wp5.py roll-setup` (Rust
`wp5_setup roll-setup`) constrói a rolagem assinada mais a
grade de CETs/reembolso pré-assinados do cofre reaberto sob
anúncio fresco do oráculo, com trava de vencimento e aporte
verificado on chain antes de qualquer arquivo existir (22
testes WP5). Financiar esse aporte exato também é código do
operador, 2026-12-15: `wp5.py topup-setup` verifica o UTXO
de troco do HP on chain e constrói o PSBT pagando exatamente
o valor planejado ao script de pagamento do HP (troco de
volta à carteira do HP), `record-topup` confere a transação
finalizada contra o plano satoshi a satoshi, `broadcast
--what topup` a transmite e `confirm-topup` a registra na
leitura vinculada corroborada, guardando a especificação do
UTXO que o `roll-setup` então consome por padrão (25 testes
WP5). Ao vivo: o aporte de 500 sats do SATEUR foi construído
do troco do HP da transação de financiamento EUR (9.632
sats), assinado pela carteira sfd-hp, registrado e
transmitido via explorer A (txid
1096648d46e2bd131da24b3f6f04cd01a4395a18afc0725321704f2900e6b7e2,
taxa de 200 sats, troco de 8.932 sats de volta à carteira do
HP; corroborado no mempool; o `confirm-topup` o registrou
confirmado no bloco Signet 335277, 3 confirmações, três
fontes concordando). A perna de saque também é código do
operador, 2026-12-15: o `roll-setup` recusava o formato do
SATUSD pelo nome, o que travaria sua rolagem na maturidade
-- o driver Rust ganhou `roll-withdraw-setup` (sem entrada
de aporte, excesso exato do HP de volta como saída 1, porta
de verificação sem segredos), o `roll-setup` constrói
qualquer um dos formatos e primeiro prova as duas saídas de
pagamento da CET confirmadas e não gastas on chain, e
`broadcast --what roll` + `confirm-roll` fecham o caminho
(leitura vinculada: entradas/saídas exatas por formato,
saída do cofre reaberto não gasta; 26 testes WP5). Restam
só as rolagens na maturidade (2026-12-22); a perna da
rolagem foi ensaiada em regtest
em 2026-12-13**
(`prototype/regtest/rehearse_wp5.py`, perna 3, 25 verificações no
total): o SATEUR liquida no passo 40 da grade (−30%, P1 =
€58.333,33) pagando 171.429 sats ao usuário e 68.371 ao HP,
líquidos da taxa de 200 sats da CET, e a transação de rolagem gasta
as duas saídas de pagamento mais um UTXO de aporte do HP na saída
de financiamento do cofre reaberto (2 × 171.428 = 342.856 sats,
confirmada). O aporte bruto é exatamente 102.857 sats; o desembolso
da carteira do HP é 103.256 = 102.857 + 200 de taxa da CET + 200 de
taxa da rolagem − o excesso de arredondamento de 1 sat do usuário
(parcela 171.429 contra colateral floor 171.428, abaixo do dust como
troco, então ele entra na taxa da rolagem). A perna da taxa cruzada
ainda precisa dos dois cofres liquidados a partir de uma única
rodada do oráculo na Signet. A transação de rolagem agora é código
de biblioteca, 2026-12-13 (`tx.rs::roll_tx`/`sign_roll_tx`, 2
testes — 61 testes Rust no total): até então ela só existia montada
e assinada à mão no exemplo regtest, com a taxa implícita no valor
de aporte que o driver financiasse e um panic quando o aporte vinha
curto. O construtor re-deriva a linha de pagamento e os termos
reabertos (mesmas partes/moeda/cunhagem, preço de entrada o preço
da grade liquidado), e o UTXO de aporte precisa carregar exatamente
os satoshis que ainda faltam depois das duas entradas de pagamento
e da taxa explícita da rolagem — um satoshi a menos ou a mais,
aporte pagando outro script, outpoint de CET reutilizado, taxa de
rolagem zero, id do cofre reaberto igual ao do liquidado e o formato
de saque sem aporte são todos recusados pelo nome; a assinatura
verifica a testemunha de cada entrada contra seu sighash e recusa
segredos trocados/estranhos. O exemplo regtest agora rola pela
biblioteca (25 verificações continuam passando).
`funding_psbt`/`FundingInput` também são exportados da raiz da
crate, como os portões de verificação antes deles. O formato de
saque que esse construtor recusava agora também é código de
biblioteca, 2026-12-13
(`tx.rs::roll_withdraw_tx`/`sign_roll_withdraw_tx`, 2 testes — 63
testes Rust no total): no gatilho de +30% (passo 160) as duas
saídas de pagamento (usuário 92.308, HP 147.492 líquidos da taxa
de 200 sats da CET) financiam o cofre reaberto (2 x 92.307 =
184.614) mais uma saída de saque do HP de exatamente 54.986 sats =
excesso bruto do HP 55.385 + o excesso de arredondamento de 1 sat
do usuário - 200 de taxa da CET - 200 de taxa da rolagem, o mesmo
tratamento de arredondamento do formato de aporte. O saque é
derivado, nunca fornecido por quem chama; o formato de aporte,
taxa de rolagem zero, saque abaixo do dust, taxa da CET acima da
parcela do HP, passo fora da grade e segredos de assinatura
trocados/estranhos são recusados pelo nome.
A verificação da rolagem recebida também é código de biblioteca,
2026-12-13 (`tx.rs::verify_signed_roll`/`verify_signed_roll_withdraw`,
2 testes — 65 testes Rust no total): os assinadores seguram os dois
segredos, então quem recebia uma rolagem assinada não tinha portão
sem segredos antes do broadcast, diferente do conjunto de CETs e do
reembolso. O verificador re-deriva o formato combinado (termos,
passo, txid da CET, taxas, aporte ou saque) e exige que a transação
sem testemunhas seja igual à rolagem reconstruída e que cada
testemunha seja exatamente uma assinatura de 64 bytes
`SIGHASH_DEFAULT` verificando contra a chave de pagamento da parte
daquela entrada; um satoshi raspado dobrado na taxa, saída reaberta/
de saque redirecionada, testemunhas usuário/HP trocadas, entrada sem
assinatura, item extra de testemunha e assinatura de 65 bytes com
tipo de sighash são recusados. Um limite honesto, fixado por teste:
o `reopened_created_at` não é comprometido na transação, então as
partes precisam combiná-lo fora da banda, como o livro-razão faz.
O formato de saque agora também está ensaiado em regtest,
2026-12-13 (`rehearse_wp5.py`, perna 4, 36 verificações no
total): até então ele era testado só na biblioteca e o consenso
nunca o tinha visto. O SATEUR liquida no passo 160 da grade
(+30%, P1 = €108.333,33) pagando usuário 92.308 / HP 147.492
sats líquidos da taxa de 200 sats da CET; as duas saídas de
pagamento sozinhas financiam o cofre reaberto (2 × 92.307 =
184.614 sats) e o excesso do HP sai como uma saída de saque de
exatamente 54.986 sats = excesso bruto do HP 55.385 + o excesso
de arredondamento de 1 sat do usuário − 200 de taxa da CET
− 200 de taxa da rolagem, confirmado pagando o endereço de
pagamento do HP. O exemplo roda o portão sem segredos
`verify_signed_roll_withdraw` antes de emitir o hex, como quem
recebe faria antes do broadcast. Os dois formatos de rolagem
agora estão provados sob consenso em regtest; a Signet continua
esperando moedas do faucet.
Cada parte agora pode assinar só as suas próprias entradas da
rolagem, 2026-12-13 (`tx.rs::sign_roll_as_party` /
`sign_roll_withdraw_as_party`, 2 testes — 70 testes Rust no
total): os assinadores da rolagem seguravam os dois segredos,
então a troca real entre duas partes não tinha caminho no
código — quem recebesse uma rolagem meio assinada só podia
confiar ou recusar. A transação recebida é re-derivada dos
termos e do formato acordados antes de qualquer assinatura
(uma saída reaberta/de saque raspada ou redirecionada é
recusada, espelhando o portão do PSBT de financiamento), o
segredo precisa ser a chave dos termos para o papel
declarado, as entradas próprias precisam chegar sem
assinatura (nunca assinadas por cima), e uma testemunha da
contraparte já presente precisa verificar antes de esta parte
adicionar a sua ao lado dela. As duas ordens funcionam nos
dois formatos, e a transação completa passa pelo portão sem
segredos `verify_signed_roll` / `verify_signed_roll_withdraw`.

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

**Estado: runbook rascunhado em 2026-12-12 (`prototype/runbook.md`)
com um preflight executável (`prototype/preflight.py`, 10 testes
offline); aceite não reivindicado.** O runbook cobre cada comando
que existe hoje (ambiente, portão de financiamento, rodada do
oráculo, mint/settle/roll/cross-check em dry-run, suíte de testes)
e marca os passos on-chain do WP5/WP6 como PENDENTES com o bloqueio
exato (moedas da faucet; o construtor do PSBT de financiamento
foi concluído em 2026-12-13, assinatura e transmissão são os
primeiros passos quando as moedas chegarem). O `preflight.py` responde
"o WP5 pode começar?" num comando só — ferramentas, portão de
financiamento, replay do livro-razão, presença da chave do oráculo
(modo 0600, segredo nunca lido) — fail-closed, exit 0 só quando
pronto, 3 quando não. Primeira execução ao vivo em 2026-12-12: não
pronto por exatamente um motivo, as duas carteiras com 0 sats
confirmados (falta de 241.111 em cada uma); ferramentas,
livro-razão e chave do oráculo verdes. O aceite do WP7 ainda exige
o WP5/WP6 on-chain mais um segundo operador repetindo-os.

- Runbook (`prototype/runbook.md`): cada comando, cada endereço, cada
  id de transação, o procedimento da faucet, os modos de falha
  encontrados e o que os resolveu — escrito para que um segundo
  operador possa repetir a execução do zero.
- Notas da Fase 2: o que o oráculo FROST 5-de-7 precisa preservar do
  fluxo de oráculo único (formato do atestado, janelas de TWAP, regra
  de outlier), o primeiro pool AMM (SATEUR/SATUSD, desenho híbrido),
  o SATBRL como próxima moeda — tudo como notas, não decisões. A
  escolha de rollup, o BULL2 e a regra de atraso do oráculo foram
  decididos por delegação em 2026-12-15 (DECISIONS.md, reversível
  pelo dono do projeto); a ordem de lançamento continua aberta.
- Seleção de TWAP de estresse da Fase 2 (2026-12-15, DECISIONS.md
  seção 3): `prototype/oracle/stress_twap.py` é o motor puro de
  seleção — TWAP de 1 hora normalmente, TWAP dos últimos 15 minutos
  quando o movimento do BTC/USD dentro da hora passa de 20%
  (estrito; exatamente ±20% não dispara), circuit breaker lido hora
  contra hora sobre os TWAPs plenos de 1 hora (whitepaper seção 5:
  mint pausa por 1 hora, liquidação 6-de-7; o módulo só reporta a
  flag). Aritmética dos gatilhos em centavos inteiros, fail-closed
  (`StressWindowDataMissing`, nunca um retorno silencioso ao TWAP
  de 1 hora numa hora de estresse), perna EUR/USD e a parada de
  0,5% do cruzamento inalteradas, 20 testes offline
  (`prototype/oracle/tests/test_stress_twap.py`; exemplo calculado:
  hora linear de -30%, US$ 90.000 → US$ 63.000, atesta US$ 66.375
  em 900s, breaker só dispara numa segunda hora dessas). Não está
  ligado à assinatura: a Fase 1 mantém o TWAP pleno de 1 hora, e a
  ligação espera o oráculo de limiar da Fase 2 (o formato do
  atestado abaixo já existe; o `verify_round` ainda rejeita
  qualquer janela que não seja 3600s).
- Formato de atestado v2 da Fase 2 (2026-12-15):
  `prototype/oracle/attestation_v2.py` é o construtor + validador
  puro da rodada do oráculo de limiar. Premissa: a rodada v1 não
  carrega as regras já decididas da Fase 2 — uma janela assinada
  de estresse de 900 segundos é rejeitada pela v1, e um agregado
  FROST sob uma única chave de grupo não prova quantos assinaram,
  então a regra do breaker da seção 5 do whitepaper (liquidação
  6-de-7) era texto inverificável. Cada tier ganha, portanto, sua
  própria chave de grupo FROST (normal 5-de-7, estresse 6-de-7,
  fixadas nos termos do cofre sob `oracle_set_id`, cada uma com
  sua grade de CETs e seu nonce de outcome); o tier é provado por
  qual chave fixada verifica, o rótulo precisa coincidir com ela,
  e um `signer_count` declarado é rejeitado. A janela é julgada
  contra a leitura de estresse do próprio keeper (900s exatamente
  quando o estresse disparou, 3600s exatamente quando não — nem
  900s em hora calma nem 3600s em hora de estresse registra), o
  breaker pausa o mint em qualquer tier e exige o tier de
  estresse para liquidação/roll-check, e a perna EUR/USD, o
  cruzamento derivado, a âncora do BCE, os mínimos de fontes e a
  parada de 0,5% vêm da Fase 1. Limites honestos: o tier de
  estresse é regra de registro, não trava em L1 (a grade normal
  continua gastável por cinco oráculos em conluio); nenhum tier
  fallback 4-de-7 é definido para o SFD — o whitepaper não o
  especifica, então adotá-lo continua sendo decisão de desenho
  explícita. Uma rodada v2 falha na verificação v1 e vice-versa.
  Não está ligado à assinatura da Fase 1; grades de CET por tier
  são a ligação que resta.
- DKG/assinatura FROST da Fase 2 (2026-12-15):
  `prototype/oracle/frost.py` é a metade de assinatura da ligação
  v2 — um DKG Feldman-VSS (todo participante distribui, sem dealer
  confiável, ninguém detém o segredo do grupo; distribuição ruim
  aborta, ainda não há rodada de reclamação) e assinatura em duas
  rodadas com fatores de ligação cujo agregado é uma assinatura
  BIP340 comum sob a chave de grupo x-only do tier, sobre o
  SHA-256 dos bytes da rodada, então a verificação da rodada v2
  não precisa de código ciente de limiar. (Correção, mesmo dia:
  ela não completa uma CET pré-assinada — ver o item de DLC de
  limiar abaixo.) A
  verificação por share dá abort identificável; pares de nonce são
  de uso único e queimados após a segunda rodada (reuso entre
  desafios vazaria o share). Quaisquer 5 do tier normal e quaisquer
  6 do tier de estresse assinam; os dois tiers têm chaves distintas
  e um agregado de estresse nada prova sob a chave normal; shares
  abaixo do limiar não agregam em assinatura que verifica.
  Protótipo só em processo: ainda sem transporte de rede entre
  operadores de oráculo.
- Atestação DLC de limiar / grades de CET por tier da Fase 2
  (2026-12-15): `prototype/oracle/threshold_dlc.py`. Premissa, e
  uma correção: uma assinatura agregada FROST não completa uma
  CET pré-assinada, porque seus fatores de ligação fazem o nonce
  agregado depender da mensagem e do subconjunto de assinantes,
  então ele nunca pode ser o ponto de nonce R anunciado antes do
  financiamento, do qual todo ponto adaptador T_m = R + e_m*P é
  derivado. A correção compartilha os dois segredos por limiar:
  por tier, um DKG para a chave do tier e um segundo, novo a cada
  evento de cofre, para o nonce do evento k (ninguém detém
  nenhum dos dois). O anúncio publica os dois pontos even-y,
  então cada tier deriva sua própria grade de 301 CETs para o
  mesmo cofre (as grades normal e de estresse são disjuntas;
  quatro pontos distintos de chave/nonce, fixados juntos sob
  `oracle_set_id`), e shares de atestação
  z_i = lambda_i*(k_i + e_m*x_i) somam s_m = k + e_m*x, que
  completa exatamente a CET daquele tier para aquele outcome e
  também verifica como assinatura BIP340 sob a chave do tier. A
  verificação por share dá abort identificável; o share de nonce
  de cada assinante queima no primeiro uso (um segundo share sob
  um nonce de evento vaza o share da chave, então a disciplina
  de uso único é estrutural); conjuntos abaixo do limiar recusam
  antes da queima; uma atestação normal não completa CET de
  estresse e vice-versa; uma assinatura de rodada FROST sobre a
  mensagem do outcome é testada não completando CET alguma.
  Limites honestos: só em processo, sem transporte entre
  operadores nem rodada de reclamação no DKG, anúncio sem
  assinatura (as partes o fixam nos termos do cofre) e tier de
  estresse ainda regra de registro e não trava em L1. 8 testes
  offline (`prototype/oracle/tests/test_threshold_dlc.py`).
- Duas grades por tier da Fase 2 no crate Rust (2026-12-15):
  `prototype/sfd-vault/src/oracle_set.rs` carrega o par de
  anúncios fixado para um evento de cofre (normal 5-de-7,
  estresse 6-de-7; quatro pontos distintos even-y de
  chave/nonce, vinculados ao vault id, à moeda e à maturidade
  nos termos), deriva a grade adaptadora de 301 pontos de cada
  tier, recusa grades não disjuntas e calcula o `oracle_set_id`
  sobre JSON canônico byte-idêntico ao do módulo Python
  (incluindo o escape `ensure_ascii` do Python), então a rodada
  de preço v2 e os termos do cofre fixam os mesmos bytes; um
  vetor entre linguagens fixa o id do conjunto e os dois pontos
  do passo 100 nas duas suítes de teste.
  `presign_oracle_set_cets` / `verify_presigned_oracle_set_cets`
  pré-assinam e verificam as duas grades sobre a mesma saída de
  financiamento; cada tier assina a partir de uma semente mestra
  MuSig2 separada por domínio (vinculada ao id do conjunto e ao
  tier), porque as grades compartilham cofre, passos e
  transações de CET — assinar as duas a partir das sementes
  mestras cruas reusaria todo nonce secreto em duas assinaturas
  adaptadoras e vazaria as chaves das duas partes. O segredo de
  atestação de cada tier completa só a CET da sua própria grade,
  e o portão de recebimento recusa as grades trocadas, então o
  limiar de estresse não pode ser rebaixado na configuração.
  Limites honestos inalterados: anúncio sem assinatura, tier de
  estresse regra de registro e não trava em L1, sem transporte
  entre operadores nem rodada de reclamação no DKG, e os
  formatos de fio da sessão de duas partes/configuração ainda
  carregam uma grade só (forma da Fase 1).

- Configuração de duas partes do conjunto de oráculos da Fase 2 /
  formatos de fio (2026-12-15): as duas grades por tier agora
  podem ser co-assinadas do jeito que a configuração real roda —
  cada parte detém só o próprio segredo e o conjunto de
  oráculos fixado. `begin_oracle_set_signing` /
  `OracleSetSigningSession::sign` /
  `aggregate_oracle_set_signatures` compõem duas sessões da
  Fase 1, uma por tier, cada uma iniciada a partir da semente do
  tier separada por domínio e vinculada ao id do conjunto de
  oráculos e ao tier (assinar as duas grades a partir da
  semente mestra crua reusaria todo nonce secreto MuSig2 em
  assinaturas adaptadoras e vazaria a chave da parte); o
  reembolso é assinado exatamente uma vez (nonce e parcial de
  reembolso da sessão normal, a parcial de reembolso embutida
  da sessão de estresse descartada sem publicação), cópias ou
  repetições de nonce da contraparte em qualquer grade ou no
  reembolso são recusadas na assinatura e na agregação, e
  conjuntos ou parciais normal/estresse trocados da contraparte
  falham na agregação em vez de produzir um agregado válido
  para os tiers alegados. As grades agregadas são
  byte-idênticas às de `presign_oracle_set_cets` para as mesmas
  sementes mestras, e a agregação só retorna depois que
  `verify_presigned_oracle_set_cets` e `verify_signed_refund`
  aceitam. Os kinds de fio/armazenamento 4-6 sob o magic SFD1
  existente (nonces públicos, assinaturas parciais,
  configuração pré-assinada carregando as duas grades) vinculam
  vault id e `oracle_set_id` no cabeçalho (mais o papel da
  parte nos kinds 4-5), decodificam com comprimento exato e
  falha fechada (magic/kind/vault/id do conjunto/papel errados,
  truncado ou longo demais, nonce inválido ou repetido entre
  tiers, escalar inválido, grades ou chaves de tier trocadas,
  assinatura corrompida), e bytes dos kinds 1-3 da Fase 1 são
  recusados pelos novos decodificadores e vice-versa. 4 novos
  testes Rust (108 testes Rust no total). Limites honestos
  atualizados: os formatos de fio da sessão de duas
  partes/configuração agora carregam as duas grades; restam o
  transporte entre operadores e a rodada de reclamação no DKG,
  o anúncio sem assinatura e o tier de estresse como regra de
  registro e não trava em L1.
- Fase 2 rodada de reclamação do DKG (2026-12-15):
  `prototype/oracle/frost.py` agora roda o DKG em rodadas
  explícitas em vez de derivar toda share dentro de um único
  processo, onde uma distribuição ruim nem podia ser
  representada. A rodada 1 transmite os compromissos de Feldman
  mais uma prova de conhecimento Schnorr do termo constante
  (vinculada a dealer, limiar, participantes e ponto de
  compromisso); prova inválida, compromisso identidade ou
  contagem errada de compromissos desqualifica o dealer
  publicamente, sem precisar de reclamação. As shares da
  rodada 2 são verificadas por Feldman por cada destinatário;
  share inválida ou ausente vira reclamação pública carregando
  a share recebida. Reclamação cuja share verifica é
  comprovadamente falsa: o reclamante é desqualificado como
  dealer e mantém a share válida. Caso contrário, o dealer
  deve transmitir a share correta; transmissão que verifica
  repara a reclamação e mantém o dealer qualificado, resposta
  inválida ou ausente desqualifica o dealer e exclui toda a
  sua contribuição. A chave do grupo e cada share secreta somam
  só dealers qualificados, e o DKG aborta quando menos de
  `threshold` dealers se qualificam -- sob a premissa de menos
  de `threshold` corruptos, isso garante pelo menos um dealer
  qualificado honesto, então o tier de estresse (6-de-7) tolera
  no máximo uma desqualificação. `dkg_with_transcript` devolve
  o conjunto qualificado, os motivos de desqualificação e os
  desfechos das reclamações; os dois DKGs do DLC de limiar
  (chave do tier e nonce do evento) herdam a rodada via
  `frost.dkg`. 12 testes novos (18 FROST no total). Limites
  honestos: ainda em processo, sem transporte entre operadores,
  e alegação de share ausente não é provável sem evidência de
  transporte (reparo por transmissão do dealer ou
  desqualificação é o limite); isto é Joint-Feldman, não GJKR
  -- a prova de conhecimento bloqueia o cancelamento rogue-key,
  mas um dealer rushing ainda pode abortar seletivamente e
  enviesar a chave do grupo, então uniformidade da chave não é
  alegada; revelações por reclamação são limitadas a uma share
  por reclamante por dealer, então um dealer honesto vaza menos
  de `threshold` shares. Restam: transporte entre operadores, o
  anúncio sem assinatura e o tier de estresse como regra de
  registro e não trava em L1.
- Fase 2 anúncio assinado (2026-12-15): o anúncio era o último
  objeto da Fase 2 sem assinatura -- as partes fixavam as duas
  chaves de tier e os nonces de evento nos termos do cofre, mas
  nada provava que os operadores de um tier tinham endossado os
  pontos fixados, então um anúncio substituído era
  indistinguível de um real até a atestação falhar. Agora cada
  tier assina o próprio anúncio via FROST em
  `prototype/oracle/threshold_dlc.py` (`sign_announcement` /
  `sign_oracle_set`, `verify_signed_announcement` /
  `verify_signed_oracle_set`): JSON canônico com separação de
  domínio (mesma canonização do `oracle_set_id`), só nonces de
  assinatura frescos -- as shares do nonce do evento ficam sem
  queimar e a única atestação continua funcionando depois da
  assinatura, testado -- verificação por share com aborto
  identificável, conjuntos de assinantes abaixo do limiar ou
  malformados recusados antes de abrir qualquer sessão, e
  assinatura fechada depois que qualquer participante atesta. O
  invólucro não carrega lista de assinantes, porque um agregado
  não consegue provar uma (a rodada v2 rejeita `signer_count`
  pelo mesmo motivo); ele prova que pelo menos `threshold`
  operadores endossaram exatamente estes pontos e termos. Uma
  assinatura cujo R é igual a um ponto chave/nonce fixado é
  recusada dos dois lados (R == nonce do evento vazaria a chave
  do tier contra a atestação, R == chave do tier diretamente), e
  o portão do conjunto também recusa colisões de R entre tiers e
  R de assinatura compartilhado. Termos adulterados, assinaturas
  ou anúncios trocados entre tiers, anúncios sem assinatura e
  listas de assinantes alegadas falham na verificação. Limites
  honestos: em processo, sem transporte entre operadores; a
  assinatura torna o anúncio autocertificável, mas não substitui
  a fixação nos termos do cofre (um limiar poderia assinar dois
  anúncios para um evento; só o fixado financia); o tier de
  estresse continua regra de registro, não trava em L1. Restam:
  transporte entre operadores e a regra de registro do tier de
  estresse. 4 testes novos (13 no DLC de limiar no total).
- Fase 2 transporte entre operadores (2026-12-15): a RFC 9591
  assume que o FROST roda sobre canais autenticados e o DKG
  precisa de um canal autenticado e confidencial por par de
  operadores mais um canal de broadcast, mas todo objeto da
  Fase 2 ainda se movia dentro de um único processo, então
  nenhuma dessas premissas existia em código. O novo
  `prototype/oracle/transport.py` é a camada de envelopes sobre
  um relay não confiável: um roster fixado mapeia ids de
  operadores para chaves de identidade BIP340 (`roster_id` é o
  hash do roster inteiro), uma sessão vincula uma execução do
  protocolo a roster + propósito + contexto (por exemplo o
  `oracle_set_id`), e cada envelope é assinado pela chave de
  identidade do remetente sobre JSON canônico com separação de
  domínio cobrindo roster, sessão, tipo, fase, remetente,
  destinatário, número de sequência, hash do envelope anterior
  e payload -- um relay pode atrasar, duplicar, reordenar ou
  descartar, mas não forjar, redirecionar nem alterar, e uma
  share não pode ser atribuída a um operador que não a enviou.
  Reentrega idêntica é duplicata idempotente; o mesmo
  (remetente, seq) ou elo da cadeia com bytes diferentes é
  equivocação, registrada com os dois hashes de envelope como
  evidência e recusada. Tipos confidenciais (shares privadas do
  DKG) precisam ser cifrados para exatamente um destinatário --
  ECDH efêmero em secp256k1, derivação de chaves por hash com
  tag vinculada ao cabeçalho, ChaCha20 (vetor de bloco da
  RFC 8439 fixado nos testes), HMAC-SHA256 encrypt-then-MAC
  verificado antes de decifrar -- e são recusados em texto
  claro ou como broadcast; tipos de broadcast (compromissos,
  reclamações e respostas do DKG) são recusados endereçados a
  um único destinatário, então um dealer não consegue mostrar
  compromissos diferentes a operadores diferentes por esta
  camada. Ponta a ponta nos testes: cinco operadores fazem
  broadcast dos compromissos de nonce do FROST, coletam uns dos
  outros pelas suas caixas de entrada, enviam shares de
  assinatura ao coordenador, e o agregado verifica como BIP340.
  Limites honestos: uma camada de envelopes, não uma rede -- sem
  sockets, relay, liveness nem defesa contra descarte (o FROST
  não é robusto contra não-cooperação de qualquer forma);
  chaves de identidade são de longo prazo, sem rotação/revogação
  definida; a composição de cifra é Python puro em grau de
  protótipo, não uma pilha Noise/TLS auditada, que produção deve
  substituir como portadora mantendo a vinculação do envelope;
  broadcast significa endereçado a todos, não acordo bizantino,
  com a evidência de equivocação como material de reclamação.
  Restam: ligar as próprias rodadas do DKG a estado por operador
  (hoje o DKG ainda roda em processo e só a assinatura é
  exercitada sobre o transporte), uma portadora real, e a regra
  de registro do tier de estresse. 10 testes novos.
- Fase 2 DKG sobre o transporte (2026-12-15): as rodadas do DKG
  agora rodam sobre estado por operador, usando os envelopes de
  transporte (novo `prototype/oracle/dkg_transport.py`),
  fechando o item de ligação que restava do bullet anterior.
  Cada operador guarda só o próprio polinômio, o próprio segredo
  de identidade e as shares endereçadas a ele; todo o resto
  chega pela sua caixa de entrada: fase 1, broadcast dos
  compromissos de Feldman mais a prova de conhecimento; fase 2,
  um envelope confidencial de share por destinatário; fase 3,
  broadcast das reclamações carregando a share recebida (ou
  nenhuma, para share ausente, malformada ou endereçada a outro
  operador); fase 4, broadcast das respostas dos dealers. Os
  fechamentos de fase são prazos locais, e a finalização espelha
  o `frost.py` exatamente, a partir das mensagens que aquele
  operador realmente recebeu: prova de conhecimento inválida,
  compromisso identidade/inválido ou contagem errada de
  compromissos desqualifica o dealer publicamente; reclamação
  cuja share carregada verifica é comprovadamente falsa e
  desqualifica o reclamante como dealer; reclamação sem reparo
  desqualifica o dealer, com toda a sua contribuição excluída;
  menos de `threshold` dealers qualificados aborta; e dealer
  desqualificado continua participante e signatário. Broadcasts
  conflitantes -- inclusive dealer equivocando compromissos,
  detectado como evidência de sequência/cadeia do transporte --
  desqualificam o remetente com base em evidência assinada. A
  equivalência está fixada em testes: os mesmos polinômios pelo
  DKG em processo e pelo transporte dão a mesma chave de grupo
  e as mesmas shares secretas, e as shares resultantes assinam
  como BIP340 comum. Os testes adversariais cobrem reparo de
  share ruim, respostas inválidas e ausentes, reclamações
  falsas versus forjadas, envelopes de share adulterados e
  endereçados ao operador errado, replay entre sessões de tier
  e para a caixa de entrada errada, reentrega duplicada e
  aborto abaixo do threshold. Limites honestos: ausência não
  pode ser provada -- compromisso, share, reclamação ou resposta
  ausente no prazo é indistinguível de descarte pelo relay,
  então reparo e desqualificação por falta de resposta são
  regras de prazo, não prova de quem mentiu, e reclamação
  carregando share inválida não prova que o dealer a enviou (o
  reparo por broadcast, com shares reveladas limitadas como
  antes, é o limite). Broadcast continua sendo endereçado a
  todos, não broadcast confiável nem acordo bizantino: broadcast
  descartado para um subconjunto faz as visões dos operadores
  divergirem (testado: reclamação descartada divide o conjunto
  qualificado) em vez de concordarem em silêncio com uma chave
  errada; equivocação só desqualifica para operadores que
  recebem os dois envelopes; e operador que nunca reclama de uma
  share ruim não consegue finalizar, em vez de derivar uma share
  errada. O viés de chave por aborto seletivo do Joint-Feldman
  permanece, e ainda não há portadora, relay nem liveness.
  Mudança viabilizadora: a multiplicação escalar do `bip340.py`
  passou para coordenadas Jacobianas (como no `frost.py`,
  resultados idênticos, fixados pelo teste de vetor BIP340),
  porque a inversão afim a cada passo fazia uma verificação de
  envelope levar mais de um segundo e uma execução do DKG sobre
  o transporte impraticável de testar. Restam: uma portadora
  real com temporização de fases/liveness,
  ligar os DKGs da chave do tier e do nonce do evento mais a
  assinatura do anúncio a esse estado por operador de ponta a
  ponta, e a regra de registro do tier de estresse. 15 testes
  novos.
- Fase 2 operador do tier de ponta a ponta (2026-12-15): o item
  de ligação acima está feito (novo
  `prototype/oracle/tier_operator.py`), então nenhum objeto
  guarda o segredo de outro operador em nenhum ponto do ciclo
  de vida do tier. Cada operador roda o DKG da chave do tier
  uma vez por época de chave sobre o transporte e reutiliza
  essa share de chave entre eventos; por evento, roda um DKG
  novo do nonce do evento cuja sessão vincula os termos
  completos do evento e a sua pubkey do tier finalizada, e
  então constrói o anúncio localmente a partir das suas duas
  chaves de grupo -- anúncios idênticos são a checagem de
  acordo, e um broadcast descartado faz os anúncios (e portanto
  as sessões de assinatura) divergirem visivelmente em vez de
  concordarem em silêncio (testado). A assinatura do anúncio é
  FROST sobre envelopes broadcast vinculados ao hash do
  anúncio, ao conjunto de assinantes e ao número da tentativa:
  qualquer operador agrega com verificação por share contra as
  verification shares públicas dos transcripts do DKG (agora
  expostas pela finalização do `dkg_transport.py`, deriváveis
  só dos broadcasts), uma share ruim aborta de forma
  identificável, uma tentativa falha repete sob novo número de
  tentativa com nonces novos e shares mortas não fazem replay
  para nada, e payloads conflitantes de um assinante envenenam
  a sessão com o remetente nomeado em vez de escolher um
  vencedor. A atestação é uma sessão por evento vinculada ao
  anúncio assinado, ao resultado e ao conjunto de assinantes
  antes de qualquer revelação; atestar antes de o anúncio estar
  assinado localmente, ou com conjunto abaixo do threshold, é
  recusado sem queimar a share do nonce, as shares são
  broadcast para qualquer operador agregar o segredo (um
  coordenador não consegue retê-lo), e um event_id é usado no
  máximo uma vez por operador. Os dois tiers rodam o ciclo
  completo nos testes (normal 5-de-7, estresse 6-de-7),
  incluindo reutilização da chave entre dois eventos com
  nonces de evento distintos. Limites honestos: ainda sem
  portadora/relay/liveness (os envelopes vão para o chamador),
  broadcast é endereçado a todos, não acordo bizantino, e o
  estado do operador é só em memória -- nada persiste share de
  chave, nonce queimado ou event_id usado entre reinícios,
  então persistência com ordenação queimar-antes-de-revelar é
  exigida antes de qualquer implantação real e não é alegada.
  Restam: uma portadora real com temporização de
  fases/liveness, persistência do estado do operador, e a
  regra de registro do tier de estresse. 8 testes novos.
- Fase 2 persistência do estado do operador (2026-12-15): o
  item de persistência acima está feito (novo
  `prototype/oracle/operator_state.py`, ligado ao
  `tier_operator.py` como `state_path`/`TierOperator.restore`).
  Com um caminho de estado, o estado de uso único do operador
  -- share de chave, event_ids e tentativas de assinatura
  usados, share do nonce do evento e anúncio finalizados,
  anúncio assinado, e o vínculo da atestação queimada com o
  envelope exato revelado -- é um snapshot cifrado em repouso
  sob chave derivada do segredo de identidade (nunca guardado;
  ChaCha20 + encrypt-then-MAC, cabeçalho vinculado como dados
  associados), salvo atomicamente em modo 0600 com fsync de
  arquivo+diretório ANTES de a revelação que ele queima sair
  do processo (queimar-antes-de-revelar: uma queda pode perder
  uma revelação, nunca desqueimá-la). Um operador reiniciado
  não consegue repetir um event_id ou tentativa de assinatura
  usados nem revelar um segundo resultado de atestação sob um
  nonce de evento; reabrir o mesmo vínculo reemite os bytes
  idênticos do envelope, e a agregação funciona depois que os
  pares reentregam seus envelopes broadcast. O que
  deliberadamente não é persistido morre no reinício em vez de
  retomar: um DKG de chave/evento inacabado (essa época/evento
  está morto; nova época/event_id) e uma tentativa aberta de
  assinatura do anúncio (repetir sob nova tentativa com nonces
  novos). Um operador vivo por arquivo de estado é imposto por
  flock vitalício num arquivo de trava lateral; a carga é
  fail-closed (symlink, modo diferente de 0600, adulteração,
  identidade errada, cabeçalho reetiquetado, tudo recusa), e os
  métodos de cerimônia recusam repetir após a finalização.
  Limites honestos: composição cripto pura em Python de grau
  protótipo, sem rotação de chave, e rollback de snapshot para
  uma cópia de backup revive o que aquele snapshot ainda não
  tinha queimado (um contador monotônico de geração é
  registrado para forense; implantação real precisa de âncora
  externa ou de não fazer backup), envelopes recebidos não são
  persistidos, e sem `state_path` o operador continua só em
  memória. Restam: uma portadora real com temporização de
  fases/liveness e a regra de registro do tier de estresse.
  3 testes novos.
- Fase 2 portadora emulada com temporização de fases/liveness
  (2026-12-15): o item da portadora acima está feito como
  código emulado (novo `prototype/oracle/carrier.py`), pela
  regra só-nós-e-código -- sete operadores independentes numa
  rede real são limite de implantação pós-v1.0, nunca trava da
  v1.0. Até aqui a única portadora era código de harness de
  teste entregando instantaneamente, em ordem, exatamente uma
  vez. A portadora emulada roteia os envelopes assinados num
  relógio virtual determinístico (só para frente): `run_phase`
  abre uma janela com prazo, roteia tudo que os operadores
  produzem, avança até o prazo, então roda os fechamentos de
  fase do protocolo, e reporta quem submeteu, quem ficou em
  silêncio, o que foi derrubado e o que ainda está em trânsito
  além do prazo. A injeção de falhas é determinística: atraso
  por enlace (reordenação cai de atrasos desiguais), enlaces
  derrubados, entregas duplicadas e partições seguradas até um
  tempo de cura ou uma cura explícita. Uma entrega além da sua
  janela é registrada como atrasada e pousa num operador que
  já fechou a fase, então um compromisso lento desqualifica
  seu dealer naquela visão e o anúncio diverge visivelmente em
  vez de concordar em silêncio (testado); uma entrega recusada
  é registrada com seu erro e não bloqueia ninguém; contadores
  de liveness por operador (submissões, entregas, recusas,
  último visto) reportam silêncio como evidência, nunca como
  veredito. O ciclo de vida completo do tier -- cerimônia de
  chave, DKG do evento, assinatura do anúncio com dois
  operadores em silêncio na fase de shares, atestação -- roda
  sobre ela sob atraso/duplicação/reordenação. Limites
  honestos: um processo, um relógio virtual compartilhado (sem
  desvio de relógio entre operadores), sem sockets nem
  TLS/Noise, sem limites de banda, parâmetros de falha
  escolhidos pelo teste em vez de medidos; uma portadora de
  produção substitui sockets e um canal seguro auditado sob o
  mesmo vínculo de envelope e contrato de prazos. Resta: a
  regra de registro do tier de estresse. 5 testes novos.
- Fase 2 regra de registro do tier de estresse (2026-12-15):
  o item de registro acima está feito (novo
  `prototype/oracle/booking.py`). Até aqui
  `attestation_v2.validate_round_v2` conseguia julgar uma
  rodada v2 assinada, mas nada registrava contra o veredito.
  O livro-razão do keeper primeiro fixa o conjunto de
  oráculos de cada cofre (as chaves públicas dos dois tiers
  sob `oracle_set_id`; refixar idêntico é idempotente,
  termos diferentes recusam, registrar contra cofre não
  fixado levanta erro e não grava nada), depois julga cada
  tentativa contra as chaves fixadas -- nunca chaves
  fornecidas pelo chamador -- e a acrescenta encadeada por
  hash, registrada ou rejeitada, de modo que uma liquidação
  de tier normal apresentada durante um breaker fica
  preservada como evidência de auditoria, com as leituras de
  estresse/breaker do keeper e a lista de falhas, em vez de
  ser descartada em silêncio. Regras impostas: o
  `oracle_set_id` da rodada precisa igualar o fixado;
  durante um breaker, liquidação/roll-check de tier normal
  é rejeitada, mint é rejeitado em qualquer tier, e uma
  liquidação de tier de estresse registra; uma rodada
  registra uma vez no livro inteiro (replay entre cofre ou
  propósito recusa; uma tentativa rejeitada não queima a
  rodada); mint e liquidação registram no máximo uma vez
  por cofre, enquanto roll_check repete com rodadas
  distintas. As entradas guardam a rodada inteira, e
  `from_dict` re-deriva os hashes da cadeia, a unicidade
  dos pins e a avaliação inteira de registro por entrada,
  de modo que um rótulo "booked"/"rejected" forjado falha
  ao carregar mesmo com hashes recalculados. Limites
  honestos: regra de política para keepers honestos, não
  trava de L1 (a grade normal de CETs continua gastável por
  cinco oráculos em conluio); as leituras de
  estresse/breaker são contexto fornecido pelo keeper,
  registrado para auditoria, não provado pelo livro-razão;
  livro-razão de um só keeper, em memória, sem consenso,
  replicação ou disciplina de persistência, e o pin não é
  conferido contra os termos do cofre on-chain; ainda não
  ligado a um motor de mint/redeem. Resta: essa ligação
  (próxima fatia da Fase 2). 13 testes novos.
- Fase 2 motor emulado de mint/redeem (2026-12-15): a
  ligação acima está feita (novo `prototype/engine.py`). O
  motor detém um livro-razão de registro e seu próprio
  diário encadeado por hash, e uma transição só se aplica
  se o registro dela foi aceito, precificada pela rodada
  registrada e nada mais: mint emite oferta SATX contra
  colateral floor(mint * 1e8 / P0) por lado com a taxa de
  mint de 0,10% registrada, redeem paga a divisão do CET
  mais próximo com a taxa de redeem de 0,10% saindo da
  perna do usuário e queima a oferta, roll_check registra
  preço e se a rolagem é devida e não move nada. Uma
  tentativa rejeitada (tier normal durante breaker, mint
  durante a pausa, rodada repetida) não muda saldo nenhum;
  a entrada de registro é a evidência de auditoria. Duas
  pré-checagens rodam antes do registro para uma rodada
  nunca ser queimada por uma tentativa que o motor não
  pode aplicar: redeem/roll-check de cofre não aberto e
  preço de liquidação fora da faixa de CET levantam erro e
  não registram nada. O diário guarda o seq de registro e
  o hash da rodada que cada transição consumiu; `from_dict`
  rejulga o livro-razão de registro, repete o diário
  recalculando cada valor a partir da rodada consumida e
  dos termos fixados, e exige que cada entrada registrada
  seja consumida exatamente uma vez, de modo que um
  registro feito contornando o motor ou um pagamento
  forjado falha ao carregar mesmo com as duas cadeias de
  hash recalculadas. Limites honestos: emulação num
  processo (saldos são números de livro-razão, nenhum CET
  completado, nada transmitido), o registro continua
  política e não trava de L1, um só keeper sem consenso ou
  disciplina de persistência, taxas acumulam sem divisão
  de destinatário (decisão aberta da Fase 2), execução da
  rolagem, forwards e o AMM ainda não ligados. Resta:
  execução da rolagem contra o roll_check registrado
  (próxima fatia da Fase 2). 12 testes novos.
- Fase 2 execução emulada da rolagem (2026-12-15): o motor
  agora rola. `Engine.roll` registra propósito "settlement"
  contra o cofre antigo (ele liquida uma vez, então o uso
  único encaixa) e, se o registro for aceito, fecha-o na
  divisão do CET mais próximo e reabre um cofre sucessor --
  mesma moeda, tamanho de mint, partes e conjunto de
  oráculos fixado, id novo e vencimento novo de 7 dias -- no
  preço atestado com colateral floor(mint * 1e8 / P1) por
  lado, espelhando lifecycle.roll/WP6. A parcela do CET de
  cada lado financia seu lado novo: o que falta é o top-up
  daquele lado (o top-up do HP que o WP6 verifica on-chain),
  o que sobra é excesso creditado de volta, de modo que
  total antigo + top-ups = total novo + excessos exatamente.
  A oferta não muda (continuação, sem queima/reemissão); as
  taxas que seriam cobradas nas duas pernas (redeem/mint)
  são registradas e nenhuma é cobrada, porque se a rolagem
  cobra essas taxas continua sendo a decisão aberta da
  Fase 2. Durante um breaker a rolagem segue a regra de
  liquidação (tier de estresse exigido, tier normal recusado
  e registrado, nenhum sucessor ou pin criado); ela não
  emite oferta nova, então a pausa de mint não se aplica à
  perna de reabertura -- política registrada da emulação,
  não citação do whitepaper. Pré-checagens antes do registro
  (cofre não aberto, id de sucessor existente, preço fora da
  faixa de CET, rolagem não devida no gatilho de +-30% nem
  no vencimento, colateral de reabertura zero) levantam erro
  e não queimam nem a rodada nem o uso único da liquidação.
  `from_dict` repete as rolagens recalculando cada valor e
  exige que o pin do sucessor case com o conjunto de
  oráculos fixado do cofre antigo. Limites honestos:
  top-ups/excessos são números de livro-razão (nenhuma parte
  é provada como tendo pago, nenhuma transação de CET/roll
  construída -- o WP6 on-chain continua Fase 1), o registro
  continua política e não trava de L1, um só keeper,
  forwards e o AMM ainda não ligados. Resta: fatias de
  forwards/AMM e as decisões de destinatário das taxas e de
  taxa da rolagem. 6 testes novos.
- Fase 2 AMM híbrido emulado (2026-12-15): o híbrido da
  seção 4.5 decidido em 2026-12-07 agora existe como código
  (novo `prototype/amm.py`), enquanto as rolagens on-chain
  do WP6 esperam o vencimento de 2026-12-22. Um pool por
  par, só centavos inteiros, taxa do oráculo como racional
  exato (centavos da moeda de cotação por centavo da moeda
  base). O sub-pool CL -- uma posição estilo a concentrated-liquidity AMM design v3
  sobre [centro / (1 + r), centro * (1 + r)] -- preenche
  primeiro, até a borda da faixa e não além (a parada dura
  contra fluxo tóxico); o restante vai para o sub-pool
  stableswap estilo the stableswap design (saldos escalados pelo preço,
  Newton em Decimal, como no simulate.py). Um swap é cotado
  inteiro primeiro e é atômico: se os pools combinados não
  conseguem preenchê-lo ou a saída líquida fica abaixo do
  mínimo do chamador, ele levanta erro e não muda nada --
  essa recusa é a entrega para o backstop de mint/redeem,
  que não é ligado ao AMM nesta fatia. A taxa de 0,05% sai
  da saída bruta, com floor, para um saldo de taxas
  registrado por moeda, sem divisão entre destinatários
  (decisão aberta da Fase 2). A amplificação A do
  stableswap e a faixa do CL em bps são parâmetros
  obrigatórios do construtor, sem padrões: A=100/A=1000 e
  10 bps são valores do shoot-out, não valores adotados.
  `recentre(nova taxa)` rebalanceia as reservas do CL para
  o novo centro preservando o valor do pool na nova taxa,
  com a poeira de arredondamento em floor para as taxas da
  moeda de cotação, de modo que valor nunca é criado; a
  guarda real de saque/redepósito com taxas acima do custo
  (precedente a crypto-swap) não está decidida e nenhuma
  é inventada. Conferência contra a seção 4.5, replicando
  o pool do shoot-out por sub-pool: slippage do CL de
  0,111 bp em 10.000 EUR e 1,080 bp em 100.000 EUR;
  stableswap de 1,083 bp com A=100 e 0,111 bp com A=1000
  (tabela: 0,11 / 1,08 / 1,08 / 0,11 bp). O journal
  registra os termos de gênese mais swaps/recentres
  encadeados por hash; `from_dict` repete recalculando
  cada valor, de modo que valor ou taxa forjados falham ao
  carregar mesmo com os hashes recalculados. Limites
  honestos: saldos de livro-razão em um processo, sem
  rollup, token ou fundos reais; uma única posição CL (a
  liquidez real fragmentada é pior, seção 4.5); a taxa do
  oráculo é fornecida pelo chamador, ainda não ligada às
  rodadas de atestação registradas; cotas de LP e
  depósito/saque ainda não existem; o backstop de
  mint/redeem não está ligado. Resta: ligar a taxa às
  rodadas registradas, ligar o backstop, forwards e as
  decisões de divisão de taxas/A/faixa. 18 testes novos.

- Fase 2 taxa do AMM ligada às rodadas (2026-12-15): o
  centro do pool não é mais afirmado pelo chamador. O novo
  `prototype/bound_amm.py` é dono de um livro de registros
  (booking) e de um pool híbrido, e a gênese e cada
  recentramento tiram sua taxa de uma rodada registrada para
  o novo propósito de atestação `amm_rate` -- durante um
  circuit breaker esse propósito exige o nível de estresse
  (6-de-7), como settlement/roll_check, de modo que o centro
  não se move sobre a atestação mais fraca justamente quando
  o breaker desconfia dela. A taxa é o racional exato dos
  preços de liquidação da rodada (EUR/USD:
  `btc_usd_twap_cents` / `btc_eur_derived_cents`, par
  inverso trocado), de modo que o centro do AMM é
  consistente com a liquidação das CETs por construção; só
  existem pools EUR/USD e USD/EUR (uma rodada v2 não
  precifica nada além disso, a largura segue congelada). Um
  registro recusado -- nível normal durante breaker, rodada
  repetida/velha, conjunto de oráculos errado, assinatura
  ruim -- deixa o pool completamente inalterado e fica
  registrado como evidência; `amm_rate` não é de uso único,
  mas uma rodada ainda se registra uma vez no livro inteiro.
  Reservas, A e a faixa do CL seguem obrigatórios, sem
  padrões. `from_dict` rejulga o livro de registros, repete
  o journal recalculando a taxa de cada rodada consumida e
  cada valor, e exige cada entrada `amm_rate` registrada
  consumida exatamente uma vez, de modo que taxa/valor
  forjados falham ao carregar mesmo com as cadeias de hash
  recalculadas. Limites honestos: emulação em um processo,
  o registro é política do keeper, não trava de L1, um só
  keeper, sem rollup/token/fundos reais; o backstop de
  mint/redeem ainda não está ligado, e se os swaps pausam
  durante um breaker está indecidido (os swaps continuam no
  último centro registrado; nenhuma pausa inventada). Resta:
  ligar o backstop, forwards e as decisões de divisão de
  taxas/A/faixa. 15 testes novos do AMM ligado mais 1 teste
  do propósito de atestação.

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
| Seca da faucet / limites por pedido (25 pedidos por carteira a 10 mil sats) | Média | Acumular ao longo de dias; alternativa a staking-protocol candidate (3 pedidos por carteira); escala de fallback US$ 10 / €10 (4 pedidos por carteira); nunca usar fundos de mainnet nem moedas de terceiros |
| Nó local nunca sincroniza (saída P2P bloqueada) | Certa nesta VM | API pública para visão da cadeia + transmissão; nó mantido como carteira/assinador; se a política de saída mudar, retestar a sincronização antes de depender dela |
| Instabilidade da API pública (a explorer B expirou duas vezes numa manhã) | Média | Dois endpoints, ambos sondados pela checagem de ambiente; nunca depender de um só; registrar qual endpoint verificou cada transação |
| Confiança no oráculo único (uma chave atesta as duas pernas) | Alta por desenho (protótipo) | Declarado como só-protótipo em todo lugar; FROST 5-de-7 na Fase 2; divergência além de 0,5% interrompe a liquidação |
| Biblioteca DLC desatualizada ou errada (`rust-dlc` não provado para o SFD) | Média | O WP2 avalia contra os vetores da §3.3 primeiro; vai/não-vai registrado antes de construir sobre ela |
| Erro do operador na rolagem manual (P1 errado, aporte errado) | Média | A CLI calcula o aporte e o exibe antes de assinar; o livro-razão registra cada entrada; o WP6 verifica o valor exato |
| Erro do feed de preço do oráculo numa perna | Baixa–média | Checagem cruzada independente por perna (mediana das exchanges / referência do BCE); regra de outlier de 0,5%; liquidação interrompida na divergência |
| Expansão de escopo para moedas novas | Bloqueada pelo plano de gargalos de 2026-12-09 | Largura congelada: nenhum SATZAR nem outra moeda até o protótipo Signet rodar |

## 8. Critérios de saída (a Fase 1 termina quando todos estes valem)

- [x] As duas carteiras financiadas pela faucet; pagamento de teste
      confirmado (241.111 sats confirmados em cada uma, distribuição
      confirmada no bloco Signet 335210, 2026-12-14/15).
- [x] Tabelas de CETs do SATUSD + SATEUR geradas, conferindo com as
      linhas do `simulate.py` dentro de 1 satoshi (crate do WP2,
      2026-12-10 — 35 testes Rust depois que o construtor de CETs
      chegou em 2026-12-11).
- [x] Serviço de atestação de oráculo único assina e verifica;
      preços atestados conferem com checagens independentes dentro de
      0,5% (WP3, 2026-12-11: divergência do cruzamento de 0,11 bps na
      primeira rodada ao vivo).
- [x] Os dois cofres financiados e liquidados na Signet; pagamentos
      conferem com a simulação dentro de 1 satoshi (WP5 fechado em
      2026-12-15: SATUSD e SATEUR liquidados numa única rodada do
      oráculo, as duas CETs confirmadas no bloco Signet 335268).
- [x] Cruzamento implícito SATEUR/SATUSD dentro de 0,5% do EUR/USD do
      oráculo (perna de cruzamento do WP6, 2026-12-15: divergência de
      0,66 pb).
- [ ] Uma rolagem manual executada com o aporte exato do HP — **ainda
      não vencida**: os dois cofres liquidaram dentro da banda de
      ±30%, então as rolagens do WP6 vencem no vencimento em
      2026-12-22 (SATUSD época 1797918628, SATEUR época 1797938074;
      aporte exato do SATEUR de 500 sats, SATUSD na forma de saque,
      DECISIONS.md §4).
- [ ] Runbook completo; um segundo operador consegue repetir a
      execução (runbook redigido; repetição por segundo operador ainda
      não feita).
- [x] Nenhuma transação de mainnet, nenhum fundo real, nenhum material
      de chave privada no repositório, no chat ou em qualquer log
      (vale em 2026-12-17; só moedas de teste da Signet).

## 9. Nota de verificação

Os números deste plano são verificados, não afirmados: `simulate.py`
com saída 0 (149 verificações, incluindo a seção do protótipo),
`scripts/audit_currency_math.py` passa 167 checagens independentes em
Decimal nos desenhos das moedas, e `prototype/sfd-vault` passa 35
testes Rust (tabelas de CETs dos dois cofres dentro de 1 satoshi do
`simulate.py`, aporte da rolagem dentro de 1 sat, assinaturas
adaptadoras indo e voltando na CET de +10% dos dois cofres, e o
construtor manual de CETs assinando o sighash BIP-341 real — sighash
verificado de duas formas e fixado no vetor de teste do BIP 341,
tamanho da CET medido em 137 / 154 vB), o construtor do PSBT de financiamento do WP5 passa 5 testes
offline e o construtor da transação de reembolso + co-assinatura na
montagem passam 4, a pré-assinatura da grade inteira de CETs passa 2, a recusa de oráculo/nonce com y ímpar e o vetor fixado do oráculo Python passam 2, a conclusão de CET passa 2, a verificação do conjunto recebido passa 2, a verificação do reembolso recebido passa 2, a conclusão do reembolso passa 2, o vínculo aos termos de construtores/assinadores passa 2, o construtor/assinador da rolagem passa 2, o construtor/assinador da rolagem de saque passa 2, a verificação da rolagem recebida passa 2, a verificação do PSBT de financiamento recebido passa 2, a conclusão de CET vinculada aos termos passa 1, a assinatura da rolagem por parte passa 2, a co-assinatura bipartida da montagem passa 3, a codificação de fio/armazenamento da montagem passa 3, a verificação da transação final de financiamento passa 2, a verificação do CET concluído passa 1, a verificação do reembolso concluído passa 1, os portões do par de financiamento passam 1, o portão do par de montagens passa 1, a autoconsistência dos termos passa 3, o portão do par de pubnonces passa 1, o portão de identidade do par WP5 passa 1, o portão do par de rolagens passa 1, os portões dos pares concluídos passam 1, os portões do par financiamento+montagem passam 1, o portão do par CET concluído+rolagem passa 1, o portão do par rolagem assinada+montagem reaberta passa 1, o portão de frescor do nonce do oráculo entre gerações passa 1, o portão de frescor dos pubnonces das partes entre gerações passa 1, os portões de frescor do nonce do oráculo na abertura de par novo passam 1, o portão de maturidade+teto do locktime do reembolso passa 1, o portão contra cofre reaberto retrodatado passa 1 (97 testes Rust no total: reembolso devolve
exatamente `C` por lado sob locktime imposto, recusas de locktime
zero e dust, locktime comprometido pela assinatura),
`prototype/oracle` passa 30
testes offline (23 do serviço de rodadas + 7 de anúncio/atestação DLC) com a primeira rodada assinada ao vivo verificada em
2026-12-11 (divergência do cross de 0,11 bps), e o driver do ciclo de
vida do WP4 passa 67 testes offline (10 de mint/settle/roll em
dry-run, rodadas forjadas e vencidas recusadas, replay do livro-razão
e detecção de adulteração, aporte do WP6 exato; 14 checagens do portão
de financiamento da visão da cadeia somente-leitura; 7 testes de
mint atestado, contabilidade de taxas, retirada na rolagem para
cima e cross-check do WP6, 2026-12-12; 4 testes de fixação do
oráculo, 2026-12-12; 1 recusa de rodada com janela spot, 2026-12-12;
1 teste de validação das chaves das partes, 2026-12-12; 8 testes de
preflight do WP7; 2 testes de re-derivação do registro de mint,
2026-12-13; 2 testes de re-derivação do registro de fechamento,
2026-12-13; 2 testes de re-derivação do pin/proveniência do mint,
2026-12-13; 2 testes de registro desconhecido/formato
malformado, 2026-12-13; 2 testes de formato exato/campo não
auditado, 2026-12-13; 2 testes de gate de gatilho/vencimento
da rolagem, 2026-12-13; 2 testes de solidez do livro-razão no
preflight, 2026-12-13; 1 teste de identidade do portão de
financiamento, 2026-12-13; 2 testes de consistência do payload
de financiamento e 1 teste de identidade do financiamento no
preflight, 2026-12-13; 2 testes de corroboração entre endpoints e
1 teste de re-derivação entre endpoints no preflight,
2026-12-13; 2 testes de corroboração de endpoint único e 1
teste de fonte única no preflight, 2026-12-13). Sincronização de status (2026-12-17): financiamento e liquidação na
Signet estão **feitos** (WP5 fechado em 2026-12-15, as duas CETs
confirmadas no bloco 335268) e a perna de cruzamento do WP6 está
feita (0,66 pb); o que a Fase 1 ainda não fez são as rolagens do WP6
no vencimento (vencem em 2026-12-22) e a repetição do runbook por um
segundo operador. Contagens atuais, medidas em 2026-12-17 nesta
árvore (as contagens históricas acima são registros datados do seu
dia, não totais atuais): `scripts/audit_currency_math.py` 167
checagens, 0 falhas (executado, saída 0); `simulate.py` saída 0
(executado); a descoberta de testes Python a partir da raiz do
repositório conta 1115 testes em `prototype/tests` e 501 testes em
`prototype/oracle/tests` (`prototype/tests` executado por inteiro em
2026-12-17 na integração 3 do modo hard: 984 executados, OK, 24 pulados; os 33 testes acrescentados desde então (A12 mercado de taxas 21 + B8 quem-paga 12) rodam OK na integração 5 do modo hard, sem afirmar aqui reexecução completa de todos; a integração 6 acrescentou o teste do portão do binário WP5 e rodou as suítes do oráculo tocadas de forma direcionada, 24 OK; a integração 7 acrescentou os 20 testes de capacidade/repasse da B10 (1018 + 20 = 1038; um defeito de import que fazia o módulo novo falhar só na descoberta completa foi achado e corrigido ali) e rodou a raiz 93 OK mais B10/funding/insurance-claim/who-pays de forma direcionada, 54 OK; a integração 8 acrescentou A13 keeper-chain 13 + ligação da B10 15 (1038 + 28 = 1066, remedido por descoberta, as duas suítes rodadas de forma direcionada 28 OK) e os testes de coorte da A15 no oráculo (461 + 22 = 483, direcionados 22 OK; Rust 113 + 3 = 116 contados no código-fonte), sem afirmar aqui reexecução completa da suíte pesada nem do regtest; a frente B10 1.5x acrescentou então 23 testes (1066 + 23 = 1089), rodados de forma direcionada com a ligação econômica 38 OK, as suítes tocadas de engine/lifecycle/keeper/insurance/router/WP5 248 OK (25 pulados) e DLC do oráculo 11 OK, sem afirmar reexecução completa do Python; a integração 9 mesclou então A8 (7 testes de regtest-chain, 1089 + 7 = 1096, remedido por descoberta), B10 e o manual da C4, e rodou de forma direcionada na integração: regtest-chain + 1.5x + ligação econômica 45 OK, engine/lifecycle/keeper-chain/insurance/router/autoroll 190 OK, docs-sync reexecutado após a correção da contagem, sem afirmar reexecução completa do Python pesado nem do regtest; a
contagem do oráculo é de descoberta, com as suítes de limiar tocadas
executadas de forma direcionada, 20 OK, sem afirmar aqui uma
reexecução completa do oráculo; a integração 10 mesclou então a A15
(1096 + 19 = 1115 do protótipo, 483 + 18 = 501 do oráculo, remedidos
por descoberta) com C6/C4 e rodou de forma direcionada: coorte do
oráculo 33 OK, coorte do protótipo 19 OK, WP5 38 OK com o portão do
binário, raiz 93 OK, docs-sync após a correção da contagem; sem
afirmar reexecução completa da suíte Python pesada nem de ensaio em
regtest); a crate Rust carrega 138 funções `#[test]` (131 + 7 da
coorte da A15; `cargo test --offline` completo executado em
2026-12-17 na árvore de integração mesclada: 137 de biblioteca + 1
de binário aprovados, 0 falhas). Nada neste plano promove uma meta a
resultado.

Nota de contagem, 2026-12-17 (frentes de cauda, DECISIONS 37-38;
supera os totais atuais acima, que ficam como registro do seu dia): a
descoberta a partir da raiz do repositório na árvore mesclada conta
1128 testes em `prototype/tests` e 507 testes em
`prototype/oracle/tests`, a crate Rust carrega 142 funções `#[test]`
e a suíte da raiz tem 98 testes. Contagem não é corrida: na integração
a raiz 98 rodou OK, direcionados de cauda/lifecycle/engine 76 OK e
Python de coorte 26 OK; as suítes completas 1128/507 e os ensaios em
regtest não foram reexecutados por inteiro na cabeça nova, e a corrida
completa do oráculo, 501/501, foi na cabeça pré-caudas `c65e835`
(`GATES_C7_C8.pt-BR.md`). Suítes pesadas de coorte pertencem ao release
(cerca de 293 CPU-segundos em debug por setup completo de coorte
contra 38,5 em release).

Nota de contagem, 2026-12-17 (integração hard14/15; supera os totais
acima, que ficam como registro do seu dia): a descoberta a partir da
raiz do repositório na árvore mesclada conta 1132 testes em
`prototype/tests` e 525 testes em `prototype/oracle/tests` (+6 de
atestação de cauda de limiar, +12 de liquidação antecipada), a crate
Rust carrega 146 funções `#[test]` (+4 de liquidação antecipada), a
suíte da raiz tem 107 testes, e `prototype/regtest` carrega 6 testes
offline. O docs-sync tem 123 checagens. Contagem não é corrida: as
corridas exatas desta integração, e o que não rodou completo nesta
cabeça, estão no adendo datado de `GATES_C7_C8.pt-BR.md`. A versão de
desenho fica 0.10.0; 35/37 = 94,6% ao lado de 40,8% da visão completa,
C7/C8 ainda abertos.

Nota de contagem, 2026-12-17 (integração hard16 ciclo 2; supera os totais
acima, que ficam como registro do seu dia — uma frente paralela tinha
editado a nota hard14/15 no lugar para os 1145 da sua própria árvore,
restaurados aqui aos 1132 mesclados): a descoberta a partir da raiz do
repositório na árvore mesclada conta 1201 testes em `prototype/tests`
(+9 cotação v2 do roteador, +4 fonte única do funding, +5 keeper
antecipado, +36 fundo na L1, +14 grade v2, +1 teste de costura
grade-v2/cotação-v2 na integração) e 525 testes em
`prototype/oracle/tests`, a crate Rust carrega 153 funções `#[test]`, a
suíte da raiz tem 111 testes, e `prototype/regtest` carrega 6 testes
offline. O docs-sync tem 133 checagens. Contagem não é corrida: as corridas
exatas desta integração, e o que não rodou completo nesta cabeça, estão no
adendo do ciclo 2 de `GATES_C7_C8.pt-BR.md`. A versão de desenho fica
0.10.0; 35/37 = 94,6% ao lado de 40,8% da visão completa, C7/C8 ainda
abertos.

Nota de contagem, 2026-12-17 (integração hard17 ciclo 3; supera os totais
acima, que ficam como registro do seu dia): a descoberta a partir da raiz do
repositório na árvore mesclada conta 1237 testes em `prototype/tests` (+11 da
rota 301 só-de-saída, +6 do keeper do quadro, +12 da grade v2 antecipada, +5
da fiação da taxa do fundo, +2 testes de costura na integração) e 535 testes
em `prototype/oracle/tests` (+10 do transporte antecipado), a crate Rust
carrega 163 funções `#[test]`, a suíte da raiz tem 111 testes, e
`prototype/regtest` carrega 6 testes offline. O docs-sync tem 133 checagens;
quinze ensaios mais uma sonda em regtest na matriz da CI (fundo só por despacho).
Contagem não é corrida: as corridas exatas desta integração, e o que não
rodou completo nesta cabeça, estão no adendo do ciclo 3 de
`GATES_C7_C8.pt-BR.md`. A versão de desenho fica 0.10.0; 35/37 = 94,6% ao
lado de 40,8% da visão completa, C7/C8 ainda abertos.

Nota de contagem, 2026-12-18 (correções de superfície dos clientes
ocultos mais M5; supera os totais acima): a descoberta conta 1250
testes em `prototype/tests` (adversarial final +10, penhasco/banda
M5 +2, livro inexistente +1), 535 testes em
`prototype/oracle/tests`, 163 funções Rust `#[test]`, suíte da raiz
com 113 testes. Frentes paralelas podem mover isso de novo; quem
integra remede. O bump da versão do desenho é do integrador de
fechamento, não desta fatia.

Nota de contagem, 2026-12-18 (integração das correções finais, DECISIONS
50-52; supera os totais acima): a descoberta a partir da raiz do
repositório na árvore mesclada conta 1265 testes em `prototype/tests`
(os 1250 da árvore de superfície, +14 das correções finais do fundo, +1
do isolamento de entrada malformada; os sete marcadores de defeito
reproduzido aposentados, zero restantes) e 538 testes em
`prototype/oracle/tests` (+3 do transporte antecipado), a crate Rust
carrega 165 funções `#[test]` (+2 da derivação do script do fundo), a
suíte da raiz tem 113 testes, e `prototype/regtest` carrega 6 testes
offline. O docs-sync tem 133 checagens. Contagem não é corrida: as
corridas direcionadas exatas, e as suítes completas ainda à frente nesta
cabeça, estão no adendo das correções finais de `GATES_C7_C8.pt-BR.md`.
Sem bump de versão e sem fechamento de portão aqui; 35/37 = 94,6% ao
lado de 40,8% da visão completa, C7/C8 ainda abertos.

Nota de contagem, 2026-12-18 (dispatches hospedados, desenho 0.11.1;
supera os totais acima, que ficam como registro do seu dia): a
descoberta a partir da raiz do repositório conta 1266 testes em
`prototype/tests` (+1 regressão da recusa de registro parcial do WP5,
o único defeito real menor que o primeiro dispatch de properties
pegou) e 538 testes em `prototype/oracle/tests`; as contagens de Rust,
raiz, regtest-offline e docs-sync não mudam. Os dispatches em si --
fundo 24/24 hospedado, 14/18 grades completas verdes em segundos,
quatro vermelhas corrigidas, os dois workflows no push agora -- estão
em `docs/ci-and-verification.md`, seção 3. 37/37 do laboratório, ao
lado de 40,8% da visão completa, NÃO um produto; 0.11.x de propósito,
1.0.0 reservado para operadores independentes, WP6 observado e
liquidez real.

Nota de contagem, 2026-12-18 (rodada de rapidez, desenho 0.11.2;
supera os totais acima, que ficam como registro do seu dia): a
descoberta a partir da raiz do repositório conta 1269 testes em
`prototype/tests` (+3 regressões da rodada de rapidez: recusa de
aninhamento profundo, resultados de rolled_from, equivalência do
_short) e 539 testes em `prototype/oracle/tests` (+1 regressão de
fronteira de aninhamento profundo); as contagens de Rust, raiz,
regtest-offline e docs-sync não mudam. Números, condições e limites
honestos em `docs/speed-round-2026-12-18.pt-BR.md`. 37/37 do
laboratório, ao lado de 40,8% da visão completa, NÃO um produto;
0.11.x de propósito.

Nota de contagem, 2026-12-18 (fila de rapidez, desenho 0.11.3; supera
os totais acima, que ficam como registro do seu dia): a descoberta a
partir da raiz do repositório conta 1280 testes em `prototype/tests`
(+7 regressões de streaming/fail-fast do ledger, +4 de progresso do
cap-ladder) e 539 testes em `prototype/oracle/tests` (sem mudança);
as contagens de Rust, raiz, regtest-offline e docs-sync não mudam. A
cabeça anterior `ebe9502` passou nos três workflows hospedados (CI
50358861873, Properties 50358861869, Regtest 50358861774),
reivindicado só para aquela cabeça. Números e limites na emenda
datada de `docs/speed-round-2026-12-18.pt-BR.md`. 37/37 do
laboratório, ao lado de 40,8% da visão completa, NÃO um produto;
0.11.x de propósito; observação datada WP6 Signet 2026-12-22 sem
mudança.
