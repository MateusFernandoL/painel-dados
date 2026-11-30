# painel-dados

Fundamentos oficiais das 76 ações do Ibovespa para o **Painel Swing Trade B3**.

- **Fonte:** Portal Dados Abertos da CVM (ITR, DFP e FCA) — https://dados.cvm.gov.br
- **Licença dos dados:** Open Database License (ODbL). Os números vêm da CVM; os cálculos (12 meses, dívida líquida / EBITDA, ROE) são do painel.
- **Atualização:** toda segunda-feira, pelo GitHub Actions (`.github/workflows/fundamentos.yml`), ou manualmente em *Actions → Fundamentos CVM → Run workflow*.
- **Saída:** `dados/fundamentos.json` (valores em R$ milhões).

## Regra de saúde (igual à do painel)

- Lucro positivo no último trimestre **e** em 12 meses.
- Dívida líquida até **3× o EBITDA** de 12 meses; **4,5×** para energia elétrica e saneamento (receita regulada).
- Bancos e seguradoras: só o lucro e o ROE.

## Arquivos

- `cvm_fundamentos.py` — o programa (só Python padrão, nada para instalar)
- `ibovespa.json` — **única** lista do Ibovespa do sistema (ticker, nome, setor). O painel lê daqui. Carteira teórica B3 de 08/09 a 31/12/2026: **atualizar em janeiro de 2027**.
- `dados/cvm_historico.json.gz` — histórico de balanços 2011→hoje (1ª versão entregue e a data de entrega), para estudos sem olhar o futuro. Gerado por `cvm_historico.py`, manualmente em *Actions → Histórico CVM (estudo) → Run workflow*. Mesma fonte e licença (CVM, ODbL).
- `dados/cvm_insiders.json.gz` — compras e vendas de ações por controladores, diretoria/conselhos e pela própria companhia (recompra), mês a mês, 2018→hoje. Gerado por `cvm_insiders.py`, manualmente em *Actions → Compras de diretores CVM (estudo) → Run workflow*. Fonte: CVM, Valores Mobiliários Negociados e Detidos (ODbL).
- `teste/` — dados sintéticos no formato da CVM para testar sem internet: `python teste/gerar.py` e `python cvm_fundamentos.py --local teste --hoje 2026-11-27`

Não é recomendação de investimento.
