# Cotação v2 de cauda do roteador e os parâmetros de funding (2026-12-17)

[English](router-tail-quote-v2-and-funding-parameters-2026-12-17.md)

Dois conselhos curtos, critérios fixados antes de contar, os
dois construídos no mesmo dia. Só emulação: desenho, motor e
simulações, não um produto; sem fundos reais, sem mainnet. O
integrador numera a seção do DECISIONS.md; este registro é o
texto da decisão.

## 1. A reserva do roteador e as caudas (resto 5 do C8)

O defeito: a versão 1 da cotação precificava só a grade e
recusava todo preço de resgate fora da faixa como "nenhuma CET
existe" — falso desde que a seção 37 do DECISIONS.md anunciou
as caudas 301/302, e preso ao diário, porque uma entrada de
AMM registra a recusa da reserva que ela venceu e o replay a
re-cota. Acima do teto o engine já resgatava a cauda 302; só o
roteador fingia que a saída não existia, então um detentor numa
alta tinha a pool ou nada roteado.

Critérios: (1) uma cotação é exatamente o que a execução
aplica; (2) nenhum preço, passo ou versão fornecido por quem
chama; (3) diários velhos repetem byte a byte, versões
desconhecidas ou adulteradas falham fechado; (4) nada a ganhar
moendo ou subornando a fronteira; (5) a obrigação de seguro
nunca é contornada; (6) preço e risco nomeados, nunca
implícitos.

Formas contadas. **(A) Trocar em silêncio para
`outcome_for_price`, as duas caudas.** Rejeitada: mente duas
vezes. A cauda 301 não é um resgate do engine — `gap_settle` é
essa saída (cofre inteiro, sem taxa de resgate, a obrigação de
seguro derivada lá) — então a cotação precificaria um resgate
que a execução recusa, ou, forçada, cobraria a taxa dispensada
e pularia a obrigação; e toda entrada de AMM anterior às
caudas cuja reserva recusou fora da faixa re-cotaria diferente
e pararia de carregar. **(B) Uma versão de estado nova, diários
velhos recusados.** Rejeitada: a forma do estado não mudou, e
recusar história honesta para adicionar uma rota é destruição
sem ameaça. **(C) Cotação versionada v2, escolhida.** Entradas
novas carregam `quote_version: 2` mais o resultado explícito da
reserva (passo da CET, `grid` ou `tail_above_cap_302`, preço de
fronteira) ao lado das rodadas registradas; ausência é a versão
1, repetida sob as regras velhas com a recusa byte a byte; uma
versão guardada que não é 2 — inclusive um 1 afirmado, que
nenhum roteador vivo escreveu — ou campos v2 que não recomputam
falham fechado. A versão é do código, nunca entrada de quem
chama: `quote()`/`swap()` não expõem versão, passo nem preço,
então não há rebaixamento para comprar.

O que a v2 precifica. Estritamente acima do preço do passo 300,
a cauda 302 exatamente na divisão do teto que o engine resgata,
a regra única de taxa (10 pb, `redeem_fee_for_outcome`),
estabilidade e financiabilidade inalteradas. `cet_price_cents`
numa cauda é a **fronteira**, nomeada em campo próprio, nunca um
preço que o oráculo atestou; o preço atestado fica na cotação e
na rodada. O risco, dito: o produto para de se mover no teto,
então acima dele o usuário ganha além do valor de face na moeda
de entrada (seção 37: 125% do face a +150%) e o ganho do HP é
limitado. O roteador não precifica compensação por isso — um HP
precifica isso no funding — e a sobra continua avaliada pela
rodada de cunhagem, não pela de resgate. Uma rota de cauda ainda
precisa ser financiável e atingir o mínimo de quem chama; as
duas rodadas ainda passam pela prévia de registro (assinatura,
nível, frescor), registram uma vez e precisam ser distintas.

Nada para moer ou subornar, medido: na fixture em USD (P0 de
9.100.000 centavos) o centavo do teto, teto+1, 1,5x o teto e 5x
o teto pagam os idênticos 5.494.505 / 16.483.515 sats, taxa
5.494, líquido 5.489.011 — empurrar uma impressão através do
teto, ou comprar rodadas assinadas por um preço mais alto acima
do teto, muda o produto em exatamente 0 sats. O suborno que o
penhasco do reembolso pagava (seção 37) não é reintroduzido na
camada de roteamento. O que fica, declarado: comprar rodadas da
perna de cunhagem dentro da janela de frescor é o limite
pré-existente do roteador, inalterado; o centro da AMM ainda
pode estar velho contra uma alta, e é para isso que serve o
mínimo de quem chama.

