# Satoshi Forex DEX — Roteiro (proposto)

> Tradução fiel de `ROADMAP.md` na cabeça `29e147c` (2026-12-17).
> Em caso de divergência, o inglês governa (ver
> `docs/translation-policy.md`). Contagens datadas abaixo são
> registros do seu dia, não o estado atual; o estado atual vive em
> `V1_RULER.pt-BR.md` e `GATES_C7_C8.pt-BR.md`.

## Fase 0 — Especificação + simulação (agora)

- Manifesto, whitepaper (EN + PT), arquitetura, riscos, roteiro.
- `simulate.py`: cofre DLC multimoeda + swaps cruzados + comparação
  de custos. Sem fundos, sem testnet.
- `scripts/audit_currency_math.py`: conferência independente em
  Decimal de cada número derivado nos §§3.5–3.14 do WHITEPAPER.md
  (167 checagens, 0 falhas, executado em 2026-12-17) — fecha a
  classe de erro dividir/multiplicar que forçou a correção da taxa
  SATSEK (BTC/SEK 4.586,98 → 491.881,50).

## Fase 1 — Protótipo DLC em Signet

- Cofres SATUSD + SATEUR, DLC de oráculo único, rolagem manual,
  1 cofre por moeda, sem valor real.
- Provar a matemática de pagamento e a aritmética de taxas cruzadas
  na testnet do Bitcoin.
- Critério de sucesso: cada linha dos §§3.3 e 4.2 do WHITEPAPER.md
  se reproduz em Signet.
- Estado em dezembro de 2026 (PHASE1_PLAN.md): ambiente do WP1
  verde — ferramentas instaladas (Bitcoin Core 32.1.0, Rust
  1.100.1), nó rodando no bloco 0 (saída P2P bloqueada nesta VM; a
  API pública de Signet é a visão da cadeia), carteiras `sfd-user` /
  `sfd-hp` criadas e sem fundos. Moedas de faucet são o bloqueio
  imediato (precisa de um navegador). Crate de cofre do WP2 pronta
  (`prototype/sfd-vault`, 45 testes Rust incluindo o construtor de
  PSBT de funding do WP5 e a transação de reembolso com timelock,
  2026-12-13): as tabelas de CET dos dois cofres reproduzem as
  linhas do §3.3 a até 1 satoshi do `simulate.py`, reforço
  (top-up) de rolagem manual de 102.857 sats no cofre SATEUR;
  rust-dlc 0.8 avaliado (compartilhado com o SATD) — não aprovado —
  e o protótipo de assinatura adaptadora Schnorr está pronto em
  2026-12-10 (7 testes: as duas partes assinam com adaptador a CET
  de +10% de cada cofre, adaptam com o segredo do oráculo numa
  assinatura BIP-340 válida; a assinatura SATUSD não verifica na
  mensagem SATEUR). O construtor de CET feito à mão está pronto em
  2026-12-11 (12 testes): saída de funding e CETs construídas sobre
  `rust-bitcoin`, o sighash real do BIP-341 verificado de duas
  formas e fixado no vetor de teste do BIP 341, assinado com
  adaptador sob a chave agregada com tweak Taproot; tamanho da CET
  medido em 137 vB sem assinatura / 154 vB assinada. Serviço de
  oráculo do WP3 pronto em 2026-12-11 (`prototype/oracle`, 23
  testes): TWAP de 1 hora BTC/USD, mediana EUR/USD da referência
  diária do ECB + feeds vivos do local C/local D, BTC/EUR derivado
  com parada por divergência cruzada de 0,5%; primeira rodada viva
  assinada e verificada (divergência de 0,11 bp). Primeira fatia do
  driver de ciclo de vida do WP4 pronta em 2026-12-11
  (`prototype/cli.py` + `lifecycle.py`, 10 testes):
  mint/status/settle/roll sobre um livro append-only encadeado por
  hash, só dry-run — nenhuma transação construída ou transmitida;
  funding/liquidação do WP5 ainda dependentes de moedas de faucet.
  Escala do protótipo US$ 100 / €100, necessidade de funding de
  0,00241111 BTC por carteira, tudo verificado em `simulate.py`
  (149 asserts, saída 0). [Estado histórico naquela data; superado
  abaixo.] Atualização de estado em 2026-12-17: as duas carteiras
  foram fundadas (241.111 sats confirmados cada, bloco 335210) e o
  WP5 fechou em Signet em 2026-12-15 — SATUSD e SATEUR fundados,
  liquidados sobre uma rodada de oráculo, as duas CETs confirmadas
  no bloco 335268; a perna cruzada do WP6 está pronta (divergência
  de 0,66 bp) e as rolagens do WP6 esperam o vencimento em
  2026-12-22 (DECISIONS.md §4). Contagens então atuais medidas em
  2026-12-17: audit_currency_math 167 checagens / 0 falhas
  (executado); descoberta Python 945 testes (`prototype/tests`) +
  438 (`prototype/oracle/tests`); a última corrida completa, em
  2026-12-17 depois da integração do branch do loop, foi 935 OK (24
  pulados) e 431 OK, com testes posteriores aprovados nas suas
  suítes afetadas, nenhuma reexecução completa alegada aqui; Rust
  113 funções `#[test]`, contadas no código-fonte. Contagens datadas
  em outras partes deste arquivo são registros do seu dia.

## Fase 2 — Oráculo de limiar + testnet de rollup

- Oráculo FROST 5-de-7 com cruzamentos BTC/USD e EUR/USD, rolagem
  automática, mint/redeem numa testnet de rollup ZK.
