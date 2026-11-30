"""
FIGURAS E TABELAS DO CAPÍTULO III – ANÁLISE E DISCUSSÃO DOS DADOS
Gera, a partir das bases já montadas, as figuras (PNG, 200 dpi) e as tabelas do capítulo.

Entradas:
  saida/caged_ti_microdados.parquet
  saida/survey/survey_br.parquet
  saida/survey/survey_br_tecnologias.parquet

Colab: %run figuras_capitulo3.py
Saídas em saida/capitulo3/: fig*.png e tabelas_capitulo3.xlsx
(as figuras da triangulação continuam em saida/triangulacao/)
"""

from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

PASTA = Path("saida")
SAIDA = PASTA / "capitulo3"

# Tons de cinza: as figuras precisam ser legíveis em impressão preto e branco
AZUL, LARANJA, VERDE = "#000000", "#777777", "#d9d9d9"
TINTA, TINTA2, GRADE = "#0b0b0b", "#52514e", "#e4e3df"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#8a8984", "axes.labelcolor": TINTA2,
    "xtick.color": TINTA2, "ytick.color": TINTA2,
})

ESCOL_4 = {
    "analfabeto": "Até médio", "até 5ª incompleto": "Até médio",
    "5ª completo fundamental": "Até médio", "6ª a 9ª fundamental": "Até médio",
    "fundamental completo": "Até médio", "médio incompleto": "Até médio",
    "médio completo": "Até médio", "superior incompleto": "Superior incompleto",
    "superior completo": "Superior completo", "pós-graduação completa": "Pós-graduação",
    "mestrado": "Pós-graduação", "doutorado": "Pós-graduação",
}
ORDEM_ESCOL = ["Até médio", "Superior incompleto", "Superior completo", "Pós-graduação"]
NOMES_TEC = {"Linguagem": "linguagens", "Banco de dados": "bancos", "Plataforma/nuvem": "nuvem", "Framework web": "frameworks"}
ORDEM_REGIAO = ["Sudeste", "Sul", "Centro-Oeste", "Nordeste", "Norte"]


def mil(v, _=None):
    return "0" if v == 0 else f"{v/1000:g} mil".replace(".", ",")


MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def salvar(fig, nome):
    fig.tight_layout()
    fig.savefig(SAIDA / nome, dpi=200)
    plt.close(fig)
    print(f"  {nome}")


def mediana_por(df, grupo, valor="salario_real", ordem=None):
    t = df.groupby([grupo, "ano_mov"])[valor].median().unstack().round(0)
    t["n_2025"] = df[df["ano_mov"] == 2025].groupby(grupo).size()
    t["variacao_2023_2025_%"] = ((t[2025] / t[2023] - 1) * 100).round(1)
    if ordem:
        t = t.reindex(ordem)
    return t.reset_index()


