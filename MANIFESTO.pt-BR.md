# Manifesto Satoshi Forex DEX

**Dinheiro é uma linguagem. Nenhum governo, banco ou corretora deveria ser dono do dicionário.**

*Versão 0.1 — 7 de dezembro de 2026. Versão em inglês: [MANIFESTO.md](MANIFESTO.md).*

---

## 1. Toda fiat pode ser dinheiro livre

O Satoshi Dollar provou uma coisa: um dólar não precisa de um banco para
existir. O bitcoin pode carregá-lo — travado num contrato no próprio
Bitcoin, liberado só por um preço público, sem nenhum custodiante com as
chaves.

Se isso é verdade para o dólar, é verdade para **toda moeda fiat**.

O euro. O real. O iene. A libra. O rand. O peso. A rúpia. Qualquer moeda
que as pessoas realmente usam para viver, trabalhar, comerciar e poupar
pode existir como um token lastreado em bitcoin — **SATX, onde X é a
moeda**: SATUSD, SATEUR, SATBRL, SATJPY, SATGBP, SATCHF, SATCNY, SATMXN,
SATZAR, e qualquer outra, com as mesmas regras, o mesmo colateral, o
mesmo código.

Nenhuma confiança nova é inventada por moeda. O cofre é o mesmo. A
matemática é a mesma. Só o preço de referência muda.

## 2. O maior mercado da Terra é fechado para a maioria da humanidade

O câmbio movimenta **US$ 9,6 trilhões por dia** (Pesquisa Trienal do BIS,
abril de 2025) — cerca de **US$ 3,5 quatrilhões por ano**, aproximadamente
30 vezes o PIB mundial. É o maior mercado financeiro já construído.

E, ainda assim, para uma pessoa comum, ele é:

- **Fechado nos fins de semana.** Fecha na sexta à noite e reabre no
  domingo à noite. Os preços saltam. Os spreads alargam. Uma guerra, uma
  eleição ou uma crise não espera segunda-feira.
- **Fechado para os pequenos.** Um banco dá a uma empresa um spread de
  0,1% e a um trabalhador um spread de 3% pelo mesmo negócio, mais taxas,
  mais **3,5% de IOF** em compras no exterior no Brasil (Decreto
  12.499/2025), mais tarifa de remessa, mais 1 a 5 dias de espera.
- **Fechado sem um banco.** Sem conta, sem negócio. Sem permissão, sem
  hedge. Um freelancer em Goiânia, um exportador em Nairóbi, uma família
  que recebe remessas em Manila — todos pagam o pedágio ou ficam de fora.
- **Liquidado na confiança.** Um negócio fechado hoje só liquida em dois
  dias, por bancos correspondentes, com risco Herstatt: um lado paga, o
  outro pode nunca entregar.

Um mercado desse tamanho não deveria ser um clube privado com horário
de funcionamento.

## 3. O que construímos em vez disso: um Forex DEX sobre Bitcoin

**Satoshi Forex DEX (SFD)** é um mercado de câmbio que nunca fecha, não tem
corretor no meio e liquida em segundos:

1. **Qualquer fiat, um só colateral.** Cada token SATX é 1 unidade da
   moeda X, lastreado por bitcoin travado num cofre DLC no Bitcoin L1.
   Cunhe SATEUR, cunhe SATBRL, cunhe SATJPY — mesmo cofre, mesma trava
   Taproot 2-de-2, mesmo oráculo 5-de-7.
2. **Troca direta, em um passo.** SATEUR → SATUSD → SATBRL, ou SATEUR →
   SATBRL direto, pela taxa de câmbio de referência do oráculo. Sem
   desvio forçado pelo dólar, sem spread duplo.
3. **24/7/365.** O Bitcoin não fecha. O rollup não fecha. Sábado às
   3h da manhã é horário de negociação.
4. **Liquidação atômica.** Os dois lados de uma troca se completam na
   mesma transação, ou nenhum se completa. Não há janela de dois dias
   em que a contraparte pode falhar.
5. **Autocustódia.** Seu SATX está na sua carteira. Nenhum banco pode
   congelá-lo, nenhuma corretora pode travar sua conta, nenhum Estado
   pode desbancarizá-lo no nível do protocolo. O resgate é sempre em
   bitcoin, nunca numa promessa de banco.
6. **Sem spread extraído por intermediário.** O protocolo cobra 0,05%
   por troca e 0,10% por cunhagem/resgate. Não há spread de banco, não
   há alargamento de fim de semana, e não há IOF cobrado na troca
   on-chain em si. O que a sua jurisdição tributa quando você converte
   para fiat num banco é uma questão entre você e a sua lei tributária
   — o protocolo não cobra isso, e este manifesto não é consultoria
   tributária.
