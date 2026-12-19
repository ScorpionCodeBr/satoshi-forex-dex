# Rodada de rapidez — 2026-12-18 (desenho 0.11.2)

Rapidez de resposta é qualidade (regra permanente do autor,
2026-12-18): cada rodada mede os caminhos principais reais e o
custo hostil onde entram arquivos ou dados de terceiros. Esta é a
primeira medição assim do SFD. Estado inalterado: **37/37 fatias da
v1.0 = 100% do desenho/motor/simulações, ao lado de 40,8% da visão
completa das Fases 0-5. NÃO um produto** — adoção zero, sem
liquidez viva, estabilidade/peg reais não provados, mainnet só com
decisão expressa nova do autor. Nenhuma fatia se moveu; os defeitos
abaixo não falsificaram nenhuma afirmação contada.

**Condições, com honestidade:** máquina compartilhada carregada
(load 1-11 durante as frentes), então cada tempo aqui é um teto
ruidoso, não um benchmark limpo. Os caminhos Rust e regtest não
foram medidos nesta rodada.

## Caminhos principais (superfície do manual, todos exit 0)

| Caminho | Medido |
|---|---|
| Comando da CLI (dominado por import) | ~0,6-1,4 s cada |
| `simulate.py`, completo | 0,8 s |
| `Engine.open_vault` + mint | 149,8 ms/op |
| Grade CET, 303 resultados | 5,88-12,06 ms |
| `cet_for_price` | 0,050 ms/op |
| `verify_payout` | 7,91 s / 243.106 checagens |
| `verify_cap_ladder` | timeout local >120 s, sem progresso nem tempo esperado declarado (fila, abaixo) |

Nenhum ReDoS nem caminho exponencial foi achado; a superfície de
rede é bem limitada (tetos de frame/corpo/prazo já existiam).

## Defeitos achados e corrigidos na 0.11.2

1. **Aninhamento JSON profundo vazava `RecursionError` (classe).**
   O `chainview.py` já recusava; a correção não tinha se propagado.
   Um frame de 60.001 bytes aninhado 10.000 de profundidade cabe
   dentro de `MAX_FRAME` e matava a thread do socket sem log;
   parsers de quarentena quebravam em vez de quarentenar.
   Reproduzido antes de corrigir em `socket_carrier.decode_body`,
   `dkg_transport._parse_payload`, `tier_operator._parse_payload`,
   `lifecycle.strict_json_loads`, `oracle.strict_json_loads` e
   `ptax_feed._strict_decimal_loads` (todos vazavam
   `RecursionError`). Agora toda fronteira JSON com contrato de
   recusa recusa ou quarentena por esse contrato: as seis acima
   mais `dlc._strict_json_loads`, o arquivo de quadro / entrada
   julgada / envelope recebido do transporte antecipado, o arquivo
   de estado do operador (cabeçalho, snapshot, `read_header`) e os
   arquivos de estado, anúncio e candidatos do WP5 (um
   `_json_loads` fail-closed). Internos do próprio snapshot
   checado por MAC e o ponto de entrada de config do operador, que
   não têm contrato de recusa (JSON quebrado já aparece cru ali),
   deliberadamente não foram embrulhados, para nenhum bug interno
   ficar mascarado. As regressões prendem as fronteiras
   diretamente, exceto os braços de envelope recebido e de carga
   de estado, que são o padrão idêntico por leitura.
2. **Auditoria de mints quadrática.** `mint_record_mismatches`
   testava `rolled_from in (None, *seen)`, construindo uma tupla
   de todos os ids vistos por mint. Só a expressão, medida: 5.000
   ids 4,53 s antes contra 0,0036 s depois; 20.000 ids **108,6 s
   contra 0,017 s**. Agora é busca em conjunto; `seen` só guarda
   strings, então um `rolled_from` não-string (lista/dict
   incluídos — não-hasháveis) diverge exatamente como no teste da
   tupla, preso por regressão.
3. **`cli._short` sanitizava antes de truncar** (eco de 5 MB
   ~1.252 ms). O mapa de sanitização é caractere a caractere e
   preserva o comprimento, então truncar antes é idêntico byte a
   byte; a equivalência está presa contra a implementação antiga
   no teste, caracteres de controle e limites de borda incluídos.