# ------------------------------------------------------------------
def caged():
    b = pd.read_parquet(PASTA / "caged_ti_microdados.parquet")
    for c in ["horas_contratuais", "indicador_trabalho_intermitente", "indicador_trabalho_parcial"]:
        b[c] = pd.to_numeric(b[c], errors="coerce")
    b["adm"] = (b["saldo_movimentacao"] == 1) * b["sinal"]
    b["desl"] = (b["saldo_movimentacao"] == -1) * b["sinal"]

    comp = b[
        b["admissao_valida"] & ~b["salario_outlier"] & (b["horas_contratuais"] >= 40)
        & (b["indicador_trabalho_intermitente"].fillna(0) == 0)
        & (b["indicador_trabalho_parcial"].fillna(0) == 0)
    ].copy()
    comp["escol_4"] = comp["escolaridade"].str.lower().map(ESCOL_4)

    # Figura 1 – série mensal (dois painéis, mesmo eixo x)
    m = b.groupby("data_mov")[["adm", "desl", "efeito"]].sum()
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(9, 5.6), sharex=True,
                                 gridspec_kw={"height_ratios": [2, 1.2]})
    a1.plot(m.index, m["adm"], color=AZUL, lw=2, label="Admissões")
    a1.plot(m.index, m["desl"], color=LARANJA, lw=2, ls="--", label="Desligamentos")
    a1.text(m.index[-1], m["adm"].iloc[-1], "  Admissões", color=TINTA, va="center", fontsize=9)
    a1.text(m.index[-1], m["desl"].iloc[-1], "  Desligamentos", color=TINTA, va="center", fontsize=9)
    a1.yaxis.set_major_formatter(mil)
    a1.set_ylabel("Movimentações por mês")
    a1.legend(frameon=False, loc="upper left", ncol=2)
    a1.grid(axis="y", color=GRADE, lw=0.8)
    a1.set_axisbelow(True)
    cores = np.where(m["efeito"] >= 0, "#9a9a9a", "black")
    a2.bar(m.index, m["efeito"], width=20, color=cores, edgecolor="black", linewidth=0.4)
    a2.axhline(0, color=TINTA2, lw=0.8)
    for d, v in m["efeito"].items():
        if v < 0 and d.month == 12:
            a2.text(d, v - 250, f"dez/{d.year % 100}", ha="center", va="top", fontsize=8, color=TINTA2)
    a2.yaxis.set_major_formatter(mil)
    a2.set_ylabel("Saldo do mês")
    a2.set_ylim(m["efeito"].min() - 900, m["efeito"].max() + 400)
    a2.grid(axis="y", color=GRADE, lw=0.8)
    a2.set_axisbelow(True)
    import matplotlib.dates as mdates
    a2.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 4, 7, 10]))
    a2.xaxis.set_major_formatter(lambda x, _: (lambda d: f"{MESES[d.month - 1]}/{d.year % 100}")(
        mdates.num2date(x)))
    salvar(fig, "fig1_movimentacao_mensal.png")

    fam = b.groupby(["familia_cbo_nome", "ano_mov"])[["adm", "desl", "efeito"]].sum().unstack()
    fam.columns = [f"{a}_{ano}" for a, ano in fam.columns]
    fam = fam.sort_values("efeito_2025", ascending=False).reset_index()

    deslig = (b[b["saldo_movimentacao"] == -1].groupby("ano_mov")["tipo_movimentacao"]
              .value_counts(normalize=True).unstack().mul(100).round(1))
    deslig = deslig[[c for c in ["31", "40", "43", "90"] if c in deslig]].rename(columns={
        "31": "Sem justa causa", "40": "A pedido", "43": "Término de contrato", "90": "Acordo"})

    return {
        "caged_anual": b.groupby("ano_mov")[["adm", "desl", "efeito"]].sum().reset_index(),
        "caged_familia": fam,
        "caged_tipo_desligamento_%": deslig.reset_index(),
        "caged_sal_ano": comp.groupby("ano_mov")["salario_real"].agg(["size", "median"]).round(0).reset_index(),
        "caged_sal_familia": mediana_por(comp, "familia_cbo_nome"),
        "caged_sal_regiao": mediana_por(comp, "regiao", ordem=ORDEM_REGIAO),
        "caged_sal_escolaridade": mediana_por(comp, "escol_4", ordem=ORDEM_ESCOL),
        "caged_sal_sexo": mediana_por(comp, "sexo_rotulo", ordem=["Homem", "Mulher"]),
    }


