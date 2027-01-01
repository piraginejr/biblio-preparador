#!/usr/bin/env python3
"""Libera PDFs locais somente com cadastro e cópia idêntica no backup."""

import argparse
import hashlib
import json
import re
from pathlib import Path, PurePosixPath
import shutil
import sys
import tempfile
import time

import via_expressa as via
import via_expressa_envio as fluxo


def hash_arquivo(caminho, algoritmo="sha256"):
    h = hashlib.new(algoritmo, usedforsecurity=(algoritmo != "md5"))
    with caminho.open("rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest()


def plano_path(raiz):
    return fluxo.pasta_controle(raiz) / "limpeza-previa.json"


def fonte_local(raiz, caminho):
    rel = PurePosixPath(caminho)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise ValueError("Caminho local inválido na prévia.")
    if rel.parts[0] in ("_controle", "_metadados"):
        raise ValueError("Arquivo de controle fora do escopo da limpeza.")
    arquivo = raiz / rel
    if arquivo.resolve() != arquivo or arquivo.suffix.lower() != ".pdf":
        raise ValueError("A limpeza age somente sobre PDFs locais regulares.")
    return arquivo


class CatalogoBackup:
    def __init__(self, raiz, origem):
        self.origem = fluxo.normalizar_origem(origem)
        self._planos = None
        self.local = Path(self.origem) if self.origem.startswith("/") else None
        if self.local and (self.local.is_relative_to(raiz) or raiz.is_relative_to(self.local)):
            raise ValueError("Selecione a cópia do Catálogo fora da biblioteca de trabalho.")

    def candidatos(self, id_remoto, pdf):
        if not id_remoto.isascii() or not id_remoto.isdigit():
            return []
        tamanho = pdf.stat().st_size
        if self.local:
            pasta = self.local / id_remoto
            if not pasta.is_dir() or pasta.resolve() != pasta:
                return []
            return [str(p.relative_to(self.local)) for p in sorted(pasta.iterdir())
                    if p.is_file() and p.resolve() == p and p.suffix.lower() == ".pdf"
                    and p.stat().st_size == tamanho]
        separador = "" if self.origem.endswith(":") else "/"
        entradas = json.loads(via.executar_rclone(
            "lsjson", "--files-only", "--hash", "--hash-type", "MD5",
            self.origem + separador + id_remoto, prazo=45))
        mesma_medida = [e for e in entradas if e["Size"] == tamanho
                        and PurePosixPath(e["Path"]).suffix.lower() == ".pdf"]
        md5 = hash_arquivo(pdf, "md5") if mesma_medida else ""
        return [f"{id_remoto}/{e['Path']}" for e in mesma_medida
                if via.texto((e.get("Hashes") or {}).get("MD5")).lower() in ("", md5)]

    def candidatos_por_prova(self, id_remoto, tamanho):
        """Nome não é identidade; ID restringe candidatos, tamanho filtra, SHA prova."""
        if not id_remoto.isascii() or not id_remoto.isdigit():
            return []
        def correto(p):
            return PurePosixPath(p).suffix.lower() == ".pdf"
        def tem_id(p):
            # Evita confundir 123 com 1234 ou 9123.
            return bool(re.search(r"(?<![0-9])"+re.escape(id_remoto)+r"(?![0-9])", PurePosixPath(p).stem))
        opcoes = []
        if self.local:
            pasta = self.local / id_remoto
            if pasta.is_dir() and pasta.resolve() == pasta:
                opcoes = [str(p.relative_to(self.local)) for p in pasta.iterdir()
                          if p.is_file() and p.resolve() == p and correto(p.name) and p.stat().st_size == tamanho]
            if not opcoes:
                opcoes = [p.name for p in self.local.iterdir()
                          if p.is_file() and p.resolve() == p and correto(p.name) and tem_id(p.name)
                          and p.stat().st_size == tamanho]
            return sorted(set(opcoes))
        separador = "" if self.origem.endswith(":") else "/"
        try:
            entradas = json.loads(via.executar_rclone("lsjson", "--files-only",
                                  self.origem+separador+id_remoto, prazo=60))
            opcoes = [f"{id_remoto}/{e['Path']}" for e in entradas
                      if e.get("Size") == tamanho and correto(e["Path"])]
        except ValueError:
            # Também existem catálogos planos, com ID no nome renomeado.
            pass
        if not opcoes:
            if self._planos is None:
                self._planos = json.loads(via.executar_rclone("lsjson", "--files-only",
                                            self.origem, prazo=120))
            opcoes = [e["Path"] for e in self._planos if e.get("Size") == tamanho
                      and correto(e["Path"]) and tem_id(e["Path"])]
        return sorted(set(opcoes))

    def sha256(self, rel):
        p = PurePosixPath(rel)
        if p.is_absolute() or ".." in p.parts or ":" in rel or "\\" in rel:
            raise ValueError("Caminho inválido no backup.")
        if self.local:
            arquivo = self.local / p
            if arquivo.resolve() != arquivo or not arquivo.is_file():
                raise ValueError("Arquivo indisponível no backup.")
            return hash_arquivo(arquivo)
        with tempfile.TemporaryDirectory(prefix="biblio-prova-backup-") as pasta:
            copia = Path(pasta) / "backup.pdf"
            separador = "" if self.origem.endswith(":") else "/"
            via.executar_rclone("copyto", self.origem + separador + str(p), str(copia), prazo=300)
            return hash_arquivo(copia)


def cadastrados(raiz):
    arquivo = raiz / "_controle" / "envios-api.json"
    diario = fluxo.ler(arquivo, {"envios": {}})["envios"]
    return {str(r["id_remoto"]) for r in diario.values()
            if r.get("estado") == "cadastrado" and r.get("id_remoto")}


def simular(raiz, catalogo, local):
    resolvidos = cadastrados(raiz)
    candidatos = {}
    if resolvidos:
        previa = local.liberar_espaco(raiz, exibir=False)
        for item in previa["itens"]:
            id_remoto = str(item.get("id_remoto") or "")
            if id_remoto not in resolvidos:
                continue
            for caminho in item["arquivos"]:
                if Path(caminho).suffix.lower() == ".pdf":
                    candidatos[caminho] = id_remoto
    aptos, pendentes = [], []
    for caminho, id_remoto in sorted(candidatos.items()):
        print(f"Conferindo backup · {id_remoto} · {Path(caminho).name}", flush=True)
        try:
            pdf = fonte_local(raiz, caminho)
            tamanho = pdf.stat().st_size
            opcoes = catalogo.candidatos(id_remoto, pdf)
            sha = hash_arquivo(pdf) if opcoes else ""
            copia = next((p for p in opcoes if catalogo.sha256(p) == sha), None)
            if copia:
                aptos.append({"arquivo": caminho, "id_remoto": id_remoto,
                              "sha256": sha, "bytes": tamanho, "copia": copia})
                continue
            motivo = "Cópia idêntica ainda não localizada no Catálogo"
        except (OSError, ValueError) as exc:
            motivo = str(exc)
        pendentes.append({"arquivo": caminho, "id_remoto": id_remoto, "motivo": motivo})
    plano = {"catalogo": catalogo.origem, "aptos": aptos, "pendentes": pendentes,
             "bytes": sum(item["bytes"] for item in aptos)}
    fluxo.salvar(plano_path(raiz), plano)
    print(f"Prévia: {len(aptos)} PDFs com backup idêntico e {len(pendentes)} mantidos.", flush=True)
    return plano


def executar(raiz, revisao, local, lixeira=None):
    arquivo_plano = plano_path(raiz)
    bruto = arquivo_plano.read_bytes()
    if hashlib.sha256(bruto).hexdigest() != via.digest(revisao):
        raise ValueError("Gere uma nova prévia da limpeza.")
    plano = json.loads(bruto)
    catalogo = CatalogoBackup(raiz, plano["catalogo"])
    ids = cadastrados(raiz)
    historico_path = fluxo.pasta_controle(raiz) / ("limpeza-" + revisao + ".json")
    historico = fluxo.ler(historico_path, {"movimentos": {}})
    movimentos = historico["movimentos"]
    lixeira = lixeira or Path.home() / ".Trash"
    for item in plano["aptos"]:
        rel = item["arquivo"]
        anterior = movimentos.get(rel, {})
        if anterior.get("estado") == "movido":
            continue
        try:
            pdf = fonte_local(raiz, rel)
            if not pdf.exists() and anterior.get("destino"):
                destino = lixeira / Path(anterior["destino"]).name
                if destino.is_file() and hash_arquivo(destino) == item["sha256"]:
                    movimentos[rel] = {**anterior, "estado": "movido"}
                    fluxo.salvar(historico_path, historico)
                    continue
            if (item["id_remoto"] not in ids or hash_arquivo(pdf) != item["sha256"]
                    or catalogo.sha256(item["copia"]) != item["sha256"]):
                raise ValueError("A prova de cadastro ou de backup mudou após a prévia.")
        except (ValueError, OSError) as exc:
            movimentos[rel] = {"estado": "mantido", "motivo": str(exc)}
            fluxo.salvar(historico_path, historico)
            continue
        lixeira.mkdir(parents=True, exist_ok=True)
        destino = local._destino_lixeira(lixeira, pdf, item["id_remoto"])
        movimentos[rel] = {**item, "estado": "movendo", "destino": destino.name}
        fluxo.salvar(historico_path, historico)
        shutil.move(str(pdf), str(destino))
        movimentos[rel]["estado"] = "movido"
        fluxo.salvar(historico_path, historico)
        print(f"Movido para a Lixeira · {pdf.name}", flush=True)
    print(f"{sum(i['estado'] == 'movido' for i in movimentos.values())} PDFs liberados.", flush=True)


def status(raiz):
    caminho = plano_path(raiz)
    try:
        bruto = caminho.read_bytes()
    except FileNotFoundError:
        return {}
    plano = json.loads(bruto)
    sha = hashlib.sha256(bruto).hexdigest()
    historico = fluxo.ler(fluxo.pasta_controle(raiz) / ("limpeza-" + sha + ".json"), {})
    movidos = sum(i["estado"] == "movido" for i in historico.get("movimentos", {}).values())
    return {"sha": sha, "aptos": len(plano["aptos"]), "pendentes": len(plano["pendentes"]),
            "bytes": plano["bytes"], "movidos": movidos, "catalogo": plano["catalogo"]}


def plano_lote_path(raiz, origem):
    return fluxo.controle_lote(raiz, origem) / "limpeza-lote-conferencia.json"


def status_lote(raiz, origem):
    if not origem:
        return {}
    caminho = plano_lote_path(raiz, origem)
    plano = fluxo.ler(caminho, {})
    if not plano:
        return {}
    sha = hashlib.sha256(caminho.read_bytes()).hexdigest()
    historico=fluxo.ler(fluxo.controle_lote(raiz,origem)/("limpeza-drive-"+sha+".json"),{})
    movidos=sum(m.get("estado") in ("movido_lixeira_confirmado","arquivado_anteriormente")
                for m in historico.get("movimentos",{}).values())
    return {**{k: plano[k] for k in ("origem", "catalogo", "manifesto_sha256", "total",
                                 "confirmados", "copias_identicas", "pendentes", "bytes")},
            "sha": sha,
            "movidos": len(plano.get("arquivados", []))+movidos,
            "reutilizadas":plano.get("reutilizadas",0)}


def conferir_lote(raiz, origem, catalogo, *, destino=None, limite=None, completa=False):
    """Audita todos os itens de revisão atual, sem mover o original no Drive.

    A prova usa diário oficial por SHA, referência de manifesto, tamanho, SHA
    real da cópia e SHA real do objeto de origem, não o título/nome.
    """
    origem = fluxo.normalizar_origem(origem)
    if catalogo.origem == origem or catalogo.origem.startswith(origem+"/") or origem.startswith(catalogo.origem+"/"):
        raise ValueError("O Catálogo e o lote precisam ser locais independentes.")
    rel = fluxo.ler(fluxo.controle_lote(raiz, origem)/"validacao.json", {})
    if not rel:
        raise ValueError("Valide o lote selecionado antes de conferir o backup.")
    lote = via.OrigemLocal(origem) if origem.startswith("/") else via.OrigemRclone(origem)
    bruto = lote.manifesto()
    sha_manifesto = hashlib.sha256(bruto).hexdigest()
    if sha_manifesto != rel.get("manifesto_sha256") or not rel.get("revisao_confirmada"):
        raise ValueError("Manifesto mudou ou não foi confirmado. Valide a revisão atual.")
    manifesto = json.loads(bruto)
    diario = fluxo.ler(Path(raiz)/"_controle"/"envios-api.json", {"envios": {}})["envios"]
    confirmados, identicos, pendentes, outros = 0, [], [], 0
    arquivados = []
    reutilizadas=0
    anterior=fluxo.ler(destino or plano_lote_path(raiz,origem),{})
    reaproveitaveis={}
    if not completa and anterior.get("manifesto_sha256")==sha_manifesto and anterior.get("catalogo")==catalogo.origem:
        reaproveitaveis={p["tombo"]:p for p in anterior.get("itens",[])}
    agora=time.time()
    for item in manifesto["itens"]:
        tombo = item.get("tombo_id")
        ref = item.get("pdf") or {}
        digest = ref.get("sha256")
        registro = diario.get(digest, {})
        id_remoto = str(registro.get("id_remoto") or "")
        if registro.get("estado") != "cadastrado" or not id_remoto.isascii() or not id_remoto.isdigit():
            outros += 1
            continue
        confirmados += 1
        if limite is not None and len(identicos)+len(pendentes)>=limite:
            continue
        print(f"Conferindo Catálogo · {tombo} · ID {id_remoto}", flush=True)
        try:
            arq = via.caminho_relativo(lote.nome, ref.get("caminho_relativo"), ".", {".pdf"})
            tamanho = ref.get("tamanho_bytes")
            if type(tamanho) is not int or tamanho <= 0 or via.digest(digest) != digest:
                raise ValueError("Referência PDF incompleta.")
            if registro.get("sha256") != digest:
                raise ValueError("Diário não confirma SHA-256 do arquivo.")
            recibo = via.recibo_remoto(lote, tombo, digest, arq)
            if recibo:
                if (str(recibo["id_remoto"]) != id_remoto or recibo["catalogo"] != catalogo.origem
                        or (completa and catalogo.sha256(recibo["copia"]) != digest)):
                    raise ValueError("Recibo anterior exige nova conferência do Catálogo.")
                arquivados.append(recibo)
                reutilizadas+=int(not completa)
                continue
            lote.conferir(arq, ref)
            prova_anterior=reaproveitaveis.get(tombo,{})
            if (prova_anterior.get("sha256")==digest and str(prova_anterior.get("id_remoto"))==id_remoto
                    and prova_anterior.get("arquivo")==str(arq) and prova_anterior.get("bytes")==tamanho
                    and prova_anterior.get("comprovado_em",0)>agora-86400):
                # Prévia apenas: execução reconfere os dois PDFs sem usar cache.
                identicos.append(prova_anterior)
                reutilizadas+=1
                continue
            opcoes = catalogo.candidatos_por_prova(id_remoto, tamanho)
            copia = next((c for c in opcoes if catalogo.sha256(c)==digest), None)
            if copia is None:
                raise ValueError("Nenhuma cópia com o SHA-256 original encontrada no Catálogo.")
            if isinstance(lote, via.OrigemLocal):
                hash_origem = hash_arquivo(via.resolver(lote.raiz, str(arq), ".", {".pdf"}))
            else:
                # rclone copia apenas o item em área temporária, nunca altera o Drive.
                with lote.materializar({"pdf": arq}) as pasta:
                    hash_origem = hash_arquivo(via.resolver(pasta, str(arq), ".", {".pdf"}))
            if hash_origem != digest:
                raise ValueError("O PDF do lote mudou em relação ao diário.")
            identicos.append({"tombo": tombo, "id_remoto": id_remoto, "arquivo": str(arq),
                              "copia": copia, "sha256": digest, "bytes": tamanho, "comprovado_em":agora})
        except (OSError, ValueError, TypeError, KeyError) as exc:
            pendentes.append({"tombo": tombo, "id_remoto": id_remoto, "motivo": str(exc)})
    if lote.manifesto() != bruto:
        raise ValueError("Manifesto mudou durante a conferência; descarte a prévia.")
    plano = {"origem": origem, "catalogo": catalogo.origem, "manifesto_sha256":sha_manifesto,
             "total":len(manifesto["itens"]), "confirmados":confirmados, "nao_confirmados":outros,
             "copias_identicas":len(identicos)+len(arquivados), "pendentes":confirmados-len(identicos)-len(arquivados),
             "bytes":sum(x["bytes"] for x in identicos), "itens":identicos,
             "sem_prova":pendentes, "arquivados":arquivados, "somente_conferencia":True,
             "reutilizadas":reutilizadas, "conferido_em":agora, "completa":completa,
             "aviso":"Nada movido nesta conferência. Arquivar no Drive exige confirmação e recibo compartilhado."}
    fluxo.salvar(destino or plano_lote_path(raiz, origem), plano)
    print(f"Drive: {confirmados} confirmados; {len(identicos)+len(arquivados)} cópias idênticas; nenhuma remoção.", flush=True)
    return plano


def _remoto_drive(origem):
    via.validar_remoto(origem)
    nome = origem.split(":", 1)[0]+":"
    linhas = via.executar_rclone("listremotes", "--long", prazo=30).decode().splitlines()
    return any(linha.split()[:2] == [nome, "drive"] for linha in linhas)


def _gravar_recibo_drive(lote, recibo):
    rel = via.caminho_recibo_limpeza(recibo["tombo"], recibo["sha256"])
    alvo = lote.remoto+"/"+str(rel)
    # Conteúdo determinístico; retomada nunca sobrescreve recibos.
    bruto = (json.dumps(recibo, ensure_ascii=False, sort_keys=True, indent=2)+"\n").encode()
    with tempfile.TemporaryDirectory(prefix="biblio-recibo-limpeza-") as temp:
        arquivo = Path(temp)/"recibo.json"
        arquivo.write_bytes(bruto)
        via.executar_rclone("copyto", "--immutable", str(arquivo), alvo, prazo=60)
    if via.executar_rclone("cat", alvo, prazo=60) != bruto:
        raise ValueError("Recibo compartilhado não foi conferido; PDF mantido.")


def executar_lote_drive(raiz, origem, revisao, catalogo):
    """Só move para a lixeira do Drive (nunca purge), após prova e recibo."""
    origem = fluxo.normalizar_origem(origem)
    if origem.startswith("/") or not _remoto_drive(origem):
        raise ValueError("A limpeza remota é restrita ao backend Google Drive.")
    if not _remoto_drive(catalogo.origem):
        raise ValueError("O backup precisa ser o Catálogo no Google Drive.")
    if (catalogo.origem == origem or catalogo.origem.startswith(origem+"/")
            or origem.startswith(catalogo.origem+"/")):
        raise ValueError("O Catálogo deve ser independente do lote.")
    caminho = plano_lote_path(raiz, origem)
    bruto_plano = caminho.read_bytes()
    if hashlib.sha256(bruto_plano).hexdigest() != via.digest(revisao):
        raise ValueError("Gere uma nova conferência do lote.")
    plano = json.loads(bruto_plano)
    if plano.get("catalogo") != catalogo.origem or plano.get("origem") != origem:
        raise ValueError("Plano de outro lote ou Catálogo.")
    lote = via.OrigemRclone(origem)
    manifesto = lote.manifesto()
    sha_manifesto = hashlib.sha256(manifesto).hexdigest()
    if sha_manifesto != plano.get("manifesto_sha256"):
        raise ValueError("O manifesto mudou; nada será movido.")
    itens = {i["tombo_id"]:i for i in json.loads(manifesto)["itens"]}
    historico_path = fluxo.controle_lote(raiz, origem)/("limpeza-drive-"+revisao+".json")
    historico = fluxo.ler(historico_path, {"movimentos":{}})
    for prova in plano["itens"]:
        tombo = prova["tombo"]
        try:
            ref = itens[tombo]["pdf"]
            digest = via.digest(ref["sha256"])
            rel = via.caminho_relativo(lote.nome, ref["caminho_relativo"], ".", {".pdf"})
            diario = fluxo.ler(Path(raiz)/"_controle"/"envios-api.json", {"envios":{}})["envios"]
            registro = diario.get(digest,{})
            id_remoto = str(registro.get("id_remoto") or "")
            if (registro.get("estado")!="cadastrado" or registro.get("sha256")!=digest
                    or id_remoto!=str(prova["id_remoto"]) or digest!=prova["sha256"]
                    or str(rel)!=prova["arquivo"] or ref["tamanho_bytes"]!=prova["bytes"]
                    or not id_remoto.isascii() or not id_remoto.isdigit()):
                raise ValueError("A prova oficial de cadastro ou referência mudou.")
            if lote.manifesto()!=manifesto:
                raise ValueError("Manifesto alterado durante a limpeza.")
            # Independente da prova anterior: conferir Catálogo real e PDF real.
            if catalogo.sha256(prova["copia"])!=digest:
                raise ValueError("Cópia do Catálogo mudou.")
            if rel not in lote.inventario():
                if via.recibo_remoto(lote,tombo,digest,rel):
                    historico["movimentos"][tombo]={"estado":"arquivado_anteriormente"}
                    fluxo.salvar(historico_path,historico)
                    continue
                raise ValueError("PDF não localizado e recibo ausente; conferir manualmente.")
            lote.conferir(rel,ref)
            with lote.materializar({"pdf":rel}) as pasta:
                if hash_arquivo(via.resolver(pasta,str(rel),".",{".pdf"}))!=digest:
                    raise ValueError("PDF de origem mudou.")
            entrada=lote._arquivos.get(rel,{})
            drive_id=entrada.get("ID")
            if not drive_id:
                raise ValueError("ID do objeto no Drive ausente; manter PDF.")
            recibo={"contrato":"limpeza_drive_v1","tombo":tombo,"id_remoto":id_remoto,
                    "sha256":digest,"manifesto_sha256":sha_manifesto,"bytes":prova["bytes"],
                    "catalogo":catalogo.origem,"copia":prova["copia"],"arquivo":str(rel),
                    "drive_id":drive_id}
            _gravar_recibo_drive(lote,recibo)
            # Reconferência imediata da revisão e identidade exata do objeto.
            info=json.loads(via.executar_rclone("lsjson","--stat",origem+"/"+str(rel),prazo=45))
            if (info.get("ID")!=drive_id or info.get("Size")!=prova["bytes"]
                    or not entrada.get("ModTime") or info.get("ModTime")!=entrada.get("ModTime")
                    or lote.manifesto()!=manifesto):
                raise ValueError("Objeto ou manifesto alterado; PDF mantido.")
            historico["movimentos"][tombo]={"estado":"movendo","recibo":recibo}
            fluxo.salvar(historico_path,historico)
            via.executar_rclone("deletefile", "--drive-use-trash=true", origem+"/"+str(rel), prazo=60)
            # A prova definitiva da retirada exige listagem posterior do lote.
            historico["movimentos"][tombo]["estado"]="lixeira_solicitada"
            fluxo.salvar(historico_path,historico)
        except (OSError,ValueError,KeyError,TypeError) as exc:
            historico["movimentos"][tombo]={"estado":"mantido","motivo":str(exc)}
            fluxo.salvar(historico_path,historico)
    depois=via.OrigemRclone(origem)
    for tombo,m in historico["movimentos"].items():
        if m.get("estado")=="lixeira_solicitada":
            rel=PurePosixPath(m["recibo"]["arquivo"])
            if rel not in depois.inventario() and via.recibo_remoto(depois,tombo,m["recibo"]["sha256"],rel):
                m["estado"]="movido_lixeira_confirmado"
    fluxo.salvar(historico_path,historico)
    print("Drive: "+str(sum(m["estado"]=="movido_lixeira_confirmado" for m in historico["movimentos"].values()))
          +" movimentos para a Lixeira confirmados; originais não comprovados mantidos.",flush=True)
    return historico


def conferir_todos_lotes(raiz, base, catalogo, *, completa=False):
    """Primeira varredura e atualizações incrementais: apenas lotes já validados.
    Relatórios ficam separados por lote/revisão; nenhum PDF é movido."""
    resumo=[]
    for lote in fluxo.inventario_lotes(base):
        origem=lote["origem"]
        if not lote["pronto"] or not (fluxo.controle_lote(raiz,origem)/"validacao.json").is_file():
            resumo.append({"origem":origem,"estado":"aguarda_validacao"})
            continue
        try:
            r=conferir_lote(raiz,origem,catalogo,completa=completa)
            resumo.append({k:r[k] for k in ("origem","confirmados","copias_identicas","pendentes","reutilizadas")})
        except (OSError,ValueError,KeyError,TypeError) as exc:
            resumo.append({"origem":origem,"estado":"erro","motivo":str(exc)})
    fluxo.salvar(fluxo.pasta_controle(raiz)/"limpeza-auditoria-incremental.json",
                 {"catalogo":catalogo.origem,"base":base,"lotes":resumo,"quando":time.time()})
    return resumo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("acao", choices=("simular", "executar", "conferir_lote", "conferir_todos_lotes", "executar_lote_drive"))
    parser.add_argument("--raiz", type=Path, required=True)
    parser.add_argument("--catalogo")
    parser.add_argument("--sha")
    parser.add_argument("--origem")
    parser.add_argument("--completa", action="store_true")
    args = parser.parse_args()
    try:
        raiz = args.raiz.resolve()
        local = via.carregar_motor("biblioteca_via_limpeza", "biblioteca-local.py")
        with local.trava_execucao(raiz, "Limpeza com backup conferido"):
            if args.acao == "simular":
                simular(raiz, CatalogoBackup(raiz, args.catalogo), local)
            elif args.acao == "conferir_lote":
                conferir_lote(raiz, args.origem, CatalogoBackup(raiz, args.catalogo), completa=args.completa)
            elif args.acao == "conferir_todos_lotes":
                conferir_todos_lotes(raiz,args.origem,CatalogoBackup(raiz,args.catalogo),completa=args.completa)
            elif args.acao == "executar_lote_drive":
                executar_lote_drive(raiz, args.origem, args.sha, CatalogoBackup(raiz, args.catalogo))
            else:
                executar(raiz, args.sha, local)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"Limpeza interrompida: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
