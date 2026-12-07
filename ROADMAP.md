# ItaCiv — roadmap

## Obiettivo

Costruire una mappa interattiva dell'Italia ispirata a usaciv, partendo da dataset pubblici verificabili e documentando fonti, limiti e trasformazioni.

## Stato iniziale — 7 dicembre 2026

- Repository esistente praticamente vuoto; branch di lavoro: `main`.
- Il CSV fornito (`file_POSAS_2026_it_Regioni.csv`) riporta la popolazione residente stimata al 1° gennaio 2026, per regione, età e sesso.
- Il file contiene 20 regioni, 101 classi d'età per regione (0–99 e 100+) e una riga di totale con codice età `999`; le fasce d'età sommano al totale per ogni regione.
- Il dataset è regionale, non comunale: il primo MVP mostrerà quindi dati per regione, senza interpolarli o presentarli come distribuzione comunale/esagonale.
- Per le geometrie si useranno i confini regionali generalizzati ISTAT al 1° gennaio 2026.
- Il CSV contiene una nota finale sulla validazione dello stato civile; il MVP non usa tale variabile, ma mantiene la nota documentata.

## MVP 1 — mappa regionale 2026

- [x] Conservare nel repository una copia invariata del CSV fornito.
- [x] Creare una pipeline ripetibile che aggrega le fasce d'età per regione e unisce i valori ai confini ISTAT tramite codice regionale.
- [x] Generare GeoJSON in WGS84 con totale, maschi, femmine, under 15, over 64, densità e percentuale over 64.
- [x] Aggiungere una pagina web con mappa coropletica, tre lenti tematiche e dettagli consultabili per regione.
- [x] Documentare installazione, generazione dei dati, fonti e limiti del risultato.
- [x] Verificare pipeline, dati generati e pagina con test mirati.

## Passi successivi

1. Integrare popolazione a livello comunale ISTAT e confini comunali coerenti per anno.
2. Solo con dati comunali, valutare l'aggregazione H3 o un'altra griglia uniforme; esplicitare la regola di assegnazione spaziale.
3. Aggiungere altri indicatori (economia, energia, ambiente) uno alla volta, registrando fonte, periodo, unità e licenza.
4. Evolvere la mappa in lenti tematiche e aggiungere confronti temporali.

## Registro di avanzamento

- 2026-12-07: analizzati repository e CSV allegato; verificati copertura regionale, classi d'età e coerenza dei totali per sesso. Individuata la pagina ISTAT dei confini amministrativi 2026 e il relativo archivio generalizzato. Definito un MVP regionale per evitare di attribuire dettaglio comunale o esagonale a dati che non lo supportano.
- 2026-12-07: verificato che il codice età `999` rappresenta il totale, non una classe anagrafica; la popolazione nazionale calcolata sui totali regionali è 58.942.828.
- 2026-12-07: il primo test ha rilevato una nota testuale in coda al CSV; la pipeline la riconosce separatamente e non la confonde con una riga di dati.
- 2026-12-07: implementati parser e controlli CSV, download/cache dello shapefile generalizzato ISTAT, unione tramite codice regione, trasformazione EPSG:32632 → EPSG:4326 e generazione di `web/data/it-pop-2026.geojson`.
- 2026-12-07: aggiunta una mappa web con lenti popolazione, densità e quota 65+, elenco ordinabile e pannello di dettaglio; aggiornati README, dipendenze e test.
- 2026-12-07: verificati i 20 poligoni, totale nazionale 58.942.828, coordinate WGS84 nei limiti geografici attesi, test Python, sintassi JavaScript e risposta HTTP locale per pagina e GeoJSON.
