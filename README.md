# ItaCiv

Mappa interattiva dell'Italia ispirata a [usaciv](https://karpathy.ai/usaciv/).

## MVP: popolazione regionale 2026

La prima vista usa il CSV `data/raw/file_POSAS_2026_it_Regioni.csv`, con popolazione residente stimata al 1° gennaio 2026 per regione, età e sesso. I confini regionali provengono dall'archivio generalizzato ISTAT 2026. Questa versione mostra valori regionali: non stima dati comunali e non ripartisce la popolazione su esagoni.

Il CSV include una nota finale sulla validazione dello stato civile; questa variabile non è usata nella mappa demografica per età e sesso.

### Generare i dati

Richiede Python 3.10+ e le dipendenze in `requirements.txt` (`pyshp`, `pyproj`, `shapely`, `rasterio`):

```bash
python -m pip install -r requirements.txt
python scripts/build_population_geojson.py
```

La pipeline genera `web/data/it-pop-2026.geojson`; le fonti grezze restano nella cache locale `data/raw/`.

### Avviare la mappa

Servire la cartella `web/` con un server HTTP locale, ad esempio:

```bash
python -m http.server 8000 --directory web
```

Aprire quindi <http://localhost:8000>. La griglia esagonale è disegnata con Canvas 2D e non richiede una basemap esterna. La vista delle regioni usa MapLibre GL JS e una basemap pubblica via CDN, quindi per quella vista è necessaria una connessione internet. Se MapLibre non è disponibile, la griglia Canvas resta utilizzabile e la vista regionale viene disabilitata.

La vista iniziale è la griglia esagonale (raggio 5 km): dal menu **Tema** si possono scegliere le quattro lenti demografiche, la copertura ESA WorldCover, la quota Copernicus o il contesto terra/acqua. Il campo **Cerca un comune** trova i comuni ISTAT ignorando gli accenti e porta la mappa a un punto interno rappresentativo del confine ufficiale; i dettagli restano riferiti all'esagono selezionato e non sono conteggi comunali. Nella vista esagonale si trascina la mappa per spostarsi, si usa la rotella o il doppio clic per ingrandire/ridurre; da tastiera, con la mappa a fuoco, le frecce selezionano celle vicine, **Maiusc + freccia** sposta l'inquadratura e `+`/`-` regola lo zoom. Su dispositivi touch si può trascinare con un dito e usare il pinch a due dita. Passando il puntatore su una cella si vede un tooltip; selezionandola si aggiornano i dettagli nel pannello, annunciati anche agli screen reader. Vista, lente, cella selezionata, layer e inquadratura sono serializzati nei parametri URL e ripristinati quando si apre o si ricarica il link. I controlli **Laghi e fiumi** e **Strade e ferrovie** attivano i rispettivi layer Natural Earth in entrambe le viste. Il layer stradale/ferroviario è facoltativo e mostra anche data di acquisizione e attribuzione quando attivato. **Vista → Regioni ISTAT** mantiene la vista regionale MapLibre. Per rigenerare le geometrie WGS84 richieste dal browser, eseguire `python -m scripts.pipeline lenses` dopo `world`; `python -m scripts.pipeline hydro` e `python -m scripts.pipeline transport` aggiornano i layer cartografici. `python -m scripts.pipeline all` esegue la sequenza completa.

Per misurare il costo sincrono del renderer Canvas dal browser, aprire gli strumenti per sviluppatori sulla pagina e lanciare `window.itacivDiagnostics.benchmarkRenderer(30)`. Il risultato include media, mediana, 95° percentile e tempi medi per celle, idrografia e trasporti; `getRendererStats()` restituisce anche le ultime misure. Sono tempi di disegno Canvas, non un frame rate percepito: non includono compositing, aggiornamento dello schermo o lavoro del browser esterno al renderer.

### Pipeline dati

Richiede Python 3.10+ e le dipendenze in `requirements.txt`. I comandi disponibili sono:

```bash
python -m scripts.pipeline list
python -m scripts.pipeline fetch
python -m scripts.pipeline process
python -m scripts.pipeline build
python -m scripts.pipeline world
python -m scripts.pipeline lenses
python -m scripts.pipeline hydro
python -m scripts.pipeline transport
python -m scripts.pipeline search
python -m scripts.pipeline check
python -m scripts.pipeline all
python -m scripts.pipeline serve
```

`fetch` scarica e verifica gli archivi ISTAT, la griglia di popolazione ISTAT 2021, Natural Earth (terra, acque, strade e ferrovie), i tile Copernicus DEM GLO-90 e l'indice ESA WorldCover in `data/raw/`, aggiornando `data/sources.json` e il manifest locale `data/raw/manifest.json`. I COG ESA WorldCover 10 m non vengono scaricati per intero: ogni comando `world` legge via HTTP Range solo i blocchi necessari per classificare i campioni, quindi richiede accesso a Internet. `process` genera un interim deterministico JSON Lines compresso con i codici comunali vigenti al 1° gennaio 2026; `build` mantiene la build regionale dell'MVP; `world` confronta le risoluzioni e genera `web/data/world.json` con quota GLO-90 e classe WorldCover modale; `lenses` genera le lenti demografiche e `web/data/hexes.geojson`; `hydro` ritaglia laghi e corsi d'acqua e produce `web/data/hydro.geojson`; `transport` ritaglia strade e ferrovie e produce `web/data/transport.geojson`, includendo data di acquisizione, hash e URL degli archivi; `search` rigenera `web/data/municipality-search.json` con un punto rappresentativo interno per ciascun confine comunale ISTAT 2026; `check` verifica hash, interim, output, indice di ricerca e punti geografici sentinella per isole, costa, laguna e montagne. `all` esegue l'intera sequenza; `fetch --refresh` forza i download. Raw e interim sono ignorati da Git. Per il solo controllo comunale si può anche eseguire `python scripts/check_municipal_population.py`.

