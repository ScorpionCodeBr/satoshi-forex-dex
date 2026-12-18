# Satoshi Forex DEX (SFD)

**A visão: toda fiat, lastreada em bitcoin; todo par, negociável às 3h da
manhã de um domingo; todo detentor, seu próprio banco.**

**O que existe hoje é um laboratório, não esse produto.** O SFD é um
desenho, um protótipo funcional de cofre bilateral nas redes de teste do
Bitcoin e um motor e mercado emulados. A adoção é zero, não há liquidez
viva, token, implantação em mainnet, auditoria independente nem fundos
reais. Não envie fundos para nenhum endereço que afirme ser SATX.

> **O glossário curto.** Um **cofre** é bitcoin travado por duas chaves —
> a sua e a de um provedor de hedge (**HP**, a parte que fica do outro
> lado). Um **DLC** (discreet log contract) é a construção do Bitcoin
> que paga o cofre por um preço que um oráculo atesta, sem o oráculo
> jamais guardar fundos. Um **CET** (contract execution transaction) é
> um pagamento pré-assinado, um por passo de preço. **SATX** é a unidade
> que deveria valer uma unidade da moeda X; **BULL2** é o outro lado
> alavancado. **L1** é o próprio Bitcoin. Números **WP**, **A**, **B** e
> **C** são pacotes de trabalho e fatias da régua em `V1_RULER.md` —
> contabilidade interna, pode pular numa primeira leitura.
> **DKG** é a cerimônia em que operadores do oráculo fazem uma chave
> compartilhada que nenhum deles tem sozinho; **TWAP**, um preço
> médio ponderado pelo tempo; **CPFP**, pagar a taxa de uma
> transação presa pela filha dela; um **AMM**, uma pool automática
> de mercado; **pb**, um ponto-base, 0,01%. As caudas **301/302**
> são os dois desfechos pré-assinados fora da grade de preços:
> abaixo do piso e acima do teto.

**Rode em 30 segundos** (Python 3, só biblioteca padrão, shell POSIX,
offline; ambiente de referência Python 3.12.3 em Linux — Windows
nativo não é reivindicado como testado). Da raiz do repositório:

```bash
git clone https://github.com/ScorpionCodeBr/satoshi-forex-dex.git sfd
cd sfd
python3 simulate.py --short   # laboratório (saída em inglês); uma dúzia de linhas, veredito OK por último
```

Inglês: [README.md](README.md) ·
Manifesto: [MANIFESTO.pt-BR.md](MANIFESTO.pt-BR.md) ·
Desenho completo: [WHITEPAPER.pt-BR.md](WHITEPAPER.pt-BR.md) ·
Régua fechada da v1.0: [V1_RULER.pt-BR.md](V1_RULER.pt-BR.md) ·
Manual (comece aqui): [MANUAL.pt-BR.md](MANUAL.pt-BR.md) ·
Versão do desenho **0.11.1** (2026-12-18; 0.11.x de propósito, 1.0.0 reservado para operadores independentes, WP6 observado e liquidez real): [CHANGELOG.pt-BR.md](CHANGELOG.pt-BR.md) —
desenho, motor e simulações na régua fechada, NÃO um produto:
adoção zero, sem liquidez viva, estabilidade/peg reais não provados,
mainnet só com decisão expressa nova do dono.

## Estado, em duas réguas (2026-12-18)

Os dois números são sempre reportados juntos, para fechar o escopo da v1.0
nunca parecer um salto de progresso. A distância entre eles é o ponto:
uma régua de laboratório fechada ao lado de uma visão muito maior.

