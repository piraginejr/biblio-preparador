#!/usr/bin/env python3
"""Retenção conservadora de cópias de apps GERADAS pelo projeto; nunca do acervo."""
import argparse
import fcntl
import hashlib
import json
import os
import plistlib
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath

import revista_backup as b

APP = "Biblio Preparador.app"
PACKAGE = Path("Contents/Resources/pacote-base/99-FERRAMENTAS")
BUNDLE = "br.org.pibcuritiba.biblio-preparador"
DAYS = 30
INTERVAL = timedelta(days=7)
HIDDEN = re.compile(r"\.Biblio Preparador\.v\d+-preservado-v\d+-antes-de-v\d+-\d{8}-\d{6}\.app")
PRESERVED = re.compile(r"v\d+-antes-de-v\d+-\d{8}-\d{6}")
CANDIDATE = re.compile(r"v\d+-[a-zA-Z0-9_-]+")
SUPPORT = Path.home() / "Library/Application Support/Biblio Preparador/revista"


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def date(s):
    d = datetime.fromisoformat(s)
    if d.tzinfo is None:
        raise ValueError("data sem fuso")
    return d


def version(s):
    if not re.fullmatch(r"\d+\.\d+\.\d+", s):
        raise ValueError("versão desconhecida")
    return tuple(map(int, s.split(".")))


def safe_dir(p):
    # Nenhum componente simbólico ou redirecionado.
    if not p.is_dir() or p.resolve() != p.absolute():
        raise ValueError("diretório não canônico: " + str(p))
    return p


def tree(p):
    """Fingerprint de arquivos, diretórios, modos; recusa links e arquivos especiais."""
    safe_dir(p)
    entries = []
    for f in sorted([p] + list(p.rglob("*"))):
        st = f.lstat()
        mode = stat.S_IMODE(st.st_mode)
        rel = str(f.relative_to(p))
        if stat.S_ISDIR(st.st_mode):
            entries.append([rel, "dir", mode])
        elif stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
            entries.append([rel, "file", mode, st.st_size, b.digest(f)])
        else:
            raise ValueError("link ou arquivo especial: " + rel)
    return hashlib.sha256(json.dumps(entries, ensure_ascii=False).encode()).hexdigest()


def identity(p, verifier):
    safe_dir(p)
    meta = plistlib.loads((p / "Contents/Info.plist").read_bytes())
    if meta.get("CFBundleIdentifier") != BUNDLE:
        raise ValueError("bundle inesperado")
    v = meta["CFBundleShortVersionString"]
    version(v)
    engine = p / PACKAGE
    safe_dir(engine)
    sha = read(engine / "versao-motor.json")["versao"]
    if not b.HEX64.fullmatch(sha) or not verifier.manifesto_valido(engine):
        raise ValueError("manifesto do app inválido")
    # A cópia distribuída deve conter apenas a estrutura vazia do acervo.
    books = engine.parent / "livros"
    if books.exists() and any(x.is_file() or x.is_symlink() for x in books.rglob("*")):
        raise ValueError("bundle contém dados de acervo; preservar")
    return {"versao": v, "motor_sha256": sha, "arvore_sha256": tree(p)}


def sources(root, apps):
    yield apps / APP, "ativo"
    yield root / "dist" / APP, "dist_protegido"
    for p in sorted(apps.glob(".Biblio Preparador.*.app")):
        if HIDDEN.fullmatch(p.name):
            yield p, "copia_instalador"
    for p in sorted((root / "backups/versoes-preservadas").glob("*/" + APP)):
        if PRESERVED.fullmatch(p.parent.name):
            yield p, "copia_instalador"
    for p in sorted((root / "backups/rascunhos-desenvolvimento").glob("*/dist/" + APP)):
        if CANDIDATE.fullmatch(p.parent.parent.name):
            yield p, "candidato"


