"""PIPI IA NA MODAL — gerador de VIDEO
Venure · venure.com.br · 13/12/2026

O que faz: recebe uma frase (e, se quiser, uma imagem da Pipi) e devolve
um MP4 de 2 a 5 segundos, 24 quadros por segundo, em 720p.

O MODELO, E POR QUE ESTE                                       (13/12)
    Wan2.2-TI2V-5B, da Wan-AI. Conferido hoje no Hugging Face:

        licenca           apache-2.0      uso comercial liberado
        gated             nao             sem formulario no caminho
        parametros        ~5 bilhoes
        o que faz         texto -> video E imagem -> video, no mesmo modelo
        saida nativa      1280x704 (ou 704x1280), 24 quadros por segundo

    Os tres motivos que pesaram, na ordem:

      1. LICENCA. E a mesma regra do FLUX schnell: criativo de cliente
         pede Apache 2.0. O LTX-2.x, o outro candidato forte, tem licenca
         propria: gratis so para empresa com faturamento abaixo de
         US$ 10 milhoes, proibe produto que concorra com a Lightricks, e
         o LTX-2.5 e "gated" -- o formulario que ja derrubou a Pipi um dia
         inteiro em setembro.
      2. CABE NA MESMA PLACA. A L40S de 48 GB que ja desenha as imagens.
         Os 5B em bfloat16 sao ~10 GB; o codificador de texto (UMT5) ~11 GB.
         Sobra metade da placa para o video.
      3. FAZ OS DOIS CAMINHOS. Escrever e sair video, OU pegar uma imagem
         que a Pipi ja fez e dar movimento a ela. O segundo e o que mais
         vale para cliente: a imagem ja foi aprovada, so ganha vida.

E O GGUF? A RESPOSTA HONESTA                                   (13/12)
    O Fred pediu para olhar os GGUF do Hugging Face. Olhei. Existe, e e
    bom: QuantStack/Wan2.2-TI2V-5B-GGUF, de 1,9 GB (Q2) a 5,4 GB (Q8_0).

    Mas GGUF e um jeito de ENCOLHER o modelo para caber em placa pequena.
    Na L40S ele nao precisa encolher -- cabe inteiro. Encolher aqui:
      . nao deixa mais barato: a Modal cobra por segundo de placa, e o GGUF
        e desempacotado a cada passo, entao nao fica mais rapido;
      . perde um pouco de qualidade (Q8_0 quase nada; Q4 ja se ve);
      . no diffusers, o GGUF do Wan ainda carrega por um atalho (passar o
        config na mao), e ha relato publico de GGUF que carrega sem erro
        e devolve so chuvisco (diffusers, PR 12691).
    E no seu computador ele tambem nao roda: o PyTorch de la e o +cpu,
    sem placa -- foi por isso que o ComfyUI local nunca subiu.

    Entao o PADRAO e o peso oficial. O GGUF fica a UMA linha de distancia
    (PESOS = "gguf" la embaixo), para o dia em que esta funcao for para
    uma placa menor. Nesse caso, gere UM video de teste e olhe antes de
    confiar: se vier chuvisco, volte para "oficial".

QUANTO CUSTA                                                   (13/12)
    L40S na tabela da Modal hoje: US$ 0,000553 por segundo.
    Volume: US$ 0,09 por GB/mes, com 1 TiB gratis por mes.

    O tempo de cada video eu NAO sei ainda, e nao vou inventar: depende
    da duracao e da qualidade escolhidas. A resposta devolve "segundos" e
    "custo_usd" medidos -- o primeiro video responde a pergunta com numero.
    A conta de cabeca, para voce ter ordem de grandeza:
        rascunho (2 s, 20 passos)  ~1 min de placa   ~US$ 0,03
        padrao   (5 s, 30 passos)  ~4 a 6 min        ~US$ 0,15 a 0,20
    Estimativa minha. O numero medido manda.

COMO PUBLICAR (no seu Windows, na pasta da Pipi)

    python -m modal deploy modal_pipi_video.py

    Usa os MESMOS dois segredos da imagem (pipi-token e
    huggingface-token) -- nao ha nada novo para criar. O endereco sai no
    fim, terminando em "-cineasta-gerar.modal.run". Depois:

    python usar_modal_video.py

A PRIMEIRA VEZ DEMORA
    Baixa ~33 GB do Hugging Face para o Volume (uma vez so). Com o
    hf_transfer leva alguns minutos, e esses minutos sao de placa paga.
    Da segunda em diante, sobe do Volume.
"""