- Primeira pool AMM: SATEUR/SATUSD. Testnet pública, bug bounty.
- Adicionar SATBRL em seguida — a moeda onde o custo bancário é
  mais alto e a vantagem é mais fácil de medir. Desenho completo em
  dezembro de 2026 (WHITEPAPER.md §3.5, verificado em
  `simulate.py`): fixação de liquidação PTAX conforme a Resolução
  BCB 45/2020, matemática do cofre a BTC/BRL 511.200, prova de
  custo a USD/BRL 5,68 (banco R$ 53.676 contra AMM R$ 56.771,60).
  Protótipo da perna de oráculo pronto em 2026-12-17
  (`prototype/oracle/brl_leg.py`, 18 testes offline, medido em
  `simulate.py`): preço de liquidação/rolagem derivado da PTAX
  (BTC/USD atestado x PTAX USD/BRL, centavos inteiros exatos —
  R$ 511.200 às taxas do desenho) mantido separado da mediana viva
  de spot BTC/BRL à qual mint/redeem executa, mínimo de 3 locais de
  spot com o descarte de mediana de 1%, perna de referência PTAX
  exigida com limite de frescor, e a parada por divergência cruzada
  de 0,5% entre a fixação derivada e o spot vivo. A revisão de
  diversidade do oráculo está registrada no cabeçalho do módulo
  (pesquisa de dealers da PTAX contra locais de bolsa, por que a
  PTAX sozinha não pode executar mint/redeem, riscos residuais de
  atraso/fim de semana/fixação única). Ligação na rodada de
  atestação pronta em 2026-12-17: `oracle.build_round` aceita PTAX
  opcional (taxas micro de compra + venda + data; a perna se amarra
  ao ponto médio exato, DECISIONS.md §20) e entradas vivas de spot
  BTC/BRL, e carrega a perna como o campo `brl_leg` da rodada,
  assinada e verificada campo a campo
  (`sign_round`/`verify_round`); uma parada BRL (PTAX velha, menos
  de 3 locais de spot, divergência acima de 50 bp) para a rodada
  como uma parada EUR, e uma rodada sem entradas BRL é idêntica
  byte a byte à forma da Fase 1 (13 testes novos,
  `prototype/oracle/tests/test_brl_round_wiring.py`). Consumo pelo
  motor pronto em 2026-12-17: a rodada v2
  (`attestation_v2.build_round_v2`/`validate_round_v2`) carrega e
  julga a perna opcional do mesmo jeito, e o motor emulado
  (`prototype/engine.py`) abre cofres BRL e precifica cada transição
  a partir da perna da rodada registrada — mint/redeem à mediana
  viva de spot (o P0 de um mint é vivo), gap-settle, rolagem (CET de
  fechamento e reabertura do sucessor) e roll-check ao preço de
  liquidação derivado da PTAX — recusando uma rodada BRL sem perna
  ou com perna malformada antes do registro, para ela não ser
  queimada (9 testes novos, `prototype/tests/test_engine_brl.py`,
  literais calculados à mão às taxas do desenho). Alargamento de
  ciclo de vida/Rust pronto em 2026-12-17: BRL entra em
  `lifecycle.CURRENCIES` e no conjunto de moedas Rust
  (`Currency::Brl`, byte de tag 0x42 dos dois lados, literal
  interlinguagem de vault-id fixado nas duas suítes de teste), o
  livro de ciclo de vida em dry-run emite SATBRL à mediana viva de
  spot da perna e liquida/rola à fixação derivada da PTAX (sucessor
  reabrindo à fixação), recusando uma rodada BRL sem perna ou com
  perna malformada antes de journalizar, nunca caindo de volta ao
  preço USD/EUR; a conferência cruzada do WP6 continua só USD/EUR
  explicitamente e o portão de par do WP5 recusa uma perna BRL pelo
  nome (10 testes Python novos,
  `prototype/tests/test_lifecycle_brl.py`, mais testes Rust de
  termos/conjunto-de-oráculo/par). Adaptador de feed PTAX pronto em
  2026-12-17 (`prototype/oracle/ptax_feed.py`, 20 testes offline):
  lê a resposta OData `CotacaoDolarDia` do Olinda do BCB com
  Decimal (nenhum float decide jamais), converte os dois lados a
  microunidades exatas (precisão sub-micro recusa pelo nome, nunca
  arredonda), conta só o boletim "Fechamento" quando tags
  `tipoBoletim` estão presentes, recusa fixações duplicadas em
  desacordo e cargas vazias de fim de semana/feriado como um
  sem-fixação nomeado, e devolve exatamente as entradas
  `ptax_buy_usd_brl_micro` / `ptax_sell_usd_brl_micro` /
  `ptax_date` que `build_brl_leg`/`build_round` aceitam; a busca é
  por opener injetável, e o contrato do Olinda foi verificado vivo
  em 2026-12-17 (fixação de 2026-12-16: cotacaoCompra 5.76850 /
  cotacaoVenda 5.76910, na forma pesquisada). Feed vivo de spot
  BTC/BRL + ligação do attest prontos em 2026-12-17
  (`prototype/oracle/btc_brl_feed.py`, `attest --with-brl`, 26
  testes offline novos; quarto local adicionado no mesmo dia, 33
  testes no arquivo depois da troca pelo local F abaixo): quatro
  locais (tickers v4 do local E, ticker/price de dados de mercado do
  local A, ticker de mercado v5 do local F — `code` exatamente a
  string "0", exatamente uma linha `data`, `instId` BTC-BRL com
  `instType` SPOT, string decimal `last` — e ticker/24hr REST v3 do
  local G — endpoint público, envelope `data` com exatamente uma
  linha `btcbrl` e string aninhada `last_trade.price`; local I
  considerado e rejeitado, encerrando suas operações de bolsa no
  Brasil). O local H v3 era o terceiro local até a checagem viva de
  2026-12-17 responder HTTP 400 "Unknown OrderBook btc_brl" — o
  livro não existe mais lá, deixando só três locais vivos,
  exatamente o mínimo da perna, sem redundância — então o local F,
  verificado vivo no mesmo dia, o substituiu. Todos os quatro
  contratos de local e a PTAX foram verificados vivos em 2026-12-17
  (preços dos locais por volta de R$ 259,5 mil–260,6 mil, cada um na
  forma da fixture). Parsers estritos (símbolo/instrumento exato,
  preço em string decimal simples via Decimal, positivo e abaixo de
  um limite plausível, linhas duplicadas e envelopes de erro
  recusam), agregação `(prices, errors)` espelhando a busca de spot
  BTC/USD, e o adaptador PTAX ligado com uma volta limitada só sobre
  dias sem fixação de fim de semana/feriado (qualquer outro erro de
  PTAX se propaga; uma falha de busca de PTAX para a corrida de
  attest com evidência de parada e nenhuma assinatura, menos de 3
  locais de spot param dentro de `build_round`). Sem `--with-brl`, a
  CLI de attest fica inalterada. Limites honestos: quatro locais
  contra o mínimo de três da perna — uma falha de local ainda cumpre
  o mínimo, duas param a perna BRL — os contratos de local e PTAX
  foram verificados vivos uma vez, em 2026-12-17, o que não é
  garantia de que fiquem como verificados (a remoção do local H é a
  prova), e contar nomes de locais não verifica por si só
  independência de operador. Caminho de cofre SATBRL em Signet
  preparado offline em 2026-12-17 (`prototype/wp5.py` +
  `wp5_setup`): BRL entra nos tetos de mint escalado na escala do
  protótipo (mint de R$ 100 à taxa de desenho de R$ 511.200 = 19.561
  sats/lado), `plan` aceita uma perna BRL opcional precificada à
  mediana viva de spot e relata a falta exata por carteira contra as
  carteiras USD/EUR fundadas (11.061 sats às taxas do desenho — o
  teto BRL não estava no dimensionamento do faucet), cada subcomando
  de `wp5.py` e o parser de moeda do `wp5_setup` em Rust aceitam BRL
  como cofre separado (o portão de par do WP5 continua exigindo um
  SATUSD + um SATEUR e recusa uma perna BRL), e os registros de
  setup/complete rotulam as fontes de preço da seção 3.5 (P0 mediana
  viva de spot, P1 fixação derivada da PTAX, fornecidos pelo
  operador — este driver não verifica nenhum dos feeds). Ainda
  pendente, honestamente: de fato fundar e transmitir um cofre
  SATBRL em Signet (moedas de faucet mais os passos do operador;
  nenhum cofre SATBRL rodou em Signet), e o livro de ciclo de vida
  continua só dry-run. Lado da PTAX decidido em 2026-12-17
  (DECISIONS.md §20, conselho interno): a perna se amarra ao ponto
  médio exato da compra e da venda da PTAX
  — os dois exigidos e nomeados separadamente, um lado faltando ou um
  par invertido (compra acima da venda) para/recusa pelo nome, e uma
  perna legada carregando um único valor micro ambíguo recusa em vez
  de ser reinterpretada. Ao par do desenho (compra 5.679660 / venda
  5.680340, ponto médio 5,68) a fixação de R$ 511.200 se mantém;
  qualquer lado sozinho a moveria R$ 30,60 (0,60 bp) na direção de
  uma parte do cofre a cada liquidação/rolagem.
