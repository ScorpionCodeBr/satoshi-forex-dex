# C6 — aceitação do zero, só o manual (2026-12-17)

[English](ACCEPTANCE_C6.md) · [Manual](MANUAL.pt-BR.md) ·
[Régua v1.0](V1_RULER.pt-BR.md)

A fatia C6 executada como escrita: clone limpo, só `README.md` /
`MANUAL.md` (e as seções do runbook que o manual aponta), trilhas na
ordem do manual, comandos copiados como escritos. Defeitos reais
foram achados, corrigidos com regressões e reverificados. Este
relatório é a evidência; não reivindica nada sobre peg, liquidez,
adoção ou mainnet. Desenho, motor e simulações — não um produto.

## Árvore e ambiente

- Commit testado: `4b92ccc` (= `origin/main` no início; árvore
  limpa, `target/` do Rust e `__pycache__` removidos antes, então a
  build do cargo foi genuinamente limpa). As correções vêm por cima.
- Linux x86_64, máquina compartilhada (outro trabalho rodava;
  durações são medidas, não benchmarks). Python 3.12.3, cargo/rustc
  1.100.1, Bitcoin Core v32.1.0 — exatamente as versões de referência
  do manual.
- `cargo`/`bitcoind` estavam instalados mas fora do `PATH` padrão; o
  manual os exige no `PATH` nas trilhas B/C, então é passo de
  ambiente, não defeito. O cache do cargo estava aquecido e o
  `--offline` funcionou; o manual já diz que cache frio precisa de
  uma busca. `TMPDIR` em disco folgado, como o manual manda.

## O que rodou, com números reais

| Trilha | Comando (como documentado) | Resultado |
|---|---|---|
| A | `python3 simulate.py` | exit 0, 2 s |
| A | `python3 scripts/check_docs_sync.py` | exit 0, 106 checagens, 0 falhas (antes das regressões da C6) |
| A | `python3 -m unittest discover -s tests` | 93 testes, OK, 5,7 s |
| B | `python3 scripts/audit_currency_math.py` | 167 checagens passaram, 0 falharam |
| B | `(cd prototype && cargo test --offline)` | exit 0, 665 s de build limpa; 130 + 1 testes passaram, 0 falharam |
| B | `SFD_REQUIRE_WP5_BIN=1 python3 -m unittest discover -s prototype/tests` | **FALHOU como documentado: 1.096 testes, 1 falha, 24 pulados, 431 s** — defeito 1 abaixo |
| B | `python3 -m unittest discover -s prototype/oracle/tests` | 483 testes, OK, 712 s |
| B | testes da raiz + docs-sync de novo | 93 OK; 106/106 |
| B corrigida | `(cd prototype && cargo build --offline --bin wp5_setup)` e depois o módulo WP5 com o portão ligado | build exit 0 (5 s); **38 testes OK, 263 s, 0 pulados** — as 24 idas e voltas e o portão rodaram |
| C | `python3 prototype/regtest/rehearse_wp5.py` | exit 0, 122 s, **todas as 49 checagens passaram** (segredo de passo errado rejeitado pelo consenso, refund 119.900/119.900, roll com top-up 342.856, saque 54.986, piso 222.022) — consenso regtest local, moedas grátis, relógio móvel |
| 4.5 | ledger de ensaio pela seção 4 do runbook | **não executável como escrito** — defeito 2; replay corrigido verificado: EUR 240.588 sats/lado, USD 224.165 sats/lado, ambos liquidados no passo CET 103 (líquido do usuário 236.796 / 220.633 sats), cross-check 0 bps dentro de 50 |

Aritmética honesta da suíte do protótipo: 1.096 testes na execução
documentada com 1 falha de portão + 24 pulados, depois o módulo WP5
de 38 testes verde com 0 pulados após a correção da build. Os 1.096
não foram reexecutados como bloco único depois da correção de doc
(os outros 1.071 tinham acabado de passar sem mudança; nenhum código
que eles cobrem mudou). A suíte completa do integrador é a evidência
final em bloco.

## Defeitos achados e corrigidos

1. **A suíte documentada falhava no próprio portão (crítico para um
   leitor novo).** Manual e runbook diziam que a linha de testes do
   cargo "também constrói" o `wp5_setup`. Numa árvore limpa ela não
   deixa `target/debug/wp5_setup`, então a linha seguinte falhou alto
   (o portão fez o trabalho dele) e 24 idas e voltas foram puladas.
   Correção: linha explícita
   `(cd prototype && cargo build --offline --bin wp5_setup)` nos dois
   manuais e nos dois runbooks; regressão de docs-sync a exige nos
   quatro (8 checagens novas falharam antes das correções, 114/114
   passam depois).
2. **Ledger de ensaio sem exemplo executável.** Só placeholders; uma
   rodada gravada é recusada como velha sem `--now` (medido:
   "twap_end is 225226s old"); o `cross-check` recusa sem um cofre
   USD **e** um EUR fechados (a sequência só-EUR documentada falha
   nele); liquidar-e-depois-rolar o mesmo cofre e roll não vencido
   são recusados, sem isso estar dito. Correção: seção 4.1 do
   runbook, replay histórico rotulado das rodadas já na árvore,
   chaves públicas só de teste, números medidos, recusa do roll
   explicada. Travado pelo docs-sync.
3. **Status velho no diagrama do manual:** "roll no driver aberto"
   depois de A8/A13 fecharem em regtest. Corrigido EN/PT-BR, com
   regressão.
4. **Saída velha do script regtest:** "WP5/WP6 on Signet still need
   faucet coins" depois de o WP5 rodar na Signet em 2026-12-15.
   Corrigida para nomear o bloco 335268 e a observação datada de
   2026-12-22.
5. **Sem orçamento de tempo:** a trilha B levou ~33 minutos medidos
   numa máquina compartilhada; o manual só dizia que demora.
   Durações medidas adicionadas.

Nenhum defeito de motor foi achado: toda suíte que rodou passou em
força total, nenhuma asserção foi enfraquecida, e as recusas acima
são código correto com bordas não documentadas.

## Não executado, e por quê

- **Trilha D (operador Signet):** não repetida. Precisa de moedas de
  teste de faucet, APIs públicas corroboradas e tempo de calendário
  (o roll WP6 vence em 2026-12-22); repeti-la é procedimento de
  operador, e o próprio manual diz isso. A C6 não a reivindica.
- **Ensaios regtest irmãos** (SATBRL, keeper, threshold, fee-market):
  o manual os apresenta como leitura opcional com documentos
  próprios, não como passos da trilha C; não rodados aqui.
- **Cache frio do cargo / outras plataformas:** o cache estava
  aquecido; só o ambiente Linux de referência é reivindicado, como
  no manual.
- **O passo do clone em si:** a cópia já estava em `origin/main`; o
  `git clone` da URL pública não foi reexecutado.

## Veredito

**A C6 fecha**: as trilhas A, B (após a linha de build corrigida), C
e o ledger de ensaio (após o replay corrigido) foram executadas de
uma árvore limpa seguindo só o manual, defeitos corrigidos com
regressões e reverificados, partes não executadas nomeadas acima. **A
C4 pode fechar com ela**, pois a linha dela na régua dizia que restava
só a C6. Os totais de porcentagem ficam deliberadamente com o
integrador; esta fatia muda só as linhas C4/C6. O rótulo honesto
fica: desenho/motor/simulações na régua fechada, NÃO um produto —
adoção zero, sem liquidez viva, estabilidade/peg reais não provados,
mainnet só com decisão expressa nova do autor.
