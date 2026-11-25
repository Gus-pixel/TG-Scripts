"""
VALIDAR BASE CAGED – TI (2023–2025)
Lê saida/caged_ti_microdados.parquet (gerado por montar_base_caged.py)
e roda checagens de consistência. Não consulta o BigQuery.

Colab: %run validar_base_caged.py
Saídas em saida/:
  caged_ti_validacao.xlsx            (uma aba por checagem + aba com o gráfico)
  validacao_relatorio.txt            (o mesmo relatório que aparece na tela)
  validacao_*.csv                    (as tabelas em CSV)
  validacao_movimentacao_mensal.png  (gráfico de admissões e desligamentos)
"""

import sys
from pathlib import Path

import pandas as pd

PASTA = Path("saida")
ARQ = PASTA / "caged_ti_microdados.parquet"
ARQ_EXCEL = PASTA / "caged_ti_validacao.xlsx"
ARQ_RELATORIO = PASTA / "validacao_relatorio.txt"
ARQ_GRAFICO = PASTA / "validacao_movimentacao_mensal.png"

# Salário mínimo nacional vigente (referência para checar salários baixos)
SALARIO_MINIMO = {2023: 1320, 2024: 1412, 2025: 1518}

# Limites para os alertas (ajuste se achar necessário)
LIMITE_EXC_PCT = 10        # EXC acima de 10% de MOV é suspeito
LIMITE_MES_BAIXO = 0.5     # mês com menos de 50% da mediana mensal é suspeito
LIMITE_ABAIXO_SM_PCT = 5   # mais de 5% das admissões integrais abaixo do mínimo é suspeito

COLS_VER = ["ano_mov", "mes_mov", "origem", "cbo_2002", "sigla_uf",
            "horas_contratuais", "salario_mensal", "salario_real"]


def titulo(texto):
    print("\n" + "=" * 72 + f"\n{texto}\n" + "=" * 72)


def alerta(problema, mensagem):
    print(("  ⚠ ATENÇÃO: " if problema else "  ✓ OK: ") + mensagem)


TABELAS = {}   # tudo que for salvo também vai para o Excel no final


def salvar(df, nome):
    df.to_csv(PASTA / f"validacao_{nome}.csv")
    TABELAS[nome] = df


class Duplicar:
    """Escreve ao mesmo tempo na tela e no arquivo de relatório."""
    def __init__(self, *destinos):
        self.destinos = destinos

    def write(self, texto):
        for d in self.destinos:
            d.write(texto)

    def flush(self):
        for d in self.destinos:
            d.flush()


# ------------------------------------------------------------------
if not ARQ.exists():
    raise SystemExit(f"{ARQ} não encontrado. Rode montar_base_caged.py antes, nesta mesma pasta.")

tela_original = sys.stdout
relatorio = open(ARQ_RELATORIO, "w", encoding="utf-8")
sys.stdout = Duplicar(tela_original, relatorio)

base = pd.read_parquet(ARQ)
for c in ["horas_contratuais", "indicador_trabalho_intermitente",
          "indicador_trabalho_parcial", "salario_mensal", "tipo_movimentacao"]:
    base[c] = pd.to_numeric(base[c], errors="coerce")
base["data_mov"] = pd.to_datetime(base["data_mov"])
print(f"Base carregada: {len(base):,} linhas, {base['ano_mov'].min()}–{base['ano_mov'].max()}")

adm = base[base["admissao_valida"]].copy()
adm["integral"] = (
    (adm["indicador_trabalho_intermitente"].fillna(0) == 0)
    & (adm["indicador_trabalho_parcial"].fillna(0) == 0)
    & (adm["horas_contratuais"] >= 40)
)

# ------------------------------------------------------------------
titulo("1. Linhas por origem (MOV = no prazo, FOR = fora do prazo, EXC = excluídas)")
t = base.groupby(["ano_mov", "origem"]).size().unstack(fill_value=0)
for col in ["MOV", "FOR", "EXC"]:
    if col not in t:
        t[col] = 0
t["FOR_%_de_MOV"] = (t["FOR"] / t["MOV"] * 100).round(2)
t["EXC_%_de_MOV"] = (t["EXC"] / t["MOV"] * 100).round(2)
print(t.to_string())
salvar(t, "origem")
alerta((t["EXC_%_de_MOV"] > LIMITE_EXC_PCT).any(),
       f"excluídas abaixo de {LIMITE_EXC_PCT}% de MOV em todos os anos")
