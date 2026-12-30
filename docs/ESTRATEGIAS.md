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

| Mercado | Estratégia | Situação | Operações | Acerto | Profit factor | Expectativa | Testes |
|---|---|---|---|---|---|---|---|
| Brasil | A | Experimental | 363 | 43% | 1,12 | +0,07 R | 4 de 7 |
| Brasil | B | Experimental | 119 | 42% | 1,20 | +0,12 R | 5 de 7 |
| EUA | A | Experimental | 505 | 50% | 1,39 | +0,21 R | 6 de 7 |
| EUA | B | Experimental | 110 | 49% | 1,42 | +0,23 R | 6 de 7 |
| Cripto | A | **Reprovada** | 116 | 34% | 0,79 | −0,13 R | 1 de 7 |
| Cripto | B | Experimental | 45 | 49% | 1,52 | +0,28 R | 4 de 7 |

**Nenhuma foi validada.** Nos EUA as duas dão resultado positivo, mas não superam com folga entradas sorteadas dentro da mesma tendência: boa parte do ganho vem da alta do mercado, não do gatilho. E, no mesmo período, comprar e segurar rendeu mais em todos os grupos, com quedas bem maiores.

Os sete testes: mínimo de 80 operações, profit factor de 1,15, expectativa positiva com 95% de confiança, walk-forward positivo, 70% das combinações de parâmetros positivas, sobrevivência a custos em dobro e superar 95% das entradas aleatórias.

Efeito prático: estratégia experimental gera no máximo COMPRA PARCIAL; reprovada não gera compra. Mudar um parâmetro volta a estratégia para “não testada” até rodar a validação.
