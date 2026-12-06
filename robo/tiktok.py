#!/usr/bin/env python3
"""Leva os Reels já publicados no Instagram para o TikTok, dois por dia.

Primeiro pega na agenda.csv os Reels com status "publicado", do mais antigo
para o mais novo. Quando eles acabam, busca na conta do Instagram os Reels
antigos (do mais novo para o mais antigo). Manda o próximo para a caixa de
entrada do TikTok
(rascunho). Você recebe a notificação no app do TikTok, cola a legenda e
publica. A legenda pronta chega num lembrete (issue) do GitHub.

O que já foi enviado fica anotado em tiktok.csv, para nunca repetir.
Só usa a biblioteca padrão do Python (o PyNaCl é opcional, para renovar o
segredo do token sozinho).
"""
import base64
import csv
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from publicar import FUSO, Erro, abrir_lembrete, http, ig  # noqa: E402

API = "https://open.tiktokapis.com/v2"
AGENDA = os.environ.get("AGENDA", "agenda.csv")
FILA = os.environ.get("FILA_TIKTOK", "tiktok.csv")
SIMULAR = os.environ.get("SIMULAR", "") == "1"
# Horários do dia em que sai um Reel (horário da Bahia = São Paulo).
# Um Reel por horário: "12:00,19:00" dá dois por dia.
HORAS = sorted(
    tuple(map(int, h.strip().split(":")))
    for h in (os.environ.get("TIKTOK_HORAS", "") or "12:00,19:00").split(",") if h.strip())
COLUNAS = ["arquivo", "enviado_em", "status", "publish_id", "obs", "legenda"]
MB = 1024 * 1024
PEDACO = 10 * MB                 # o TikTok aceita pedaços de 5 a 64 MB


# ---------- Token ----------