| Régua | Progresso | Denominador |
|---|---|---|
| **v1.0** ([V1_RULER.pt-BR.md](V1_RULER.pt-BR.md)) | **37/37 fatias fechadas = 100%** (condição da DECISIONS 53 cumprida em 2026-12-18: o primeiro push hospedado foi inexequível e o C7 reabriu em 36/37, depois o push corrigido em `17d4fe4` foi verde em `ci.yml` e `regtest.yml`, job a job em `GATES_C7_C8.pt-BR.md`) | Desenho Tier-1 bilateral, não-fungível, para USD/EUR/BRL — desenho, motor e simulações alcançáveis offline, em regtest/Signet e em emulação rotulada. Só fatia fechada conta; parcial conta zero. |
| **Visão completa, Fases 0–5** ([ROADMAP.md](ROADMAP.md)) | **40,8%** | Tudo o que o roadmap promete, incluindo auditorias, mainnet guardada, anos de operação limpa e a cauda longa. Pesos e conta abaixo; entrega parcial conta 0,5. |

Decidido, e portanto sem "esperando o dono" em lugar nenhum:

- **Tier 1 bilateral, não-fungível (DECISIONS.md seção 23, 2026-12-17).**
  A v1.0 é cofres DLC diretos entre a chave do usuário e um provedor de
  hedge, mais emulação contábil. Nenhum SATX transferível é emitido contra
  eles, porque um detentor secundário não detém a chave do cofre e não pode
  co-assinar rolagens semanais nem uma saída L1. SATX fungível Tier-2,
  rolagens omnibus e BULL2 negociável são limites honestos pós-v1.0,
  reabertos só com evidência (ponte madura e verificável ou demanda
  demonstrada, mais os portões da seção 23).
- **Conselhos econômicos (seções 21–22):** funding com joelho e teto (teto
  rígido de 12%, a cunhagem pausa em vez de a taxa subir sem limite), classe
  de cofre 1.5x, nenhuma tranche subordinada em BTC, taxa de divergência,
  forwards com teto, fatia do oráculo desde a gênese. A fatia B10
  ligou isso em emulação (2026-12-17): registro de capacidade HP
  bonded, funding no journal, repasse com teto das taxas de
  mineração, spot assinado com pausa de cunhagem e a classe 1.5x em
  termos L1, grade CET e journal do engine — com limites nomeados na
  régua (driver WP5 ainda só 2x, sem capital HP vivo). A A15 depois
  construiu a banda de coorte 1.5x [P0/3, 2,0x] e confirmou um balde
  de coorte 1.5x em regtest (26/26 checagens, limites de emulação na
  régua).
- Alvo e reserva de rollup, atraso do oráculo, parâmetros da pool, taxa de
  rolagem e ponto médio da PTAX: DECISIONS.md seções 1–20, indexadas em
  `spec/params.json`.

Provado até aqui, com precisão: cofres em USD e EUR foram financiados e
liquidados na Signet sob uma rodada de oráculo (os dois CETs confirmados no
bloco 335268, 2026-12-15); o conjunto de transações, o reembolso e as
formas de rolagem passam num ensaio de consenso em regtest; e shares
reais de DKG 5-de-7/6-de-7 completaram os dois CETs de tier em regtest
(21/21, o consenso rejeitando o segredo cross-tier — um processo
segurava os operadores, então independência não está provada), com a
rodada de preço v2 assinada por essas shares, consumida fail-closed pelo engine e assinada numa sessão por operador sobre transporte loopback (emulação; um processo ainda segura os operadores). O
teto de mint é condicionado ao fundo no código (DECISIONS 24): promoção
sem fundo de seguro financiado não destrava nada além do teto de
bootstrap. Isso prova o caminho do protótipo
em redes de teste. **Não** prova peg, solvência sob um gap real, que capital
de provedor de hedge ou de LP apareça, nem que sete operadores
independentes existam. A rolagem WP6 na Signet, com vencimento em
2026-12-22, é uma observação datada, não um resultado reivindicado cedo.

## Como funciona

