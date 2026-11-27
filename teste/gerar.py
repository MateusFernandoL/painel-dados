# Gera ZIPs sintéticos no formato dos Dados Abertos da CVM para testar o programa
import zipfile, io, os
os.chdir(os.path.dirname(os.path.abspath(__file__)))
H="CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;GRUPO_DFP;MOEDA;ESCALA_MOEDA;ORDEM_EXERC;DT_INI_EXERC;DT_FIM_EXERC;CD_CONTA;DS_CONTA;VL_CONTA;ST_CONTA_FIXA"
HB="CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;GRUPO_DFP;MOEDA;ESCALA_MOEDA;ORDEM_EXERC;DT_FIM_EXERC;CD_CONTA;DS_CONTA;VL_CONTA;ST_CONTA_FIXA"
def L(cn,ref,ver,nome,ordem,ini,fim,cd,ds,v): return f"{cn};{ref};{ver};{nome};1;DF Consolidado;REAL;MIL;{ordem};{ini};{fim};{cd};{ds};{v};S"
def LB(cn,ref,ver,nome,ordem,fim,cd,ds,v): return f"{cn};{ref};{ver};{nome};1;DF Consolidado;REAL;MIL;{ordem};{fim};{cd};{ds};{v};S"
EMP={  # cnpj: nome, lucros (ytd 2026 9m, 2025 9m, FY2025, Q3 2026), receita idem, ebit, deprec, caixa, divida, pl, banco
 "11111111000111":("VIBRA ENERGIA S.A.",(3000,2400,3500,1100),(120000,110000,150000,41000),(4500,3900,5300,1600),(600,560,760,210),9000,18000,25000,False),
 "22222222000122":("ITAU UNIBANCO HOLDING S.A.",(33000,30000,41000,11500),None,None,None,0,0,210000,True),
 "33333333000133":("EMPRESA RUIM S.A.",(-200,300,500,-150),(9000,8800,12000,3000),(400,600,800,100),(100,100,130,35),500,9000,4000,False),
}
def zipa(nome,arquivos):
    with zipfile.ZipFile(nome,"w") as z:
        for n,t in arquivos.items(): z.writestr(n,t.encode("latin-1"))
dre26,bpa26,bpp26,dfc26=[H],[HB],[HB],[H]; dre25,bpa25,bpp25,dfc25=[H],[HB],[HB],[H]
for cn,(nome,l,r,e,d,cx,dv,pl,banco) in EMP.items():
    ref="2026-09-30"
    for ver in (1,2):  # versão 1 com valor errado para testar "última versão"
        k=1 if ver==2 else 10
        dre26+= [L(cn,ref,ver,nome,"ÚLTIMO","2026-01-01","2026-09-30","3.11","Lucro/Prejuízo Consolidado do Período",l[0]*k),
                 L(cn,ref,ver,nome,"ÚLTIMO","2026-07-01","2026-09-30","3.11","Lucro/Prejuízo Consolidado do Período",l[3]*k),
                 L(cn,ref,ver,nome,"PENÚLTIMO","2025-01-01","2025-09-30","3.11","Lucro/Prejuízo Consolidado do Período",l[1]*k)]
        if banco: dre26+=[L(cn,ref,ver,nome,"ÚLTIMO","2026-01-01","2026-09-30","3.03","Resultado Bruto de Intermediação Financeira",50000)]
        if r:
            for o,ini,fim,i in (("ÚLTIMO","2026-01-01","2026-09-30",0),("PENÚLTIMO","2025-01-01","2025-09-30",1)):
                dre26+=[L(cn,ref,ver,nome,o,ini,fim,"3.01","Receita de Venda de Bens e/ou Serviços",r[i]*k),L(cn,ref,ver,nome,o,ini,fim,"3.05","Resultado Antes do Resultado Financeiro e dos Tributos",e[i]*k)]
                dfc26+=[L(cn,ref,ver,nome,o,ini,fim,"6.01.01.02","Depreciação e amortização",d[i]*k)]
        bpa26+=[LB(cn,ref,ver,nome,"ÚLTIMO",ref,"1.01.01","Caixa e Equivalentes de Caixa",cx*k*0.6),LB(cn,ref,ver,nome,"ÚLTIMO",ref,"1.01.02","Aplicações Financeiras",cx*k*0.4)]
        bpp26+=[LB(cn,ref,ver,nome,"ÚLTIMO",ref,"2.01.04","Empréstimos e Financiamentos",dv*k*0.3),LB(cn,ref,ver,nome,"ÚLTIMO",ref,"2.02.01","Empréstimos e Financiamentos",dv*k*0.7),
                LB(cn,ref,ver,nome,"ÚLTIMO",ref,"2.03" if not banco else "2.08","Patrimônio Líquido Consolidado",pl*k),
                LB(cn,ref,ver,nome,"PENÚLTIMO","2025-12-31","2.03","Patrimônio Líquido Consolidado",1)]
    ref="2025-12-31"
    dre25+=[L(cn,ref,1,nome,"ÚLTIMO","2025-01-01","2025-12-31","3.11","Lucro/Prejuízo Consolidado do Período",l[2])]
    if r:
        dre25+=[L(cn,ref,1,nome,"ÚLTIMO","2025-01-01","2025-12-31","3.01","Receita de Venda de Bens e/ou Serviços",r[2]),L(cn,ref,1,nome,"ÚLTIMO","2025-01-01","2025-12-31","3.05","Resultado Antes do Resultado Financeiro e dos Tributos",e[2])]
        dfc25+=[L(cn,ref,1,nome,"ÚLTIMO","2025-01-01","2025-12-31","6.01.01.02","Depreciação e amortização",d[2])]
