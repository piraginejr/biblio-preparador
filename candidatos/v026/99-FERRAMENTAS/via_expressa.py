#!/usr/bin/env python3
"""Simula a admissão de um lote pré-preparado, somente com leituras locais."""

import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile

import validacao_bibliografica as bibliografia


MANIFESTO = "00_MANIFESTO_VIA_EXPRESSA.json"
CONTRATO = "pacote_pre_preparado_v1"
CONTRATO_VALIDACAO = "via_expressa_multitipos_v2"
ANEXOS = {
    "pdf": ("pdf_remoto", ".", {".pdf"}),
    "capa": ("capa_remota", "_capas", {".jpg", ".jpeg"}),
    "ficha": ("metadados_remoto", "_metadados", {".json"}),
}


TIPOS_VIA_EXPRESSA = {
    "artigo_de_periodico": ("artigo de revista", "artigo"),
    "resenha": ("artigo de revista", "artigo"),
    "folheto_ou_livreto_igreja": ("documento", "opúsculo"),
    "guia_de_curso": ("documento", "documento"),
    "apostila_ou_estudo": ("documento", "apostila"),
    "revista": ("revista", "revista"),
    "periodico": ("revista", "periódico"),
    "boletim": ("revista", "boletim"),
    "jornal": ("revista", "jornal"),
    "artigo_de_jornal": ("artigo de jornal", "artigo"),
    "tese_ou_dissertacao": ("documento", "trabalho acadêmico"),
    "tese": ("documento", "tese"),
    "dissertacao": ("documento", "dissertação"),
    "trabalho_academico": ("documento", "trabalho acadêmico"),
    "documento": ("documento", "documento"),
    "sermao": ("documento", "sermão"),
    "apresentacao": ("documento", "apresentação"),
}


def classificar_material(item):
    if item.get("estado") != "outro_tipo":
        return "livro", "livro"
    evidencias = item.get("evidencias") or {}
    return TIPOS_VIA_EXPRESSA.get(evidencias.get("tipo_obra"), ("", ""))


def carregar_motor(nome, arquivo):
    spec = importlib.util.spec_from_file_location(nome, Path(__file__).with_name(arquivo))
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def objeto(valor, descricao):
    if not isinstance(valor, dict):
        raise ValueError(f"{descricao}: esperado objeto JSON")
    return valor


def texto(valor):
    return valor.strip() if isinstance(valor, str) else ""


def digest(valor):
    valor = texto(valor).lower()
    if not re.fullmatch(r"[0-9a-f]{64}", valor):
        raise ValueError("SHA-256 ausente ou inválido")
    return valor


def caminho_relativo(lote_nome, valor, pasta, extensoes, legado=False):
    bruto = texto(valor)
    rel = PurePosixPath(bruto)
    if (not bruto or rel.is_absolute() or ".." in rel.parts
            or any(c in "\\:" or ord(c) < 32 for c in bruto)):
        raise ValueError("caminho inválido ou fora do lote")
    if legado and lote_nome in rel.parts[:-1]:
        rel = PurePosixPath(*rel.parts[rel.parts.index(lote_nome) + 1:])
    if rel.parent != PurePosixPath(pasta) or rel.suffix.lower() not in extensoes:
        raise ValueError(f"arquivo fora da pasta ou do formato esperado: {rel}")
    return rel


def resolver(lote, valor, pasta, extensoes):
    rel = caminho_relativo(lote.name, valor, pasta, extensoes)
    arquivo = lote / rel
    if arquivo.is_symlink() or not arquivo.resolve().is_relative_to(lote):
        raise ValueError(f"referência indireta fora do contrato: {rel}")
    if not arquivo.is_file():
        raise ValueError(f"arquivo ausente: {rel}")
    return arquivo


