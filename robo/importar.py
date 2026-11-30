#!/usr/bin/env python3
"""Baixa mídias para a pasta midia/ (PNG vira JPEG, que é o que a API aceita).

LISTA: uma mídia por linha, no formato "nome-do-arquivo URL".
"""
import io
import os
import sys
import urllib.request

from PIL import Image

LIMITE = 95 * 1024 * 1024   # o GitHub recusa arquivos acima de 100 MB

for linha in os.environ.get("LISTA", "").replace(";", "\n").splitlines():
    linha = linha.strip()
    if not linha:
        continue
    nome, url = linha.split(None, 1)
    if "/" in nome or nome.startswith("."):
        sys.exit(f"nome inválido: {nome}")
    req = urllib.request.Request(url, headers={"User-Agent": "robo-instagram"})
    with urllib.request.urlopen(req, timeout=300) as r:
        dados = r.read()
    if len(dados) > LIMITE:
        sys.exit(f"{nome}: {len(dados) // 1048576} MB, acima do limite de 95 MB")
    if nome.lower().endswith((".mp4", ".mov")) and b"ftyp" not in dados[:16]:
        sys.exit(f"{nome}: o link não devolveu um vídeo (veio outra coisa, {len(dados)} bytes)")
    destino = os.path.join("midia", nome)
    if nome.lower().endswith((".jpg", ".jpeg")):
        Image.open(io.BytesIO(dados)).convert("RGB").save(
            destino, "JPEG", quality=95, subsampling=0)
    else:
        with open(destino, "wb") as f:
            f.write(dados)
    print(f"ok {nome} ({os.path.getsize(destino) // 1024} KB)")