def inventory(root, apps, verifier):
    rows = []
    for p, kind in sources(root, apps):
        if not p.exists() and not p.is_symlink():
            continue
        row = {"caminho": str(p), "tipo": kind}
        try:
            row.update(identity(p, verifier))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            row["erro"] = str(exc)
        rows.append(row)
    return rows


def stable(root, rows, support, verifier, now):
    """O manifesto de release operacional é produzido na promoção, NUNCA pela limpeza."""
    doc = read(root / "docs/MOTOR_HOMOLOGADO.json")
    h = doc.get("homologacao_operacional", {})
    v, sha = doc["app_versao"], doc["motor_sha256"]
    active = [r for r in rows if r["tipo"] == "ativo" and "erro" not in r]
    if (doc.get("estado") != "homologado_operacional"
            or not b.HEX40.fullmatch(doc.get("commit_fontes_verificado", ""))
            or not b.HEX40.fullmatch(h.get("commit_publicado", ""))
            or h.get("envio_documentos_verificado") is not True
            or h.get("console_duas_janelas") is not True
            or len(active) != 1 or active[0]["versao"] != v
            or active[0]["motor_sha256"] != sha
            or not verifier.manifesto_valido(support / "99-FERRAMENTAS")
            or read(support / "99-FERRAMENTAS/versao-motor.json")["versao"] != sha):
        raise ValueError("homologação operacional/publicação e instalação coincidentes ainda não comprovadas")
    if now - date(h["confirmado_em"]) < timedelta(days=DAYS):
        raise ValueError("homologação operacional ainda não completou 30 dias")
    return version(v)


def protected(row, stable_v, keep):
    return ("erro" in row or row["tipo"] in ("ativo", "dist_protegido")
            or version(row["versao"]) >= stable_v
            or version(row["versao"]) in keep)


def verify_zip(archive, expected, temp_parent):
    if archive.is_symlink() or not archive.is_file():
        raise ValueError("arquivo de retenção ausente ou simbólico")
    # Ditto preserva os metadados macOS; não extrair um ZIP com caminhos
    # absolutos, travessia, links ou conteúdo além da própria app.
    with zipfile.ZipFile(archive) as z:
        for item in z.infolist():
            p = PurePosixPath(item.filename)
            if (p.is_absolute() or ".." in p.parts or not p.parts
                    or p.parts[0] not in (APP, "__MACOSX")
                    or stat.S_ISLNK(item.external_attr >> 16)):
                raise ValueError("ZIP inválido para restauração")
    with tempfile.TemporaryDirectory(dir=temp_parent, prefix="restauracao-") as td:
        subprocess.run(["/usr/bin/ditto", "-x", "-k", str(archive), td],
                       check=True, timeout=120, capture_output=True)
        if tree(Path(td) / APP) != expected:
            raise ValueError("restauração não equivale à cópia original")


def archive_for(path, expected, backups, work):
    archive = backups / ("backup-motor-retencao-" + expected + ".zip")
    if not archive.exists():
        with tempfile.TemporaryDirectory(dir=work, prefix="arquivar-") as td:
            stage = Path(td) / APP
            subprocess.run(["/usr/bin/ditto", str(path), str(stage)], check=True,
                           timeout=120, capture_output=True)
            if tree(stage) != expected or tree(path) != expected:
                raise ValueError("cópia alterada durante arquivamento")
            z = Path(td) / "copia.zip"
            subprocess.run(["/usr/bin/ditto", "-c", "-k", "--sequesterRsrc", "--keepParent",
                            str(stage), str(z)], check=True, timeout=120, capture_output=True)
            verify_zip(z, expected, work)
            b.copiar_verificado(z, archive, b.digest(z), privado=True)
    verify_zip(archive, expected, work)
    sha = b.digest(archive)
    marker = b.marca(archive)
    if not marker.exists():
        with marker.open("x", encoding="utf-8") as f:
            f.write(sha + "  " + archive.name + "\n")
    if b.ler_marca(archive) != sha:
        raise ValueError("marca divergente")
    return archive, sha


