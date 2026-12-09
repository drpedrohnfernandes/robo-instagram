#!/usr/bin/env python3
"""Leva os Reels já publicados no Instagram para o TikTok, pelo Metricool.

Dois Reels por dia (12h e 19h, horário da Bahia), já publicados com a legenda.
Primeiro vão os Reels da agenda.csv com status "publicado", do mais antigo
para o mais novo. Quando eles acabam, o robô busca na conta do Instagram os
Reels antigos (do mais novo para o mais antigo), com a legenda original.

A cada rodada o robô olha os horários de hoje e de amanhã que ainda não têm
Reel e reserva um para cada horário, anotando em tiktok.csv:

- Com o segredo METRICOOL_TOKEN (plano Advanced, que tem API), o robô já
  agenda o post no Metricool e anota "agendado".
- Sem ele (plano Starter), o robô deixa o post "pronto" (vídeo com endereço
  público, legenda e horário). Uma tarefa do Claude, duas vezes por dia, lê as
  linhas "pronto" com horário no futuro e agenda no Metricool (confere antes
  no Metricool para não duplicar). Ela não mexe neste repositório.

O que já foi para o TikTok fica em tiktok.csv, para nunca repetir.
Só usa a biblioteca padrão do Python.
"""
import csv
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from publicar import FUSO, Erro, abrir_lembrete, http, ig  # noqa: E402

AGENDA = os.environ.get("AGENDA", "agenda.csv")
FILA = os.environ.get("FILA_TIKTOK", "tiktok.csv")
SIMULAR = os.environ.get("SIMULAR", "") == "1"
METRICOOL = "https://app.metricool.com/api"
BLOG_ID = os.environ.get("METRICOOL_BLOG_ID", "") or "7826781"
# Horários do dia em que sai um Reel (horário da Bahia = São Paulo).
HORAS = sorted(
    tuple(map(int, h.strip().split(":")))
    for h in (os.environ.get("TIKTOK_HORAS", "") or "12:00,19:00").split(",") if h.strip())
DIAS_A_FRENTE = 2               # reserva os horários de hoje e de amanhã
FOLGA = timedelta(minutes=20)   # horário mais perto que isso já não dá para agendar
COLUNAS = ["arquivo", "enviado_em", "status", "publish_id", "obs", "legenda",
           "agendado_para", "url"]
OCUPA = {"pronto", "agendado", "publicado"}
FORMATO = "%d/%m/%Y %H:%M"
MB = 1024 * 1024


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


def quando(linha):
    try:
        return datetime.strptime(linha.get("agendado_para") or "", FORMATO).replace(tzinfo=FUSO)
    except ValueError:
        return None


def horarios_livres(fila, agora):
    """Horários de hoje e amanhã, ainda no futuro, que não têm Reel reservado."""
    ocupados = {l.get("agendado_para") for l in fila if l.get("status") in OCUPA}
    livres = []
    for d in range(DIAS_A_FRENTE):
        dia = (agora + timedelta(days=d)).date()
        for h, m in HORAS:
            dt = datetime(dia.year, dia.month, dia.day, h, m, tzinfo=FUSO)
            if dt > agora + FOLGA and dt.strftime(FORMATO) not in ocupados:
                livres.append(dt)
    return livres


def proximos_da_agenda(agenda, fila):
    """Reels já publicados pela agenda que ainda não foram ao TikTok, do mais antigo."""
    feitos = {l["arquivo"] for l in fila if l.get("status") != "erro"}
    reels = []
    for l in agenda:
        if (l.get("tipo") or "").strip() != "reel" or (l.get("status") or "").strip() != "publicado":
            continue
        arquivo = (l.get("arquivos") or "").split(";")[0].strip()
        if not arquivo or arquivo in feitos:
            continue
        dt = datetime.strptime(f"{l['data'].strip()} {l['hora'].strip()}", "%d/%m/%Y %H:%M")
        reels.append((dt, arquivo, (l.get("legenda") or "").strip()))
    return sorted(reels)


