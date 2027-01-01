#!/usr/bin/env python3
"""Prepara release operacional Mac em diretório NOVO; assinatura externa.
Executar somente pelo responsável após homologação documentada.
A chave privada jamais deve estar no projeto ou na pasta sincronizada.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import atualizador_universal as u
import runtime_gerenciado as runtime


def publicar(app, destino, chave, origens, arquiteturas, comprovante, primeira=False,
             *, runtime_indice, camadas):
    if destino.exists() or destino.is_symlink():
        raise ValueError("Destino já existe; não sobrescrever publicação")
    u.secure_file(chave)
    u.secure_file(comprovante)
    # Comprovante técnico de homologação do release; aprovação humana
    # necessária, não inferida da mera existência de testes.
    proof=json.loads(comprovante.read_bytes())
    u.secure_file(runtime_indice)
    spec=json.loads(runtime_indice.read_bytes())
    rid=runtime.validar(spec, alvo={"sistema":"Darwin","arquitetura":"arm64"})
    if arquiteturas != ["arm64"] or u.runtime_declarado(app)!=rid:
        raise ValueError("Launcher, plataforma ou arquitetura não correspondem ao runtime")
    u.verificar_auxiliares(app, app/u.PACKAGE)
    for info in spec["camadas"].values():
        source=camadas/info["arquivo"]
        u.secure_file(source)
        if source.stat().st_size!=info["bytes"] or u.sha(source)!=info["sha256"]:
            raise ValueError("Camada do runtime indisponível ou divergente")
    v=u.app_version(app)
    if not u.guarded(app):
        raise ValueError("Bundle sem trava de abertura compartilhada; não publicar")
    motor=json.loads((app/u.PACKAGE/"versao-motor.json").read_bytes())["versao"]
    u.verify_motor(app/u.PACKAGE,motor)
    if (proof.get("estado")!="homologacao_operacional_aprovada" or
            proof.get("versao")!=v or proof.get("motor_sha256")!=motor or
            proof.get("runtime_gerenciado")!=rid or
            proof.get("via_expressa_runtime_verificada") is not True or
            proof.get("vision_interface_verificado") is not True or
            proof.get("executavel_sha256")!=u.sha(app/"Contents/MacOS/BiblioPreparador") or
            sorted(proof.get("origens_testadas",[]))!=sorted(origens) or
            sorted(proof.get("arquiteturas_testadas",[]))!=sorted(arquiteturas) or
            proof.get("primeira_instalacao_testada") is not primeira):
        raise ValueError("Comprovante de homologação incompatível")
    if any(u.version(s)>=u.version(v) for s in origens) or not arquiteturas or any(a not in ("arm64","x86_64") for a in arquiteturas):
        raise ValueError("Versões/arquiteturas incompatíveis")
    # Não permitir chave privada em projeto, canal ou bundle.
    project=Path(__file__).resolve().parent.parent
    if any(k==chave.resolve() or k in chave.resolve().parents
           for k in (project,destino.resolve(),app.resolve())):
        raise ValueError("Chave privada precisa ficar fora da distribuição e projeto")
    destino.mkdir(mode=0o700,parents=True)
    for info in spec["camadas"].values():
        source=camadas/info["arquivo"]
        target=destino/source.name
        with source.open("rb") as inp, target.open("xb") as out:
            shutil.copyfileobj(inp,out)
        if target.stat().st_size!=info["bytes"] or u.sha(target)!=info["sha256"]:
            raise ValueError("Camada mudou durante preparação do canal")
    pack=destino/("biblio-macos-"+v+".zip")
    with zipfile.ZipFile(pack,"x",compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(app.rglob("*")):
            if p.is_symlink():
                raise ValueError("Link no bundle; empacotamento não autorizado")
            if p.is_file():
                z.write(p,Path(u.APP)/p.relative_to(app))
    m={"formato":1,"canal":"operacional","homologado":True,"plataforma":"macos",
       "arquiteturas":arquiteturas,"min_atualizador":2,"estrategia_dados":"preservar_sem_migracao",
       "versao":v,"origens":origens,"primeira_instalacao":primeira,
       "arquivo":pack.name,"bytes":pack.stat().st_size,"sha256":u.sha(pack),
       "motor_sha256":motor,"prova_homologacao_sha256":u.sha(comprovante),"runtime":spec}
    if m["bytes"]>u.MAX_BYTES:
        raise ValueError("Pacote excede limite aceito")
    manifest=destino/"release.json"
    manifest.write_text(json.dumps(m,ensure_ascii=False,indent=2)+"\n")
    subprocess.run(["/usr/bin/openssl","dgst","-sha256","-sign",str(chave),
                    "-out",str(destino/"release.sig"),str(manifest)],check=True)
    print(json.dumps(m,ensure_ascii=False))


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--app",type=Path,required=True)
    a.add_argument("--destino",type=Path,required=True)
    a.add_argument("--chave-privada",type=Path,required=True)
    a.add_argument("--comprovante",type=Path,required=True)
    a.add_argument("--runtime",type=Path,required=True)
    a.add_argument("--camadas",type=Path,required=True)
    a.add_argument("--origem",action="append",default=[])
    a.add_argument("--arquitetura",action="append",required=True)
    a.add_argument("--primeira-instalação",action="store_true",dest="primeira")
    args=a.parse_args()
    try:
        publicar(args.app,args.destino,args.chave_privada,args.origem,args.arquitetura,
                 args.comprovante,args.primeira,runtime_indice=args.runtime,camadas=args.camadas)
    except Exception as e:
        print("ATENÇÃO:",e,file=sys.stderr); sys.exit(2)