Cauda 301, coerentemente: recusada pelo nome antes do registro
— "resultado de cauda 301; o roteador não resgata a 301 —
gap_settle é essa saída (cofre inteiro, sem taxa de resgate, a
obrigação de seguro derivada lá), depois reabra em termos novos"
— e o teste prova que a mesma rodada não queimada então liquida
o gap no engine. Rotear uma liquidação de gap mais o saque dela
para uma cunhagem nova seria um mecanismo novo, com contabilidade
própria da obrigação, não uma mudança de cotação; não é
contrabandeado aqui, e a 301 não é um resto que esta fatia afirma
ter roteado.

Ligação: o keeper composto re-cota uma troca guardada sob a
versão da entrada do roteador ligada (uma reserva recusada não
tem entrada de roteador e a reserva dela cotou, o que a versão 1
só fazia na faixa — idêntico sob a v2); o roteador fracionário
herda a v2 pela cotação/troca públicas; execução e replay agora
amarram o `cet_step`, a fronteira e o preço atestado do resgate
do engine à cotação, então uma perna que liquida outro resultado
que não o cotado recusa. `scripts/verify_router_properties.py`
foi movido com a especificação: a única recusa de CET que resta é
a 301, e a checagem de fronteira afirma a divisão plana.

## 2. Funding: duas quantidades, uma fonte de verdade

A discordância (registro das varreduras, seção 7):
`spec/params.json` e o R4 do RISKS.md carregavam 1–8% ao ano,
padrão 3%; as seções 21–22 do DECISIONS.md substituíram isso por
uma curva com dobra até um teto duro de 12% e a seção 34 a ligou;
insurance.py limita uma taxa de governança a 800 pb; e o
docs-sync *exigia* a agulha velha, segurando o parâmetro vencido
no lugar.

Critérios: (1) nenhuma economia nova e nenhum número novo; (2)
todo parâmetro nomeado mapeia para uma constante de código e um
caminho; (3) segurança de replay e falsificação inalterada; (4)
uma entrada indexada por quantidade, substituído rotulado; (5) o
verificador fixa o parâmetro atual; (6) o pior caso do detentor é
o impresso.

Formas. **(A) Só 12%, apagar 100/800.** Rejeitada como falsa: o
keeper composto não tem registro com caução e ainda cobra uma
taxa explícita de governança, e 800 pb é um limite vivo de
falsificação no replay. **(B) Manter 1–8% como atual, curva como
direção da Fase 2.** Rejeitada como falsa do outro lado: a seção
34 ligou a curva, e o R4 subestimava o pior caso do detentor em
metade de novo (8% impresso, 12% cobrado). **(C) Nomear duas
quantidades, escolhida:**

- **A curva de funding é a taxa** no motor ligado: 300 pb ao ano
  sobre o nocional até 80% de utilização de HP com caução por
  moeda e classe, linear até um **teto duro de 1.200 pb** a 100%,
  a cunhagem pausando além disso, piso de 20% ao fundo / resto ao
  HP. Não há **piso de 1%**: o mínimo da curva é 300 pb, mais alto
  que o piso da faixa velha — um custo declarado das seções
  21–22, não suavizado aqui — e 3% é o nó de base, não um padrão
  escolhível.
- **O limite de acúmulo de governança de [100, 800] pb** é o
  caminho legado: a taxa explícita de quem chama/governança dos
  keepers de seguro e composto, padrão 300, e o limite de
  falsificação dela no replay, deliberadamente nunca alargado
  para 1.200 (985 pb, que a curva cobra legitimamente a 9.523 pb
  de utilização, ainda recusa lá). No motor ligado o acúmulo
  legado depois de um acúmulo de funding tem tempo zero e não
  cobra nada, então os dois nunca cobram em dobro; a emulação
  composta isolada ainda cobra a taxa explícita e não deve ser
  citada como funding por utilização. Isso é um limite de ligação
  nomeado do keeper composto, não uma discordância de parâmetro.

Movidos juntos, um commit: `spec/params.json` (entradas da curva
e da governança, faixa velha sob `superseded`), os dois
whitepapers, o R4 do RISKS.md nas duas línguas (12% é o pior
caso), a agulha do docs-sync (agora construída dos params, a
faixa velha listada só como frase vencida a manter fora), e os
cabeçalhos vencidos do código — inclusive um
`ENABLED_BY_DEFAULT = False` vestigial que nada lia enquanto a
curva estava ligada, e constantes duplicadas da faixa em
`funding_curve.py`, os dois removidos. Registros datados
(conselhos, auditorias, história de fatias do PHASE1, o cabeçalho
de cenário do ABM) mantêm os números datados deles; história não
se edita no lugar. `test_funding_parameters_ssot.py` fixa params,
curva, limite e documentos normativos uns aos outros.

Limites honestos: nenhum parâmetro aqui encontrou um HP real;
utilização é estado de registro num só processo; a taxa de
governança do keeper composto continua entrada de quem chama
dentro do limite dela; e se base de 3% / teto de 12% passa num
mercado real é exatamente o portão de reabertura que as seções
21–22 já nomearam.
