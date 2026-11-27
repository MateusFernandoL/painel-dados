#!/usr/bin/env python3
"""
Fundamentos oficiais das ações do Ibovespa a partir dos Dados Abertos da CVM.

Fonte: Portal Dados Abertos CVM (https://dados.cvm.gov.br), licença ODbL.
- ITR (trimestral) e DFP (anual): DRE, BPA, BPP, DFC (método indireto)
- FCA: código de negociação (ticker) de cada companhia

Saída: dados/fundamentos.json com, por ticker:
  lucro do último trimestre, lucro 12 meses, receita 12 meses, EBIT e EBITDA 12 meses,
  dívida bruta, caixa, dívida líquida, dívida líquida / EBITDA, patrimônio líquido, ROE 12 meses,
  e um veredito de saúde pelas regras do painel.

Só biblioteca padrão do Python (sem instalar nada).
Uso: python cvm_fundamentos.py [--local PASTA_COM_ZIPS] [--saida dados/fundamentos.json]
"""
import csv, io, json, os, re, sys, unicodedata, urllib.request, zipfile
from datetime import date, datetime, timezone

BASE = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC"
DLLIMITE = 3.0  # regra do painel: dívida líquida até 3× o EBITDA
DLREGULADO = 4.5  # decisão de 27/11: elétricas, transmissoras e saneamento (receita regulada) até 4,5×
SETOR_REGULADO = ("energia elétrica", "saneamento")
SETOR_FINANCEIRO = ("bancos", "seguros")  # avaliadas só pelo lucro e ROE


def sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").lower()


# ---------------------------------------------------------------- leitura
def abrir_zip(nome, local=None):
    """Baixa (ou lê da pasta local) um ZIP da CVM. Retorna ZipFile ou None se não existir."""
    if local:
        p = os.path.join(local, nome)
        return zipfile.ZipFile(p) if os.path.exists(p) else None
    tipo = nome.split("_")[0].upper()  # itr / dfp / fca
    url = f"{BASE}/{tipo}/DADOS/{nome}"
    try:
        with urllib.request.urlopen(url, timeout=180) as r:
            return zipfile.ZipFile(io.BytesIO(r.read()))
    except Exception as e:
        print(f"aviso: não baixou {url}: {e}", file=sys.stderr)
        return None


def linhas(z, padrao):
    """Lê todos os CSV do ZIP cujo nome casa com o padrão (separador ;, latin-1)."""
    if not z:
        return []
    out = []
    for n in z.namelist():
        if re.search(padrao, n, re.I):
            txt = z.read(n).decode("latin-1")
            out.extend(csv.DictReader(io.StringIO(txt), delimiter=";"))
    return out


def num(v):
    try:
        return float(str(v).replace(",", "."))
    except Exception:
        return None


def escala(r):
    return 1000.0 if sem_acento(r.get("ESCALA_MOEDA", "")).startswith("mil") else 1.0


# ---------------------------------------------------------------- tickers
def mapa_tickers(fca_zips):
    """CNPJ → conjunto de tickers, pelo FCA (valor mobiliário)."""
    m = {}
    for z in fca_zips:
        for r in linhas(z, r"valor_mobiliario"):
            cn = next((r[k] for k in r if k and "cnpj" in k.lower()), "")
            tk = next((r[k] for k in r if k and "negocia" in sem_acento(k)), "")
            cn = re.sub(r"\D", "", cn or "")
            tk = (tk or "").strip().upper()
            if cn and re.fullmatch(r"[A-Z]{4}\d{1,2}", tk):
                m.setdefault(cn, set()).add(tk)
    return m


# ---------------------------------------------------------------- demonstrações
class Doc:
    """Contas de uma companhia num documento (ITR ou DFP), última versão."""
    def __init__(self):
        self.ref = None      # data de referência (fim do período)
        self.flx = {}        # (ordem, dt_ini, dt_fim) -> {cd_conta: (ds, valor)}
        self.bal = {}        # cd_conta -> (ds, valor) do balanço mais recente (ÚLTIMO)
        self.nome = ""