- Simulação de confronto de AMMs completa (dez. 2026, WHITEPAPER
  §4.5, `simulate.py`): nenhum desenho domina — CL é a mais barata
  dentro da faixa mas tem teto duro, stableswap de A alto drena a
  preços perto do peg; híbrida (CL primária + stableswap de reserva
  + backstop de mint/redeem) DECIDIDA pelo líder do projeto em
  2026-12-07. A primeira pool AMM será construída como a híbrida.

## Fase 3 — Auditoria + mainnet guardada

- 2 auditorias independentes + verificação formal das fórmulas de
  pagamento e de taxa cruzada.
- Preparação local antes desta fase (2026-12-16,
  `scripts/verify_payout_properties.py`): verificação exaustiva de
  propriedades da matemática de pagamento do cofre
  (`prototype/lifecycle.py`) contra a especificação da seção 3.2 do
  whitepaper calculada independentemente em aritmética racional
  exata — 243.105 checagens, 0 falhas, sobre preços de entrada de 1
  centavo a 10^15 centavos/BTC, mints de 1 centavo para cima, cada
  passo de CET, e preços de liquidação através e além da faixa
  [0,5x, 2,0x]. Piores casos medidos: erro de peg de 0,5 sat quando
  sem clamp, falta da reivindicação exata no piso 0,5x de 1,98 sats
  (o limite do piso de colateral é <2 sats), erro de seleção da CET
  mais próxima de 23,53 bp (meio passo são 25 bp). Limite honesto:
  verificação de propriedades sobre uma grade não é prova formal nem
  auditoria independente; as duas auditorias e qualquer passo de
  mainnet continuam futuros e dependentes do autor.
- Preparação local antes desta fase, segunda parte (2026-12-16,
  `scripts/verify_amm_properties.py`): verificação exaustiva de
  propriedades da matemática de swap da AMM híbrida
  (`prototype/amm.py`, pernas CL + stableswap, taxa de 5 bp) como
  invariantes de nível de especificação das seções 4.2/4.5 do
  whitepaper e das seções 8–10 do DECISIONS.md, em aritmética
  racional exata, sem nenhuma fórmula de AMM reimplementada como seu
  próprio oráculo — 202.619 checagens, 0 falhas, sobre 20
  configurações de pool (equilibrada tipo gênese à taxa 1,08,
  reservas desequilibradas e de um lado só, pools minúsculas a
  grandes, taxas 0,85–160,00, A 5–1000, faixa CL 10–200 bp) e
  quantias de 1 centavo a 4x as reservas, nas duas direções; recusas
  contadas separadamente. Piores casos medidos: a partir de uma pool
  equilibrada, o valor bruto de saída à taxa do oráculo nunca excede
  o valor de entrada (pior ganho medido −0,04 centavos), idas e
  voltas a partir de estados equilibrados e alcançáveis pós-baleia/
  pós-recentralização nunca lucram (melhor resultado medido −1
  centavo), dividir um swap ganha no máximo 2 centavos de
  arredondamento para baixo (limite atingido), e o valor da pool ao
  oráculo nunca cai abaixo da gênese ao longo de sequências de
  swaps. Achados medidos, não afastados por afirmação: uma pool de
  gênese artificialmente desequilibrada (perna CL centrada ao lado
  de uma perna stableswap muito desequilibrada, um estado que swaps
  sozinhos não alcançam a partir de gênese equilibrada) cota a
  direção de reequilíbrio até 66,88 bp melhor que a taxa do oráculo
  e uma ida e volta ali lucra 262.344 centavos — arbitragem entre
  pernas, a exposição conhecida a atraso de centro/LVR; e o preço
  médio pode melhorar com o tamanho em até 4,59 bp quando um trade
  crescente esgota a perna CL na sua borda e roteia para uma perna
  stableswap ainda cotando perto do peg. Limite honesto: verificação
  de propriedades em grade não é prova formal nem auditoria
  independente; as duas auditorias e qualquer passo de mainnet
  continuam futuros e dependentes do autor.
- Preparação local antes desta fase, terceira parte (2026-12-17,
  `scripts/verify_insurance_properties.py`): verificação exaustiva
  de propriedades da matemática do seguro
  (`prototype/insurance.py`: taxa de protocolo de rolagem, taxa de
  estabilidade, obrigação de liquidação de gap, alocação de haircut
  por detentor, crédito em espécie) como invariantes de nível de
  especificação das seções 7/8 do whitepaper e das seções 5, 12, 18,
  19 do DECISIONS.md, em aritmética racional exata, sem nenhuma
  fórmula de seguro reimplementada como seu próprio oráculo —
  240.372 checagens, 0 falhas, sobre colateral de 0 a todo o supply
  de BTC, taxas de estabilidade através e além da banda de 1–8%,
  faces queimadas e preços atestados por muitas ordens de magnitude,
  e instantâneos de detentores de 1 a 100.000 detentores; recusas
  contadas separadamente. Piores casos medidos: cada arredondamento
  para baixo/cima abaixo de 1 sat (alocação de haircut a até 0,99999
  sat da parte pro-rata exata), franquia nunca acima de 50 bp do
  devido, haircut de soma exata com resíduo abaixo do número de
  detentores (até 50/51 dos detentores arredondados para cima),
  dividir um detentor ganha no máximo 1 sat, créditos em espécie
  conservam exatamente, ficam segregados por moeda, não movem sats e
  contam zero. Achados medidos, não afastados por afirmação: uma
  linhagem cobrada semanalmente é cobrada 53 vezes dentro da
  primeira janela de 365 dias (53 bp de um colateral constante no
  ano um, assentando nas 365/7 = 52,14 cobranças/ano de longo prazo;
  a seção 5 do DECISIONS.md declara um teto de 52 bp/ano); o acúmulo
  horário de estabilidade arredonda para zero em cofres pequenos
  (100.000 sats de colateral a 3% coletam 0 ao longo de um ano de
  acúmulo horário contra 3.000 sats acumulados anualmente; mesmo a 1
  BTC o acúmulo horário perde 4.080 sats/ano para o arredondamento);
  e a exatamente p1 = 0,4975 x P0, onde a aritmética exata cancela,
  os três arredondamentos para baixo deixam uma falta de gap de 2
  sats num mint de 100.000.000 de centavos. Limites honestos:
  verificação de propriedades em grade não é prova formal nem
  auditoria independente; as duas auditorias e qualquer passo de
  mainnet continuam futuros e dependentes do autor; um
  `draw_in_kind` bem-sucedido precisa de uma obrigação de gap
  journalizada e não é exercitado aqui (conservação de crédito e
  atomicidade de recusa são).
