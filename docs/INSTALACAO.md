# Instalação

## Windows

1. Instale o [Python 3.12 ou 3.13](https://www.python.org/downloads/) e marque **Add python.exe to PATH**.
2. Baixe o projeto: no GitHub, **Code > Download ZIP**, e extraia (ex.: `C:\IdeasCapital`). Com Git: `git clone https://github.com/ideas-capital/ideas-assets`.
3. Dê dois cliques em **START.bat**. Na primeira vez ele instala tudo; depois abre em segundos.

Evite pasta do OneDrive ou Google Drive: a sincronização pode corromper o banco. Para abrir da área de trabalho, clique com o botão direito em START.bat e escolha **Enviar para > Área de trabalho**.

Na primeira análise de uma ação brasileira o app baixa os balanços da CVM (cerca de 1 minuto, uma vez).

Mac/Linux: `./rodar.sh`.

## Segundo computador

1. Repita os passos acima.
2. No primeiro: **Configurações > Backup > Criar backup agora** e baixe o arquivo.
3. No segundo: **Configurações > Backup > Restaurar**.
4. Cole as chaves de novo, se usar alguma.

## Atualizar

Com Git: `git pull` e abra o START.bat. Com ZIP: extraia por cima, mantendo `dados` e `.streamlit/secrets.toml`. Bibliotecas novas são instaladas sozinhas.

Para atualizar as bibliotecas: `.venv\Scripts\python -m pip install -U -r requirements.txt`.

## Problemas

| Mensagem | O que fazer |
|---|---|
| Não encontrei o Python | Reinstale marcando “Add python.exe to PATH” |
| A instalação falhou | Confira internet e antivírus; abra de novo |
| Porta em uso | Feche o outro programa ou defina `IDEAS_PORTA=8502` |
| Fonte em pausa | Espere alguns minutos ou use **Configurações > Integrações > Testar todas** |
| Notificações não aparecem | Windows: Configurações > Sistema > Notificações |
| Qualquer outro | Apague a pasta `.venv` e abra o START.bat. Seus dados não são afetados |
