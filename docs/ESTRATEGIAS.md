# Estratégias A e B

Parâmetros em `config/estrategias_ab.yaml`, definidos antes de olhar os resultados.

## A. Trend Following com Pullback

Entra em tendência de alta depois de um recuo.

1. MM50 acima da MM200 e preço acima da MM200.
2. EMA20 acima da EMA50.
3. Nos últimos 5 candles o preço recuou até a região EMA20–EMA50 sem fechar bem abaixo dela.
4. RSI 14 entre 40 e 65.
5. Retomada: fechamento acima da máxima anterior e da EMA20, em candle de alta.
6. Stop: mínima do recuo menos 0,5 ATR. Alvos: 1,5 e 3 vezes o risco. Saída por tempo: 40 candles.

## B. Breakout com Confirmação de Volume

Entra no rompimento de uma consolidação.

1. 30 candles em faixa de até 7 ATR, sem deslocamento líquido.
2. Fechamento acima do topo, na metade superior do candle.
3. Volume de pelo menos 1,3 vez a média de 20 dias.
4. Preço acima da MM200.
5. Volatilidade abaixo do percentil 85 e preço a até 1 ATR do rompimento.
6. Stop: 1,5 ATR abaixo da resistência. Alvos: 1,5 e 3 vezes o risco. Saída por tempo: 60 candles.
7. Entrada no rompimento ou no reteste (`entrada: reteste`).

## Execução simulada

- Sinal no fechamento, compra na abertura seguinte.
- Metade sai no alvo 1; o stop do resto sobe para o preço de entrada.
- Stop e alvo no mesmo candle: conta o stop. Gap contra: sai na abertura.
- Custos por lado: 0,13% (B3), 0,08% (EUA), 0,17% (cripto).
- Proventos entram como caixa recebido. Imposto anual de 15% com compensação, configurável.

## Validação

Dados desde 2010 (cripto desde 2017), 24 ações por país e 8 criptomoedas. Os 40% finais são a amostra de fora.

Rodada de 31/12/2026, protocolo 2, com os mesmos parâmetros de antes:

| Mercado | Estratégia | Situação | Operações | Profit factor | Expectativa | Rendeu ao ano | Mesma exposição | Testes |
|---|---|---|---|---|---|---|---|---|
| Brasil | A | Experimental | 363 | 1,12 | +0,07 R | 10,6% | 11,2% | 4 de 8 |
| Brasil | B | Experimental | 119 | 1,20 | +0,12 R | 10,4% | 10,6% | 5 de 8 |
| EUA | A | Experimental | 505 | 1,39 | +0,21 R | 5,7% | 7,5% | 6 de 8 |
| EUA | B | Experimental | 110 | 1,42 | +0,23 R | 3,7% | 3,8% | 5 de 8 |
| Cripto | A | **Reprovada** | 117 | 0,86 | −0,09 R | −6,6% | 7,8% | 1 de 8 |
| Cripto | B | Experimental | 44 | 1,59 | +0,31 R | 6,8% | 5,3% | 5 de 8 |

**Nenhuma foi validada.** Em cinco dos seis casos, deixar a mesma fatia sempre investida nos mesmos ativos, com o resto no juro, rendeu mais do que escolher a hora de entrar. A exceção, a B em cripto, tem só 44 operações: não prova nada. No Brasil o CDI rendeu 10,4% ao ano no período, quase o mesmo que as estratégias.

Os oito testes: mínimo de 80 operações, profit factor de 1,15, expectativa positiva com 95% de confiança, walk-forward positivo, 70% das combinações de parâmetros positivas, sobrevivência a custos em dobro, superar 95% das entradas aleatórias e render mais que a mesma exposição sem estratégia.

O que mudou no protocolo 2:

- O dinheiro parado rende CDI (Brasil) ou T-Bill de 3 meses (EUA e cripto). Antes rendia zero, o que punia a estratégia.
- A margem de confiança sorteia meses inteiros, porque operações da mesma época andam juntas. Ficou mais larga e mais honesta.
- Entrou o oitavo teste. Resultado do protocolo antigo guardado no banco deixou de valer.

Efeito prático: só estratégia validada gera compra. O sinal das outras fica em observação, como operação de papel, e o placar aparece em Histórico > Acertos do app. Mudar um parâmetro volta a estratégia para “não testada” até rodar a validação.
