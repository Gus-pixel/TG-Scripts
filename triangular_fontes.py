"""
TRIANGULAÇÃO CAGED × STACK OVERFLOW SURVEY – TI BRASIL (2023–2025)
Pergunta 3: a remuneração declarada no Survey é compatível com os salários formais
do CAGED? Quais fatores explicam a divergência?

Entradas (geradas pelos scripts anteriores):
  saida/caged_ti_microdados.parquet
  saida/survey/survey_br.parquet

Colab: %run triangular_fontes.py

Saídas em saida/triangulacao/:
  triangulacao.xlsx          comparações, decomposição da diferença e regressão
  fig_decomposicao.png       de quanto a diferença cai a cada ajuste
  fig_idade.png              medianas das duas fontes por faixa etária
"""

from pathlib import Path

import numpy as np
import pandas as pd

ARQ_CAGED = Path("saida") / "caged_ti_microdados.parquet"
ARQ_SURVEY = Path("saida") / "survey" / "survey_br.parquet"
PASTA_SAIDA = Path("saida") / "triangulacao"

N_MINIMO = 30          # células com menos observações são marcadas como "n pequeno"
COR_CAGED = "#000000"  # preto (legível em impressão P&B)
COR_SURVEY = "#666666" # cinza

FAIXAS_IDADE = [17, 24, 34, 44, 54, 64, 200]
ROTULOS_IDADE = ["18–24", "25–34", "35–44", "45–54", "55–64", "65+"]

# Escolaridade em 4 níveis comuns às duas fontes
ESCOL_CAGED = {
    "analfabeto": "Até médio", "até 5ª incompleto": "Até médio",
    "5ª completo fundamental": "Até médio", "6ª a 9ª fundamental": "Até médio",
    "fundamental completo": "Até médio", "médio incompleto": "Até médio",
    "médio completo": "Até médio", "superior incompleto": "Superior incompleto",
    "superior completo": "Superior completo", "pós-graduação completa": "Pós-graduação",
    "mestrado": "Pós-graduação", "doutorado": "Pós-graduação",
}
ESCOL_SURVEY = {
    "Fundamental": "Até médio", "Médio": "Até médio",
    "Superior incompleto": "Superior incompleto",
    "Tecnólogo": "Superior completo", "Superior completo": "Superior completo",
    "Mestrado/MBA": "Pós-graduação", "Doutorado/profissional": "Pós-graduação",
}
ORDEM_ESCOL = ["Até médio", "Superior incompleto", "Superior completo", "Pós-graduação"]


# ------------------------------------------------------------------
def mediana_ponderada(valores, pesos=None):
    v = np.asarray(valores, dtype=float)
    if pesos is None:
        return float(np.median(v)) if len(v) else np.nan
    w = np.asarray(pesos, dtype=float)
    ok = ~np.isnan(v) & (w > 0)
    v, w = v[ok], w[ok]
    if not len(v):
        return np.nan
    ordem = np.argsort(v)
    v, w = v[ordem], w[ordem]
    acum = np.cumsum(w)
    return float(v[np.searchsorted(acum, acum[-1] / 2)])


def pesos_reponderacao(caged, survey, celulas):
    """Peso de cada linha do CAGED para reproduzir a composição do Survey nas células."""
    p_s = survey.groupby(celulas, observed=True).size() / len(survey)
    p_c = caged.groupby(celulas, observed=True).size() / len(caged)
    razao = (p_s / p_c).dropna()
    chave = pd.MultiIndex.from_frame(caged[celulas]) if len(celulas) > 1 else caged[celulas[0]]
    return pd.Series(razao.reindex(chave).to_numpy(), index=caged.index).fillna(0)


