#!/usr/bin/env python3
"""
Histórico de balanços das companhias abertas, para estudos sem "olhar o futuro".

Fonte: Portal Dados Abertos CVM (https://dados.cvm.gov.br), licença ODbL.
- ITR (trimestral) e DFP (anual) de 2011 até o ano atual: DRE, BPA, BPP e composição do capital
- índice de cada documento (DT_RECEB = data em que a CVM recebeu): só vale a partir desse dia
- FCA de cada ano: códigos de negociação (tickers) de cada CNPJ naquele ano

Para cada CNPJ e cada balanço (1ª versão entregue, para não usar correções que ainda não existiam):
  referência, data de entrega, tipo (ITR/DFP), lucro e receita e EBIT acumulados no ano (e do mesmo
  período do ano anterior), patrimônio líquido, ativo total, caixa, dívida bruta, nº de ações (sem tesouraria)
  e dividendos + juros sobre capital PAGOS no ano até a data (fluxo de caixa, 6.03).

Saída: dados/cvm_historico.json.gz (≈ alguns MB). Só biblioteca padrão.
Uso: python cvm_historico.py [--de 2011] [--local PASTA_COM_ZIPS] [--saida dados/cvm_historico.json.gz]
"""
import csv, gzip, io, json, os, re, sys, unicodedata, urllib.request, zipfile
from datetime import date

BASE = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC"


def sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").lower()


def abrir_zip(nome, local=None):
    if local:
        p = os.path.join(local, nome)
        return zipfile.ZipFile(p) if os.path.exists(p) else None
    url = f"{BASE}/{nome.split('_')[0].upper()}/DADOS/{nome}"
    for tent in range(3):
        try:
            with urllib.request.urlopen(url, timeout=300) as r:
                return zipfile.ZipFile(io.BytesIO(r.read()))
        except Exception as e:
            print(f"aviso: tentativa {tent + 1} de {url}: {e}", file=sys.stderr)
    return None


def ler(z, padrao):
    """Percorre as linhas dos CSV do ZIP cujo nome casa com o padrão, sem carregar tudo na memória."""
    if not z:
        return
    for n in z.namelist():
        if re.search(padrao, n, re.I):
            with z.open(n) as f:
                yield from csv.DictReader(io.TextIOWrapper(f, encoding="latin-1"), delimiter=";")


def num(v):
    try:
        return float(str(v).replace(",", "."))
    except Exception:
        return None


def escala(r):
    return 1000.0 if sem_acento(r.get("ESCALA_MOEDA", "")).startswith("mil") else 1.0


def cnpj(r):
    return re.sub(r"\D", "", r.get("CNPJ_CIA", "") or next((r[k] for k in r if k and "cnpj" in k.lower()), "") or "")


def tickers_do_ano(z):
    m = {}
    for r in ler(z, r"valor_mobiliario"):
        tk = (next((r[k] for k in r if k and "negocia" in sem_acento(k)), "") or "").strip().upper()
        cn = cnpj(r)
        if cn and re.fullmatch(r"[A-Z]{4}\d{1,2}", tk):
            m.setdefault(cn, set()).add(tk)
    return m


