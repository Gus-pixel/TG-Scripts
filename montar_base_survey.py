"""
MONTAR BASE STACK OVERFLOW SURVEY – BRASIL (2023–2025)
Lê os microdados dos três anos, filtra o Brasil, harmoniza as variáveis que
mudaram entre os anos, converte e deflaciona a remuneração (mesmo IPCA do CAGED)
e salva a base pronta + resumos em saida/survey/.

Colab: coloque a pasta SURVEY (com "results 2023.txt" etc.) ao lado deste script
e rode: %run montar_base_survey.py

Saídas em saida/survey/:
  survey_br.parquet              uma linha por respondente brasileiro, variáveis harmonizadas
  survey_br_tecnologias.parquet  formato longo: respondente × tecnologia usada
  survey_resumos.xlsx            tabelas-resumo (uma aba por tabela) + aba de harmonização
"""

from pathlib import Path

import numpy as np
import pandas as pd

# ============================================================
# CONFIGURAÇÃO — ajuste aqui
# ============================================================

PASTA_ENTRADA = Path("SURVEY")
ARQUIVO_ANO = "results {ano}.txt"          # nome dos arquivos dentro da pasta
ANOS = [2023, 2024, 2025]

PASTA_SAIDA = Path("saida") / "survey"
ARQ_CAGED = Path("saida") / "caged_ti_microdados.parquet"   # fonte preferida do deflator
ARQ_IPCA_LOCAL = Path("ipca.csv")

# Mês em que cada edição foi aplicada (a remuneração é deflacionada a partir dele)
MES_COLETA = {2023: "2023-05", 2024: "2024-06", 2025: "2025-06"}
DEFLACIONAR_PARA = "2025-12"               # o mesmo mês de referência do CAGED

# Remuneração anual em BRL abaixo deste valor provavelmente foi digitada como mensal
LIMITE_SUSPEITA_MENSAL = 25_000
CORRIGIR_SUSPEITA_MENSAL = False           # True multiplica esses casos por 12

# Outliers de remuneração (por ano, sobre a remuneração anual em BRL)
PERCENTIL_INF = 0.01
PERCENTIL_SUP = 0.99

# Divisor para converter remuneração anual em mensal comparável à CLT
# (12 salários + 13º + 1/3 de férias = 13,33)
DIVISOR_CLT = 13.33

CATEGORIAS_TECNOLOGIA = {
    "LanguageHaveWorkedWith": "Linguagem",
    "DatabaseHaveWorkedWith": "Banco de dados",
    "PlatformHaveWorkedWith": "Plataforma/nuvem",
    "WebframeHaveWorkedWith": "Framework web",
}

# ============================================================
# MAPEAMENTOS DE HARMONIZAÇÃO
# ============================================================

ESCOLARIDADE = {
    "Primary/elementary school": "Fundamental",
    "Secondary school (e.g. American high school, German Realschule or Gymnasium, etc.)": "Médio",
    "Some college/university study without earning a degree": "Superior incompleto",
    "Associate degree (A.A., A.S., etc.)": "Tecnólogo",
    "Bachelor’s degree (B.A., B.S., B.Eng., etc.)": "Superior completo",
    "Master’s degree (M.A., M.S., M.Eng., MBA, etc.)": "Mestrado/MBA",
    "Professional degree (JD, MD, Ph.D, Ed.D, etc.)": "Doutorado/profissional",
    "Something else": "Outro",
    "Other (please specify):": "Outro",
}

IDADE = {
    "Under 18 years old": "Menos de 18", "18-24 years old": "18–24",
    "25-34 years old": "25–34", "35-44 years old": "35–44", "45-54 years old": "45–54",
    "55-64 years old": "55–64", "65 years or older": "65+",
    "Prefer not to say": "Não informado",
}

# 2025 trocou "Hybrid" por duas categorias e criou "Your choice"
MODALIDADE = {
    "Remote": "Remoto",
    "In-person": "Presencial",
    "Hybrid (some remote, some in-person)": "Híbrido",
    "Hybrid (some in-person, leans heavy to flexibility)": "Híbrido",
    "Hybrid (some remote, leans heavy to in-person)": "Híbrido",
    "Your choice (very flexible, you can come in when you want or just as needed)": "Híbrido",
}

