#!/usr/bin/env python3
"""Robô de postagens do Instagram e do Threads (@drpedrohnfernandes).

Lê agenda.csv, publica pela API oficial o que venceu (modo auto) e abre um
lembrete (issue no GitHub) para o que precisa de figurinha manual (rascunho).
Linhas do tipo "threads" vão para o Threads (texto, fio e imagens).
Só usa a biblioteca padrão do Python.
"""
import csv
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

FUSO = ZoneInfo("America/Bahia")
GRAPH = "https://graph.facebook.com/v26.0"
THREADS = "https://graph.threads.net/v1.0"
AGENDA = os.environ.get("AGENDA", "agenda.csv")
SIMULAR = os.environ.get("SIMULAR", "") == "1"
JANELA_HORAS = 6        # post vencido há mais que isso não sai sozinho
MAX_POR_RODADA = 3      # trava de segurança
COLUNAS = ["data", "hora", "tipo", "modo", "arquivos", "legenda", "capa",
           "link", "enquete", "status", "id_publicado", "obs", "responder_a"]
TIPOS = {"reel", "story", "carrossel", "foto", "threads"}
SEPARADOR_FIO = "---"   # na legenda do Threads, uma linha só com --- separa os posts do fio
LIMITE_THREADS = 500    # caracteres por post no Threads
VIDEO = (".mp4", ".mov")


class Erro(Exception):
    pass


def http(metodo, url, dados=None, cabecalhos=None, como_json=False):
    corpo = None
    cab = dict(cabecalhos or {})
    if dados is not None:
        if como_json:
            corpo = json.dumps(dados).encode()
            cab["Content-Type"] = "application/json"
        else:
            corpo = urllib.parse.urlencode(dados).encode()
    req = urllib.request.Request(url, data=corpo, method=metodo, headers=cab)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        texto = e.read().decode(errors="replace")
        try:
            msg = json.loads(texto).get("error", {}).get("message", texto)
        except ValueError:
            msg = texto
        raise Erro(f"HTTP {e.code}: {msg[:300]}") from None
    except urllib.error.URLError as e:
        raise Erro(f"sem conexão: {e.reason}") from None


# ---------- Instagram ----------

def ig(metodo, caminho, **params):
    params["access_token"] = os.environ["IG_TOKEN"]
    if metodo == "GET":
        return http("GET", f"{GRAPH}/{caminho}?{urllib.parse.urlencode(params)}")
    return http("POST", f"{GRAPH}/{caminho}", params)


def url_midia(arquivo):
    repo = os.environ["GITHUB_REPOSITORY"]
    ref = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                         text=True).stdout.strip() or "main"
    return (f"https://raw.githubusercontent.com/{repo}/{ref}/midia/"
            + urllib.parse.quote(arquivo))


def conferir_arquivos(arquivos):
    if not arquivos:
        raise Erro("coluna 'arquivos' vazia")
    for a in arquivos:
        if not os.path.isfile(os.path.join("midia", a)):
            raise Erro(f"arquivo não encontrado em midia/: {a}")


def criar_container(**params):
    if SIMULAR:
        print("   [simulação] container:", {k: v for k, v in params.items()})
        return "SIMULADO"
    return ig("POST", f"{os.environ['IG_USER_ID']}/media", **params)["id"]


def esperar_pronto(container):
    if SIMULAR:
        return
    for _ in range(30):                       # até ~10 min
        resp = ig("GET", container, fields="status_code,status")
        st = resp.get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            motivo = str(resp.get("status") or "sem detalhe")[:300]
            raise Erro(f"o Instagram recusou a mídia ({st}): {motivo}")
        time.sleep(20)
    raise Erro("a mídia não ficou pronta em 10 minutos")


def publicar(linha):
    tipo = linha["tipo"]
    arquivos = [a.strip() for a in linha["arquivos"].split(";") if a.strip()]
    conferir_arquivos(arquivos)
    legenda = linha["legenda"]
    eh_video = arquivos[0].lower().endswith(VIDEO)

    if tipo == "reel":
        p = dict(media_type="REELS", video_url=url_midia(arquivos[0]),
                 caption=legenda, share_to_feed="true")
        if linha["capa"]:
            conferir_arquivos([linha["capa"]])
            p["cover_url"] = url_midia(linha["capa"])
        c = criar_container(**p)
    elif tipo == "story":
        chave = "video_url" if eh_video else "image_url"
        c = criar_container(media_type="STORIES", **{chave: url_midia(arquivos[0])})
    elif tipo == "foto":
        c = criar_container(image_url=url_midia(arquivos[0]), caption=legenda)
    else:  # carrossel
        if not 2 <= len(arquivos) <= 10:
            raise Erro("carrossel precisa de 2 a 10 arquivos")
        filhos = []
        for a in arquivos:
            if a.lower().endswith(VIDEO):
                f = criar_container(media_type="VIDEO", video_url=url_midia(a),
                                    is_carousel_item="true")
            else:
                f = criar_container(image_url=url_midia(a), is_carousel_item="true")
            esperar_pronto(f)
            filhos.append(f)
        c = criar_container(media_type="CAROUSEL", caption=legenda,
                            children=",".join(filhos))
    esperar_pronto(c)
    if SIMULAR:
        return "SIMULADO"
    return ig("POST", f"{os.environ['IG_USER_ID']}/media_publish", creation_id=c)["id"]


