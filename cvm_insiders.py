#!/usr/bin/env python3
"""
Compras e vendas de ações feitas por quem está "dentro" da companhia, mês a mês, para estudos.

Fonte: Portal Dados Abertos CVM, "Valores Mobiliários Negociados e Detidos" (Resolução CVM 44, art. 11),
https://dados.cvm.gov.br/dataset/cia_aberta-doc-vlmo — licença ODbL. Arquivos de 2018 até o ano atual.

Para cada CNPJ, mês de referência e grupo (ctrl = controlador · adm = diretoria e conselhos ·
cia = a própria companhia/tesouraria, ou seja, recompra · outro), soma só compras e vendas em mercado
(ignora saldos, planos de opções, bonificação, subscrição, doação, herança etc.) de ações e units.
O formulário é entregue até 10 dias depois do fim do mês: no estudo só vale a partir do dia 11 do mês seguinte.

Saída: dados/cvm_insiders.json.gz. Só biblioteca padrão. Na 1ª execução o log mostra colunas e valores
encontrados, para conferir a classificação.
Uso: python cvm_insiders.py [--de 2018] [--local PASTA_COM_ZIPS] [--saida dados/cvm_insiders.json.gz]
"""
import argparse, collections, csv, gzip, io, json, re, sys, unicodedata, urllib.request, zipfile
from datetime import date

URL = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/VLMO/DADOS/vlmo_cia_aberta_{}.zip"
FORA = ("saldo", "plano", "opc", "outorg", "bonific", "subscri", "doac", "heranc", "desdobr", "grupament",
        "emprest", "aluguel", "conversa", "permuta", "incorpor", "cisao", "dacao", "remunera", "exercicio")


def sa(s):
    return "".join(c for c in unicodedata.normalize("NFD", str(s or "")) if unicodedata.category(c) != "Mn").lower().strip()


def num(v):
    v = str(v or "").strip()
    if not v: return None
    if "," in v: v = v.replace(".", "").replace(",", ".")
    try: return float(v)
    except ValueError: return None


def col(campos, *chaves):
    """Primeira coluna cujo nome (sem acento) contém todas as chaves."""
    for c in campos:
        n = sa(c)
        if all(k in n for k in chaves): return c
    return None


def grupo(cargo, empresa):
    c, e = sa(cargo), sa(empresa)
    if "controlador" in c: return "ctrl"
    if any(k in c for k in ("diretor", "conselho", "tecnic", "consultiv", "administra")): return "adm"
    if "tesouraria" in c or c.startswith("compan") or "propria" in c: return "cia"
    return "outro"


def lado(mov, oper):
    m, o = sa(mov), sa(oper)
    if any(k in m for k in FORA): return None
    t = m + " " + o
    if "compra" in t: return "c"
    if "venda" in t: return "v"
    return None


def abrir(ano, local):
    if local:
        try: return zipfile.ZipFile(f"{local}/vlmo_cia_aberta_{ano}.zip")
        except FileNotFoundError: return None
    for t in range(3):
        try:
            with urllib.request.urlopen(URL.format(ano), timeout=300) as r: return zipfile.ZipFile(io.BytesIO(r.read()))
        except Exception as e: print(f"aviso: {ano} tentativa {t + 1}: {e}", file=sys.stderr)
    return None


def processar(z, ano, AG, diag):
    nomes = [n for n in z.namelist() if n.lower().endswith(".csv")]
    con = [n for n in nomes if "_con_" in n.lower()] or nomes  # formulário consolidado (movimentações)
    for n in con:
        with z.open(n) as f:
            r = csv.DictReader(io.TextIOWrapper(f, encoding="latin-1"), delimiter=";")
            F = r.fieldnames or []
            k = {"cnpj": col(F, "cnpj"), "ref": col(F, "referencia"), "versao": col(F, "versao"),
                 "cargo": col(F, "cargo"), "emp": col(F, "tipo", "empresa"), "mov": col(F, "tipo", "movimenta") or col(F, "movimenta"),
                 "oper": col(F, "operac"), "ativo": col(F, "tipo", "ativo") or col(F, "valor", "mobiliario"),
                 "qtd": col(F, "quantidade"), "preco": col(F, "preco"), "vol": col(F, "volume")}
            print(f"{ano} · {n} · colunas: {F}")
            print(f"   usadas: {k}")
            for row in r:
                g = lambda c: row.get(k[c], "") if k[c] else ""
                for c in ("cargo", "mov", "oper", "ativo"): diag[c][g(c)] += 1
                at = sa(g("ativo"))
                if at and not ("aco" in at or "unit" in at or "unidade" in at): continue
                ld = lado(g("mov"), g("oper"))
                if not ld: continue
                qtd = abs(num(g("qtd")) or 0); vol = num(g("vol"))
                if vol is None: vol = qtd * (num(g("preco")) or 0)
                cnpj = re.sub(r"\D", "", g("cnpj")); ref = g("ref")[:7]
                if not cnpj or not ref: continue
                ver = int(num(g("versao")) or 1)
                a = AG[(cnpj, ref, grupo(g("cargo"), g("emp")))]
                if ver > a["ver"]: a.update(ver=ver, c=0.0, v=0.0, nc=0, nv=0)  # vale a última versão do formulário
                elif ver < a["ver"]: continue
                a[ld] += abs(vol); a["n" + ld] += 1


def main():
    p = argparse.ArgumentParser(); p.add_argument("--de", type=int, default=2018); p.add_argument("--local"); p.add_argument("--saida", default="dados/cvm_insiders.json.gz")
    a = p.parse_args()
    AG = collections.defaultdict(lambda: {"ver": 0, "c": 0.0, "v": 0.0, "nc": 0, "nv": 0}); diag = collections.defaultdict(collections.Counter)
    for ano in range(a.de, date.today().year + 1):
        z = abrir(ano, a.local)
        if z: processar(z, ano, AG, diag)
        else: print(f"aviso: sem arquivo de {ano}", file=sys.stderr)
    for c, cont in diag.items(): print(f"valores de {c}: {cont.most_common(25)}")
    out = collections.defaultdict(list)
    for (cnpj, ref, g), v in sorted(AG.items()):
        if v["c"] or v["v"]: out[cnpj].append([ref, g, round(v["c"], 2), round(v["v"], 2), v["nc"], v["nv"]])
    res = {"fonte": "CVM Dados Abertos — Valores Mobiliários Negociados e Detidos (ODbL)", "gerado": date.today().isoformat(),
           "colunas": ["ref", "grupo", "compra_rs", "venda_rs", "n_compras", "n_vendas"],
           "grupos": {"ctrl": "controlador", "adm": "diretoria e conselhos", "cia": "a própria companhia (recompra)", "outro": "outros"},
           "cias": out}
    with gzip.open(a.saida, "wt", encoding="utf-8") as f: json.dump(res, f, separators=(",", ":"))
    tot = collections.Counter(); [tot.update({r[1]: 1}) for v in out.values() for r in v]
    print(f"companhias: {len(out)} · meses com negócios por grupo: {dict(tot)} · arquivo: {a.saida}")


if __name__ == "__main__":
    main()