def carregar(zips_por_tipo, tipo_doc):
    """Monta {cnpj: Doc} com a referência mais recente de cada companhia neste conjunto de ZIPs."""
    brutos = {}
    for z in zips_por_tipo:
        for consol in ("con", "ind"):
            for demo in ("DRE", "BPA", "BPP", "DFC_MI"):
                for r in linhas(z, rf"_{demo}_{consol}_\d{{4}}\.csv$"):
                    cn = re.sub(r"\D", "", r.get("CNPJ_CIA", ""))
                    ref = r.get("DT_REFER", "")
                    if not cn or not ref:
                        continue
                    k = (cn, ref, consol)
                    brutos.setdefault(k, []).append((demo, r))
    docs = {}
    for (cn, ref, consol), rs in brutos.items():
        atual = docs.get(cn)
        # consolidado vence o individual na mesma data; data mais nova vence sempre
        if atual and (atual.ref > ref or (atual.ref == ref and atual._consol == "con")):
            continue
        vmax = max(int(num(r.get("VERSAO")) or 0) for _, r in rs)
        d = Doc(); d.ref = ref; d._consol = consol; d.tipo = tipo_doc
        for demo, r in rs:
            if int(num(r.get("VERSAO")) or 0) != vmax:
                continue
            v = num(r.get("VL_CONTA"))
            if v is None:
                continue
            v *= escala(r)
            cd, ds = r.get("CD_CONTA", ""), r.get("DS_CONTA", "")
            ordem = "ultimo" if sem_acento(r.get("ORDEM_EXERC", "")).startswith("ult") else "penultimo"
            d.nome = r.get("DENOM_CIA", d.nome)
            if demo in ("BPA", "BPP"):
                if ordem == "ultimo":
                    d.bal[cd] = (ds, v)
            else:
                k = (ordem, r.get("DT_INI_EXERC", ""), r.get("DT_FIM_EXERC", ""))
                d.flx.setdefault(k, {})[cd] = (ds, v)
        docs[cn] = d
    return docs


def nivel(cd):
    return cd.count(".")


def achar(contas, cond):
    for cd in sorted(contas, key=lambda c: [int(x) for x in c.split(".") if x.isdigit()]):
        ds, v = contas[cd]
        if cond(cd, sem_acento(ds)):
            return v
    return None


def lucro(c):
    return achar(c, lambda cd, ds: cd.startswith("3.") and nivel(cd) == 1 and "lucro" in ds and "period" in ds)


def receita(c):
    return achar(c, lambda cd, ds: cd == "3.01")


def ebit(c):
    return achar(c, lambda cd, ds: cd.startswith("3.") and nivel(cd) == 1 and ds.startswith("resultado antes do resultado financeiro"))


def deprec(c):
    """Depreciação, amortização e exaustão no fluxo de caixa operacional (6.01.01.*)."""
    t, achou = 0.0, False
    for cd, (ds, v) in c.items():
        d = sem_acento(ds)
        if cd.startswith("6.01.01.") and re.search(r"deprecia|amortiza|exaust", d) and "emprestimo" not in d and "financiamento" not in d:
            t += abs(v); achou = True
    return t if achou else None


def eh_banco(doc):
    for c in doc.flx.values():
        for ds, _ in c.values():
            if "intermediacao financeira" in sem_acento(ds):
                return True
    return False


def periodo(doc, ordem, ytd):
    """Contas de fluxo de um período: ytd=True → desde o início do ano; False → só o trimestre."""
    cands = [(k, c) for k, c in doc.flx.items() if k[0] == ordem and k[2]]
    if not cands:
        return None
    fim = max(k[2] for k, _ in cands)
    cands = [(k, c) for k, c in cands if k[2] == fim]
    cands.sort(key=lambda kc: kc[0][1])  # início mais antigo primeiro
    return cands[0][1] if ytd else cands[-1][1]


def doze_meses(itr, dfp_ant, f):
    """Valor de 12 meses: acumulado do ano + ano anterior inteiro − mesmo acumulado do ano anterior."""
    if itr is None:
        return None
    a = periodo(itr, "ultimo", True)
    b = periodo(itr, "penultimo", True)
    fy = periodo(dfp_ant, "ultimo", True) if dfp_ant else None
    va, vb, vf = (f(x) if x else None for x in (a, b, fy))
    if None in (va, vb, vf):
        return None
    return va + vf - vb


def balanco(doc):
    b = doc.bal
    caixa = sum(v for cd, (ds, v) in b.items() if cd in ("1.01.01", "1.01.02"))
    divida = sum(v for cd, (ds, v) in b.items() if cd in ("2.01.04", "2.02.01") and "emprestimo" in sem_acento(ds))
    pl = achar(b, lambda cd, ds: cd.startswith("2.") and nivel(cd) == 1 and ds.startswith("patrimonio liquido"))
    return caixa, divida, pl


