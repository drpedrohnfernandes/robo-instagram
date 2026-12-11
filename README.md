# Robô de postagens do Instagram, do Threads e do YouTube

Publica sozinho, pela API oficial do Instagram, do Threads e do YouTube, o que estiver na `agenda.csv`.
Roda sozinho no GitHub Actions (confere a agenda a cada 5 minutos), sem custo.

## Como agendar

1. Coloque o arquivo (vídeo .mp4 ou imagem .jpg) na pasta `midia/`.
2. Acrescente uma linha na `agenda.csv`.

| Coluna | O que colocar |
|---|---|
| data | `03/12/2026` |
| hora | `18:30` (horário da Bahia) |
| tipo | `reel`, `story`, `carrossel`, `foto`, `threads` ou `youtube` |
| modo | `auto` (publica sozinho) ou `rascunho` (só te avisa) |
| arquivos | nome do arquivo em `midia/`; no carrossel, separe com `;` |
| legenda | texto do post, com no máximo 5 hashtags |
| capa | imagem de capa do Reel (opcional) |
| link | link da figurinha do Story (vira rascunho) |
| enquete | opções separadas por `\|` (vira rascunho) |
| status, id_publicado | o robô preenche |
| obs | anotação livre |
| titulo | título do Short no YouTube (só no tipo `youtube`) |
| playlist | playlist do YouTube (só no tipo `youtube`) |

## Threads

Linha com tipo `threads` vai para o Threads, não para o Instagram.

> **Desde 11/12/2026 o Threads é publicado pelo Metricool**, a pedido do Dr. Pedro, porque o
> agendador do GitHub atrasava até 6 horas e posts se perdiam. As linhas de Threads que
> estavam na fila ficaram com status `movido para o Metricool` (o robô pula linha com
> status). Novos posts do Threads devem ser agendados no Metricool, não aqui.

- **legenda:** o texto do post, até 500 caracteres. Para um fio, separe os
  posts com uma linha só com `---`; o robô publica o primeiro e responde a ele
  com os seguintes, na ordem.
- **arquivos:** opcional. Uma imagem (JPEG ou PNG) ou vídeo vai junto com o
  primeiro post; de 2 a 20 viram carrossel.
- **link:** opcional, vira a prévia de link do primeiro post (só quando não há
  imagem).
- `modo` `rascunho` abre um lembrete com o texto pronto para você postar à mão.
- O token do Threads (segredo `THREADS_TOKEN`) vale 60 dias e o robô o renova
  sozinho todo dia às 8h. Se ele parar de funcionar, o robô abre um lembrete.

## YouTube (Shorts)

Linha com tipo `youtube` sobe o vídeo como Short no canal do YouTube.

- **arquivos:** um vídeo só (o mesmo .mp4 do Reel). Vertical e com até 3 minutos
  vira Short automaticamente.
- **titulo:** até 100 caracteres. Se ficar vazio, o robô usa a 1ª linha da legenda.
  Escreva do jeito que o paciente pesquisa (ex.: "TDAH em adulto: como é o diagnóstico?").
- **playlist:** nome da playlist do canal (ex.: `TDAH`, `Ansiedade`, `Burnout`). O robô cria a
  playlist se ela não existir. Para mais de uma, separe com `;`.
- Depois de publicar, o robô deixa um comentário com o link do WhatsApp (fixar o
  comentário só dá no YouTube Studio). Playlist e comentário pedem o escopo
  `youtube.force-ssl` no refresh token.
- **legenda:** vira a descrição do vídeo. O robô acrescenta `#Shorts` no fim se faltar.
- `modo` `rascunho` abre um lembrete com o vídeo, o título e a descrição para você subir à mão.
- Enquanto o projeto da API não passar pela auditoria do YouTube, o vídeo sobe
  como **privado**. O robô avisa com um lembrete e o link para deixar público no
  YouTube Studio.

## Regras do robô

- **auto:** publica na hora marcada (margem de uns 5 a 10 minutos).
- **rascunho**, ou Story com link ou enquete: não publica. Abre um lembrete
  (issue) com a arte, o link e as opções prontos para copiar. O aviso chega
  pelo aplicativo ou e-mail do GitHub.
- Post vencido há mais de 6 horas não sai sozinho: fica como `perdido` e você é avisado.
- No máximo 3 posts por rodada.
- Qualquer erro vira lembrete, com o motivo.

## Limites da API

- Imagens só em JPEG. Vídeo em MP4 ou MOV, até 300 MB na API e 100 MB por
  arquivo no GitHub.
- Story não aceita figurinha de link, enquete nem local.
- Carrossel de fotos não aceita música pela API. Por isso o padrão é o
  carrossel em modo `auto`: o robô publica sozinho os slides e a legenda, sem
  música. Só quando um post específico precisar de música ele entra como
  `rascunho`, e aí o robô avisa para você publicar à mão.

## Segredos (Settings > Secrets and variables > Actions)

- `IG_TOKEN`: token de acesso de longa duração
- `THREADS_TOKEN`: token de longa duração do Threads (gerado no app da Meta, caso de uso Threads > Configurações > Gerador de token)
- O ID da conta do Instagram fica no próprio agendador (não é sigiloso)
- `YT_CLIENT_ID`, `YT_CLIENT_SECRET` e `YT_REFRESH_TOKEN`: credencial OAuth da
  API do YouTube (Google Cloud), com permissão `youtube.upload`
- `FB_APP_ID` e `FB_APP_SECRET`: opcionais, para avisar antes do token vencer

## TikTok (Reels publicados pelo Metricool)

A ação **Levar Reels para o TikTok** roda de hora em hora e reserva um Reel
para cada horário de hoje e de amanhã (12h e 19h da Bahia; para mudar, crie a
variável `TIKTOK_HORAS`, ex.: `11:30,18:30`). O post sai publicado no TikTok
@drpedrohnfernandes pelo Metricool, com a legenda do Instagram.

- Ordem: primeiro os Reels da `agenda.csv` com status `publicado`, do mais
  antigo para o mais novo; depois os Reels antigos da conta do Instagram, do
  mais novo para o mais antigo (arquivo `ig-<id>.mp4`, legenda original).
- Tudo fica anotado em `tiktok.csv` (nunca repete). Status:
  `pronto` (vídeo e legenda prontos, falta agendar), `agendado` (já está no
  Metricool), `erro` (o robô tenta de novo). Linhas `rascunho` são do tempo em
  que o robô mandava rascunhos para a caixa de entrada.
- Com o plano **Advanced** do Metricool (tem API): crie o segredo
  `METRICOOL_TOKEN` (Metricool > Configurações da conta > API) e a variável
  `METRICOOL_USER_ID` (o `userId=` do endereço do Metricool). O robô agenda
  sozinho.
- Plano Starter (o atual, sem API): o robô deixa as linhas `pronto` e a tarefa
  "Agendar Reels do TikTok no Metricool" do Claude (8h47 e 16h47) agenda no
  Metricool as que têm horário no futuro. `pronto` com horário passado = já saiu.
- Reels antigos do Instagram ficam guardados num ramo `tiktok-midia/<arquivo>`
  até serem agendados (o Metricool copia o vídeo); depois o robô apaga o ramo.

## Testar sem publicar

Aba Actions > Publicar no Instagram > Run workflow, com "Só simular" marcado.
