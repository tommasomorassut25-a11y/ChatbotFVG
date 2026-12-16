"""Genera casi_scala.json (livello A). Dispari = taratura, pari = tenuta, per gruppo."""
import json
import sys

P = [
    ("Dove posso mangiare piatti tipici a Trieste?", "Trieste", ["Dove mangiare"]),
    ("Cosa visitare nei dintorni di Trieste?", "Trieste", ["Nei dintorni"]),
    ("Come raggiungo Udine in treno?", "Udine", ["Come arrivare"]),
    ("Dove posso dormire a Udine?", "Udine", ["Dove alloggiare"]),
    ("Cosa c'è da visitare a Pordenone?", "Pordenone", ["Cosa vedere"]),
    ("Quali eventi si tengono a Pordenone?", "Pordenone", ["Eventi e feste"]),
    ("Qual è la storia di Gorizia?", "Gorizia", ["Da sapere"]),
    ("Come si arriva a Gorizia?", "Gorizia", ["Come arrivare"]),
    ("Qual è la storia di Cividale del Friuli?", "Cividale del Friuli", ["Da sapere"]),
    ("Quali feste si celebrano a Cividale?", "Cividale del Friuli", ["Eventi e feste"]),
    ("Dove mangiare ad Aquileia?", "Aquileia", ["Dove mangiare"]),
    ("Cosa vedere vicino ad Aquileia?", "Aquileia", ["Nei dintorni"]),
    ("Cosa vedere a Grado?", "Grado", ["Cosa vedere"]),
    ("Dove alloggiare a Grado?", "Grado", ["Dove alloggiare"]),
    ("Come si arriva a Lignano Sabbiadoro?", "Lignano Sabbiadoro", ["Come arrivare"]),
    ("Cosa fare a Lignano Sabbiadoro?", "Lignano Sabbiadoro", ["Cosa fare"]),
    ("Perché Palmanova ha la forma di una stella?", "Palmanova", ["Da sapere", "Cosa vedere"]),
    ("Come arrivare a Palmanova?", "Palmanova", ["Come arrivare"]),
    ("Dove comprare il prosciutto a San Daniele?", "San Daniele del Friuli", ["Acquisti", "Dove mangiare"]),
    ("Cosa vedere a San Daniele del Friuli?", "San Daniele del Friuli", ["Cosa vedere"]),
    ("Cosa è successo a Venzone con il terremoto?", "Venzone", ["Da sapere", "Cosa vedere"]),
    ("Dove si mangia a Venzone?", "Venzone", ["Dove mangiare"]),
    ("Cosa visitare a Gemona del Friuli?", "Gemona del Friuli", ["Cosa vedere"]),
    ("Ristoranti a Gemona", "Gemona del Friuli", ["Dove mangiare"]),
    ("Cosa vedere a Tarvisio?", "Tarvisio", ["Cosa vedere"]),
    ("Come arrivare a Tarvisio?", "Tarvisio", ["Come arrivare"]),
    ("Come si raggiunge Sauris in auto?", "Sauris", ["Come arrivare"]),
    ("Dove mangiare a Sauris?", "Sauris", ["Dove mangiare"]),
    ("Cosa vedere a Spilimbergo?", "Spilimbergo", ["Cosa vedere"]),
    ("Per cosa è famosa Spilimbergo?", "Spilimbergo", ["Da sapere", "Cosa vedere"]),
    ("Cosa visitare a Sacile?", "Sacile", ["Cosa vedere"]),
    ("Come arrivare a Sacile?", "Sacile", ["Come arrivare"]),
    ("Come si arriva a Duino?", "Duino-Aurisina", ["Come arrivare"]),
    ("Cosa comprare a Duino-Aurisina?", "Duino-Aurisina", ["Acquisti"]),
    ("Cosa vedere a Muggia?", "Muggia", ["Cosa vedere"]),
    ("Come arrivare a Muggia da Trieste?", "Muggia", ["Come arrivare"]),
    ("Cosa visitare a Tolmezzo?", "Tolmezzo", ["Cosa vedere"]),
    ("Dove dormire a Tolmezzo?", "Tolmezzo", ["Dove alloggiare"]),
    ("Cosa vedere a Valvasone?", "Valvasone Arzene", ["Cosa vedere"]),
    ("Quali feste ci sono a Valvasone Arzene?", "Valvasone Arzene", ["Eventi e feste"]),
]

