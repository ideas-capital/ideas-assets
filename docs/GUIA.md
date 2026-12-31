# Guia do IDEAS CAPITAL assets

## Comece pelo plano

1. **Plano > Meu plano:** quanto você quer em cada classe, a reserva, o aporte mensal e os ativos que aceita comprar. Os percentuais são decisão sua.
2. **Plano > Reserva e saldos:** o que está fora da bolsa (CDB, Tesouro, conta lá fora).
3. **Plano > Próximo aporte:** digite o valor. Primeiro completa a reserva, depois compra o que está abaixo do alvo. Nunca manda vender e não olha sinal técnico.
4. Comprou? Lance em **Carteira > Lançamentos**.

**E se der errado** mostra quanto você perderia em crises parecidas com as do passado. **Carteira > Imposto** acompanha a isenção de R$ 20 mil do mês, o imposto lá de fora e o limite de herança dos EUA; é estimativa. **Histórico > Acertos do app** mede se as avaliações do app valem alguma coisa.

As ferramentas antigas saíram do menu. Voltam em Configurações > Manutenção e logs.

## Como usar

**Analisar um ativo.** Digite o ticker: `PETR4`, `HGLG11`, `IVVB11`, `AAPL`, `BTC`. Leia nesta ordem:

1. **Entrada**: COMPRA, COMPRA PARCIAL, AGUARDAR ou NÃO COMPRAR, com o motivo. Enquanto nenhuma estratégia for validada, sinal aparece como AGUARDAR “em observação”.
2. **Qualidade da oportunidade**: quantos critérios estão atendidos. Não é chance de lucro.
3. **Confiabilidade da análise**: o quanto os dados sustentam a leitura.
4. **Região, stop e alvos**. Se estiver escrito “hipotético” ou “condicional”, não é sinal.
5. **Divergências e riscos**, na aba Leitura.

**Preço justo e entrada técnica são perguntas diferentes.** Uma ação pode estar barata e em queda. O app mostra as duas respostas e avisa quando elas brigam.

**No gráfico**, os botões ligam e desligam médias, suportes, Fibonacci, RSI, MACD e as operações passadas das estratégias. Role para dar zoom e arraste para voltar no tempo.

**Radar.** Monte sua lista, filtre por critério e crie alertas. A ordem segue a avaliação e os critérios, nunca a alta do dia.

**Calculadora.** Informe quanto aceita perder; ela diz quanto comprar. Use **Levar este plano para a calculadora** na análise. Em **Renda fixa**, compare CDB, LCI/LCA, Tesouro e Treasury já sem imposto e custos, no prazo que você escolher.

**Carteira.** Lance compras, vendas e proventos. Desdobramentos entram sozinhos e os proventos encontrados podem ser lançados com um toque.

**Os dados são de quando?** Toda análise mostra fonte, hora, fuso e situação: quase em tempo real (cripto), atrasado ~15 min (pregão), fechamento, desatualizado ou offline.

## Ativos de fora (v6.1)

- **Trava de balanço:** até 3 dias úteis do resultado (5 se a data for estimada), sinal de compra vira AGUARDAR. Até 10 dias, no máximo COMPRA PARCIAL. Ajuste em `config/eventos.yaml`.
- **Resumo em cinco frentes** (Analisar > Leitura): quantos testes simples passaram em valor, crescimento, saúde, dividendos e momento. Não é nota de compra.
- **Expectativas:** estimativas de lucro e compras de executivos. Só contexto.
- **Raio-X de ETF** (Analisar > Preço justo) e **o que você tem dentro de ETFs** (Carteira).
- **Defensivos EUA** (Radar): oscilam menos que o S&P 500 e nunca caíram mais que ele em 10 anos. A lista fica em `config/ativos.yaml`.

## Resumo sob pedido, sem abrir o app

