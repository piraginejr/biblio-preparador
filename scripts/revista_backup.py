#!/usr/bin/env python3
"""Backups de entrega imutáveis: valida, copia e reconcilia sem sobrescrever."""

import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKUPS = ROOT / "backups"
DROPBOX = Path.home() / "Library/CloudStorage/Dropbox/arquivos temporários/revista"
KINGSTON_VOLUME = Path("/Volumes/kingston projetos")
KINGSTON = KINGSTON_VOLUME / "projetos/revista"
HEX64 = re.compile(r"[0-9a-f]{64}")
HEX40 = re.compile(r"[0-9a-f]{40}")
CONTEXTO_NOME = "REVISTA_CONTEXTO_E_CONTINUIDADE.md"
CONTEXTO = ROOT / "docs" / CONTEXTO_NOME
ACERVO_VIA_EXPRESSA = "acervo-via-expressa"


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def marca(archive):
    return archive.with_name(archive.name + ".sha256")


def ler_marca(archive):
    parts = marca(archive).read_text(encoding="utf-8").strip().split(maxsplit=1)
    if len(parts) != 2 or not HEX64.fullmatch(parts[0]) or parts[1] != archive.name:
        raise ValueError("marca SHA-256 inválida")
    return parts[0]


def copiar_verificado(src, dest, esperado, privado=False):
    """Cria nova cópia; um destino divergente fica intocado."""
    if src.is_symlink() or dest.is_symlink():
        raise ValueError("link simbólico inesperado")
    if digest(src) != esperado:
        raise ValueError("origem divergente")
    if dest.exists():
        if dest.is_file() and digest(dest) == esperado:
            return "já verificado"
        raise FileExistsError("destino existente com conteúdo diferente; preservado")
    if not dest.parent.is_dir():
        raise FileNotFoundError("pasta de destino ausente")

    # O_EXCL impede que uma corrida ou outro operador cause sobrescrita.
    # Nunca copiar sobre um caminho que já exista; conferir o arquivo recém-criado.
    criada = False
    try:
        mode = 0o600 if privado else 0o666
        with os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "wb") as out, src.open("rb") as source:
            criada = True
            shutil.copyfileobj(source, out, 1024 * 1024)
            out.flush()
            os.fsync(out.fileno())
        if digest(dest) != esperado:
            raise IOError("hash da cópia divergente")
    except Exception:
        if criada:
            dest.unlink(missing_ok=True)
        raise
    return "copiado e verificado"


def sincronizar_arquivo(archive, destino, volume=None, privado=False):
    if volume is not None and (not volume.is_dir() or not os.path.ismount(volume)):
        return {"estado": "pendente", "motivo": "volume não montado"}
    if not destino.is_dir():
        return {"estado": "pendente", "motivo": "pasta de destino ausente"}
    try:
        sha = ler_marca(archive)
        privado = privado or archive.name.startswith("backup-ambiente-")
        resultado = copiar_verificado(archive, destino / archive.name, sha, privado=privado)
        copiar_verificado(marca(archive), destino / marca(archive).name, digest(marca(archive)), privado=privado)
        return {"estado": "verificado", "sha256": sha, "resultado": resultado}
    except (OSError, ValueError) as exc:
        return {"estado": "pendente", "motivo": str(exc)}


def pasta_privada(p):
    """Cria somente a subpasta de um destino já existente; rejeita links."""
    if p.is_symlink():
        raise ValueError("pasta de continuidade é link simbólico")
    p.mkdir(mode=0o700, exist_ok=True)
    if not p.is_dir():
        raise ValueError("pasta de continuidade inválida")
    return p


