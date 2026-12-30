# Limitações conhecidas

**Estratégias**
- Nenhuma está validada (ver `ESTRATEGIAS.md`). COMPRA cheia não aparece enquanto isso não mudar.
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
- Fundamentos dos EUA vêm do Yahoo, não da SEC.
- Vacância e imóveis dependem do que o fundo informa à CVM no trimestre.

**Carteira**
- Proventos sugeridos são brutos; confira JCP no extrato.
- Imposto no backtest é aproximado e ignora a isenção mensal de R$ 20 mil.

**Funcionamento**
- Alertas e atualização só rodam com o app aberto.
- Notebook e desktop não sincronizam sozinhos: use backup e restauração.
- `START.bat` e as notificações do Windows foram escritos para Windows, mas **não puderam ser executados em um Windows** durante o desenvolvimento. O mesmo iniciador (`iniciar.py`) foi testado em Linux.
- IA: testada com um servidor local simulado, não com um modelo real.