- Preparação local antes desta fase, quarta parte (2026-12-17,
  `scripts/verify_forwards_properties.py`): verificação exaustiva de
  propriedades da matemática de forwards
  (`prototype/forwards.py`: colateral exigido, liquidação em caixa
  limitada, gatilho de rolagem de +-30%, validação de termos de
  abertura) como invariantes de nível de especificação da seção 4.4
  do whitepaper e do desenho documentado do módulo, em aritmética
  racional exata, sem nenhuma fórmula de forwards reimplementada
  como seu próprio oráculo — 277.027 checagens, 0 falhas, sobre
  nocionais de 1 centavo a 10^12 centavos, strikes através da faixa
  de sanidade de atestação [0,5, 2,0] incluindo valores micro
  ímpares, preços BTC de início de 3 centavos a 10^12 centavos, e
  pernas spot/BTC de liquidação dentro, sobre e muito além da faixa
  DLC [0,5x, 2,0x]; recusas contadas separadamente. Piores casos
  medidos: cada arredondamento para cima/baixo abaixo de 1 sat,
  pagamentos nunca negativos a exatamente o colateral exigido (a
  alegação de sem-margin-call; o limite zero é atingido no canto
  spot-dobra/BTC-cai-pela-metade), conservação exata, a quantia
  garantida da seção 4.4 exata dentro da faixa, dividir um nocional
  custa no máximo 1 sat por lado de colateral extra de
  arredondamento para cima. Achados medidos, não afastados por
  afirmação: a garantia com teto é assimétrica — conforme o spot cai
  a zero, o hedger fica só com ~metade da quantia travada, enquanto
  a 10x o strike o seu total é 9x o travado (o teto limita a perda
  do HP, não o ganho inesperado do hedger); o piso de pnl favorece
  sistematicamente o HP em até <1 sat por liquidação, o que num
  forward de poeira de 1 centavo é metade de todo o colateral
  trocando de mãos num movimento de 1 micro (o colateral de poeira
  também é até 40.000x a quantia travada em sats nos mínimos de 1
  sat); rolar através de um movimento combinado (spot 2,00, BTC pela
  metade) exige um reforço do hedger de 853.333.334 sats, 3,56x o
  seu depósito original no exemplo de EUR 100.000; e a matemática
  pura supõe entradas validadas (preço de início zero levanta
  ZeroDivisionError, nocional negativo devolve colateral negativo,
  preço BTC de liquidação zero é travado no limite em silêncio).
  Limites honestos: verificação de propriedades em grade não é prova
  formal nem auditoria independente; as duas auditorias e qualquer
  passo de mainnet continuam futuros e dependentes do autor; forwards
  lançam na Fase 4, depois que o spot estiver provado.
- Preparação local antes desta fase, quinta parte (2026-12-17,
  `scripts/verify_cap_ladder_properties.py`): verificação exaustiva
  de propriedades da escada de teto de supply por moeda
  (`prototype/cap_ladder.py`, o teto da Fase 3 e a escala por
  evidência da Fase 4 abaixo) como relações de nível de
  especificação entre estado observado antes/depois, a partir deste
  roteiro e do desenho documentado do módulo, sem nenhuma função de
  transição reimplementada como seu próprio oráculo — 1.614.044
  checagens, 0 falhas, sobre tempos de avanço ao redor dos dois
  limites de período limpo e do nível do topo para cada moeda, uma
  grade magnitude x duração de depeg ao redor dos limiares >100 bp /
  >3600 s a partir de estados novos, promovidos e pausados por saque,
  saque/pós-morte em cada nível, supplies/mints de `check_mint` ao
  redor e muito além de cada teto, todas as 8^5 sequências de eventos
  de comprimento 5 (avanço/saque/pós-morte/limpo/limite/depeg
  desqualificante) mais entrelaçamentos de duas moedas com replay de
  cada journal alcançado, a matriz de recusa malformada/não
  monotônica, e falsificações de um campo do journal com a cadeia de
  hash recalculada; 60.267 recusas contadas separadamente. Medido: o
  tempo mínimo de gênese ao nível do topo é exatamente dois períodos
  limpos (31.536.000 s = 365 dias); o teto nunca diminui e a promoção
  é exatamente um nível, só depois de um período limpo inteiro;
  exatamente 100 bp ou exatamente 3600 s nunca desqualifica. Achados
  medidos, não afastados por afirmação: um avanço atrasado descarta o
  tempo limpo além de um período em vez de guardá-lo, atrasando o
  nível do topo segundo a segundo (um período inteiro de atraso, topo
  na gênese + 3 períodos); 182 depegs diários quase-lá a exatamente
  100 bp durando um dia cada nunca reiniciam o relógio (o limiar é um
  penhasco, nada acumula abaixo dele), enquanto um depeg
  desqualificante 1 s antes da promoção a atrasa por um período
  inteiro menos 1 s; um saque pausa a escala mas não a emissão (mints
  até o teto ainda checam verdadeiro durante a pausa, no nível do
  topo também), um segundo saque durante a pausa não precisa de
  segundo pós-morte, e a duração de um depeg desqualificante não é
  somada ao relógio reiniciado; falsificações reencadeadas de campos
  derivados (nível/relógio/pausa/teto/desqualificante, 90 casos)
  todas falham no replay, mas 8 de 64 falsificações reencadeadas de
  um campo de entrada e alternativas estruturais consistentes com as
  regras (depeg do meio removido, depeg limpo duplicado, reordenação
  entre moedas) carregam como histórias alternativas, e um journal de
  prefixo truncado carrega como o estado anterior — a cadeia de hash
  ancora consistência, não história nem comprimento, contra uma cópia
  externa. Um defeito real encontrado e corrigido com teste de
  regressão: `from_dict` aceitava `version=1.0` e o construtor
  aceitava `genesis_at=True`/`1.0` ao lado de um journal
  (igualdade do Python), contra a forma exata do escritor; os dois
  agora exigem um int verdadeiro. Limites honestos: verificação de
  propriedades em grade/sequência não é prova formal nem auditoria
  independente; as duas auditorias, o teto imutável de mainnet e
  qualquer passo de mainnet continuam futuros e dependentes do
  autor; fatos de saque/depeg/pós-morte e supply equivalente em USD
  são afirmações de quem chama.