7. **Programável.** Um contrato a termo é código: trave a taxa EUR/BRL
   de hoje para 90 dias, com liquidação automática. Um salário pode ser
   pago na moeda em que o trabalhador vive. Uma remessa pode ser uma
   única troca, não uma cadeia de correspondentes.

## 4. Princípios

1. **Bitcoin é o ativo de liquidação, não uma cópia embrulhada.** O BTC
   nunca sai do Bitcoin L1. Sem wBTC, sem federação de ponte, sem
   custodiante.
2. **Uma regra para toda moeda.** Um real não é um dólar de segunda
   classe. O SATBRL tem o mesmo cofre, o mesmo limite de oráculo, o
   mesmo fundo de seguro e a mesma garantia de resgate que o SATUSD.
3. **Nenhuma governança pode mudar o peg.** Os parâmetros são fixos na
   implantação. Nenhum voto pode cunhar SATX sem lastro, congelar
   resgates ou socorrer um cofre ruim.
4. **O resgate nunca fecha.** A cunhagem pode pausar se a liquidez de
   hedge secar. O resgate fica aberto. Um token que você não pode
   resgatar não é dinheiro.
5. **A falha é transparente.** Se um fundo de seguro se esgotar num
   crash com gap, o desconto é proporcional, público e declarado
   antecipadamente. Sem socorro escondido, sem promessa além da
   matemática.
6. **Negócios pequenos contam.** Uma remessa de US$ 50 e um hedge de
   US$ 5 milhões pagam a mesma taxa percentual. O mercado não é
   precificado por tamanho.
7. **Aberto para construir em cima.** O paper, a simulação e o código
   são públicos. Qualquer um pode conferir a matemática, rodar a
   simulação e propor um oráculo, um rollup ou uma taxa melhor.
8. **Não fingimos ser sem confiança.** Um preço fiat é um dado externo.
   O conjunto de oráculos é a confiança residual, minimizada para 5 de
   7 signatários independentes e declarada abertamente. Quem afirma um
   peg fiat com confiança zero está vendendo alguma coisa.

## 5. Por que agora

Três fatos convergiram:

- **O Bitcoin finalmente tem as primitivas.** DLCs Taproot, assinaturas
  de limite FROST, rollups ZK ancorados no Bitcoin e saídas forçadas
  BitVM2 não existiam juntos há cinco anos. Hoje existem.
- **O mercado de câmbio continua crescendo e excluindo.** O giro subiu
  28% em três anos (US$ 7,5 trilhões em 2022 → US$ 9,6 trilhões em
  2025), as moedas de mercados emergentes bateram um recorde de 29% —
  e os spreads de varejo e o fechamento de fim de semana não melhoraram
  em nada.
- **As alternativas são permissionadas.** A plataforma de câmbio de um emissor de stablecoin fiat (2026)
  coloca o câmbio on-chain, mas para instituições aprovadas, numa chain
  de empresa, com stablecoins de reserva fiat que um emissor pode
  congelar. Um protocolo de ativos sintéticos provou que o câmbio on-chain funciona, mas com
  colateral cripto volátil e pool de dívida. Nenhuma é lastreada em
  bitcoin, sem permissão e com autocustódia ao mesmo tempo. Essa lacuna
  é o projeto.

## 6. O que isto não é

- **Não é um banco.** Não há conta, depósito ou reserva fiat.
- **Não é uma promessa de evadir a lei.** Manter e trocar tokens
  on-chain não apaga obrigações tributárias ou de reporte onde você
  mora. Construímos um mercado neutro; como você o usa sob a sua lei
  é sua responsabilidade.
- **Não está no ar.** Não há token implantado, mainnet ou auditoria
  ainda. Este repositório é um manifesto, um paper e uma simulação.
  Não envie fundos para nenhum endereço que afirme ser SATX.
- **Não é um token para enriquecer.** Não há token de governança SFD
  para especular. O valor é o mercado funcionando, não um token subindo.

## 7. O convite

Se você é desenvolvedor, confira a matemática em `WHITEPAPER.md` e
tente quebrá-la. Se você é exportador, importador, freelancer ou uma
família que vive entre duas moedas, diga qual par você precisa primeiro
e o que o banco cobra de você hoje. Se você opera oráculos, provê hedge
ou constrói rollups, o projeto precisa de você — o cofre só é tão forte
quanto seus signatários e sua liquidez.

O dólar foi a prova. Todas as outras moedas são o objetivo.

**Toda fiat, lastreada em bitcoin. Todo par, negociável às 3h da manhã
de um domingo. Todo detentor, seu próprio banco.**

— *ScorpionCodeBr, 7 de dezembro de 2026*
