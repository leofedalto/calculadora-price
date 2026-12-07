# Calculadora PRICE - Amortizacao de faturas negociadas

Aplicacao CLI em Python 3.11+ para simular a amortizacao de faturas de origem
em acordos de parcelamento identificados pelo `CodImovel`.

## Instalacao

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Configure as variaveis de ambiente, ou crie um arquivo `.env` na raiz:

```env
DB_DIALECT=mysql+pymysql
DB_HOST=192.168.30.224
DB_PORT=3306
DB_USER=consultas
DB_PASSWORD=senha

# Opcional: fallback para desenvolvimento/testes.
DB_NAME=
```

Na execucao normal, `DB_NAME` nao e obrigatorio. O banco e selecionado
automaticamente pelos dois ultimos digitos do `CodImovel`.

Mapeamento atual:

| Sufixo CodImovel | Banco |
|---|---|
| 01 | cclpbc |
| 02 | cclpita |
| 03 | cclpjve |
| 04 | cclpsj |
| 05 | cclpipm |
| 06 | cclpsfs |
| 07 | cclprds |

Exemplo: `CodImovel = 9009403` usa o sufixo `03` e seleciona o banco
`cclpjve`.

Se o banco for resolvido pelo `CodImovel`, a string e criada com SQLAlchemy a
partir do formato:

```text
{DB_DIALECT}://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{BANCO_DERIVADO}
```

Se o banco nao for informado internamente, `DB_NAME` pode ser usado como
fallback para desenvolvimento ou testes.

Drivers comuns:

- Oracle: instale `oracledb`
- MySQL/MariaDB: instale `pymysql`
- PostgreSQL: instale `psycopg2-binary`
- SQL Server: instale `pyodbc`

## Execucao

```powershell
python app.py
```

A aplicacao solicita:

- `CodImovel`

Depois de informar o `CodImovel`, o terminal exibe o sufixo identificado e o
banco selecionado. A senha e a string completa de conexao nunca sao exibidas.

Em seguida, executa:

- `query/busca_NrLoteParc.sql`

Esse SQL retorna os parcelamentos com parcelas em aberto para o imovel:

- `CodImovel`
- `NrLoteParc`
- `ObservCob`
- `QtdParcelasAbertas`

Se nao houver parcelamentos em aberto, o fluxo e encerrado com uma mensagem
amigavel. Se houver apenas um parcelamento, o `NrLoteParc` e selecionado
automaticamente. Se houver mais de um, o CLI lista as negociacoes encontradas e
solicita a escolha do usuario.

Depois da definicao do `NrLoteParc`, a simulacao executa:

- `query/faturas_negociadas.sql`
- `query/parcelas_negociacao.sql`

Os SQLs devem usar binds nomeados `:CodImovel` e `:NrLoteParc`. A camada de
repositorio tambem adapta filtros antigos com valores fixos logo apos
`CodImovel =` e `NrLoteParc =`, sempre usando parametros do SQLAlchemy na
execucao.

## Interface Web com Streamlit

A interface web interna fica em `app_streamlit.py` e usa a mesma regra de
negocio da CLI.

Instale as dependencias:

```powershell
pip install -r requirements.txt
```

Execute localmente:

```powershell
streamlit run app_streamlit.py
```

Execute em um servidor Windows acessivel na rede interna:

```powershell
streamlit run app_streamlit.py --server.address 0.0.0.0 --server.port 8501
```

Acesse pelo navegador:

```text
http://NOME-DO-SERVIDOR:8501
```

Variaveis de ambiente necessarias:

- `DB_DIALECT`
- `DB_HOST`
- `DB_PORT`
- `DB_USER`
- `DB_PASSWORD`

`DB_NAME` e opcional e serve apenas como fallback para desenvolvimento ou
testes. Na execucao normal, o banco e selecionado automaticamente pelos dois
ultimos digitos do `CodImovel`.

A interface:

- solicita apenas `CodImovel`;
- valida o `CodImovel` antes de consultar;
- exibe o sufixo do `CodImovel` e o banco selecionado;
- busca os parcelamentos em aberto com `query/busca_NrLoteParc.sql`;
- seleciona automaticamente o lote quando houver apenas um parcelamento;
- exige selecao via interface quando houver multiplos parcelamentos;
- nao exibe senha, usuario, host completo nem string de conexao;
- usa os SQLs existentes com parametros nomeados;
- mostra resultados em abas;
- permite baixar CSVs e um Excel unico com multiplas abas;
- grava logs de uso em `logs/app_streamlit.log`.

Recomendacoes para producao interna:

- executar como servico do Windows;
- restringir acesso por firewall ou rede interna;
- usar usuario de banco somente leitura;
- considerar proxy reverso e HTTPS no IIS posteriormente.

## Regra financeira implementada

Saldo individual do lancamento:

```text
SaldoLancamento = VlrTarifa + Acrescimos + Honorarios
```

Registros com `OrigemLancto = I` sao creditos do cliente e reduzem o montante
negociado. Os demais registros sao debitos negociados.

```text
DebitosNegociados = soma(SaldoLancamento dos registros com OrigemLancto diferente de I)
CreditosCliente = soma(SaldoLancamento dos registros com OrigemLancto = I)
PrincipalLiquidoNegociado = DebitosNegociados - CreditosCliente
```

Parcela paga:

- `DataPagamento` preenchida; ou
- `Situacao` em `PAGA`, `PAGO`, `BAIXADA`, `BAIXADO`, `LIQUIDADA`, `LIQUIDADO`.

Amortizacao do principal:

```text
AmortizacaoPrincipal = VlrParcela - VlrAcrescimoComp
```

`VlrAcrescimoAtraso` nao amortiza principal. Nesta primeira versao,
`VlrCobrado` nao altera a amortizacao; a regra usa o valor da parcela menos o
acrescimo compensatorio. Parcelas sem pagamento nao amortizam principal, mesmo
que estejam vencidas.

O total disponivel para baixa dos debitos e:

```text
TotalDisponivelParaBaixa = CreditosCliente + AmortizacaoPrincipalDasParcelasPagas
```

As faturas de debito sao baixadas em ordem cronologica de vencimento, das mais
antigas para as mais novas dentro do grupo de prioridade da origem do
lancamento, ate esgotar o total disponivel para baixa.

## Tratamento de creditos do cliente - OrigemLancto = I

Registros com `OrigemLancto = I` representam creditos do cliente existentes no
momento da negociacao. Embora os valores sejam gravados sem sinal na base de
dados, para fins de calculo esses lancamentos sao tratados como creditos e
reduzem o montante negociado.

Esses registros nao sao classificados como faturas liquidadas, parciais ou
abertas. Eles sao apresentados separadamente como creditos aplicados na
negociacao.

```text
PrincipalLiquidoNegociado = DebitosNegociados - CreditosCliente
TotalDisponivelParaBaixa = CreditosCliente + AmortizacaoPrincipalDasParcelasPagas
```

Se o total disponivel para baixa exceder o total de debitos negociados, todas
as faturas de debito serao liquidadas, a baixa sera limitada ao total dos
debitos e o excedente sera exibido como alerta.

## Criterio de priorizacao da baixa das faturas

A amortizacao das parcelas pagas e aplicada as faturas negociadas obedecendo a
seguinte prioridade:

1. Faturas com `OrigemLancto = J`
2. Faturas com `OrigemLancto = S`
3. Faturas com qualquer outra `OrigemLancto`

Dentro de cada grupo, a baixa ocorre por `DataVencimento` crescente, da fatura
mais antiga para a mais nova. Essa regra substitui a ordenacao anterior
exclusivamente cronologica.

## Saidas CSV

Os arquivos sao gravados em `output/`:

- `faturas_origem.csv`
- `parcelas_negociacao.csv`
- `memoria_amortizacao.csv`
- `faturas_baixadas.csv`
- `faturas_em_aberto.csv`
- `faturas_liquidadas.csv`
- `faturas_parciais.csv`
- `faturas_com_saldo_remanescente.csv`
- `creditos_aplicados.csv`
- `resumo_negociacao.csv`

## Testes

```powershell
python -m unittest discover -s tests
```