# ---------------------------------------------------------------- fatos relevantes e avisos (IPE)
def eventos_ipe(zips, desde):
    """CNPJ → lista de {data, cat, assunto, link} (fato relevante, comunicado e aviso aos acionistas) desde a data."""
    out = {}
    for z in zips:
        for r in linhas(z, r"ipe_cia_aberta_\d{4}\.csv$"):
            col = lambda *k: next((r[c] for c in r if c and all(x in sem_acento(c) for x in k)), "")
            cat = col("categoria"); c = sem_acento(cat)
            if not ("fato relevante" in c or "aviso aos acionistas" in c or "comunicado ao mercado" in c):
                continue
            dt = (col("data", "entrega") or col("data", "referencia"))[:10]
            if not dt or dt < desde:
                continue
            cn = re.sub(r"\D", "", col("cnpj"))
            out.setdefault(cn, []).append({"data": dt, "cat": cat.strip(), "assunto": (col("assunto") or col("tipo")).strip()[:180], "link": col("link").strip()})
    for cn in out:
        vistos, lim = set(), []
        for e in sorted(out[cn], key=lambda e: e["data"], reverse=True):
            k = (e["data"], e["assunto"])
            if k in vistos: continue
            vistos.add(k); lim.append(e)
        out[cn] = lim[:6]
    return out


# ---------------------------------------------------------------- regras do painel
def veredito(f, setor=""):
    lim = DLREGULADO if sem_acento(setor) in tuple(sem_acento(x) for x in SETOR_REGULADO) else DLLIMITE
    if f["lucro12m"] is None and f["lucroTri"] is None:
        return None, "sem dado de lucro na CVM"
    if (f["lucro12m"] is not None and f["lucro12m"] <= 0) or (f["lucroTri"] is not None and f["lucroTri"] <= 0):
        return False, "prejuízo no " + ("último trimestre" if (f["lucroTri"] or 0) <= 0 else "acumulado de 12 meses")
    if f["banco"]:
        return True, "lucro positivo (" + ("banco" if f["tipo"] == "banco" else "financeira") + ": dívida/EBITDA não se aplica)"
    if f["dlEbitda"] is None:
        return (True, "lucro positivo e caixa maior que a dívida") if (f["dividaLiq"] is not None and f["dividaLiq"] <= 0) else (None, "sem EBITDA para medir a dívida")
    if f["dividaLiq"] is not None and f["dividaLiq"] <= 0:
        return True, "lucro positivo e caixa maior que a dívida"
    lt = f"{lim:.1f}".replace(".0", "").replace(".", ",") + "×" + (" para empresa regulada" if lim != DLLIMITE else "")
    if f["dlEbitda"] > lim:
        return False, f"dívida líquida de {f['dlEbitda']:.1f}".replace(".", ",") + f"× o EBITDA (limite {lt})"
    return True, f"lucro positivo e dívida líquida de {f['dlEbitda']:.1f}".replace(".", ",") + f"× o EBITDA (limite {lt})"


def trimestre(ref, tipo):
    m = int(ref[5:7]); a = ref[2:4]
    return ("4T" if tipo == "DFP" else f"{(m + 2) // 3}T") + a


