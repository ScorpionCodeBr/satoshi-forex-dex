# Satoshi Forex DEX (SFD)

**Toda fiat, lastreada em bitcoin. Todo par, negociável às 3h da manhã de um domingo. Todo detentor, seu próprio banco.**

1 SATX = 1 unidade da moeda fiat X — SATUSD = US$ 1, SATEUR = € 1,
SATBRL = R$ 1, SATJPY = ¥ 1, SATGBP = £ 1, SATCHF = CHF 1, SATAUD = A$ 1, SATCAD = C$ 1, SATNZD = NZ$ 1, SATSEK = kr 1, SATNOK = kr 1, SATMXN = Mex$ 1. O BTC nunca sai do Bitcoin.
Não há banco, custodiante, corretora ou empresa no controle.

> **Status: Projeto v0.1 — não implantado, não auditado, nenhum token existe, nenhum fundo real.**
> Este repositório contém um manifesto, um paper e uma simulação. Não envie fundos para nenhum endereço que afirme ser SATX.

Versão em inglês: [README.md](README.md) · Manifesto: [MANIFESTO.pt-BR.md](MANIFESTO.pt-BR.md) · Paper completo: [WHITEPAPER.pt-BR.md](WHITEPAPER.pt-BR.md) · [WHITEPAPER.md](WHITEPAPER.md)

## Por quê

O câmbio movimenta **US$ 9,6 trilhões por dia** (Pesquisa Trienal do BIS,
abril de 2025) — cerca de US$ 3,5 quatrilhões por ano, ~30x o PIB mundial.
É o maior mercado da Terra. E, para uma pessoa comum, ele fecha nos fins
de semana, cobra por tamanho (uma empresa paga ~0,1% de spread, um
trabalhador paga 1–3%, mais 3,5% de IOF em compras no exterior no Brasil),
liquida em dois dias por bancos correspondentes e só é acessível com conta
em banco.

