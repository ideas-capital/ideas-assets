# Fontes de dados e bibliotecas

Testes feitos em 29 e 30/12/2026. “Testada” significa chamada real com resposta conferida.

## Fontes integradas

| Fonte | Uso no app | Chave | Limite | Testada |
|---|---|---|---|---|
| Yahoo Finance (yfinance) | Principal para B3, EUA, ETFs, índices, câmbio; diário e 1 h; proventos; múltiplos dos pares; data do balanço, estimativas e composição de ETF; reserva dos fundamentos dos EUA | Não | Não oficial; app usa ~3 req/s | Sim |
| Binance (dados públicos) | Principal para cripto: diário, 4 h, 1 h | Não | 6.000 de peso/min | Sim |
| Kraken | Reserva de cripto, 720 candles | Não | ~1 req/s | Sim |
| Coinbase Exchange | Confere o preço de cripto | Não | 10 req/s | Sim |
| brapi.dev | Catálogo de 2.500 papéis da B3; reserva de cotação | Opcional | 20/min; sem chave, histórico só de PETR4, VALE3, ITUB4 e MGLU3 | Sim, sem chave |
| B3 (COTAHIST diário) | Confere o fechamento oficial | Não | 1 arquivo por pregão | Sim; às vezes responde 403 |
| CVM Dados Abertos | Balanços (DFP/ITR), cadastro de tickers, FIIs | Não | Arquivos em lote | Sim |
| Banco Central (SGS, Focus) | Selic, CDI, IPCA, PTAX, expectativa | Não | Não publicado | Sim |
| Tesouro Transparente | Prefixado e IPCA+: juro livre de risco | Não | 1 arquivo de 15 MB por dia | Sim |
| FRED | Juros dos EUA (3 meses a 10 anos) | Não | Não publicado (CSV) | Sim |
| CoinMetrics Community | MVRV e endereços ativos (BTC, ETH) | Não | 10 req/6 s; uso não comercial | Sim |
| CoinGecko | Dominância | Opcional | Muito baixo sem chave | Sim, com bloqueios frequentes |
| SEC EDGAR | Fundamentos oficiais dos EUA (XBRL), compras de executivos (formulário 4), datas de resultado, relatórios no Analista | Só nome e e-mail | 10 req/s; app usa ~4 | Sim, com 20 empresas |

## Fontes avaliadas e não integradas

| Fonte | Motivo |
|---|---|
| Stooq | Recusou a conexão no teste; o Yahoo cobre o mesmo |
| Alpha Vantage, Financial Modeling Prep, Nasdaq Data Link | Exigem cadastro e o plano grátis é curto demais para uma lista de ativos. Não testadas |
| ANBIMA | Exige cadastro e contrato de uso. Tesouro e BCB cobrem o necessário |
| COTAHIST anual | O servidor recusou o download no teste (403) |

## Como as fontes convivem

1. O histórico fica no SQLite. A rede só é usada quando o dado venceu.
2. A fonte principal busca só o trecho novo, com 10 dias de sobreposição. Se os preços não batem (desdobramento), baixa tudo de novo.
3. Se ela falha, entra a reserva. Reserva de histórico curto só completa o fim, e só se a diferença de escala for menor que 2%. Cada candle guarda sua origem e a tela avisa.
4. Diferença acima de 0,5% contra a segunda fonte vai para o quadro de divergências.
5. Três falhas seguidas pausam a fonte de 1 a 15 minutos.

## Bibliotecas

Versões e datas conforme o PyPI em 30/12/2026.

| Projeto | Versão | Licença | Decisão |
|---|---|---|---|
| pandas, NumPy | 3.1 / 2.6 | BSD | **Usadas** |
| yfinance | 1.9.0 (dez/26) | Apache-2.0 | **Usada** |
| TradingView Lightweight Charts | 5.4.0 | Apache-2.0 | **Usada**, incluída no projeto: funciona offline |
| Plotly | 7.3 | MIT | **Usada** nas curvas |
| QuantStats | 0.0.86 (set/26) | Apache-2.0 | **Mantida** nas carteiras-modelo |
| TA-Lib | 0.8.4 (dez/26) | BSD | Só para conferência. Os 8 indicadores usados cabem em 60 linhas e deram resultado idêntico |
| pandas-ta-classic | 0.9.0 (out/26) | MIT | Não: mais de 100 indicadores para usar 8 |
| SciPy, Statsmodels | — | BSD | Não são necessárias; SciPy entra como dependência do QuantStats |
| Backtesting.py | 0.6.6 (jul/26) | AGPL-3.0 | Não: um ativo por vez, não faz parcial com stop no custo do jeito exigido |
| Backtrader | 1.9.78 (abr/23) | GPLv3 | Não: sem versão nova há mais de 3 anos |
| VectorBT | 1.2.3 (dez/26) | Apache-2.0 com Commons Clause | Não: 18 dependências; a simulação aqui leva segundos |
| Freqtrade | 2026.11 | GPL-3.0 | Não: é um robô de ordens, fora do escopo |
| PyPortfolioOpt | 1.6.0 (fev/26) | MIT | Não: otimizar pesos por retorno passado induz concentração. O app mede risco e respeita os seus limites |
| lightweight-charts (Python) | 2.1 (set/24) | MIT | Não: abre janela própria, não se integra bem ao Streamlit |
| CCXT | 4.6.0 (dez/26) | MIT | Não: 22 dependências para 3 endpoints simples |

O motor de backtest é próprio porque as regras de execução (stop antes do alvo, gap, provento, parcial) precisam ser visíveis e testáveis. São cerca de 90 linhas, com testes feitos à mão.