def renovar_token():
    """Troca o refresh token por um access token (que vale 24 horas)."""
    faltando = [v for v in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET",
                            "TIKTOK_REFRESH_TOKEN") if not os.environ.get(v)]
    if faltando:
        raise Erro("faltam os segredos: " + ", ".join(faltando))
    resp = http("POST", f"{API}/oauth/token/", {
        "client_key": os.environ["TIKTOK_CLIENT_KEY"],
        "client_secret": os.environ["TIKTOK_CLIENT_SECRET"],
        "grant_type": "refresh_token",
        "refresh_token": os.environ["TIKTOK_REFRESH_TOKEN"],
    })
    if "access_token" not in resp:
        raise Erro(f"o TikTok não renovou o token: {resp.get('error_description') or resp}")
    novo = resp.get("refresh_token")
    if novo and novo != os.environ["TIKTOK_REFRESH_TOKEN"]:
        guardar_refresh_token(novo, int(resp.get("refresh_expires_in", 0)) // 86400)
    return resp["access_token"]


def guardar_refresh_token(token, dias):
    """Grava o refresh token novo no segredo TIKTOK_REFRESH_TOKEN.

    Precisa do segredo GH_PAT (token do GitHub com permissão de escrever
    segredos neste repositório). Sem ele, o robô só avisa.
    """
    pat = os.environ.get("GH_PAT")
    repo = os.environ.get("GITHUB_REPOSITORY")
    try:
        from nacl import encoding, public
    except ImportError:
        public = None
    if not (pat and repo and public):
        abrir_lembrete("Atualize o token do TikTok",
                       "O TikTok entregou um refresh token novo e o robô não conseguiu "
                       "gravar sozinho (falta o segredo GH_PAT). Rode a ação "
                       "\"Conectar o TikTok\" de novo para gerar outro.")
        return
    cab = {"Authorization": f"Bearer {pat}", "Accept": "application/vnd.github+json"}
    chave = http("GET", f"https://api.github.com/repos/{repo}/actions/secrets/public-key",
                 cabecalhos=cab)
    caixa = public.SealedBox(public.PublicKey(chave["key"].encode(), encoding.Base64Encoder()))
    cifrado = base64.b64encode(caixa.encrypt(token.encode())).decode()
    http("PUT", f"https://api.github.com/repos/{repo}/actions/secrets/TIKTOK_REFRESH_TOKEN",
         {"encrypted_value": cifrado, "key_id": chave["key_id"]}, cab, como_json=True)
    print(f"refresh token do TikTok atualizado no segredo (vale {dias} dias)")


def tk(token, caminho, dados):
    resp = http("POST", f"{API}/{caminho}", dados,
                {"Authorization": f"Bearer {token}"}, como_json=True)
    erro = resp.get("error") or {}
    if erro.get("code") not in (None, "ok"):
        raise Erro(f"TikTok: {erro.get('code')}: {erro.get('message')}")
    return resp.get("data") or {}


# ---------- Envio ----------

def pedacos(tamanho):
    """Tamanho do pedaço e quantidade, pelas regras do TikTok."""
    if tamanho <= 64 * MB:
        return tamanho, 1
    return PEDACO, tamanho // PEDACO   # o último pedaço leva o que sobrar


def enviar(token, caminho, legenda=""):
    tamanho = os.path.getsize(caminho)
    pedaco, total = pedacos(tamanho)
    corpo = {"source_info": {
        "source": "FILE_UPLOAD", "video_size": tamanho,
        "chunk_size": pedaco, "total_chunk_count": total}}
    if legenda:
        # A documentação do rascunho de vídeo não cita legenda (só a de foto).
        # Tentamos mandar mesmo assim; se o TikTok recusar, vai sem legenda.
        corpo["post_info"] = {"title": legenda[:2200], "description": legenda[:4000]}
    try:
        dados = tk(token, "post/publish/inbox/video/init/", corpo)
    except Erro as e:
        if "post_info" not in corpo:
            raise
        print(f"   o TikTok não aceitou a legenda no rascunho ({e}); enviando sem")
        corpo.pop("post_info")
        dados = tk(token, "post/publish/inbox/video/init/", corpo)
    url, publish_id = dados["upload_url"], dados["publish_id"]
    tipo = "video/quicktime" if caminho.lower().endswith(".mov") else "video/mp4"
    with open(caminho, "rb") as f:
        for i in range(total):
            inicio = i * pedaco
            fim = tamanho if i == total - 1 else inicio + pedaco
            f.seek(inicio)
            corpo = f.read(fim - inicio)
            req = urllib.request.Request(url, data=corpo, method="PUT", headers={
                "Content-Type": tipo, "Content-Length": str(len(corpo)),
                "Content-Range": f"bytes {inicio}-{fim - 1}/{tamanho}"})
            try:
                urllib.request.urlopen(req, timeout=300).close()
            except urllib.error.HTTPError as e:
                raise Erro(f"envio do pedaço {i + 1}/{total} falhou: HTTP {e.code} "
                           f"{e.read().decode(errors='replace')[:200]}") from None
    return publish_id


def esperar(token, publish_id):
    for _ in range(40):                    # até ~10 min
        d = tk(token, "post/publish/status/fetch/", {"publish_id": publish_id})
        st = d.get("status")
        if st in ("SEND_TO_USER_INBOX", "PUBLISH_COMPLETE"):
            return st
        if st == "FAILED":
            raise Erro(f"o TikTok recusou o vídeo: {d.get('fail_reason') or 'sem detalhe'}")
        time.sleep(15)
    raise Erro("o TikTok não terminou de processar o vídeo em 10 minutos")


# ---------- Fila ----------

def ler(caminho):
    if not os.path.exists(caminho):
        return []
    with open(caminho, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def gravar(linhas):
    with open(FILA, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUNAS, extrasaction="ignore")
        w.writeheader()
        w.writerows(linhas)


def reels_do_instagram(agenda, fila):
    """Reels da conta do Instagram que não vieram pela agenda nem foram ao TikTok.

    Do mais novo para o mais antigo. Cada um vira o arquivo "ig-<id>.mp4".
    """
    if not (os.environ.get("IG_TOKEN") and os.environ.get("IG_USER_ID")):
        print("TikTok: sem IG_TOKEN/IG_USER_ID, não dá para buscar os Reels antigos")
        return []
    feitos = {l["arquivo"] for l in fila}
    da_agenda = {(l.get("id_publicado") or "").strip() for l in agenda}
    resp = ig("GET", f"{os.environ['IG_USER_ID']}/media", limit=100,
              fields="id,caption,media_type,media_product_type,media_url,permalink,timestamp")
    reels = []
    for _ in range(30):                       # até ~3000 posts
        for m in resp.get("data", []):
            if m.get("media_product_type") != "REELS" or m.get("media_type") != "VIDEO":
                continue
            if m["id"] in da_agenda or f"ig-{m['id']}.mp4" in feitos:
                continue
            reels.append(m)
        prox = (resp.get("paging") or {}).get("next")
        if not prox:
            break
        resp = http("GET", prox)
    return sorted(reels, key=lambda m: m.get("timestamp", ""), reverse=True)


def baixar(url):
    req = urllib.request.Request(url, headers={"User-Agent": "robo-instagram"})
    arq = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
    try:
        with urllib.request.urlopen(req, timeout=300) as r, arq:
            while bloco := r.read(MB):
                arq.write(bloco)
    except urllib.error.URLError as e:
        raise Erro(f"não consegui baixar o Reel do Instagram: {e}") from None
    return arq.name


def proximo(agenda, fila):
    """O Reel mais antigo já publicado pela agenda que ainda não foi ao TikTok."""
    feitos = {l["arquivo"] for l in fila}
    reels = []
    for l in agenda:
        if (l.get("tipo") or "").strip() != "reel" or (l.get("status") or "").strip() != "publicado":
            continue
        arquivo = (l.get("arquivos") or "").split(";")[0].strip()
        if not arquivo or arquivo in feitos:
            continue
        quando = datetime.strptime(f"{l['data'].strip()} {l['hora'].strip()}", "%d/%m/%Y %H:%M")
        reels.append((quando, arquivo, (l.get("legenda") or "").strip()))
    return min(reels) if reels else None


def enviados_hoje(fila, agora):
    hoje = agora.strftime("%d/%m/%Y")
    return sum(l["enviado_em"].startswith(hoje) and l["status"] != "erro" for l in fila)


def horarios_vencidos(agora):
    """Quantos horários do dia já chegaram."""
    return sum((agora.hour, agora.minute) >= hm for hm in HORAS)


def rodar(agora=None):
    agora = agora or datetime.now(FUSO)
    fila = ler(FILA)
    forcar = os.environ.get("FORCAR", "") == "1"
    if not forcar:
        vencidos = horarios_vencidos(agora)
        if vencidos == 0:
            print("TikTok: ainda não deu o primeiro horário do dia")
            return
        if enviados_hoje(fila, agora) >= vencidos:
            print("TikTok: o Reel deste horário já foi enviado")
            return
        hoje = agora.strftime("%d/%m/%Y")
        if sum(l["enviado_em"].startswith(hoje) and l["status"] == "erro" for l in fila) >= 2 * len(HORAS):
            print("TikTok: falhas demais hoje; tenta de novo amanhã")
            return
    agenda = ler(AGENDA)
    item = proximo(agenda, fila)
    origem = ""
    if item:
        _, arquivo, legenda = item
        caminho = os.path.join("midia", arquivo)
        if not os.path.isfile(caminho):
            raise Erro(f"arquivo não encontrado em midia/: {arquivo}")
    else:
        antigos = reels_do_instagram(agenda, fila)
        print(f"TikTok: {len(antigos)} Reels antigos do Instagram ainda não foram ao TikTok")
        if not antigos:
            print("TikTok: nenhum Reel novo na fila")
            return
        m = antigos[0]
        arquivo, legenda, caminho = f"ig-{m['id']}.mp4", (m.get("caption") or "").strip(), None
        origem = m.get("permalink", "")
    print(f"TikTok: enviando {arquivo} {origem}")
    if SIMULAR:
        if caminho:
            print(f"   [simulação] {arquivo} ({os.path.getsize(caminho) // 1024} KB), "
                  f"pedaços: {pedacos(os.path.getsize(caminho))}")
        else:
            print(f"   [simulação] {arquivo}, postado em {m.get('timestamp')}: {legenda[:80]!r}")
        return
    registro = {"arquivo": arquivo, "enviado_em": agora.strftime("%d/%m/%Y %H:%M"),
                "legenda": legenda, "obs": origem}
    try:
        if not caminho:
            if not m.get("media_url"):
                raise Erro("o Instagram não entregou o vídeo deste Reel (media_url vazio)")
            caminho = baixar(m["media_url"])
        token = renovar_token()
        publish_id = enviar(token, caminho, legenda)
        registro["publish_id"] = publish_id
        registro["status"] = "rascunho" if esperar(token, publish_id) == "SEND_TO_USER_INBOX" else "publicado"
    except Erro as e:
        registro.update(status="erro", obs=str(e)[:300])
        fila.append(registro)
        gravar(fila)
        abrir_lembrete(f"TikTok: erro ao enviar {arquivo}",
                       f"{e}\n\nO robô tenta de novo na próxima rodada.")
        raise
    fila.append(registro)
    gravar(fila)
    abrir_lembrete(f"TikTok: Reel pronto para publicar ({arquivo})",
                   "O vídeo está na caixa de entrada do TikTok. Abra a notificação no app, "
                   "cole a legenda abaixo e publique.\n\n**Legenda:**\n\n" + legenda[:2200])


def entrar(code):
    """Troca o código do login do TikTok pelo refresh token e grava no segredo."""
    resp = http("POST", f"{API}/oauth/token/", {
        "client_key": os.environ["TIKTOK_CLIENT_KEY"],
        "client_secret": os.environ["TIKTOK_CLIENT_SECRET"],
        "code": urllib.parse.unquote(code.strip()),
        "grant_type": "authorization_code",
        "redirect_uri": os.environ["TIKTOK_REDIRECT_URI"],
    })
    if "refresh_token" not in resp:
        sys.exit(f"o TikTok não aceitou o código: {resp.get('error_description') or resp}")
    print("conectado. escopos:", resp.get("scope"))
    if os.environ.get("TIKTOK_REFRESH_TOKEN") == resp["refresh_token"]:
        return
    if not os.environ.get("GH_PAT"):
        sys.exit("falta o segredo GH_PAT para gravar o token. Veja o README.")
    guardar_refresh_token(resp["refresh_token"], int(resp.get("refresh_expires_in", 0)) // 86400)


def link_de_login():
    q = urllib.parse.urlencode({
        "client_key": os.environ["TIKTOK_CLIENT_KEY"],
        "scope": "user.info.basic,video.upload",
        "response_type": "code",
        "redirect_uri": os.environ["TIKTOK_REDIRECT_URI"],
        "state": "robo",
    })
    print("Abra este link, autorize, e copie o valor de code= do endereço final:\n")
    print("https://www.tiktok.com/v2/auth/authorize/?" + q)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "login":
        codigo = os.environ.get("CODIGO", "")
        entrar(codigo) if codigo else link_de_login()
        sys.exit(0)
    if not SIMULAR and not os.environ.get("TIKTOK_REFRESH_TOKEN"):
        print("TikTok: aguardando configuração (falta TIKTOK_REFRESH_TOKEN)")
        sys.exit(0)
    try:
        rodar()
    except Erro as e:
        sys.exit(f"TikTok: {e}")