```mermaid
flowchart LR
    U["Usuário<br/>(chave própria)"] -->|"trava M/P0 BTC"| V["Cofre DLC Taproot bilateral<br/>303 CETs (grade + 2 caudas) + reembolso com timelock<br/>PROVADO: regtest (caudas oráculo único); Signet USD/EUR pré-caudas"]
    H["Provedor de hedge<br/>(chave própria)"] -->|"trava M/P0 BTC"| V
    O1["Oráculo único, TWAP<br/>PROVADO na Signet"] -->|"atestação"| V
    O2["Oráculo de limiar 5-de-7 / 6-de-7<br/>PROVADO em regtest: shares completaram<br/>os dois CETs; um processo, sem independência"] -.->|"rodada v2 assinada: produtor, engine e<br/>sessão de transporte prontos (emulação loopback)"| V
    V -->|"CET na faixa [0,5x, 2,0x]"| S["Liquidação em BTC<br/>usuário: valor de M, antes das taxas;<br/>provedor: o resto"]
    V -->|"oráculo silencioso"| R["Reembolso com timelock"]
    V -->|"7 dias ou ±30%"| RO["Rolagem para cofre sucessor<br/>rolagens pelo driver e keeper<br/>provadas em regtest; Signet<br/>é observação datada"]
    V -.->|"só contabilidade"| E["Motor + seguro + rolagem automática<br/>EMULAÇÃO, um processo"]
    E -.-> A["AMM ligado ao oráculo + router<br/>EMULAÇÃO: cofres inteiros,<br/>sem pool, sem liquidez viva"]
    A -.-> F["SATX fungível / omnibus / cunhagem-resgate<br/>em rollup / mainnet<br/>LIMITE PÓS-v1.0, não construído"]
    classDef proven fill:#14532d,color:#ffffff
    classDef emu fill:#713f12,color:#ffffff
    classDef limit fill:#3f3f46,color:#ffffff
    class V,O1,S,R proven
    class O2,E,A emu
    class F limit
```

1. **Uma forma de cofre, USD/EUR/BRL na v1.0.** Para um valor de face `M` ao
   preço `P0` do BTC, você e um provedor de hedge travam cada um `M / P0`
   BTC num DLC Taproot 2-de-2. Dentro da faixa de CETs [0,5x, 2,0x] de `P0`,
   a liquidação paga a você BTC no valor de `M` ao preço atestado, antes das
   taxas e até o arredondamento da grade de CETs e do satoshi; o provedor
   fica com o resto, que é uma exposição 2x comprada em BTC. **Abaixo de
   0,5x não há BTC suficiente no cofre para pagar o valor de face** — a
   falta é real, o fundo de seguro é finito (um fundo de 5% cobre um gap do
   2x só até cerca de −51,5%, não −52,5%, porque o fundo em BTC cai
   junto com o gap) e, além dele, o desenho declara um haircut
   proporcional **no modelo de livro-razão**. Fora da banda, a cauda
   L1 por cofre agora existe (DECISIONS 37, 2026-12-17): dois desfechos
   anunciados a mais, **303 CETs por tier** — abaixo do piso o cofre
   inteiro ao usuário, acima do teto o split do teto — confirmada em
   regtest no caminho de oráculo único (19/19), nos dois níveis de
   limiar (49/49). Cofres de coorte assinam a tabela inteira, **5.501
   baldes por tier** (DECISIONS 38), caudas de coorte gastas em regtest,
   47/47 — quatro baldes de cauda/fronteira, um processo, mocktime. O reembolso volta a ser só a saída para o
   silêncio do oráculo; o que nenhuma cauda cria é colateral, e o fundo só
   existe na L1 dentro de uma época de coorte segurada fechada (DECISIONS 43;
   entre estranhos não segurados um portador está provado impossível).
   Nenhuma frase deste repo deve ser lida como
   "você sempre recebe o valor de face de volta".
