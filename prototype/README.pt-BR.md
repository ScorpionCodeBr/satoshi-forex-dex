# Protótipo do SFD — o que há neste diretório, e como conferir

[English](README.md) · [Manual](../MANUAL.pt-BR.md) ·
[Runbook do operador](runbook.pt-BR.md) · [Régua da v1.0](../V1_RULER.pt-BR.md) ·
[Portões C7/C8](../GATES_C7_C8.pt-BR.md)

Este diretório guarda o protótipo funcional do SFD, a Satoshi Forex
DEX: cofres DLC bilaterais e não-fungíveis em Taproot para USD, EUR e
BRL, os oráculos que atestam seus preços e um motor e um mercado
emulados ao redor deles. É um laboratório, **NÃO um produto** —
adoção zero, sem liquidez viva, sem token, estabilidade/peg reais não
provados, e mainnet ou dinheiro real só com decisão expressa nova do
autor. Só offline, regtest e moedas de teste da Signet. **Nunca envie
fundos a nenhum endereço que diga ser SATX.**

Esta edição substitui uma cuja substância era de 2026-12-10 (um
bloqueio de faucet que já não bloqueia, contagens velhas, layout
velho). O histórico datado que ela carregava não se perdeu: vive em
[`../DECISIONS.md`](../DECISIONS.md), [`../PHASE1_PLAN.pt-BR.md`](../PHASE1_PLAN.pt-BR.md),
[`WP1_ENVIRONMENT.md`](WP1_ENVIRONMENT.md) e no histórico do git. Este
arquivo descreve a árvore como ela está, e diz com clareza quais
comandos foram rodados de novo para esta edição e quais não foram.

Estado, nas duas réguas sempre reportadas lado a lado (2026-12-18,
governa [`../V1_RULER.pt-BR.md`](../V1_RULER.pt-BR.md)):
**37/37 fatias da v1.0 fechadas = 100%**
(condição da DECISIONS 53 cumprida: o primeiro push hospedado foi
inexequível e o C7 reabriu em 36/37; o push corrigido em `17d4fe4` foi
verde nos dois workflows), ao lado de **40,8% da visão completa das Fases 0–5**. Versão do
desenho 0.11.1 (2026-12-18: os dispatches hospedados mediram o fundo
24/24 e as grades completas de propriedade, quatro vermelhas
corrigidas incluindo um defeito real menor do WP5, os dois workflows
no push agora, protótipo com 1.266 testes por coleta;
`../docs/ci-and-verification.md`, seção 3. 0.11.x de propósito --
1.0.0 reservado para operadores independentes, WP6 observado e
liquidez real). Os limites nomeados que ficam estão em
[`../GATES_C7_C8.pt-BR.md`](../GATES_C7_C8.pt-BR.md), não largados aqui.

## Comece por aqui

Se você é novo, leia primeiro o [`../MANUAL.pt-BR.md`](../MANUAL.pt-BR.md):
ele explica o desenho em linguagem simples, com números trabalhados, e
suas trilhas dizem o que você precisa para cada nível de conferência.
Este arquivo é o mapa do código. O procedimento do operador —
preflight, a rodada na Signet, o livro-razão em dry-run, a suíte
completa de testes na ordem — é o [`runbook.pt-BR.md`](runbook.pt-BR.md),
apontado em vez de duplicado, para os dois nunca divergirem.

Regra de diretório de trabalho, aprendida de um defeito real: caminhos
`scripts/...` e toda descoberta de testes Python rodam **da raiz do
repositório**; `cli.py`, `wp5.py` e `preflight.py` rodam **de
`prototype/`**.

## Os três caminhos de liquidação, com precisão

Não misture os três; a evidência de cada um é diferente, e nenhum
número de um caminho é evidência para outro.

