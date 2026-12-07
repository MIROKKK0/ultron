# ULTRON Red Team Engine

Auditoria de segurança do ULTRON, operável pelo GitHub Actions no iPhone.

## O que faz

- Analisa o código-fonte com AST e verificações determinísticas.
- Detecta caminhos de autorização perigosos entre rotas públicas, autenticação de instalação e automações privilegiadas.
- Avalia limitações de rate limiting e fronteiras de confiança de memória.
- Gera relatório JSON e resumo Markdown com severidade, evidências, caminho de ataque modelado e correções sugeridas.
- Não executa payloads, não envia tráfego de ataque, não acessa credenciais e não altera o sistema auditado.

## Executar

    python -m unittest discover -s security -v
    python security/red_team_engine.py --root . --json red-team-report.json --fail-on high

O código de saída é 1 quando há achados iguais ou acima do limiar informado.

## Executar pelo iPhone

1. Abra o repositório ULTRON no GitHub.
2. Entre em Actions.
3. Selecione ULTRON Red Team Security.
4. Toque em Run workflow e escolha a branch que deseja auditar.
5. Abra o resumo da execução e o artefato ultron-red-team-report.

O workflow não precisa de secrets nem de um computador local.

## Escopo e limitações

A versão inicial faz análise estática focada na arquitetura atual do ULTRON. Ela não comprova explorabilidade em produção e não substitui teste dinâmico autenticado. A etapa seguinte pode adicionar testes de integração contra um ambiente de staging isolado, com contas-canário e quotas próprias.

Não há acesso ao dark web neste fluxo. A auditoria usa o repositório autorizado e referências públicas verificáveis.

The automated audit also runs against `ultron/integrated-assistant-v1`; only HIGH and CRITICAL findings block the workflow. MEDIUM findings remain visible for remediation tracking.

The report is generated from the merge candidate; it does not execute exploits or make network requests.
