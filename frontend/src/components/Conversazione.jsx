import { useEffect, useRef, useState } from "react";
import Messaggio from "./Messaggio.jsx";

// Area destra: messaggi in ordine cronologico, indicatore di attesa e campo di inserimento
export default function Conversazione({ conversazione, inAttesa, bloccata, erroreLocale, onInvia, onNuova }) {
  const fondo = useRef(null);
  const messaggi = conversazione?.messages ?? [];

  useEffect(() => {
    fondo.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messaggi.length, inAttesa, erroreLocale]);

  if (!conversazione) {
    return (
      <main className="conversazione benvenuto">
        <div>
          <h2>Benvenuto!</h2>
          <p>
            Chiedimi del meteo, dei luoghi da visitare e delle distanze tra le località del Friuli Venezia Giulia.
          </p>
          <button className="pulsante-primario" onClick={onNuova}>
            + Nuova conversazione
          </button>
        </div>
      </main>
    );
  }

  // Le scelte dei filtri sono cliccabili solo sull'ultima risposta
  const ultimo = messaggi[messaggi.length - 1];

  return (
    <main className="conversazione">
      <header className="conversazione-testa">
        <h2 title={conversazione.title}>{conversazione.title}</h2>
      </header>
      <div className="messaggi" aria-live="polite">
        {messaggi.length === 0 && !inAttesa && (
          <p className="vuoto">Scrivi la prima domanda, ad esempio: "Che tempo farà sabato a Cividale?"</p>
        )}
        {messaggi.map((m) => (
          <Messaggio
            key={m.id}
            messaggio={m}
            sceltaAttiva={m === ultimo && !bloccata}
            onScegli={onInvia}
          />
        ))}
        {inAttesa && (
          <div className="messaggio assistente attesa" role="status">
            <span className="puntini" aria-hidden="true">
              <span />
              <span />
              <span />
            </span>
            L'assistente sta elaborando la risposta…
          </div>
        )}
        {erroreLocale && !inAttesa && (
          <div className="messaggio assistente errore" role="alert">
            <strong>Errore:</strong> {erroreLocale}
          </div>
        )}
        <div ref={fondo} />
      </div>
      <Inserimento bloccata={bloccata} onInvia={onInvia} conversazioneId={conversazione.id} />
    </main>
  );
}

function Inserimento({ bloccata, onInvia, conversazioneId }) {
  const [testo, setTesto] = useState("");
  const campo = useRef(null);

  useEffect(() => {
    if (!bloccata) campo.current?.focus();
  }, [bloccata, conversazioneId]);

  function invia() {
    const pulito = testo.trim();
    if (!pulito || bloccata) return;
    setTesto("");
    onInvia(pulito);
  }

  return (
    <form
      className="inserimento"
      onSubmit={(e) => {
        e.preventDefault();
        invia();
      }}
    >
      <textarea
        ref={campo}
        value={testo}
        rows={1}
        maxLength={4000}
        placeholder={bloccata ? "Attendi la risposta…" : "Scrivi un messaggio (Invio per inviare, Maiusc+Invio per andare a capo)"}
        aria-label="Messaggio"
        disabled={bloccata}
        onChange={(e) => setTesto(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            invia();
          }
        }}
      />
      <button type="submit" className="pulsante-primario" disabled={bloccata || !testo.trim()}>
        Invia
      </button>
    </form>
  );
}