def carregar():
    if not ARQ_CAGED.exists() or not ARQ_SURVEY.exists():
        raise SystemExit("Rode antes montar_base_caged.py e montar_base_survey.py nesta pasta.")

    c = pd.read_parquet(ARQ_CAGED)
    for col in ["horas_contratuais", "indicador_trabalho_intermitente", "indicador_trabalho_parcial"]:
        c[col] = pd.to_numeric(c[col], errors="coerce")
    c = c[
        c["admissao_valida"] & ~c["salario_outlier"]
        & (c["horas_contratuais"] >= 40)
        & (c["indicador_trabalho_intermitente"].fillna(0) == 0)
        & (c["indicador_trabalho_parcial"].fillna(0) == 0)
    ].copy()
    caged = pd.DataFrame({
        "fonte": "CAGED",
        "ano": c["ano_mov"].astype(int),
        "salario": c["salario_real"],
        "familia": c["familia_cbo_nome"],
        "idade": pd.cut(c["idade"].astype(float), FAIXAS_IDADE, labels=ROTULOS_IDADE),
        "escolaridade": c["escolaridade"].str.lower().map(ESCOL_CAGED),
    })

    s = pd.read_parquet(ARQ_SURVEY)
    s = s[s["dev_profissional"] & s["rem_valida"] & ~s["rem_outlier"] & ~s["rem_suspeita_mensal"]]
    survey = pd.DataFrame({
        "fonte": "Survey",
        "ano": s["ano"].astype(int),
        "salario": s["rem_mensal_real"],
        "familia": s["familia_cbo"],
        "idade": pd.Categorical(s["idade"].where(s["idade"].isin(ROTULOS_IDADE)),
                                categories=ROTULOS_IDADE),
        "escolaridade": s["escolaridade"].map(ESCOL_SURVEY),
        "vinculo": s["vinculo"],
        "moeda_estrangeira": s["recebe_moeda_estrangeira"],
    })
    return caged, survey


# ------------------------------------------------------------------
def comparar(caged, survey_comp, por):
    def agg(df, prefixo):
        g = df.groupby(por, observed=True)["salario"]
        return pd.DataFrame({f"n_{prefixo}": g.size(), f"mediana_{prefixo}": g.median()})
    t = agg(caged, "caged").join(agg(survey_comp, "survey"), how="outer")
    t["razao_survey_caged"] = (t["mediana_survey"] / t["mediana_caged"]).round(2)
    t["n_pequeno"] = t["n_survey"].fillna(0) < N_MINIMO
    return t.round({"mediana_caged": 0, "mediana_survey": 0}).reset_index()


def decompor(caged, survey):
    """Cada passo remove um fator e mostra quanto a diferença Survey/CAGED encolhe."""
    s_brl = survey[~survey["moeda_estrangeira"]]
    s_emp = s_brl[s_brl["vinculo"] == "Empregado"]
    celulas = ["familia", "idade", "escolaridade"]
    s_ok = s_emp.dropna(subset=celulas)
    c_ok = caged.dropna(subset=celulas)

    linhas = []
    for ano in sorted(caged["ano"].unique()) + ["2023–2025"]:
        filtro = (lambda d: d) if ano == "2023–2025" else (lambda d, a=ano: d[d["ano"] == a])
        c, cok = filtro(caged), filtro(c_ok)
        s0, s1, s2, s3 = filtro(survey), filtro(s_brl), filtro(s_emp), filtro(s_ok)
        med_c = c["salario"].median()

        passos = [
            ("1. Survey: todos os devs profissionais", s0["salario"].median(), len(s0)),
            ("2. − quem recebe em moeda estrangeira", s1["salario"].median(), len(s1)),
            ("3. − PJ, empregado + PJ e meio período", s2["salario"].median(), len(s2)),
            ("4. − sem família CBO, idade ou escolaridade", s3["salario"].median(), len(s3)),
        ]
        alvo = s3["salario"].median()
        for rotulo, cel in [("5. CAGED reponderado: família", ["familia"]),
                            ("6. CAGED reponderado: + idade", ["familia", "idade"]),
                            ("7. CAGED reponderado: + escolaridade", celulas)]:
            w = pesos_reponderacao(cok, s3, cel)
            med_rep = mediana_ponderada(cok["salario"], w)
            passos.append((rotulo, med_rep, len(cok)))

        for i, (rotulo, valor, n) in enumerate(passos):
            ref = med_c if i < 4 else valor
            comparado = valor if i < 4 else alvo
            linhas.append({
                "periodo": str(ano), "passo": rotulo, "n": n,
                "mediana_survey": round(comparado, 0),
                "mediana_caged": round(ref, 0),
                "razao_survey_caged": round(comparado / ref, 2),
            })

    d = pd.DataFrame(linhas)
    # Quanto da diferença inicial (em R$) cada passo explicou
    out = []
    for periodo, g in d.groupby("periodo", sort=False):
        g = g.copy()
        g["diferenca_rs"] = g["mediana_survey"] - g["mediana_caged"]
        inicial = g["diferenca_rs"].iloc[0]
        g["explicado_no_passo_rs"] = (-g["diferenca_rs"].diff()).fillna(0)
        g["explicado_no_passo_%"] = (g["explicado_no_passo_rs"] / inicial * 100).round(1)
        g["diferenca_restante_%"] = (g["diferenca_rs"] / inicial * 100).round(1)
        out.append(g)
    return pd.concat(out, ignore_index=True)