# 2025 juntou "2 to 9" e "10 to 19" em "Less than 20"
PORTE = {
    "Just me - I am a freelancer, sole proprietor, etc.": "Autônomo",
    "2 to 9 employees": "Menos de 20", "10 to 19 employees": "Menos de 20",
    "Less than 20 employees": "Menos de 20",
    "20 to 99 employees": "20–99", "100 to 499 employees": "100–499",
    "500 to 999 employees": "500–999", "1,000 to 4,999 employees": "1.000–4.999",
    "5,000 to 9,999 employees": "5.000–9.999", "10,000 or more employees": "10.000+",
    "I don’t know": "Não sabe",
}

# PROPOSTA INICIAL de correspondência DevType → família CBO. Revise com o orientador:
# esta tabela é uma contribuição metodológica do TCC e deve ir para o apêndice.
DEVTYPE_CBO = {
    "Developer, full-stack": "Analistas de TI",
    "Developer, back-end": "Analistas de TI",
    "Developer, front-end": "Analistas de TI",
    "Developer, mobile": "Analistas de TI",
    "Developer, desktop or enterprise applications": "Analistas de TI",
    "Developer, embedded applications or devices": "Analistas de TI",
    "Developer, game or graphics": "Analistas de TI",
    "Developer, QA or test": "Analistas de TI",
    "Developer, AI": "Analistas de TI",
    "Developer, AI apps or physical AI": "Analistas de TI",
    "AI/ML engineer": "Analistas de TI",
    "Architect, software or solutions": "Analistas de TI",
    "Data engineer": "Analistas de TI",
    "Engineer, data": "Analistas de TI",
    "Data scientist": "Analistas de TI",
    "Data scientist or machine learning specialist": "Analistas de TI",
    "Data or business analyst": "Analistas de TI",
    "Blockchain": "Analistas de TI",
    "Database administrator": "Administradores de TI",
    "Database administrator or engineer": "Administradores de TI",
    "System administrator": "Administradores de TI",
    "DevOps specialist": "Administradores de TI",
    "DevOps engineer or professional": "Administradores de TI",
    "Cloud infrastructure engineer": "Administradores de TI",
    "Engineer, site reliability": "Administradores de TI",
    "Security professional": "Administradores de TI",
    "Cybersecurity or InfoSec professional": "Administradores de TI",
    "Support engineer or analyst": "Técnicos de operação e suporte",
    "Hardware Engineer": "Engenheiros de computação",
    "Engineering manager": "Gerentes de TI",
    "Senior Executive (C-Suite, VP, etc.)": "Gerentes de TI",
    "Senior executive (C-suite, VP, etc.)": "Gerentes de TI",
}

# Documentação das escolhas (vira aba do Excel / apêndice)
HARMONIZACAO = [
    ("Filtro de país", "Country == Brazil", "Country == Brazil", "Country == Brazil", ""),
    ("vinculo", "Employment (múltipla escolha)", "Employment (múltipla escolha)",
     "Employment (escolha única)",
     "2025 não separa tempo integral/parcial nem permite marcar emprego + PJ ao mesmo tempo"),
    ("tempo_integral", "'Employed, full-time'", "'Employed, full-time'", "não disponível",
     "Em 2025 fica vazio; a comparação com o CAGED usa 'Empregado' sem distinção de jornada"),
    ("modalidade", "RemoteWork (3 categorias)", "RemoteWork (3 categorias)",
     "RemoteWork (5 categorias)",
     "As duas categorias híbridas e 'Your choice' de 2025 foram agregadas em 'Híbrido'"),
    ("experiencia_anos", "WorkExp; se vazio, YearsCodePro", "WorkExp; se vazio, YearsCodePro",
     "WorkExp", "2025 não tem YearsCodePro; a coluna experiencia_fonte indica a origem"),
    ("porte_empresa", "OrgSize", "OrgSize", "OrgSize",
     "2025 junta 2–9 e 10–19 em 'Menos de 20'; os anos anteriores foram agregados igual"),
    ("escolaridade", "EdLevel", "EdLevel", "EdLevel", "Rótulos traduzidos; mesmas categorias"),
    ("rem_anual_brl", "CompTotal (BRL) ou ConvertedCompYearly × taxa implícita",
     "idem", "idem",
     "Taxa implícita = mediana de CompTotal/ConvertedCompYearly entre quem informou em BRL"),
    ("rem_mensal_real", "rem_anual_brl ÷ 13,33, deflacionado do mês de coleta para dez/2025",
     "idem", "idem", "Mesmo índice de deflação usado no CAGED"),
    ("familia_cbo", "DevType → tabela DEVTYPE_CBO", "idem", "idem",
     "Proposta inicial; categorias sem correspondência ficam vazias"),
]

# ============================================================


