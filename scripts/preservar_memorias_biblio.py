"""Mescla memórias mutáveis sem transportar código antigo à instalação nova."""
import json
import os
import tempfile

MEMORIAS = {
    "titulos-ruidosos-conhecidos.json": "itens",
    "autores-ruidosos-conhecidos.json": "itens",
    "editoras-cidades.json": "editoras",
    "periodicos-conhecidos.json": "periodicos",
    "autores-conhecidos.json": "autores",
}


def preservar_memorias(anterior, destino):
    resultado = {}
    for nome, campo in MEMORIAS.items():
        a, b = anterior / nome, destino / nome
        if not a.exists() and not a.is_symlink():
            continue
        if a.is_symlink() or b.is_symlink() or not a.is_file() or not b.is_file():
            raise ValueError("Memória não migrável: " + nome)
        velho, novo = (json.loads(p.read_text(encoding="utf-8")) for p in (a, b))
        if not isinstance(velho, dict) or not isinstance(novo, dict):
            raise ValueError("Formato desconhecido: " + nome)
        if velho.get("versao") != novo.get("versao"):
            raise ValueError("Esquema de memória incompatível: " + nome)
        if not isinstance(velho.get(campo), list) or not isinstance(novo.get(campo), list):
            raise ValueError("Lista de memória inválida: " + nome)
        # Campos locais adicionais e valores locais não derivados são mantidos.
        mescla = dict(novo, **velho)
        lista = list(velho[campo])
        vistos = {json.dumps(x, sort_keys=True, ensure_ascii=False) for x in lista}
        for item in novo[campo]:
            chave = json.dumps(item, sort_keys=True, ensure_ascii=False)
            if chave not in vistos:
                lista.append(item)
                vistos.add(chave)
        mescla[campo] = lista
        total = "total_" + campo
        if total in mescla:
            mescla[total] = len(lista)
        fd, temp = tempfile.mkstemp(dir=b.parent, prefix=".memoria-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(mescla, f, ensure_ascii=False, indent=2)
                f.write("\n")
            os.replace(temp, b)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
        resultado[nome] = {"anteriores": len(velho[campo]), "mesclados": len(lista)}
    return resultado