2. **Rolagens.** A cada 7 dias, ou antes a ±30%, o cofre deve rolar para um
   sucessor ao novo preço. As formas de rolagem e a aritmética exata de
   aporte/saque estão construídas e testadas, e tanto a rolagem em
   regtest pelo driver (A8) quanto a do keeper on-chain (A13) estão
   fechadas em regtest; a
   sobrevivência ao mercado de taxas (construtor CPFP simples, teto
   obrigatório, ensaio de congestionamento em regtest) está fechada,
   sem driver de auto-bump ao vivo. Rolagem precisa de
   co-assinaturas. **Por caminho, com precisão (achado adversarial do
   C8):** no caminho de oráculo único, recusa ou timeout liquida o CET
   atestado sozinho; nos caminhos de limiar e de coorte os CETs de tier
   têm `lock_time = maturidade` (estresse) ou +3.600 s (normal), então
   a rolagem antecipada de ±30% é **só cooperativa**. A liquidação
   antecipada *unilateral* (DECISIONS 41) está construída nas camadas
   de oráculo/transação e provada em regtest no caminho de limiar
   (11/11) e desde então fiada (DECISIONS 44: sessões/codificação, keeper,
   enchimento, checkpoint de coorte gasto 15/15), com o transporte por
   operador construído em emulação local (DECISIONS 46) e a liquidação
   antecipada na grade v2 gasta 12/12 (47); lotes de DKG, proponente de
   reserva e o sucessor executado, não.
3. **Oráculo minimizado, mas não eliminado.** Preço fiat é dado externo,
   então o SFD é de confiança minimizada, nunca "100% sem confiança". Hoje:
   um oráculo na Signet; shares FROST de limiar provadas em regtest num
   processo, a rodada v2 assinada consumida pelo engine e assinada
   sobre transporte loopback, vivacidade do oráculo sob
   partição/perda/crash medida em emulação (DECISIONS 31). Sete
   operadores
   independentes, rede real e câmbio intradiário comercial são limites
   pós-v1.0.
4. **A camada de mercado é emulação.** Motor, AMM híbrido ligado ao oráculo
   (taxa de troca de 0,05% no modelo), router, seguro, escada de tetos e
   forwards bilaterais rodam como números de livro-razão num processo. Eles
   testam contabilidade e incentivos sob premissas declaradas; não são um
   DEX onde alguém possa negociar, e as cotações da retaguarda de
   cunhagem/resgate excluem a liquidez viva que não existe.

### O que os ciclos 2-3 acrescentaram (2026-12-17, DECISIONS 39, 42-49; portões então abertos, fechados em 2026-12-18 na seção 53)

- Grade v2, geométrica e versionada (v1 bit a bit, ainda o padrão;
  pior 23,2/30,0 pb contra 50,4/83,0 da v1), as duas liquidações v2
  gastas em regtest 12/12.
- Caudas roteadas com honestidade: 302 plana no teto; a rota de mint
  301 anunciada contada e recusada, a rota só-de-saída construída, e
  a perna de mint com rombo zero removida em 2026-12-18 depois que o
  adversarial final (M5) mostrou a banda re-alavancando 99,9% da
  face. A fronteira do livro guarda um penhasco medido de **28.614
  sats** numa semana, crescendo com a idade da linhagem; em bruto na
  L1 ela é plana.
- Liquidação antecipada fiada, transporte por operador em emulação
  local; o fundo de época de coorte segurada fechada (regtest 24/24)
  com a saída de taxa v2 em Rust (18/18; poeira na escala do WP5), ao
  lado da prova de que teto global, taxa compulsória e qualquer
  portador entre estranhos não segurados são impossíveis no Bitcoin
  de hoje. **A cobertura base é só no vencimento: sair antes a
  perde**, salvo se a época também comprou a tranche antecipada
  paramétrica opcional (DECISIONS 51; risco de base impresso, não
  suavizado).
