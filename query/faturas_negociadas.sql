/* Obtem as faturas negociadas, buscando por CodImovel e NrLoteParc */
SELECT
	HC.CodImovel,
	HC.NrLoteParc,
	HC.MesFaturamento,
	HC.OrigemLancto,
	HC.DataVencimento,
	HC.DataCobranca AS DataNegociacao,
	HC.VlrTarifa,
	IF(HC.VlrAcrescimoCob = 0, HC.VlrAcrescimo, HC.VlrAcrescimoCob) + HC.VlrTransito AS Acrescimos,
	HC.VlrJudicialCob + HC.VlrRemuneracao AS Honorarios
FROM
	HisCobranca HC
WHERE
	HC.CodImovel = :CodImovel
	AND HC.NrLoteParc = :NrLoteParc
	AND HC.CodBaixa = 5;