def ler_ano(ano: int) -> pd.DataFrame:
    arq = PASTA_ENTRADA / ARQUIVO_ANO.format(ano=ano)
    if not arq.exists():
        candidatos = [p for p in PASTA_ENTRADA.glob("*") if str(ano) in p.name]
        if not candidatos:
            raise SystemExit(f"Arquivo do Survey {ano} não encontrado em {PASTA_ENTRADA}/")
        arq = candidatos[0]
    df = pd.read_csv(arq, low_memory=False, encoding="utf-8-sig")
    br = df[df["Country"] == "Brazil"].copy()
    br["ano"] = ano
    print(f"  {ano}: {len(df):,} respostas → {len(br):,} do Brasil ({arq.name})")
    return br


def numero_anos(serie: pd.Series) -> pd.Series:
    return pd.to_numeric(
        serie.replace({"Less than 1 year": 0.5, "More than 50 years": 51}), errors="coerce"
    )


def classificar_vinculo(texto) -> str:
    if pd.isna(texto):
        return "Não informado"
    itens = set(texto.split(";"))
    empregado = bool(itens & {"Employed, full-time", "Employed"})
    parcial = "Employed, part-time" in itens
    pj = "Independent contractor, freelancer, or self-employed" in itens
    if empregado and pj:
        return "Empregado + PJ/freelancer"
    if empregado:
        return "Empregado"
    if parcial:
        return "Empregado meio período"
    if pj:
        return "PJ/freelancer"
    if any(i.startswith("Student") for i in itens):
        return "Estudante"
    if any(i.startswith("Not employed") for i in itens):
        return "Desempregado"
    if "Retired" in itens:
        return "Aposentado"
    return "Não informado"


def fator_deflacao() -> pd.Series | None:
    """Fator (índice de dez/2025 ÷ índice do mês) para cada ano do Survey."""
    meses = pd.to_datetime(pd.Series(MES_COLETA)).rename("mes")

    # 1) Mesmo deflator do CAGED, recuperado da própria base (garante consistência)
    if ARQ_CAGED.exists():
        c = pd.read_parquet(ARQ_CAGED, columns=["data_mov", "salario_mensal", "salario_real"])
        c = c[c["salario_mensal"] > 0]
        f = (c["salario_real"] / c["salario_mensal"]).groupby(c["data_mov"]).median()
        if meses.isin(f.index).all():
            print(f"  Deflator: mesmo índice da base do CAGED ({ARQ_CAGED})")
            return meses.map(f)

    # 2) IPCA do IBGE/SIDRA ou 3) arquivo local
    try:
        import requests
        url = "https://apisidra.ibge.gov.br/values/t/1737/n1/all/v/2266/p/all"
        dados = requests.get(url, timeout=60).json()[1:]
        ipca = pd.DataFrame({
            "periodo": [next(v for k, v in d.items()
                             if k.endswith("C") and str(v).isdigit() and len(str(v)) == 6)
                        for d in dados],
            "indice": [d["V"] for d in dados],
        })
        print("  Deflator: IPCA baixado do IBGE")
    except Exception:
        if not ARQ_IPCA_LOCAL.exists():
            print("  ⚠ Sem deflator (CAGED, IBGE e ipca.csv indisponíveis): valores reais ficam vazios")
            return None
        ipca = pd.read_csv(ARQ_IPCA_LOCAL, dtype={"periodo": str})
        print(f"  Deflator: {ARQ_IPCA_LOCAL}")
    ipca["indice"] = pd.to_numeric(ipca["indice"], errors="coerce")
    ipca.index = pd.to_datetime(ipca["periodo"].astype(str), format="%Y%m")
    base = ipca.loc[pd.Timestamp(DEFLACIONAR_PARA + "-01"), "indice"]
    return meses.map(base / ipca["indice"])