# ---------- Threads ----------

def th(metodo, caminho, **params):
    params["access_token"] = os.environ["THREADS_TOKEN"]
    if metodo == "GET":
        return http("GET", f"{THREADS}/{caminho}?{urllib.parse.urlencode(params)}")
    return http("POST", f"{THREADS}/{caminho}", params)


def partes_do_fio(legenda):
    partes, atual = [], []
    for linha in legenda.splitlines():
        if linha.strip() == SEPARADOR_FIO:
            partes.append("\n".join(atual).strip())
            atual = []
        else:
            atual.append(linha)
    partes.append("\n".join(atual).strip())
    partes = [p for p in partes if p]
    if not partes:
        raise Erro("post do Threads sem texto (coluna 'legenda' vazia)")
    for i, p in enumerate(partes, start=1):
        if len(p) > LIMITE_THREADS:
            raise Erro(f"parte {i} do Threads tem {len(p)} caracteres (máximo {LIMITE_THREADS})")
    return partes


def th_container(**params):
    if SIMULAR:
        print("   [simulação] container do Threads:", params)
        return "SIMULADO"
    if not os.environ.get("THREADS_TOKEN"):
        raise Erro("falta o segredo THREADS_TOKEN")
    return th("POST", "me/threads", **params)["id"]


def th_esperar(container):
    if SIMULAR:
        return
    for _ in range(30):                       # até ~5 min
        resp = th("GET", container, fields="status,error_message")
        st = resp.get("status")
        if st in ("FINISHED", "PUBLISHED"):
            return
        if st in ("ERROR", "EXPIRED"):
            motivo = str(resp.get("error_message") or "sem detalhe")[:300]
            raise Erro(f"o Threads recusou o post ({st}): {motivo}")
        time.sleep(10)
    raise Erro("o post do Threads não ficou pronto em 5 minutos")


def th_publicar_container(container):
    th_esperar(container)
    if SIMULAR:
        return "SIMULADO"
    return th("POST", "me/threads_publish", creation_id=container)["id"]


def publicar_threads(linha):
    """Primeiro post com as imagens (opcional) e o link; os demais viram fio."""
    partes = partes_do_fio(linha["legenda"])
    arquivos = [a.strip() for a in linha["arquivos"].split(";") if a.strip()]
    if arquivos:
        conferir_arquivos(arquivos)
        if len(arquivos) > 20:
            raise Erro("o Threads aceita no máximo 20 imagens/vídeos por post")
    ids = []
    # responder_a: id de um post já publicado; o novo post entra como resposta a ele
    anterior = linha.get("responder_a") or None
    for i, texto in enumerate(partes):
        p = {"text": texto}
        if anterior:
            p["reply_to_id"] = anterior
        if i == 0 and linha["link"] and not arquivos:
            p["link_attachment"] = linha["link"]
        if i == 0 and len(arquivos) == 1:
            a = arquivos[0]
            if a.lower().endswith(VIDEO):
                p.update(media_type="VIDEO", video_url=url_midia(a))
            else:
                p.update(media_type="IMAGE", image_url=url_midia(a))
            c = th_container(**p)
        elif i == 0 and len(arquivos) > 1:
            filhos = []
            for a in arquivos:
                if a.lower().endswith(VIDEO):
                    f = th_container(media_type="VIDEO", video_url=url_midia(a),
                                     is_carousel_item="true")
                else:
                    f = th_container(media_type="IMAGE", image_url=url_midia(a),
                                     is_carousel_item="true")
                th_esperar(f)
                filhos.append(f)
            p.update(media_type="CAROUSEL", children=",".join(filhos))
            c = th_container(**p)
        else:
            p["media_type"] = "TEXT"
            c = th_container(**p)
        anterior = th_publicar_container(c)
        ids.append(anterior)
        if SIMULAR:
            anterior = f"SIMULADO-{i + 1}"
    return ";".join(ids)


