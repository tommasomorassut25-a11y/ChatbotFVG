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
        <p className="sopratitolo">Conversazione</p>
        <h2 title={conversazione.title}>{conversazione.title}</h2>
        <Onde />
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

// Onde decorative animate in fondo alla testata (tema Mare)
function Onde() {
  return (
    <div className="onde" aria-hidden="true">
      <svg className="lenta" height="40" viewBox="0 0 1600 40" preserveAspectRatio="none">
        <path className="dietro" d="M0 20 C100 6 200 6 300 20 S500 34 600 20 S800 6 900 20 S1100 34 1200 20 S1400 6 1500 20 L1600 20 V40 H0Z" />
      </svg>
      <svg height="30" viewBox="0 0 1600 30" preserveAspectRatio="none">
        <path className="davanti" d="M0 15 C133 3 266 3 400 15 S666 27 800 15 S1066 3 1200 15 S1466 27 1600 15 V30 H0Z" />
      </svg>
    </div>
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