- **No Claude:** no projeto, peça "atualiza o mercado" ou "analisa KO". Ele roda `atualizar.py` com dados reais e explica. Só gasta uso do Claude quando você pede, e ele não vê sua carteira.
- **No computador:** `python atualizar.py`, `python atualizar.py --grupo EUA` ou `python atualizar.py KO PETR4`, no ambiente do app. Não usa IA.

## Rotina sugerida

| Quando | O quê |
|---|---|
| Dia útil, depois das 18h30 | Dashboard e alertas (5 min) |
| Fim de semana | Radar, posições acima do limite, stops |
| Todo mês | Aporte simulado antes de comprar; carteiras-modelo |
| A cada trimestre | Preço justo depois dos balanços |
| Antes de trocar de PC | Backup |

## Glossário

- **R**: distância entre entrada e stop. Ganhar 2R é ganhar o dobro do que se arriscou.
- **ATR**: quanto o ativo costuma oscilar por dia.
- **Profit factor**: soma dos ganhos ÷ soma das perdas.
- **Fora da amostra**: período que não participou da escolha das regras.
- **Margem de segurança**: desconto exigido sobre o valor justo, para o caso de a conta estar errada.
- **WACC**: custo médio do dinheiro da empresa; quanto maior, menor o valor justo.

## Núcleo e satélite

**Núcleo-Satélite**

- **Núcleo (80–90%)**: preservação. ETFs amplos (ações globais), Treasuries/T-Bills e renda fixa de qualidade. As telas *Carteiras-modelo* e *Semáforo e renda fixa* servem a ele.
- **Satélite (10–20%)**: apostas de crescimento — ações individuais e, no máximo, BTC/ETH. As telas *Ranking de empresas*, *Raio-X com debate de IA* e *Minhas zonas de preço* servem a ele.
- Limites padrão (em `config/watchlist.yaml`): 20% no satélite, 5% por ação, 5% em cripto.

**O alerta mais importante para quem mora no Brasil: domicílio do ETF**

ETFs domiciliados nos EUA (VOO, VT, SCHD, SGOV, BIL...) são "ativos americanos" para o **Estate Tax** (imposto de herança dos EUA). Para não residentes, só os primeiros **US$ 60 mil** são isentos; o excedente paga de 18% a 40%. Contas com TOD ou conjuntas (JTWROS) evitam o inventário americano, **mas não esse imposto**. Além disso, sem tratado Brasil–EUA, dividendos americanos sofrem **30%** de retenção.

ETFs **UCITS** domiciliados na Irlanda (listados em Londres) dão a mesma exposição sem Estate Tax e com 15% de retenção dentro do fundo. Exemplos que o app usa:

| Exposição | EUA | UCITS (Irlanda) |
|---|---|---|
| S&P 500 | SPY / VOO | CSPX.L ou VUAA.L |
| Mundo todo | VT | VWRA.L |
| Mundo ex-EUA | VEU | EXUS.L |
| Emergentes | EEM | EIMI.L |
| T-Bills (caixa em dólar) | BIL / SGOV | IB01.L |
| Treasury 20+ anos | TLT | IDTL.L |
| Renda fixa global | AGG | AGGU.L |
| Ouro | GLD | IGLN.L |

Confirme regras e tributação com um contador. No Brasil, a Lei 14.754/2023 tributa aplicações no exterior em 15% ao ano sobre os rendimentos — um custo que nenhum backtest aqui inclui.

## Métodos das ferramentas extras

**1. Dual Momentum — GEM** · Gary Antonacci, *Dual Momentum Investing* (2014)

Uma vez por mês, compare o retorno de 12 meses de ações EUA, ações ex-EUA e T-Bills. Se ações EUA perderam para T-Bills, vá para renda fixa. Senão, fique 100% no melhor entre EUA e ex-EUA. Uma decisão por mês, poucas trocas por ano.

**2. GTAA / Ivy 5** · Mebane Faber, *A Quantitative Approach to Tactical Asset Allocation* (2007)