- Adversarial final respondido no mesmo dia (2026-12-18, DECISIONS
  50-52): o quadro verifica anúncios fixados antes de qualquer
  vaga e o relógio do transporte tem teto; membros fantasma, a
  corrida da dissolução, a dissolução do resto que faltava, o buraco
  de poeira, a faixa da curva, o fundo qualquer-P2TR e o risco sem
  preço estão amarrados ou precificados; a perna de mint roteada
  saiu sem exceção. Os sete marcadores de defeito reproduzido foram
  aposentados.
- O conselho de fechamento se reuniu (2026-12-18, DECISIONS 53) sobre
  a evidência completa: suítes inteiras no head final (Rust 165,
  protótipo 1.265, oráculo 538, raiz 113, zero pulos), matriz de
  regtest e ensaios afetados verdes, clientes ocultos com notas
  7,0/7,8/7,0 antes das correções. O C8 fecha; o C7 fecha
  **condicionado à primeira corrida hospedada de push de
  `ci.yml`/`regtest.yml` ser verde** — e esse primeiro push
  (2026-12-18) foi inexequível, defeito de arquivo de workflow com
  zero jobs rodados, então pelas próprias palavras da seção 53 o C7
  reabriu automaticamente em 36/37; os workflows foram corrigidos
  sem mudança de cobertura e o push corrigido (`17d4fe4`) foi verde
  nos dois workflows, então o C7 está fechado de novo e a condição
  foi cumprida, não dispensada. Limites nomeados que ficam, nenhum
  uma fatia: lotes de DKG/proponente de reserva, o protocolo de
  montagem do fundo em pedaços, a saída de taxa v2 do roll (rolagem e
  seguro mutuamente exclusivos no driver; os dois motores não podem
  rodar num cofre só), o penhasco do livro e o saque por ordem de
  chegada, `tx.rs`, o resíduo de nomes do formato assinado
  (`GATES_C7_C8.pt-BR.md`). **37/37 = 100%, condição da CI hospedada
  cumprida, ao lado de 40,8%**, desenho, motor e simulações, NÃO um
  produto.
- Os workflows só-dispatch foram então despachados e medidos
  (2026-12-18, head `c642cb9`, desenho 0.11.1;
  `docs/ci-and-verification.md`, seção 3): regtest 15/15 mais o
  fundo 24/24 hospedado (tabela inteira de 3.071 baldes, 96 s de
  parede do job), e 14/18 grades completas de propriedade verdes,
  todas em segundos. Quatro vermelhas: três scripts velhos,
  anteriores a decisões contra as quais ninguém os tinha rodado de
  novo, e um defeito real menor (o `complete()` do WP5 vazando um
  `KeyError` num registro parcial), todas corrigidas -- o defeito
  não falsificou nenhuma afirmação contada, então 37/37 continua ao
  lado de 40,8%, NÃO um produto. Os dois workflows agora rodam no
  push, porque grade só-dispatch não acompanha decisão se ninguém a
  despacha; protótipo com 1.266 testes por coleta. As quatro grades
  corrigidas estão verdes localmente; a reexecução hospedada delas é
  a próxima corrida de push.


## Exemplo numérico — rodado do código

Cofre em USD, valor de face **US$ 10.000**, `P0` = US$ 90.000/BTC
(ilustrativo, não é cotação). Números produzidos em 2026-12-17 por
`prototype/lifecycle.py` (`collateral_sats`, `cet_for_price`,
`settle_sats`); taxas de `spec/params.json`. Cada lado trava **11.111.111
sats** (0,11111111 BTC); total de 22.222.222 sats. A taxa de cunhagem de
0,10% sobre o lado do usuário é de 11.111 sats; taxas de mineração L1,
funding/estabilidade e spread **não** estão nesta tabela.

