"""Atualização local única, executada pelo responsável, após o lote 04.
Não usa força, não altera chave/ambiente, nunca repete cadastro de confirmação
incerta. O teste real opcional usa exclusivamente documentos do lote 04.
"""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
import plistlib
import socket
import subprocess
import tempfile
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

OLD = "6d71f14a5f4ff86d446d8cbbd6d92c0c9da350065be315719524c27397fd558a"
NEW = "99b2be169b28f4a1c3a9e3caa9fc8a5c823c0ce5f40755d20c6b85c94d948386"
OLD_RUNTIME, NEW_RUNTIME = "119094cb047206d7", "cbc6b440dd843d8b"
PACKAGE = Path("Contents/Resources/pacote-base/99-FERRAMENTAS")
ORIGEM = "gdrive_pessoal_backup:03_LIVROS_NOVOS_PARA_BIBLIOTECA/04_PRONTOS_VIA_EXPRESSA/Lote_04"
REVISAO = "40537eabff799f3adb75c5257abe0553492a883bdcb240076c2a46975d19bb9d"
BASE = "http://127.0.0.1:65087"


def data():
    return datetime.now().astimezone().isoformat()


def api(path, payload=None):
    args = {}
    if payload is not None:
        args = {"data": json.dumps(payload).encode(), "method": "POST",
                "headers": {"Content-Type": "application/json", "Origin": BASE}}
    request = urllib.request.Request(BASE + path, **args)
    with urllib.request.urlopen(request, timeout=15) as r:
        return json.load(r)


def health():
    try:
        return api("/api/health")
    except (OSError, ValueError):
        return {}


def estado_lote():
    return api("/api/via-expressa?origem=" + urllib.parse.quote(ORIGEM, safe=""))


def conferir_versao(h, versao, runtime):
    if h.get("versao_app") != versao or h.get("versao_motor") != runtime:
        raise RuntimeError("Motor/servidor inesperado; nada será instalado nem enviado.")


def aguardar_lote(intervalo=10, limite=7200):
    """Reconhece a tarefa real; não confunde ausência de conectividade com conclusão."""
    inicio = time.monotonic()
    job_id = None
    anterior = None
    while time.monotonic() - inicio < limite:
        h = health()
        conferir_versao(h, "0.2.4", OLD_RUNTIME)
        d = estado_lote()
        e = d.get("estado", {})
        if e.get("sha") != REVISAO:
            raise RuntimeError("Revisão do lote mudou; conferir antes de prosseguir.")
        elegiveis = [p for p in e.get("pendencias", []) if p.get("ia_elegivel")]
        feitos = sum(bool(p.get("ia")) for p in elegiveis) + e.get("aprovados_ia", 0)
        status = (feitos, len(elegiveis), bool(h.get("ocupado")))
        if status != anterior:
            print(f"Lote 04: {feitos} resultados IA; {len(elegiveis)} pendências elegíveis atuais; ocupado={status[2]}", flush=True)
            anterior = status
        if job_id is None and d.get("job_id"):
            j = api("/api/job?id=" + urllib.parse.quote(d["job_id"]))
            linhas = "\n".join(j.get("linhas", []))
            if "Análise do lote com IA" in j.get("nome", "") and ORIGEM in linhas and REVISAO in linhas:
                job_id = d["job_id"]
        if job_id:
            j = api("/api/job?id=" + urllib.parse.quote(job_id))
            if j.get("estado") == "erro":
                raise RuntimeError("Análise de lote interrompida; preservar o motor e conferir o console.")
            if j.get("estado") == "concluido" and not h.get("ocupado"):
                print("Conclusão da tarefa original confirmada.", flush=True)
                return
        elif not h.get("ocupado"):
            if elegiveis and any(not p.get("ia") for p in elegiveis):
                raise RuntimeError("Lote inativo, mas conclusão não comprovada; conferir console. Não instalar automaticamente.")
            print("Todas as pendências elegíveis têm análise registrada; servidor inativo.", flush=True)
            return
        time.sleep(intervalo)
    raise RuntimeError("Tempo máximo de espera atingido; nada foi fechado.")