def regressao(caged, survey_comp):
    """log(salário) ~ fonte + ano + família + idade + escolaridade (MQO, erros robustos)."""
    try:
        import statsmodels.formula.api as smf
    except ImportError:
        print("  statsmodels não instalado; regressão pulada (pip install statsmodels)")
        return pd.DataFrame()
    dados = pd.concat([caged, survey_comp[caged.columns]], ignore_index=True)
    dados = dados.dropna(subset=["familia", "idade", "escolaridade"])
    dados["log_sal"] = np.log(dados["salario"])
    dados["survey"] = (dados["fonte"] == "Survey").astype(int)
    dados["idade"] = dados["idade"].astype(str)

    modelos = {
        "M1 sem controles": "log_sal ~ survey + C(ano)",
        "M2 + família": "log_sal ~ survey + C(ano) + C(familia)",
        "M3 + idade e escolaridade": "log_sal ~ survey + C(ano) + C(familia) + C(idade) + C(escolaridade)",
    }
    linhas = []
    for nome, formula in modelos.items():
        m = smf.ols(formula, data=dados).fit(cov_type="HC1")
        b, ep = m.params["survey"], m.bse["survey"]
        linhas.append({
            "modelo": nome, "coef_survey": round(b, 4), "erro_padrao": round(ep, 4),
            "p_valor": round(m.pvalues["survey"], 4),
            "diferenca_%": round((np.exp(b) - 1) * 100, 1),
            "ic95_inf_%": round((np.exp(b - 1.96 * ep) - 1) * 100, 1),
            "ic95_sup_%": round((np.exp(b + 1.96 * ep) - 1) * 100, 1),
            "r2": round(m.rsquared, 3), "n": int(m.nobs),
        })
    return pd.DataFrame(linhas)


# ------------------------------------------------------------------
def graficos(decomp, por_idade):
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        return []
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.edgecolor": "#8a8984",
                         "axes.labelcolor": "#52514e", "xtick.color": "#52514e",
                         "ytick.color": "#52514e"})
    salvos = []

    # 1) Decomposição (período agregado): razão Survey/CAGED a cada passo
    d = decomp[decomp["periodo"] == "2023–2025"]
    fig, ax = plt.subplots(figsize=(9, 4.2))
    y = np.arange(len(d))[::-1]
    ax.barh(y, d["razao_survey_caged"], color=["#5a5a5a"] * 4 + ["#a8a8a8"] * 3, edgecolor="black", linewidth=0.6, height=0.55)
    ax.axvline(1, color="#52514e", lw=1, ls="--")
    ax.text(1.02, y[0] + 0.45, "fontes iguais", color="#52514e", fontsize=8)
    for yi, r in zip(y, d["razao_survey_caged"]):
        ax.text(r + 0.04, yi, f"{r:.2f}×".replace(".", ","), va="center", color="#0b0b0b", fontsize=9)
    ax.set_yticks(y, d["passo"])
    ax.set_xlabel("Mediana do Survey ÷ mediana do CAGED")
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:.1f}".replace(".", ","))
    ax.grid(axis="x", color="#e4e3df", lw=0.8)
    ax.set_axisbelow(True)
    fig.tight_layout()
    caminho = PASTA_SAIDA / "fig_decomposicao.png"
    fig.savefig(caminho, dpi=200)
    plt.close(fig)
    salvos.append(caminho)

    # 2) Medianas por faixa etária, agregando os três anos
    t = por_idade.dropna(subset=["mediana_caged", "mediana_survey"])
    t = t[t["n_survey"] >= 10].reset_index(drop=True)   # faixas quase vazias ficam só na tabela
    fig, ax = plt.subplots(figsize=(8, 4.2))
    x = np.arange(len(t))
    for col, cor, nome, marca in [("mediana_caged", COR_CAGED, "CAGED (admissão, CLT)", "o"),
                                  ("mediana_survey", COR_SURVEY, "Survey (empregados, BRL)", "s")]:
        ax.plot(x, t[col], color=cor, lw=2, marker=marca, ms=8, label=nome,
                ls="-" if col == "mediana_caged" else "--",
                markerfacecolor=cor if col == "mediana_caged" else "white")
        ax.text(x[-1] + 0.12, t[col].iloc[-1], nome.split(" ")[0], color="#0b0b0b",
                va="center", fontsize=9)
    for xi, n, pequeno in zip(x, t["n_survey"], t["n_pequeno"]):
        if pequeno:
            ax.text(xi, t["mediana_survey"].iloc[xi] * 1.06, f"n={int(n)}", ha="center",
                    fontsize=8, color="#52514e")
    ax.set_xticks(x, t["idade"])
    ax.set_xlim(-0.3, len(t) - 0.3)
    ax.set_ylabel("Mediana mensal (R$ de dez/2025)")
    ax.set_ylim(0, None)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v/1000:g} mil".replace(".", ","))
    ax.grid(axis="y", color="#e4e3df", lw=0.8)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="upper left")
    fig.tight_layout()
    caminho = PASTA_SAIDA / "fig_idade.png"
    fig.savefig(caminho, dpi=200)
    plt.close(fig)
    salvos.append(caminho)
    return salvos