def sincronizar_acervo(archive, destino, volume=None):
    """Replica somente snapshots privados marcados, fora das entregas técnicas."""
    if volume is not None and (not volume.is_dir() or not os.path.ismount(volume)):
        return {"estado": "pendente", "motivo": "volume não montado"}
    if not destino.is_dir():
        return {"estado": "pendente", "motivo": "pasta de destino ausente"}
    try:
        if archive.parent.is_symlink() or marca(archive).is_symlink():
            raise ValueError("link simbólico no acervo privado")
        pasta = pasta_privada(destino / ACERVO_VIA_EXPRESSA)
        return sincronizar_arquivo(archive, pasta, volume, privado=True)
    except (OSError, ValueError) as exc:
        return {"estado": "pendente", "motivo": str(exc)}


def gravar_recibo(recibos, nome, r):
    fd, tmp = tempfile.mkstemp(dir=recibos, prefix=".recibo-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump({**r, "conferido_em": datetime.now().astimezone().isoformat()}, out, ensure_ascii=False, indent=2)
            out.write("\n")
        os.replace(tmp, recibos / nome)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def snapshot_continuar(contexto, historico):
    """Guarda uma revisão por hash, mesmo quando nenhum destino está online."""
    if contexto.is_symlink() or not contexto.is_file():
        raise ValueError("documento de continuidade ausente ou inválido")
    dados = contexto.read_bytes()
    if not dados or not dados.decode("utf-8").strip():
        raise ValueError("documento de continuidade vazio")
    sha = hashlib.sha256(dados).hexdigest()
    alvo = historico / (sha + ".md")
    fd, tmp = tempfile.mkstemp(dir=historico, prefix=".revisao-")
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(dados)
            out.flush()
            os.fsync(out.fileno())
        copiar_verificado(Path(tmp), alvo, sha, privado=True)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return alvo


def copiar_continuidade(historico, atual, destino, volume=None):
    """Prioriza a revisão atual; falha de histórico antigo não bloqueia as outras.

    Uma cópia divergente nunca é sobrescrita. Atualizar o documento estável
    exige verificar a revisão atual e a anterior arquivada. Cada erro de
    histórico é retentável e explícito; verificado significa tudo conferido.
    """
    try:
        if volume is not None and (not volume.is_dir() or not os.path.ismount(volume)):
            raise ValueError("volume não montado")
        if not destino.is_dir():
            raise ValueError("pasta de destino ausente")
        pasta = pasta_privada(destino / "continuidade")
        arquivo = pasta / CONTEXTO_NOME
        hist = pasta_privada(pasta / "historico")
        versoes = {p.stem:p for p in sorted(historico.glob("*.md")) if HEX64.fullmatch(p.stem)}
        sha = atual.stem
        if versoes.get(sha) != atual or atual.is_symlink() or digest(atual) != sha:
            raise ValueError("revisão atual local inválida")
        conferidas, pendentes = set(), {}

        def replicar(revisao):
            if revisao in conferidas:
                return True
            if revisao in pendentes:
                return False
            p = versoes[revisao]
            try:
                copiar_verificado(p, hist / p.name, revisao, privado=True)
                conferidas.add(revisao)
                return True
            except (OSError, ValueError) as exc:
                pendentes[revisao] = str(exc)
                return False

        # O último checkpoint, que permite recuperar contexto em outra
        # estação, deve ser replicado antes da fila de revisões antigas.
        atual_ok = replicar(sha)
        atual_recibo = {"estado": "pendente"}
        if not atual_ok:
            atual_recibo["motivo"] = "histórico da revisão atual pendente"
        else:
            try:
                if arquivo.is_symlink():
                    raise ValueError("documento de destino é link simbólico")
                if not arquivo.exists():
                    copiar_verificado(atual, arquivo, sha, privado=True)
                else:
                    anterior = digest(arquivo)
                    if anterior != sha:
                        if anterior not in versoes:
                            raise FileExistsError("edição divergente no destino; preservada")
                        if not replicar(anterior) or digest(hist / (anterior + ".md")) != anterior:
                            raise ValueError("revisão anterior não está preservada")
                        # Uma estação defasada não pode vencer por ter feito
                        # o último backup. Detectar retrocesso append-only.
                        anterior_bytes = versoes[anterior].read_bytes()
                        novos_bytes = atual.read_bytes()
                        if anterior_bytes != novos_bytes and anterior_bytes.startswith(novos_bytes):
                            raise ValueError("destino contém continuação mais recente; preservado")
                        fd, tmp = tempfile.mkstemp(dir=pasta, prefix=".atualizando-")
                        try:
                            with os.fdopen(fd, "wb") as out:
                                out.write(novos_bytes)
                                out.flush()
                                os.fsync(out.fileno())
                            if digest(Path(tmp)) != sha or arquivo.is_symlink() or digest(arquivo) != anterior:
                                raise ValueError("cópia ou destino alterado durante a atualização")
                            os.replace(tmp, arquivo)
                        finally:
                            Path(tmp).unlink(missing_ok=True)
                if digest(arquivo) != sha:
                    raise ValueError("hash do documento atual divergente")
                atual_recibo = {"estado": "verificado", "sha256": sha}
            except (OSError, ValueError) as exc:
                atual_recibo["motivo"] = str(exc)

        # Retenta a fila histórica inteira, sem apagar conflitos e sem
        # parar em um placeholder/erro transitório do provedor de arquivos.
        for revisao in versoes:
            replicar(revisao)
        completo = atual_recibo["estado"] == "verificado" and not pendentes
        result = {"estado": "verificado" if completo else "pendente",
                  "sha256": sha, "versoes": len(versoes),
                  "copia_atual": atual_recibo,
                  "revisao_atual_historico": "verificado" if atual_ok else "pendente",
                  "historico_verificado": len(conferidas),
                  "historico_pendentes": [{"sha256": r, "motivo": m} for r,m in pendentes.items()]}
        if not completo:
            result["motivo"] = atual_recibo.get("motivo", "histórico antigo pendente; cópia atual conferida")
        return result
    except (OSError, ValueError) as exc:
        return {"estado": "pendente", "motivo": str(exc)}


def registrar_continuidade(backups, contexto, dropbox=None, kingston=None, volume=None):
    """Só um processo por vez; copia exclusivamente o documento autorizado."""
    backups.mkdir(parents=True, exist_ok=True)
    pasta = pasta_privada(backups / "continuidade")
    historico = pasta_privada(pasta / "historico")
    with (pasta / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        atual = snapshot_continuar(contexto, historico)
        if dropbox is None and kingston is None:
            return atual
        r = {
            "arquivo": CONTEXTO_NOME, "sha256": atual.stem,
            "dropbox_pasta_local": copiar_continuidade(historico, atual, dropbox),
            "kingston": copiar_continuidade(historico, atual, kingston, volume),
        }
        r["dropbox_pasta_local"]["nuvem"] = "conferir sincronização/recibo do Dropbox separadamente"
        return r


def sincronizar(backups=BACKUPS, dropbox=DROPBOX, kingston=KINGSTON, volume=KINGSTON_VOLUME, contexto=None):
    """Retentativa idempotente; inclui ambiente gerenciado e acervo privado."""
    backups.mkdir(parents=True, exist_ok=True)
    recibos = backups / "recibos"
    recibos.mkdir(exist_ok=True)
    tudo = True
    if (backups / "ambiente/runtime").is_dir():
        try:
            import ambiente_biblio
            camadas = ambiente_biblio.snapshot(backups)
            gravar_recibo(recibos, "ambiente-inventario.json",
                          {"estado": "capturado", "arquivos": [p.name for p in camadas]})
        except (OSError, ValueError) as exc:
            tudo = False
            gravar_recibo(recibos, "ambiente-inventario.json",
                          {"estado": "pendente", "motivo": str(exc)})
    if (backups / "ambiente/operacional-automatico.json").exists():
        try:
            import ambiente_biblio
            arquivo = ambiente_biblio.operacional_automatico(backups)
            gravar_recibo(recibos, "ambiente-operacional.json",
                          {"estado": "capturado", "arquivo": arquivo.name})
        except (OSError, ValueError) as exc:
            tudo = False
            gravar_recibo(recibos, "ambiente-operacional.json",
                          {"estado": "pendente", "motivo": str(exc)})
    archives = list(backups.glob("backup-motor-*.zip"))
    archives.extend(backups.glob("backup-ambiente-*.tar.gz"))
    privados = list((backups / ACERVO_VIA_EXPRESSA).glob("*.zip"))
    for archive in sorted(archives + privados):
        if not marca(archive).is_file():
            continue
        copiar = sincronizar_acervo if archive in privados else sincronizar_arquivo
        r = {
            "arquivo": archive.name,
            "dropbox_pasta_local": copiar(archive, dropbox),
            "kingston": copiar(archive, kingston, volume),
        }
        r["dropbox_pasta_local"]["nuvem"] = "conferir sincronização/recibo do Dropbox separadamente"
        tudo &= all(r[d]["estado"] == "verificado" for d in ("dropbox_pasta_local", "kingston"))
        gravar_recibo(recibos, archive.name + ".json", r)
        print(json.dumps(r, ensure_ascii=False))
    if contexto is not None:
        try:
            r = registrar_continuidade(backups, contexto, dropbox, kingston, volume)
            tudo &= all(r[d]["estado"] == "verificado" for d in ("dropbox_pasta_local", "kingston"))
        except (OSError, ValueError) as exc:
            r = {"arquivo": CONTEXTO_NOME, "estado": "pendente", "motivo": str(exc)}
            tudo = False
        gravar_recibo(recibos, "continuidade.json", r)
        print(json.dumps(r, ensure_ascii=False))
    return tudo


def carregar_verificador(root):
    spec = importlib.util.spec_from_file_location("verificar_motor", root / "packaging/macos/verificar_motor.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def preparar(root, nome, mac, legado, main):
    """Gera entrega técnica do pacote validado, sem copiar acervo/memórias locais."""
    if not re.fullmatch(r"backup-motor-[A-Za-z0-9._-]+\.zip", nome):
        raise ValueError("nome de backup inválido")
    if not all(HEX40.fullmatch(x) for x in (mac, legado, main)):
        raise ValueError("informar os três hashes remotos previamente conferidos")
    source = root / "99-FERRAMENTAS"
    app = root / "dist/Biblio Preparador.app"
    base = app / "Contents/Resources/pacote-base"
    engine = base / "99-FERRAMENTAS"
    v = carregar_verificador(root)
    if v.inventario(source) != v.inventario(engine) or not v.manifesto_valido(engine):
        raise ValueError("fontes e pacote não correspondem; não gerar entrega")
    if any(p.is_file() or p.is_symlink() for p in (base / "livros").rglob("*")):
        raise ValueError("pacote contém dados na estrutura livros; não arquivar")
    manifest = json.loads((engine / "versao-motor.json").read_text(encoding="utf-8"))
    outdir = root / "backups"
    outdir.mkdir(exist_ok=True)
    archive = outdir / nome
    if archive.exists() or marca(archive).exists():
        raise FileExistsError("backup existente; escolha novo nome, sem sobrescrever")
    selected = {}

    def incluir(path, arc):
        if path.is_symlink():
            raise ValueError(f"link inesperado em {arc}")
        if path.is_file():
            if "__pycache__" in path.parts or path.name == ".DS_Store":
                return
            if path.suffix in {".key", ".pdf", ".pyc"} or path.name.startswith(".env"):
                raise ValueError(f"arquivo não autorizado no pacote: {arc}")
            if path.suffix == ".pem" and path.name != "SectigoPublicServerAuthenticationCADVR36.pem":
                raise ValueError(f"certificado não previsto: {arc}")
            selected[str(arc)] = path

    # O pacote-base contém as memórias versionáveis, não as aprendidas no acervo.
    for p in engine.rglob("*"):
        incluir(p, Path("99-FERRAMENTAS") / p.relative_to(engine))
    for p in app.rglob("*"):
        incluir(p, p.relative_to(root))
    for folder in ("packaging", "scripts"):
        for p in (root / folder).rglob("*"):
            incluir(p, p.relative_to(root))
    for p in (root / "docs").glob("*.md"):
        if p.name != "REVISTA_CONTEXTO_E_CONTINUIDADE.md":
            incluir(p, p.relative_to(root))
    # O canal estável possui um manifesto público, distinto de JSONs de
    # auditoria/acervo em docs/. Não ampliar esta seleção por extensão.
    manifesto_homologado = root / "docs" / "MOTOR_HOMOLOGADO.json"
    if manifesto_homologado.is_file():
        incluir(manifesto_homologado, manifesto_homologado.relative_to(root))
    for f in ("AGENTS.md", ".gitignore", "README.md", "versao-motor.json"):
        if (root / f).is_file():
            incluir(root / f, Path(f))
    RECEIPT = {
        "tipo": "backup técnico sem acervo nem conversas privadas",
        "versao_motor": manifest["versao"], "arquivos_manifesto": len(manifest["arquivos"]),
        "refs_confirmadas_informadas": {"codex/app-mac-biblio": mac, "desenvolvimento-biblio": legado, "main": main},
        "gerado_em": datetime.now().astimezone().isoformat(),
    }
    # ZIP exclusivo; a marca SHA-256 só aparece quando o arquivo foi conferido.
    try:
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for arc, p in sorted(selected.items()):
                z.write(p, arc)
            # Preservar a estrutura vazia que o app espera, sem dados do usuário.
            for p in app.rglob("*"):
                if p.is_dir() and not any(p.iterdir()):
                    z.write(p, p.relative_to(root))
            z.writestr("RECIBO-TECNICO.json", json.dumps(RECEIPT, ensure_ascii=False, indent=2) + "\n")
        with zipfile.ZipFile(archive) as z:
            if z.testzip() is not None:
                raise ValueError("ZIP com membro inválido")
        sha = digest(archive)
        with marca(archive).open("x", encoding="utf-8") as out:
            out.write(f"{sha}  {archive.name}\n")
    except Exception:
        # Sem marcador pronto, a sincronização automática não copiará o ZIP incompleto.
        raise
    print(f"{archive}\nSHA-256: {sha}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    build = sub.add_parser("preparar")
    build.add_argument("--nome", default=datetime.now().strftime("backup-motor-%Y-%m-%d-%H%M%S.zip"))
    build.add_argument("--mac", required=True)
    build.add_argument("--legado", required=True)
    build.add_argument("--main", required=True)
    sub.add_parser("sincronizar")
    sub.add_parser("registrar-contexto")
    args = parser.parse_args()
    if args.cmd == "preparar":
        preparar(ROOT, args.nome, args.mac, args.legado, args.main)
        return 0
    if args.cmd == "registrar-contexto":
        print(registrar_continuidade(BACKUPS, CONTEXTO))
        return 0
    sucesso = sincronizar(contexto=CONTEXTO)
    # O LaunchAgent já autorizado chama este comando a cada cinco minutos.
    # A retenção tem cadência semanal própria e não impede a replicação.
    try:
        import revista_retencao
        r = revista_retencao.run()
        print(json.dumps({"retencao": r.get("estado"), "motivo": r.get("motivo")}, ensure_ascii=False))
    except Exception as exc:
        gravar_recibo(BACKUPS / "recibos", "retencao-erro.json",
                      {"estado": "pendente", "motivo": str(exc)})
        sucesso = False
    return 0 if sucesso else 2


if __name__ == "__main__":
    raise SystemExit(main())
