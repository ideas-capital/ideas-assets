# Limitações conhecidas

**Estratégias**
- Nenhuma está validada (ver `ESTRATEGIAS.md`). Nenhuma compra aparece enquanto isso não mudar: o sinal fica em observação.
- Imposto é estimativa: não desconta o retido pela corretora, não calcula day trade, cripto, FI-Infra nem ETF de renda fixa, e só enxerga o que foi lançado aqui.
- Saldos fora da bolsa são digitados por você; não rendem sozinhos no app.
- Os cenários de crise são choques redondos, não previsão.
- O placar de acertos precisa de meses de uso: abaixo de 30 casos não prova nada.
- O universo são empresas relevantes hoje: há viés de sobrevivência. O resultado real tende a ser pior.
- Operações de ativos diferentes ocorrem ao mesmo tempo e são correlacionadas: o Monte Carlo subestima o risco.
- Backtest só no diário. 4 h e 1 h ajudam na leitura do momento, não geram sinal.

**Cotações**
- B3 e EUA têm ~15 min de atraso. Não há tempo real gratuito.
- O Yahoo não é oficial e pode mudar ou bloquear sem aviso.
- Cripto é cotado em USDT, tratado como dólar.
- Feriados não são conhecidos de antemão: o app só vê que não houve candle.
- 4 h de ações é montado a partir de 1 h (até 2 anos).
- VWAP só aparece em 1 h e 4 h.

**Preço justo**
- É uma estimativa sensível às premissas. Com juro longo perto de 14%, o DCF brasileiro fica baixo.
- Múltiplos de pares usam grupos fixos em `config/ativos.yaml`. Fora deles, só o múltiplo próprio.
- Não calcula para ADR (balanço em outra moeda), BDR, ETF e cripto. FII de papel e fundo de fundos ficam sem valor justo por terem só um método.
- P/L histórico usa o número atual de ações.
- Fundamentos dos EUA vêm da SEC só depois de preencher nome e e-mail em Configurações > Chaves. Sem isso, vêm do Yahoo, com aviso.
- A SEC não serve para ADR (20-F) nem para empresa que trocou de registro há menos de um ano (caso da XOM em 2026): aí volta o Yahoo, com aviso.
- Dívida da SEC não inclui aluguéis operacionais; a do Yahoo inclui. Quando a SEC não traz um total único, o campo vem do Yahoo e isso é dito.
- Vacância e imóveis dependem do que o fundo informa à CVM no trimestre.

**Balanços, analistas e executivos**
- A data do balanço vem do Yahoo e pode ser só estimada. PETR4 e ITUB4, por exemplo, ficam sem data: o app mostra o prazo legal.
- A trava de balanço é filtro de risco e não foi incluída no backtest. Não há prova de que melhora o retorno.
- Estimativas de analistas são contexto: não entram na decisão. No Brasil há poucas por ativo.
- Compras de executivos: só empresas americanas, últimos 180 dias, até 60 formulários.

**ETFs e defensivos**
- Só as ~10 maiores posições de cada ETF são públicas de graça: a sobreposição é sempre um valor mínimo.
- ETF da B3 só tem raio-X se replica um fundo americano (`etf_espelho`). BOVA11 e SMAL11 não têm.
- A lista de defensivos foi escolhida olhando os últimos 10 anos: há viés de seleção.

**Comparador de renda fixa**
- Leva cada opção até o fim do prazo pela taxa contratada. Não estima o preço de venda antes do vencimento: avisa.
- CDI, inflação e dólar são médias que você escolhe, não previsão.
- O imposto do exterior é cobrado no fim, e não ano a ano. Retenção nos EUA sobre ETF de Treasury não está na conta.
- As regras de imposto ficam em `config/renda_fixa.yaml` e foram conferidas em 31/12/2026: precisam ser revistas quando a lei mudar.

**Carteira**
- Proventos sugeridos são brutos; confira JCP no extrato.
- Imposto no backtest é aproximado e ignora a isenção mensal de R$ 20 mil.

**Funcionamento**
- Alertas e atualização só rodam com o app aberto.
- Notebook e desktop não sincronizam sozinhos: use backup e restauração.
- `START.bat` e as notificações do Windows foram escritos para Windows, mas **não puderam ser executados em um Windows** durante o desenvolvimento. O mesmo iniciador (`iniciar.py`) foi testado em Linux.
- IA: testada com um servidor local simulado, não com um modelo real.