La griglia odd-r iniziale usa esagoni pointy-top con raggio di 5 km, proiezione EPSG:3035 e indici row-major. `world` confronta anche 7,5 e 10 km; `cover` riporta la classe ESA WorldCover 2021 v200 più frequente nei sette campioni terrestri: 5.213 delle 5.221 celle italiane hanno almeno un campione valido. Le altre otto restano sconosciute perché i punti rappresentativi costieri non ricadono nell'impronta di alcun tile ESA indicizzato; non viene inventata una classe di fallback. È un riepilogo puntuale e non una media areale; i tile COG a 10 m sono letti in modo selettivo via HTTP Range. La fonte è CC BY 4.0 e richiede l'attribuzione `© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium.` La quota proviene dal DSM Copernicus GLO-90 (release 2021); edifici e vegetazione possono influenzarla.

## Prime lenti esagonali

`web/data/lenses.json` contiene popolazione, densità, residenti di 65 anni e oltre e relativa quota. I totali comunali POSAS al 1° gennaio 2026 sono la fonte autorevole dei conteggi. La griglia censuaria ISTAT 2021 da 1 km² fornisce soltanto pesi spaziali: i conteggi sono calibrati separatamente entro ciascun comune, con arrotondamento intero deterministico. La lente 65+ usa i totali POSAS per età e il profilo 65+ 2021 solo come distribuzione; l'allocazione è limitata dalla popolazione di ogni esagono. La densità usa la superficie terrestre italiana, non l'area intera dell'esagono.

È una stima della distribuzione 2026, non una rilevazione 2026 per cella. In questa build, 171.281 delle 171.298 celle 2021 con pesi positivi sono state attribuite ai comuni 2026; 17 celle (504 residenti nei dati 2021) non sono entrate nei pesi. I totali POSAS restano conservati. Diciannove comuni hanno usato un fallback areale per i pesi totali e 21 hanno riusato il profilo totale per la classe 65+ quando mancavano pesi specifici. Il metodo completo e i limiti sono descritti in [docs/DATA_CONTRACTS.md](docs/DATA_CONTRACTS.md) e nel report locale `data/interim/population_lenses_report.json`.

Il servizio ArcGIS ISTAT consultato non dichiara una licenza specifica per il layer. Il catalogo riporta la nota legale generale ISTAT (CC BY 4.0 salvo diversa indicazione); occorre verificare che si applichi a questa risorsa prima di redistribuire dati derivati.

## Fonti

- [ISTAT — Popolazione residente per età e sesso, 1° gennaio 2026](https://demo.istat.it/)
- [ISTAT — Codici delle unità amministrative e ricodifica dei comuni sardi](https://www.istat.it/classificazione/codici-dei-comuni-delle-province-e-delle-regioni/)
- [Archivio confini generalizzati 2026](https://www.istat.it/storage/cartografia/confini_amministrativi/generalizzati/2026/Limiti01012026_g.zip)
- [ISTAT — Popolazione su griglia regolare, censimento 2021](https://www.istat.it/notizia/statistiche-sulla-popolazione-per-griglia-regolare/)
- [ISTAT — Servizio dati della griglia censuaria 2021](https://geoportale.istat.it/server/rest/services/Griglia/GrigliaCensPop2021_1kmq_Ind/MapServer)
- [ISTAT — Basi territoriali e variabili censuarie](https://www.istat.it/notizia/basi-territoriali-e-variabili-censuarie/)
- [Natural Earth — Poligoni terrestri 1:10m](https://www.naturalearthdata.com/downloads/10m-physical-vectors/10m-land/) (pubblico dominio; usato solo per il contesto terra/acqua)
- [Natural Earth — Laghi e bacini 1:10m](https://www.naturalearthdata.com/downloads/10m-physical-vectors/10m-lakes/) e [fiumi/assi lacustri 1:10m](https://www.naturalearthdata.com/downloads/10m-physical-vectors/10m-rivers-lake-centerlines/) (pubblico dominio; i supplementi europei includono elementi selezionati e non sono inventari esaustivi)
- [Natural Earth — Strade principali 1:10m](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/roads/) e [ferrovie 1:10m](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/railroads/) (pubblico dominio; geometrie generalizzate, non inventari completi o aggiornati in tempo reale)
- [Copernicus DEM GLO-90](https://registry.opendata.aws/copernicus-dem/) (DSM, release 2021; consultare i termini ufficiali di accesso e riuso)
- [ESA WorldCover 2021 v200](https://registry.opendata.aws/esa-worldcover-vito/) (10 m; CC BY 4.0; attribuzione richiesta)

Verificare le condizioni di licenza/riutilizzo indicate dai rispettivi produttori prima di redistribuire i dati. Consultare [ROADMAP.md](ROADMAP.md) per stato, limiti e prossimi passi.

La specifica dei dati della futura mappa esagonale è in [docs/DATA_CONTRACTS.md](docs/DATA_CONTRACTS.md). Il GeoJSON regionale attuale è un prototipo precedente a quel contratto.