def harmonizar(br: pd.DataFrame, fator: pd.Series | None) -> pd.DataFrame:
    h = pd.DataFrame({"ano": br["ano"], "response_id": br["ResponseId"]})

    h["dev_profissional"] = br["MainBranch"].eq("I am a developer by profession")
    h["idade"] = br["Age"].map(IDADE).fillna("Não informado")
    h["escolaridade"] = br["EdLevel"].map(ESCOLARIDADE).fillna("Não informado")
    h["vinculo"] = br["Employment"].map(classificar_vinculo)
    h["tempo_integral"] = np.where(
        h["ano"] == 2025, np.nan,
        br["Employment"].str.contains("Employed, full-time", na=False).astype(float),
    )
    h["modalidade"] = br["RemoteWork"].map(MODALIDADE)
    h["modalidade_original"] = br["RemoteWork"]
    h["porte_empresa"] = br["OrgSize"].map(PORTE)
    h["gestor"] = br["ICorPM"].map({"People manager": True, "Individual contributor": False})
    h["devtype"] = br["DevType"]
    h["familia_cbo"] = br["DevType"].map(DEVTYPE_CBO)
    h["setor"] = br["Industry"]

    # Experiência: WorkExp nos três anos; YearsCodePro completa 2023–2024
    work = pd.to_numeric(br["WorkExp"], errors="coerce")
    pro = numero_anos(br["YearsCodePro"]) if "YearsCodePro" in br else pd.Series(np.nan, br.index)
    h["experiencia_anos"] = work.fillna(pro)
    h["experiencia_fonte"] = np.select([work.notna(), pro.notna()], ["WorkExp", "YearsCodePro"], None)
    h["faixa_experiencia"] = pd.cut(h["experiencia_anos"], [-1, 2, 5, 10, 20, 200],
                                    labels=["0–2", "3–5", "6–10", "11–20", "20+"])
    h["anos_programando"] = numero_anos(br["YearsCode"])

    # Remuneração
    h["moeda"] = br["Currency"].str[:3]
    comp = pd.to_numeric(br["CompTotal"], errors="coerce")
    usd = pd.to_numeric(br["ConvertedCompYearly"], errors="coerce")
    eh_brl = h["moeda"].eq("BRL")
    taxa = ((comp / usd)[eh_brl & comp.gt(0) & usd.gt(0)]).groupby(h["ano"]).median()
    h["taxa_brl_usd"] = h["ano"].map(taxa)
    h["rem_anual_usd"] = usd
    h["rem_anual_brl"] = np.where(eh_brl, comp, usd * h["taxa_brl_usd"])
    h["recebe_moeda_estrangeira"] = h["moeda"].notna() & ~eh_brl
    h["rem_suspeita_mensal"] = eh_brl & comp.between(1_000, LIMITE_SUSPEITA_MENSAL, inclusive="left")
    if CORRIGIR_SUSPEITA_MENSAL:
        h.loc[h["rem_suspeita_mensal"], "rem_anual_brl"] *= 12

    h["rem_valida"] = h["rem_anual_brl"] > 0
    h["rem_outlier"] = False
    for ano, g in h[h["rem_valida"]].groupby("ano"):
        inf, sup = g["rem_anual_brl"].quantile([PERCENTIL_INF, PERCENTIL_SUP])
        h.loc[g.index[(g["rem_anual_brl"] < inf) | (g["rem_anual_brl"] > sup)], "rem_outlier"] = True

    h["rem_mensal_nominal"] = h["rem_anual_brl"] / DIVISOR_CLT
    h["fator_deflacao"] = h["ano"].map(fator) if fator is not None else np.nan
    h["rem_mensal_real"] = h["rem_mensal_nominal"] * h["fator_deflacao"]

    # Recorte que corresponde ao CAGED: empregado, pago em reais, dev profissional
    h["comparavel_caged"] = (
        h["vinculo"].eq("Empregado") & eh_brl & h["dev_profissional"]
        & h["rem_valida"] & ~h["rem_outlier"] & ~h["rem_suspeita_mensal"]
    )
    return h.reset_index(drop=True)


def tecnologias(br: pd.DataFrame) -> pd.DataFrame:
    partes = []
    for col, nome in CATEGORIAS_TECNOLOGIA.items():
        t = br[["ano", "ResponseId", col]].dropna()
        t = t.assign(tecnologia=t[col].str.split(";")).explode("tecnologia")
        partes.append(t.assign(categoria=nome)[["ano", "ResponseId", "categoria", "tecnologia"]])
    return pd.concat(partes).rename(columns={"ResponseId": "response_id"}).reset_index(drop=True)


def pct(df, linha, coluna):
    return (pd.crosstab(df[linha], df[coluna], normalize="columns") * 100).round(1)


def resumo_rem(df, por):
    return (df.groupby(por, observed=True)["rem_mensal_real"]
            .agg(n="size", mediana="median", p25=lambda s: s.quantile(.25),
                 p75=lambda s: s.quantile(.75))
            .round(0).reset_index())