import base64
import io
import os
import tempfile
import time

import modal

APP = "pipi-ia-video"
MODELO = "Wan-AI/Wan2.2-TI2V-5B-Diffusers"

# "oficial" = pesos do proprio repositorio da Wan-AI (padrao, estavel).
# "gguf"    = transformer quantizado do QuantStack. Ver o cabecalho.
PESOS = "oficial"
GGUF_URL = ("https://huggingface.co/QuantStack/Wan2.2-TI2V-5B-GGUF"
            "/blob/main/Wan2.2-TI2V-5B-Q8_0.gguf")

PRECO_SEG = 0.000553          # L40S, tabela da Modal em 13/12/2026

# O mesmo Volume das imagens: o cache do Hugging Face e um so.
CACHE = "/cache"
volume = modal.Volume.from_name("pipi-modelos", create_if_missing=True)

imagem = (
    modal.Image.debian_slim(python_version="3.12")
    # O imageio grava o MP4 com o ffmpeg que vem no imageio-ffmpeg.
    .pip_install(
        "torch==2.8.0",
        "diffusers==0.36.0",
        "transformers==4.57.1",
        "accelerate==1.10.1",
        "sentencepiece==0.2.1",
        "ftfy==6.3.1",               # o WanPipeline limpa o texto com ele
        "gguf==0.17.1",              # so e usado com PESOS = "gguf"
        "imageio==2.37.0",
        "imageio-ffmpeg==0.6.0",
        "huggingface_hub[hf_transfer]==0.35.3",
        "fastapi[standard]==0.115.8",
        "Pillow==11.1.0",
    )
    .env({"HF_HUB_ENABLE_HF_TRANSFER": "1", "HF_HOME": CACHE})
)

app = modal.App(APP, image=imagem)

# ----------------------------------------------------------------------
# O QUE A TELA PODE PEDIR
# ----------------------------------------------------------------------
# Lados divisiveis por 32: o VAE do Wan2.2 comprime 16x e o transformer
# junta 2x2 -- medida fora disso da erro. 1280x704 e a resolucao nativa.
FORMATOS = {
    "paisagem": (1280, 704),
    "story": (704, 1280),
    "retrato": (704, 1280),       # mesmo do story: o modelo e 720p
    "quadrado": (960, 960),
}

# 24 quadros por segundo + 1. O VAE junta 4 quadros em 1, entao o total
# precisa ser 4k+1 -- e 24*s+1 sempre e.
DURACOES = {2: 49, 3: 73, 5: 121}

QUALIDADES = {"rascunho": 20, "padrao": 30, "maxima": 50}

# O negativo oficial do Wan, traduzido. O modelo foi treinado com o
# texto em chines; em ingles ele entende igual pelo UMT5, e voce consegue
# ler o que esta sendo evitado.
NEGATIVO = ("oversaturated colors, overexposed, static, blurry details, "
            "subtitles, text, watermark, painting, still frame, overall "
            "gray, worst quality, low quality, JPEG artifacts, ugly, "
            "deformed, extra fingers, badly drawn hands, badly drawn face, "
            "disfigured, fused fingers, motionless scene, cluttered "
            "background, three legs, crowded background, walking backwards")


def medidas(dados):
    """Formato, quadros e passos a partir do pedido, sempre dentro do teto.

    Separado do endpoint para poder ser testado sem placa.
    """
    largura, altura = FORMATOS.get(str(dados.get("formato") or "paisagem"),
                                   FORMATOS["paisagem"])
    try:
        segundos = int(dados.get("duracao") or 3)
    except Exception:
        segundos = 3
    # Arredonda para a duracao permitida mais proxima, nunca acima de 5 s:
    # e o teto que protege o credito de um "50" digitado sem querer.
    segundos = min(DURACOES, key=lambda s: abs(s - segundos))
    quadros = DURACOES[segundos]
    passos = QUALIDADES.get(str(dados.get("qualidade") or "padrao"), 30)
    return largura, altura, segundos, quadros, passos


