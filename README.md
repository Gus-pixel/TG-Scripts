# Mercado formal e mercado declarado: TI no Brasil (2023–2025)

Scripts do Trabalho de Graduação de **Tiago Daniel dos Santos** e **Gustavo Ramos**, sob orientação do Prof. José Augusto Dias Mome (Curso Superior de Tecnologia em
Análise e Desenvolvimento de Sistemas, FATEC Indaiatuba, 2026):

> *Mercado formal e mercado declarado: uma análise comparativa da remuneração e do perfil
> tecnológico de profissionais de TI no Brasil (2023–2025) a partir do Novo CAGED e do
> Stack Overflow Developer Survey.*

O trabalho compara o salário de admissão registrado no **Novo CAGED** com a remuneração declarada
por desenvolvedores brasileiros no **Stack Overflow Developer Survey** e decompõe a diferença entre
as duas fontes.

## Fontes de dados

| Fonte | Onde obter | Acesso usado no TG |
|---|---|---|
| Novo CAGED (MOV, FOR, EXC) | Base dos Dados no Google BigQuery, conjunto `basedosdados.br_me_caged` | 12/10/2026 |
| Stack Overflow Developer Survey 2023, 2024 e 2025 | <https://survey.stackoverflow.co> (arquivos CSV de cada edição) | 12/10/2026 |
| IPCA (número-índice, tabela 1737) | API do SIDRA/IBGE, baixada pelo próprio script | 12/10/2026 |

Os dados não estão neste repositório (veja `.gitignore`). As movimentações de 2025 do CAGED ainda
podem receber declarações fora do prazo, por isso uma nova extração pode gerar números
ligeiramente diferentes.

## Ordem de execução (Google Colab ou local)

| # | Script | O que faz | Principais saídas |
|---|---|---|---|
| 1 | `montar_base_caged.py` | Consulta o BigQuery, combina MOV + FOR − EXC, rotula, deflaciona pelo IPCA e marca valores extremos (percentis 0,5 e 99,5) | `saida/caged_ti_microdados.parquet`, `saida/caged_ti_resumos.xlsx` |
| 2 | `validar_base_caged.py` | Nove verificações de consistência (Quadro 4 do TG) | `saida/caged_ti_validacao.xlsx` |
| 3 | `montar_base_survey.py` | Filtra o Brasil, harmoniza as três edições, converte (÷ 13,33) e deflaciona a remuneração | `saida/survey/survey_br.parquet`, `survey_br_tecnologias.parquet`, `survey_resumos.xlsx` |
| 4 | `triangular_fontes.py` | Comparação direta, decomposição por reponderação e regressão MQO (Tabelas 6 e 7, Figuras 5 e 6) | `saida/triangulacao/` |
| 5 | `figuras_capitulo3.py` | Figuras 2 a 4 e tabelas do Capítulo III | `saida/capitulo3/` |
| 6 | `sensibilidade.py` | Testes de sensibilidade, tabelas alternativas DevType→CBO, bootstrap, desligamentos, CBO de 6 dígitos e composição (seção 3.3.4, Tabelas 8 e 9, Figura 1) | `saida/sensibilidade/sensibilidade.xlsx` |

### No Google Colab

```python
from google.colab import auth
auth.authenticate_user()
%env PROJETO_GCP=seu-projeto-no-google-cloud
!pip install -r requirements.txt
%run montar_base_caged.py
%run validar_base_caged.py
# coloque os CSVs do Survey em SURVEY/ com os nomes "results 2023.txt", "results 2024.txt", "results 2025.txt"
%run montar_base_survey.py
%run triangular_fontes.py
%run figuras_capitulo3.py
%run sensibilidade.py
```

### Localmente

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export PROJETO_GCP=seu-projeto-no-google-cloud
python montar_base_caged.py          # use --atualizar para baixar de novo
python validar_base_caged.py
python montar_base_survey.py
python triangular_fontes.py
python figuras_capitulo3.py
python sensibilidade.py
```

`montar_base_caged.py` reaproveita `saida/caged_ti_microdados.parquet` se ele já existir. Os
scripts 2 a 6 não acessam a internet: leem apenas os arquivos em `saida/`.

## Parâmetros principais

- Famílias CBO de TI: 1425, 2122, 2123, 2124, 3171, 3172.
- Deflação: IPCA, valores em reais de dezembro de 2025.
- CAGED: admissões MOV e FOR com saldo +1 e salário > 0; comparações salariais só com jornada
  ≥ 40 h, sem trabalho intermitente ou parcial.
- Survey: remuneração anual ÷ 13,33; respostas em reais entre R$ 1 mil e R$ 25 mil por ano
  tratadas como prováveis valores mensais e excluídas; percentis 1 e 99 por ano.
- Recorte comparável do Survey: desenvolvedor profissional, vínculo "Empregado", pago em reais.
- Bootstrap: semente 42; 1.000 reamostragens para as razões e 500 para a decomposição.

## Versão citada no TG

A versão usada no trabalho está marcada com a tag `v1.0-tg`. Para citar ou reproduzir exatamente
os números do TG, use essa tag:

```bash
git checkout v1.0-tg
```

## Licença

Código sob a licença MIT (arquivo `LICENSE`). Os dados pertencem às respectivas fontes
(Ministério do Trabalho e Emprego, Base dos Dados, Stack Overflow e IBGE) e seguem os termos
de uso de cada uma.
