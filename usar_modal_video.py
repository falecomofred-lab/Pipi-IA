"""APONTAR A PIPI PARA O GERADOR DE VIDEO NA MODAL

Rode NO SEU WINDOWS, na pasta da Pipi IA, DEPOIS de:

    python -m modal deploy modal_pipi_video.py

    python usar_modal_video.py

Ele pede o endereco que o deploy imprimiu, pergunta se pode gastar um
video de teste e so grava se o video vier de verdade.

POR QUE PERGUNTA ANTES DE TESTAR
    O teste da imagem custa uma fracao de centavo. O de video, nao: a
    primeira vez ainda baixa ~33 GB para o Volume, com a placa ligada.
    E credito seu -- quem decide e voce.

PARA DESLIGAR O VIDEO

    python usar_modal_video.py --remover

Venure - venure.com.br
"""

import sys
from pathlib import Path

import modal_cliente
import modal_video_cliente

RAIZ = Path(__file__).resolve().parent


def main():
    if "--remover" in sys.argv:
        modal_video_cliente.remover()
        print("\n  Pronto. A Pipi continua fazendo imagem; o video fica desligado.\n")
        return

    print()
    print("=" * 68)
    print("  VIDEO NA MODAL")
    print("=" * 68)

    if not modal_cliente._ler().get("token"):
        raise SystemExit(
            "\n  Falta o token da Modal. Rode antes:  python usar_modal.py\n"
            "  (o video usa o mesmo token da imagem)\n")

    print()
    print("  1. Cole o endereco que o `modal deploy modal_pipi_video.py`")
    print("     imprimiu. Ele termina em  -cineasta-gerar.modal.run")
    print()
    url = input("  endereco > ").strip().rstrip("/")
    if not url.startswith("https://"):
        raise SystemExit("\n  Isso nao e um endereco. Comece com https://\n")
    if "cineasta" not in url:
        print("\n  ATENCAO: esse endereco nao tem 'cineasta' no nome. Se for o")
        print("  da IMAGEM (desenhista), o teste vai falhar. Confira.\n")

    print()
    print("  2. Teste: um video de 2 segundos, qualidade rascunho.")
    print("     Na primeira vez a Modal ainda baixa o modelo (~33 GB) com a")
    print("     placa ligada: pode levar de 5 a 15 minutos e custar")
    print("     algo como US$ 0,10 a 0,50 do seu credito. Depois, bem menos.")
    print()
    if input("  Posso gastar esse teste? (s/n) > ").strip().lower() not in ("s", "sim"):
        modal_video_cliente.gravar(url)
        print("\n  Gravei o endereco SEM testar. O primeiro video de verdade")
        print("  e que vai dizer se esta tudo certo.\n")
        return

    modal_video_cliente.gravar(url)
    print("\n  Gerando... (deixe esta janela aberta)\n")
    try:
        caminho, ficha = modal_video_cliente.gerar(
            "A small orange cat slowly blinks and turns its head toward the "
            "camera, soft window light, shallow depth of field",
            formato="paisagem", duracao=2, qualidade="rascunho",
            destino=RAIZ / "producao" / "teste_video.mp4")
    except Exception as e:
        modal_video_cliente.remover()
        raise SystemExit("\n  NAO FUNCIONOU, e nao gravei nada:\n  %s\n" % e)

    print("  FUNCIONOU.")
    print("  Video:     %s" % caminho)
    print("  Na placa:  %s s  (~US$ %s)" % (ficha.get("segundos"),
                                          ficha.get("custo_usd")))
    print("  Memoria:   %s GB de pico" % ficha.get("pico_vram_gb"))
    print("\n  Abra a Pipi (pipi.bat): a aba Video ja aparece.\n")


if __name__ == "__main__":
    main()
