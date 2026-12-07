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
- **Pipeline dati — completata e collaudata.** La CLI `scripts/pipeline.py` scarica/verifica le fonti, prepara un interim comunale compresso e deterministico, rigenera il GeoJSON regionale e controlla i manifest e la riconciliazione. L'esecuzione iniziale ha verificato 4 file, 7.896 comuni, 805.392 record e 377 codici sardi raccordati; la griglia ISTAT 2021 è stata aggiunta come fonte per le lenti della Fase 5.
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
- [x] Verificare fonti a granularità più fine: ISTAT pubblica griglia da 1 km² e sezioni censuarie con dati del censimento 2021; non sono una distribuzione osservata della stima comunale 2026. La Fase 5 usa la griglia 2021 solo come profilo spaziale, ricalibrato ai totali POSAS 2026.
- [x] Mantenere il CSV regionale 2026 come controllo indipendente: popolazione totale nazionale e valori per regione, sesso ed età coincidono con la somma dei record comunali.

**Uscita:** serie comunale verificata e join ai confini replicabile; nessuna distribuzione agli esagoni viene fatta in questa fase.

**Audit della griglia ISTAT 2021:** il servizio pubblico [Griglia di popolazione 2021](https://geoportale.istat.it/server/rest/services/Griglia/GrigliaCensPop2021_1kmq_Ind/MapServer) espone 311.752 celle italiane da 1 km²; la selezione della pipeline include le 171.298 celle dove `TOT_P_2021` o `Y_GE65` è positivo. `TOT_P_2021` somma a 58.583.810, 359.018 in meno rispetto alla stima POSAS 2026. Alcuni campi per sesso e fasce d'età non si riconciliano cella per cella con il totale; `Y_GE65` è perciò usato solo come profilo spaziale indipendente e non come conteggio 2026. La griglia non porta un codice comunale e viene sovrapposta ai confini ISTAT 2026. I metadati ArcGIS non espongono `licenseInfo` o `accessInformation`; il catalogo richiama la nota legale generale ISTAT (CC BY 4.0 salvo diversa indicazione), da verificare per questo specifico layer prima della redistribuzione.

### Fase 3 — Pipeline ripetibile e catalogo delle fonti

- [x] Organizzare la pipeline italiana in componenti separati: `sources/`, `build/`, `core/`, `tests/`, `web/data/` e `docs/`.
- [x] Catalogare le fonti con editore, licenza da verificare per singolo file, descrizione, homepage, uso e vintage; registrare i metadati file in `data/sources.json`.
- [x] Cache-are e verificare gli archivi e la griglia ISTAT in `data/raw/`; registrare URL, hash SHA-256, byte e data/nota di acquisizione nel manifest locale. Raw e interim sono esclusi da Git.
- [x] Salvare l'intermedio comunale in JSON Lines gzip con scrittura atomica e compressione deterministica; gli output JSON e GeoJSON usano scrittura atomica.
- [x] Aggiungere i comandi `list`, `fetch`, `process`, `build`, `world`, `lenses`, `check`, `all`, `serve`. `process`, `build`, `world`, `lenses` e `check` usano i file locali; `fetch` scarica solo i file mancanti, salvo `--refresh`.
- [x] Documentare fonti, licenze e limiti di riuso; l'uso della griglia 2021 per distribuire la popolazione 2026 è specificato nella Fase 5.

**Uscita — verificata:** `python scripts/pipeline.py all` ha completato download/verifica, trasformazione, build e controlli usando gli archivi presenti; il totale comunale (58.942.828) coincide con il riferimento regionale. Dieci test Python passano. Il catalogo è versionato, mentre raw, manifest locale e interim restano esclusi da Git.

### Fase 4 — Griglia esagonale e mondo italiano

- [x] Implementare griglia odd-r pointy-top in Python e JavaScript con indici row-major, vicini, poligoni, assegnazione punto-cella e spareggio deterministico sui bordi.
- [x] Condividere fixture in `tests/fixtures/hex_cases.json`; verificare in entrambi i linguaggi centri, indici, vicini, vertici, round-trip e bordo.
- [x] Confrontare raggio 5, 7.5 e 10 km sull'intero territorio e misurare celle, dimensioni JSON e gzip. Selezionato inizialmente 5 km: 22.140 slot (123 × 180), 5.221 celle italiane, 383.784 byte JSON e 11.028 byte gzip. A 7,5 km: 177.145 byte JSON / 7.396 gzip; a 10 km: 100.535 / 5.610.
- [x] Proiettare i confini comunali e regionali ISTAT 2026 da EPSG:32632 a EPSG:3035; usare Natural Earth 1:10m, pubblico dominio, solo per classificare il contesto terrestre e acquatico esterno all'Italia.
- [x] Calcolare area italiana per intersezione geometrica esatta e assegnare le regioni con sette campioni deterministici; usare intersezioni areali come fallback per le isole/sliver e documentare le celle miste costa-acqua.
- [x] Generare `web/data/world.json` e il report comparativo locale `data/interim/world_resolution_report.json`; nessun valore di popolazione è stato assegnato alla griglia.

**Uscita — verificata:** griglia su penisola, isole e contesto circostante; 301.438,295 km² di superficie italiana secondo i confini generalizzati, con scarto di 0,0012 km² rispetto all'unione della fonte. In 317 celle nessuno dei sette campioni cade in una regione e si usa il fallback areale; in 2 celle la discrepanza fra layer regionali e comunali richiede il fallback al codice del comune. Quattro geometrie sorgente sono state riparate con `make_valid`. Il file rimane sotto il budget di 10 MB. La risoluzione di 5 km è una scelta iniziale basata sul budget, da rivalutare con il renderer della Fase 7.

### Fase 5 — Prime lenti esagonali e controlli di conservazione

- [x] Usare POSAS comunale 2026 come conteggio autorevole e la griglia ISTAT 2021 da 1 km² esclusivamente come profilo spaziale, ricalibrato separatamente entro ciascun comune.
- [x] Attribuire le celle censuarie ai comuni tramite EPSG:3035: centro incluso nel comune, altrimenti comune con massima intersezione; per gli esagoni usare la massima intersezione con la porzione comunale quando il centro ricade fuori comune o su acqua.
- [x] Distribuire conteggi interi col metodo dei resti maggiori e spareggio per indice row-major; usare l'area terrestre comunale come fallback se non ci sono pesi 2021 e limitare l'allocazione 65+ alla popolazione di ciascun esagono.
- [x] Generare quattro lenti: popolazione, densità per km² di territorio italiano, residenti 65+ e quota 65+; conservare `null` fuori Italia e per la quota senza denominatore.
- [x] Verificare hash e griglia di `world.json`, lunghezze e valori degli array, limiti 65+ e conservazione esatta dei totali comunali.
- [x] Registrare report locali di assegnazione e fallback; aggiornare catalogo, README e contratto con vintage, metodo, licenza e limiti.

**Uscita — verificata:** `lenses.json` contiene 5.221 celle italiane popolate. Le somme restituiscono 58.942.828 residenti e 14.820.500 residenti 65+ POSAS 2026. La griglia 2021 contiene 171.298 celle con uno dei due pesi positivi; 171.281 sono attribuite ai comuni, mentre 17 celle (504 residenti 2021) restano fuori dai pesi. Diciannove comuni usano fallback areale per i pesi totali e 21 riusano il profilo totale per il 65+; quattro geometrie sono riparate con `make_valid`. I pesi mancanti non riducono i totali POSAS perché ogni comune è calibrato al proprio totale. L'intera pipeline `all` e tutti i 29 test Python passano; i quattro file Python modificati non hanno diagnostiche Pylance.

### Fase 6 — Terreno e contesto cartografico

- [x] Valutare la fonte di elevazione e i relativi termini: Copernicus DEM GLO-90, release 2021; il DSM include possibili contributi di edifici e vegetazione.
- [x] Integrare l'elevazione in `world.json`: mediana dei campioni terrestri dei sette punti standard; se nessuno cade su terra, usare il punto rappresentativo dell'intersezione italiana con l'esagono.
- [x] Integrare ESA WorldCover 2021 v200: `cover` usa la classe modale sui campioni terrestri; i COG vengono letti a blocchi via HTTP Range, senza scaricare i tile completi.
- [x] Documentare unità, vintage, metodo di campionamento e limiti del DSM nel contratto; il report di build conta i fallback e la copertura.
- [x] Documentare i codici delle 11 classi WorldCover, la licenza CC BY 4.0 e l'attribuzione richiesta.
- [x] Integrare laghi, bacini e corsi d'acqua Natural Earth 1:10m come layer WGS84 separato, ritagliato sul perimetro della mappa e attivabile anche nella vista regionale; deduplicare gli elementi identici e legare il file alle geometrie esagonali con SHA-256.
- [x] Valutare i dettagli costieri alla risoluzione di 5 km: non aggiungere una seconda costa vettoriale 1:10m che suggerirebbe precisione superiore alla griglia; mantenere WorldCover come tema e laghi/fiumi come layer esplicito, senza confonderli con la maggioranza terra/acqua.
- [x] Integrare strade e ferrovie come layer facoltativi da Natural Earth 1:10m (vintage 5.1.1), invece di OSM: la generalizzazione è coerente con la scala nazionale della mappa e i dati sono di pubblico dominio. Registrare URL, hash e data di acquisizione nel manifest e nel GeoJSON; mostrare produttore e data nell'interfaccia. Limitare l'uso al contesto cartografico e non includere le rotte traghetto come strade.
- [x] Aggiungere al controllo pipeline una regressione su 14 punti insulari, una cella di costa parziale, una classe d'acqua nella laguna veneta e cinque campioni montani; verificare regione, superficie, copertura e soglie di quota. È un set sentinella, non certifica ogni costa o isolotto.

**Uscita:** vista terreno leggibile, con geometrie coerenti e attribuzioni presenti.

### Fase 7 — Mappa Canvas e interazione in stile usaciv

- [x] Avviare la migrazione graduale: la vista esagonale usa Canvas 2D in un modulo JavaScript statico, mentre la vista regionale resta su MapLibre.
- [x] Separare camera, interazione Canvas, stato URL, dati, rendering, UI e bootstrap in moduli JavaScript statici (`camera.js`, `hex-canvas.js`, `map-url-state.js`, `world.js`, `render.js`, `ui.js`, `app.js`).
- [x] Estendere il prototipo browser con vista Regioni/Esagoni, selezione cella, pannello informativo e temi demografici, WorldCover, quota e terra/acqua.
- [x] Portare in Canvas pan/zoom, selezione cella, tooltip, pannello laterale, selettore lenti, legenda e ricerca per comune.
- [x] Generare e validare l'indice dei 7.896 comuni dai confini ISTAT 2026; la ricerca senza distinzione di accenti localizza un punto interno rappresentativo e non attribuisce dati comunali all'esagono.
- [x] Disegnare le celle, i loro confini e i layer idrografici/trasporti; etichette e simboli restano da valutare alle diverse scale.
- [x] Rendere condivisibile lo stato essenziale nell'URL (vista, lente, cella/regione selezionata, layer e inquadratura); ripristinarlo anche con navigazione avanti/indietro.
- [x] Aggiungere la navigazione e selezione delle celle da tastiera, scorciatoie documentate e annuncio live dei dettagli selezionati.
- [x] Verificare layout responsive in Chromium desktop e mobile emulato; i test d'interazione coprono pan touch e pinch sintetici.
- [x] Aggiungere diagnostica e benchmark ripetibile dei tempi di disegno Canvas per esagoni, idrografia e trasporti; il risultato riporta media/mediana/p95 e conteggi visibili, ma non equivale a un frame rate percepito.
- [x] Verificare in Chromium desktop e mobile emulato ricerca, selezione, stato URL, benchmark del renderer, altezza Canvas e assenza di overflow orizzontale.
- [ ] Verificare su dispositivi fisici e con screen reader; misurare il frame rate percepito, che non è deducibile dal benchmark sincrono del renderer.

**Uscita — implementazione completata:** mappa Canvas modulare, ricercabile, navigabile da tastiera/touch e condivisibile via URL; renderer verificato in Chromium desktop e viewport mobile emulato. La prova su dispositivi fisici, la verifica con screen reader e il frame rate percepito restano QA da completare e non sono dichiarati come verificati.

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

Le Fasi 1–7 sono completate per l'implementazione MVP: la Fase 7 comprende renderer Canvas, ricerca comunale basata su punti interni ISTAT, moduli frontend separati, stato URL e controlli interattivi verificati con test e smoke test Chromium desktop/mobile emulato. Restano QA su dispositivi fisici, screen reader e frame rate percepito. La Fase 8 può procedere aggiungendo indicatori con fonti, scale e limiti documentati. La griglia 2021 non è una misura 2026: il suo uso come peso è dichiarato e calibrato ai totali POSAS.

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
- 2026-12-07: completata e verificata la Fase 5 con `pipeline.py all`: 6 file sorgente verificati, 7.896 comuni, 805.392 record POSAS, quattro lenti, totali esatti di 58.942.828 residenti e 14.820.500 residenti 65+. Il download della griglia è ripetibile e validato per 171.298 record e i totali ISTAT; corretti anche i casi costieri in cui il centro di una cella censuaria ricade su acqua. Aggiunti test per parser, lettura cache, allocazioni e contratto: 29 test passano; Pylance senza diagnostiche nei file modificati. `world.json` e `lenses.json` pesano circa 1,67 MB complessivi. Restano da verificare i termini di riuso del layer specifico prima di redistribuire pubblicamente i dati derivati.
- 2026-12-07: integrato Copernicus DEM GLO-90 (DSM, release 2021) in `world.json`, con cache e manifest dei 136 tile della copertura geografica selezionata. Per ogni esagono italiano è stata generata una quota mediana in metri; 317 celle costiere o insulari senza campioni standard usano un punto rappresentativo terrestre. L'intera pipeline `python -m scripts.pipeline all` passa, tutte le 5.221 celle italiane hanno quota, i totali delle lenti restano invariati e 32 test Python passano. Aggiunti `rasterio`, test per tile/NoData, provenienza e metodologia nei contratti e README. La copertura del suolo e i layer idrografici restano da completare.
- 2026-12-07: integrata ESA WorldCover 2021 v200 (10 m, CC BY 4.0) per la classe modale dei sette campioni terrestri per esagono. I COG di 17 tile sono letti via HTTP Range; l'indice ufficiale da 2.631 tile è cache-ato e hashato, mentre URL e tile usati sono nel catalogo/report. Sono classificate 5.213/5.221 celle italiane; le 8 celle sconosciute sono costiere e i loro punti rappresentativi cadono fuori da ogni impronta tile ESA, quindi non viene assegnata una classe artificiale. `world.json` misura 383.316 byte; `pipeline check` e 36 test passano; Pylance non segnala diagnostiche nei file modificati. Restano da integrare i layer idrografici e costieri.
- 2026-12-07: aggiunto il prototipo browser per visualizzare gli esagoni e alternare copertura del suolo, quota, contesto terra/acqua e quattro lenti demografiche; la vista regionale ISTAT resta disponibile. Il builder produce 5.221 poligoni GeoJSON WGS84 con hash legato a `world.json`; geometrie e lenti sono controllate da `pipeline check`. Tutti i 39 test Python passano, i 5 test JavaScript passano e i poligoni generati risultano validi.
- 2026-12-07: integrati i quattro archivi Natural Earth 1:10m per laghi, fiumi e supplementi europei nella cache, nel catalogo e nel manifest. Il builder genera `web/data/hydro.geojson` in WGS84, ritagliato al perimetro esagonale con margine di 0,75°, hashato rispetto a `hexes.geojson` e validato per geometria e presenza dei due tipi; l'output attuale contiene 127 elementi (41 laghi/bacini e 86 fiumi/assi lacustri). Il browser offre un interruttore dei layer nella vista esagonale e regionale. I supplementi europei sono selettivi e il layer non è un inventario idrografico esaustivo.
- 2026-12-07: verificati `pipeline hydro` e `pipeline check`; 44 test Python e 5 test JavaScript passano, `node --check` e `git diff --check` sono puliti. Pylance non segnala diagnostiche nei file Python aggiornati.
- 2026-12-07: aggiunti i layer facoltativi Natural Earth 1:10m di strade e ferrovie, ritagliati sullo stesso perimetro dei dati idrografici. Per coerenza con la scala nazionale è stata preferita la rete generalizzata Natural Earth a OSM ad alto dettaglio; il layer non è esaustivo, esclude rotte traghetto e riporta attribuzione e data di acquisizione, con hash e URL nel file e nel manifest. Il build produce 1.971 elementi (1.035 strade, 936 ferrovie; circa 3,06 MB) e `pipeline check` confronta la provenienza con gli archivi correnti. 48 test Python e 5 JavaScript passano; sintassi JS valida e nessuna diagnostica Pylance nei file Python aggiornati.
- 2026-12-07: completata la verifica di qualità geografica della Fase 6. `pipeline check` ora controlla 14 punti insulari con regione attesa, una cella costiera parziale (Orbetello), la classe d'acqua nella laguna veneta e cinque campioni montani con quota minima; il controllo segnala con errore una regressione. È una rete sentinella rappresentativa, non una certificazione di ogni costa o isolotto. La scelta cartografica è di non aggiungere una seconda costa vettoriale 1:10m alla griglia da 5 km. Tutti i 51 test Python, i 5 test JavaScript e `pipeline check` passano; Pylance non segnala diagnostiche nei file Python aggiornati.
- 2026-12-07: avviata la Fase 7 con una migrazione incrementale: la griglia esagonale passa a un renderer Canvas 2D in `web/hex-canvas.js`, lasciando MapLibre per le regioni. Il Canvas mostra le lenti, i layer Natural Earth, confini delle celle e selezione; include pan/zoom con mouse e tastiera, tooltip e aggiornamento del pannello. Sono aggiunti culling geometrico e ridisegno solo su resize, interazione o cambio di stato; la vista esagonale resta disponibile anche se MapLibre/CDN non è caricato. Test mirati verificano proiezione, colori e selezione; l'intera suite Python e la pipeline `check` passano. La vista non è ancora stata verificata visivamente in un browser reale; URL condivisibile, ricerca, layout mobile e profilazione restano aperti.
- 2026-12-07: esteso lo stato condivisibile dell'app con query URL per vista, lente, selezione, layer e centro/zoom Canvas; lo stato viene ripristinato all'apertura e su `popstate`, preservando gli altri parametri e il frammento dell'URL. Aggiunte prove di round-trip camera, mantenimento dell'inquadratura al resize e pinch a due dita; corretta la dimensione Canvas nel layout mobile. Tutti i 51 test Python, i 12 test JavaScript e `pipeline check` passano; sintassi JS e `git diff --check` sono puliti. Restano da verificare layout/interazioni su browser reali, implementare la selezione da tastiera (aggiunta nella milestone successiva), la ricerca e la profilazione del renderer.
- 2026-12-07: aggiunta la navigazione spaziale da tastiera: frecce per selezionare la cella più vicina nella direzione indicata, Maiusc+frecce per pan e `+`/`-` per zoom. La mappa dichiara ruolo e scorciatoie accessibili; il pannello live annuncia la cella selezionata. Test Canvas verificano la selezione direzionale oltre a pan, resize e pinch. Verifica assistiva con screen reader e browser reali ancora da eseguire.
- 2026-12-07: estratta la logica di inquadratura, pan, zoom ancorato al puntatore e resize in `web/camera.js`; `web/hex-canvas.js` delega ora la trasformazione della camera e conserva le interazioni esistenti. Aggiunti test isolati per fit, serializzazione, zoom al cursore e resize. Verifiche: 15 test JavaScript, 51 Python, `pipeline check` e smoke renderer su tutti i 5.221 esagoni e layer cartografici passano. La separazione di geometria, dati, UI e bootstrap è ancora da completare.
- 2026-12-07: aggiunti contatori di tempo per draw Canvas e per layer, conteggio geometrie visibili e benchmark ripetibile invocabile dalla console (`window.itacivDiagnostics.benchmarkRenderer(30)`). Test JavaScript verificano metriche e input non valido; la misura rimane limitata al draw sincrono e non sostituisce la verifica su browser/dispositivi reali.
- 2026-12-07: completata l'implementazione della Fase 7. La ricerca usa punti rappresentativi interni ricavati dai confini ISTAT e indicizza 7.896 comuni; i valori mostrati restano quelli dell'esagono, non conteggi comunali. Separati i moduli dati, rendering e UI; aggiunti test di ricerca/accessibilità e verifiche Chromium desktop/mobile emulato (Agliè, URL, benchmark, Canvas mobile 390×490 senza overflow). Tutti i 53 test Python, i 20 test JavaScript, `pipeline check`, `node --check` e `git diff --check` passano. Restano da verificare dispositivi fisici, screen reader e frame rate percepito.
