# Test della conversione di un ErroreStrumento in risultato JSON.
from mcp_server.errori import ErroreStrumento, risultato_errore


def test_risultato_errore_con_extra():
    # Codice, messaggio e campi extra finiscono tutti nel dict del risultato
    e = ErroreStrumento("fuori_regione", "msg", candidati=[])
    assert risultato_errore(e) == {"errore": "fuori_regione", "messaggio": "msg", "candidati": []}