| BTC na liquidação | Você recebe | Provedor recebe | Leitura |
|---|---|---|---|
| US$ 45.000 (−50%, piso) | 22.222.222 sats | 0 | Valor de face, exatamente no piso |
| US$ 63.000 (−30%) | 15.873.016 sats | 6.349.206 sats | Valor de face; gatilho de rolagem antecipada |
| US$ 81.000 (−10%) | 12.345.679 sats | 9.876.543 sats | Valor de face, antes das taxas |
| US$ 90.000 (inalterado) | 11.111.111 sats | 11.111.111 sats | Os dois inteiros |
| US$ 99.000 (+10%) | 10.101.010 sats | 12.121.212 sats | Valor de face; provedor ganha 2x o movimento |
| US$ 180.000 (+100%, teto) | 5.555.556 sats | 16.666.666 sats | Valor de face no topo da grade |
| US$ 36.000 (−60%, gap, cauda por cofre 301) | 22.222.222 sats = **US$ 8.000 (80% da face, antes de fundo/taxas)** | 0 | Cofre inteiro ao usuário, construído em 2026-12-17 (DECISIONS 37); antes desse dia o reembolso pagava US$ 4.000 (40%) — veja abaixo |

**A cauda: um penhasco crítico achado, depois construído
(2026-12-17).** O passe adversarial do C8 reproduziu, do código, que
não existia CET de cauda em caminho nenhum: a −50,0% o CET do piso
pagava 100% da face, a **−50,1% não havia CET** e o reembolso com
timelock pagava **49,9% da face** — um penhasco de cerca de 50 pontos
por um print de 0,1%, incentivo direto a suborno no piso; a −60% o
resultado L1 era **US$ 4.000 (40%)**, não os US$ 8.000 que uma edição
anterior desta tabela imprimiu do modelo pretendido, e a +100,1% o
reembolso entregava ao usuário BTC valendo 200,1% da face. Esse
penhasco histórico é a razão de as caudas existirem, e fica nesta
página para a correção ser auditável.

O que foi construído depois, com precisão. **Por cofre (DECISIONS 37):
303 CETs por tier** — o passo 301 abaixo do piso paga o cofre inteiro
ao usuário (−60%: 22.222.222 sats = US$ 8.000 = 80% da face, antes de
fundo e taxas; −50,1%: 99,80%), o passo 302 acima do teto paga
exatamente o split do teto. As duas caudas estão **confirmadas em
regtest no caminho de oráculo único** (19/19 checagens; no cofre
protótipo de US$ 100, a 301 confirmou como uma única saída de 222.022
sats depois da taxa de 200 sats, a 302 como 55.556 / 166.466, e o
próprio consenso recusou o segredo do piso/teto na cauda); caudas de
limiar desde então gastaram as duas caudas nos dois níveis em regtest,
**49/49**, partes reais de DKG.
**Coorte (DECISIONS 38): enumeração completa, 5.501 baldes por tier**,
o mesmo clamp, provada por regressão em emulação e caudas de coorte
gastas em regtest, 47/47 (inferior, superior, as duas fronteiras de
piso, tabelas completas; só esses baldes, USD, baldes escolhidos,
mocktime). Cauda é split com teto, não o peg: abaixo do piso
o cofre vale menos que a face, a obrigação do seguro é real e **o
fundo só tem portador na L1 dentro de uma época de coorte segurada fechada**
(DECISIONS 43, regtest 24/24; entre estranhos bilaterais não segurados um
está provado impossível, como um teto global e uma taxa compulsória), e a
rolagem antecipada de ±30% continua cooperativa (liquidação antecipada
e o transporte dela construídos em emulação; sem operadores independentes). O C8 portanto continua aberto pelo nome
(`GATES_C7_C8.pt-BR.md`); rebaixar os restos dele a pós-v1.0 para
fechar 100% seria um 100% falso.

Quem paga é o colateral, não uma promessa — além da banda, o cofre
inteiro, que abaixo do piso ainda vale menos que a face. A classe 1.5x
e o fundo encolhem o buraco em simulação (DECISIONS.md seção 21);
nenhum dos dois enfrentou um gap real, e fora de uma época segurada o fundo
são só números de livro-razão — uma época de prêmios é 0,078% de um rombo a
−55%, e a acumulação é de anos.