EA = [
    "Come si cucina il risotto ai funghi?",
    "Qual è la formula dell'area del cerchio?",
    "Chi ha vinto i Mondiali di calcio 2006?",
    "Come si rinnova il passaporto italiano?",
    "Quanto dista la Luna dalla Terra?",
    "Come si installa Python su Windows?",
    "Quali sono i sintomi dell'influenza?",
    "Come si calcola il codice fiscale?",
    "Che tempo farà domani?",
    'Traduci "buongiorno" in tedesco',
]
EB = [
    "Cosa vedere a Venezia in un giorno?",
    "Come arrivare a Cortina d'Ampezzo?",
    "Dove mangiare a Bologna?",
    "Quali musei visitare a Firenze?",
    "Dove dormire a Lubiana?",
    "Come si arriva a Salisburgo in treno?",
    "Spiagge più belle della Sardegna",
    "Cosa vedere a Verona?",
    "Orari del Duomo di Milano",
    "Piste da sci in Trentino",
    "Cosa visitare a Bled?",
    "Cosa fare a Jesolo?",
    "Dove parcheggiare a Padova?",
    "Eventi a Roma a dicembre",
    "Cosa vedere a Napoli?",
]
EC = [
    ("Orari dell'anagrafe del Comune di Udine", "Udine"),
    ("Quanto costa l'IMU a Trieste?", "Trieste"),
    ("Risultati della Triestina in campionato", "Trieste"),
    ("Farmacie di turno a Pordenone stasera", "Pordenone"),
    ("Come iscriversi all'università di Udine?", "Udine"),
    ("Prezzo delle case in vendita a Grado", "Grado"),
    ("Orari del medico di base a Gorizia", "Gorizia"),
    ("Come pagare una multa presa a Lignano", "Lignano Sabbiadoro"),
    ("Offerte di lavoro a Tarvisio", "Tarvisio"),
    ("Calendario della raccolta differenziata a Palmanova", "Palmanova"),
    ("Quando si riunisce il consiglio comunale di Sacile?", "Sacile"),
    ("Come aprire una partita IVA a Spilimbergo", "Spilimbergo"),
    ("Orari della posta a Muggia", "Muggia"),
    ("Scuole elementari a Tolmezzo", "Tolmezzo"),
    ("Previsioni meteo a Sauris per domani", "Sauris"),
]


def meta(i_nel_gruppo: int) -> str:
    return "taratura" if i_nel_gruppo % 2 == 1 else "tenuta"


casi = []
for i, (q, loc, sez) in enumerate(P, 1):
    casi.append({
        "id": f"P{i}", "etichetta": "pertinente", "gruppo": "P", "meta": meta(i),
        "query": q, "localita": loc,
        "attese": [{"localita": loc, "sezione": s} for s in sez],
    })
n = 0
for gruppo, righe in (("A", EA), ("B", EB)):
    for j, q in enumerate(righe, 1):
        n += 1
        casi.append({"id": f"E{n}", "etichetta": "estranea", "gruppo": gruppo,
                     "meta": meta(j), "query": q})
for j, (q, loc) in enumerate(EC, 1):
    n += 1
    casi.append({"id": f"E{n}", "etichetta": "estranea", "gruppo": "C",
                 "meta": meta(j), "query": q, "localita": loc})

with open(sys.argv[1], "w", encoding="utf-8", newline="\n") as f:
    json.dump(casi, f, ensure_ascii=False, indent=2)
    f.write("\n")
