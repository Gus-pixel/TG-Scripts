"""
MONTAR BASE CAGED – TI (2023–2025)
Junta MOV + FOR − EXC da Base dos Dados (BigQuery), filtra TI, trata,
deflaciona pelo IPCA e salva a base pronta + resumos em saida/.
Colab: auth.authenticate_user(); %env PROJETO_GCP=meu-projeto; %run montar_base_caged.py
"""

import os
import sys
from pathlib import Path

import pandas as pd

# ============================================================
# CONFIGURAÇÃO — ajuste aqui
# ============================================================

PROJETO_GCP = os.environ.get("PROJETO_GCP", "windy-anchor-479302-a5")

ANO_INICIO = 2023
ANO_FIM = 2025

# Mês de referência para a deflação (salários ficam "em reais de" esta data)
DEFLACIONAR_PARA = "2025-12"

# Famílias CBO de TI (4 primeiros dígitos). Documente a lista na metodologia.
FAMILIAS_CBO_TI = {
    "1425": "Gerentes de TI",
    "2122": "Engenheiros de computação",
    "2123": "Administradores de TI",
    "2124": "Analistas de TI",
    "3171": "Técnicos de desenvolvimento de sistemas",
    "3172": "Técnicos de operação e suporte",
}

# Salários de admissão fora destes percentis (por ano) são marcados como outlier
PERCENTIL_INF = 0.005
PERCENTIL_SUP = 0.995

PASTA_SAIDA = Path("saida")
ARQ_MICRODADOS = PASTA_SAIDA / "caged_ti_microdados.parquet"
ARQ_IPCA_LOCAL = Path("ipca.csv")    # alternativa se o site do IBGE falhar

# ============================================================

TABELAS = "basedosdados.br_me_caged"

REGIOES = {
    "AC": "Norte", "AM": "Norte", "AP": "Norte", "PA": "Norte",
    "RO": "Norte", "RR": "Norte", "TO": "Norte",
    "AL": "Nordeste", "BA": "Nordeste", "CE": "Nordeste", "MA": "Nordeste",
    "PB": "Nordeste", "PE": "Nordeste", "PI": "Nordeste", "RN": "Nordeste",
    "SE": "Nordeste",
    "DF": "Centro-Oeste", "GO": "Centro-Oeste", "MS": "Centro-Oeste",
    "MT": "Centro-Oeste",
    "ES": "Sudeste", "MG": "Sudeste", "RJ": "Sudeste", "SP": "Sudeste",
    "PR": "Sul", "RS": "Sul", "SC": "Sul",
}

# Usados só se o dicionário da Base dos Dados não puder ser lido.
ESCOLARIDADE_PADRAO = {
    "1": "Analfabeto", "2": "Até 5ª incompleto", "3": "5ª completo fundamental",
    "4": "6ª a 9ª fundamental", "5": "Fundamental completo",
    "6": "Médio incompleto", "7": "Médio completo", "8": "Superior incompleto",
    "9": "Superior completo", "10": "Mestrado", "11": "Doutorado",
    "80": "Pós-graduação completa", "99": "Não identificado",
}
SEXO_PADRAO = {"1": "Homem", "3": "Mulher", "9": "Não identificado"}


def consultar(sql: str) -> pd.DataFrame:
    try:
        import google.auth
        from google.cloud import bigquery
        google.auth.default()
    except Exception:
        import basedosdados as bd
        return bd.read_sql(sql, billing_project_id=PROJETO_GCP)
    return bigquery.Client(project=PROJETO_GCP).query(sql).to_dataframe()


def filtro_cbo() -> str:
    lista = ", ".join(f"'{c}'" for c in FAMILIAS_CBO_TI)
    return f"SUBSTR(cbo_2002, 1, 4) IN ({lista})"


def colunas_competencia_excluidas() -> tuple[str, str]:
    """Testa se as colunas de competência/declaração das excluídas estão trocadas."""
    sql = f"""
    SELECT
      COUNTIF(ano_competencia_movimentacao * 100 + mes_competencia_movimentacao
            > ano_declaracao_movimentacao * 100 + mes_declaracao_movimentacao) AS invertidos,
      COUNT(*) AS total
    FROM `{TABELAS}.microdados_movimentacao_excluida`
    WHERE ano >= {ANO_INICIO}
    """
    r = consultar(sql).iloc[0]
    proporcao = r["invertidos"] / max(r["total"], 1)
    print(f"  Teste das colunas de excluídas: {proporcao:.1%} com competência > declaração")
    if proporcao > 0.5:
        print("  → usando as colunas *_declaracao_* como competência (nomes trocados na fonte)")
        return "ano_declaracao_movimentacao", "mes_declaracao_movimentacao"
    return "ano_competencia_movimentacao", "mes_competencia_movimentacao"