1. **Por cofre, oráculo único.** Um anúncio assinado por cofre, um
   nonce novo por cofre, **303 CETs** pré-assinadas antes do
   financiamento: a grade de 301 passos sobre [0,5x, 2,0x] de `P0` no
   2x (a classe 1,5x alcança [P0/3, 2,0x]), mais dois resultados de
   cauda (DECISIONS 37) — o passo **301** abaixo do piso paga o cofre
   inteiro ao usuário, o passo **302** acima do teto paga exatamente
   a divisão do teto — mais um refund com timelock para o silêncio do
   oráculo. Cofres em USD e EUR foram financiados e liquidados na
   **Signet** sob uma rodada de oráculo em 2026-12-15, as duas CETs
   confirmadas no bloco **335268**; essa rodada é anterior às caudas.
   As duas caudas estão **confirmadas em regtest** neste caminho
   (19/19 checagens, `regtest/rehearse_tail_cets.py`), com o próprio
   consenso recusando o segredo do piso/teto na cauda.
2. **Por cofre, níveis de limiar.** As mesmas 303 CETs por nível sob
   duas chaves de grupo FROST (normal 5-de-7, estresse 6-de-7).
   Partes reais de DKG completaram as CETs dos dois níveis em
   regtest, com o consenso rejeitando o segredo do outro nível — **um
   processo guardava os operadores, então independência não está
   provada**. As duas caudas de limiar foram gastas nos dois níveis em regtest,
   **49/49** (`regtest/rehearse_threshold_tail_cets.py`, partes reais de
   DKG, mocktime).
3. **Coorte.** Um anúncio por (moeda, vencimento diário), sem id de
   cofre: os níveis atestam em qual balde geométrico global de 50 pb
   caiu o preço de liquidação, e cada cofre pré-assina a **tabela
   inteira, 5.501 baldes por nível** (DECISIONS 38) — sua banda nos
   representantes dos baldes, abaixo do piso o total inteiro ao
   usuário, acima do teto a divisão do teto, o mesmo clamp das caudas
   por cofre. CETs de banda e de colchão da coorte foram gastas em
   regtest a partir de partes de limiar (26/26 checagens, DECISIONS
   36), e as caudas da tabela inteira desde então gastas em regtest
   **47/47** (`regtest/rehearse_cohort_tails.py`: inferior, superior, as
   duas fronteiras de piso, tabelas completas; só esses baldes, um
   processo, USD).

Uma cauda é uma divisão com teto, não um peg. Abaixo do piso, o cofre
inteiro ainda vale menos que o valor de face, o fundo de seguro no
modelo é finito, e **o fundo só tem portador na L1 dentro de uma época de
coorte segurada fechada** (DECISIONS 43, regtest 24/24; entre estranhos não
segurados um está provado impossível, como um teto global e uma taxa
compulsória). O refund é a saída para o silêncio do oráculo, não
uma liquidação.

Rolls, por caminho: no caminho de oráculo único, a CET atestada pode
ser liquidada sozinha se uma co-assinatura for recusada, e os rolls de
driver e de keeper estão fechados em regtest; nos caminhos de limiar e
de coorte, as CETs de nível carregam `lock_time = vencimento`
(estresse) ou +3.600 s (normal), então um roll antecipado de ±30% é
**só cooperativo**. A liquidação antecipada unilateral (DECISIONS 41)
está construída nas camadas de oráculo/transação e provada em regtest no
caminho de limiar (11/11), desde então fiada com sessões/codificação, keeper
e enchimento e o checkpoint de coorte gasto 15/15 (DECISIONS 44); o transporte
por operador está construído em emulação local (46: processos separados,
queima durável, revelação primeiro no quadro), a liquidação antecipada na
grade v2 gasta em regtest 12/12 (47); lotes de DKG e um proponente de reserva
sobre esses processos, não. Roll a
partir de uma cauda é recusado pelo nome em toda parte: o preço real é
desconhecido, só a fronteira, então a cauda liquida e um sucessor abre
em termos novos. O roll do WP6 na Signet que vence em **2026-12-22** é
uma observação datada, não um resultado.