Cinco classes com 20% cada (ações EUA, ações ex-EUA, Treasuries, imóveis, commodities). Classe abaixo da média de 10 meses vai para caixa. É um dos artigos mais baixados da história do SSRN.

> O backtest do app mostra o trade-off com honestidade: desde 2008, as duas renderam **menos** que o S&P 500 puro, mas com quedas máximas muito menores. Elas protegem o patrimônio; não prometem ganhar do índice.

**3. Scanner QVM (Qualidade + Valor + Momento)**

| Fator | Evidência |
|---|---|
| Valor | Fama & French (1992) |
| Momento (12 meses, pulando o último) | Jegadeesh & Titman (1993) |
| Qualidade / rentabilidade | Novy-Marx (2013); Asness, Frazzini & Pedersen, *Quality Minus Junk* |
| Filtro de tendência (MM200) | Faber (2007) |

Fatores funcionam na média de décadas, mas podem passar anos sem funcionar. Use o scanner para **escolher o que estudar**, não o que comprar.

**4. Piotroski F-Score** · Joseph Piotroski (2000)

Nove testes de saúde financeira: lucro, caixa, endividamento, liquidez, diluição, margem e eficiência. 8–9 é forte; 0–3, fraco.

**5. DCF reverso** · Mauboussin & Rappaport, *Expectations Investing*

Em vez de chutar o crescimento, o app calcula **quanto crescimento o preço atual já embute**. Se o mercado exige 30% ao ano por 5 anos de uma empresa que historicamente cresce 12%, o preço depende de perfeição.

**6. Carteiras-modelo trocáveis** (tela *Estratégias e carteiras*, arquivo `config/estrategias.yaml`)

| Carteira | Fonte | Perfil |
|---|---|---|
| Núcleo conservador | Plano PWASS | 40% caixa em dólar, 15% Treasuries, 35% ações globais, 10% ouro |
| Três fundos | Bogleheads (Taylor Larimore) | Simples, barata, mais ações |
| 60/40 global | Padrão de fundos de pensão | Meio-termo clássico |
| Portfólio Permanente | Harry Browne | Um quarto para cada cenário econômico |
| All Weather (aprox.) | Bridgewater/Tony Robbins | Risco equilibrado; sofre com juros subindo |
| Dual Momentum (GEM) | Antonacci | Tática, 1 ativo por vez |
| GTAA / Ivy 5 | Faber | Tática, 5 classes com filtro de tendência |

A tela mostra a alocação-alvo de hoje (com equivalente UCITS) e compara as carteiras **em reais contra o CDI**, a régua honesta para quem mora no Brasil. Para fixar a sua, mude `padrao` no arquivo.

**7. Semáforo de prudência** (tela *Radar de ativos*)

Cada ativo recebe uma de cinco leituras, sempre com a postura prudente correspondente: 🟢 alta saudável, 🟡 esticado, 🔵 recuperando, 🔵 correção, 🔴 tendência de baixa. Combina os dois filtros clássicos de tendência (preço acima da média de 200 dias subindo, de Faber, e retorno de 12 meses positivo, de Antonacci) com um limite de esticamento. Para juros, compara a taxa de hoje com a própria história (percentil). Para o Brasil: juro real ex-ante (Selic vs. IPCA esperado do Focus), taxas do Tesouro Direto, inflação implícita e quanto o dólar precisa subir para o T-Bill empatar com o CDI.

**8. Filtro anti-hype das Zonas de entrada**

"Evitar" vence qualquer sinal quando o preço está mais de 40% acima da MM200, o RSI está em 75+ ou o P/L futuro passa de 80. "Forte Compra" só aparece com preço justo definido e margem de segurança de 20%.

## Laboratório de swing