def cloud_hash(root, archive):
    rclone = root / "backups/ambiente/runtime/cli/rclone"
    # Remote Dropbox já autorizado e existente; nenhuma configuração/credencial alterada.
    cfg = root / "backups/retencao/config.json"
    if cfg.is_symlink() or not cfg.is_file():
        raise ValueError("configuração privada de Dropbox não disponível")
    remote = read(cfg)["dropbox_remote"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+:/[^\n]+", remote):
        raise ValueError("remote Dropbox inválido")
    result = subprocess.run([str(rclone), "cat", remote.rstrip("/") + "/" + archive.name,
                             "--contimeout", "10s", "--timeout", "30s", "--retries", "1"],
                            capture_output=True, timeout=60)
    if result.returncode:
        raise ValueError("Dropbox remoto não pôde ser conferido")
    return hashlib.sha256(result.stdout).hexdigest()


def confirm_copies(root, archive, sha, dropbox, kingston, volume):
    if b.digest(archive) != sha or b.ler_marca(archive) != sha:
        raise ValueError("arquivo local divergente")
    if not volume.is_dir() or not os.path.ismount(volume):
        raise ValueError("Kingston desconectado")
    safe_dir(kingston)
    for dest in (dropbox, kingston):
        p = dest / archive.name
        if p.is_symlink() or not p.is_file() or b.digest(p) != sha:
            raise ValueError("backup não verificado em " + str(dest))
    if cloud_hash(root, archive) != sha:
        raise ValueError("SHA-256 remoto Dropbox divergente")


def journal(work, name, data):
    b.gravar_recibo(work, name, data)


def quarantine(p, row, archive, sha, work, now):
    q = work / "quarentena"
    safe_dir(q)
    key = hashlib.sha256(str(p).encode() + row["arvore_sha256"].encode()).hexdigest()
    dest = q / key
    dest.mkdir(mode=0o700, exist_ok=False)
    entry = {**row, "arquivo": archive.name, "zip_sha256": sha,
             "quarentena_em": now.isoformat(), "estado": "intencao"}
    journal(dest, "registro.json", entry)
    if tree(p) != row["arvore_sha256"] or p.stat().st_dev != dest.stat().st_dev:
        raise ValueError("cópia mudou ou volume diferente; preservada")
    # Rename atômico, sem copiar/apagar e sem sobrescrever destino.
    p.rename(dest / APP)
    journal(dest, "registro.json", {**entry, "estado": "quarentena"})
    return str(dest)


def purge(root, work, stable_v, keep, verify, now):
    results = []
    for p in sorted((work / "quarentena").glob("*")):
        try:
            safe_dir(p)
            if not b.HEX64.fullmatch(p.name):
                continue
            entry = read(p / "registro.json")
            app = p / APP
            if entry["estado"] != "quarentena" or protected(entry, stable_v, keep):
                continue
            if now - date(entry["quarentena_em"]) < timedelta(days=DAYS):
                continue
            expected = entry["arvore_sha256"]
            if not b.HEX64.fullmatch(expected) or tree(app) != expected:
                raise ValueError("quarentena alterada")
            archive = root / "backups" / ("backup-motor-retencao-" + expected + ".zip")
            if archive.name != entry["arquivo"]:
                raise ValueError("registro divergente")
            verify_zip(archive, expected, work)
            verify(archive, entry["zip_sha256"])
            # Apenas esta app, sob quarentena; nunca a pasta do registro,
            # ZIP histórico, configuração, ferramentas instaladas ou acervo.
            journal(p, "registro.json", {**entry, "estado": "intencao_remocao"})
            shutil.rmtree(app)
            journal(p, "registro.json", {**entry, "estado": "recuperavel",
                                        "removido_em": now.isoformat()})
            results.append({"recuperavel": str(p), "arquivo": archive.name})
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            results.append({"preservado": str(p), "motivo": str(exc)})
    return results


def run(root=b.ROOT, apps=None, support=SUPPORT, dropbox=b.DROPBOX,
        kingston=b.KINGSTON, volume=b.KINGSTON_VOLUME, *, force=False, audit=False, now=None):
    apps = apps or Path.home() / "Applications"
    now = now or datetime.now().astimezone()
    backups = root / "backups"
    work = backups / "retencao"
    work.mkdir(mode=0o700, exist_ok=True)
    safe_dir(work)
    q = work / "quarentena"
    q.mkdir(mode=0o700, exist_ok=True)
    safe_dir(q)
    with (work / "execucao.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"estado": "outra auditoria em andamento"}
        last = work / "ultimo.json"
        if not force and last.exists():
            try:
                if now - date(read(last)["executado_em"]) < INTERVAL:
                    return {"estado": "aguardando auditoria semanal"}
            except (ValueError, KeyError, OSError):
                pass
        report = {"executado_em": now.isoformat(), "estado": "somente_inventario",
                  "itens": [], "acoes": []}
        try:
            verifier = b.carregar_verificador(root)
            rows = inventory(root, apps, verifier)
            report["itens"] = rows
            if audit:
                return report
            if any("erro" in r for r in rows):
                raise ValueError("inventário incompleto; preservar tudo")
            stable_v = stable(root, rows, support, verifier, now)
            # Inclui versões já em quarentena no cálculo dos dois rollbacks.
            versions = {version(r["versao"]) for r in rows}
            for p in q.glob("*/registro.json"):
                entry = read(p)
                if entry["estado"] != "recuperavel":
                    versions.add(version(entry["versao"]))
            keep = set(sorted((v for v in versions if v < stable_v), reverse=True)[:2])
            report["versoes_rollback"] = [".".join(map(str, v)) for v in sorted(keep)]
            if not volume.is_dir() or not os.path.ismount(volume):
                raise ValueError("Kingston desconectado")
            check = subprocess.run(["/usr/bin/pgrep", "-x", "BiblioPreparador"], capture_output=True)
            if check.returncode != 1:
                raise ValueError("aplicativo ativo ou processo incerto; preservar")
            process_lock = support / "livros/_controle/processamento.lock"
            if process_lock.is_symlink() or not process_lock.is_file():
                raise ValueError("trava operacional ausente")
            with process_lock.open("rb") as busy:
                fcntl.flock(busy, fcntl.LOCK_EX | fcntl.LOCK_NB)
                verify = lambda archive, sha: confirm_copies(root, archive, sha, dropbox, kingston, volume)
                report["acoes"].extend(purge(root, work, stable_v, keep, verify, now))
                for row in rows:
                    if protected(row, stable_v, keep):
                        continue
                    p = Path(row["caminho"])
                    if now.timestamp() - p.stat().st_mtime < DAYS * 86400:
                        continue
                    try:
                        archive, sha = archive_for(p, row["arvore_sha256"], backups, work)
                        # Reutiliza rotina aprovada: nunca sobrescreve destino.
                        for dest, vol in ((dropbox, None), (kingston, volume)):
                            if b.sincronizar_arquivo(archive, dest, vol, privado=True)["estado"] != "verificado":
                                raise ValueError("cópia do ZIP pendente")
                        verify(archive, sha)
                        if stable(root, inventory(root, apps, verifier), support, verifier, now) != stable_v:
                            raise ValueError("versão estável mudou")
                        report["acoes"].append({"quarentena": quarantine(p, row, archive, sha, work, now)})
                    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
                        report["acoes"].append({"preservado": str(p), "motivo": str(exc)})
            report["estado"] = "auditoria_concluida"
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            report["motivo"] = str(exc)
        finally:
            if not audit:
                journal(work, "ultimo.json", report)
                journal(work, now.strftime("auditoria-%Y%m%d-%H%M%S-%f.json"), report)
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--auditoria", action="store_true", help="somente leitura dos bundles")
    args = parser.parse_args()
    print(json.dumps(run(force=True, audit=args.auditoria), ensure_ascii=False, indent=2))
