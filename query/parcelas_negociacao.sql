/* Obtem as Parcelas geradas em uma negociação, pagas e em aberto, com base em CodImovel e NrLoteParc  */
SELECT
	HC.CodImovel,
	HC.NrLoteParc,
	HC.NrParcela,
	HC.OrigemLancto,
	HC.DataVencimento,
	HC.DataCobranca AS DataPagamento,
	HC.VlrTarifa + VlrCustaJud + IF(HC.ParcAssessoria = 'S', HC.VlrRemuneracao, 0) AS VlrParcela,
	HC.VlrAcrescimoComp,
	HC.PerCDI + HC.PerJuroComp AS Percentual_Juros_Comp,
	HC.VlrAcrescimoCob AS Acrescimos_Atraso_Parcela,
	HC.VlrCobrado
FROM
	HisCobranca HC
WHERE
	HC.CodImovel = :CodImovel
	AND HC.NrLoteParc = :NrLoteParc
	AND HC.OrigemLancto = 'P'
	AND HC.CodBaixa NOT IN (27, 28, 29) -- Ignora os recebimentos por cartão de crédito e débito, olhando apenas para a Baixa Cartal (30) da P original.
UNION
SELECT 
	C.CodImovel,
	C.NrLoteParc,
	C.NrParcela,
	C.OrigemLancto,
	C.DataVencimento,
	NULL AS DataPagamento,
	(C.VlrTarifa + C.VlrCustaJud + IF(C.ParcAssessoria = 'S', C.VlrRemuneracao, 0)) AS VlrParcela,
	C.VlrAcrescimoComp,
	(C.PerCDI + C.PerJuroComp) AS Percentual_Juros_Comp,
	C.VlrAcrescimo AS Acrescimos_Atraso_Parcela,
	0 AS VlrCobrado	 
FROM 
	Cobranca C
WHERE 
	C.CodImovel = :CodImovel 
	AND C.NrLoteParc = :NrLoteParc
	AND C.OrigemLancto = 'P';
