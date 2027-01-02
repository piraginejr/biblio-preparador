"""Atualizador do piloto local 0.2.6 → 0.2.7, nunca do canal operacional."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import zipfile

from preservar_memorias_biblio import MEMORIAS, preservar_memorias

ORIGEM = "41ec3cc84318951b47a7e95d379375ae0150c40876c2af9afd455741d1bcb24e"
DESTINO = "5cc0709b4d099039e16e97e0e9dc4685d63765acfa43e4fdd22dc38653820753"
ZIP = "d73c6effbc14ea222a7170dbaec86abe2fa9118d3fdb93d5eedebb43c3f52125"
POINTER = {"versao": "0.2.7", "motor_sha256": DESTINO}
BASE_RELEASE = {"canal": "piloto-local-simulacao", "origem": "0.2.6",
                "destino": "0.2.7", "origem_sha256": ORIGEM,
                "destino_sha256": DESTINO, "zip_sha256": ZIP}


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def tree(path):
    result = {}
    for p in sorted(path.rglob("*")):
        if p.is_symlink() or not (p.is_dir() or p.is_file()):
            raise ValueError("Objeto não permitido na árvore de simulação")
        result[str(p.relative_to(path))] = None if p.is_dir() else sha(p)
    return result


def json_atomico(path, value):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".json-")
    with os.fdopen(fd, "w") as f:
        json.dump(value, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(name, path)
    sync_dir(path.parent)


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def verificar_motor(tools, versao):
    if tools.is_symlink():
        raise ValueError("Pasta do motor é link")
    if json.loads((tools / "app-versao.json").read_bytes())["versao_app"] != versao:
        raise ValueError("Versão dos arquivos divergente")
    if versao == "0.2.6":
        m = json.loads((tools.parent / "docs/MOTOR_HOMOLOGADO.json").read_bytes())
        entries = m["arquivos_sha256"]
        if m["motor_sha256"] != ORIGEM or len(entries) != 94:
            raise ValueError("Manifesto de origem divergente")
    else:
        m = json.loads((tools / "versao-motor.json").read_bytes())
        entries = m["arquivos"]
        digest = hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()
        if digest != DESTINO or m["versao"] != DESTINO or len(entries) != 95:
            raise ValueError("Manifesto de destino divergente")
    for name, expected in entries.items():
        path = tools / name
        if path.is_symlink() or not path.resolve().is_relative_to(tools.resolve()) or sha(path) != expected:
            raise ValueError("Hash divergente: " + name)
    actual = {str(f.relative_to(tools)) for f in tools.rglob("*") if f.is_file()
              and f.name not in MEMORIAS and f.name != "versao-motor.json"
              and "__pycache__" not in f.parts
              and (f.suffix in {".py", ".json", ".swift", ".sh", ".command"} or f.suffix == ".pem")}
    if actual != set(entries):
        raise ValueError("Arquivos executáveis fora do inventário")


def selecionado(base):
    pointer = base / "motor-ativo.json"
    if pointer.is_symlink():
        raise ValueError("Seletor é link")
    if pointer.exists():
        if json.loads(pointer.read_bytes()) != POINTER:
            raise ValueError("Seletor de versão inválido")
        return base / "motor-027/99-FERRAMENTAS", "0.2.7"
    return base / "motor/99-FERRAMENTAS", "0.2.6"


def extrair(canal, fp, stage):
    for name, size in (("publica.pem", 16384), ("release.json", 16384), ("release.sig", 16384), ("piloto.zip", 3_000_000)):
        p = canal / name
        if not p.is_file() or p.is_symlink() or not 0 < p.stat().st_size <= size:
            raise ValueError("Componente de canal de teste inválido: " + name)
        with p.open("rb") as src, (stage / name).open("xb") as dst:
            data = src.read(size + 1)
            if len(data) > size:
                raise ValueError("Canal mudou durante cópia")
            dst.write(data)
    if sha(stage / "publica.pem") != fp:
        raise ValueError("Chave do piloto não corresponde à fixada")
    subprocess.run(["/usr/bin/openssl", "dgst", "-sha256", "-verify", str(stage / "publica.pem"),
                    "-signature", str(stage / "release.sig"), str(stage / "release.json")],
                   check=True, capture_output=True, timeout=10)
    if json.loads((stage / "release.json").read_bytes()) != BASE_RELEASE:
        raise ValueError("Manifesto não admite esta migração de simulação")
    if sha(stage / "piloto.zip") != ZIP:
        raise ValueError("ZIP não corresponde ao pacote autorizado")
    target = stage / "motor-027"
    target.mkdir()
    with zipfile.ZipFile(stage / "piloto.zip") as z:
        entries = z.infolist()
        names = {i.filename for i in entries}
        report = json.loads(z.read("manifesto-piloto-simulacao.json"))
        if (len(names) != len(entries) or len(names) > 200 or sum(i.file_size for i in entries) > 12_000_000
                or names != set(report["arquivos"]) | {"manifesto-piloto-simulacao.json"}
                or report["motor_destino_sha256"] != DESTINO or report["motor_origem_sha256"] != ORIGEM):
            raise ValueError("Inventário do ZIP divergente")
        for i in entries:
            p = Path(i.filename)
            if p.is_absolute() or ".." in p.parts or stat.S_IFMT(i.external_attr >> 16) not in {0, stat.S_IFREG}:
                raise ValueError("Entrada insegura no pacote")
            data = z.read(i)
            if i.filename in report["arquivos"] and hashlib.sha256(data).hexdigest() != report["arquivos"][i.filename]:
                raise ValueError("Entrada com hash divergente")
            if p.parts[0] == "99-FERRAMENTAS":
                out = target / p
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)
                out.chmod(0o700 if i.external_attr >> 16 & 0o111 else 0o600)
    verificar_motor(target / "99-FERRAMENTAS", "0.2.7")
    return target


def atualizar(base, *, depois_da_troca=lambda: None):
    if base.is_symlink() or base.name != "simulacao-026":
        raise ValueError("O atualizador só atende a estação independente")
    for path in ("atualizacao.lock", "simulacao.lock", "livros/_controle/processamento.lock"):
        if (base / path).is_symlink():
            raise ValueError("Trava não pode ser link")
    lockdir = base / "atualizacao-piloto"
    pin = json.loads((lockdir / "pin.json").read_bytes())
    if sha(base / "abrir.py") != pin["launcher_sha256"]:
        raise ValueError("Launcher protegido não corresponde ao homologado no ensaio")
    with (base / "atualizacao.lock").open("a+b") as gate, (base / "simulacao.lock").open("a+b") as session:
        try:
            fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(session, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"estado": "aguardando_fechamento"}
        books = base / "livros"
        task = books / "_controle/processamento.lock"
        if not task.is_file() or books.is_symlink():
            raise ValueError("Biblioteca ou trava fora do padrão da estação")
        with task.open("rb") as work:
            try:
                fcntl.flock(work, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return {"estado": "aguardando_processamento"}
            old, version = selecionado(base)
            verificar_motor(old, version)
            if version == "0.2.7":
                return {"estado": "ja_atualizado", "versao": version}
            with tempfile.TemporaryDirectory(dir=lockdir, prefix=".preparo-") as td:
                staged = extrair(lockdir / "canal", pin["fingerprint"], Path(td))
                new = staged / "99-FERRAMENTAS"
                for name in ("vision-ocr", "vision-barcode"):
                    if not os.access(old / name, os.X_OK) or sha(old / (name + ".swift")) != sha(new / (name + ".swift")):
                        raise ValueError("Auxiliar Vision não pode ser reutilizado: " + name)
                    shutil.copy2(old / name, new / name)
                staged_meta = preservar_memorias(old, new)
                snapshot = Path(tempfile.mkdtemp(dir=lockdir, prefix="backup-026-"))
                before = tree(books)
                shutil.copytree(books, snapshot / "livros")
                shutil.copytree(old.parent, snapshot / "motor")
                shutil.copy2(base / "abrir.py", snapshot / "abrir.py")
                shutil.copy2(base / "Biblio Preparo e Simulação.command", snapshot)
                if tree(snapshot / "livros") != before or tree(snapshot / "motor") != tree(old.parent):
                    raise RuntimeError("Backup de simulação divergente")
                dest = base / "motor-027"
                if dest.exists() or dest.is_symlink():
                    raise ValueError("Destino do piloto já existe; preserve e confira")
                pointer = base / "motor-ativo.json"
                staged.rename(dest)
                try:
                    json_atomico(pointer, POINTER)
                    depois_da_troca()
                    if tree(books) != before:
                        raise RuntimeError("Estado da simulação mudou na janela de troca")
                    result = {"estado": "atualizado_primeira_abertura_pendente", "versao": "0.2.7",
                              "backup": snapshot.name, "arquivos_estado": sum(x is not None for x in before.values()),
                              "memorias": staged_meta}
                    json_atomico(lockdir / "recibo.json", result)
                except BaseException:
                    pointer.unlink(missing_ok=True)
                    dest.rename(staged)
                    sync_dir(base)
                    raise
                return result


if __name__ == "__main__":
    print(json.dumps(atualizar(Path(__file__).resolve().parent), ensure_ascii=False))
