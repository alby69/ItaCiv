# ItaCiv — roadmap operativa

## Obiettivo

Realizzare una visualizzazione interattiva dell'Italia ispirata a usaciv: una mappa a esagoni costruita da dati pubblici, con città, indicatori tematici ("lenses"), livelli cartografici e una guida alle fonti. ItaCiv è un visualizzatore, non un gioco: i dati e i loro limiti devono restare leggibili e verificabili.

## Principi di progetto

- Ogni dataset deve dichiarare ente, licenza, periodo, unità, trasformazioni e limiti.
- `null` significa dato sconosciuto o non disponibile; zero è un valore reale.
- Le elaborazioni devono essere ripetibili, verificabili e, per quanto possibile, riutilizzabili offline.
- Non rappresentare dati regionali o comunali come se avessero una precisione spaziale maggiore di quella della fonte.
- Prima un piccolo insieme di indicatori affidabili, poi nuove fonti e funzioni.

## Studio di usaciv — completato

Il progetto in `data/usaciv/` è stato esaminato come riferimento architetturale:

- **Dati:** flusso `fonte → interim pulito → builder → JSON per il browser`. Ogni fonte documenta editore, licenza, vintage e file effettivamente usati; i download sono memorizzati con URL, hash SHA-256, dimensione e data.
- **Pipeline:** comandi separati per scaricare, processare, costruire, controllare, servire e preparare il pacchetto. I builder dichiarano dipendenze e output; la pipeline può saltare elaborazioni già aggiornate.
- **Contratti e controlli:** `docs/DATA_CONTRACTS.md` definisce la forma dei dati condivisa tra Python e browser. I controlli verificano tipi, lunghezze, riferimenti, valori mancanti e conservazione dei totali.
- **Mappa:** griglia pointy-top odd-r personalizzata, con algoritmo Python e JavaScript mantenuti equivalenti e verificati con fixture comuni. La geometria usa coordinate proiettate in chilometri; non dipende da coordinate pixel o latitudine/longitudine durante il rendering.
- **Frontend:** sito statico, JavaScript ES modules e Canvas 2D; moduli distinti per rendering, camera, pannelli, lenti ed estensioni. I layer si possono attivare e le viste sono collegabili alla mappa.
- **Distribuzione:** dati web già generati, sito statico, test con `unittest`, comandi per servire in locale e creare un pacchetto pubblicabile.
- Il README dichiara il codice MIT; ciò non rende automaticamente riutilizzabili con la stessa licenza i dataset, le immagini o i contenuti. Le licenze vanno controllate fonte per fonte.

**Decisione per ItaCiv:** riutilizzare i principi e i contratti, non assumere compatibilità con i file USA. Per la griglia si raccomanda di seguire il modello odd-r di usaciv invece di introdurre H3 nell'MVP: semplifica l'equivalenza fra pipeline e browser e permette di controllare l'aspetto cartografico. Il prototipo MapLibre resta utile come prima vista dati; la migrazione a Canvas è un'attività separata, da fare dopo aver stabilizzato griglia e dati.

## Stato attuale

- **MVP 1 regionale 2026 — completato.** Il repository contiene il CSV ISTAT fornito, una pipeline che controlla i totali e li unisce ai confini regionali ISTAT 2026, un GeoJSON WGS84 e una mappa MapLibre con tre lenti.
- Il CSV è regionale: descrive 20 regioni, le età 0–99 e 100+, più il totale regionale con codice età `999`. Il totale nazionale verificato è 58.942.828.
- Il MVP non attribuisce falsamente questi totali ai comuni o agli esagoni.
- **Studio del riferimento — completato.** `data/usaciv/` è materiale di riferimento locale; non va incluso nei commit di ItaCiv senza una decisione esplicita sul modo di conservarlo.
- **Popolazione comunale e codici — verificati.** La serie POSAS al 1° gennaio 2026 combacia con i confini comunali ISTAT della stessa data dopo l'applicazione del raccordo ufficiale per la Sardegna. Il controllo è ripetibile con `scripts/check_municipal_population.py`.
- **Pipeline dati — completata e collaudata.** La CLI `scripts/pipeline.py` scarica/verifica le fonti, prepara un interim comunale compresso e deterministico, rigenera il GeoJSON regionale e controlla i manifest e la riconciliazione. L'esecuzione reale ha verificato 4 file, 7.896 comuni, 805.392 record e 377 codici sardi raccordati.
- Il branch di lavoro è `main`; ultimo MVP regionale: commit `b67e9fb`.