def conferir_token_threads():
    """Renova o token do Threads uma vez por dia (ele vale 60 dias)."""
    if SIMULAR or not os.environ.get("THREADS_TOKEN"):
        return
    if datetime.now(FUSO).hour != 8 or datetime.now(FUSO).minute >= 5:
        return
    try:
        resp = http("GET", f"https://graph.threads.net/refresh_access_token?" + urllib.parse.urlencode(
            {"grant_type": "th_refresh_token", "access_token": os.environ["THREADS_TOKEN"]}))
    except Erro as e:
        print("não consegui renovar o token do Threads:", e)
        if "expired" in str(e).lower() or "validating access token" in str(e).lower():
            abrir_lembrete("Token do Threads inválido",
                           "O robô parou de publicar no Threads. Gere um token novo no app da "
                           "Meta (caso de uso Threads > Configurações > Gerador de token) e "
                           "atualize o segredo THREADS_TOKEN.")
        return
    dias = int(resp.get("expires_in", 0)) // 86400
    print(f"token do Threads renovado: vale mais {dias} dias")
    if resp.get("access_token") and resp["access_token"] != os.environ["THREADS_TOKEN"]:
        abrir_lembrete("Atualize o token do Threads",
                       "A Meta passou a entregar um token novo a cada renovação. Gere um token "
                       "no app da Meta (caso de uso Threads > Configurações > Gerador de token) "
                       f"e atualize o segredo THREADS_TOKEN. O atual vale mais {dias} dias.")


# ---------- Lembretes (issues do GitHub) ----------

def abrir_lembrete(titulo, texto):
    if SIMULAR or not os.environ.get("GITHUB_TOKEN"):
        print(f"   [lembrete] {titulo}\n{texto}\n")
        return
    repo = os.environ["GITHUB_REPOSITORY"]
    dono = repo.split("/")[0]
    http("POST", f"https://api.github.com/repos/{repo}/issues",
         {"title": titulo, "body": texto, "assignees": [dono]},
         {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
          "Accept": "application/vnd.github+json"}, como_json=True)


def texto_rascunho(linha):
    arquivos = [a.strip() for a in linha["arquivos"].split(";") if a.strip()]
    if linha["tipo"] == "threads":
        partes = ["Post do Threads para você publicar à mão. Cada bloco separado por "
                  "--- é um post do fio, na ordem.", ""]
    elif linha["tipo"] == "carrossel":
        partes = ["Carrossel para você postar com a música. Salve os slides na ordem "
                  "(toque e segure em cada imagem), monte o post e adicione a música.", ""]
    elif linha["tipo"] == "reel":
        partes = ["Este Reel precisa de você. Baixe o vídeo e poste.", ""]
    else:
        partes = ["Este Story precisa de você. Salve a arte, poste e adicione a figurinha.", ""]
    for i, a in enumerate(arquivos, start=1):
        try:
            u = url_midia(a)
        except KeyError:
            u = f"midia/{a}"
        if a.lower().endswith(VIDEO):
            partes.append(f"- Vídeo: {u}")
        else:
            partes += [f"**{i}.**", f"![{a}]({u})", ""]
    if linha["link"]:
        partes += ["", f"**Figurinha de link:** {linha['link']}"]
    if linha["enquete"]:
        opcoes = [o.strip() for o in linha["enquete"].split("|")]
        partes += ["", "**Enquete:** " + " / ".join(opcoes)]
    if linha["legenda"]:
        partes += ["", "**Legenda:**", linha["legenda"]]
    if linha["obs"]:
        partes += ["", f"**Obs.:** {linha['obs']}"]
    return "\n".join(partes)


# ---------- Agenda ----------

def precisa_de_voce(linha):
    """Figurinha de link/enquete não existe na API: vira rascunho sempre."""
    if linha["modo"] == "rascunho":
        return True
    if linha["tipo"] == "story" and (linha["link"] or linha["enquete"]):
        return True
    if linha["enquete"]:      # enquete na legenda: aguardando validação na API
        return True
    return False


def quando(linha):
    return datetime.strptime(f"{linha['data']} {linha['hora']}",
                             "%d/%m/%Y %H:%M").replace(tzinfo=FUSO)