alerta((t["EXC"] == 0).any(), "há excluídas em todos os anos")

# ------------------------------------------------------------------
titulo("2. Completude mensal (linhas MOV por mês)")
mensal = base[base["origem"] == "MOV"].groupby("data_mov").size()
esperado = pd.date_range(f"{base['ano_mov'].min()}-01-01",
                         f"{base['ano_mov'].max()}-12-01", freq="MS")
faltando = esperado.difference(mensal.index)
alerta(len(faltando) > 0, "nenhum mês faltando" if len(faltando) == 0
       else f"meses sem dados: {list(faltando.strftime('%Y-%m'))}")
baixos = mensal[mensal < LIMITE_MES_BAIXO * mensal.median()]
alerta(len(baixos) > 0, "nenhum mês com volume anormalmente baixo" if baixos.empty
       else f"meses com volume baixo: {list(baixos.index.strftime('%Y-%m'))}")
print(f"  Linhas/mês: mín {mensal.min():,} | mediana {int(mensal.median()):,} | máx {mensal.max():,}")

# ------------------------------------------------------------------
titulo("3. Valores ausentes ou não mapeados")
uf_invalidas = base.loc[base["regiao"].isna(), "sigla_uf"].value_counts(dropna=False)
nulos = pd.Series({
    "salario_real nulo (admissões válidas)": adm["salario_real"].isna().sum(),
    "regiao nula (UF não mapeada)": base["regiao"].isna().sum(),
    "familia_cbo_nome nula": base["familia_cbo_nome"].isna().sum(),
    "horas_contratuais nula (admissões)": adm["horas_contratuais"].isna().sum(),
})
print(nulos.to_string())
alerta(nulos.iloc[0] > 0, "deflação aplicada em todas as admissões")
alerta(nulos.iloc[2] > 0, "todas as linhas têm família CBO de TI")
if not uf_invalidas.empty:
    print("  UFs sem região:", uf_invalidas.to_dict())
for col in ["escolaridade", "sexo_rotulo"]:
    pct = (base[col] == "Não identificado").mean() * 100
    alerta(pct > 5, f"{col}: {pct:.1f}% 'Não identificado'")

# ------------------------------------------------------------------
titulo("4. Deflação (fator = salário real / nominal, mediana por mês)")
fator = (adm["salario_real"] / adm["salario_mensal"]).groupby(adm["data_mov"]).median()
print(f"  Primeiro mês ({fator.index[0]:%Y-%m}): {fator.iloc[0]:.4f}")
print(f"  Último mês   ({fator.index[-1]:%Y-%m}): {fator.iloc[-1]:.4f}")
alerta(abs(fator.iloc[-1] - 1) > 0.001, "fator ≈ 1 no mês de referência")
alerta(fator.iloc[0] <= fator.iloc[-1], "meses antigos têm fator maior que os recentes")
salvar(fator.rename("fator").to_frame(), "fator_deflacao")

# ------------------------------------------------------------------
titulo("5. Outliers de salário (limites usados e casos extremos)")
lim = adm.groupby("ano_mov")["salario_real"].quantile([0.005, 0.995]).unstack()
lim.columns = ["limite_inf", "limite_sup"]
lim["n_admissoes"] = adm.groupby("ano_mov").size()
lim["n_outliers"] = adm.groupby("ano_mov")["salario_outlier"].sum()
print(lim.round(2).to_string())
salvar(lim, "outliers")
print("\n  10 menores salários nominais:")
print(adm.nsmallest(10, "salario_mensal")[COLS_VER].to_string(index=False))
print("\n  10 maiores salários nominais:")
print(adm.nlargest(10, "salario_mensal")[COLS_VER].to_string(index=False))

# ------------------------------------------------------------------
titulo("6. Admissões abaixo do salário mínimo")
adm["abaixo_sm"] = adm["salario_mensal"] < adm["ano_mov"].map(SALARIO_MINIMO)
sm = pd.DataFrame({
    "todas_%": adm.groupby("ano_mov")["abaixo_sm"].mean() * 100,
    "so_integral_%": adm[adm["integral"]].groupby("ano_mov")["abaixo_sm"].mean() * 100,
}).round(2)
print(sm.to_string())
salvar(sm, "abaixo_salario_minimo")
alerta((sm["so_integral_%"] > LIMITE_ABAIXO_SM_PCT).any(),
       "poucas admissões de jornada integral abaixo do mínimo")