def montar_sql(ano_exc: str, mes_exc: str) -> str:
    colunas = """
        sigla_uf, cbo_2002, cnae_2_secao, grau_instrucao, idade, sexo,
        horas_contratuais, salario_mensal, saldo_movimentacao, tipo_movimentacao,
        indicador_trabalho_intermitente, indicador_trabalho_parcial
    """
    return f"""
    SELECT 'MOV' AS origem, ano AS ano_mov, mes AS mes_mov, {colunas}
    FROM `{TABELAS}.microdados_movimentacao`
    WHERE ano BETWEEN {ANO_INICIO} AND {ANO_FIM} AND {filtro_cbo()}

    UNION ALL
    SELECT 'FOR', ano_competencia_movimentacao, mes_competencia_movimentacao, {colunas}
    FROM `{TABELAS}.microdados_movimentacao_fora_prazo`
    WHERE ano >= {ANO_INICIO}
      AND ano_competencia_movimentacao BETWEEN {ANO_INICIO} AND {ANO_FIM}
      AND {filtro_cbo()}

    UNION ALL
    SELECT 'EXC', {ano_exc}, {mes_exc}, {colunas}
    FROM `{TABELAS}.microdados_movimentacao_excluida`
    WHERE ano >= {ANO_INICIO}
      AND {ano_exc} BETWEEN {ANO_INICIO} AND {ANO_FIM}
      AND {filtro_cbo()}
    """


def baixar_microdados() -> pd.DataFrame:
    print("Consultando o BigQuery (pode levar alguns minutos)...")
    ano_exc, mes_exc = colunas_competencia_excluidas()
    df = consultar(montar_sql(ano_exc, mes_exc))
    print(f"  {len(df):,} linhas recebidas")
    return df


def dicionario_codigos() -> tuple[dict, dict]:
    try:
        sql = f"""
        SELECT nome_coluna, chave, valor
        FROM `{TABELAS}.dicionario`
        WHERE id_tabela = 'microdados_movimentacao'
          AND nome_coluna IN ('grau_instrucao', 'sexo')
        """
        d = consultar(sql)
        esc = dict(d.loc[d.nome_coluna == "grau_instrucao", ["chave", "valor"]].values)
        sexo = dict(d.loc[d.nome_coluna == "sexo", ["chave", "valor"]].values)
        if esc and sexo:
            return esc, sexo
    except Exception as erro:
        print(f"  Dicionário indisponível ({erro.__class__.__name__}); usando rótulos padrão")
    return ESCOLARIDADE_PADRAO, SEXO_PADRAO


def obter_ipca() -> pd.DataFrame:
    """Número-índice do IPCA (IBGE/SIDRA, tabela 1737, variável 2266)."""
    try:
        import requests
        url = "https://apisidra.ibge.gov.br/values/t/1737/n1/all/v/2266/p/all"
        dados = requests.get(url, timeout=60).json()[1:]
        linhas = []
        for item in dados:
            periodo = next(v for k, v in item.items()
                           if k.endswith("C") and str(v).isdigit() and len(str(v)) == 6)
            linhas.append({"periodo": periodo, "indice": item["V"]})
        ipca = pd.DataFrame(linhas)
    except Exception as erro:
        if not ARQ_IPCA_LOCAL.exists():
            raise SystemExit(
                f"Não consegui baixar o IPCA ({erro}). Salve um arquivo {ARQ_IPCA_LOCAL} "
                "com as colunas periodo (AAAAMM) e indice."
            )
        print(f"  IPCA do IBGE indisponível; usando {ARQ_IPCA_LOCAL}")
        ipca = pd.read_csv(ARQ_IPCA_LOCAL, dtype={"periodo": str})

    ipca["indice"] = pd.to_numeric(ipca["indice"], errors="coerce")
    ipca["data_mov"] = pd.to_datetime(ipca["periodo"].astype(str), format="%Y%m")
    return ipca[["data_mov", "indice"]].dropna()


