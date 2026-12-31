# CLAUDE.md: instruções para sessões do Claude neste repositório

## O projeto
IDEAS CAPITAL assets: terminal pessoal de inteligência de investimentos de Renan Cotta (uso exclusivo dele),
local, em notebook e desktop Windows. Python 3.12+ e Streamlit. Tudo em pt-BR. Custo zero.
Cobre B3, EUA, FIIs, ETFs e cripto (v7, 31/12/2026). Trabalha direto na `main`.

## Quando Renan pedir "atualiza", "como está o mercado" ou "analisa X"
Rodar `python atualizar.py` (tudo, ~3 min), `--grupo Brasil|EUA|Cripto` ou `python atualizar.py KO PETR4` (segundos), com `IDEAS_SEM_AGENDADOR=1`,
e explicar o texto que sai. Só sob pedido: não agendar. Usar só os números do resumo, com data; não mudar a decisão do motor; não dar recomendação pessoal.

## Princípios (não violar sem avisar)
- Preservar capital vem antes de operar. Bloqueio de risco vence qualquer sinal.
- Nunca ajustar parâmetro para uma estratégia "passar" na validação. Mudou parâmetro, volta a "não testada".
- O centro é o plano (`services/plano.py`): o aporte segue a alocação escrita por Renan e nunca depende de sinal técnico. O app não sugere percentuais.
- Só estratégia VALIDADA gera compra. Experimental fica em observação (papel). Reprovada: ignorada.
- Mudou a régua da validação: subir `PROTOCOLO` em `engine/validation.py`, rodar de novo e atualizar `config/validacao_inicial.json`.
- Sinal no fechamento, execução na abertura seguinte, custos incluídos, sem olhar o futuro.
- Dado ausente aparece como ausente. Nada de preço justo artificial, nem para cripto.
- Toda cotação mostra fonte, hora, fuso e se é atrasada. Fontes não se misturam em silêncio.
- Divergência entre estratégias, períodos e fundamentos é mostrada, não tirada na média.
- A IA só interpreta. Nunca recebe dados da carteira.
- Sem ordens, sem credencial de corretora, sem servidor externo.

## Arquitetura
Ver `docs/PROJECT_AUDIT.md`. Regra: `engine/` não conhece rede, banco nem tela; `services/` junta tudo; `paginas/` só mostra.
- Rede nova: classe `Provider` em `pwass/data/`, chamada por `self.call()` (limite, pausa, saúde).
- Tabela nova: item no FIM de `MIGRATIONS` em `pwass/core/db.py`; nunca editar uma publicada.
- Preço técnico é ajustado só por desdobramento; provento entra como caixa.
- HTML por `kit.html` (st.html) com `esc()` em texto externo; cores só por token de `theme.py`.
- `pwass/ui/static/lightweight-charts.js` é a biblioteca original: não editar. Manter o logo (atribuição da licença).

## Armadilhas já conhecidas
- Yahoo: balanço da PETR4 e outras em US$ rotulado BRL (usar CVM); candle provisório de madrugada (`needs_rebuild`).
- CVM: VALE3, ITUB4, TAEE11 informam ações em milhares (`_shares`); bancos têm outro plano de contas.
- BCB: `/ultimos/1` às vezes devolve 304 vazio.
- `st.html` remove SVG embutido: usar `theme.spark_img`.

- SEC: exige e-mail no User-Agent (`edgar.agent`); proxy (DEF 14A) e 12 meses móveis no 10-Q (AMZN) não são exercício; só 10-K/10-Q.
- Expectativas, executivos e o resumo em cinco frentes são contexto: não podem entrar em `decision.decide`.
- `st.tabs` volta à primeira aba se algo antes dele só aparece às vezes: reserve o lugar com `st.container()`.

- Regra de imposto da renda fixa muda por lei: fica só em `config/renda_fixa.yaml`; a de renda variável e herança, em `config/fiscal.yaml`. Ambas com a data da conferência.
- SGS do BCB: série diária aceita no máximo 10 anos por consulta (`macro.cash_index` divide).

## Antes de commitar
`pytest` (sem rede, ~20 s). Mudança visual: abrir as telas nos dois temas.
Nunca commitar `dados/`, `.streamlit/secrets.toml`, `*.local.yaml`, `vault/`.

## Pendências
1. Rodar START.bat e notificações num Windows real.
2. Imposto: day trade, cripto e desconto do retido na fonte.
3. Protocolo de emergência e sucessão (local, cifrado).
4. Universo histórico da B3 sem viés de sobrevivência.