def rodar(agora=None):
    agora = agora or datetime.now(FUSO)
    with open(AGENDA, newline="", encoding="utf-8") as f:
        linhas = list(csv.DictReader(f))
    for l in linhas:
        for c in COLUNAS:
            l[c] = (l.get(c) or "").strip()

    feitos = 0
    mudou = False
    for n, l in enumerate(linhas, start=2):
        if l["status"] or not l["data"]:
            continue
        rotulo = f"{l['tipo']} de {l['data']} {l['hora']}"
        try:
            if l["tipo"] not in TIPOS:
                raise Erro(f"tipo '{l['tipo']}' inválido (use reel, story, carrossel, foto ou threads)")
            hora = quando(l)
        except (Erro, ValueError) as e:
            l["status"] = f"erro: {e}"
            mudou = True
            abrir_lembrete(f"Erro na agenda (linha {n})", str(e))
            continue
        if hora > agora:
            continue
        if agora - hora > timedelta(hours=JANELA_HORAS):
            l["status"] = "perdido"
            mudou = True
            abrir_lembrete(f"Post não saiu: {rotulo}",
                           "O horário passou há mais de 6 horas e o robô não publicou "
                           "sozinho. Reagende na agenda (apague o status e mude a data).")
            continue
        if feitos >= MAX_POR_RODADA:
            break
        print(f"-> linha {n}: {rotulo}")
        try:
            if precisa_de_voce(l):
                abrir_lembrete(f"Hora de postar: {rotulo}", texto_rascunho(l))
                l["status"] = "lembrete enviado"
            else:
                if l["tipo"] == "threads":
                    l["id_publicado"] = publicar_threads(l)
                else:
                    l["id_publicado"] = publicar(l)
                l["status"] = "publicado"
        except Erro as e:
            l["status"] = f"erro: {e}"
            abrir_lembrete(f"Erro ao publicar: {rotulo}", str(e))
        mudou = True
        feitos += 1

    if mudou and not SIMULAR:
        with open(AGENDA, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLUNAS, extrasaction="ignore")
            w.writeheader()
            w.writerows(linhas)
    return linhas


def conferir_token():
    """Avisa quando o token está perto de vencer."""
    app = os.environ.get("FB_APP_ID"), os.environ.get("FB_APP_SECRET")
    if SIMULAR or not all(app) or not os.environ.get("IG_TOKEN"):
        return
    if datetime.now(FUSO).hour != 8 or datetime.now(FUSO).minute >= 5:
        return                                  # uma vez por dia (o robô confere a cada 5 min)
    try:
        d = http("GET", f"{GRAPH}/debug_token?" + urllib.parse.urlencode(
            {"input_token": os.environ["IG_TOKEN"],
             "access_token": f"{app[0]}|{app[1]}"}))["data"]
    except Erro as e:
        print("não consegui conferir o token:", e)
        return
    vence = d.get("expires_at") or 0
    if not d.get("is_valid"):
        abrir_lembrete("Token do Instagram inválido", "O robô parou de publicar. Gere um token novo.")
    elif vence and vence - time.time() < 7 * 86400:
        dias = int((vence - time.time()) // 86400)
        abrir_lembrete(f"Token do Instagram vence em {dias} dias",
                       "Gere um token novo e atualize o segredo IG_TOKEN.")


if __name__ == "__main__":
    if not SIMULAR:
        faltando = [v for v in ("IG_TOKEN", "IG_USER_ID", "GITHUB_REPOSITORY") if not os.environ.get(v)]
        if faltando:
            print("Aguardando configuração. Faltam os segredos: " + ", ".join(faltando))
            sys.exit(0)
    if os.environ.get("CONFERIR") == "1":
        try:
            conta = ig("GET", os.environ["IG_USER_ID"], fields="username,media_count")
            limite = ig("GET", f"{os.environ['IG_USER_ID']}/content_publishing_limit",
                        fields="quota_usage,config")
            print("ACESSO OK: conta @" + conta.get("username", "?"),
                  "| posts:", conta.get("media_count"), "| limite:", json.dumps(limite.get("data")))
        except Erro as e:
            sys.exit(f"ACESSO FALHOU: {e}")
        if os.environ.get("THREADS_TOKEN"):
            try:
                conta = th("GET", "me", fields="username")
                limite = th("GET", "me/threads_publishing_limit", fields="quota_usage,config")
                print("THREADS OK: conta @" + conta.get("username", "?"),
                      "| limite:", json.dumps(limite.get("data")))
            except Erro as e:
                sys.exit(f"THREADS FALHOU: {e}")
        else:
            print("THREADS: segredo THREADS_TOKEN não configurado")
        sys.exit(0)
    conferir_token()
    conferir_token_threads()
    rodar()