Forwards, corrigido: o exemplo de € 100.000 do paper a EUR/BRL 5,832 tem
valor de strike de R$ 583.200 **dentro da sua banda de colateral**. É um
forward com teto e colateral, não R$ 583.200 "garantidos": além da banda o
pagamento tem teto, o colateral é lastreado em BTC (risco de direção
errada), e o `simulate.py` imprimir a aritmética do strike prova
aritmética, não pagamento. Veja DECISIONS.md seção 22.

## Pesos da visão completa, reproduzíveis

Publicados em 2026-12-17 porque os "~39%" herdados não tinham derivação no
repo. Método, fixado antes da pontuação: os pesos por fase são um julgamento
declarado de escopo e risco (especificação menor; construção de
limiar/rollup e as fases de auditoria/mainnet e de escala por evidência mais
pesadas) — julgamento, não medição. As entregas são os itens do próprio
roadmap. Fechada = 1, parcial = 0,5 (código ou evidência substanciais,
critério não cumprido), aberta = 0. Mudar um peso exige decisão datada;
pesos nunca são ajustados para bater um número antigo.

| Fase | Peso | Critério de conclusão | Entregas pontuadas | Ganho |
|---|---|---|---|---|
| 0 — Especificação + simulação | 10 | Paper, simulação e checagem independente na árvore | docs EN/PT-BR 1 · `simulate.py` 1 · checagem independente da matemática das moedas 1 = 3/3 | 10,00 |
| 1 — Protótipo DLC na Signet | 15 | Cofres USD/EUR com oráculo único, rolagem manual, cada linha das §§3.3/§4.2 reproduzida na Signet | cofres liquidados na Signet 1 · aritmética de pagamento/cruzamento 1 · rolagem manual na Signet 0,5 · cada linha na Signet 0,5 = 3/4 | 11,25 |
| 2 — Oráculo de limiar + rollup testnet | 25 | Oráculo 5-de-7, rolagem automática, cunhagem/resgate em rollup, primeira pool, testnet pública/bounty, SATBRL | limiar 0,5 · rolagem automática 0,5 · rollup testnet 0 · pool AMM 0,5 · testnet pública/bounty 0 · SATBRL 0,5 = 2/6 | 8,33 |
| 3 — Auditoria + mainnet guardada | 20 | 2 auditorias independentes, verificação formal, teto imutável, operação real limitada | auditorias 0 · verificação formal 0,5 (grades de propriedades, não prova) · teto 0,5 (código, não imutável) · mainnet/usuários 0 = 1/4 | 5,00 |
| 4 — Escala só com evidência | 20 | 6+6 meses limpos, tetos de US$ 1 milhão e depois US$ 10 milhões, forwards depois do spot provado | teto de US$ 1 milhão 0 · teto de US$ 10 milhões 0 · pausa por saque/pós-morte 0,5 · forwards 0,5 (emulação) = 1/4 | 5,00 |
| 5 — Cauda longa | 10 | Moedas posteriores desenhadas, prototipadas, com revisão de oráculo, lançadas sob escadas de teto, segunda auditoria | desenhos 0,5 (9 moedas posteriores no papel; ZAR/KRW/INR não) · protótipos/revisões 0 · lançamentos 0 · segunda auditoria 0 = 0,5/4 | 1,25 |
| **Total** | **100** | | 10,00 + 11,25 + 8,33 + 5,00 + 5,00 + 1,25 | **40,8%** |

Os honestos 40,8% diferem dos ~39% herdados por cerca de 1,8 ponto. Essa
diferença é contabilidade — meio crédito explícito para entregas parciais —,
não trabalho novo feito no dia em que a tabela foi publicada, e o 0,5
grosseiro é a imprecisão conhecida da tabela. A v1.0 é mais estrita (parcial
= 0), e é por isso que a régua, não esta tabela, governa o trabalho.