def reels_do_instagram(agenda, fila):
    """Reels da conta do Instagram que não vieram pela agenda nem foram ao TikTok.

    Do mais novo para o mais antigo. Cada um vira o arquivo "ig-<id>.mp4".
    """
    if not (os.environ.get("IG_TOKEN") and os.environ.get("IG_USER_ID")):
        print("TikTok: sem IG_TOKEN/IG_USER_ID, não dá para buscar os Reels antigos")
        return []
    feitos = {l["arquivo"] for l in fila if l.get("status") != "erro"}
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
            if not m.get("media_url"):
                # O Instagram não entrega o vídeo de alguns Reels (por exemplo,
                # com música do catálogo). Esses ficam de fora, para não travar a fila.
                print(f"   pulando {m.get('permalink') or m['id']}: o Instagram não entrega o vídeo")
                continue
            reels.append(m)
        prox = (resp.get("paging") or {}).get("next")
        if not prox:
            break
        resp = http("GET", prox)
    return sorted(reels, key=lambda m: m.get("timestamp", ""), reverse=True)


# ---------- Vídeo com endereço público ----------

def url_do_repo(arquivo):
    repo = os.environ.get("GITHUB_REPOSITORY", "drpedrohnfernandes/robo-instagram")
    ref = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                         text=True).stdout.strip() or "main"
    return f"https://raw.githubusercontent.com/{repo}/{ref}/midia/{urllib.parse.quote(arquivo)}"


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


def hospedar(arquivo, url_ig):
    """Guarda o Reel do Instagram num ramo próprio (tiktok-midia/<arquivo>) e
    devolve o endereço público fixo. O endereço do Instagram expira; este não.
    O ramo é apagado depois que o post é agendado (o Metricool copia o vídeo)."""
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if not (repo and token):
        raise Erro("falta GITHUB_REPOSITORY/GITHUB_TOKEN para guardar o vídeo")
    caminho = baixar(url_ig)
    pasta = tempfile.mkdtemp()
    os.replace(caminho, os.path.join(pasta, arquivo))
    git = lambda *a: subprocess.run(["git", "-C", pasta, *a], check=True,  # noqa: E731
                                    capture_output=True, text=True).stdout.strip()
    try:
        git("init", "-q")
        git("-c", "user.name=robo-instagram", "-c", "user.email=robo@users.noreply.github.com",
            "add", arquivo)
        git("-c", "user.name=robo-instagram", "-c", "user.email=robo@users.noreply.github.com",
            "commit", "-q", "-m", f"Vídeo para o TikTok: {arquivo}")
        git("push", "-q", "-f", f"https://x-access-token:{token}@github.com/{repo}.git",
            f"HEAD:refs/heads/tiktok-midia/{arquivo}")
        sha = git("rev-parse", "HEAD")
    except subprocess.CalledProcessError as e:
        raise Erro(f"não consegui guardar o vídeo no GitHub: {e.stderr[-300:]}") from None
    return f"https://raw.githubusercontent.com/{repo}/{sha}/{arquivo}"


def apagar_ramos(fila):
    """Apaga os ramos tiktok-midia/ dos posts que já estão no Metricool
    (agendados pela API, ou "pronto" cujo horário já passou)."""
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if SIMULAR or not (repo and token):
        return
    cab = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    for l in fila:
        dt = quando(l)
        no_metricool = l.get("status") in ("agendado", "publicado") or (
            l.get("status") == "pronto" and dt and dt < datetime.now(FUSO) - timedelta(hours=2))
        if no_metricool and l["arquivo"].startswith("ig-") \
                and "raw.githubusercontent.com" in (l.get("url") or ""):
            ref = f"heads/tiktok-midia/{l['arquivo']}"
            req = urllib.request.Request(
                f"https://api.github.com/repos/{repo}/git/refs/{urllib.parse.quote(ref)}",
                method="DELETE", headers=cab)
            try:
                urllib.request.urlopen(req, timeout=60).close()
                print(f"   ramo tiktok-midia/{l['arquivo']} apagado")
            except urllib.error.HTTPError:
                pass                         # já não existe


# ---------- Metricool (só com o plano Advanced) ----------