# ------------------------------------------------------------------
titulo("7. Jornada e tipo de contrato nas admissões")
faixas = pd.cut(adm["horas_contratuais"], [-1, 19, 29, 39, 44, 1000],
                labels=["<20h", "20–29h", "30–39h", "40–44h", ">44h"])
jornada = pd.crosstab(adm["ano_mov"], faixas, normalize="index").mul(100).round(1)
jornada["intermitente_%"] = (adm.groupby("ano_mov")["indicador_trabalho_intermitente"]
                             .apply(lambda s: (s == 1).mean() * 100).round(2))
jornada["parcial_%"] = (adm.groupby("ano_mov")["indicador_trabalho_parcial"]
                        .apply(lambda s: (s == 1).mean() * 100).round(2))
jornada["integral_%"] = (adm.groupby("ano_mov")["integral"].mean() * 100).round(1)
print(jornada.to_string())
salvar(jornada, "jornada")

# ------------------------------------------------------------------
titulo("8. Tipos de movimentação contados como admissão (saldo = +1)")
tipos = (base[base["saldo_movimentacao"] == 1]
         .groupby(["tipo_movimentacao", "ano_mov"]).size().unstack(fill_value=0))
print(tipos.to_string())
salvar(tipos, "tipos_admissao")
print("  → Confira os códigos no dicionário da Base dos Dados e decida quais entram.")

# ------------------------------------------------------------------
titulo("9. Ordem de grandeza (compare com números publicados)")
base["adm"] = (base["saldo_movimentacao"] == 1) * base["sinal"]
base["desl"] = (base["saldo_movimentacao"] == -1) * base["sinal"]
anual = base.groupby("ano_mov")[["adm", "desl", "efeito"]].sum()
anual.columns = ["admissoes", "desligamentos", "saldo"]
anual["mediana_salario_real"] = (adm[~adm["salario_outlier"]]
                                 .groupby("ano_mov")["salario_real"].median().round(2))
print(anual.to_string())
salvar(anual, "totais_anuais")
fam = base.groupby(["familia_cbo_nome", "ano_mov"])["efeito"].sum().unstack()
print("\n  Saldo por família CBO:")
print(fam.to_string())
salvar(fam, "saldo_familia")

# ------------------------------------------------------------------
serie = base.groupby("data_mov")[["adm", "desl"]].sum()
serie.index = serie.index.strftime("%Y-%m")
serie.columns = ["admissoes", "desligamentos"]
salvar(serie, "movimentacao_mensal")

tem_grafico = False
try:
    import matplotlib.pyplot as plt
    ax = serie.plot(figsize=(11, 4), title="CAGED – TI: admissões e desligamentos mensais")
    ax.set_xlabel("")
    ax.legend(["Admissões", "Desligamentos"])
    plt.tight_layout()
    plt.savefig(ARQ_GRAFICO, dpi=150)
    plt.show()
    tem_grafico = True
except ImportError:
    print("  matplotlib não instalado; gráfico não gerado")

# ------------------------------------------------------------------
titulo("Consolidando arquivos")
with pd.ExcelWriter(ARQ_EXCEL, engine="openpyxl") as excel:
    for nome, tabela in TABELAS.items():
        tabela.to_excel(excel, sheet_name=nome[:31])
    if tem_grafico:
        try:
            from openpyxl.drawing.image import Image
            excel.book.create_sheet("grafico").add_image(Image(str(ARQ_GRAFICO)), "A1")
        except Exception as erro:
            print(f"  Gráfico não incluído no Excel ({erro.__class__.__name__})")

print(f"  {ARQ_EXCEL.name:<36} ({len(TABELAS)} abas)")
print(f"  {ARQ_RELATORIO.name:<36} (este relatório)")
print(f"  {'validacao_*.csv':<36} (mesmas tabelas em CSV)")
if tem_grafico:
    print(f"  {ARQ_GRAFICO.name}")
print("\nValidação concluída.")

sys.stdout = tela_original
relatorio.close()
