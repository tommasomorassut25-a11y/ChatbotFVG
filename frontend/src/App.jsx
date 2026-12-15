import { useCallback, useEffect, useState } from "react";
import {
  creaConversazione,
  elencaConversazioni,
  eliminaConversazione,
  inviaMessaggio,
  leggiConversazione,
  rinominaConversazione,
} from "./api.js";
import ElencoConversazioni from "./components/ElencoConversazioni.jsx";
import Conversazione from "./components/Conversazione.jsx";

// Pagina in due aree (sezione 5 della traccia): elenco delle conversazioni a sinistra,
// conversazione selezionata a destra
export default function App() {
  const [conversazioni, setConversazioni] = useState([]);
  const [selezionata, setSelezionata] = useState(null); // conversazione completa con i messaggi
  const [inAttesa, setInAttesa] = useState(null); // id della conversazione che aspetta la risposta
  const [errori, setErrori] = useState({}); // errori locali (server irraggiungibile) per conversazione
  const [avviso, setAvviso] = useState(""); // errore delle operazioni sull'elenco

  const aggiornaElenco = useCallback(async () => {
    try {
      setConversazioni(await elencaConversazioni());
      setAvviso("");
    } catch (e) {
      setAvviso(e.message);
    }
  }, []);

  useEffect(() => {
    aggiornaElenco();
  }, [aggiornaElenco]);

  async function apri(id) {
    try {
      setSelezionata(await leggiConversazione(id));
      setAvviso("");
    } catch (e) {
      setAvviso(e.message);
    }
  }

  async function nuova() {
    try {
      const conv = await creaConversazione();
      setSelezionata({ ...conv, messages: [] });
      await aggiornaElenco();
    } catch (e) {
      setAvviso(e.message);
    }
  }

  async function rinomina(id, titolo) {
    try {
      const conv = await rinominaConversazione(id, titolo);
      setSelezionata((s) => (s && s.id === id ? { ...s, title: conv.title } : s));
      await aggiornaElenco();
    } catch (e) {
      setAvviso(e.message);
    }
  }

  async function elimina(id) {
    try {
      await eliminaConversazione(id);
      setSelezionata((s) => (s && s.id === id ? null : s));
      await aggiornaElenco();
    } catch (e) {
      setAvviso(e.message);
    }
  }

  async function invia(testo) {
    if (!selezionata || inAttesa) return;
    const id = selezionata.id;
    const temporaneo = {
      id: `locale-${Date.now()}`,
      role: "user",
      content: testo,
      created_at: new Date().toISOString(),
    };
    setSelezionata((s) => ({ ...s, messages: [...s.messages, temporaneo] }));
    // Titolo provvisorio dal primo messaggio (come il backend) senza aspettare la risposta dell'agente
    if (selezionata.messages.length === 0) {
      const titolo = testo.replace(/\s+/g, " ");
      const provvisorio = (c) => (c.id === id && c.title === "Nuova conversazione" ? { ...c, title: titolo } : c);
      setConversazioni((cs) => cs.map(provvisorio));
      setSelezionata(provvisorio);
    }
    setErrori((e) => ({ ...e, [id]: null }));
    setInAttesa(id);
    let erroreLocale = null;
    try {
      await inviaMessaggio(id, testo);
    } catch (e) {
      erroreLocale = e.message;
    }
    // Ricarica dal database: messaggi salvati, titolo aggiornato
    try {
      const conv = await leggiConversazione(id);
      setSelezionata((s) => (s && s.id === id ? conv : s));
    } catch (e) {
      erroreLocale = erroreLocale || e.message;
    }
    if (erroreLocale) {
      setErrori((e) => ({ ...e, [id]: erroreLocale }));
    }
    setInAttesa(null);
    aggiornaElenco();
  }

  return (
    <div className="app">
      <ElencoConversazioni
        conversazioni={conversazioni}
        selezionataId={selezionata?.id}
        avviso={avviso}
        onNuova={nuova}
        onApri={apri}
        onRinomina={rinomina}
        onElimina={elimina}
      />
      <Conversazione
        conversazione={selezionata}
        inAttesa={inAttesa !== null && inAttesa === selezionata?.id}
        bloccata={inAttesa !== null}
        erroreLocale={selezionata ? errori[selezionata.id] : null}
        onInvia={invia}
        onNuova={nuova}
      />
    </div>
  );
}