- Preparação local antes desta fase, sexta parte (2026-12-17,
  `scripts/verify_cadence_properties.py`): verificação exaustiva de
  propriedades dos três juízes puros de cadência
  (`prototype/recentre_policy.py`,
  `prototype/insurance_claim_policy.py`,
  `prototype/attributed_claim_policy.py`) como relações de nível de
  especificação das seções 11, 15, 16 e 17 do DECISIONS.md —
  monotonicidade do estar-devido em desvio, idade, taxas e quantias
  reivindicáveis, viradas exatas de um passo em cada limite,
  precedência de razões, zero nunca devido, invariância de
  direção/escala — sem nenhuma fórmula de juiz reimplementada como
  seu próprio oráculo: 523.381 checagens, 0 falhas, sobre cada
  meia-largura CL legal, uma grade desvio x idade-do-centro x
  disjuntor a meias-larguras nomeadas, a grade da guarda de taxas, e
  grades quantia x taxa x idade para as duas formas de reivindicação;
  187 recusas de entrada malformada contadas separadamente. Achados
  medidos, não afastados por afirmação: nas meias-larguras mais
  estreitas o override duro fica abaixo do gatilho macio arredondado
  para baixo (19 larguras, pior gap 14,25 bp, override duro a 0,75
  bp), então um desvio pequeno é um override duro em operação normal
  mas uma espera de disjuntor dentro de um disjuntor, cuja renovação
  se amarra ao gatilho macio; a meias-larguras largas gatilho e duro
  coincidem (9.901 larguras) e a razão macia nunca dispara; a guarda
  de taxas pode adiar um gatilho macio por no máximo 84.600 s,
  limitada pelo prazo de idade máxima; a névoa de idade de cerca de
  600 s da seção 15 move o passo de cada limite de idade sem
  amaciá-lo; um valor reivindicável sub-centavo (1/1.000.000 de um
  centavo de cotação medido) relata um reivindicável arredondado de 0
  mas não é "zero" e é devido por idade afirmada; e o juiz de sats
  aceita qualquer idade máxima positiva de quem chama (1 s medido),
  então a cadência é exatamente tão forte quanto o parâmetro de quem
  chama. Nenhum defeito encontrado. Limites honestos: verificação de
  propriedades em grade não é prova formal nem auditoria
  independente; as duas auditorias e qualquer passo de mainnet
  continuam futuros e dependentes do autor; as entradas dos juízes
  são afirmações de quem chama, os juízes de reivindicação são
  consultivos e não portam nada, e amarração de destino, pagamento do
  keeper e a aplicação parcial da camada amarrada estão fora destes
  módulos.
- Preparação local antes desta fase, sétima parte (2026-12-17,
  `scripts/verify_router_properties.py`): verificação exaustiva de
  propriedades do roteador de swaps (`prototype/router.py`, a camada
  AMM-amarrada mais backstop de mint/redeem das seções 4.1/4.2/4.5 do
  whitepaper e a pausa de disjuntor da seção 10) como relações de
  nível de especificação — escolha de rota (melhor líquido vence,
  empate para a AMM, mínimo de quem chama inclusivo, nenhum candidato
  significa nenhuma rota), identidades contábeis do backstop com
  limites racionais exatos sobre as taxas de 0,10%, o piso de
  colateral e a faixa de CET, monotonicidade em preço de redeem,
  preço de mint, tamanho do mint de saída, mínimo de quem chama e
  pagável de estabilidade em modo hook, viradas exatas de um passo
  nos limites de financiabilidade, mínimo, faixa de CET e colateral
  zero, cada classe de recusa de pré-checagem, pureza da cotação
  contra um instantâneo completo de estado, e execução aplicando
  exatamente a rota cotada atomicamente — sem nenhuma fórmula do
  roteador reimplementada como seu próprio oráculo: 212.804
  checagens, 0 falhas, sobre a grade exaustiva de escolha de rota,
  uma grade de preço redeem x mint mais varreduras finas
  unidimensionais nas duas direções, uma varredura de tamanho de mint
  de saída, a varredura de pagável de estabilidade e a matriz de
  entradas malformadas; 5.127 recusas contadas separadamente. Achados
  medidos, não afastados por afirmação: o líquido do backstop é o
  tamanho fixo de mint do cofre de saída a cada cruzamento
  apresentado (preços movem só a sobra e a financiabilidade), e a
  sobra não conta na escolha de rota (87.363 sats, 0,74% do produto
  do redeem, ao cruzamento base); elevar o mínimo de quem chama nunca
  pode promover a rota pior (a escolha vira de AMM para nenhuma, ou
  de backstop para nenhuma, nunca entre rotas); cotar não julga
  assinatura, nível nem frescor — cinco campos de rodada mutados
  precificam identicamente, e o juiz de registro na execução é quem
  os recusa; a financiabilidade do hook vira exatamente a um pagável
  igual à sobra simples, um sat a mais recusando; e o leitor de preço
  trata cada moeda não-USD como EUR, inalcançável através da pool
  EUR/USD. Nenhum defeito encontrado. Limites honestos: verificação de
  propriedades em grade não é prova formal nem auditoria
  independente; as duas auditorias e qualquer passo de mainnet
  continuam futuros e dependentes do autor; a regra de registro, a
  matemática de swap da AMM e a divisão de CET pertencem aos seus
  próprios módulos e são checadas aqui só através das relações que a
  especificação do roteador declara sobre as saídas deles; saldos são
  números de livro num só processo, sem rollup, token, fundos reais
  ou saldos de carteira de usuário.
