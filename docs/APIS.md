# Chaves de API

**Nenhuma é necessária.** Todas são grátis ou opcionais. Cole em **Configurações > Chaves**; elas ficam em `.streamlit/secrets.toml`, fora do git e do backup. Repita em cada computador.

| Chave | Para quê | Onde obter |
|---|---|---|
| `BRAPI_TOKEN` | Reserva de cotações para toda a B3 | [brapi.dev/dashboard](https://brapi.dev/dashboard) |
| `COINGECKO_API_KEY` | Dominância de BTC e ETH sem bloqueio | [Plano Demo](https://www.coingecko.com/en/api/pricing) |
| `SEC_USER_AGENT` | **Recomendada.** Fundamentos oficiais dos EUA e compras de executivos. É só nome e e-mail, no formato `Seu Nome seu@email.com`; eles vão para a SEC em cada consulta | Não precisa de cadastro |
| `GEMINI_API_KEY` | IA com camada grátis. O Google pode usar o conteúdo | [AI Studio](https://aistudio.google.com/apikey) |
| `OPENROUTER_API_KEY` | IA paga por uso | [openrouter.ai/keys](https://openrouter.ai/keys) |

Variáveis de ambiente com o mesmo nome também funcionam e têm prioridade.

## IA local (grátis e privada)

1. Instale o [Ollama](https://ollama.com).
2. No Prompt de Comando, rode uma vez: `ollama pull qwen3:8b` (cerca de 5 GB).
3. Em Analisar ativo, toque em **Procurar IA de novo**.

No desktop, a GTX 1060 de 6 GB comporta modelos de até ~8 bilhões de parâmetros, com parte na memória comum. Se ficar lento, use `qwen3:4b`.

A IA recebe só dados de mercado, nunca a carteira. O app confere cada número do texto e avisa quando algum não existe nos cálculos.
