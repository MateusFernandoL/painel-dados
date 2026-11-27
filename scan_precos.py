#!/usr/bin/env python3
"""
Preços diários (3 meses) das ações do Ibovespa pela API da BRAPI, para o painel.

- Lista de ações: ibovespa.json (a única lista do sistema)
- Precisa do segredo BRAPI_TOKEN no repositório (Settings → Secrets and variables → Actions).
  Sem o segredo, não faz nada (o painel continua buscando os preços sozinho).
- Consultas uma de cada vez (o plano grátis da BRAPI bloqueia consultas ao mesmo tempo).
- Datas-ex de proventos: onde o fechamento ajustado da BRAPI se afasta do fechamento (valor por ação e %).

Saída: dados/precos.json
"""
import json, os, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone

TOKEN = os.environ.get("BRAPI_TOKEN", "").strip()
AQUI = os.path.dirname(os.path.abspath(__file__))


def pegar(sym, tentativas=4):
    url = f"https://brapi.dev/api/quote/{urllib.parse.quote(sym)}?range=3mo&interval=1d&token={urllib.parse.quote(TOKEN)}"
    for t in range(tentativas):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "painel-dados"}), timeout=40) as r:
                return json.load(r)["results"][0]
        except urllib.error.HTTPError as e:
            if e.code == 429 and t < tentativas - 1:
                time.sleep(3 * (t + 1)); continue
            print(f"aviso {sym}: HTTP {e.code}", file=sys.stderr); return None
        except Exception as e:
            if t < tentativas - 1:
                time.sleep(2); continue
            print(f"aviso {sym}: {e}", file=sys.stderr); return None


def compacto(q):
    H = [b for b in (q.get("historicalDataPrice") or []) if b and b.get("close") is not None and b.get("high") is not None and b.get("low") is not None]
    if len(H) < 30:
        return None
    r2 = lambda x: None if x is None else round(float(x), 2)
    return {
        "price": r2(q.get("regularMarketPrice")), "chg": r2(q.get("regularMarketChangePercent")), "time": q.get("regularMarketTime"),
        "pl": r2(q.get("priceEarnings")), "high52": r2(q.get("fiftyTwoWeekHigh")),
        "t": [b["date"] for b in H], "o": [r2(b.get("open")) for b in H], "h": [r2(b["high"]) for b in H], "l": [r2(b["low"]) for b in H],
        "c": [r2(b["close"]) for b in H], "v": [int(b.get("volume") or 0) for b in H],
        "prov": proventos(H),
    }


def proventos(H):
    """Datas-ex de proventos nos 3 meses: onde a razão ajustado/fechamento muda (BRAPI ajusta o passado a cada provento)."""
    out = []
    rz = [float(b.get("adjustedClose") or b["close"]) / float(b["close"]) for b in H]
    for i in range(1, len(H)):
        if rz[i] > 0 and rz[i - 1] / rz[i] < 0.999:  # antes da data-ex o ajuste é maior
            valor = H[i - 1]["close"] * (1 - rz[i - 1] / rz[i])
            out.append({"t": H[i]["date"], "valor": round(valor, 4), "pct": round((1 - rz[i - 1] / rz[i]) * 100, 2)})
    return out


def main():
    if not TOKEN:
        print("sem BRAPI_TOKEN: nada a fazer (o painel busca os preços sozinho)"); return 0
    lista = json.load(open(os.path.join(AQUI, "ibovespa.json"), encoding="utf-8"))
    out, falhas = {}, []
    ib = pegar("^BVSP"); ibc = compacto(ib) if ib else None
    for x in lista:
        s = x[0]
        q = pegar(s); c = compacto(q) if q else None
        if c: out[s] = c
        else: falhas.append(s)
        time.sleep(0.4)
    if len(out) < 60 or not ibc:
        sys.exit(f"só {len(out)} ações (falhas: {', '.join(falhas)}); arquivo anterior mantido")
    # consultas da BRAPI feitas pelo GitHub neste mês (o painel soma com as dele para não passar de 15.000)
    mes = datetime.now(timezone.utc).strftime("%Y-%m"); n = len(lista) + 1
    try:
        ant = json.load(open(os.path.join(AQUI, "dados", "precos.json"), encoding="utf-8")).get("consultasMes") or {}
        if ant.get("mes") == mes: n += int(ant.get("n") or 0)
    except Exception:
        pass
    doc = {"gerado": datetime.now(timezone.utc).isoformat(timespec="seconds"), "fonte": "BRAPI (atraso de até 30 min)", "consultasMes": {"mes": mes, "n": n},
           "ibov": {k: ibc[k] for k in ("price", "chg", "time", "high52", "t", "c")}, "falhas": falhas, "acoes": out}
    os.makedirs(os.path.join(AQUI, "dados"), exist_ok=True)
    with open(os.path.join(AQUI, "dados", "precos.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(out)} ações · falhas: {', '.join(falhas) or 'nenhuma'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