Fica no Satélite, com dinheiro separado (padrão: US$ 5 mil em `config/swing.yaml`) e regras que não mudam com o humor do dia. Os botões **Swing Trade**, **Cruzamento Média** e **Rompimento** na barra lateral trocam a estratégia do Terminal.

| Estratégia | Regra | Perfil histórico (35 ativos, 10 anos, com custos) | Base |
|---|---|---|---|
| **Swing Trade (Pullback)** | Preço > MM200 e RSI(2) < 10 → compra na abertura seguinte; sai quando fecha acima da MM5 | ~2.300 operações, acerto ~65%, ganho médio pequeno (+0,4%/op.), poucos dias por operação | Connors & Alvarez (2009); a vantagem encolheu após a publicação |
| **Cruzamento de Médias** | EMA20 cruza acima da EMA50 com preço > MM200; sai no cruzamento para baixo | ~500 operações, acerto ~42%, ganhos grandes e longos | Seguimento de tendência clássico |
| **Rompimento com Volume** | Fecha acima da máxima de 55 dias com volume > 1,5× a média; stop 2×ATR; sai abaixo da mínima de 20 dias | ~560 operações, acerto ~37%, muitas perdas pequenas e poucos ganhos grandes | Tartarugas / canal de Donchian |

**Como o Terminal decide**
1. Roda a regra em todos os ativos do universo e classifica cada um: **COMPRA** (setup completo hoje), **SAIR** (regra de saída acionada), **EM POSIÇÃO**, **PERTO DO GATILHO**, **AGUARDAR** ou **EVITAR** (abaixo da MM200).
2. Avalia o **histórico da regra naquele ativo**: Bom (profit factor ≥ 1,5), Regular (≥ 1,1), Fraco (abaixo) ou Pouco histórico.
3. O **Sinal do dia** é a COMPRA com melhor histórico. Se o histórico for fraco, o card mostra "EVITAR" mesmo com o gatilho acionado.
4. O **plano** vem da regra de risco: stop = entrada − 2×ATR(14); alvos em 1,5R e 3R; quantidade = 1% do laboratório ÷ distância do stop, limitada a 25% do laboratório por posição.

**Leia com honestidade:** em quase todos os ativos, a estratégia rende menos por ano que simplesmente segurar o ativo (buy & hold), porque fica posicionada só parte do tempo. O valor do swing está em quedas máximas menores e em capital livre no resto do tempo, não em bater o índice. Por isso ele fica limitado ao Satélite. Execução sempre na abertura do dia seguinte ao sinal, com 0,10% de custo por lado; dados intradiários (1h/15m) não são usados porque o histórico grátis é curto demais para testar.

**Comitê de IA** (no Terminal, com a IA ligada): três agentes analisam o ativo do gráfico (Técnico, Macro/Fundamentalista e Risco) e um juiz consolida a decisão (COMPRAR, AGUARDAR, MANTER, REDUZIR, VENDER ou EVITAR) com convicção baixa, média ou alta. Os agentes recebem só números calculados pelo app. Custo típico: ~US$ 0,02 por análise; modelos em `config/ai.yaml`.

## Limites e cuidados

- **Yahoo Finance não é fonte oficial.** Pode ter atrasos, erros e limite de requisições. Para decidir, confira no relatório da empresa.
- **ADRs**: balanço em moeda local e preço em dólar distorcem FCF yield, EV/EBITDA e DCF. O app desliga essas métricas quando detecta a diferença.
- **Backtest não é promessa.** Não inclui custos, spread cambial, IOF nem impostos, e o futuro pode ser diferente do passado.
- **Fatores e tendência falham por anos.** A disciplina de seguir a regra é o que faz o método funcionar.
- **A IA erra.** Ela interpreta os números que recebe; não sabe o que não recebeu. Sempre leia a fonte.
- **A responsabilidade é sua.** O app recomenda com base em regras e IA; quem decide, aporta e assume o risco é você. Use-o para decidir com menos emoção, não para terceirizar a decisão.