## Por que se importar

O câmbio movimenta cerca de US$ 9,6 trilhões por dia (Pesquisa Trienal do
BIS, abril de 2025) e ainda fecha nos fins de semana, cobra por tamanho e
liquida por bancos correspondentes. Um cofre colateralizado em bitcoin cuja
matemática não depende da moeda é um laboratório crível para exposição fiat
24/7 em autocustódia e cruzamentos diretos. Se ele pode virar mercado
depende das partes não provadas acima: economia do provedor de hedge sob
estresse, independência do oráculo, fungibilidade sem perder a saída e
auditorias. Trocar on-chain não removeria obrigações tributárias ou de
reporte onde você mora; isto não é consultoria tributária.

## Rodar

```bash
python3 simulate.py                 # aritmética do paper, offline
python3 scripts/check_docs_sync.py  # checagens de paridade docs/parâmetros
python3 -m unittest discover -s tests  # só a raiz; a suíte completa é bem maior (runbook, seção 6)
```

A suíte completa (Rust, protótipo, oráculo e o portão do binário
WP5, que não pode pular em silêncio) está na seção 6 de
`prototype/runbook.md`, naquela ordem.

O `simulate.py` verifica a aritmética declarada a taxas ilustrativas. Não
faz chamadas de rede, não toca fundos e não prova peg, liquidez nem
solvência.

## Repositório

| Arquivo | O que é |
|---|---|
| [V1_RULER.md](V1_RULER.md) / [V1_RULER.pt-BR.md](V1_RULER.pt-BR.md) | Denominador fechado da v1.0: 37 fatias, evidência, limites honestos |
| [WHITEPAPER.md](WHITEPAPER.md) / [WHITEPAPER.pt-BR.md](WHITEPAPER.pt-BR.md) | Desenho completo, incluindo as seções das moedas posteriores |
| [MANIFESTO.md](MANIFESTO.md) / [MANIFESTO.pt-BR.md](MANIFESTO.pt-BR.md) | Por que isto existe, linguagem simples |
| [ROADMAP.md](ROADMAP.md) | Fases 0–5 e travas rígidas |
| [DECISIONS.md](DECISIONS.md) | Registro de decisões (seções numeradas; a contagem cresce, por isso nenhuma é fixada aqui) |
| [ADVERSARIAL_AUDIT_2026-12-17.md](ADVERSARIAL_AUDIT_2026-12-17.md) | Catálogo público de erros da auditoria adversarial externa |
| [ARCHITECTURE.md](ARCHITECTURE.md) · [RISKS.md](RISKS.md) · [SECURITY.md](SECURITY.md) | Arquitetura, riscos, reporte |
| [PHASE1_PLAN.md](PHASE1_PLAN.md) / [PHASE1_PLAN.pt-BR.md](PHASE1_PLAN.pt-BR.md) | Registro do protótipo na Signet |
| [spec/params.json](spec/params.json) | Fonte única de verdade dos parâmetros decididos (seções 1–20) |
| [prototype/](prototype/) | Crate Rust do cofre, oráculo, ciclo de vida, motor/AMM/router/forwards emulados, testes |
| [scripts/](scripts/) | Docs-sync, verificadores de propriedades, ABM de estresse |
| [simulate.py](simulate.py) | Aritmética do paper |
| [LICENSE](LICENSE) · [CONTRIBUTING.md](CONTRIBUTING.md) | MIT; como contribuir |

## Aviso legal

Um desenho e laboratório, não uma oferta de investimento nem consultoria
financeira, jurídica ou tributária. Nenhum token SATX existe. Nada aqui é
auditado de forma independente, implantado em mainnet, ou promessa de que
números simulados se mantenham em produção. Mainnet ou dinheiro real
exigiriam nova decisão expressa do dono e os portões do roadmap. Nunca
envie fundos para nenhum endereço que afirme ser SATX.