## Limites honestos e fila nomeada (não corrigidos aqui, de propósito)

- **Arquivos locais não têm teto de tamanho, e o ledger parseia
  tudo antes de verificar** (carga em `lifecycle.py`): 50.000
  linhas levaram 2,5 s mesmo com a cadeia quebrada na entrada 0.
  Sem teto declarado não é "rápido", é ilimitado. Nenhum teto foi
  pregado nesta rodada: um teto errado quebra um ledger longo
  legítimo, então o desenho de teto/streaming é item nomeado da
  fila de manutenção, gatilho = qualquer ledger ou arquivo de
  operador real se aproximando da dor medida, ou a próxima rodada
  sem fila maior.
- **`Ledger.append` é O(n) por append** (forma de recarga/
  verificação): limite de escala conhecido do ledger de
  laboratório, mesmo item de fila.
- **`verify_cap_ladder` não declara tempo esperado nem imprime
  progresso** (timeout local >120 s em máquina carregada; a grade
  hospedada de properties mediu 14,3 s para 1.613.004 checagens
  em 2026-12-18, então o tempo local aqui é carga, não prova de
  defeito). Item de fila barato: declarar tempo esperado/progresso
  no script sem tocar nas checagens.

Rapidez não foi comprada cortando teste, checagem ou recusa: cada
correção mantém as mesmas saídas e rejeições, com a equivalência ou
o resultado presos por regressão.

## Emenda, 2026-12-18 (desenho 0.11.3): a fila nomeada, trabalhada

A fila acima foi o trabalho da rodada seguinte, no mesmo dia. Estado
ainda sem mudança: 37/37 = 100% do desenho/motor/simulações, ao lado
de 40,8% da visão completa, NÃO um produto -- adoção zero, sem
liquidez viva, estabilidade/peg reais não provados. A cabeça 0.11.2
`ebe9502` passou nos três workflows hospedados (CI 50358861873,
Properties 50358861869, Regtest 50358861774), reivindicado só para
aquela cabeça.

Fechado:

- **A carga do ledger é streaming e fail-fast.** Linhas binárias
  decodificadas, parseadas e verificadas na cadeia uma a uma; o
  primeiro defeito na ordem do arquivo é o reportado (a precedência
  muda de propósito, cada recusa/mensagem igual quando o defeito
  dela é o primeiro). Medido: 50.000 linhas quebradas na entrada 0,
  0,886-0,918 s de CPU antes para 0,000 s; 50.000 linhas válidas
  iguais em cerca de 1,84-1,88 s de CPU dos dois jeitos (sem
  regressão, nenhum ganho reivindicado). `MAX_LEDGER_LINE_BYTES =
  131072` por linha -- cerca de 127x a maior linha de escritor
  medida (1.033 bytes, um roll; pin 237, mint até 970, settle 789)
  -- e deliberadamente sem teto total. Uma linha única de 50 MB
  recusa em 0,001 s sem ser segurada inteira; o `append` recusa
  linha acima do teto, então carga e escrita concordam. Regressões
  fail-fast determinísticas, +7 testes.
- **O `verify_cap_ladder` declara escala/tempo esperados e imprime
  progresso** (1.613.004 checagens, 14,3 s hospedado 2026-12-18,
  datado; só stderr, stdout/saída sem mudança; corrida reduzida A/B
  idêntica, 49.901 checagens, 0 falhas; +4 testes).

Limites ainda honestos, não defeitos tampados:

- O `Ledger.append` continua O(n) por append de propósito: a
  releitura verificada pega instância velha, adulteração em disco e
  lista em memória mutada numa comparação só; um hash em cache
  pegaria só os dois primeiros. As entradas ficam em memória O(n).
  O limite de escala declarado do ledger de laboratório.
- Um arquivo sem newline além do teto (só-CR acima de 128 KiB) agora
  é uma linha física longa demais; uma entrada adulterada à mão
  acima do teto recusa na carga em vez de parsear.

Fila restante: progresso para o `verify_autoroll` (grade hospedada
mais lenta, 23,8 s) e os outros scripts `verify_*` silenciosos;
formas de tamanho medidas antes de qualquer teto nos outros arquivos
locais. WP6 Signet 2026-12-22 continua observação datada, sem
mudança.
