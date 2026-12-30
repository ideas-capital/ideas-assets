# Relatório de testes

30/12/2026, Python 3.12 e 3.13, Linux. Rodar de novo: `pip install -r requirements-dev.txt` e `pytest`.

## Automáticos: 157 passaram, 0 falharam (~20 s, sem rede)

| Área | O que é verificado |
|---|---|
| Banco | Migração repetida, transação desfeita, backup, restauração, recusa de arquivo inválido |
| Dados defeituosos | Duplicado, data futura, nulo, máxima incoerente, salto sem evento, atraso, baixa liquidez, histórico curto |
| Provedores | Fallback, pausa após 3 falhas, pedidos simultâneos viram um, desdobramento refaz histórico, fontes de escala diferente não se misturam |
| Indicadores e price action | Contas à mão e formas conhecidas |
| Sem olhar o futuro | Sinal de um dia idêntico com e sem os dias seguintes |
| Backtest | Operações calculadas à mão: parcial, stop antes do alvo, gap, provento, custo, imposto |
| Validação | Preço aleatório não pode sair “validado” |
| Preço justo | Perpetuidade conferida à mão; sem dados não há preço; banco sem DCF; cripto sem preço justo |
| Decisão | Cada bloqueio vence o sinal; experimental só parcial; reprovada não compra |
| Risco e carteira | Tamanho, limites, custo médio, desdobramento, câmbio, cota |
| Alertas e agenda | Dispara uma vez, explica, horário de pregão, trava contra execução dupla |
| Privacidade | Chaves fora do log; carteira fora do que vai para a IA |
| Telas | As 8 telas novas abrem sem internet, com e sem dados |

## Com dados reais

| Teste | Resultado |
|---|---|
| Indicadores contra a TA-Lib (PETR4, AAPL, BTC, 500 candles) | Idênticos; maior diferença 0,00000008% |
| Fechamento contra o arquivo oficial da B3 (8 ativos) | Diferença zero |
| BTC e ETH contra a Coinbase | 0,10% a 0,11% |
| Lucro por ação da PETR4: CVM contra brapi | 10,895 e 10,8949 |
| PETR4, VALE3, BBAS3, IVVB11, BTC, ETH, WEGE3, HGLG11, KNCR11, AAPL, TAEE11 | Análise completa |
| Varredura de 34 ativos | Sem erro |
| 16 telas em navegador real, claro, escuro e celular | Sem exceção |
| App com a rede bloqueada | Abre, usa a cópia local e avisa |
| Instalação do zero | ~20 s até abrir; primeira análise brasileira ~1,5 min (carga única da CVM) |

## Problemas encontrados pelos testes e corrigidos

- Duas restaurações no mesmo segundo apagavam a cópia de segurança.
- Candle provisório do Yahoo contaminava os sinais de madrugada.
- Cenário conservador distorcido por lucro atípico (VALE3).

## Não testado

`START.bat` e notificações em Windows real; IA com modelo real; brapi e CoinGecko com chave.
