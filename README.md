# ItaCiv

Mappa interattiva dell'Italia ispirata a [usaciv](https://karpathy.ai/usaciv/).

## MVP: popolazione regionale 2026

La prima vista usa il CSV `data/raw/file_POSAS_2026_it_Regioni.csv`, con popolazione residente stimata al 1° gennaio 2026 per regione, età e sesso. I confini regionali provengono dall'archivio generalizzato ISTAT 2026. Questa versione mostra valori regionali: non stima dati comunali e non ripartisce la popolazione su esagoni.

Il CSV include una nota finale sulla validazione dello stato civile; questa variabile non è usata nella mappa demografica per età e sesso.

### Generare i dati

Richiede Python 3.10+ e le dipendenze in `requirements.txt` (`pyshp`, `pyproj`, `shapely`):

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
python scripts/pipeline.py list
python scripts/pipeline.py fetch
python scripts/pipeline.py process
python scripts/pipeline.py build
python scripts/pipeline.py world
python scripts/pipeline.py check
python scripts/pipeline.py all
python scripts/pipeline.py serve
```

`fetch` scarica e verifica gli archivi ISTAT e Natural Earth in `data/raw/`, aggiornando `data/sources.json` e il manifest locale `data/raw/manifest.json`. `process` genera un interim deterministico JSON Lines compresso con i codici comunali vigenti al 1° gennaio 2026; `build` mantiene la build regionale dell'MVP; `world` confronta le risoluzioni e genera `web/data/world.json`; `check` verifica hash, interim e output. `all` esegue l'intera sequenza; `fetch --refresh` forza i download. Raw e interim sono ignorati da Git. Per il solo controllo comunale si può anche eseguire `python scripts/check_municipal_population.py`.

La griglia odd-r iniziale usa esagoni pointy-top con raggio di 5 km, proiezione EPSG:3035 e indici row-major. La Fase 4 ha confrontato anche 7,5 e 10 km: il mondo generato contiene 123 × 180 celle, di cui 5.221 intersecano territorio italiano, e pesa circa 384 kB non compresso. La geometria combina l'area comunale ISTAT con terra/acqua di contesto da Natural Earth 1:10m. Questa griglia è una base geografica: non contiene ancora valori di popolazione per esagono.

ISTAT rende disponibile un servizio interrogabile della griglia di popolazione da 1 km² e sezioni censuarie con dati del censimento 2021; non sono osservazioni della popolazione stimata 2026. La griglia non contiene codici comunali, quindi richiede un overlay geometrico per ricavare pesi comunali. Inoltre i metadati del servizio non dichiarano una licenza specifica: verificarne i termini prima di redistribuire dati derivati. Nessun dato comunale è attualmente ripartito sugli esagoni.

## Fonti

- [ISTAT — Popolazione residente per età e sesso, 1° gennaio 2026](https://demo.istat.it/)
- [ISTAT — Codici delle unità amministrative e ricodifica dei comuni sardi](https://www.istat.it/classificazione/codici-dei-comuni-delle-province-e-delle-regioni/)
- [Archivio confini generalizzati 2026](https://www.istat.it/storage/cartografia/confini_amministrativi/generalizzati/2026/Limiti01012026_g.zip)
- [ISTAT — Popolazione su griglia regolare, censimento 2021](https://www.istat.it/notizia/statistiche-sulla-popolazione-per-griglia-regolare/)
- [ISTAT — Servizio dati della griglia censuaria 2021](https://geoportale.istat.it/server/rest/services/Griglia/GrigliaCensPop2021_1kmq_Ind/MapServer)
- [ISTAT — Basi territoriali e variabili censuarie](https://www.istat.it/notizia/basi-territoriali-e-variabili-censuarie/)
- [Natural Earth — Poligoni terrestri 1:10m](https://www.naturalearthdata.com/downloads/10m-physical-vectors/10m-land/) (pubblico dominio; usato solo per il contesto terra/acqua)

Verificare le condizioni di licenza/riutilizzo indicate dai rispettivi produttori prima di redistribuire i dati. Consultare [ROADMAP.md](ROADMAP.md) per stato, limiti e prossimi passi.

La specifica dei dati della futura mappa esagonale è in [docs/DATA_CONTRACTS.md](docs/DATA_CONTRACTS.md). Il GeoJSON regionale attuale è un prototipo precedente a quel contratto.