- Preparação local antes desta fase, oitava parte (2026-12-17,
  `scripts/verify_engine_properties.py`): verificação exaustiva de
  propriedades do motor de mint/redeem (`prototype/engine.py`, a
  camada ligada a registro de
  open/mint/redeem/gap_settle/roll_check/roll das seções 3.2/4 do
  whitepaper e das seções 5/10/19 do DECISIONS.md) como relações de
  nível de especificação — identidades contábeis (CET usuário + HP =
  total do cofre, gap com colateral inteiro ao usuário, HP 0 e
  nenhuma taxa, rolagem total velho + reforços = total novo +
  excessos com supply inalterado e taxas que-seriam registradas, não
  cobradas, supply = soma dos tamanhos de mint dos cofres abertos),
  limites racionais exatos de arredondamento para baixo sobre
  colateral e as taxas de 0,10%, relações da grade de CET (passo
  0..300, erro de peg a até meio satoshi salvo clamp, CET mais
  próxima a até meio passo de grade), monotonicidade em preço e
  tamanho de mint, viradas exatas de um centavo no piso e no teto de
  CET (P0 ímpar incluído: gap e redeem particionam os preços), os
  gatilhos de rolagem de +-30%, vencimento e o limite de mint de
  colateral zero, atomicidade de recusa (recusas de pré-checagem não
  registram nem journalizam nada e não queimam rodada; recusas de
  registro são registradas e não movem saldo), os portões de registro
  de disjuntor/replay/uso-único, seleção de preço BRL vivo-contra-
  liquidação, e replay de journal com falsificações reencadeadas de
  um campo — sem nenhuma fórmula do motor reimplementada como seu
  próprio oráculo: 49.562 checagens, 0 falhas, sobre grades preço x
  tamanho x moeda de mint, uma varredura de preço de redeem através
  de [0,5x, 2,0x] de P0, grades de gap/rolagem/roll-check, a matriz
  completa ação x estado-do-cofre, matrizes de rodada malformada e de
  perna BRL, grades densas de preço de pré-checagem, e 62
  falsificações reencadeadas de journal; 47.080 recusas contadas
  separadamente. Achados medidos, não afastados por afirmação: a
  recuperação de gap é sempre estritamente abaixo da face do peg ao
  preço atestado (99,9999% da face um centavo abaixo do piso, 2% da
  face a 1% de P0); as taxas que-seriam de redeem+mint da rolagem são
  cerca de 10x a taxa de protocolo de rolagem de 1 bp, e o maior
  reforço de rolagem é metade do total novo (no piso de CET, onde a
  parte do HP é 0); estar-devida-a-rolagem é julgado sobre o signed_at
  da rodada, não o tempo de apresentação; pré-checagens confiam no
  preço apresentado só para recusar cedo, nunca para aplicar, e um
  preço negativo/zero recusa pré-registro em redeem/rolagem mas é uma
  recusa de registro registrada em mint/gap/roll-check; falsificações
  reencadeadas de campos derivados do journal todas falham no replay,
  mas substituir outra chave de parte válida na entrada de abertura
  (2 casos) carrega como história alternativa — o pin de registro
  ancora o conjunto de oráculo, não as chaves das partes — e um
  prefixo consistentemente truncado de journal+registro carrega como
  o estado anterior. Um defeito real encontrado e corrigido com testes
  de regressão: mint não tinha guarda de estado, então um sucessor de
  rolagem (aberto por continuação, seu próprio uso-único de mint não
  consumido) podia emitir uma segunda vez, dobrando o supply e
  produzindo um journal que o próprio `from_dict` recusava recarregar;
  emitir um cofre não-não-emitido agora recusa antes do registro. Dois
  defeitos menores corrigidos com ele: o caminho idempotente de
  reabertura vazava `booking.BookingError` em vez de `EngineError` (e
  uma chave de parte não-bytes vazava `TypeError`), e `from_dict`
  aceitava `version=1.0`. Limites honestos: verificação de
  propriedades em grade não é prova formal nem auditoria independente;
  as duas auditorias e qualquer passo de mainnet continuam futuros e
  dependentes do autor; saldos são números de livro num só processo,
  sem CET completada, nenhuma transação construída, sem rollup, token
  ou fundos reais; a regra de registro é política para keepers
  honestos, não uma trava L1; taxas acumulam sem divisão de
  destinatário e reforços são números de livro que ninguém está
  provado ter pago.
- Preparação local antes desta fase, nona parte (2026-12-17,
  `scripts/verify_bound_amm_properties.py`): verificação exaustiva de
  propriedades da AMM amarrada (`prototype/bound_amm.py`, a camada que
  amarra o centro de oráculo da pool híbrida a rodadas de atestação
  `amm_rate` registradas, seções 4.5/5 do whitepaper e seções
  8/10/11/14/15/16/17 do DECISIONS.md) como relações de nível de
  especificação — a taxa de centro como o racional exato dos preços de
  liquidação da rodada (recíproco para o par inverso), conservação por
  moeda através de swaps, depósitos, saques, reivindicações e
  conversões de recentralização, decomposição de taxas nas fatias em
  aberto da divisão decidida mais balde/reivindicável do keeper mais
  poeira de recentralização, limites racionais exatos de
  arredondamento sobre a taxa de swap de 5 bp e a valoração de taxas
  acumuladas, monotonicidade de saída de cotação, partes de depósito e
  confiança de centro, viradas exatas de limite (a idade de centro de
  uma hora do disjuntor, o intervalo mínimo de 30 minutos, a idade
  máxima de centro de 24 horas, a idade de reivindicação de 30 dias),
  atomicidade e classificação de recusa (recusas de pré-checagem não
  registram nem journalizam nada e não queimam rodada; recusas de
  registro são registradas e não mudam nada), e replay de journal com
  falsificações reencadeadas de um campo — sem nenhuma fórmula da AMM
  amarrada reimplementada como seu próprio oráculo: 9.800 checagens, 0
  falhas, sobre grades par x escala x detentor x termo-de-keeper de
  gênese, uma grade de recentralização desvio x idade, varreduras de
  limite de cadência e disjuntor, varreduras de quantia de cotação nas
  duas direções, matrizes de entradas malformadas, uma sequência mista
  determinística de 120 passos com invariantes depois de cada passo, e
  148 falsificações reencadeadas de journal; 478 recusas contadas
  separadamente. Achados medidos, não afastados por afirmação: uma
  gênese CL de um lado só se aplica; um detentor LP só-espaços é uma
  identidade distinta válida (a validação de keeper_id é mais
  estrita); a maior recompensa de keeper na grade vale cerca de 83,7
  centavos de cotação contra o teto de 200, limitada pelo balde
  acumulado; a fatia LP não atribuída depois de reivindicações é 1
  centavo de cotação de arredondamento de acumulador; e dentro do
  intervalo mínimo a uma meia-largura de 60 bp a virada de override
  duro fica a EUR/USD 1,0851 contra o centro 1,0801. Quatro defeitos
  encontrados e corrigidos com testes de regressão: `quote()` e
  `lp_shares()` vazavam o `AmmError` da pool onde cada outra recusa da
  camada amarrada é `BoundAmmError`, `from_dict` aceitava
  `version=1.0`, e um float dentro do rótulo de pool guardado igualava
  o rótulo int do replay, então uma forma não-escritor carregava.
  Limites honestos: verificação de propriedades em grade não é prova
  formal nem auditoria independente; as duas auditorias e qualquer
  passo de mainnet continuam futuros e dependentes do autor; saldos
  são números de livro num só processo, sem rollup, token ou fundos
  reais; registro é política de keeper, não uma trava L1; identidade
  do keeper e contexto de disjuntor são afirmações de quem chama,
  registradas em vez de autenticadas.