def resumos(h: pd.DataFrame, tec: pd.DataFrame) -> dict:
    prof = h[h["dev_profissional"]]
    rem = h[h["rem_valida"] & ~h["rem_outlier"] & ~h["rem_suspeita_mensal"] & h["dev_profissional"]]
    comp = h[h["comparavel_caged"]]
    trab = prof[prof["vinculo"].isin(["Empregado", "Empregado + PJ/freelancer", "PJ/freelancer"])]

    amostra = h.groupby("ano").agg(
        respondentes=("response_id", "size"),
        devs_profissionais=("dev_profissional", "sum"),
        com_remuneracao=("rem_valida", "sum"),
        rem_suspeita_mensal=("rem_suspeita_mensal", "sum"),
        rem_outlier=("rem_outlier", "sum"),
        moeda_estrangeira=("recebe_moeda_estrangeira", "sum"),
        comparavel_caged=("comparavel_caged", "sum"),
        taxa_brl_usd=("taxa_brl_usd", "first"),
        fator_deflacao=("fator_deflacao", "first"),
    ).round(4)

    # Tecnologias: % dos devs profissionais que usaram cada uma
    tec_p = tec[tec["response_id"].isin(prof["response_id"]) & tec["ano"].isin(prof["ano"])]
    tec_p = tec_p.merge(prof[["ano", "response_id"]], on=["ano", "response_id"])
    base_n = prof.groupby("ano").size()
    uso = (tec_p.groupby(["categoria", "tecnologia", "ano"]).size().unstack("ano", fill_value=0)
           .div(base_n, axis=1).mul(100).round(1))
    uso["variacao_pp"] = (uso[ANOS[-1]] - uso[ANOS[0]]).round(1)
    uso = (uso.reset_index().sort_values(["categoria", ANOS[-1]], ascending=[True, False])
           .groupby("categoria").head(15))

    return {
        "amostra": amostra.reset_index(),
        "vinculo_%": pct(prof, "vinculo", "ano").reset_index(),
        "modalidade_%": pct(trab, "modalidade", "ano").reset_index(),
        "devtype_%": pct(prof, "devtype", "ano").sort_values(ANOS[-1], ascending=False).reset_index(),
        "experiencia_%": pct(prof, "faixa_experiencia", "ano").reset_index(),
        "escolaridade_%": pct(prof, "escolaridade", "ano").reset_index(),
        "tecnologias_%": uso,
        "rem_ano_vinculo": resumo_rem(rem, ["ano", "vinculo"]),
        "rem_ano_moeda": resumo_rem(rem.assign(
            moeda_grupo=np.where(rem["recebe_moeda_estrangeira"], "Estrangeira", "BRL")),
            ["ano", "moeda_grupo"]),
        "rem_ano_modalidade": resumo_rem(rem, ["ano", "modalidade"]),
        "rem_ano_experiencia": resumo_rem(rem, ["ano", "faixa_experiencia"]),
        "comparavel_ano": resumo_rem(comp, ["ano"]),
        "comparavel_ano_familia": resumo_rem(comp, ["ano", "familia_cbo"]),
        "comparavel_ano_experiencia": resumo_rem(comp, ["ano", "faixa_experiencia"]),
        "devtype_cbo": pd.DataFrame(list(DEVTYPE_CBO.items()), columns=["devtype", "familia_cbo"]),
        "harmonizacao": pd.DataFrame(HARMONIZACAO, columns=["variavel", *map(str, ANOS), "observacao"]),
    }


def main():
    PASTA_SAIDA.mkdir(parents=True, exist_ok=True)
    print("Lendo arquivos do Survey...")
    br = pd.concat([ler_ano(a) for a in ANOS], ignore_index=True)

    print("Harmonizando...")
    fator = fator_deflacao()
    h = harmonizar(br, fator)
    tec = tecnologias(br)

    h.to_parquet(PASTA_SAIDA / "survey_br.parquet", index=False)
    tec.to_parquet(PASTA_SAIDA / "survey_br_tecnologias.parquet", index=False)

    tabelas = resumos(h, tec)
    with pd.ExcelWriter(PASTA_SAIDA / "survey_resumos.xlsx") as excel:
        for nome, t in tabelas.items():
            t.to_excel(excel, sheet_name=nome[:31], index=False)

    print("\nPronto! Arquivos em saida/survey/:")
    print(f"  survey_br.parquet              ({len(h):,} respondentes)")
    print(f"  survey_br_tecnologias.parquet  ({len(tec):,} linhas)")
    print(f"  survey_resumos.xlsx            ({len(tabelas)} abas)")
    print("\nAmostra por ano:")
    print(tabelas["amostra"].to_string(index=False))
    print("\nRemuneração mensal real (R$ dez/2025) – recorte comparável ao CAGED:")
    print(tabelas["comparavel_ano"].to_string(index=False))


if __name__ == "__main__":
    main()