class OrigemLocal:
    def __init__(self, caminho):
        self.raiz = Path(caminho).resolve()
        self.nome = self.raiz.name

    def manifesto(self):
        return resolver(self.raiz, MANIFESTO, ".", {".json"}).read_bytes()

    def conferir(self, rel, ref):
        caminho = resolver(self.raiz, str(rel), str(rel.parent), {rel.suffix.lower()})
        if ref and caminho.stat().st_size != ref["tamanho_bytes"]:
            raise ValueError(f"tamanho divergente: {rel}")

    def inventario(self):
        return {
            PurePosixPath(arq.relative_to(self.raiz).as_posix())
            for _, pasta, extensoes in ANEXOS.values()
            for arq in (self.raiz / pasta).glob("*")
            if arq.is_file() and arq.suffix.lower() in extensoes
        }

    @contextmanager
    def materializar(self, _arquivos):
        yield self.raiz


def validar_remoto(remoto):
    if not re.fullmatch(r"[\w.][\w.-]*:[^:\x00-\x1f]*", remoto):
        raise ValueError("origem rclone inválida; use remoto:caminho/do/lote")
    caminho = PurePosixPath(remoto.split(":", 1)[1])
    if caminho.is_absolute() or ".." in caminho.parts:
        raise ValueError("caminho do lote remoto inválido")
    return caminho