- Preparação local antes desta fase, décima segunda parte
  (2026-12-17, `scripts/verify_policy_properties.py`): verificação
  exaustiva de propriedades dos três módulos juízes de política
  (`prototype/recentre_policy.py`,
  `prototype/insurance_claim_policy.py`,
  `prototype/attributed_claim_policy.py`, seções 11/15/16/17 do
  DECISIONS.md) nos ângulos que a grade de decisão da sexta parte não
  alcança — entrada malformada adversarial em cada posição de
  parâmetro (trocas de tipo de mesmo valor, bool por int,
  `__repr__`/`__eq__` hostis, strings de 100.000 caracteres, ints de
  5.000 dígitos) recusando inteiro com exatamente o tipo de erro do
  módulo e uma mensagem limitada, integridade de julgamento
  (construção falsificada ou com tipo trocado recusando, ida e volta
  frozen/hashable/asdict), intervalos racionais exatos de
  arredondamento para o reivindicável relatado e a identidade de
  desvio multiplicada em cruz, cada meia-largura CL legal, viradas
  exatas de limite de um passo, relações entre juízes,
  pureza/atomicidade de recusa e entradas enormes-mas-válidas — sem
  nenhuma fórmula de juiz reimplementada como seu próprio oráculo:
  14.365 checagens, 0 falhas; 568 recusas contadas separadamente.
  Achados medidos, não afastados por afirmação: o limiar da seção 16
  é exatamente o dobro do limiar de keeper da seção 17 na mesma forma;
  uma espera de disjuntor de pool estreita pode ficar 9,25 bp acima do
  override duro (o ramo do disjuntor precede a checagem dura); a idade
  do juiz de seguro é posicional onde a do juiz atribuído é só por
  palavra-chave; um reivindicável sub-centavo (1/1.000.000 de um
  centavo de cotação) relata 0 mas é devido por idade afirmada; e
  10**100000 sats é julgado exatamente com um repr limitado. Dois
  defeitos encontrados e corrigidos com testes de regressão: mensagens
  de erro renderizavam valores malformados com um repr nu, vazando a
  exceção de um `__repr__` hostil e ValueError em ints além do limite
  de string de 4.300 dígitos em vez do erro do módulo (mensagens agora
  são limitadas e à prova de falha, a mais longa medida com 116
  caracteres); e as dataclasses de julgamento aceitavam quaisquer
  valores de campo, então um julgamento falsificado viajava como se
  julgado (a construção agora valida a forma da especificação,
  incluindo uma razão que o seu próprio reivindicável/desvio
  contradiz, e o repr é limitado). Limites honestos: verificação de
  propriedades não é prova formal nem auditoria independente; as duas
  auditorias e qualquer passo de mainnet continuam futuros e
  dependentes do autor; as entradas dos juízes são afirmações de quem
  chama, os juízes de reivindicação são consultivos e não portam nada,
  e amarração de destino, pagamento do keeper e a aplicação parcial da
  camada amarrada estão fora destes módulos. Atualização datada,
  2026-12-18: a entrada acima fica como registro do seu dia, e a
  grade desde então alcançou o piso P3 da auditoria que ela ajudou
  a achar (o primeiro dispatch hospedado voltou vermelho no script
  velho; `docs/ci-and-verification.md`, seção 3). Grade atual:
  14.376 checagens, 571 recusas, 0 falhas; achado atual no lugar do
  velho de 9,25 bp -- com o piso de meia-largura efetiva de 25 bp a
  espera do disjuntor termina no gatilho de 15 bp e o override duro
  nunca cai abaixo de 18,75 bp, então nenhuma espera fica presa
  acima da checagem dura.
- Teto de supply equivalente a US$ 100.000 por moeda, em código
  imutável.
- BTC real, usuários reais, limitado. SATUSD e SATEUR primeiro.

## Fase 4 — Escala só sobre evidência

- Por moeda: 6 meses sem saque do fundo de seguro e sem depeg >1% por
  >1 hora → teto de US$ 1.000.000 para aquela moeda. Outros 6 meses
  limpos → teto de US$ 10.000.000.
- Qualquer saque de seguro pausa a escala daquela moeda até um
  pós-morte público.
- Forwards lançam nesta fase (7 / 30 / 90 dias), depois que o spot
  estiver provado.
- Motor de evidência da escada de teto implementado localmente antes
  desta fase (2026-12-16, `prototype/cap_ladder.py`, 24 testes): a
  escada por moeda acima (US$ 100.000 → 1.000.000 → 10.000.000) como
  módulo avulso, journalizado, verificado por replay. Escolhas de
  desenho rotuladas onde este roteiro é silencioso: "6 meses"
  operacionalizados como metade de um ano de 365 dias, o relógio limpo
  reinicia no pós-morte, um nível por promoção, e nenhuma rebaixação
  (nenhuma é especificada, então nenhuma é inventada).
- Escada de teto ligada opt-in no caminho de mint composto antes da
  Fase 3 (2026-12-16, `prototype/composed.py`, 15 testes): uma escada
  de início limpo entregue porta o mint e a perna de mint do backstop
  sobre números equivalentes em USD fornecidos por quem chama,
  journalizados e rejulgados no replay contra o journal da escada.
  Isto é só ligação de protótipo — não o teto imutável de mainnet da
  Fase 3, e nem auditorias nem mainnet estão prontas ou implícitas; as
  duas continuam futuras e dependentes do autor.

## Fase 5 — Cauda longa

- SATJPY, SATGBP, SATCHF, SATCAD, SATAUD, SATNZD, SATSEK, SATNOK,
  SATMXN, depois SATZAR, SATKRW, SATINR — em ordem de liquidez, cada
  uma com sua própria escada de teto e sua própria revisão de
  diversidade de oráculo.
- Desenho SATJPY completo em dezembro de 2026 (WHITEPAPER.md §3.6,
  verificado em `simulate.py`): liquidação à fixação das 16h de
  Londres, matemática do cofre a BTC/JPY 14.458.500, prova de custo a
  USD/JPY 160,65 (banco ¥ 1.592.500 = US$ 10.000 × TTB 159,40 − taxa
  de ¥ 1.500, recalculado em 2026-12-17 sobre o quadro cotado, contra
  AMM ¥ 1.605.696,75 — economia +¥ 13.196,75, mantida visível de
  propósito). Protótipo e revisão de diversidade de oráculo ainda
  pendentes.
- Desenho SATGBP completo em dezembro de 2026 (WHITEPAPER.md §3.7,
  verificado em `simulate.py`): liquidação à taxa spot diária do banco
  central britânico, matemática do cofre a BTC/GBP 36.538,46 ao nível
  vivo de BTC (US$ 47.500), prova de custo a GBP/USD 1,30 (banco
  £ 7.453,26 contra AMM £ 7.688,46 — economia +£ 235,20, meio da faixa
  do artigo). Primeira seção precificada ao nível vivo de BTC, não à
  base de desenho de US$ 90.000 usada nos §§3.3–3.6. Protótipo e
  revisão de diversidade de oráculo ainda pendentes.