NOTAS = [
    ("CAGED", "Admissões válidas (MOV + FOR), sem outliers, jornada ≥ 40h, sem intermitente/parcial. "
              "Salário real de admissão em R$ de dez/2025."),
    ("Survey – recorte comparável", "Devs profissionais, vínculo 'Empregado', remuneração em BRL, "
              "sem outliers nem suspeita de valor mensal. Remuneração anual ÷ 13,33, em R$ de dez/2025."),
    ("Idade", "Faixas do Survey aplicadas à idade do CAGED; menores de 18 excluídos."),
    ("Escolaridade", "Quatro níveis comuns: até médio, superior incompleto, superior completo "
                     "(inclui tecnólogo), pós-graduação (inclui mestrado e doutorado)."),
    ("Reponderação", "Passos 5–7 dão a cada admissão do CAGED um peso para que a distribuição de "
                     "família CBO × idade × escolaridade fique igual à do Survey; compara-se então a "
                     "mediana ponderada do CAGED com a do Survey (passo 4)."),
    ("Diferença restante", "O que sobra após o passo 7 não é explicado pelas variáveis observadas: "
                           "salário de admissão × salário atual, autosseleção dos respondentes, "
                           "benefícios declarados, erro de declaração."),
    ("Regressão", "MQO com log do salário; coef_survey é a diferença média entre as fontes "
                  "controlando pelas variáveis do modelo. diferenca_% = exp(coef) − 1. Erros robustos (HC1)."),
    ("n pequeno", f"Células com menos de {N_MINIMO} respondentes do Survey: interpretar com cautela."),
]


def main():
    PASTA_SAIDA.mkdir(parents=True, exist_ok=True)
    print("Carregando bases...")
    caged, survey = carregar()
    survey_comp = survey[~survey["moeda_estrangeira"] & (survey["vinculo"] == "Empregado")]
    print(f"  CAGED: {len(caged):,} admissões comparáveis | Survey: {len(survey_comp):,} "
          f"respondentes comparáveis ({len(survey):,} com remuneração válida)")

    print("Comparando e decompondo...")
    tabelas = {
        "comparacao_ano": comparar(caged, survey_comp, ["ano"]),
        "por_familia": comparar(caged, survey_comp, ["ano", "familia"]),
        "por_idade_ano": comparar(caged, survey_comp, ["ano", "idade"]),
        "por_idade": comparar(caged, survey_comp, ["idade"]),
        "por_escolaridade": comparar(caged, survey_comp, ["escolaridade"]),
        "decomposicao": decompor(caged, survey),
    }
    tabelas["por_escolaridade"] = (tabelas["por_escolaridade"]
                                   .set_index("escolaridade").reindex(ORDEM_ESCOL).reset_index())
    print("Estimando regressão...")
    tabelas["regressao"] = regressao(caged, survey_comp)
    tabelas["notas"] = pd.DataFrame(NOTAS, columns=["item", "descricao"])

    with pd.ExcelWriter(PASTA_SAIDA / "triangulacao.xlsx") as excel:
        for nome, t in tabelas.items():
            if not t.empty:
                t.to_excel(excel, sheet_name=nome[:31], index=False)
    figuras = graficos(tabelas["decomposicao"], tabelas["por_idade"])

    print("\nPronto! Arquivos em saida/triangulacao/:")
    print(f"  triangulacao.xlsx  ({sum(not t.empty for t in tabelas.values())} abas)")
    for f in figuras:
        print(f"  {f.name}")

    print("\nComparação por ano (medianas mensais, R$ de dez/2025):")
    print(tabelas["comparacao_ano"].to_string(index=False))
    print("\nDecomposição da diferença (2023–2025):")
    d = tabelas["decomposicao"]
    print(d[d["periodo"] == "2023–2025"][["passo", "mediana_survey", "mediana_caged",
                                          "razao_survey_caged", "diferenca_restante_%"]]
          .to_string(index=False))
    if not tabelas["regressao"].empty:
        print("\nRegressão (diferença % Survey vs CAGED):")
        print(tabelas["regressao"][["modelo", "diferenca_%", "ic95_inf_%", "ic95_sup_%", "n"]]
              .to_string(index=False))


if __name__ == "__main__":
    main()
