# Satoshi Forex DEX — Riscos

[English](RISKS.md)

Leia isto antes de qualquer outra coisa no repositório. O SFD é um
desenho, não um sistema implantado. Nada aqui é promessa de que um
peg se sustente.

## Registro de riscos

| # | Risco | Probabilidade | Impacto | Mitigação |
|---|---|---|---|---|
| R1 | Conluio do oráculo 5-de-7 no BTC/USD | Baixa | Crítico — corrompe todo cofre SATX de uma vez | Oráculos independentes, chaves/feeds públicos, 6-de-7 em estresse, pausa por disputa; a exigência de diversidade mais forte neste conjunto |
| R2 | Conluio/erro de oráculo num cruzamento de câmbio (ex.: USD/BRL) | Baixa–média | Alto só para aquela moeda | Referência de banco central + 2 feeds comerciais, rejeição de outliers a 0,5%; corrompe só aquela moeda |
| R3 | Queda relâmpago >50% em <1h, antes da rolagem | Baixa | Alto | Rolagem antecipada a ±30%, TWAP de 1h, fundo de seguro de 5% por moeda, corte pro-rata como último recurso |
| R4 | A liquidez de HP seca para uma moeda | Média | Médio — o mint pausa para aquela moeda | O funding sobe na curva decidida até um teto duro de 12% ao ano a 100% de utilização de HP com caução (3% até 80%), então o mint pausa — a quantidade se ajusta, não o preço; o redeem continua aberto; as outras moedas não são afetadas. 12%, não os 8% substituídos, é o pior caso do detentor |
| R5 | Pool de AMM fino num par exótico; troca grande move o preço | Média no lançamento | Médio | O caminho mint/redeem sempre disponível como reserva; pools lançam em ordem de liquidez, não todos de uma vez; o roteador cota o caminho antes de confirmar |
| R6 | Bug de implementação de DLC / Taproot | Média | Crítico | Biblioteca de DLC em Rust, 2 auditorias independentes, verificação formal da matemática de pagamento, recompensa por bugs, tetos em fases |
| R7 | Bug de rollup ZK / BitVM2 ou censura do sequenciador | Média | Alto | Saída forçada para a L1 em 7 dias; o rollup não guarda BTC; o DLC ainda precisa da assinatura do oráculo |
| R8 | O SATX descola em mercados secundários se o redeem for lento | Baixa | Médio | O redeem é on-chain e sem permissão; a arbitragem mint/redeem limita os preços dos pools; a taxa de redeem é de só 0,10% |
| R9 | O governo de uma moeda restringe o seu mercado de câmbio / rampas de saída | Média para algumas moedas | Médio — acesso local ao fiat, não o protocolo | Um governo não pode desligar o protocolo por moeda, mas pode desligar as rampas locais. Usuários enfrentam a lei local; o protocolo não promete acesso a fiat naquela jurisdição |
| R10 | Ação regulatória contra o protocolo, operadores de oráculo ou HPs | Incerta | Alto | Sem fiat, sem banco, sem emissor guardando fundos de usuários; revisão jurídica por jurisdição antes de qualquer lançamento público. Isto não é conselho jurídico |
| R11 | Tributos / declaração: o usuário supõe que trocas on-chain removem deveres tributários | Média (mal-entendido) | Médio para o usuário | Dito em todos os documentos: trocar SATX on-chain não remove obrigações tributárias ou de declaração onde você vive. Quando você converte para fiat num banco, os tributos daquela jurisdição podem se aplicar. Isto não é conselho tributário |
| R12 | A contraparte do forward (HP) não consegue cumprir no vencimento | Baixa | Médio | Os dois lados totalmente colateralizados no início; sem chamadas de margem; pagamento limitado pela faixa do DLC, com rolagens |
| R13 | Contágio de peg de stablecoin: uma stablecoin de reserva fiat usada como par de pool quebra | Baixa–média | Médio para aquele pool | Pools são só SATX/SATY no lançamento; nenhuma stablecoin de reserva fiat é par central. Qualquer pool futuro com stablecoin externa precisa da sua própria revisão de risco |
| R14 | Erro do usuário: moeda errada, valor errado, chaves perdidas | Média | Alto para aquele usuário | Tickers claros (SATX = código ISO), cotação antes de confirmar em toda troca, educação em autocustódia. Não há suporte para reverter uma transação |

## O que NÃO é mitigação de risco

- "O código é imutável" não significa "o código está correto". A
  imutabilidade torna um bug permanente. É por isso que os tetos são
  em fases e as auditorias vêm antes do BTC real.
- "Descentralizado" não significa "sem confiança". O conjunto de
  oráculos é confiança, minimizada e declarada, não eliminada.
- "Lastreado em bitcoin" não significa "vale 1 unidade de X em todos
  os estados do mundo". Significa: vale 1 unidade de X dentro da
  faixa do DLC, enquanto o conjunto de oráculos é honesto, o código
  está correto e o fundo de seguro cobre movimentos com gap. Fora
  dessas condições, vale a regra de corte do WHITEPAPER.md §7.

## Se algo der errado

1. O mint pausa para a moeda afetada; o redeem continua aberto.
2. Post-mortem público antes de qualquer escala retomar para aquela
   moeda.
3. O fundo de seguro paga primeiro; qualquer falta restante é
   pro-rata entre os detentores só daquela moeda, no resgate.
4. Sem resgate externo, sem token novo impresso para cobrir uma
   perda, sem voto de governança para mudar as regras depois do fato.

## Relatos

Veja SECURITY.md para como relatar uma vulnerabilidade. Não envie
fundos a nenhum endereço que alegue ser SATX. Não há token
implantado.