## Layout

```text
prototype/
  sfd-vault/        crate Rust (edição 2021): a camada de transações do L1
    src/terms.rs    VaultTerms, moedas, classes 2x / 1,5x
    src/cet.rs      grade de CETs e pagamentos das caudas, satoshis inteiros
    src/tx.rs       transações DLC em Taproot: financiamento, 303 CETs,
                    refund, rolls, setup MuSig2 de duas partes, verificadores
                    sem segredo
    src/cohort.rs   tabela de baldes da coorte (0..=5500) e plano inteiro
    src/cohort_tx.rs pré-assinatura da coorte, codificação, portões de recepção
    src/keys.rs  src/adaptor.rs  src/oracle_set.rs
    src/bin/wp5_setup.rs   o binário de setup do WP5 que o driver Python chama
    examples/       regtest_cet.rs, cohort_tail_bench.rs
  oracle/           rodadas de oráculo e atestação (Python, só biblioteca padrão)
                    rodadas TWAP de oráculo único com regras de parada, anúncio/
                    atestação DLC, perna em BRL, partes de limiar/FROST, DKG,
                    atestação e transporte de coorte, rodadas registradas em
                    runs/; veja oracle/README.md
  cli.py lifecycle.py chainview.py
                    livro-razão dry-run de mint/liquidação/roll (encadeado por
                    hash, re-derivado na reprodução) e visão de cadeia somente
                    leitura, corroborada. Não transmite nada; --broadcast recusado
  wp5.py preflight.py
                    driver de aceitação na Signet (plano, setup, portões de
                    confirmação de financiamento e CET, roll, fixação de coorte)
                    e o portão de preflight somente leitura
  *.py              o motor e o mercado emulados, um processo, números de
                    livro-razão: engine, AMM e AMM limitada, roteador, seguro e
                    políticas de sinistro, forwards, auto-roll e keeper, mercado
                    de taxas, escada de teto, curva de funding, fiação econômica,
                    driver de coorte e suas políticas
  regtest/          ensaios de consenso local e seus documentos:
                    WP5/WP6, CETs de cauda, CET de coorte, CET de limiar,
                    SATBRL, keeper, roll de driver, mercado de taxas
  tests/  oracle/tests/   as suítes do protótipo e do oráculo
  runbook.md        procedimento do operador, EN/PT-BR; a seção 6 é a suíte
  WP1_ENVIRONMENT.md registro do ambiente de referência (versões, carteiras)
```

Emulação diz emulação: motor, AMM, roteador, seguro e forwards não
movem moedas e não provam liquidez, peg nem solvência. Os operadores
de limiar e de coorte são operadores lógicos num único processo
físico. Regtest são regras reais de consenso numa cadeia que só você
está rodando, com moedas grátis e um relógio que você pode mover.

## Comandos, e o que foi realmente rodado de novo para esta edição

Rodados de novo e confirmados em 2026-12-17 contra a árvore
`8036f00`, da raiz do repositório salvo indicação. Contagem é coleta,
não aprovação, e contagens se movem conforme fatias fecham — o
`check_docs_sync.py` é o mecanismo que mantém honestas as contagens
declaradas.

```bash
python3 simulate.py                    # saída 0; faixa de laboratório primeiro, veredito OK por último
python3 simulate.py --help             # saída 0; ajuda real, argumento desconhecido sai não-zero
python3 scripts/audit_currency_math.py # 167 checks passed, 0 failed
python3 scripts/check_docs_sync.py     # 114 checks passed, 0 failed
(cd prototype && python3 cli.py --help)       # mint, pin-oracle, status, cross-check,
                                              # chain-status, chain-utxos, chain-tx, settle, roll
(cd prototype && python3 wp5.py --help)       # plan, setup, portões de financiamento/CET/refund/roll,
                                              # pin-cohort, verify-cohort-setup, status, ...
(cd prototype && python3 preflight.py --help) # somente leitura; --offline pula a checagem de API pública
```

