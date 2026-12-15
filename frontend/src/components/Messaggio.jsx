import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

// Un messaggio: utente a destra, assistente a sinistra con Markdown, fonti, filtri proposti e strumenti
export default function Messaggio({ messaggio, sceltaAttiva, onScegli }) {
  const { role, content, error } = messaggio;

  if (role === "user") {
    return <div className="messaggio utente">{content}</div>;
  }

  if (error) {
    return (
      <div className="messaggio assistente errore" role="alert">
        <strong>Errore:</strong> {content || error}
      </div>
    );
  }

  return (
    <div className="messaggio assistente">
      <div className="markdown">
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{ a: (props) => <a {...props} target="_blank" rel="noreferrer" /> }}
        >
          {content}
        </ReactMarkdown>
      </div>
      <Fonti fonti={messaggio.sources} />
      {sceltaAttiva && <FiltriProposti filtri={messaggio.filtri_proposti} onScegli={onScegli} />}
      <Strumenti chiamate={messaggio.tool_calls} />
    </div>
  );
}

function Fonti({ fonti }) {
  if (!fonti?.length) return null;
  return (
    <div className="fonti">
      <span className="etichetta">Fonti</span>
      <ul>
        {fonti.map((f, i) => (
          <li key={i}>
            {f.url ? (
              <a href={f.url} target="_blank" rel="noreferrer">
                {f.documento}
              </a>
            ) : (
              f.documento
            )}
            {f.sezione && <span className="sezione"> — {f.sezione}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

// Scelte per affinare la ricerca: prima la località, poi la sezione; la scelta parte come messaggio
// dell'utente (es. "Aquileia › Cosa vedere")
function FiltriProposti({ filtri, onScegli }) {
  const validi = (filtri ?? []).filter((f) => f && f.localita);
  const [localita, setLocalita] = useState(validi.length === 1 ? validi[0].localita : null);
  if (!validi.length) return null;

  const scelta = validi.find((f) => f.localita === localita);
  const sezioni = scelta?.sezioni ?? [];

  return (
    <div className="filtri">
      <span className="etichetta">Affina la ricerca</span>
      {!scelta ? (
        <>
          <p>Scegli la località:</p>
          <div className="scelte">
            {validi.map((f) => (
              <button
                key={f.localita}
                className="scelta"
                onClick={() => (f.sezioni?.length ? setLocalita(f.localita) : onScegli(f.localita))}
              >
                {f.localita}
              </button>
            ))}
          </div>
        </>
      ) : (
        <>
          <p>
            {validi.length > 1 && (
              <button className="scelta-indietro" onClick={() => setLocalita(null)} aria-label="Cambia località">
                ‹
              </button>
            )}
            <strong>{scelta.localita}</strong>: scegli la sezione:
          </p>
          <div className="scelte">
            {sezioni.map((s) => (
              <button key={s} className="scelta" onClick={() => onScegli(`${scelta.localita} › ${s}`)}>
                {s}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

const ESITI_OK = new Set(["ok"]);

function Strumenti({ chiamate }) {
  if (!chiamate?.length) return null;
  return (
    <details className="strumenti">
      <summary>Strumenti utilizzati ({chiamate.length})</summary>
      <ul>
        {chiamate.map((c, i) => (
          <li key={c.id ?? i}>
            <div className="strumento-riga">
              <code>{c.nome}</code>
              <span className={`esito ${ESITI_OK.has(c.esito) ? "ok" : "ko"}`}>{c.esito}</span>
              {typeof c.durata_ms === "number" && <span className="durata">{c.durata_ms} ms</span>}
            </div>
            {c.argomenti && Object.keys(c.argomenti).length > 0 && (
              <pre className="argomenti">{JSON.stringify(c.argomenti, null, 2)}</pre>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}