# ------------------------------------------------------------------
def survey():
    s = pd.read_parquet(PASTA / "survey" / "survey_br.parquet")
    tec = pd.read_parquet(PASTA / "survey" / "survey_br_tecnologias.parquet")
    prof = s[s["dev_profissional"]]
    anos = sorted(prof["ano"].unique())

    # Figura 2 – modalidade (barras 100% empilhadas, rótulos diretos)
    trab = prof[prof["vinculo"].isin(["Empregado", "Empregado + PJ/freelancer", "PJ/freelancer"])]
    mod = (pd.crosstab(trab["ano"], trab["modalidade"], normalize="index") * 100)[
        ["Remoto", "Híbrido", "Presencial"]]
    fig, ax = plt.subplots(figsize=(8, 3.4))
    esquerda = np.zeros(len(mod))
    for cat, cor, hachura, cor_txt in zip(mod.columns, ["#3a3a3a", "#9a9a9a", "#e6e6e6"],
                                          ["", "//", ".."], ["white", "black", "black"]):
        ax.barh(mod.index.astype(str), mod[cat], left=esquerda, color=cor, height=0.55,
                hatch=hachura, edgecolor="black", linewidth=0.8, label=cat)
        for i, (v, e) in enumerate(zip(mod[cat], esquerda)):
            fundo = None if cor_txt == "white" else dict(facecolor="white", edgecolor="none", pad=1.2)
            ax.text(e + v / 2, i, f"{v:.0f}%", ha="center", va="center", color=cor_txt,
                    fontsize=9, fontweight="bold", bbox=fundo)
        esquerda += mod[cat].to_numpy()
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.18))
    salvar(fig, "fig2_modalidade.png")

    # Figura 3 – linguagens: 2023 × 2025 (gráfico de halteres)
    t = tec[tec["categoria"] == "Linguagem"].merge(prof[["ano", "response_id"]],
                                                   on=["ano", "response_id"])
    uso = (t.groupby(["tecnologia", "ano"]).size().unstack(fill_value=0)
           .div(prof.groupby("ano").size(), axis=1).mul(100))
    uso = uso[(uso[anos] > 0).all(axis=1)]
    top = uso.sort_values(anos[-1], ascending=False).head(12).iloc[::-1]
    fig, ax = plt.subplots(figsize=(8, 5))
    y = np.arange(len(top))
    ax.hlines(y, top[anos[0]], top[anos[-1]], color="#b9b8b2", lw=2)
    ax.scatter(top[anos[0]], y, facecolor="white", edgecolor="black", linewidth=1.5, s=60, zorder=3, label=str(anos[0]))
    ax.scatter(top[anos[-1]], y, color=LARANJA, s=60, zorder=3, label=str(anos[-1]))
    for yi, (a, b2) in enumerate(zip(top[anos[0]], top[anos[-1]])):
        ax.text(max(a, b2) + 1.5, yi, f"{round(b2 - a):+d} p.p.".replace("+0", "0"), va="center", fontsize=8, color=TINTA2)
    ax.set_yticks(y, [t.replace(" (all shells)", "") for t in top.index])
    ax.set_xlabel("% dos desenvolvedores profissionais que usaram a linguagem no ano")
    ax.set_xlim(0, top.to_numpy().max() + 12)
    ax.grid(axis="x", color=GRADE, lw=0.8)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="lower right")
    salvar(fig, "fig3_linguagens.png")

    rem = s[s["dev_profissional"] & s["rem_valida"] & ~s["rem_outlier"] & ~s["rem_suspeita_mensal"]]

    def med(df, g):
        r = df.groupby([g, "ano"], observed=True)["rem_mensal_real"].median().unstack().round(0)
        r["n_total"] = df.groupby(g, observed=True).size()
        return r.reset_index()

    usos = {}
    for cat in tec["categoria"].unique():
        tc = tec[tec["categoria"] == cat].merge(prof[["ano", "response_id"]], on=["ano", "response_id"])
        u = (tc.groupby(["tecnologia", "ano"]).size().unstack(fill_value=0)
             .div(prof.groupby("ano").size(), axis=1).mul(100).round(1))
        u = u[(u[anos] > 0).all(axis=1)]   # só tecnologias listadas nas três edições
        u["variacao_pp"] = (u[anos[-1]] - u[anos[0]]).round(1)
        usos[cat] = u.sort_values(anos[-1], ascending=False).head(10).reset_index()

    return {
        "survey_modalidade_%": mod.round(1).reset_index(),
        "survey_vinculo_%": (pd.crosstab(prof["vinculo"], prof["ano"], normalize="columns")
                             .mul(100).round(1).reset_index()),
        **{"survey_top_" + NOMES_TEC.get(k, k): v for k, v in usos.items()},
        "survey_rem_experiencia": med(rem, "faixa_experiencia"),
        "survey_rem_modalidade": med(rem, "modalidade"),
        "survey_rem_vinculo": med(rem, "vinculo"),
        "survey_rem_moeda": med(rem.assign(moeda=np.where(rem["recebe_moeda_estrangeira"],
                                                          "Estrangeira", "BRL")), "moeda"),
    }


def main():
    SAIDA.mkdir(parents=True, exist_ok=True)
    print("Gerando figuras em saida/capitulo3/:")
    tabelas = {**caged(), **survey()}
    with pd.ExcelWriter(SAIDA / "tabelas_capitulo3.xlsx") as excel:
        for nome, t in tabelas.items():
            t.to_excel(excel, sheet_name=nome[:31], index=False)
    print(f"  tabelas_capitulo3.xlsx ({len(tabelas)} abas)")


if __name__ == "__main__":
    main()
