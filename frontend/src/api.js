// Chiamate al backend (/api, inoltrato da nginx o dal proxy di Vite)

async function richiesta(percorso, opzioni = {}) {
  let risposta;
  try {
    risposta = await fetch(`/api${percorso}`, {
      headers: { "Content-Type": "application/json" },
      ...opzioni,
    });
  } catch {
    throw new Error("Impossibile contattare il server. Controlla che il backend sia avviato e riprova.");
  }
  if (!risposta.ok) {
    let dettaglio = "";
    try {
      const corpo = await risposta.json();
      dettaglio = typeof corpo.detail === "string" ? corpo.detail : "";
    } catch {
      // corpo non JSON (es. pagina di errore di nginx)
    }
    if (risposta.status === 504) {
      dettaglio = "Il server non ha risposto in tempo.";
    } else if (risposta.status === 502 || risposta.status === 503) {
      dettaglio = "Il backend non è raggiungibile. Controlla che sia avviato e riprova.";
    }
    throw new Error(dettaglio || `Errore del server (HTTP ${risposta.status}). Riprova tra poco.`);
  }
  return risposta.status === 204 ? null : risposta.json();
}

export const elencaConversazioni = () => richiesta("/conversations");

export const creaConversazione = () => richiesta("/conversations", { method: "POST", body: "{}" });

export const leggiConversazione = (id) => richiesta(`/conversations/${id}`);

export const rinominaConversazione = (id, title) =>
  richiesta(`/conversations/${id}`, { method: "PATCH", body: JSON.stringify({ title }) });

export const eliminaConversazione = (id) => richiesta(`/conversations/${id}`, { method: "DELETE" });

export const inviaMessaggio = (id, content) =>
  richiesta(`/conversations/${id}/messages`, { method: "POST", body: JSON.stringify({ content }) });