zipa("itr_cia_aberta_2026.zip",{"itr_cia_aberta_DRE_con_2026.csv":"\n".join(dre26),"itr_cia_aberta_BPA_con_2026.csv":"\n".join(bpa26),"itr_cia_aberta_BPP_con_2026.csv":"\n".join(bpp26),"itr_cia_aberta_DFC_MI_con_2026.csv":"\n".join(dfc26)})
zipa("dfp_cia_aberta_2025.zip",{"dfp_cia_aberta_DRE_con_2025.csv":"\n".join(dre25),"dfp_cia_aberta_DFC_MI_con_2025.csv":"\n".join(dfc25),"dfp_cia_aberta_BPA_con_2025.csv":HB,"dfp_cia_aberta_BPP_con_2025.csv":HB})
fca="CNPJ_Companhia;Data_Referencia;Versao;ID_Documento;Valor_Mobiliario;Sigla_Classe_Acao_Preferencial;Classe_Acao_Preferencial;Codigo_Negociacao;Composicao_BDR_Unit;Mercado\n"
fca+="11.111.111/0001-11;2026-01-01;1;1;Ações Ordinárias;;;VBBR3;;Bolsa\n22.222.222/0001-22;2026-01-01;1;1;Ações Preferenciais;PN;;ITUB4;;Bolsa\n22.222.222/0001-22;2026-01-01;1;1;Ações Ordinárias;;;ITUB3;;Bolsa\n33.333.333/0001-33;2026-01-01;1;1;Ações Ordinárias;;;MGLU3;;Bolsa\n"
zipa("fca_cia_aberta_2026.zip",{"fca_cia_aberta_valor_mobiliario_2026.csv":fca})
ipe="CNPJ_Companhia;Nome_Companhia;Codigo_CVM;Data_Referencia;Categoria;Tipo;Especie;Assunto;Data_Entrega;Tipo_Apresentacao;Protocolo_Entrega;Versao;Link_Download\n"
ipe+="11.111.111/0001-11;VIBRA;1;2026-11-20;Fato Relevante;;;Aquisição de participação;2026-11-21;AP;1;1;https://www.rad.cvm.gov.br/x1\n"
ipe+="11.111.111/0001-11;VIBRA;1;2026-11-10;Aviso aos Acionistas;;;Pagamento de JCP;2026-11-10;AP;2;1;https://www.rad.cvm.gov.br/x2\n"
ipe+="11.111.111/0001-11;VIBRA;1;2026-11-10;Assembleia;;;Edital;2026-11-10;AP;3;1;https://www.rad.cvm.gov.br/x3\n"
zipa("ipe_cia_aberta_2026.zip",{"ipe_cia_aberta_2026.csv":ipe})
print("ok")