def processar(z, tipo, saida):
    """Lê um ZIP (ITR ou DFP de um ano) e acrescenta os balanços em saida[cnpj][(ref, tipo)]."""
    if not z:
        return
    # 1) índice: data de entrega de cada versão. A CVM publica só a versão mais recente das demonstrações,
    #    então usamos essa versão e a data em que ELA foi entregue (conservador: nada antes de existir).
    receb = {}
    for r in ler(z, rf"^{tipo}_cia_aberta_\d{{4}}\.csv$"):
        cn, ref, ver = cnpj(r), r.get("DT_REFER", ""), int(num(r.get("VERSAO")) or 0)
        rec = (r.get("DT_RECEB", "") or "")[:10]
        if cn and ref and rec:
            receb[(cn, ref, ver)] = rec
    vmax = {}
    for consol in ("con", "ind"):
        for r in ler(z, rf"_DRE_{consol}_\d{{4}}\.csv$"):
            k = (cnpj(r), r.get("DT_REFER", "")); vmax[k] = max(vmax.get(k, 0), int(num(r.get("VERSAO")) or 0))
    v1 = {k: (v, receb.get((k[0], k[1], v)) or max((d for (c, f, _), d in receb.items() if (c, f) == k), default=None)) for k, v in vmax.items()}
    v1 = {k: x for k, x in v1.items() if x[1]}
    # 2) demonstrações: consolidado vence o individual
    acc = {}  # (cn, ref, consol) -> dados
    for consol in ("con", "ind"):
        for demo in ("DRE", "BPA", "BPP", "DFC_MI", "DFC_MD"):
            for r in ler(z, rf"_{demo}_{consol}_\d{{4}}\.csv$"):
                cn, ref = cnpj(r), r.get("DT_REFER", "")
                if (cn, ref) not in v1 or int(num(r.get("VERSAO")) or 0) != v1[(cn, ref)][0]:
                    continue
                v = num(r.get("VL_CONTA"))
                if v is None:
                    continue
                v *= escala(r)
                cd, ds = r.get("CD_CONTA", ""), sem_acento(r.get("DS_CONTA", ""))
                ult = not sem_acento(r.get("ORDEM_EXERC", "")).startswith("pen")  # ÚLTIMO / PENÚLTIMO
                d = acc.setdefault((cn, ref, consol), {"fl": {}, "banco": False})
                if demo.startswith("DFC"):
                    # dividendos e juros sobre capital PAGOS no período (atividades de financiamento, 6.03.*), acumulado do ano
                    if ult and cd.startswith("6.03.") and re.search(r"dividendo|juros sobre (o )?capital", ds) and not re.search(r"receb", ds):
                        k = ("u", r.get("DT_INI_EXERC", ""), r.get("DT_FIM_EXERC", ""))
                        d.setdefault("div", {}).setdefault(k, 0.0)
                        d["div"][k] += abs(v)
                    continue
                if demo == "DRE":
                    if "intermediacao financeira" in ds:
                        d["banco"] = True
                    ini, fim = r.get("DT_INI_EXERC", ""), r.get("DT_FIM_EXERC", "")
                    if cd == "3.01" or (cd.count(".") == 1 and ((("lucro" in ds or "resultado" in ds) and "period" in ds) or ds.startswith("resultado antes do resultado financeiro"))):
                        nome = "rec" if cd == "3.01" else "luc" if "period" in ds else "ebit"
                        k = ("u" if ult else "p", ini, fim)
                        d["fl"].setdefault(k, {})
                        if nome not in d["fl"][k]:
                            d["fl"][k][nome] = v
                elif ult:
                    if cd.startswith("2.") and cd.count(".") == 1 and "patrimonio liquido" in ds:
                        d.setdefault("pl", v)
                    elif cd == "1":
                        d["ativo"] = v
                    elif cd in ("1.01.01", "1.01.02"):
                        d["caixa"] = d.get("caixa", 0.0) + v
                    elif re.fullmatch(r"2\.0[12]\.0\d", cd) and re.search(r"emprestimo|financiamento", ds):
                        d["divida"] = d.get("divida", 0.0) + v
    # 3) nº de ações (composição do capital), sem as de tesouraria
    acoes = {}
    for r in ler(z, r"composicao_capital"):
        cn, ref = cnpj(r), r.get("DT_REFER", "")
        if (cn, ref) not in v1 or int(num(r.get("VERSAO")) or 0) != v1[(cn, ref)][0]:
            continue
        tot = num(r.get("QT_ACAO_TOTAL_CAP_INTEGR")) or ((num(r.get("QT_ACAO_ORDIN_CAP_INTEGR")) or 0) + (num(r.get("QT_ACAO_PREF_CAP_INTEGR")) or 0))
        tes = num(r.get("QT_ACAO_TOTAL_TESOURO")) or ((num(r.get("QT_ACAO_ORDIN_TESOURO")) or 0) + (num(r.get("QT_ACAO_PREF_TESOURO")) or 0))
        if tot:
            acoes[(cn, ref)] = tot - (tes or 0)
    # 4) monta: acumulado do ano (início mais antigo do período mais recente) e o mesmo período do ano anterior
    for (cn, ref, consol), d in acc.items():
        alvo = saida.setdefault(cn, {"banco": False, "docs": {}})
        if (ref, tipo) in alvo["docs"] and alvo["docs"][(ref, tipo)]["consol"] == "con":
            continue
        def ytd(ordem):
            ks = [k for k in d["fl"] if k[0] == ordem and k[2]]
            if not ks:
                return {}
            fim = max(k[2] for k in ks)
            return d["fl"][min((k for k in ks if k[2] == fim), key=lambda k: k[1])]
        a, b = ytd("u"), ytd("p")
        alvo["banco"] = alvo["banco"] or d["banco"]
        alvo["docs"][(ref, tipo)] = {"consol": consol, "receb": v1[(cn, ref)][1],
            "luc": a.get("luc"), "luc_ant": b.get("luc"), "rec": a.get("rec"), "rec_ant": b.get("rec"), "ebit": a.get("ebit"), "ebit_ant": b.get("ebit"),
            "pl": d.get("pl"), "ativo": d.get("ativo"), "caixa": d.get("caixa"), "divida": d.get("divida"), "acoes": acoes.get((cn, ref)),
            "div_pago": (lambda dv: dv[min(dv, key=lambda k: (k[2] != max(x[2] for x in dv), k[1]))] if dv else None)(d.get("div", {}))}