Contagens de testes coletadas por descoberta nessa árvore, não rodadas
por inteiro para esta edição: **1.128** do protótipo
(`prototype/tests`), **507** do oráculo (`prototype/oracle/tests`),
**98** da raiz (`tests`) e **142** funções Rust `#[test]` contadas no
código-fonte. O [`../GATES_C7_C8.pt-BR.md`](../GATES_C7_C8.pt-BR.md),
seção 3, diz exatamente quais suítes rodaram completas em qual cabeça
— inclusive que as suítes completas do protótipo e do oráculo e os
ensaios em regtest **não** foram rodados de novo por inteiro na árvore
mesclada das caudas. Não leia este arquivo como reivindicando o
contrário.

A suíte completa, na ordem, é a seção 6 do
[`runbook.pt-BR.md`](runbook.pt-BR.md) — rode de lá, porque a ordem
importa: `cargo test --offline` sozinho **não** deixa
`target/debug/wp5_setup` numa árvore limpa (a aceitação do zero,
[`../ACCEPTANCE_C6.pt-BR.md`](../ACCEPTANCE_C6.pt-BR.md), provou), então
a linha explícita
`(cd prototype && cargo build --offline --bin wp5_setup)` e o
`SFD_REQUIRE_WP5_BIN=1` não são opcionais. Avisos práticos, todos
aconteceram de verdade:

- Dê à suíte um `TMPDIR` folgado num disco real, fora de um tmpfs
  pequeno: um `/tmp` de 512 MB encheu e derrubou as idas e voltas do
  WP5 com um `No space left on device` real. Isso é limite de
  ambiente, não aprovação nem veredito sobre o código.
- Suítes pesadas de coorte pertencem ao **release**: um setup de
  coorte em debug custa cerca de 293 segundos de CPU contra cerca de
  38,5 em release (DECISIONS 38). A pré-assinatura da tabela inteira
  guarda 759.340 bytes por cofre; esse preço medido faz parte do
  registro do desenho, não é surpresa a descobrir.
- A primeira compilação do cargo precisa das crates do `Cargo.lock`
  já no seu cache local ou de rede para buscá-las; `--offline` depois
  prova que nenhuma rede a mais é usada. Python é só biblioteca padrão
  — se um passo parecer pedir para instalar um pacote Python, pare e
  releia.
- Skip nunca é aprovação, contagem de descoberta não é rodada, e
  transmissão não é confirmação.

Os ensaios em regtest vivem em `regtest/`, cada um com seu documento e
seus limites — leia o documento antes de rodar o script. Eles precisam
de `bitcoind`/`bitcoin-cli` no `PATH` e de uma cadeia local
descartável; nenhum toca a Signet, a mainnet ou fundos reais.

## Números que você pode conferir

Todo número vem de código nesta árvore, nunca de um documento copiando
outro documento. A camada Rust usa satoshis inteiros; o
`../simulate.py` é a aritmética do whitepaper em taxas ilustrativas, e
os `tests/` da raiz re-derivam seus números de forma independente, de
literais publicados, sem importá-lo.

As caudas por cofre, no exemplo do próprio README (face de US$ 10.000,
`P0` US$ 90.000, 11.111.111 sats por lado no 2x, antes de fundo e
taxas; DECISIONS 37): a −50,1% a cauda 301 paga 22.222.222 sats,
99,80% da face, onde o refund pagava 49,90%; a −60% paga os mesmos
22.222.222 sats = US$ 8.000 = 80% da face, onde o refund pagava 40%;
a +100,1% a cauda 302 paga a divisão do teto 5.555.556 / 16.666.666.
No cofre-protótipo de US$ 100 em regtest, a 301 confirmou como uma
única saída de 222.022 sats depois da taxa de 200 sats e a 302 como
55.556 / 166.466. Números de coorte são números de emulação: 5.501
baldes por nível, a divisão do teto 55.556 / 166.666 sats no
protótipo 2x (55.556 / 277.777 no 1,5x), cada balde liquidando e
conservando, nenhum salto de um balde alcançando 1% do total
(DECISIONS 38). Quatro baldes de cauda/fronteira são evidência de cadeia (47/47 acima),
o resto regressão de biblioteca.

