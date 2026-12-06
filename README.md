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

## TikTok (Reels viram rascunho)

Todo dia, às 12h e às 19h (horário da Bahia), o robô pega o Reel mais antigo
que já saiu no Instagram e ainda não foi ao TikTok e manda para a caixa de
entrada do TikTok. Você recebe a notificação no app, cola a legenda e publica.
A legenda pronta chega num lembrete (issue) do GitHub.

- O que já foi enviado fica em `tiktok.csv` (o robô preenche). Para reenviar
  um Reel, apague a linha dele.
- Primeiro vão os Reels com status `publicado` na agenda. Quando acabam, o robô
  busca os Reels antigos da conta do Instagram (do mais novo para o mais antigo)
  e manda um por horário, com a legenda original (fica anotada em `tiktok.csv`).
- Sai um Reel em cada horário: por padrão às 12:00 e às 19:00 (dois por dia).
  Para mudar, crie a variável `TIKTOK_HORAS` (ex.: `11:30,18:30`).
- O TikTok aceita até 5 rascunhos pendentes por dia.
- Por que rascunho: o TikTok só deixa app sem auditoria publicar direto em
  conta privada, e não audita app feito para a própria conta.

### Configurar uma vez

1. Em developers.tiktok.com, crie um app (plataforma Web) com os produtos
   **Login Kit** e **Content Posting API**, escopos `user.info.basic` e
   `video.upload`. Cadastre um endereço de retorno (redirect URI) https.
2. Segredos (Settings > Secrets and variables > Actions):
   - `TIKTOK_CLIENT_KEY` e `TIKTOK_CLIENT_SECRET`: do app do TikTok
   - `GH_PAT`: token do GitHub (fine-grained, só este repositório, permissão
     *Secrets: read and write*), para o robô guardar o token do TikTok
3. Variável (aba Variables): `TIKTOK_REDIRECT_URI`, igual à cadastrada no app.
4. Actions > Conectar o TikTok > Run workflow, com o código vazio. Abra o link
   que aparece no log, autorize e copie o valor de `code=` do endereço final.
   Rode de novo colando esse código. Pronto: o segredo `TIKTOK_REFRESH_TOKEN`
   é criado e o robô o renova sozinho.
5. Teste: Actions > Levar Reels para o TikTok > Run workflow, com "Só simular".

## Testar sem publicar

Aba Actions > Publicar no Instagram > Run workflow, com "Só simular" marcado.