## Percorso di lavoro

### Fase 1 — Specifica geografica e contratto dati

- [x] Definire il perimetro: penisola, Sicilia, Sardegna e isole minori; mostrare San Marino, Città del Vaticano e paesi confinanti solo come contesto estero, senza indicatori italiani.
- [x] Fissare ETRS89 / LAEA Europe (EPSG:3035) per geometria e calcoli metrici; WGS84 resta il formato di scambio GeoJSON.
- [x] Definire il contratto iniziale `world.json`: versione, codici regione, griglia odd-r, proiezione, area terrestre per cella e codici per acqua/estero/mancante.
- [x] Definire i contratti per `lenses.json`, `sources.json`, manifest, null e metadati del metodo spaziale.
- [x] Stabilire i controlli automatici per copertura geografica, join dei codici, lunghezze degli array, validità dei valori e conservazione dei totali.
- [x] Stabilire un budget provvisorio di 10 MB non compressi per `world.json` e le lenti; la Fase 4 misurerà e confermerà gzip e caricamento effettivi.

**Uscita:** specifica iniziale versionata in [docs/DATA_CONTRACTS.md](docs/DATA_CONTRACTS.md). Il raggio della griglia è lasciato aperto: verranno confrontati 5, 7.5 e 10 km dopo aver verificato la granularità dei dati.

### Fase 2 — Popolazione comunale e allineamento geografico

- [x] Individuare e scaricare POSAS 2026: stima comunale al 1° gennaio 2026 per sesso e 101 classi d'età, più il totale.
- [x] Usare i confini comunali ISTAT al 1° gennaio 2026, lo stesso riferimento della stima. Il successivo accorpamento di Castegnero e Nanto, efficace dal 21 febbraio 2026, non modifica questa coerenza temporale.
- [x] Unire esclusivamente tramite codici ISTAT: i 377 codici comunali sardi aggiornati dal 1° gennaio 2026 sono tradotti con la tavola ufficiale; tutti gli altri codici coincidono direttamente. Copertura finale: 7.896 codici univoci su entrambi i lati.
- [x] Aggiungere `scripts/check_municipal_population.py` e test per completezza delle classi d'età, controlli per sesso, join dei codici e riconciliazione regionale.
- [x] Verificare fonti a granularità più fine: ISTAT pubblica griglia da 1 km² e sezioni censuarie con dati del censimento 2021; non sono una distribuzione osservata della stima comunale 2026. La scelta metodologica resta aperta e precede l'aggregazione esagonale.
- [x] Mantenere il CSV regionale 2026 come controllo indipendente: popolazione totale nazionale e valori per regione, sesso ed età coincidono con la somma dei record comunali.

**Uscita:** serie comunale verificata e join ai confini replicabile; nessuna distribuzione agli esagoni viene fatta in questa fase.

