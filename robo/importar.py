#!/usr/bin/env python3
"""Baixa mídias para a pasta midia/ (PNG vira JPEG, que é o que a API aceita).

LISTA: uma mídia por linha, no formato "nome-do-arquivo URL".
"""
import io
import os
import sys
import urllib.request
import zipfile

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
    if nome.lower().endswith(".zip"):
        # pacote do editor: midia/*.mp4|jpg + legenda.txt + linha_para_agenda.csv
        if dados[:2] != b"PK":
            sys.exit(f"{nome}: o link não devolveu um zip (veio outra coisa, {len(dados)} bytes)")
        os.makedirs("entrada", exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(dados)) as z:
            for item in z.infolist():
                base = os.path.basename(item.filename)
                if item.is_dir() or not base or base.startswith("."):
                    continue
                if base.lower().endswith((".mp4", ".mov", ".jpg", ".jpeg")):
                    alvo = os.path.join("midia", base)
                elif base.lower().endswith((".csv", ".txt")):
                    alvo = os.path.join("entrada", nome[:-4] + "-" + base)
                else:
                    print(f"ignorado {item.filename}")
                    continue
                if item.file_size > LIMITE:
                    sys.exit(f"{base}: acima do limite de 95 MB")
                with open(alvo, "wb") as f:
                    f.write(z.read(item))
                print(f"ok {alvo} ({item.file_size // 1024} KB)")
        continue
    destino = os.path.join("midia", nome)
    if nome.lower().endswith((".jpg", ".jpeg")):
        Image.open(io.BytesIO(dados)).convert("RGB").save(
            destino, "JPEG", quality=95, subsampling=0)
    else:
        with open(destino, "wb") as f:
            f.write(dados)
    print(f"ok {nome} ({os.path.getsize(destino) // 1024} KB)")