def recortar_para(img, largura, altura):
    """Corta a imagem do centro para a proporcao do video, sem esticar.

    Uma imagem quadrada da Pipi virando video paisagem: esticar deixaria
    todo mundo gordo. Corta o excesso e redimensiona.
    """
    from PIL import Image
    img = img.convert("RGB")
    w, h = img.size
    alvo = largura / altura
    if w / h > alvo:
        novo_w = int(h * alvo)
        x = (w - novo_w) // 2
        img = img.crop((x, 0, x + novo_w, h))
    else:
        novo_h = int(w / alvo)
        y = (h - novo_h) // 2
        img = img.crop((0, y, w, y + novo_h))
    return img.resize((largura, altura), Image.LANCZOS)


@app.cls(
    gpu="L40S",
    volumes={CACHE: volume},
    secrets=[modal.Secret.from_name("pipi-token"),
             modal.Secret.from_name("huggingface-token")],
    # 30 minutos: a primeira vez baixa ~33 GB antes de comecar.
    timeout=1800,
    # Mesmo raciocinio da imagem: quem gera um video costuma ajustar e
    # pedir outro em seguida. 5 min de placa parada custam ~US$ 0,17.
    scaledown_window=300,
)
class Cineasta:

    @modal.enter()
    def carregar(self):
        """Uma vez por container. Falhar aqui NAO derruba o container:
        o motivo fica guardado e o `gerar` devolve ele (ver modal_pipi.py,
        14/09 -- o crash-loop que deixava o pedido "Pending" para sempre).
        """
        self.texto = None
        self.da_imagem = None
        self.erro = ""
        self.pesos = PESOS
        try:
            import torch
            from diffusers import (AutoencoderKLWan, WanImageToVideoPipeline,
                                   WanPipeline)

            token = (os.environ.get("HF_TOKEN") or "").strip() or None
            extra = {}
            if PESOS == "gguf":
                from diffusers import GGUFQuantizationConfig, WanTransformer3DModel
                extra["transformer"] = WanTransformer3DModel.from_single_file(
                    GGUF_URL,
                    quantization_config=GGUFQuantizationConfig(
                        compute_dtype=torch.bfloat16),
                    torch_dtype=torch.bfloat16,
                    # O atalho: sem isto o diffusers nao sabe montar o
                    # Wan2.2 a partir do GGUF (diffusers, issue 12009).
                    config=MODELO, subfolder="transformer",
                    cache_dir=CACHE, token=token)

            # O VAE em float32, como manda a ficha do modelo: em bf16 ele
            # mancha a cor nos quadros finais.
            vae = AutoencoderKLWan.from_pretrained(
                MODELO, subfolder="vae", torch_dtype=torch.float32,
                cache_dir=CACHE, token=token)
            # O VAE monta o video em pedacos de 256 px. Sem isto, em 1280x704
            # ele pedia ~2,6 GB de uma vez no fim e estourava a L40S de 48 GB
            # (teste do Fred, 13/12). Resultado igual, so menos memoria.
            vae.enable_tiling()
            self.texto = WanPipeline.from_pretrained(
                MODELO, vae=vae, torch_dtype=torch.bfloat16,
                cache_dir=CACHE, token=token, **extra)
            self.texto.to("cuda")

            # IMAGEM -> VIDEO SEM CARREGAR NADA DE NOVO
            #   Os mesmos pesos, so outro jeito de comecar: o primeiro
            #   quadro vem da sua imagem. Montar a segunda pipeline com as
            #   pecas da primeira nao gasta nem 1 MB a mais de placa.
            c = self.texto.components
            self.da_imagem = WanImageToVideoPipeline(
                tokenizer=c["tokenizer"], text_encoder=c["text_encoder"],
                vae=c["vae"], scheduler=c["scheduler"],
                transformer=c["transformer"], expand_timesteps=True)
        except Exception as e:
            texto = "%s: %s" % (type(e).__name__, e)
            if "Gated" in texto or "401" in texto or "restricted" in texto:
                self.erro = ("O Hugging Face recusou o download (401). Rode "
                             "`modal secret create huggingface-token "
                             "HF_TOKEN=hf_...` e publique de novo.")
            else:
                self.erro = "Nao consegui carregar o modelo de video. %s" % texto[:400]
        finally:
            # Grava no Volume o que foi baixado, para o proximo container
            # nao baixar de novo.
            try:
                volume.commit()
            except Exception:
                pass

    @modal.fastapi_endpoint(method="POST", docs=True)
    def gerar(self, dados: dict):
        import torch
        from diffusers.utils import export_to_video
        from PIL import Image

        # ---- quem esta pedindo? (mesma regra do modal_pipi.py) --------
        esperado = (os.environ.get("PIPI_TOKEN") or "").strip()
        recebido = str(dados.get("token") or "").strip()
        if not esperado:
            return {"ok": False,
                    "erro": "O segredo pipi-token nao foi configurado na Modal."}
        if recebido != esperado:
            return {"ok": False,
                    "erro": ("Token invalido. Recebi %d caracteres e esperava "
                             "%d. Se os numeros batem, rode `modal deploy "
                             "modal_pipi_video.py` e tente de novo em 1 minuto."
                             % (len(recebido), len(esperado)))}

        if self.texto is None:
            return {"ok": False,
                    "erro": self.erro or "O modelo de video nao esta carregado."}

        prompt = str(dados.get("prompt") or dados.get("descricao") or "").strip()
        if not prompt:
            return {"ok": False, "erro": "O campo 'prompt' e obrigatorio."}

        largura, altura, segundos, quadros, passos = medidas(dados)

        semente = int(dados.get("semente") or 0)
        gerador = (torch.Generator("cpu").manual_seed(semente)
                   if semente else None)

        # ---- texto -> video, ou imagem -> video ----------------------
        foto = None
        b64 = str(dados.get("imagem_b64") or "").strip()
        if b64:
            try:
                foto = recortar_para(
                    Image.open(io.BytesIO(base64.b64decode(b64))),
                    largura, altura)
            except Exception as e:
                return {"ok": False,
                        "erro": "A imagem enviada nao abriu: %s" % str(e)[:200]}

        comeco = time.time()
        torch.cuda.reset_peak_memory_stats()
        try:
            comum = dict(prompt=prompt, negative_prompt=NEGATIVO,
                         height=altura, width=largura, num_frames=quadros,
                         num_inference_steps=passos, guidance_scale=5.0,
                         generator=gerador)
            if foto is not None:
                quadros_saida = self.da_imagem(image=foto, **comum).frames[0]
            else:
                quadros_saida = self.texto(**comum).frames[0]
        except Exception as e:
            texto = "%s: %s" % (type(e).__name__, e)
            # Devolve a memoria, senao o proximo pedido no mesmo container
            # ja comeca sem espaco.
            torch.cuda.empty_cache()
            if "out of memory" in texto.lower():
                return {"ok": False,
                        "erro": ("A placa ficou sem memoria em %dx%d, %d s. "
                                 "Tente menos segundos ou o formato quadrado. "
                                 "Detalhe: %s" % (largura, altura, segundos,
                                                  texto[:200]))}
            return {"ok": False, "erro": "Falhou ao gerar o video. %s" % texto[:400]}

        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            caminho = f.name
        export_to_video(quadros_saida, caminho, fps=24, quality=8)
        with open(caminho, "rb") as f:
            mp4 = f.read()
        os.unlink(caminho)

        gasto = round(time.time() - comeco, 1)
        pico = round(torch.cuda.max_memory_allocated() / 1e9, 1)
        torch.cuda.empty_cache()
        return {
            "ok": True,
            # base64, como a imagem: sem bucket, sem link publico.
            "video_b64": base64.b64encode(mp4).decode(),
            "formato": "mp4",
            "largura": largura, "altura": altura,
            "duracao": segundos, "quadros": quadros, "fps": 24,
            "passos": passos, "semente": semente,
            "a_partir_de_imagem": foto is not None,
            "segundos": gasto,
            "custo_usd": round(gasto * PRECO_SEG, 4),
            "pico_vram_gb": pico,
            "modelo": MODELO, "pesos": self.pesos,
            "licenca": "Apache-2.0 (uso comercial liberado)",
        }