## Limites honestos deste diretório

Resumidos; as autoridades são o [`../V1_RULER.pt-BR.md`](../V1_RULER.pt-BR.md)
(limites, com gatilhos) e o [`../GATES_C7_C8.pt-BR.md`](../GATES_C7_C8.pt-BR.md)
(restos abertos dos portões — não limites pós-v1.0, e não
reetiquetados para fechar uma porcentagem):

- O transporte da liquidação antecipada roda processos locais separados
  (DECISIONS 46), mas o provisionamento não é a cerimônia de DKG: os lotes de
  nonces de dígito (84 por dia) e um proponente de reserva não rodam sobre
  eles, o protocolo de montagem do fundo em pedaços está precificado, não
  construído, e o sucessor do auto-roll é nomeado, não executado. Nenhum
  operador é independente.
- O fundo de época de coorte segurada fechada existe (DECISIONS 43, regtest
  24/24) com a saída de taxa v2 em Rust e os drivers (48, 18/18, um saque do
  nível normal gasto na cadeia, a tabela normal inteira não reassinada; 84
  sats de poeira na escala do WP5), mas a transação de roll não carrega saída
  de taxa v2, e
  entre estranhos não segurados um portador, um teto global e uma taxa
  compulsória estão provados impossíveis.
- A grade v2 (DECISIONS 39) está fiada e versionada: v1 linear legada com
  pior 50,4/83,0 pb, v2 de razão constante com pior 23,2/30,0 pb, as duas
  varridas a cada US$ 1 no código fiado; o desvio continua bilateral, a
  franquia só de gap. A liquidação antecipada na v2 está fiada na borda por
  preço (DECISIONS 47: um resultado precificado 6,02 pb de P0 dentro da linha,
  declarado) e as duas liquidações v2 estão gastas em regtest 12/12.
- A cotação v2 do roteador admite a 302 plana no teto e recusa a 301 pelo
  nome (DECISIONS 42); a rota 301 só-de-saída está construída, a perna de mint
  novo recusada com números (49: penhasco de 28.614 sats, saque do livro-razão
  por ordem de chegada). Pré-checagens de cauda no
  WP5, a regra de taxa da 301 e o piso de reembolso de 86.400 s fecharam
  na DECISIONS 40.
- Um oráculo na Signet; operadores de limiar e de coorte num processo;
  sem operadores independentes, rede real, feed comercial, CI hospedada verde ainda
  (workflows existem, nenhuma corrida hospedada registrada), auditoria independente ou prova formal. Grades de
  propriedades e passagens adversariais são evidência, não auditoria.
- SATX fungível, cofres omnibus, mint/resgate em rollup, liquidez
  viva, adoção e um peg real são limites pós-v1.0. Nada aqui é um
  passo rumo a implantar fundos reais.

Sem segredos na árvore, nunca: chaves de oráculo, segredos de nonce,
arquivos de carteira e registros vivem fora do repositório. Se um
passo falhar para você, isso é um defeito de primeira classe — reporte
como descreve a seção 11 do [`../MANUAL.pt-BR.md`](../MANUAL.pt-BR.md),
em vez de supor que você errou.

Desenho, motor e simulações na régua fechada do
[`../V1_RULER.pt-BR.md`](../V1_RULER.pt-BR.md), **NÃO um produto** —
adoção zero, sem liquidez viva, estabilidade/peg reais não provados,
mainnet só com decisão expressa nova do autor.
