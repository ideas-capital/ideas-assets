# Auditoria do projeto

Feita em 29/12/2026 sobre o commit `d01bc1e` (v4), executando o app e chamando as fontes de verdade.

## Arquitetura encontrada

- Python + Streamlit, pacote interno `pwass`, 9 telas em `paginas/`, cerca de 6 mil linhas.
- Camadas já separadas: `data` (rede), `engine` (cálculo), `ai`, `ui`. Boa base, mantida.
- Sem banco de dados: só cache em memória, perdido a cada reinício.
- Foco exclusivo no exterior; ações brasileiras e FIIs estavam fora de propósito.

## O que funcionava (testado)

| Funcionalidade | Resultado |
|---|---|
| 31 testes automáticos | Todos passaram |
| 9 telas | Todas abriram com dados reais |
| Laboratório de swing (3 regras), carteiras-modelo, ranking de empresas, semáforo | Funcionam; preservados em “Mais ferramentas” |
| Yahoo, FRED, SEC, Focus, Tesouro | Respondem |

## Parcial ou quebrado

| Item | Problema |
|---|---|
| Selic e IPCA (Banco Central) | O servidor responde 304 vazio ao pedido do último valor. Corrigido |
| IA | Nunca testada com chave real (registrado no próprio projeto) |
| Radar diário no GitHub | O README citava automações, mas `.github/workflows` não existe no repositório |
| `paginas/mercado.py` | Fora do menu, inacessível. Removida |
| Raio-X | Gráfico de linha, sem candles, estrutura, stop ou alvo |

## Problemas

1. **Segurança: não havia `.gitignore`.** A documentação afirmava que `secrets.toml` estava protegido, mas um `git add .` publicaria as chaves. Corrigido. O histórico do repositório não contém segredos.
2. **Balanço em moeda errada.** O Yahoo devolve os balanços anuais da PETR4 em dólar rotulados como real. Qualquer preço justo sairia cerca de 5 vezes menor. Resolvido com os dados oficiais da CVM.
3. **Candle falso de madrugada.** Entre o fim do dia e a manhã seguinte, o Yahoo troca o último candle por um provisório sem amplitude nem volume. Agora é detectado e reconstruído.
4. **Número de ações em escala errada na CVM.** VALE3, ITUB4 e TAEE11 informam em milhares. Detectado e corrigido.
5. Preços ajustados por dividendo na análise técnica: suportes e stops apareciam em preços que nunca existiram.
6. Um só provedor de cotação, sem reserva, sem registro de falhas e sem funcionamento offline.
7. Chaves de API exigiam editar arquivo à mão.
8. `rodar.bat` não tratava Python ausente, ambiente copiado de outro PC nem falha de instalação.

## Arquitetura atual (v6)

```
app.py, iniciar.py, START.bat
paginas/            uma tela por arquivo
pwass/core/         banco SQLite, migrações, backup, logs, credenciais
pwass/data/         provedores, identificação de ativos, histórico com fallback, qualidade, CVM, macro
pwass/engine/       cálculo puro: indicadores, structure, mtf, quant, validation, fairvalue, decision, risk, portfolio
pwass/services/     casos de uso: analysis, monitor, alerts, scheduler, wallet, explain, health, notify
pwass/ui/           tema, componentes e gráfico (Lightweight Charts local)
config/*.yaml       parâmetros editáveis
dados/              banco e backups (fora do git)
```

Motores não conhecem tela nem rede: dá para trocar a biblioteca de gráfico ou um provedor sem mexer no resto.

## Oportunidades futuras

- Universo histórico da B3 com empresas que saíram da bolsa, para eliminar o viés de sobrevivência.
- Módulo fiscal (Lei 14.754, isenção mensal da B3).
- Protocolo de sucessão, já previsto no roteiro original.
