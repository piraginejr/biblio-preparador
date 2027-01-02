import fcntl
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import urllib.error
import atualizar_simulacao as u

d = Path(__file__).parent
origem, zip_path = map(Path, sys.argv[1:])
launcher = "Biblio Preparo e Simulação.command"
u.verificar_motor(origem / "motor/99-FERRAMENTAS", "0.2.6")
before = u.tree(origem / "livros")
entrega = d / "instalar"
entrega.mkdir()
for name in ("abrir.py", "atualizar_simulacao.py", "preservar_memorias_biblio.py"):
    shutil.copy2(d / name, entrega)
state = entrega / "atualizacao-piloto"
canal = state / "canal"
canal.mkdir(parents=True, mode=0o700)
shutil.copy2(zip_path, canal / "piloto.zip")
with tempfile.TemporaryDirectory(dir=d) as temp:
    private = Path(temp) / "privada.pem"
    def openssl(*args):
        subprocess.run(["/usr/bin/openssl", *map(str, args)], check=True, capture_output=True)
    openssl("genrsa", "-out", private, "2048")
    openssl("rsa", "-in", private, "-pubout", "-out", canal / "publica.pem")
    u.json_atomico(canal / "release.json", u.BASE_RELEASE)
    openssl("dgst", "-sha256", "-sign", private, "-out", canal / "release.sig", canal / "release.json")
    u.json_atomico(state / "pin.json", {"launcher_sha256": u.sha(d / "abrir.py"),
                                      "fingerprint": u.sha(canal / "publica.pem")})
    lab = Path(temp) / "simulacao-026"
    shutil.copytree(entrega, lab)
    for name in ("motor", "livros", "guardas"):
        shutil.copytree(origem / name, lab / name)
    shutil.copy2(origem / launcher, lab)
    (lab / "ambiente").symlink_to(origem / "ambiente")
    for rel in ("_controle/revisoes-manuais.json", "_controle/via-expressa/diario.json", "_metadados/ficha.json"):
        p = lab / "livros" / rel
        if not p.exists():
            p.parent.mkdir(exist_ok=True)
            p.write_text('{"teste":true}')
    staged_before = u.tree(lab / "livros")
    command = [str(lab / launcher), "--sem-abrir"]
    def stop(proc):
        proc.terminate()
        proc.wait(timeout=10)
    def start(version):
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
        try:
            for _ in range(12):
                line = proc.stdout.readline().strip()
                if not line:
                    raise RuntimeError("Launcher não iniciou")
                if line.startswith("http://127.0.0.1:"):
                    with urllib.request.urlopen(line + "api/health", timeout=10) as response:
                        health = json.load(response)
                    assert health["versao_app"] == version and health["raiz"] == str(lab / "livros")
                    return proc, line, health
            raise RuntimeError("Sem URL de teste")
        except BaseException:
            stop(proc)
            raise
    old, _, _ = start("0.2.6")
    try:
        assert u.atualizar(lab)["estado"] == "aguardando_fechamento"
    finally:
        stop(old)
    with (lab / "atualizacao.lock").open("rb") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        race = subprocess.run(command, capture_output=True, timeout=10)
        assert race.returncode == 2 and b"andamento" in race.stderr
    with (lab / "livros/_controle/processamento.lock").open("rb") as task:
        fcntl.flock(task, fcntl.LOCK_EX)
        assert u.atualizar(lab)["estado"] == "aguardando_processamento"
    sig = lab / "atualizacao-piloto/canal/release.sig"
    signed = sig.read_bytes()
    sig.write_bytes(bytes([signed[0] ^ 1]) + signed[1:])
    try:
        u.atualizar(lab)
    except subprocess.CalledProcessError:
        assert not (lab / "motor-ativo.json").exists()
    else:
        raise AssertionError("Aceitou assinatura alterada")
    sig.write_bytes(signed)
    release = sig.with_name("release.json")
    u.json_atomico(release, dict(u.BASE_RELEASE, origem="0.2.0"))
    openssl("dgst", "-sha256", "-sign", private, "-out", sig, release)
    try:
        u.atualizar(lab)
    except ValueError as error:
        assert "não admite" in str(error)
    else:
        raise AssertionError("Aceitou versão incorreta")
    u.json_atomico(release, u.BASE_RELEASE)
    sig.write_bytes(signed)
    def fail():
        raise RuntimeError("falha_induzida")
    try:
        u.atualizar(lab, depois_da_troca=fail)
    except RuntimeError as error:
        assert str(error) == "falha_induzida"
    else:
        raise AssertionError("Falha induzida não ocorreu")
    assert u.selecionado(lab)[1] == "0.2.6" and u.tree(lab / "livros") == staged_before
    report = u.atualizar(lab)
    assert u.atualizar(lab)["estado"] == "ja_atualizado"
    assert u.tree(lab / "livros") == staged_before
    new, url, health = start("0.2.7")
    try:
        for action in ("enviar_tudo", "executar_limpeza"):
            req = urllib.request.Request(url + "api/action",
                data=json.dumps({"action": action}).encode(),
                headers={"X-Biblio-Motor": health["versao_motor"], "Content-Type": "application/json"})
            try:
                urllib.request.urlopen(req, timeout=5)
            except urllib.error.HTTPError as error:
                assert error.code == 403
            else:
                raise AssertionError("Operação real não foi bloqueada")
    finally:
        stop(new)
    assert u.tree(lab / "livros") == staged_before and u.tree(origem / "livros") == before
    u.json_atomico(d / "recibo-ensaio.json", {
        "origem_real": "0.2.6", "destino": "0.2.7", "estado": "ensaio_aprovado",
        "trava_servidor": True, "corrida_abertura": True, "trava_processamento": True,
        "assinatura_adulterada_recusada": True, "origem_incorreta_recusada": True,
        "reversao": True, "idempotente": True, "saude": health["versao_motor"],
        "estado_preservado": report["arquivos_estado"], "originais_intactos": True})