def tratar(df: pd.DataFrame, esc: dict, sexo: dict, ipca: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    df["data_mov"] = pd.to_datetime(
        dict(year=df["ano_mov"].astype(int), month=df["mes_mov"].astype(int), day=1)
    )
    df["saldo_movimentacao"] = df["saldo_movimentacao"].astype(int)
    df["sinal"] = df["origem"].map({"MOV": 1, "FOR": 1, "EXC": -1})
    df["efeito"] = df["saldo_movimentacao"] * df["sinal"]

    df["regiao"] = df["sigla_uf"].map(REGIOES)
    df["familia_cbo"] = df["cbo_2002"].astype(str).str[:4]
    df["familia_cbo_nome"] = df["familia_cbo"].map(FAMILIAS_CBO_TI)
    df["escolaridade"] = df["grau_instrucao"].astype(str).map(esc).fillna("Não identificado")
    df["sexo_rotulo"] = df["sexo"].astype(str).map(sexo).fillna("Não identificado")

    base = ipca.loc[ipca["data_mov"] == pd.Timestamp(DEFLACIONAR_PARA + "-01"), "indice"]
    if base.empty:
        raise SystemExit(f"IPCA de {DEFLACIONAR_PARA} não encontrado; ajuste DEFLACIONAR_PARA.")
    df = df.merge(ipca, on="data_mov", how="left")
    df["salario_real"] = df["salario_mensal"] * (base.iloc[0] / df["indice"])
    df = df.drop(columns="indice")

    df["admissao_valida"] = (
        df["origem"].isin(["MOV", "FOR"])
        & (df["saldo_movimentacao"] == 1)
        & (df["salario_mensal"] > 0)
    )

    df["salario_outlier"] = False
    adm = df[df["admissao_valida"]]
    for ano, grupo in adm.groupby("ano_mov"):
        inf, sup = grupo["salario_real"].quantile([PERCENTIL_INF, PERCENTIL_SUP])
        fora = grupo.index[(grupo["salario_real"] < inf) | (grupo["salario_real" ] > sup)]
        df.loc[fora, "salario_outlier"] = True

    return df


def saldo_mensal(df: pd.DataFrame) -> pd.DataFrame:
    adm = (df["saldo_movimentacao"] == 1).astype(int) * df["sinal"]
    desl = (df["saldo_movimentacao"] == -1).astype(int) * df["sinal"]
    return (
        df.assign(admissoes=adm, desligamentos=desl)
        .groupby("data_mov")[["admissoes", "desligamentos", "efeito"]].sum()
        .rename(columns={"efeito": "saldo"})
        .reset_index()
    )


def saldo_por_familia(df: pd.DataFrame) -> pd.DataFrame:
    return (
        df.groupby(["ano_mov", "familia_cbo_nome"])["efeito"].sum()
        .unstack("ano_mov").reset_index()
    )


def resumo_salario(df: pd.DataFrame, por: list[str]) -> pd.DataFrame:
    adm = df[df["admissao_valida"] & ~df["salario_outlier"]]
    return (
        adm.groupby(por)
        .agg(n=("salario_real", "size"),
             mediana_nominal=("salario_mensal", "median"),
             mediana_real=("salario_real", "median"))
        .round(2).reset_index()
    )


def main():
    PASTA_SAIDA.mkdir(exist_ok=True)
    atualizar = "--atualizar" in sys.argv

    if ARQ_MICRODADOS.exists() and not atualizar:
        print(f"Usando base já salva em {ARQ_MICRODADOS} (use --atualizar para baixar de novo)")
        base = pd.read_parquet(ARQ_MICRODADOS)
    else:
        brutos = baixar_microdados()
        esc, sexo = dicionario_codigos()
        print("Baixando IPCA...")
        ipca = obter_ipca()
        print("Tratando...")
        base = tratar(brutos, esc, sexo, ipca)
        base.to_parquet(ARQ_MICRODADOS, index=False)

    tabelas = {
        "saldo_mensal": saldo_mensal(base),
        "saldo_familia_ano": saldo_por_familia(base),
        "salario_ano": resumo_salario(base, ["ano_mov"]),
        "salario_ano_regiao": resumo_salario(base, ["ano_mov", "regiao"]),
        "salario_ano_familia": resumo_salario(base, ["ano_mov", "familia_cbo_nome"]),
        "salario_ano_escolaridade": resumo_salario(base, ["ano_mov", "escolaridade"]),
        "linhas_por_origem": base.groupby(["ano_mov", "origem"]).size()
                                 .unstack("origem", fill_value=0).reset_index(),
    }

    for nome, tabela in tabelas.items():
        tabela.to_csv(PASTA_SAIDA / f"{nome}.csv", index=False)

    with pd.ExcelWriter(PASTA_SAIDA / "caged_ti_resumos.xlsx") as excel:
        for nome, tabela in tabelas.items():
            tabela.to_excel(excel, sheet_name=nome[:31], index=False)

    print("\nPronto! Arquivos em saida/:")
    print(f"  caged_ti_microdados.parquet  ({len(base):,} linhas)")
    print("  caged_ti_resumos.xlsx        (uma aba por tabela-resumo)")
    print("  *.csv                        (as mesmas tabelas em CSV)")
    print("\nConferência – linhas por origem:")
    print(tabelas["linhas_por_origem"].to_string(index=False))


if __name__ == "__main__":
    main()
