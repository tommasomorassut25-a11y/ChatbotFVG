import { useState } from "react";
import aquila from "../assets/aquila-fvg.svg";

// Area sinistra: pulsante "Nuova conversazione" ed elenco dalla più recente (ordine dato dal backend)
export default function ElencoConversazioni({
  conversazioni,
  selezionataId,
  avviso,
  onNuova,
  onApri,
  onRinomina,
  onElimina,
}) {
  return (
    <aside className="elenco">
      <div className="elenco-testa">
        <div className="marchio">
          {/* Aquila d'oro della bandiera del Friuli Venezia Giulia (Wikimedia Commons, pubblico dominio) */}
          <img src={aquila} width="40" height="42" alt="" />
          <div>
            <h1>Assistente di viaggio FVG</h1>
            <small>mare · montagna · borghi</small>
          </div>
        </div>
        <button className="pulsante-primario" onClick={onNuova}>
          + Nuova conversazione
        </button>
      </div>
      {avviso && <p className="avviso" role="alert">{avviso}</p>}
      <nav aria-label="Conversazioni">
        {conversazioni.length === 0 && <p className="vuoto">Nessuna conversazione</p>}
        <ul>
          {conversazioni.map((c) => (
            <VoceConversazione
              key={c.id}
              conversazione={c}
              attiva={c.id === selezionataId}
              onApri={onApri}
              onRinomina={onRinomina}
              onElimina={onElimina}
            />
          ))}
        </ul>
      </nav>
    </aside>
  );
}

function VoceConversazione({ conversazione, attiva, onApri, onRinomina, onElimina }) {
  const [modifica, setModifica] = useState(false);
  const [titolo, setTitolo] = useState(conversazione.title);
  const [conferma, setConferma] = useState(false);

  function salva() {
    const nuovo = titolo.trim();
    setModifica(false);
    if (nuovo && nuovo !== conversazione.title) onRinomina(conversazione.id, nuovo);
    else setTitolo(conversazione.title);
  }

  if (modifica) {
    return (
      <li className="voce attiva">
        <input
          className="rinomina"
          value={titolo}
          autoFocus
          maxLength={200}
          aria-label="Nuovo titolo"
          onChange={(e) => setTitolo(e.target.value)}
          onBlur={salva}
          onKeyDown={(e) => {
            if (e.key === "Enter") salva();
            if (e.key === "Escape") {
              setTitolo(conversazione.title);
              setModifica(false);
            }
          }}
        />
      </li>
    );
  }

  return (
    <li className={`voce${attiva ? " attiva" : ""}`}>
      <button
        className="voce-titolo"
        aria-current={attiva ? "true" : undefined}
        title={conversazione.title}
        onClick={() => onApri(conversazione.id)}
      >
        {conversazione.title}
      </button>
      {conferma ? (
        <span className="voce-azioni visibili">
          <button className="azione pericolo" onClick={() => onElimina(conversazione.id)}>
            Elimina
          </button>
          <button className="azione" onClick={() => setConferma(false)}>
            Annulla
          </button>
        </span>
      ) : (
        <span className="voce-azioni">
          <button
            className="azione"
            aria-label="Rinomina"
            title="Rinomina"
            onClick={() => {
              setTitolo(conversazione.title);
              setModifica(true);
            }}
          >
            ✎
          </button>
          <button className="azione" aria-label="Elimina" title="Elimina" onClick={() => setConferma(true)}>
            🗑
          </button>
        </span>
      )}
    </li>
  );
}
