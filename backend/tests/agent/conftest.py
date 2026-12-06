# Sostituti finti per i test dell'agente: modello senza LM Studio e strumenti senza server MCP.
# I test si eseguono dalla cartella backend/: pytest aggiunge backend/ a sys.path (import `app.agent...`).
import json

import pytest
from langchain_core.tools import StructuredTool


class ModelloFinto:
    # Modello che restituisce in ordine le risposte preparate e registra i messaggi ricevuti
    def __init__(self, risposte: list):
        self.risposte = list(risposte)  # AIMessage, oggetti strutturati o eccezioni da sollevare
        self.chiamate = []  # liste di messaggi ricevute a ogni invoke
        self.strumenti = None  # strumenti passati a bind_tools
        self.schema = None  # schema passato a with_structured_output

    def bind_tools(self, strumenti, **kw) -> "ModelloFinto":
        # Come ChatOpenAI.bind_tools: ricorda gli strumenti e restituisce un modello utilizzabile
        self.strumenti = strumenti
        return self

    def with_structured_output(self, schema, **kw) -> "ModelloFinto":
        # Come ChatOpenAI.with_structured_output: ricorda lo schema
        self.schema = schema
        return self

    def invoke(self, messaggi, *args, **kw):
        # Registra i messaggi e restituisce la prossima risposta (o solleva l'eccezione preparata)
        self.chiamate.append(list(messaggi))
        if not self.risposte:
            raise AssertionError("ModelloFinto: nessuna risposta preparata per questa chiamata")
        risposta = self.risposte.pop(0)
        if isinstance(risposta, BaseException):
            raise risposta
        return risposta

    async def ainvoke(self, messaggi, *args, **kw):
        # Versione asincrona con lo stesso comportamento
        return self.invoke(messaggi, *args, **kw)


class StrumentiFinti:
    # Strumenti meteo, distanza e cerca_luoghi con risposte programmabili per nome
    def __init__(self):
        # Risposta di default di ogni strumento (dict JSON) o eccezione da sollevare
        self.risposte = {
            "meteo": {"localita": "Udine", "provincia": "Udine", "data": "2026-11-25",
                      "temperatura_min": 4.1, "temperatura_max": 11.3, "probabilita_precipitazione": 80,
                      "descrizione": "pioggia moderata",
                      "unita": {"temperatura": "°C", "probabilita_precipitazione": "%"},
                      "fonte": "Open-Meteo", "errore": None, "messaggio": None},
            "distanza": {"da": {"localita": "Udine", "provincia": "Udine"},
                         "a": {"localita": "Trieste", "provincia": "Trieste"},
                         "km": 62.6, "tipo": "linea_d_aria", "errore": None, "messaggio": None},
            "cerca_luoghi": {"risultati": [{"testo": "[DATO DI PROVA] Tempietto Longobardo.",
                                            "localita": "Cividale del Friuli", "sezione": "Cosa vedere",
                                            "url": "https://it.wikivoyage.org/wiki/Cividale_del_Friuli",
                                            "punteggio": 0.8}],
                             "errore": None, "messaggio": None},
        }
        self.chiamate = []  # (nome, argomenti) di ogni esecuzione
        self.lista = [self._crea("meteo", self._meteo), self._crea("distanza", self._distanza),
                      self._crea("cerca_luoghi", self._cerca_luoghi)]

    def _rispondi(self, nome: str, argomenti: dict) -> str:
        # Registra la chiamata e restituisce il JSON preparato (come il testo restituito dagli adattatori MCP)
        self.chiamate.append((nome, argomenti))
        risposta = self.risposte[nome]
        if isinstance(risposta, BaseException):
            raise risposta
        return json.dumps(risposta, ensure_ascii=False)

    def _meteo(self, localita: str = "", data: str = "") -> str:
        return self._rispondi("meteo", {"localita": localita, "data": data})

    def _distanza(self, da: str = "", a: str = "") -> str:
        return self._rispondi("distanza", {"da": da, "a": a})

    def _cerca_luoghi(self, query: str, localita: str = "", sezione: str = "", k: int = 5) -> str:
        return self._rispondi("cerca_luoghi", {"query": query, "localita": localita, "sezione": sezione, "k": k})

    @staticmethod
    def _crea(nome: str, funzione) -> StructuredTool:
        # StructuredTool con nome e parametri come quelli del server MCP
        return StructuredTool.from_function(func=funzione, name=nome, description=f"Strumento finto {nome}.")


@pytest.fixture
def strumenti_finti() -> StrumentiFinti:
    # Strumenti finti nuovi per ogni test (risposte modificabili via .risposte)
    return StrumentiFinti()