def montar(lista, local=None, hoje=None):
    tickers = [x[0] for x in lista]; setor = {x[0]: x[2] for x in lista}
    hoje = hoje or date.today()
    y = hoje.year
    itr = carregar([abrir_zip(f"itr_cia_aberta_{a}.zip", local) for a in (y, y - 1)], "ITR")
    dfp = carregar([abrir_zip(f"dfp_cia_aberta_{a}.zip", local) for a in (y - 1, y - 2)], "DFP")
    dfp_por_ano = {}
    for a in (y - 1, y - 2):
        for cn, d in carregar([abrir_zip(f"dfp_cia_aberta_{a}.zip", local)], "DFP").items():
            dfp_por_ano[(cn, d.ref[:4])] = d
    tk = mapa_tickers([abrir_zip(f"fca_cia_aberta_{a}.zip", local) for a in (y, y - 1)])
    # CNPJ informado na lista (quarto campo) para ações que o FCA não traz (conferido no calendário da CVM via BRAPI)
    tem = {t for ts in tk.values() for t in ts}
    for x in lista:
        if len(x) > 3 and x[0] not in tem:
            tk.setdefault(re.sub(r"\D", "", x[3]), set()).add(x[0])
    from datetime import timedelta
    ipe = eventos_ipe([abrir_zip(f"ipe_cia_aberta_{a}.zip", local) for a in (y, y - 1)], (hoje - timedelta(days=90)).isoformat())
    alvo = set(tickers)
    out, faltam = {}, set(alvo)
    for cn, tks in tk.items():
        meus = sorted(tks & alvo)
        if not meus:
            continue
        i, d = itr.get(cn), dfp.get(cn)
        ultimo = max([x for x in (i, d) if x], key=lambda x: x.ref, default=None)
        if not ultimo:
            continue
        if ultimo.tipo == "DFP":
            fy = periodo(ultimo, "ultimo", True) or {}
            l12, r12, e12, da12 = lucro(fy), receita(fy), ebit(fy), deprec(fy)
            # trimestre 4 = ano inteiro − 9 meses do ITR do mesmo ano
            i9 = i if (i and i.ref[:4] == ultimo.ref[:4]) else None
            ltri = (l12 - lucro(periodo(i9, "ultimo", True))) if (i9 and l12 is not None and lucro(periodo(i9, "ultimo", True)) is not None) else None
        else:
            ant = dfp_por_ano.get((cn, str(int(ultimo.ref[:4]) - 1)))
            l12 = doze_meses(ultimo, ant, lucro)
            r12 = doze_meses(ultimo, ant, receita)
            e12 = doze_meses(ultimo, ant, ebit)
            da12 = doze_meses(ultimo, ant, deprec)
            q = periodo(ultimo, "ultimo", False)
            ltri = lucro(q) if q else None
        caixa, divida, pl = balanco(ultimo)
        financeira = any(sem_acento(setor.get(t, "")) in SETOR_FINANCEIRO for t in meus)
        banco = eh_banco(ultimo) or financeira
        ebitda = (e12 + da12) if (e12 is not None and da12 is not None) else e12
        dl = divida - caixa if not banco else None
        f = {
            "empresa": ultimo.nome.strip(), "cnpj": cn, "periodo": trimestre(ultimo.ref, ultimo.tipo), "referencia": ultimo.ref, "documento": ultimo.tipo,
            "banco": banco, "tipo": "banco" if eh_banco(ultimo) else ("financeira" if financeira else "empresa"), "lucroTri": ltri, "lucro12m": l12, "receita12m": r12, "ebit12m": e12, "ebitda12m": ebitda if not banco else None,
            "ebitdaSemDA": (not banco and da12 is None and e12 is not None),
            "dividaBruta": divida if not banco else None, "caixa": caixa if not banco else None, "dividaLiq": dl,
            "dlEbitda": round(dl / ebitda, 2) if (dl is not None and ebitda and ebitda > 0) else None,
            "pl": pl, "roe12m": round(l12 / pl, 4) if (l12 is not None and pl and pl > 0) else None,
        }
        ok, motivo = veredito(f, setor.get(meus[0], ""))
        f["saude"] = {"ok": ok, "motivo": motivo}
        f["eventos"] = ipe.get(cn, [])
        for k in ("lucroTri", "lucro12m", "receita12m", "ebit12m", "ebitda12m", "dividaBruta", "caixa", "dividaLiq", "pl"):
            if f[k] is not None:
                f[k] = round(f[k] / 1e6, 1)  # em R$ milhões
        for t in meus:
            out[t] = f
            faltam.discard(t)
    # diagnóstico: por que faltou (aparece no log do GitHub Actions)
    cn_de = {t: cn for cn, ts in tk.items() for t in ts}
    for t in sorted(faltam):
        cn = cn_de.get(t)
        if not cn:
            raiz = t[:4]
            parecidos = sorted({x for ts in tk.values() for x in ts if x.startswith(raiz)})
            print(f"diagnóstico {t}: ticker não está no FCA (mesma raiz no FCA: {parecidos or 'nenhum'})", file=sys.stderr)
        else:
            print(f"diagnóstico {t}: CNPJ {cn} no FCA; ITR={'sim' if cn in itr else 'não'} DFP={'sim' if cn in dfp else 'não'}", file=sys.stderr)
    return {
        "gerado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fonte": "Portal Dados Abertos CVM (ITR, DFP, FCA, IPE) — https://dados.cvm.gov.br",
        "eventosObs": "fatos relevantes, comunicados e avisos aos acionistas dos últimos 90 dias; a CVM atualiza este arquivo 1 vez por semana",
        "licenca": "Open Database License (ODbL) — dados da CVM; cálculos do painel",
        "unidade": "R$ milhões",
        "regra": f"saude.ok = lucro positivo (trimestre e 12 meses) e dívida líquida ≤ {DLLIMITE:.0f}× EBITDA; bancos só pelo lucro",
        "faltam": sorted(faltam),
        "ibov": lista,
        "ibovVigencia": "carteira teórica B3 de 08/09 a 31/12/2026 — atualizar em janeiro/2027",
        "acoes": dict(sorted(out.items())),
    }


if __name__ == "__main__":
    args = sys.argv[1:]
    local = args[args.index("--local") + 1] if "--local" in args else None
    saida = args[args.index("--saida") + 1] if "--saida" in args else "dados/fundamentos.json"
    hoje = date.fromisoformat(args[args.index("--hoje") + 1]) if "--hoje" in args else None
    lista = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ibovespa.json"), encoding="utf-8"))
    r = montar(lista, local, hoje)
    os.makedirs(os.path.dirname(saida) or ".", exist_ok=True)
    with open(saida, "w", encoding="utf-8") as fh:
        json.dump(r, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(r['acoes'])} ações com dados · faltam {len(r['faltam'])}: {', '.join(r['faltam'])}")
    if len(r["acoes"]) < 40:
        sys.exit("poucas ações encontradas: conferir o formato dos arquivos da CVM")
