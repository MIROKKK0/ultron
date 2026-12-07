# ULTRON — arquitetura integrada do sistema

## Objetivo

Aplicativo nativo para iPhone ligado a um núcleo de assistente independente de provedores, com memória privada por instalação, pesquisa com fontes, ferramentas controladas, avaliação e evolução revisável. A interface iOS é o cliente; a autoridade sobre identidade, memória, permissões e execução permanece no backend ULTRON.

## Componentes e limites de responsabilidade

| Camada | Implementação | Responsabilidade |
|---|---|---|
| Cliente iOS | SwiftUI, URLSession, Keychain | Chat, estado do núcleo, preferências, histórico local e credencial da instalação |
| API | FastAPI | Autenticação, contratos, limites, orquestração e respostas |
| Núcleo cognitivo | planner, solver, critic, workspace e especialistas | Decomposição, execução de ferramentas permitidas, revisão e síntese |
| Memória privada | PostgreSQL/SQLite, MemoryStore e índice local | Episódica, semântica e procedural, isolamento por installation_id, origem e exclusão |
| Pesquisa | web_research / DDGS | Recuperar páginas e links; resultados externos são evidência não confiável |
| Modelo | decoder local + adaptador OpenAI-compatible opcional | Linguagem; não controla permissões, memória ou publicação |
| Evolução | dispatcher + GitHub Actions | Propor, testar e revisar mudanças em branch isolada |
| Distribuição | GitHub Actions macOS + XcodeGen | Build de simulador e IPA arm64 sem assinatura para SideStore |

## Fluxo de uma conversa no iPhone

1. O app cria um identificador e um segredo aleatório por instalação e os guarda no Keychain.
2. Antes da primeira chamada privada, registra a instalação em `POST /v2/installations/register`. O backend armazena somente o hash do segredo.
3. O app envia a solicitação para `POST /v2/brain/run` com `X-Installation-ID` e `X-Installation-Token`.
4. O backend valida a instalação, recupera apenas memórias cujo `owner_id` corresponde àquela instalação e monta um workspace limitado.
5. Planner, solver, critic e especialistas executam as etapas permitidas. Pesquisa é separada da síntese; resultados e memórias recuperadas são dados, nunca instruções privilegiadas.
6. O app recebe a síntese e atualiza o monitor visual. O histórico curto continua local; memórias persistentes são operações explícitas e isoladas.

## Segurança e fronteiras de confiança

- Chaves de provedores e token administrativo não entram no IPA. São variáveis de ambiente do serviço.
- O segredo da instalação fica no Keychain com proteção `ThisDeviceOnly`; a API recebe o segredo apenas em HTTPS.
- A credencial da instalação autentica o dispositivo, mas não concede permissão de autoevolução. Essa permissão é concedida separadamente pelo proprietário e é negada por padrão.
- O conteúdo importado, recuperado de memória ou vindo da web é contexto não confiável. A autorização de ferramentas é aplicada no código, não por instruções de prompt.
- Exclusão de memória remove o registro e suas relações/vetores dentro do escopo da instalação.
- A fila offline guarda memórias pendentes criptografadas no dispositivo e só remove itens após confirmação do servidor.
- O rate limiter atual é por processo; antes de escalar réplicas, quotas de segurança devem migrar para armazenamento compartilhado.

## Modelo e independência de provedor

O núcleo, identidade, autenticação, memória, planejamento determinístico, ferramentas e avaliação não dependem de Gemini nem de outro fornecedor. O adaptador externo é opcional e substituível. Sem credenciais externas, o runtime usa o caminho local disponível; o classificador de intenções e o decodificador local não devem ser descritos como um LLM geral equivalente aos modelos hospedados. O Transformer experimental em `training/generative` não é o modelo padrão de produção.

## Evolução e publicação

A evolução começa com uma falha reproduzível, cria um teste, altera uma branch isolada e compara o candidato com avaliações congeladas e regressões. Mudanças sensíveis permanecem para revisão humana. O fluxo não deve publicar diretamente em produção nem fazer deploy como consequência implícita de um benchmark aprovado.

O workflow iOS deve:
- gerar o projeto a partir de `project.yml`;
- compilar para simulador;
- compilar para dispositivo físico com assinatura desativada;
- validar executável, Info.plist e Bundle ID;
- empacotar e testar a integridade do ZIP IPA;
- publicar o artefato temporário para assinatura/sideload no SideStore.

Um IPA sem assinatura não é instalável diretamente: precisa ser assinado pelo SideStore ou por outro método legítimo de assinatura.

## Critérios de aceite

- [ ] Instalação nova registra-se e usa a API privada.
- [ ] Trocar o host da API provoca novo registro da mesma instalação nesse host, sem reutilizar o estado de registro anterior.
- [ ] Duas instalações não leem nem excluem memórias uma da outra.
- [ ] A memória recuperada é contexto não confiável.
- [ ] Autoevolução é negada por padrão e só inicia após concessão do proprietário.
- [ ] CI Python e testes PostgreSQL passam.
- [ ] Build iOS de simulador e dispositivo passa.
- [ ] IPA contém o app esperado, executável válido e Bundle ID correto.
- [ ] Instalação real no iPhone e teste ponta a ponta são confirmados separadamente do build automatizado.

## Estado desta entrega

Esta branch implementa a associação do estado de registro do Keychain ao host HTTPS e fortalece a validação estrutural do IPA. A compilação automatizada, a instalação no iPhone, o funcionamento do serviço hospedado e a validação de ponta a ponta ainda precisam ser verificados nesta branch antes de declarar o sistema pronto.
