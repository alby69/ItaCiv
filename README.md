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

Aprire quindi <http://localhost:8000>. La mappa usa MapLibre GL JS e una basemap pubblica via CDN; per visualizzarla è necessaria una connessione internet.

### Pipeline dati

Richiede Python 3.10+ e le dipendenze in `requirements.txt`. I comandi disponibili sono:

```bash
python -m scripts.pipeline list
python -m scripts.pipeline fetch
python -m scripts.pipeline process
python -m scripts.pipeline build
python -m scripts.pipeline world
python -m scripts.pipeline lenses
python -m scripts.pipeline check
python -m scripts.pipeline all
python -m scripts.pipeline serve
```

`fetch` scarica e verifica gli archivi ISTAT, la griglia di popolazione ISTAT 2021, Natural Earth e i tile Copernicus DEM GLO-90 in `data/raw/`, aggiornando `data/sources.json` e il manifest locale `data/raw/manifest.json`. `process` genera un interim deterministico JSON Lines compresso con i codici comunali vigenti al 1° gennaio 2026; `build` mantiene la build regionale dell'MVP; `world` confronta le risoluzioni e genera `web/data/world.json` con la quota GLO-90; `lenses` genera le prime lenti esagonali; `check` verifica hash, interim e output. `all` esegue l'intera sequenza; `fetch --refresh` forza i download. Raw e interim sono ignorati da Git. Per il solo controllo comunale si può anche eseguire `python scripts/check_municipal_population.py`.

La griglia odd-r iniziale usa esagoni pointy-top con raggio di 5 km, proiezione EPSG:3035 e indici row-major. La build confronta anche 7,5 e 10 km: il mondo selezionato contiene 123 × 180 celle, di cui 5.221 intersecano territorio italiano, e pesa 377.680 byte non compressi. `world.json` include la quota in metri del DSM Copernicus GLO-90 (release 2021), campionata in tutte le celle italiane; 317 celle costiere o insulari senza campioni standard usano un punto rappresentativo terrestre. Il DSM può includere l'altezza di edifici e vegetazione. La geometria combina i confini comunali ISTAT, la classificazione terra/acqua di contesto da Natural Earth 1:10m e i dati di elevazione Copernicus; la copertura del suolo non è ancora integrata.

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
- [Copernicus DEM GLO-90](https://registry.opendata.aws/copernicus-dem/) (DSM, release 2021; consultare i termini ufficiali di accesso e riuso)

Verificare le condizioni di licenza/riutilizzo indicate dai rispettivi produttori prima di redistribuire i dati. Consultare [ROADMAP.md](ROADMAP.md) per stato, limiti e prossimi passi.

La specifica dei dati della futura mappa esagonale è in [docs/DATA_CONTRACTS.md](docs/DATA_CONTRACTS.md). Il GeoJSON regionale attuale è un prototipo precedente a quel contratto.