O Satoshi Forex DEX generaliza o cofre do [Satoshi Dollar](https://github.com/ScorpionCodeBr/satoshi-dollar)
— uma moeda, o dólar — para **toda moeda fiat**, e transforma a família de
tokens fiat lastreados em bitcoin num Forex DEX que nunca fecha.

## Como funciona

1. **Um cofre, qualquer moeda.** Cunhe `M` SATX travando `M / P0` BTC
   (você) + o mesmo valor (um provedor de hedge) num cofre DLC Taproot
   2-de-2 no Bitcoin L1, onde `P0` é BTC/X. Na liquidação, você sempre
   recebe de volta BTC no valor de `M`; o provedor fica com o resto —
   uma posição 2x comprada em BTC. Faixa [0,5x, 2,0x], rolagem a cada
   7 dias ou antecipada a ±30%. A matemática do cofre não depende da
   moeda: auditá-la uma vez audita todas as moedas.
2. **Duas formas de trocar.** **Pools AMM** (SATX/SATY, centrados na taxa
   de câmbio do oráculo, taxa de 0,05%, uma transação, atômica) para
   velocidade — ou **cunhagem/resgate** (queime SATX por BTC, cunhe SATY,
   0,20% no total) como retaguarda que funciona para qualquer par, mesmo
   sem pool, e limita o quanto um pool pode se desviar.
3. **Cruzamentos diretos.** SATEUR → SATBRL direto pela taxa cruzada
   (EUR/BRL 5,832 no exemplo), sem desvio forçado pelo dólar, sem spread
   duplo.
4. **Oráculo minimizado.** 5 de 7 oráculos independentes (limite FROST),
   TWAP de 1 hora, BTC/USD das grandes exchanges, cruzamentos finos a
   partir de taxas de referência de bancos centrais + fontes comerciais.
   O conjunto de oráculos é a confiança residual, declarada abertamente
   — não escondida.

## Exemplo — verificado por simulação

Cunhe **€ 10.000 SATEUR** a BTC/EUR € 83.333,33 (ilustrativo: BTC/USD
US$ 90.000, EUR/USD 1,08). Você trava 0,12 BTC, o provedor trava 0,12 BTC.

- BTC cai 10%: você fica com **0,133333 BTC = € 10.000**. Provedor: € 8.000 (-20%).
- BTC sobe 10%: você fica com **0,109091 BTC = € 10.000**. Provedor: € 12.000 (+20%).
- BTC cai 50%: você fica com todos os 0,24 BTC = € 10.000. Provedor: € 0.

Troca **10.000 SATEUR → SATUSD** a 1,08: bruto US$ 10.800, taxa AMM
US$ 5,40, líquido **US$ 10.794,60**. Troca **10.000 SATEUR → SATBRL**
direto a 5,832: bruto R$ 58.320, taxa R$ 29,16, líquido **R$ 58.290,84**.

Comparação de custo, **US$ 10.000 → BRL**: banco (2% de spread + 3,5% de
IOF) custa US$ 550 e entrega R$ 51.030. O SFD AMM custa US$ 5 e entrega
R$ 53.973 — **US$ 545 economizados**. Taxas ilustrativas; os spreads de
banco variam. O ponto é a ordem de grandeza.

## Vantagens, em resumo

Negociação 24/7/365 · liquidação atômica, sem risco Herstatt · sem spread
de banco · sem IOF cobrado na troca on-chain em si · cruzamentos diretos
sem perna em dólar · qualquer fiat com as mesmas regras, incluindo moedas
de mercados emergentes (29% do giro global, as piores atendidas pelos
bancos) · autocustódia, sem desbancarização · microcâmbio viável (uma
remessa de US$ 50 paga 0,05%, não uma tarifa de US$ 25) · programável
(folha de pagamento, DCA, regras de tesouraria em código) · contratos a
termo para exportadores/importadores (Fase 4) · lastro transparente,
verificável no Bitcoin L1 em tempo real.

Uma ressalva honesta, repetida no paper: trocar tokens on-chain não
remove obrigações tributárias ou de reporte onde você mora. Quando você
converte SATX para fiat num banco, os impostos daquela jurisdição podem
se aplicar. Isto não é consultoria tributária.

## Limites honestos

O SFD é **de confiança minimizada, não 100% sem confiança**. Essa
afirmação seria falsa para qualquer peg fiat, porque o preço fiat é um
dado externo. A confiança residual é o conluio de 5 de 7 oráculos e um
bug crítico no código DLC, do rollup ZK ou do BitVM2. Também não há
implantação ativa, auditoria, nem garantia de que os números se
mantenham em produção. A oferta é liberada em tetos imutáveis por moeda
— US$ 100 mil, depois US$ 1 milhão, depois US$ 10 milhões equivalentes
— só após auditorias e histórico operacional limpo. Veja
[WHITEPAPER.pt-BR.md](WHITEPAPER.pt-BR.md) e [RISKS.md](RISKS.md).

## Rodar a simulação

A matemática do cofre, as trocas cruzadas, a comparação de custo, o hedge
a termo e as taxas do paper são verificadas por `simulate.py`. Sem
chamadas de rede, sem fundos reais.

```bash
python3 simulate.py
```

Ele imprime a tabela de liquidação SATEUR, as três trocas AMM, a troca
por cunhagem/resgate (líquido US$ 10.778,41), a comparação banco vs SFD
de US$ 545, o hedge a termo de € 100.000 (R$ 583.200 garantidos) e o total
de taxas de € 44,66 — tudo igual ao paper.

## Repositório

| Arquivo | O que é |
|---|---|
| [MANIFESTO.md](MANIFESTO.md) | Por que isto existe, em linguagem simples |
| [MANIFESTO.pt-BR.md](MANIFESTO.pt-BR.md) | Manifesto, português |
| [WHITEPAPER.md](WHITEPAPER.md) | Projeto completo, inglês americano |
| [WHITEPAPER.pt-BR.md](WHITEPAPER.pt-BR.md) | Projeto completo, português |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Cofres, oráculo, rollup, DEX |
| [RISKS.md](RISKS.md) | Registro completo de riscos |
| [ROADMAP.md](ROADMAP.md) | Fases 0–5 e travas rígidas |
| [DECISIONS.md](DECISIONS.md) | Registro de decisões: rollup, BULL2, atraso do oráculo, marco WP6, taxa de rolagem, transporte do oráculo, parâmetros da pool (A = 25, faixa de 50 bp escalada por vol, divisão de taxas 80/20/0, divisão de reservas de gênese 50/50) (em inglês) |
| [README.md](README.md) | Este arquivo, inglês |
| [README.pt-BR.md](README.pt-BR.md) | Este arquivo |
| [simulate.py](simulate.py) | Simulação multi-moeda (verificada) |
| [PHASE1_PLAN.pt-BR.md](PHASE1_PLAN.pt-BR.md) | Plano da Fase 1: protótipo DLC na Signet (SATUSD + SATEUR, oráculo único, rolagem manual) |
| [prototype/WP1_ENVIRONMENT.md](prototype/WP1_ENVIRONMENT.md) | Estado do ambiente do WP1 (nó Signet, carteiras, faucet) |
| [prototype/sfd-vault/](prototype/sfd-vault/) | Crate de cofres do WP2/WP5: termos, grade de CETs de 301, chaves MuSig2, assinaturas adaptadoras, construtor de CETs, construtor do PSBT de financiamento, transação de reembolso com timelock, pré-assinatura da grade inteira de CETs sob pontos do oráculo por resultado, verificação do conjunto recebido sem segredos, conclusão de CET até tx pronta para broadcast, construtor/assinador da rolagem do WP6 com aritmética exata de aporte e de saque, verificação da rolagem recebida sem segredos, verificação do PSBT de financiamento recebido sem segredos, sessões bipartidas de co-assinatura da montagem (cada parte assina só com o próprio segredo; agregação sem segredos), codificação de fio/armazenamento da montagem (mensagens de nonces e parciais vinculadas a cofre/papel; conjunto pré-assinado persistido reverificado na leitura), verificação da transação final de financiamento sem segredos (tx acordada re-derivada, cada witness P2WPKH/P2TR verificado sob sighash de compromisso total antes do broadcast), verificação do CET concluído sem segredos (CET acordado re-derivado para o passo atestado, witness verificado sob a chave agregada com tweak antes do broadcast), verificação do reembolso concluído sem segredos (reembolso com timelock acordado re-derivado, witness verificado antes do broadcast — a saída guardada tem portão), portões do par de financiamento (os dois cofres financiados pelas mesmas carteiras: nenhum UTXO gasto pelas duas pernas, nenhuma perna encadeada, conferido nos estágios PSBT e finalizado), portão do par de montagens (as duas montagens pré-assinadas julgadas juntas: um oráculo, um nonce do oráculo novo por cofre — um nonce compartilhado recuperaria a chave do oráculo na liquidação — e outpoints de financiamento distintos, conferido antes de qualquer broadcast de financiamento), autoconsistência dos termos (cada construtor, assinador e portão re-deriva colateral, maturidade e id do cofre dos campos definidores — termos editados à mão não inflam mais o colateral que o HP fica na liquidação), portão do par de pubnonces (os quatro conjuntos de nonces MuSig2 da rodada 1 julgados juntos antes de qualquer sessão assinar — um nonce secreto assinando os dois cofres vazaria a chave secreta daquela parte), portão de identidade do par WP5 (cada portão de par exige um cofre SATUSD e um SATEUR nomeando as mesmas chaves de usuário e HP — dois cofres em dólar, ou uma perna nomeando um HP estranho, não passam mais como o par do WP5), portão do par de rolagens (as duas rolagens do WP6 julgadas juntas antes de qualquer broadcast: nenhum UTXO de aporte ou pagamento de CET gasto pelas duas pernas, nenhuma perna encadeada na irmã — um aporte compartilhado não deixa mais o outro cofre sem rolar), portões dos pares concluídos (os dois CETs concluídos e os dois reembolsos concluídos julgados juntos antes de qualquer broadcast: nenhum outpoint de financiamento gasto pelas duas pernas, nenhuma perna encadeada na irmã — um outpoint compartilhado não deixa mais o outro cofre travado enquanto o par parece ter saído), portões do par financiamento+montagem (transações de financiamento e saídas pré-assinadas julgadas juntas: cada montagem precisa gastar a saída 0 da transação de financiamento da própria perna — uma grade pré-assinada contra a saída de financiamento do cofre irmão não trava mais o colateral sem saída do protocolo, conferido nos estágios PSBT e finalizado), portão do par CET concluído+rolagem (liquidação e rolagens julgadas juntas: cada rolagem precisa gastar o CET concluído da própria perna — mesmo cofre, passo, taxa de CET, txid exato — então rolagens nomeando o CET uma da outra não falham mais no consenso depois da liquidação com o par sem rolar), portão do par rolagem assinada+montagem reaberta (rolagens e as saídas pré-assinadas dos cofres reabertos julgadas juntas: cada montagem reaberta precisa gastar a saída 0 da transação de rolagem da própria perna — uma grade reaberta pré-assinada contra a saída da rolagem irmã não trava mais o colateral rolado sem saída do protocolo), portão de frescor do nonce do oráculo entre gerações (um cofre reaberto reanunciando o nonce do oráculo da geração liquidada não recupera mais a chave do oráculo na própria liquidação — os pontos de nonce de todas as gerações anteriores são recusados), portão de frescor dos pubnonces das partes entre gerações (um conjunto de nonces MuSig2 da rodada 1 da geração liquidada repetido na montagem reaberta não vaza mais a chave secreta daquela parte — os nonces da rodada 1 de todas as gerações anteriores são recusados antes de qualquer sessão reaberta assinar), portões de frescor do nonce do oráculo na abertura de par novo (um par novinho aberto depois que o anterior liquidou sem rolar não reanuncia mais o nonce do oráculo do cofre liquidado para recuperar a chave do oráculo na liquidação — os pontos de nonce de todas as gerações anteriores são recusados nos estágios de montagem, PSBT e pré-broadcast), portão de maturidade do locktime do reembolso (o locktime do reembolso precisa ser um timestamp Unix estritamente depois da maturidade — um locktime cedo ou em altura já passada não torna mais o reembolso transmissível desde o financiamento para a parte perdedora desfazer pelo valor de face), portão contra cofre reaberto retrodatado (uma rolagem não reabre mais o cofre antes de o cofre liquidado existir — nem, dentro da banda de +-30%, antes da maturidade — então um locktime de reembolso reaberto décadas no passado não torna mais o reembolso transmissível no momento em que a rolagem confirma), portão de teto do locktime do reembolso (o locktime do reembolso também precisa ficar dentro de um ciclo do cofre depois da maturidade — um locktime daqui a anos não trava mais os dois colaterais muito além do prazo do reembolso se o oráculo silenciar) (97 testes Rust, 2026-12-14) |
| [prototype/oracle/](prototype/oracle/) | Atestação de oráculo único do WP3: TWAP de 1 hora BTC/USD + EUR/USD (BCE + feeds ao vivo), BTC/EUR derivado, parada por divergência de 0,5%, anúncio DLC + revelação de atestação por resultado com registro de uma revelação por nonce, leituras de feed limitadas, sem redirect e fixadas na praça pedida, recuperação da atestação a partir do registro da queima após perda da saída, escritas exclusivas de chave/evidência (39 testes, primeira rodada ao vivo 2026-12-11) |
| [prototype/cli.py](prototype/cli.py) | Driver do ciclo de vida + livro-razão encadeado por hash + visão da cadeia somente-leitura do WP4: pin-oracle/mint/status/chain-status/settle/roll/cross-check, mint atestado + contabilidade de taxas, só dry-run até as moedas da faucet financiarem o WP5 (32 testes, 2026-12-12) |
| [prototype/README.md](prototype/README.md) | Estado do protótipo e números |
| [scripts/check_signet_env.py](scripts/check_signet_env.py) | Checagem de ambiente do WP1 (`--self-test` incluído) |
| [LICENSE](LICENSE) | MIT |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Como contribuir |
| [SECURITY.md](SECURITY.md) | Como reportar vulnerabilidades |

## Decisões

- **Nome / tickers:** confirmado — Satoshi Forex DEX (SFD); tokens SATX; SATUSD substitui SATD.
- **Rollup:** decidido em 15/12/2026 por delegação técnica (reversível pelo dono do projeto) — Citrea como alvo da Fase 2, Alpen Strata como reserva, BitVM2 próprio rejeitado; ver [DECISIONS.md](DECISIONS.md).
- **BULL2:** decidido em 15/12/2026 — token negociável, um por moeda, a partir da implantação do rollup na Fase 2; a Fase 1 continua só contabilidade.
- **Atraso do oráculo:** decidido em 15/12/2026 — TWAP de 15 minutos quando o movimento de 1 hora passa de 20%, disjuntor lido hora contra hora; a Fase 1 mantém o TWAP de 1 hora.
- **Ordem de lançamento:** SATUSD + SATEUR primeiro, SATBRL em segundo (proposta). Projeto do SATBRL concluído em dez. de 2026 (WHITEPAPER.pt-BR.md §3.5: preço de liquidação pela PTAX, matemática do cofre, prova de custo a USD/BRL 5,68). Projeto do SATJPY concluído em dez. de 2026 (WHITEPAPER.pt-BR.md §3.6: liquidação pelo fix WMR das 16h de Londres, matemática do cofre, prova de custo a USD/JPY 160,65) — o teste de esforço honesto, já que o banco é mais barato nele. Projeto do SATGBP concluído em dez. de 2026 (WHITEPAPER.pt-BR.md §3.7: liquidação pela taxa diária à vista do Banco da Inglaterra, matemática do cofre a BTC/GBP 36.538,46 no nível ao vivo do BTC de US$ 47.500, prova de custo a GBP/USD 1,30) — a primeira seção precificada ao BTC ao vivo, não à base de projeto de US$ 90.000. Projeto do SATCHF concluído em dez. de 2026 (WHITEPAPER.pt-BR.md §3.8: liquidação pelas taxas das 11h do SNB a partir do BFIX da Bloomberg, matemática do cofre a BTC/CHF 40.660 no nível ao vivo do BTC de US$ 47.500, prova de custo a USD/CHF 0,856) — a moeda que um dia moveu ~30% em um dia (remoção do piso em 15 de janeiro de 2015), o teste de esforço honesto da banda de rolagem de ±30%. Projeto do SATAUD concluído em dez. de 2026 (WHITEPAPER.pt-BR.md §3.9: liquidação pelas taxas de câmbio diárias do RBA (16h de Sydney, tabela F11.1), matemática do cofre a BTC/AUD 72.232,36 no nível ao vivo do BTC de US$ 47.500, prova de custo a AUD/USD 0,6576) — a primeira seção precificada no fundo da sua própria faixa de 30 dias, caindo 5% em um mês enquanto o RBA mantinha a taxa básica na máxima em 18 anos de 4,85%. Projeto do SATCAD concluído em dez. de 2026 (WHITEPAPER.pt-BR.md §3.10: liquidação pela taxa de câmbio diária do Banco do Canadá (média diária, média aparada das cotações da LSEG das 8h às 16h (horário do leste), publicada até as 16h30 (horário do leste)), matemática do cofre a BTC/CAD 67.716,00 no nível ao vivo do BTC de US$ 47.500, prova de custo a USD/CAD 1,4256, economia de +C$ 477,87 ≈ US$ 335,21, a terceira maior do documento) — a primeira seção cujo preço de liquidação é uma média diária em vez de um fix de um instante, e o mês mais calmo do documento (faixa de 30 dias de −1,06% a +0,90%). Projeto do SATNZD concluído em dez. de 2026 (WHITEPAPER.pt-BR.md §3.11: liquidação pela tabela B1 do Reserve Bank of New Zealand (fix das 14h da WM/LSEG, publicada por volta das 15h no horário da Nova Zelândia), matemática do cofre a BTC/NZD 87.946,68 no nível ao vivo do BTC de US$ 47.500, prova de custo a NZD/USD 0,5401 (banco NZ$ 18.200,33 vs AMM NZ$ 18.505,83 — economia de +NZ$ 305,50, cerca de US$ 165,00, a sétima maior do documento) — a primeira seção precificada na sua própria mínima de 52 semanas, 0,74% acima da mínima do ano, e a última do conjunto do G10 projetada antes de SEK e NOK. Projeto do SATSEK concluído em dez. de 2026 (WHITEPAPER.pt-BR.md §3.12: liquidação pela taxa do Riksbank/BCE (concertação diária do BCE por volta das 14:10 (horário da Europa Central), publicada pelo Riksbank às 16:15), matemática do cofre a BTC/SEK 491.881,50 no nível ao vivo do BTC de US$ 47.500, prova de custo a USD/SEK 10,3554 (banco kr 102.664,00 vs AMM kr 103.502,22 — economia de +kr 838,22, cerca de US$ 80,95, a oitava maior do documento) — a primeira seção liquidada por uma taxa que o seu próprio banco central não produz, e a faixa de 30 dias mais larga do documento até então (−5,73% a +0,80%). Projeto do SATNOK concluído em dezembro de 2026 (WHITEPAPER.pt-BR.md §3.13: liquidação pela taxa do Norges Bank (taxas médias diárias baseadas nas taxas de mercado por volta das 14:15 (horário da Europa Central), publicadas por volta das 16:00 (horário da Europa Central) — o próprio valor em USD derivado da concertação do BCE, EUR/NOK / EUR/USD), matemática do cofre a BTC/NOK 468.407,00 no nível ao vivo do BTC de US$ 47.500, prova de custo a USD/NOK 9,8612 (banco kr 98.340,00 vs AMM kr 98.562,69 — economia de +kr 222,69, cerca de US$ 22,58, a menor do documento) — a primeira seção em que o banco supera a melhor rota fintech (a margem de 0,28% do DNB é mais fina que a taxa de 0,39% da Wise), e a última do conjunto do G10: as dez moedas do G10 agora estão projetadas. Projeto do SATMXN concluído em dezembro de 2026 (WHITEPAPER.pt-BR.md §3.14: liquidação pelo FIX do Banxico (média das cotações atacadistas para liquidação em 48 horas — o FIX determinado em 9 de dezembro é 19,7590, mas liquida obrigações em 11 de dezembro, o fix mais lento do documento), matemática do cofre a BTC/MXN 974.951,15 no fechamento do BTC de 9 de dezembro de US$ 49.342,13, prova de custo a USD/MXN 19,7590 (banco Mex$ 189.100,00 vs AMM Mex$ 197.491,21 — economia de +Mex$ 8.391,21, cerca de US$ 424,68, a segunda maior do documento) — a primeira seção precificada pelo fechamento do dia, e a faixa de 30 dias mais larga do documento (−6,78% a +0,47%). Checagem cruzada independente de dezembro de 2026 (`scripts/audit_currency_math.py`, Decimal, sem código compartilhado com o `simulate.py`): 167 verificações nas §§3.5–3.14, 0 falhas.
- **Projeto do AMM:** decidido por o responsável pelo projeto em 07/12/2026 — híbrido: liquidez concentrada recentrada no oráculo como rota principal, stableswap estilo Curve como retaguarda, cunhagem/resgate como último recurso (disputa em WHITEPAPER.pt-BR.md §4.5).

## Aviso legal

Isto é um documento de projeto, não uma oferta de investimento nem
consultoria financeira, jurídica ou tributária. Os tokens SATX não existem
como tokens implantados. O projeto não foi auditado. Os números são
simulações sob premissas declaradas, incluindo taxas de câmbio ilustrativas
(EUR/USD 1,08, USD/BRL 5,40) que não são cotações ao vivo — não são
garantias. Nunca envie fundos para nenhum endereço que afirme ser SATX.