- Desenho SATCHF completo em dezembro de 2026 (WHITEPAPER.md §3.8,
  verificado em `simulate.py`): liquidação às taxas das 11h do banco
  central suíço (calculadas a partir de uma fixação comercial de FX),
  matemática do cofre a BTC/CHF 40.660 ao nível vivo de BTC
  (US$ 47.500), prova de custo a USD/CHF 0,856 (banco CHF 8.409,48
  contra AMM CHF 8.555,72 — economia +CHF 146,24). O franco é a moeda
  que uma vez se moveu ~30% num dia (remoção do piso em 15 de janeiro
  de 2015), o teste de estresse honesto da banda de rolagem de ±30%.
  Protótipo e revisão de diversidade de oráculo ainda pendentes.
- Desenho SATAUD completo em dezembro de 2026 (WHITEPAPER.md §3.9,
  verificado em `simulate.py`): liquidação às taxas de câmbio diárias
  do banco central australiano (16h de Sydney, tabela F11.1),
  matemática do cofre a BTC/AUD 72.232,36 ao nível vivo de BTC
  (US$ 47.500), prova de custo a AUD/USD 0,6576 (banco AUD 14.826,64
  contra AMM AUD 15.199,21 — economia +AUD 372,57, cerca de
  US$ 245,00, a quinta maior do artigo). Primeira seção precificada ao
  fundo da sua própria faixa de 30 dias, caindo 5% num mês enquanto o
  banco central mantinha sua taxa de caixa numa máxima de 18 anos de
  4,85%. Protótipo e revisão de diversidade de oráculo ainda pendentes.
- Desenho SATCAD completo em dezembro de 2026 (WHITEPAPER.md §3.10,
  verificado em `simulate.py`): liquidação à taxa de câmbio diária do
  banco central canadense (média diária, média truncada de cotações de
  um provedor de dados 8:00–16:00 ET, publicada até 16:30 ET),
  matemática do cofre a BTC/CAD 67.716,00 ao nível vivo de BTC
  (US$ 47.500), prova de custo a USD/CAD 1,4256 (banco C$ 13.771,00
  contra AMM C$ 14.248,87 — economia +C$ 477,87, cerca de US$ 335,21,
  a terceira maior do artigo). Primeira seção liquidada sobre uma média
  diária em vez de uma fixação pontual, e o mês mais calmo do artigo:
  uma faixa de 30 dias de −1,06% a +0,90%. Protótipo e revisão de
  diversidade de oráculo ainda pendentes.
- Desenho SATNZD completo em dezembro de 2026 (WHITEPAPER.md §3.11,
  verificado em `simulate.py`): liquidação à tabela B1 do banco
  central neozelandês (fixação das 14h de um provedor comercial,
  publicada ~15h no horário da NZ), matemática do cofre a BTC/NZD
  87.946,68 ao nível vivo de BTC (US$ 47.500), prova de custo a NZD/USD
  0,5401 (banco NZ$ 18.200,33 contra AMM NZ$ 18.505,83 — economia
  +NZ$ 305,50, cerca de US$ 165,00, a sétima maior do artigo). Primeira
  seção precificada à sua própria mínima de 52 semanas, 0,74% acima da
  mínima do ano, e a última do conjunto G10 desenhada antes de SEK e
  NOK. Protótipo e revisão de diversidade de oráculo ainda pendentes.
- Desenho SATSEK completo em dezembro de 2026 (WHITEPAPER.md §3.12,
  verificado em `simulate.py`): liquidação à taxa do banco central
  sueco/ECB (concertação diária do ECB ~14:10 CET, publicada pelo banco
  central sueco às 16:15 — ele não produz fixação própria, republica a
  de Frankfurt), matemática do cofre a BTC/SEK 491.881,50 ao nível vivo
  de BTC (US$ 47.500), prova de custo a USD/SEK 10,3554 (banco
  kr 102.664,00 contra AMM kr 103.502,22 — economia +kr 838,22, cerca
  de US$ 80,95, a oitava maior do artigo). A coroa sueca é a primeira
  seção liquidada sobre uma taxa que o seu próprio banco central não
  produz, a única moeda do top-20 cujo giro caiu na pesquisa do BIS, e
  a segunda maior largura de faixa de 30 dias do artigo na época, atrás
  do real (−5,73% a +0,80%). Todas as dez moedas G10 estão agora
  desenhadas (§3.13 SATNOK completa o conjunto). Protótipo e revisão de
  diversidade de oráculo ainda pendentes.
- Desenho SATNOK completo em dezembro de 2026 (WHITEPAPER.md §3.13,
  verificado em `simulate.py`): liquidação à taxa do banco central
  norueguês (taxas médias diárias baseadas em taxas de mercado por
  volta de 14:15 CET, publicadas ~16:00 CET — o número USD ele próprio
  derivado da concertação do ECB, EUR/NOK / EUR/USD, a mesma derivação
  do SEK), matemática do cofre a BTC/NOK 468.407,00 ao nível vivo de
  BTC (US$ 47.500), prova de custo a USD/NOK 9,8612 (banco kr 98.340,00
  contra AMM kr 98.562,69 — economia +kr 222,69, cerca de US$ 22,58, a
  menor do artigo). A coroa norueguesa é a primeira seção onde o banco
  vence a melhor rota fintech (a margem de 0,28% do banco local citado
  no original é mais fina que a taxa de 0,39% de um serviço de
  transferência FX ao consumidor), e a última do conjunto G10: todas as
  dez moedas G10 estão agora desenhadas. Protótipo e revisão de
  diversidade de oráculo ainda pendentes.
- Desenho SATMXN completo em dezembro de 2026 (WHITEPAPER.md §3.14,
  verificado em `simulate.py`): liquidação ao FIX do banco central
  mexicano (média de cotações de atacado para liquidação em 48 horas,
  anunciado a partir das 12:00 no horário da Cidade do México — o FIX
  determinado em 9 de dezembro é 19,7590 mas liquida obrigações em 11
  de dezembro, a fixação mais lenta do artigo), matemática do cofre a
  BTC/MXN 974.951,15 ao fechamento de BTC de 9 de dezembro
  (US$ 49.342,13), prova de custo a USD/MXN 19,7590 (banco
  Mex$ 189.100,00 contra AMM Mex$ 197.491,21 — economia
  +Mex$ 8.391,21, cerca de US$ 424,68, a segunda maior do artigo). O
  peso é a primeira seção precificada ao fechamento do dia em vez de um
  nível vivo redondo, a primeira cuja fixação é uma taxa de liquidação
  legalmente vinculante com atraso de dois dias, e a segunda maior
  largura de faixa de 30 dias do artigo, atrás do real (−6,78% a
  +0,47%). Protótipo e revisão de diversidade de oráculo ainda
  pendentes.
- Nenhuma escala adicional sem uma segunda auditoria depois de qualquer
  mudança material no conjunto de oráculo, no rollup ou na biblioteca
  DLC.

## Portões (paradas duras)

- Nenhum BTC real antes de 2 auditorias + verificação formal.
- Nenhuma moeda lança sem sua própria revisão de diversidade de oráculo.
- Nenhum forward antes de o spot ter 6 meses limpos.
- Qualquer saque do fundo de seguro para a escala daquela moeda.