def main():
    args = sys.argv[1:]
    de = int(args[args.index("--de") + 1]) if "--de" in args else 2011
    local = args[args.index("--local") + 1] if "--local" in args else None
    saida = args[args.index("--saida") + 1] if "--saida" in args else "dados/cvm_historico.json.gz"
    ate = int(args[args.index("--ate") + 1]) if "--ate" in args else date.today().year
    S, TK = {}, {}
    for ano in range(de, ate + 1):
        for tipo in ("itr", "dfp"):
            z = abrir_zip(f"{tipo}_cia_aberta_{ano}.zip", local)
            processar(z, tipo, S)
            print(f"{tipo} {ano}: {'ok' if z else 'faltou'} · companhias até agora {len(S)}", flush=True)
            del z
        zf = abrir_zip(f"fca_cia_aberta_{ano}.zip", local)
        for cn, tks in tickers_do_ano(zf).items():
            TK.setdefault(cn, {}).setdefault(str(ano), sorted(tks))
        del zf
    cols = ["ref", "receb", "tipo", "consol", "luc", "luc_ant", "rec", "rec_ant", "ebit", "ebit_ant", "pl", "ativo", "caixa", "divida", "acoes", "div_pago"]
    out = {"fonte": "CVM Dados Abertos (dados.cvm.gov.br), licença ODbL", "gerado": date.today().isoformat(), "colunas": cols, "cias": {}}
    for cn, v in S.items():
        docs = sorted(([ref, d["receb"], tipo] + [d[c] for c in cols[3:]] for (ref, tipo), d in v["docs"].items()), key=lambda x: (x[0], x[2]))
        out["cias"][cn] = {"banco": v["banco"], "tickers": TK.get(cn, {}), "docs": docs}
    os.makedirs(os.path.dirname(saida) or ".", exist_ok=True)
    with gzip.open(saida, "wt", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"salvo {saida}: {len(out['cias'])} companhias, {sum(len(c['docs']) for c in out['cias'].values())} balanços, {os.path.getsize(saida) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
