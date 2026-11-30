"""
TESTES DE SENSIBILIDADE E COMPARAÇÕES COMPLEMENTARES – TI BRASIL (2023–2025)
Seção 3.3.4 do TG e intervalos de confiança citados no Capítulo III.

Entradas (geradas pelos scripts anteriores):
  saida/caged_ti_microdados.parquet
  saida/survey/survey_br.parquet
  saida/survey/survey_br_tecnologias.parquet

Colab: %run sensibilidade.py   (depois de triangular_fontes.py, na mesma pasta)

Saídas em saida/sensibilidade/:
  sensibilidade.xlsx   uma aba por análise:
    cenarios            Tabela 8 (divisor, câmbio, cortes de valores extremos)
    mapeamentos_devtype_cbo  Tabela 9 (tabelas alternativas de correspondência DevType → CBO)
    ic_razao            intervalos de confiança (bootstrap) das razões do recorte comparável
    ic_decomposicao     intervalos de confiança da razão final e da parcela explicada
    celulas_vazias      células da reponderação sem respondentes do Survey
    amostra_regressao   contagens do fluxograma da amostra (Figura 1)
    desligamentos       salário dos desligamentos do CAGED × Survey
    ocupacao_6dig       comparação restrita às ocupações de desenvolvimento (CBO de 6 dígitos)
    composicao_ganho    ganho real 2023–2025 com a composição de 2023
    tecnologias_ic      diferença 2023–2025 no uso de tecnologias, com IC de 95%
    modalidade_original categorias originais de modalidade de trabalho
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))  # encontra triangular_fontes.py
import triangular_fontes as T  # noqa: E402

ARQ_CAGED = Path("saida") / "caged_ti_microdados.parquet"
ARQ_SURVEY = Path("saida") / "survey" / "survey_br.parquet"
ARQ_TEC = Path("saida") / "survey" / "survey_br_tecnologias.parquet"
PASTA_SAIDA = Path("saida") / "sensibilidade"

SEMENTE = 42
N_BOOT_RAZAO = 1000      # reamostragens para as razões do recorte comparável
N_BOOT_DECOMP = 500      # reamostragens para a decomposição (mais lenta)

# Câmbio oficial: média mensal da PTAX (Banco Central) no mês de coleta de cada edição
PTAX = {2023: 4.9822, 2024: 5.3884, 2025: 5.5465}

# Ocupações de desenvolvimento de software na CBO 2002 (6 dígitos)
OCUPACOES_DEV = {
    "212405": "Analista de desenvolvimento de sistemas",
    "212430": "Analista de testes de tecnologia da informação",
    "212205": "Engenheiro de aplicativos em computação",
    "317105": "Programador de internet",
    "317110": "Programador de sistemas de informação",
    "317120": "Programador de multimídia",
}

CELULAS = ["familia", "idade", "escolaridade"]
ANOS = [2023, 2024, 2025]
rng = np.random.default_rng(SEMENTE)


# ------------------------------------------------------------------
# Bases com parâmetros ajustáveis
# ------------------------------------------------------------------
def ler_caged() -> pd.DataFrame:
    b = pd.read_parquet(ARQ_CAGED)
    for c in ["horas_contratuais", "indicador_trabalho_intermitente",
              "indicador_trabalho_parcial", "salario_mensal", "idade", "tipo_movimentacao"]:
        b[c] = pd.to_numeric(b[c], errors="coerce")
    return b


def integral(df: pd.DataFrame) -> pd.Series:
    return ((df["horas_contratuais"] >= 40)
            & (df["indicador_trabalho_intermitente"].fillna(0) == 0)
            & (df["indicador_trabalho_parcial"].fillna(0) == 0))


def caged_comparavel(b: pd.DataFrame, p_inf=0.005, p_sup=0.995) -> pd.DataFrame:
    """Admissões comparáveis com percentis de corte ajustáveis (padrão = montar_base_caged.py)."""
    adm = b[b["admissao_valida"]]
    lim = adm.groupby("ano_mov")["salario_real"].quantile([p_inf, p_sup]).unstack()
    c = adm[integral(adm)]
    c = c[(c["salario_real"] >= c["ano_mov"].map(lim[p_inf]))
          & (c["salario_real"] <= c["ano_mov"].map(lim[p_sup]))]
    return pd.DataFrame({
        "fonte": "CAGED", "ano": c["ano_mov"].astype(int), "salario": c["salario_real"],
        "familia": c["familia_cbo_nome"],
        "idade": pd.cut(c["idade"].astype(float), T.FAIXAS_IDADE, labels=T.ROTULOS_IDADE),
        "escolaridade": c["escolaridade"].str.lower().map(T.ESCOL_CAGED),
        "cbo6": c["cbo_2002"].astype(str), "regiao": c["regiao"],
    })


def survey_tratado(s: pd.DataFrame, divisor=13.33, taxa=None, p_inf=0.01, p_sup=0.99,
                   excluir_suspeita_mensal=True) -> pd.DataFrame:
    """Refaz a conversão e o corte da remuneração do Survey com parâmetros alternativos."""
    h = s.copy()
    if taxa is not None:
        est = h["recebe_moeda_estrangeira"]
        h.loc[est, "rem_anual_brl"] = h.loc[est, "rem_anual_usd"] * h.loc[est, "ano"].map(taxa)
    h["rem_outlier"] = False
    for _, g in h[h["rem_valida"]].groupby("ano"):
        lo, hi = g["rem_anual_brl"].quantile([p_inf, p_sup])
        h.loc[g.index[(g["rem_anual_brl"] < lo) | (g["rem_anual_brl"] > hi)], "rem_outlier"] = True
    manter = h["dev_profissional"] & h["rem_valida"] & ~h["rem_outlier"]
    if excluir_suspeita_mensal:
        manter &= ~h["rem_suspeita_mensal"]
    h = h[manter]
    return pd.DataFrame({
        "fonte": "Survey", "ano": h["ano"].astype(int),
        "salario": h["rem_anual_brl"] / divisor * h["fator_deflacao"],
        "familia": h["familia_cbo"],
        "idade": pd.Categorical(h["idade"].where(h["idade"].isin(T.ROTULOS_IDADE)),
                                categories=T.ROTULOS_IDADE),
        "escolaridade": h["escolaridade"].map(T.ESCOL_SURVEY),
        "vinculo": h["vinculo"], "moeda_estrangeira": h["recebe_moeda_estrangeira"],
        "devtype": h["devtype"],
    })


def recorte(sv: pd.DataFrame) -> pd.DataFrame:
    return sv[~sv["moeda_estrangeira"] & (sv["vinculo"] == "Empregado")]


def mediana_ponderada_ordenada(sal_ordenado, pesos_ordenados):
    acum = np.cumsum(pesos_ordenados)
    return sal_ordenado[np.searchsorted(acum, acum[-1] / 2)]


def pesos(base, alvo, cols):
    p_a = alvo.groupby(cols, observed=True).size() / len(alvo)
    p_b = base.groupby(cols, observed=True).size() / len(base)
    chave = pd.MultiIndex.from_frame(base[cols]) if len(cols) > 1 else base[cols[0]]
    return pd.Series((p_a / p_b).reindex(chave).to_numpy(), index=base.index).fillna(0).to_numpy()


# ------------------------------------------------------------------
# Análises
# ------------------------------------------------------------------
def cenario(nome, cg, sv):
    cols_cg = ["fonte", "ano", "salario", "familia", "idade", "escolaridade"]
    sc = recorte(sv)
    d = T.decompor(cg[cols_cg], sv.drop(columns="devtype"))
    d = d[d["periodo"] == "2023–2025"]
    r = T.regressao(cg[cols_cg], sc.drop(columns="devtype")[cols_cg + ["vinculo", "moeda_estrangeira"]])
    linha = {"cenario": nome}
    for a in ANOS:
        linha[f"razao_{a}"] = round(sc.loc[sc.ano == a, "salario"].median()
                                    / cg.loc[cg.ano == a, "salario"].median(), 2)
    linha["razao_recorte_agregado"] = round(sc["salario"].median() / cg["salario"].median(), 2)
    linha["razao_passo1"] = d["razao_survey_caged"].iloc[0]
    linha["razao_apos_reponderacao"] = d["razao_survey_caged"].iloc[-1]
    linha["diferenca_restante_%"] = d["diferenca_restante_%"].iloc[-1]
    if not r.empty:
        linha["mqo_M3_%"] = r["diferenca_%"].iloc[-1]
        linha["n_regressao"] = int(r["n"].iloc[-1])
    print(f"  {nome}: razão {linha['razao_recorte_agregado']} | reponderada "
          f"{linha['razao_apos_reponderacao']} | M3 {linha.get('mqo_M3_%')}")
    return linha


def ic_razoes(cg, sc):
    linhas = []
    for periodo in ANOS + ["agregado"]:
        s = sc if periodo == "agregado" else sc[sc.ano == periodo]
        c = cg if periodo == "agregado" else cg[cg.ano == periodo]
        vs, vc = s["salario"].to_numpy(), c["salario"].to_numpy()
        med_c = np.median(vc)
        sims = []
        for i in range(N_BOOT_RAZAO):
            # O CAGED tem centenas de milhares de linhas: sua mediana quase não varia,
            # então é reamostrado só nas 200 primeiras iterações para poupar tempo.
            mc = np.median(rng.choice(vc, len(vc))) if i < 200 else med_c
            sims.append(np.median(rng.choice(vs, len(vs))) / mc)
        linhas.append({"periodo": str(periodo), "razao": round(np.median(vs) / med_c, 2),
                       "ic95_inf": round(np.percentile(sims, 2.5), 2),
                       "ic95_sup": round(np.percentile(sims, 97.5), 2), "n_survey": len(vs)})
    return pd.DataFrame(linhas)


def ic_decomposicao(cg, sv):
    """Bootstrap das respostas do Survey (CAGED fixo) para a razão final e a parcela explicada."""
    cok = cg.dropna(subset=CELULAS).sort_values("salario").reset_index(drop=True)
    sal = cok["salario"].to_numpy()
    chave = pd.MultiIndex.from_frame(cok[CELULAS].astype(str))
    p_c = cok.groupby([cok[c].astype(str) for c in CELULAS]).size() / len(cok)
    med_c = cg["salario"].median()
    s0 = sv
    s3 = recorte(sv).dropna(subset=CELULAS)
    razoes, explicado = [], []
    for _ in range(N_BOOT_DECOMP):
        b0 = s0.iloc[rng.integers(0, len(s0), len(s0))]
        b3 = s3.iloc[rng.integers(0, len(s3), len(s3))]
        p_s = b3.groupby([b3[c].astype(str) for c in CELULAS]).size() / len(b3)
        w = (p_s / p_c).reindex(chave).fillna(0).to_numpy()
        cw = mediana_ponderada_ordenada(sal, w)
        s_ini, s_fim = b0["salario"].median(), b3["salario"].median()
        razoes.append(s_fim / cw)
        explicado.append(1 - (s_fim - cw) / (s_ini - med_c))
    return pd.DataFrame([
        {"medida": "razão após reponderação", "ic95_inf": round(np.percentile(razoes, 2.5), 2),
         "ic95_sup": round(np.percentile(razoes, 97.5), 2)},
        {"medida": "parcela explicada (%)", "ic95_inf": round(100 * np.percentile(explicado, 2.5), 1),
         "ic95_sup": round(100 * np.percentile(explicado, 97.5), 1)},
    ])


def celulas_vazias(cg, sv):
    s3 = recorte(sv).dropna(subset=CELULAS)
    cok = cg.dropna(subset=CELULAS)
    linhas = []
    for cols in [["familia"], ["familia", "idade"], CELULAS]:
        j = pd.concat([cok.groupby(cols, observed=True).size().rename("caged"),
                       s3.groupby(cols, observed=True).size().rename("survey")], axis=1).fillna(0)
        vazias = j[(j.caged > 0) & (j.survey == 0)]
        linhas.append({"celulas": " × ".join(cols), "celulas_caged": int((j.caged > 0).sum()),
                       "sem_survey": len(vazias),
                       "admissoes_com_peso_zero_%": round(100 * vazias.caged.sum() / j.caged.sum(), 1),
                       "celulas_survey_n_menor_5": int(((j.survey > 0) & (j.survey < 5)).sum())})
    return pd.DataFrame(linhas)


def amostra_regressao(b, s, cg, sv):
    sc = recorte(sv)
    return pd.DataFrame([
        ("CAGED", "linhas extraídas (MOV, FOR e EXC)", len(b)),
        ("CAGED", "linhas de admissão com salário (MOV e FOR)", int(b["admissao_valida"].sum())),
        ("CAGED", "admissões comparáveis", len(cg)),
        ("CAGED", "com família, idade e escolaridade", len(cg.dropna(subset=CELULAS))),
        ("Survey", "respondentes no Brasil", len(s)),
        ("Survey", "desenvolvedores profissionais", int(s["dev_profissional"].sum())),
        ("Survey", "com remuneração válida", len(sv)),
        ("Survey", "recorte comparável", len(sc)),
        ("Survey", "sem família CBO", int(sc["familia"].isna().sum())),
        ("Survey", "sem escolaridade", int(sc["escolaridade"].isna().sum())),
        ("Survey", "sem idade", int(sc["idade"].isna().sum())),
        ("Survey", "com família, idade e escolaridade", len(sc.dropna(subset=CELULAS))),
    ], columns=["fonte", "etapa", "n"])


def desligamentos(b, sc):
    d = b[b["origem"].isin(["MOV", "FOR"]) & (b["saldo_movimentacao"] == -1)
          & integral(b) & (b["salario_mensal"] > 0)].copy()
    lim = d.groupby("ano_mov")["salario_real"].quantile([0.005, 0.995]).unstack()
    d = d[(d["salario_real"] >= d["ano_mov"].map(lim[0.005]))
          & (d["salario_real"] <= d["ano_mov"].map(lim[0.995]))]
    linhas = []
    for periodo in ANOS + ["agregado"]:
        dd = d if periodo == "agregado" else d[d.ano_mov == periodo]
        ss = sc if periodo == "agregado" else sc[sc.ano == periodo]
        linhas.append({"periodo": str(periodo), "n_desligamentos": len(dd),
                       "mediana_desligamento": round(dd["salario_real"].median()),
                       "mediana_survey": round(ss["salario"].median()),
                       "razao_survey_desligamento": round(ss["salario"].median() / dd["salario_real"].median(), 2)})
    return pd.DataFrame(linhas)


def ocupacao_6dig(cg, sc):
    cdev = cg[cg["cbo6"].isin(OCUPACOES_DEV)]
    sdev = sc[sc["devtype"].fillna("").str.startswith("Developer,")]
    linhas = []
    for cod, nome in OCUPACOES_DEV.items():
        g = cg[cg.cbo6 == cod]
        linhas.append({"grupo": f"{cod} {nome}", "n_caged": len(g), "mediana_caged": round(g["salario"].median())})
    for periodo in ANOS + ["agregado"]:
        c = cdev if periodo == "agregado" else cdev[cdev.ano == periodo]
        s = sdev if periodo == "agregado" else sdev[sdev.ano == periodo]
        linhas.append({"grupo": f"Desenvolvimento – {periodo}", "n_caged": len(c), "n_survey": len(s),
                       "mediana_caged": round(c["salario"].median()), "mediana_survey": round(s["salario"].median()),
                       "razao": round(s["salario"].median() / c["salario"].median(), 2)})
    # Reponderação por idade e escolaridade dentro das ocupações de desenvolvimento
    cd = cdev.dropna(subset=["idade", "escolaridade"]).sort_values("salario")
    sd = sdev.dropna(subset=["idade", "escolaridade"])
    w = pesos(cd, sd, ["idade", "escolaridade"])
    cw = mediana_ponderada_ordenada(cd["salario"].to_numpy(), w)
    linhas.append({"grupo": "Desenvolvimento – reponderado por idade e escolaridade",
                   "mediana_caged": round(cw), "mediana_survey": round(sd["salario"].median()),
                   "razao": round(sd["salario"].median() / cw, 2)})
    return pd.DataFrame(linhas)


def composicao_ganho(cg):
    c3, c5 = cg[cg.ano == 2023], cg[cg.ano == 2025]
    linhas = [{"composicao_fixada": "nenhuma (ganho observado)",
               "mediana_2025": round(c5["salario"].median()),
               "ganho_%": round(100 * (c5["salario"].median() / c3["salario"].median() - 1), 1)}]
    for cols in [["familia"], ["familia", "regiao"], ["familia", "regiao", "escolaridade"]]:
        c5o = c5.sort_values("salario")
        w = pesos(c5o, c3, cols)
        m = mediana_ponderada_ordenada(c5o["salario"].to_numpy(), w)
        linhas.append({"composicao_fixada": " × ".join(cols), "mediana_2025": round(m),
                       "ganho_%": round(100 * (m / c3["salario"].median() - 1), 1)})
    return pd.DataFrame(linhas)


def tecnologias_ic(s):
    tec = pd.read_parquet(ARQ_TEC)
    prof = s[s["dev_profissional"]]
    n = prof.groupby("ano").size()
    tp = tec.merge(prof[["ano", "response_id"]], on=["ano", "response_id"])
    usuarios = tp.groupby(["categoria", "tecnologia", "ano"])["response_id"].nunique().unstack(fill_value=0)
    usuarios = usuarios[(usuarios[ANOS] > 0).all(axis=1)]
    p1, p2 = usuarios[2023] / n[2023], usuarios[2025] / n[2025]
    ep = np.sqrt(p1 * (1 - p1) / n[2023] + p2 * (1 - p2) / n[2025])
    t = pd.DataFrame({"uso_2023_%": 100 * p1, "uso_2025_%": 100 * p2, "dif_pp": 100 * (p2 - p1),
                      "ic95_inf_pp": 100 * (p2 - p1 - 1.96 * ep), "ic95_sup_pp": 100 * (p2 - p1 + 1.96 * ep)}).round(1)
    t["significativa"] = (t["ic95_inf_pp"] > 0) | (t["ic95_sup_pp"] < 0)
    return t[t["uso_2025_%"] >= 10].sort_values(["categoria", "uso_2025_%"], ascending=[True, False]).reset_index()


def modalidade_original(s):
    prof = s[s["dev_profissional"] & s["vinculo"].isin(["Empregado", "Empregado + PJ/freelancer", "PJ/freelancer"])]
    return (pd.crosstab(prof["modalidade_original"], prof["ano"], normalize="columns") * 100).round(1).reset_index()


# Tabelas alternativas de correspondência DevType → família CBO (Tabela 9 do TG)
TEC_DEV, GER, ANA = "Técnicos de desenvolvimento de sistemas", "Gerentes de TI", "Analistas de TI"
MAPEAMENTOS_ALTERNATIVOS = {
    "A. Referência (Apêndice B)": {},
    "B. Front-end e mobile → 3171": {"Developer, front-end": TEC_DEV, "Developer, mobile": TEC_DEV},
    "C. Desenvolvedores de aplicação → 3171": {d: TEC_DEV for d in [
        "Developer, front-end", "Developer, mobile", "Developer, desktop or enterprise applications",
        "Developer, embedded applications or devices", "Developer, game or graphics"]},
    "D. Todos os 'Developer' → 3171": "TODOS_DEV",
    "E. Infraestrutura (DevOps, nuvem, SRE) → 2124": {d: ANA for d in [
        "DevOps specialist", "DevOps engineer or professional", "Cloud infrastructure engineer",
        "Engineer, site reliability"]},
    "F. Gestor de engenharia → 2124; gestores de projeto/produto → 1425": {
        "Engineering manager": ANA, "Project manager": GER, "Product manager": GER,
        "Founder, technology or otherwise": GER},
}


def mapeamentos_alternativos(s, cg):
    """Refaz a reponderação e a regressão com cada tabela alternativa de correspondência."""
    cols = ["fonte", "ano", "salario", "familia", "idade", "escolaridade"]
    linhas = []
    for nome, alt in MAPEAMENTOS_ALTERNATIVOS.items():
        h = s.copy()
        if alt == "TODOS_DEV":
            h.loc[h["devtype"].fillna("").str.startswith("Developer,"), "familia_cbo"] = TEC_DEV
        else:
            for devtype, familia in alt.items():
                h.loc[h["devtype"] == devtype, "familia_cbo"] = familia
        sv = survey_tratado(h)
        d = T.decompor(cg[cols], sv.drop(columns="devtype"))
        d = d[d["periodo"] == "2023–2025"]
        r = T.regressao(cg[cols], recorte(sv).drop(columns="devtype")[cols + ["vinculo", "moeda_estrangeira"]])
        cel = celulas_vazias(cg, sv).iloc[-1]
        linhas.append({
            "tabela": nome,
            "razao_apos_reponderacao": d["razao_survey_caged"].iloc[-1],
            "parcela_explicada_%": round(100 - d["diferenca_restante_%"].iloc[-1], 1),
            "mqo_M2_%": r["diferenca_%"].iloc[1] if not r.empty else np.nan,
            "mqo_M3_%": r["diferenca_%"].iloc[2] if not r.empty else np.nan,
            "admissoes_com_peso_zero_%": cel["admissoes_com_peso_zero_%"],
        })
        print(f"  {nome}: razão {linhas[-1]['razao_apos_reponderacao']} | M3 {linhas[-1]['mqo_M3_%']}")
    return pd.DataFrame(linhas)


# ------------------------------------------------------------------
def main():
    PASTA_SAIDA.mkdir(parents=True, exist_ok=True)
    print("Carregando bases...")
    b = ler_caged()
    s = pd.read_parquet(ARQ_SURVEY)
    cg = caged_comparavel(b)
    sv = survey_tratado(s)

    print("Cenários (Tabela 8):")
    cenarios = pd.DataFrame([
        cenario("Referência (divisor 13,33; câmbio implícito)", cg, sv),
        cenario("Divisor 12", cg, survey_tratado(s, divisor=12)),
        cenario("Câmbio oficial (PTAX)", cg, survey_tratado(s, taxa=PTAX)),
        cenario("CAGED com percentis 1 e 99", caged_comparavel(b, 0.01, 0.99), sv),
        cenario("Survey com percentis 0,5 e 99,5", cg, survey_tratado(s, p_inf=0.005, p_sup=0.995)),
        cenario("Survey sem excluir prováveis valores mensais", cg,
                survey_tratado(s, excluir_suspeita_mensal=False)),
        cenario("Cortes idênticos e sem excluir prováveis valores mensais",
                caged_comparavel(b, 0.01, 0.99), survey_tratado(s, excluir_suspeita_mensal=False)),
    ])

    print("Tabelas alternativas de correspondência DevType → CBO (Tabela 9):")
    mapeamentos = mapeamentos_alternativos(s, cg)

    print("Bootstrap, células vazias e comparações complementares...")
    sc = recorte(sv)
    tabelas = {
        "cenarios": cenarios,
        "mapeamentos_devtype_cbo": mapeamentos,
        "ic_razao": ic_razoes(cg, sc),
        "ic_decomposicao": ic_decomposicao(cg, sv),
        "celulas_vazias": celulas_vazias(cg, sv),
        "amostra_regressao": amostra_regressao(b, s, cg, sv),
        "desligamentos": desligamentos(b, sc),
        "ocupacao_6dig": ocupacao_6dig(cg, sc),
        "composicao_ganho": composicao_ganho(cg),
        "tecnologias_ic": tecnologias_ic(s),
        "modalidade_original": modalidade_original(s),
    }
    with pd.ExcelWriter(PASTA_SAIDA / "sensibilidade.xlsx") as excel:
        for nome, t in tabelas.items():
            t.to_excel(excel, sheet_name=nome[:31], index=False)

    print("\nPronto! saida/sensibilidade/sensibilidade.xlsx")
    for nome in ["ic_razao", "ic_decomposicao", "desligamentos", "composicao_ganho"]:
        print(f"\n{nome}:\n{tabelas[nome].to_string(index=False)}")


if __name__ == "__main__":
    main()