def verificador(root):
    spec = importlib.util.spec_from_file_location("verificador025", root / "packaging/macos/verificar_motor.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def manifesto(p):
    return json.loads((p / "versao-motor.json").read_bytes())["versao"]


def confirmar_integridade(v, origem, destino, sha):
    if (manifesto(destino) != sha or not v.manifesto_valido(destino)
            or v.inventario(origem) != v.inventario(destino)):
        raise RuntimeError("Manifesto/cópia divergente; abortado sem sobrescrever.")


def preflight(root, candidate, app, active):
    v = verificador(root)
    new = candidate / "dist/Biblio Preparador.app"
    old = root / "backups/rascunhos-desenvolvimento/v024-multitipos/99-FERRAMENTAS"
    confirmar_integridade(v, candidate / "99-FERRAMENTAS", new / PACKAGE, NEW)
    if plistlib.loads((new / "Contents/Info.plist").read_bytes())["CFBundleShortVersionString"] != "0.2.5":
        raise RuntimeError("Versão candidata incorreta.")
    if not app.is_dir() or app.is_symlink() or not active.is_dir():
        raise RuntimeError("Instalação padrão não localizada.")
    confirmar_integridade(v, old, app / PACKAGE, OLD)
    confirmar_integridade(v, old, active, OLD)
    return v, new


def porta_sem_servidor():
    """Exige recusa TCP; timeout/erro de permissão NÃO significa porta livre."""
    try:
        with socket.create_connection(("127.0.0.1", 65087), timeout=2):
            return False
    except ConnectionRefusedError:
        return True
    except OSError as exc:
        raise RuntimeError("Não foi possível conferir a porta local: " + str(exc)) from exc


def process_closed():
    p = subprocess.run(["/usr/bin/pgrep", "-x", "BiblioPreparador"], capture_output=True)
    if p.returncode not in (0, 1):
        raise RuntimeError("Não foi possível confirmar o processo macOS.")
    return p.returncode == 1 and porta_sem_servidor()


def estado_persistido(root, support):
    """Reusa exatamente o leitor do motor 0.2.4 conferido no preflight."""
    ferramentas = root / "backups/rascunhos-desenvolvimento/v024-multitipos/99-FERRAMENTAS"
    # Leitura de relatórios existentes, sem servidor, IA, rede ou envio.
    code = ("import json,sys; from pathlib import Path; import via_expressa_envio as e; "
            "print(json.dumps(e.estado(Path(sys.argv[1]),sys.argv[2]),ensure_ascii=False))")
    p = subprocess.run([sys.executable, "-B", "-c", code, str(support / "livros"), ORIGEM],
                       cwd=ferramentas, capture_output=True, text=True, check=True, timeout=30)
    return json.loads(p.stdout)


def provar_lote_persistido(root, support):
    e = estado_persistido(root, support)
    elegiveis = [p for p in e.get("pendencias", []) if p.get("ia_elegivel")]
    promovidos = e.get("aprovados_ia", 0)
    if (e.get("sha") != REVISAO or e.get("motivo_bloqueio")
            or len(elegiveis) + promovidos != 19
            or any(not isinstance(p.get("ia"), dict) or not p["ia"] for p in elegiveis)):
        raise RuntimeError("Não foi possível comprovar os 19 resultados persistidos do Lote 04; nada instalado.")
    print("Lote 04: 19 resultados persistidos conferidos; revisão preservada.", flush=True)


QUIT_SWIFT = r'''import AppKit
import Foundation
guard CommandLine.arguments.count == 3 else {
    fputs("Argumentos inválidos.\n", stderr); exit(2)
}
let mode = CommandLine.arguments[1]
let expected = URL(fileURLWithPath: CommandLine.arguments[2]).standardizedFileURL.path
if mode == "--verificar-argumento" {
    print(expected)
    exit(0)
}
guard mode == "--encerrar" else { exit(2) }
let apps = NSRunningApplication.runningApplications(withBundleIdentifier: "br.org.pibcuritiba.biblio-preparador")
guard apps.count == 1, let target = apps.first,
      target.bundleURL?.standardizedFileURL.path == expected else {
    fputs("Instância do app não identificada univocamente.\n", stderr); exit(2)
}
guard target.terminate() else { fputs("Encerramento normal recusado.\n", stderr); exit(2) }
'''


def helper_normal(app, *, verificar=False):
    # Compilar primeiro; o caminho .app é argumento do executável resultante,
    # nunca do compilador Swift (o interpretador -e confundia-o com fonte).
    with tempfile.TemporaryDirectory(prefix="biblio-encerramento-") as td:
        source = Path(td) / "encerrar.swift"
        binary = Path(td) / "encerrar"
        source.write_text(QUIT_SWIFT, encoding="utf-8")
        cache = Path(td) / "module-cache"
        cache.mkdir()
        env = dict(os.environ, CLANG_MODULE_CACHE_PATH=str(cache), MODULE_CACHE_DIR=str(cache))
        subprocess.run(["/usr/bin/swiftc", "-module-cache-path", str(cache),
                        "-Xcc", "-fmodules-cache-path=" + str(cache),
                        str(source), "-o", str(binary)], check=True, timeout=90, env=env)
        modo = "--verificar-argumento" if verificar else "--encerrar"
        return subprocess.run([str(binary), modo, str(app)], check=True, timeout=45,
                              capture_output=verificar, text=verificar)


def quit_normal(app):
    helper_normal(app)


def salvar(path, obj, novo=False):
    if novo:
        with path.open("x", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        return
    tmp = path.with_name("." + path.name + ".tmp")
    with tmp.open("x", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def instalar(root, candidate, conferir=False):
    app = Path.home() / "Applications/Biblio Preparador.app"
    support = Path.home() / "Library/Application Support/Biblio Preparador/revista"
    active = support / "99-FERRAMENTAS"
    v, new = preflight(root, candidate, app, active)
    print("0.2.4 atual e candidato 0.2.5 íntegros, sem divergências.", flush=True)
    if conferir:
        return
    receipt = root / "backups/recibos/instalacao-local-v025.json"
    if receipt.exists():
        raise RuntimeError("Já existe recibo de instalação 0.2.5; conferir antes de repetir.")
    h = health()
    if h:
        conferir_versao(h, "0.2.4", OLD_RUNTIME)
        aguardar_lote()
    elif not process_closed():
        raise RuntimeError("Aplicativo/servidor ainda ativo mas sem saúde confirmada; não encerrar nem instalar.")
    else:
        print("Aplicativo já encerrado; verificando resultados persistidos.", flush=True)
    lock = support / "livros/_controle/processamento.lock"
    if not lock.is_file() or lock.is_symlink():
        raise RuntimeError("Trava de processamento não encontrada.")
    with lock.open("rb") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Revalidar após adquirir a trava: outra instalação ou tarefa pode
        # ter começado durante a espera. Não sobrescrever divergências.
        preflight(root, candidate, app, active)
        provar_lote_persistido(root, support)
        h = health()
        if h:
            conferir_versao(h, "0.2.4", OLD_RUNTIME)
            if h.get("ocupado"):
                raise RuntimeError("Outra tarefa iniciou; nada foi fechado.")
            quit_normal(app)
            for _ in range(45):
                if process_closed():
                    break
                time.sleep(1)
            else:
                raise RuntimeError("Não foi possível encerrar normalmente; nenhuma instalação.")
        elif not process_closed():
            raise RuntimeError("Estado do aplicativo/porta inconclusivo; nenhuma instalação.")
        else:
            print("App e porta confirmados inativos; não é preciso encerrar novamente.", flush=True)
        backup = root / "backups/versoes-preservadas" / datetime.now().strftime("v024-antes-de-v025-%Y%m%d-%H%M%S")
        backup.mkdir(mode=0o700, parents=True)
        subprocess.run(["/usr/bin/ditto", str(app), str(backup / app.name)], check=True)
        confirmar_integridade(v, app / PACKAGE, backup / app.name / PACKAGE, OLD)
        subprocess.run(["/usr/bin/ditto", str(active), str(backup / "99-FERRAMENTAS-ativos")], check=True)
        confirmar_integridade(v, active, backup / "99-FERRAMENTAS-ativos", OLD)
        temp = app.with_name(".Biblio Preparador.candidato-v025.app")
        previous = app.with_name(".Biblio Preparador.v024-preservado-" + backup.name + ".app")
        if temp.exists() or previous.exists():
            raise RuntimeError("Instalação pendente anterior; nada sobrescrito.")
        subprocess.run(["/usr/bin/ditto", str(new), str(temp)], check=True)
        confirmar_integridade(v, candidate / "99-FERRAMENTAS", temp / PACKAGE, NEW)
        app.rename(previous)
        try:
            temp.rename(app)
        except BaseException:
            previous.rename(app)
            raise
        print("0.2.5 copiada; 0.2.4 preservada em", backup, flush=True)
    log = backup / "abertura-v025.log"
    with log.open("xb") as out:
        subprocess.Popen([str(root / "scripts/ABRIR_BIBLIO_COM_AMBIENTE.command")],
                         stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    for _ in range(60):
        h = health()
        if h.get("versao_app") == "0.2.5" and h.get("versao_motor") == NEW_RUNTIME:
            confirmar_integridade(v, candidate / "99-FERRAMENTAS", app / PACKAGE, NEW)
            confirmar_integridade(v, candidate / "99-FERRAMENTAS", active, NEW)
            salvar(receipt, {"estado": "instalacao_local_confirmada", "versao_app": "0.2.5",
                  "versao_motor": NEW_RUNTIME, "motor_sha256": NEW, "backup_anterior": str(backup),
                  "registrado_em": data(), "publicado": False, "homologacao_catalogo_real": False}, novo=True)
            print("0.2.5 instalada, servidor e motor ativo conferidos.", flush=True)
            return
        time.sleep(1)
    raise RuntimeError("App copiado mas saúde não confirmada. Não enviar. Preservado em " + str(backup))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--conferir", action="store_true")
    args = parser.parse_args()
    try:
        instalar(args.root, args.candidate, args.conferir)
    except Exception as e:
        print("ATENÇÃO:", e, file=sys.stderr, flush=True)
        sys.exit(2)


if __name__ == "__main__":
    main()