def executar_rclone(*args, prazo):
    binario = (os.environ.get("BIBLIO_RCLONE") or shutil.which("rclone")
               or str(Path.home() / ".local/bin/rclone"))
    try:
        return subprocess.run(
            [binario, "--contimeout", "10s", "--timeout", "30s",
             "--retries", "2", "--low-level-retries", "2", *args],
            check=True, capture_output=True, timeout=prazo,
        ).stdout
    except subprocess.CalledProcessError as exc:
        detalhe = exc.stderr.decode(errors="replace")[-350:].strip()
        raise ValueError(f"rclone {args[0]} falhou ({exc.returncode}): {detalhe}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"rclone {args[0]} excedeu {prazo}s") from exc


class OrigemRclone:
    def __init__(self, remoto):
        caminho = validar_remoto(remoto)
        if not caminho.name:
            raise ValueError("selecione a pasta de um lote")
        self.remoto = remoto.rstrip("/")
        self.nome = caminho.name
        entradas = json.loads(self.executar(
            "lsjson", "--recursive", "--max-depth", "2", "--files-only", "--fast-list",
            self.remoto, prazo=90))
        self._arquivos = {}
        for entrada in entradas:
            rel = PurePosixPath(entrada["Path"])
            if rel in self._arquivos:
                raise ValueError(f"caminho ambíguo no Drive: {rel}")
            self._arquivos[rel] = entrada

    def executar(self, *args, prazo):
        return executar_rclone(*args, prazo=prazo)

    def manifesto(self):
        return self.executar("cat", f"{self.remoto}/{MANIFESTO}", prazo=50)

    def conferir(self, rel, ref):
        arquivo = self._arquivos.get(rel)
        if arquivo is None:
            raise ValueError(f"arquivo ausente no Drive: {rel}")
        if ref and arquivo.get("Size") != ref["tamanho_bytes"]:
            raise ValueError(f"tamanho divergente no Drive: {rel}")
        if ref and texto(ref.get("drive_id")) and arquivo.get("ID") != ref["drive_id"]:
            raise ValueError(f"ID do arquivo diverge no Drive: {rel}")

    def inventario(self):
        formatos = {PurePosixPath(pasta): ext for _, pasta, ext in ANEXOS.values()}
        return {p for p in self._arquivos if p.suffix.lower() in formatos.get(p.parent, ())}

    @contextmanager
    def materializar(self, arquivos):
        with tempfile.TemporaryDirectory(prefix="biblio-expressa-") as temporario:
            raiz = Path(temporario).resolve() / self.nome
            lista = raiz.parent / "arquivos.txt"
            lista.write_text("\n".join(str(p) for p in arquivos.values()) + "\n", encoding="utf-8")
            self.executar("copy", "--files-from-raw", str(lista), "--no-traverse",
                          "--transfers", "3", self.remoto, str(raiz), prazo=300)
            yield raiz


PASTA_RECIBOS_LIMPEZA = "_recibos_limpeza"


def caminho_recibo_limpeza(tombo, sha_pdf):
    chave = hashlib.sha256((tombo + ":" + digest(sha_pdf)).encode()).hexdigest()
    return PurePosixPath(PASTA_RECIBOS_LIMPEZA, chave+".json")


def recibo_limpeza_valido(recibo, tombo, sha_pdf):
    try:
        return (recibo["contrato"] == "limpeza_drive_v1" and recibo["tombo"] == tombo
                and digest(recibo["sha256"]) == sha_pdf and
                digest(recibo["manifesto_sha256"]) == recibo["manifesto_sha256"]
                and str(recibo["id_remoto"]).isascii() and str(recibo["id_remoto"]).isdigit()
                and isinstance(recibo["bytes"], int) and recibo["bytes"]>0
                and recibo["catalogo"] and recibo["copia"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


def recibo_remoto(origem, tombo, sha_pdf, arq):
    """Recibo compartilhado bloqueia reenvio de PDF já arquivado.
    Não declara cadastro local sem diário oficial; sinaliza prova compartilhada."""
    if not isinstance(origem, OrigemRclone) or arq in origem.inventario():
        return None
    caminho = caminho_recibo_limpeza(tombo, sha_pdf)
    if caminho not in origem._arquivos:
        return None
    dados = json.loads(origem.executar("cat", origem.remoto+"/"+str(caminho), prazo=40))
    if not recibo_limpeza_valido(dados, tombo, sha_pdf):
        raise ValueError("Recibo de limpeza existente não confere; não reenviar.")
    return dados


def referencias(origem, item, legado, *, conferir=True):
    arquivos, hashes = {}, {}
    for papel, (chave, pasta, extensoes) in ANEXOS.items():
        if legado:
            rel = caminho_relativo(origem.nome, item.get(chave), pasta, extensoes, True)
            if conferir:
                origem.conferir(rel, None)
            arquivos[papel] = rel
            continue
        ref = objeto(item.get(papel), papel)
        rel = caminho_relativo(origem.nome, ref.get("caminho_relativo"), pasta, extensoes)
        tamanho = ref.get("tamanho_bytes")
        if type(tamanho) is not int or tamanho <= 0:
            raise ValueError(f"tamanho inválido: {papel}")
        if conferir:
            origem.conferir(rel, ref)
        arquivos[papel] = rel
        hashes[papel] = digest(ref.get("sha256"))
    if legado:
        hashes["pdf"] = digest(item.get("hash_sha256"))
    elif item.get("hash_sha256") and digest(item["hash_sha256"]) != hashes["pdf"]:
        raise ValueError("SHA-256 do PDF diverge entre os campos do manifesto")
    return arquivos, hashes


def conferir_ficha(lote, item, arquivos, hashes, legado, *, correcao=None):
    bruto = arquivos["ficha"].read_bytes()
    if not legado and hashlib.sha256(bruto).hexdigest() != hashes["ficha"]:
        raise ValueError("SHA-256 da ficha diverge do manifesto")
    ficha = objeto(json.loads(bruto), "ficha")
    if ficha.get("contrato_pacote") != CONTRATO or ficha.get("tombo_id") != item["tombo_id"]:
        raise ValueError("contrato ou tombo diverge na ficha")
    if digest(ficha.get("hash_pdf_preparado")) != hashes["pdf"]:
        raise ValueError("SHA-256 do PDF diverge entre a ficha e o manifesto")
    for papel, campo in (("pdf", "pdf_preparado"), ("capa", "capa")):
        _, pasta, extensoes = ANEXOS[papel]
        if resolver(lote, ficha.get(campo), pasta, extensoes) != arquivos[papel]:
            raise ValueError(f"referência da ficha diverge: {papel}")
    if correcao:
        ficha.update(correcao["campos"])
        item = {**item, "evidencias": {
            **item["evidencias"], "edicao_cidade": correcao["prova_edicao"]}}
    tipo_api, tipo_local = classificar_material(item)
    if item.get("estado") == "outro_tipo":
        evidencias = objeto(item.get("evidencias"), "evidências")
        ocr = objeto(evidencias.get("ocr_legibilidade"), "legibilidade")
        idioma = objeto(evidencias.get("idioma"), "idioma")
        tipo_origem = evidencias.get("tipo_obra")
        destino = texto(item.get("fila_destino"))
        tipos_ficha = {tipo_origem, tipo_local}
        if tipo_origem == "tese_ou_dissertacao":
            tipos_ficha.update({"tese", "dissertação", "trabalho acadêmico"})
            if ficha.get("tipo_documento") in tipos_ficha - {tipo_origem}:
                tipo_local = ficha["tipo_documento"]
        if (not tipo_api or not destino or ocr.get("legivel") is not True
                or idioma.get("atual") != ficha.get("idioma")
                or ficha.get("tipo_documento") not in tipos_ficha):
            raise ValueError("Classificação ou evidências do material precisam de revisão.")
        if ficha.get("conflitos"):
            raise ValueError("A ficha de material ainda contém conflitos.")
        motivo_de_rota = f"Fora da fila de livros ({tipo_origem}); encaminhar para {destino}."
        if ficha.get("pendencias") == motivo_de_rota:
            ficha["pendencias"] = ""
        if ficha.get("pendencias"):
            raise ValueError("A ficha de material ainda contém pendências além do encaminhamento.")
        if not texto(ficha.get("titulo")):
            raise ValueError("Confirme título do material.")
        tem_autor = bool(texto(ficha.get("nmAutor0")) or any(
            texto(a.get("nome")) if isinstance(a, dict) else texto(a)
            for a in (ficha.get("autores") or [])))
        # A API permite documentos anônimos; não presumir autoria nem
        # afastar pendências/conflitos já indicados. Trabalhos acadêmicos
        # e artigos continuam exigindo identificação da autoria.
        if (tipo_api != "documento" or tipo_local in
                {"tese", "dissertação", "trabalho acadêmico"}) and not tem_autor:
            raise ValueError("Confirme autoria ou entidade responsável do material.")
        if tipo_api in ("artigo de revista", "artigo de jornal", "revista"):
            titulos = [texto(ficha.get(k)) for k in
                       ("periodico", "revista", "titulo_publicacao", "jornal")
                       if texto(ficha.get(k))]
            if tipo_api == "revista" and not titulos:
                titulos = [texto(ficha.get("titulo"))]
            if len({bibliografia.normalizar(t) for t in titulos}) > 1:
                raise ValueError("Títulos de publicação divergentes; confira o periódico.")
            datas = [str(ficha[k]).strip() for k in ("data", "ano", "ano_publicacao")
                     if ficha.get(k)]
            anos = {m.group(0) for d in datas
                    for m in re.finditer(r"(?<!\d)(?:1[5-9]|20)\d{2}(?!\d)", d)}
            if not titulos or not anos or len(anos) != 1:
                raise ValueError("Informe o periódico e o ano do fascículo no manifesto de revisão.")
            ficha.setdefault("titulo_publicacao", titulos[0])
            if not ficha.get("titulo_publicacao"):
                ficha["titulo_publicacao"] = titulos[0]
            # Compatibilidade: não sobrescrever série distinta já fornecida.
            if not ficha.get("series"):
                ficha["series"] = titulos[0]
            if not ficha.get("data"):
                ficha["data"] = datas[0]
        ficha.update(tipo_documento=tipo_local, situacao="pronto para cadastro específico")
        ficha.pop("revisao_manual_aprovada", None)
        return ficha
    cidade = texto(ficha.get("lugar"))
    chicago = objeto(ficha.get("chicago"), "Chicago")
    blocos = [chicago] if legado else [
        objeto(chicago.get(edicao), edicao) for edicao in ("edicao_17", "edicao_18")
    ]
    cidade_norm = bibliografia.normalizar(cidade)
    for bloco in blocos:
        if not cidade_norm or any(
            f" {cidade_norm} " not in f" {bibliografia.normalizar(texto(bloco.get(campo)))} "
            for campo in ("bibliografia", "nota_completa", "autor_data")
        ) or not texto(bloco.get("nota_curta")):
            raise ValueError("cidade ausente ou divergente nas referências Chicago")
    if not legado:
        evidencias = objeto(item.get("evidencias"), "evidências")
        edicao = objeto(evidencias.get("edicao_cidade"), "cidade da edição")
        ocr = objeto(evidencias.get("ocr_legibilidade"), "legibilidade")
        idioma = objeto(evidencias.get("idioma"), "idioma")
        if (edicao.get("confirmada") is not True or texto(edicao.get("lugar")) != cidade
                or ocr.get("legivel") is not True or evidencias.get("tipo_obra") != "livro"
                or idioma.get("atual") != ficha.get("idioma")
                or ficha.get("estado_via_expressa") not in (None, "apto")):
            raise ValueError("evidências ou estado da ficha incompatíveis com aprovação")
    # A ficha do Drive não pode declarar uma revisão local e dispensar a auditoria.
    ficha.pop("revisao_manual_aprovada", None)
    return ficha


def amostrar_pdf(pdf, ficha, preparo):
    info = subprocess.run(["pdfinfo", str(pdf)], check=True, capture_output=True, text=True, timeout=25)
    total = re.search(r"^Pages:\s+(\d+)", info.stdout, re.MULTILINE)
    if not total or int(total[1]) < 1:
        raise ValueError("PDF sem número verificável de páginas")
    paginas = int(total[1])
    if str(ficha.get("nPaginas", "")).strip() != str(paginas):
        raise ValueError(f"quantidade de páginas da ficha diverge do PDF ({paginas})")
    meio = max(1, paginas // 2)
    amostras = []
    for primeira in sorted({min(4, paginas), meio, max(1, paginas * 3 // 4)}):
        resultado = subprocess.run(
            ["pdftotext", "-f", str(primeira), "-l", str(min(primeira + 2, paginas)), str(pdf), "-"],
            check=True, capture_output=True, text=True, timeout=25,
        )
        if preparo.qualidade_ocr(resultado.stdout) >= preparo.LIMIAR_OCR:
            amostras.append(resultado.stdout)
    if not amostras:
        raise ValueError("amostra do miolo sem texto pesquisável legível")
    idioma = preparo.idioma_do_texto("\n".join(amostras))
    if idioma and idioma != ficha.get("idioma"):
        raise ValueError(f"idioma do miolo ({idioma}) diverge da ficha ({ficha.get('idioma')})")
    return {"paginas": paginas, "amostras_legiveis": len(amostras), "idioma_detectado": idioma}


def revisoes_da_biblioteca(raiz):
    arquivo = Path(raiz) / "_controle" / "revisoes-manuais.json"
    if not arquivo.is_file():
        return {}
    return objeto(objeto(json.loads(arquivo.read_bytes()), "revisões").get("livros"),
                  "livros revisados")


def validar_trio(lote_local, item, arquivos, hashes, legado, api, preparo, revisoes, *, correcao=None):
    from PIL import Image

    locais = {papel: resolver(lote_local, str(rel), *ANEXOS[papel][1:])
              for papel, rel in arquivos.items()}
    ficha = conferir_ficha(lote_local, item, locais, hashes, legado, correcao=correcao)
    for chave in {hashes["pdf"], texto(ficha.get("hash_sha256"))}:
        revisao = revisoes.get(chave)
        if revisao and (revisao.get("aprovado") is not True or any(
            ficha.get(campo) != valor for campo, valor in revisao.get("campos", {}).items()
        )):
            raise ValueError("ficha depende de decisão da revisão humana local")
    pdf, capa = locais["pdf"], locais["capa"]
    if not legado:
        for papel, arquivo in locais.items():
            if arquivo.stat().st_size != item[papel]["tamanho_bytes"]:
                raise ValueError(f"tamanho diverge após a leitura: {papel}")
        if api.sha256(capa) != hashes["capa"]:
            raise ValueError("SHA-256 da capa diverge do manifesto")
    with Image.open(capa) as imagem:
        if imagem.format != "JPEG":
            raise ValueError("capa não é JPEG")
        imagem.load()
    tipo_api, _ = classificar_material(item)
    erros = api.validar(ficha, pdf, capa, tipo_api=tipo_api)
    if erros:
        raise ValueError(" | ".join(erros))
    amostra = amostrar_pdf(pdf, ficha, preparo)
    ficha.update(pdf_preparado=str(pdf), capa=str(capa))
    return ficha, amostra


def simular(lote, raiz_biblio=None, progresso=None, *, origem_rclone=None):
    from PIL import Image

    origem = OrigemRclone(origem_rclone) if origem_rclone else OrigemLocal(lote)
    bruto = origem.manifesto()
    dados = objeto(json.loads(bruto), "manifesto")
    if dados.get("contrato_pacote") != CONTRATO or not isinstance(dados.get("itens"), list):
        raise ValueError("manifesto com contrato ou lista de itens inválidos")
    if (dados.get("lote_id") or dados.get("lote")) != origem.nome:
        raise ValueError("identificador do lote diverge da pasta")
    legado = "lote_id" not in dados and "revisao_lote" not in dados
    api = carregar_motor("api_via_expressa", "enviar-livro-api.py")
    preparo = carregar_motor("preparo_via_expressa", "preparar-livros.py")
    for programa in ("pdfinfo", "pdftotext"):
        if not shutil.which(programa):
            raise ValueError(f"dependência necessária: {programa} (Poppler)")
    diario, revisoes = {}, {}
    if raiz_biblio:
        controle = Path(raiz_biblio) / "_controle"
        try:
            dados_diario = json.loads((controle / "envios-api.json").read_bytes())
        except FileNotFoundError:
            dados_diario = {"envios": {}}
        diario = objeto(objeto(dados_diario, "diário").get("envios"), "histórico")
        revisoes = revisoes_da_biblioteca(raiz_biblio)
    entradas = dados["itens"]
    tombos = Counter(texto(i.get("tombo_id")) for i in entradas if isinstance(i, dict))
    declarados = Counter()
    usados = set()
    resultados = []
    candidatos = []
    for numero, entrada in enumerate(entradas, 1):
        registro = {"linha": numero, "estado": "revisar", "motivos": []}
        resultados.append(registro)
        try:
            item = objeto(entrada, "item")
            tombo = texto(item.get("tombo_id"))
            estado = item.get("estado", "apto" if legado else None)
            registro.update(tombo_id=tombo, estado_manifesto=estado, arquivo=texto(item.get("arquivo")),
                            titulo=texto(item.get("titulo")), isbn=texto(item.get("isbn")))
            if not tombo or tombos[tombo] != 1 or estado not in ("apto", "revisar", "outro_tipo"):
                raise ValueError("tombo ausente, repetido ou estado inválido")
            arquivos, hashes = referencias(origem, item, legado, conferir=False)
            usados.update(arquivos.values())
            declarados[hashes["pdf"]] += 1
            registro["sha256_pdf"] = hashes["pdf"]
            registro["tipo_obra"] = texto((item.get("evidencias") or {}).get("tipo_obra"))
            if estado == "apto":
                registro["tipo_api"] = "livro"
            elif estado == "outro_tipo":
                tipo_api, _ = classificar_material(item)
                if tipo_api:
                    registro["tipo_api"] = tipo_api
            anterior = diario.get(hashes["pdf"], {})
            if anterior.get("estado") == "cadastrado" and anterior.get("id_remoto"):
                registro.update(estado="ja_cadastrado", id_remoto=anterior["id_remoto"])
                continue
            recibo = recibo_remoto(origem, tombo, hashes["pdf"], arquivos["pdf"])
            if recibo:
                registro.update(estado="revisar", motivos=["PDF arquivado após cadastro; "
                                "recibo compartilhado no Drive. Conferir/sincronizar diário, não reenviar."],
                                id_remoto=recibo["id_remoto"], arquivo_arquivado=True,
                                recibo_limpeza=recibo)
                continue
            referencias(origem, item, legado)
            tipo_api, _ = classificar_material(item)
            if estado != "apto":
                registro["estado"] = estado
                motivos = item.get("motivos", [])
                registro["motivos"] = [m for m in motivos if texto(m)] if isinstance(motivos, list) else []
                if not registro["motivos"]:
                    registro["motivos"] = [texto(item.get("motivo")) or f"estado indicado no manifesto: {estado}"]
                for campo in ("fila_destino", "conteudo_real_identificado", "proximo_passo", "evidencia_faltante"):
                    if texto(item.get(campo)):
                        registro[campo] = texto(item[campo])
                if estado != "outro_tipo" or not tipo_api or legado:
                    if estado == "outro_tipo" and not tipo_api:
                        registro["motivo_encaminhamento"] = "Subtipo sem rota de cadastro; conferir material completo e classificação."
                    continue
                registro["tipo_api"] = tipo_api
            candidatos.append((item, arquivos, hashes, registro))
        except (OSError, ValueError, UnicodeError) as exc:
            registro["motivos"].append(str(exc))

    for indice, (item, arquivos, hashes, registro) in enumerate(candidatos, 1):
        if progresso:
            progresso(indice, len(candidatos), registro["tombo_id"])
        try:
            if declarados[hashes["pdf"]] != 1:
                raise ValueError("mesmo PDF declarado mais de uma vez no lote")
            if hashes["pdf"] in diario:
                raise ValueError("PDF já consta no diário oficial da instalação; conferir estado")
            with origem.materializar(arquivos) as lote_local:
                _, registro["amostra_pdf"] = validar_trio(
                    lote_local, item, arquivos, hashes, legado, api, preparo, revisoes)
                registro["estado"] = "apto" if legado or item["estado"] == "apto" else "apto_material"
                registro["motivos"] = []
        except (OSError, ValueError, UnicodeError, subprocess.SubprocessError,
                Image.DecompressionBombError) as exc:
            registro["motivos"].append(str(exc))

    revisao_confirmada = False
    pendencia_revisao = ""
    try:
        revisao_confirmada = origem.manifesto() == bruto
        if not revisao_confirmada:
            pendencia_revisao = "O manifesto mudou durante a simulação."
    except (OSError, ValueError):
        pendencia_revisao = "A revisão do manifesto não pôde ser confirmada ao final."
    encontrados = origem.inventario() - {PurePosixPath(MANIFESTO)}
    contagem = Counter(r["estado"] for r in resultados)
    totais = {"itens": len(resultados), "aptos": contagem["apto"],
              "revisar": contagem["revisar"], "cadastros": 0}
    for estado in ("outro_tipo", "apto_material", "ja_cadastrado"):
        if contagem[estado]:
            totais[estado] = contagem[estado]
    return {
        "modo": "simulacao", "contrato_validacao": CONTRATO_VALIDACAO, "lote": origem.nome, "manifesto_legado": legado,
        "revisao": dados.get("revisao_lote") or dados.get("gerado_em"),
        "revisao_confirmada": revisao_confirmada, "pendencia_revisao": pendencia_revisao,
        "manifesto_sha256": hashlib.sha256(bruto).hexdigest(),
        "totais": totais,
        "desviados_manifesto_legado": dados.get("desviados_para_esteira_normal", []) if legado else [],
        "arquivos_sem_referencia": sorted(str(p) for p in encontrados - usados),
        "itens": resultados,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lote", nargs="?", type=Path)
    parser.add_argument("--origem-rclone", metavar="REMOTO:CAMINHO")
    parser.add_argument("--raiz-biblio", type=Path, help="consulta o diário e as revisões locais")
    parser.add_argument("--relatorio", type=Path, help="grava JSON em arquivo novo fora do lote")
    args = parser.parse_args()
    if bool(args.lote) == bool(args.origem_rclone):
        parser.error("informe uma pasta local ou --origem-rclone")
    try:
        if args.relatorio and (
            (args.lote and args.relatorio.resolve().is_relative_to(args.lote.resolve()))
            or args.relatorio.exists()
        ):
            raise ValueError("o relatório deve ser um arquivo novo fora da pasta do lote")
        def andamento(n, total, tombo):
            print(f"Validando {n}/{total} {tombo}", file=sys.stderr, flush=True)
        resultado = simular(args.lote, args.raiz_biblio, andamento, origem_rclone=args.origem_rclone)
        if args.relatorio:
            with args.relatorio.open("x", encoding="utf-8") as saida:
                json.dump(resultado, saida, ensure_ascii=False, indent=2)
                saida.write("\n")
            print(json.dumps(resultado["totais"], ensure_ascii=False))
        else:
            print(json.dumps(resultado, ensure_ascii=False, indent=2))
    except (OSError, ValueError, ImportError) as exc:
        parser.exit(2, f"Simulação interrompida: {exc}\n")


if __name__ == "__main__":
    main()
