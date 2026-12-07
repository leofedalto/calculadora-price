SELECT 
	C.CodImovel,
	C.NrLoteParc,
	C.ObservCob,
	COUNT(C.NrCobranca) AS QtdParcelasAbertas
FROM 
	Cobranca C
WHERE 
	C.OrigemLancto = 'P'
	AND C.CodImovel = :CodImovel
GROUP BY
	C.CodImovel,
	C.NrLoteParc;