**Audit della griglia ISTAT 2021:** il servizio pubblico [Griglia di popolazione 2021](https://geoportale.istat.it/server/rest/services/Griglia/GrigliaCensPop2021_1kmq_Ind/MapServer) espone 311.752 celle italiane da 1 km², di cui 171.295 con popolazione positiva. `TOT_P_2021` somma a 58.583.810; è una popolazione censuaria 2021, 359.018 in meno rispetto alla stima POSAS 2026. I campi per sesso e fasce d'età sommano a 58.583.623, 187 in meno del totale: non vanno trattati come partizioni complete senza chiarire la differenza. Sono disponibili sesso e tre fasce d'età (0–14, 15–64, 65+), non le 101 classi POSAS. La griglia non porta un codice comunale e andrebbe intersecata spazialmente con i confini. Il servizio non dichiara `licenseInfo` o `accessInformation`; i termini di riuso dei dati derivati vanno chiariti prima della pubblicazione.

### Fase 3 — Pipeline ripetibile e catalogo delle fonti

- [x] Organizzare la pipeline italiana in componenti separati: `sources/`, `build/`, `core/`, `tests/`, `web/data/` e `docs/`.
- [x] Catalogare le fonti con editore, licenza da verificare per singolo file, descrizione, homepage, uso e vintage; registrare i metadati file in `data/sources.json`.
- [x] Cache-are e verificare gli archivi in `data/raw/`; registrare URL, hash SHA-256, byte e data/nota di acquisizione nel manifest locale. Raw e interim sono esclusi da Git.
- [x] Salvare l'intermedio comunale in JSON Lines gzip con scrittura atomica e compressione deterministica; gli output JSON e GeoJSON usano scrittura atomica.
- [x] Aggiungere i comandi `list`, `fetch`, `process`, `build`, `check`, `all`, `serve`. `process`, `build` e `check` possono usare i file locali senza rete; `fetch` scarica solo gli archivi mancanti, salvo `--refresh`.
- [x] Documentare fonti, licenze e limiti di riuso; non è stata fatta alcuna distribuzione della popolazione agli esagoni.

**Uscita — verificata:** `python scripts/pipeline.py all` ha completato download/verifica, trasformazione, build e controlli usando gli archivi presenti; il totale comunale (58.942.828) coincide con il riferimento regionale. Dieci test Python passano. Il catalogo è versionato, mentre raw, manifest locale e interim restano esclusi da Git.

### Fase 4 — Griglia esagonale e mondo italiano

- [x] Implementare griglia odd-r pointy-top in Python e JavaScript con indici row-major, vicini, poligoni, assegnazione punto-cella e spareggio deterministico sui bordi.
- [x] Condividere fixture in `tests/fixtures/hex_cases.json`; verificare in entrambi i linguaggi centri, indici, vicini, vertici, round-trip e bordo.
- [x] Confrontare raggio 5, 7.5 e 10 km sull'intero territorio e misurare celle, dimensioni JSON e gzip. Selezionato inizialmente 5 km: 22.140 slot (123 × 180), 5.221 celle italiane, 383.784 byte JSON e 11.028 byte gzip. A 7,5 km: 177.145 byte JSON / 7.396 gzip; a 10 km: 100.535 / 5.610.
- [x] Proiettare i confini comunali e regionali ISTAT 2026 da EPSG:32632 a EPSG:3035; usare Natural Earth 1:10m, pubblico dominio, solo per classificare il contesto terrestre e acquatico esterno all'Italia.
- [x] Calcolare area italiana per intersezione geometrica esatta e assegnare le regioni con sette campioni deterministici; usare intersezioni areali come fallback per le isole/sliver e documentare le celle miste costa-acqua.
- [x] Generare `web/data/world.json` e il report comparativo locale `data/interim/world_resolution_report.json`; nessun valore di popolazione è stato assegnato alla griglia.

**Uscita — verificata:** griglia su penisola, isole e contesto circostante; 301.438,295 km² di superficie italiana secondo i confini generalizzati, con scarto di 0,0012 km² rispetto all'unione della fonte. In 317 celle nessuno dei sette campioni cade in una regione e si usa il fallback areale; in 2 celle la discrepanza fra layer regionali e comunali richiede il fallback al codice del comune. Quattro geometrie sorgente sono state riparate con `make_valid`. Il file rimane sotto il budget di 10 MB. La risoluzione di 5 km è una scelta iniziale basata sul budget, da rivalutare con il renderer della Fase 7.

### Fase 5 — Prima lente esagonale e controlli di conservazione

- [ ] Creare una lente `population` e una `density`, distinguendo conteggio, area terrestre e dato mancante.
- [ ] Aggregare le quantità dai comuni alle celle con la regola scelta nella Fase 2; verificare che la somma sulle celle torni al totale della fonte entro una tolleranza dichiarata.
- [ ] Aggiungere una lente demografica (es. quota 65+ o popolazione 0–14) solo dopo aver verificato le definizioni e i denominatori.
- [ ] Scrivere `lenses.json` con unità, dominio cromatico, fonte, periodo, descrizione e caveat per ogni lente.
- [ ] Implementare `check` con fallimento esplicito su valori impossibili, duplicati, mismatch di codici, totali non conservati e contratti non rispettati.

**Uscita:** le prime lenti funzionano sulla griglia e i totali sono spiegabili e verificabili.

### Fase 6 — Terreno e contesto cartografico

- [ ] Valutare fonti e licenze per elevazione (es. Copernicus DEM), copertura del suolo (es. Copernicus/CLC), coste, laghi, fiumi e confini.
- [ ] Aggiungere prima elevazione e copertura del suolo: sono la base visiva della mappa, non indicatori socioeconomici.
- [ ] Definire regole pubbliche per acqua, rilievo, uso del suolo e risoluzione; mantenere tabelle di codifica nel JSON e nei contratti.
- [ ] Valutare strade e ferrovie da fonti riutilizzabili (es. OSM); aggiungerle come layer opzionali con data di estrazione e attribuzione richiesta.
- [ ] Controllare che le semplificazioni non cancellino isole, coste strette, lagune e aree montane.

**Uscita:** vista terreno leggibile, con geometrie coerenti e attribuzioni presenti.

### Fase 7 — Mappa Canvas e interazione in stile usaciv

- [ ] Sostituire gradualmente la vista prototipale MapLibre con Canvas 2D e moduli JavaScript statici, dopo che formato e griglia sono stabili.
- [ ] Separare `camera`, `hex`, `world`, `render`, `ui` e `app`; aggiungere solo le astrazioni utili al progetto.
- [ ] Implementare pan/zoom, selezione cella, tooltip, pannello laterale, selettore lenti, legenda e ricerca per comune/città.
- [ ] Disegnare terreno e confini; aggiungere etichette e simboli solo se rimangono leggibili alle diverse scale.
- [ ] Rendere condivisibile lo stato essenziale nell'URL (lente, selezione e inquadratura); garantire uso da tastiera e layout mobile.
- [ ] Misurare il frame rate e il costo dei layer; cullare celle fuori viewport e non ridisegnare continuamente la mappa ferma.

**Uscita:** navigazione fluida e coerente su desktop e telefono, senza dipendenze di build frontend non necessarie.

### Fase 8 — Altri indicatori, layer e città

Aggiungere una fonte e una funzionalità per volta; ogni voce necessita di test, provenienza e note metodologiche.

- [ ] Economia: indicatori ISTAT territoriali disponibili (specificare scala regionale/provinciale/comunale e anno; non downscalare dati aggregati senza segnalarlo).
- [ ] Lavoro: statistiche ISTAT/INPS compatibili per definizione e geografia.
- [ ] Energia: dati Terna/GSE su consumi e produzione; registrare se i valori sono regionali, provinciali o localizzati per impianto.
- [ ] Rischi: pericolosità frane/alluvioni da ISPRA IdroGEO e rischio sismico da fonti istituzionali; distinguere pericolosità da eventi e da rischio per le persone.
- [ ] Cultura, turismo e università: musei, siti e flussi solo con copertura, unità e periodo espliciti.
- [ ] Definire cosa significa "città" in ItaCiv (comune, area urbana o aggregazione funzionale); implementare banner e vista città solo con una definizione dati difendibile.
- [ ] Creare lenti Nord-Sud e confronti temporali solo quando le variabili sono confrontabili e la normalizzazione è documentata.

**Uscita:** ogni nuova lente è supportata da una fonte citabile e non suggerisce causalità o precisione che i dati non hanno.

### Fase 9 — Almanacco, qualità e distribuzione

- [ ] Costruire una pagina Almanacco/Fonti che mostra produttore, licenza, periodo, file, hash, trasformazione e caveat.
- [ ] Aggiungere test unitari per parser, geometria e aggregazioni; test d'integrazione dei contratti e almeno uno smoke test del sito.
- [ ] Aggiungere report `PASS`/`NOTE`/`WARN`/`FAIL`; solo i `FAIL` bloccano la pubblicazione.
- [ ] Generare i dati pubblicabili e controllare dimensione, velocità, caricamento offline/online e funzionamento su browser mobile.
- [ ] Preparare il sito statico e un archivio sorgente riproducibile; verificare attribuzioni e licenze prima della pubblicazione.
- [ ] Aggiornare README e questa roadmap al termine di ogni milestone, riportando decisioni e verifiche effettivamente fatte.

**Uscita:** chiunque può capire da dove arrivano i dati, rigenerare il sito e verificare se la pubblicazione è valida.

## Prossimo passo concreto

Le Fasi 1–4 sono completate. La griglia geografica è pronta, ma non contiene popolazione esagonale. Prima di implementare la lente population della Fase 5 va presa la decisione metodologica già aperta: usare i dati ISTAT 2021 come pesi spaziali per la stima 2026 (solo dopo aver chiarito i termini di riuso, verificato lo scarto di 187 persone nelle variabili e calibrato i totali), oppure mantenere i dati alla scala comunale finché non è disponibile una distribuzione più aggiornata.

## Registro di avanzamento

- 2026-12-07: analizzati repository e CSV allegato; verificati copertura regionale, classi d'età e coerenza dei totali per sesso. Individuata la pagina ISTAT dei confini amministrativi 2026 e il relativo archivio generalizzato. Definito un MVP regionale per evitare di attribuire dettaglio comunale o esagonale a dati che non lo supportano.
- 2026-12-07: verificato che il codice età `999` rappresenta il totale, non una classe anagrafica; la popolazione nazionale calcolata sui totali regionali è 58.942.828.
- 2026-12-07: il primo test ha rilevato una nota testuale in coda al CSV; la pipeline la riconosce separatamente e non la confonde con una riga di dati.
- 2026-12-07: implementati parser e controlli CSV, download/cache dello shapefile generalizzato ISTAT, unione tramite codice regione, trasformazione EPSG:32632 → EPSG:4326 e generazione di `web/data/it-pop-2026.geojson`.
- 2026-12-07: aggiunta una mappa web con lenti popolazione, densità e quota 65+, elenco ordinabile e pannello di dettaglio; aggiornati README, dipendenze e test.
- 2026-12-07: verificati i 20 poligoni, totale nazionale 58.942.828, coordinate WGS84 nei limiti geografici attesi, test Python, sintassi JavaScript e risposta HTTP locale per pagina e GeoJSON.
- 2026-12-07: studiati README, contratti, pipeline, sorgenti, builder, test, griglia, renderer Canvas, UI ed estensioni di `data/usaciv`; trasformate le pratiche applicabili in questo piano. Il prototipo MapLibre rimane la baseline, non viene dichiarato equivalente alla mappa esagonale di usaciv.
- 2026-12-07: completata la Fase 1 con perimetro nazionale e contesto estero, proiezione EPSG:3035, contratto iniziale per griglia/world/lenti/fonti e controlli di accettazione in `docs/DATA_CONTRACTS.md`; lasciate provvisorie la risoluzione e la regola di distribuzione della popolazione in attesa dei dati della Fase 2.
- 2026-12-07: completata la verifica comunale POSAS 2026: 805.392 righe per 7.896 comuni, 101 classi d'età più totale per comune, 377 codici sardi raccordati tramite tavola ISTAT ufficiale, nessun codice senza confine; popolazione nazionale 58.942.828 e tutti i totali regionali, per sesso ed età riconciliati con il CSV regionale.
- 2026-12-07: verificato che la variazione di Castegnero e Nanto è successiva al riferimento POSAS e che griglia di popolazione e sezioni censuarie ISTAT disponibili sono del 2021; non è stata fatta alcuna ripartizione 2026 sulla griglia.
- 2026-12-07: audit del servizio ISTAT della griglia 2021: 311.752 celle italiane, 171.295 abitate, totale 58.583.810; le fasce d'età e i sessi sommano a 58.583.623 (scarto 187). La griglia non ha codici comunali e il servizio consultato non dichiara una licenza specifica; nessuna decisione di downscaling è stata presa.
- 2026-12-07: completata la Fase 3: cache e manifest SHA-256, catalogo fonti, interim JSONL gzip deterministico, comandi CLI e controlli di build. `pipeline.py all` è passato sugli archivi locali (4 fonti/file, 7.896 comuni, 805.392 record, 377 codici raccordati; totale 58.942.828); GeoJSON regionale e interim sono stati rigenerati e verificati. Tutti i 10 test Python passano. L'aggregazione esagonale resta rinviata.
- 2026-12-07: completata la Fase 4: griglia odd-r in Python e JavaScript con fixture comuni; benchmark su raggi 5, 7,5 e 10 km; confini ISTAT da EPSG:32632 a EPSG:3035, area italiana per cella e classificazione di contesto con Natural Earth 5.1.1. Selezionato raggio iniziale 5 km (123 × 180 celle, 5.221 italiane, world.json 383.784 byte non compresso / 11.028 gzip); area sulle celle 301.438,295 km², con scarto 0,0012 km² dalla geometria di origine. 317 celle hanno usato il fallback areale senza campioni di regione e due il fallback al codice comunale per discrepanze fra layer. Quattro geometrie sorgente corrette con `make_valid`. Il rebuild è risultato deterministico. Nessun dato di popolazione è stato distribuito.