def agendar_metricool(linha):
    """Agenda o post no Metricool pela API. Devolve o id do post."""
    dt = quando(linha)
    legenda = linha["legenda"] or "."
    corpo = {
        "publicationDate": {"dateTime": dt.strftime("%Y-%m-%dT%H:%M:%S"),
                            "timezone": "America/Sao_Paulo"},
        "text": legenda,
        "providers": [{"network": "tiktok"}],
        "autoPublish": True, "draft": False,
        "media": [linha["url"]], "saveExternalMediaFiles": True,
        "tiktokData": {"title": legenda[:2200], "privacyOption": "PUBLIC_TO_EVERYONE",
                       "disableComment": False, "disableDuet": False, "disableStitch": False,
                       "autoAddMusic": False, "isAigc": False},
    }
    q = urllib.parse.urlencode({"blogId": BLOG_ID, "userId": os.environ["METRICOOL_USER_ID"]})
    resp = http("POST", f"{METRICOOL}/v2/scheduler/posts?{q}", corpo,
                {"X-Mc-Auth": os.environ["METRICOOL_TOKEN"]}, como_json=True)
    dados = resp.get("data") or resp
    if not dados.get("id"):
        raise Erro(f"o Metricool não agendou: {str(resp)[:300]}")
    return str(dados["id"])


# ---------- Rodada ----------

def rodar(agora=None):
    agora = agora or datetime.now(FUSO)
    fila = ler(FILA)
    api = bool(os.environ.get("METRICOOL_TOKEN") and os.environ.get("METRICOOL_USER_ID"))
    hoje = agora.strftime("%d/%m/%Y")
    if sum(l["enviado_em"].startswith(hoje) and l["status"] == "erro" for l in fila) >= 4:
        print("TikTok: falhas demais hoje; tenta de novo amanhã")
        return

    livres = horarios_livres(fila, agora)
    if not livres:
        print("TikTok: os horários de hoje e amanhã já têm Reel")
        apagar_ramos(fila)
        gravar(fila)
        return

    agenda = ler(AGENDA)
    candidatos = [l for l in fila if l.get("status") == "pronto" and not l.get("agendado_para")]
    candidatos += [{"arquivo": a, "legenda": leg, "status": "novo"}
                   for _, a, leg in proximos_da_agenda(agenda, fila)]
    antigos = None
    for dt in livres:
        if candidatos:
            linha = candidatos.pop(0)
        else:
            if antigos is None:
                antigos = reels_do_instagram(agenda, fila)
                print(f"TikTok: {len(antigos)} Reels antigos do Instagram ainda não foram ao TikTok")
            if not antigos:
                print("TikTok: nenhum Reel novo na fila")
                break
            m = antigos.pop(0)
            linha = {"arquivo": f"ig-{m['id']}.mp4", "legenda": (m.get("caption") or "").strip(),
                     "obs": m.get("permalink", ""), "status": "novo", "_ig": m}
        linha["agendado_para"] = dt.strftime(FORMATO)
        print(f"TikTok: {linha['arquivo']} -> {linha['agendado_para']}")
        if SIMULAR:
            print(f"   [simulação] legenda: {linha['legenda'][:80]!r}")
            continue
        nova = linha.get("status") == "novo"
        try:
            if not linha.get("url"):
                m = linha.pop("_ig", None)
                if m is None:
                    if not os.path.isfile(os.path.join("midia", linha["arquivo"])):
                        raise Erro(f"arquivo não encontrado em midia/: {linha['arquivo']}")
                    linha["url"] = url_do_repo(linha["arquivo"])
                elif not m.get("media_url"):
                    raise Erro("o Instagram não entregou o vídeo deste Reel (media_url vazio)")
                elif api:
                    linha["url"] = m["media_url"]   # o Metricool copia na hora
                else:
                    linha["url"] = hospedar(linha["arquivo"], m["media_url"])
            linha["enviado_em"] = agora.strftime(FORMATO)
            if api:
                linha["publish_id"] = agendar_metricool(linha)
                linha["status"] = "agendado"
            else:
                linha["status"] = "pronto"
        except Erro as e:
            linha.pop("_ig", None)
            linha.update(status="erro", obs=str(e)[:300], enviado_em=agora.strftime(FORMATO))
            if nova:
                fila.append(linha)
            gravar(fila)
            abrir_lembrete(f"TikTok: erro com {linha['arquivo']}",
                           f"{e}\n\nO robô tenta de novo na próxima rodada.")
            raise
        if nova:
            fila.append(linha)
        gravar(fila)
    apagar_ramos(fila)
    gravar(fila)


if __name__ == "__main__":
    try:
        rodar()
    except Erro as e:
        sys.exit(f"TikTok: {e}")
