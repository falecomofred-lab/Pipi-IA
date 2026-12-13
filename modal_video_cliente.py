"""CLIENTE DO VIDEO NA MODAL — o lado da Pipi
Venure · venure.com.br · 13/12/2026

Fala com o endpoint publicado pelo modal_pipi_video.py.

O QUE FICA GUARDADO, E ONDE
    modal_video.json   so o ENDERECO do gerador de video.
    O token e o MESMO da imagem e continua so no modal.json: um segredo,
    um arquivo. Trocar o token na Modal pede mudar um lugar, nao dois.

    O modal_video.json nao tem segredo, mas fica fora do GitHub do mesmo
    jeito (.gitignore): endereco de endpoint nao precisa ser publico.

POR QUE O LIMITE DE REDIRECIONAMENTO SOBE PARA 20
    A Modal corta qualquer pedido web em 150 segundos. Se o video ainda
    nao ficou pronto, ela responde "303, pergunte de novo aqui" -- e
    pergunta de novo nao gera outro video, so espera o mesmo.

    O urllib do Python segue no maximo 4 desses. 5 x 150 s = 12,5 min.
    Um video de 5 segundos com a placa fria pode passar disso, e a Pipi
    desistiria de um video que ia sair (e que ja estava sendo pago).
    Com 20, a espera vai a ~50 min -- muito alem do pior caso.

Venure - venure.com.br
"""

import base64
import json
import urllib.error
import urllib.request
from pathlib import Path

import modal_cliente

RAIZ = Path(__file__).resolve().parent
CONFIG = RAIZ / "modal_video.json"

MODELO = "Wan2.2-TI2V-5B"
LICENCA = "Apache 2.0 — uso comercial liberado"


class VideoError(RuntimeError):
    pass


class _Paciente(urllib.request.HTTPRedirectHandler):
    max_redirections = 20


_ABRIR = urllib.request.build_opener(_Paciente())


def _ler():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


def gravar(url):
    CONFIG.write_text(json.dumps({"url": url.strip()}, ensure_ascii=False,
                                 indent=2), encoding="utf-8")


def remover():
    if CONFIG.is_file():
        CONFIG.unlink()


def endereco():
    return _ler().get("url", "").strip()


def configurado():
    """Pronto para video = endereco do video + token da imagem."""
    return bool(endereco() and modal_cliente._ler().get("token"))


def status():
    if not endereco():
        return {"configurado": False,
                "erro": "gerador de video nao configurado. "
                        "Rode: python usar_modal_video.py"}
    if not modal_cliente._ler().get("token"):
        return {"configurado": False,
                "erro": "falta o token da Modal. Rode antes: python usar_modal.py"}
    return {"configurado": True, "url": endereco(), "modelo": MODELO}


def gerar(prompt, formato="paisagem", duracao=3, qualidade="padrao",
          semente=0, imagem=None, destino=None, timeout=900):
    """Pede o video e grava o MP4. Devolve (caminho, ficha).

    `imagem` e o caminho de um PNG/JPG: o video comeca nele.
    """
    url = endereco()
    token = str(modal_cliente._ler().get("token") or "").strip()
    if not url:
        raise VideoError("O video nao esta configurado. Rode: python usar_modal_video.py")
    if not token:
        raise VideoError("Falta o token da Modal. Rode: python usar_modal.py")

    corpo = {"token": token, "prompt": prompt, "formato": formato,
             "duracao": int(duracao or 3), "qualidade": qualidade,
             "semente": int(semente or 0)}
    if imagem:
        corpo["imagem_b64"] = base64.b64encode(Path(imagem).read_bytes()).decode()

    pedido = urllib.request.Request(
        url, data=json.dumps(corpo).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with _ABRIR.open(pedido, timeout=timeout) as r:
            bruto = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        detalhe = e.read().decode("utf-8", "replace")[:300]
        raise VideoError("Modal respondeu %s: %s" % (e.code, detalhe)) from e
    except Exception as e:
        raise VideoError("Nao cheguei na Modal: %s" % e) from e

    try:
        r = json.loads(bruto)
    except Exception as e:
        raise VideoError("A Modal devolveu algo que nao e JSON.") from e
    if not r.get("ok"):
        raise VideoError(str(r.get("erro") or "a Modal recusou o pedido"))
    if not r.get("video_b64"):
        raise VideoError("A Modal respondeu sem video. Campos: %s"
                         % ", ".join(sorted(r.keys())))

    destino = Path(destino) if destino else (RAIZ / "producao" / "video.mp4")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(base64.b64decode(r["video_b64"]))

    ficha = {k: r[k] for k in ("segundos", "custo_usd", "duracao", "quadros",
                               "largura", "altura", "passos", "semente",
                               "pico_vram_gb", "pesos", "licenca",
                               "a_partir_de_imagem")
             if k in r}
    return str(destino), ficha
