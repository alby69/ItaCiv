# Contratti dati ItaCiv — versione 1 (specifica iniziale)

Questo documento definisce l'interfaccia tra pipeline Python e browser. Gli output attuali del prototipo regionale (`web/data/it-pop-2026.geojson`) restano validi per la prima demo, ma non sono il contratto della futura mappa esagonale.

## 1. Convenzioni comuni

- JSON UTF-8, senza `NaN` o `Infinity`; scrittura atomica degli output.
- Gli ID tecnici sono stabili e ASCII (`population`, `age_65_plus`); codici statistici e amministrativi sono stringhe, così gli zeri iniziali non si perdono.
- Unità e periodo sono espliciti. Ogni output statistico riporta fonte, vintage, metodo di aggregazione e note sui limiti.
- `null` significa dato assente, non pubblicato o non applicabile. `0` è un valore osservato o derivato pari a zero.
- I codici ISTAT sono la chiave primaria per comuni e regioni; il nome viene usato per la presentazione, non per un join.
- Le geometrie originali e i dati grezzi restano nelle fonti/interim. Il browser riceve solo dati già preparati per la visualizzazione.

## 2. Copertura geografica e coordinate

- **Area italiana:** territorio dei comuni italiani secondo i confini ISTAT della data scelta, incluse Sicilia, Sardegna e isole minori; gli eventuali comuni italiani non contigui restano parte del territorio.
- **Contesto estero:** San Marino, Città del Vaticano e territori degli Stati confinanti possono essere disegnati come terra di contesto, ma non ricevono indicatori italiani né sono conteggiati nei totali italiani.
- **Perimetro di studio:** le regioni ISTAT sono l'unità amministrativa superiore; il codice regionale è conservato come stringa.
- **CRS di calcolo e mappa:** ETRS89 / LAEA Europe, `EPSG:3035`, coordinate metriche con asse X est/e asse Y nord. La pipeline usa sempre ordine degli assi esplicito (`always_xy`) quando trasforma lon/lat.
- **Coordinate browser:** coordinate proiettate espresse in chilometri rispetto al centro della cella `row=0, col=0`, indicato da `origin_m`; X cresce verso est e Y di griglia verso il basso. Per convertire una coordinata locale in metri proiettati: `easting = origin_m.easting + x_km * 1000`, `northing = origin_m.northing - y_km * 1000`. Solo export geografici come GeoJSON usano `EPSG:4326` lon/lat.
- Nessun calcolo di area, distanza, densità o aggregazione spaziale viene eseguito direttamente in gradi geografici.

## 3. Griglia

La griglia di produzione segue la convenzione usaciv: esagoni pointy-top in layout `odd-r`, righe dispari spostate a destra, memorizzazione row-major:

```text
index = row * cols + col
x_center = sqrt(3) * radius_km * (col + 0.5 * (row mod 2))
y_center = 1.5 * radius_km * row
```

- `radius_km` è la distanza dal centro al vertice, non il diametro né la distanza tra centri.
- Il raggio di riferimento iniziale è **5 km**. La pipeline confronta 5, 7.5 e 10 km sull'intera copertura; la scelta di 5 km è provvisoria e basata sul budget: `world.json` occupa 383.784 byte non compresso, molto meno dei 10 MB disponibili. La leggibilità sarà rivalutata quando il renderer esagonale sarà implementato.
- La griglia Python e quella JavaScript devono condividere gli stessi fixture di test: centri, indici, vicini, celle ai limiti e casi di arrotondamento.
- `origin_m` è il centro proiettato della prima cella. In EPSG:3035 il nord geografico ha northing crescente, quindi le righe successive usano `northing = origin_m.northing - 1.5 * radius_km * row * 1000`.
- Una versione del contratto identifica una sola disposizione e un solo algoritmo di assegnazione spaziale; ogni cambio incompatibile richiede l'aumento della versione.

## 4. `world.json`

Il file contiene la griglia e gli attributi fisici/amministrativi di base. Tutti gli array per cella sono lunghi esattamente `grid.cols * grid.rows`.

```json
{
  "version": 1,
  "crs": "EPSG:3035",
  "units": "km",
  "origin_m": {"easting": 0.0, "northing": 0.0},
  "extent_km": {"width": 8.66, "height": 7.5, "margin": 30.0},
  "grid": {
    "layout": "odd-r-pointy-top",
    "radius_km": 5.0,
    "cols": 1,
    "rows": 1
  },
  "sources": [
    "istat_municipal_boundaries_2026",
    "natural_earth_land_10m",
    "copernicus_dem_glo90",
    "esa_worldcover_2021_v200"
  ],
  "regions": [],
  "owner_region": [-3],
  "land_area_km2": [0.0],
  "water": [null],
  "elevation_m": [null],
  "cover": [0],
  "tables": {
    "water": [{"id": 0, "name": "terra"}, {"id": 1, "name": "acqua"}],
    "cover": [
      {"id": 0, "name": "sconosciuta"},
      {"id": 10, "name": "copertura arborea"},
      {"id": 20, "name": "arbusteti"},
      {"id": 30, "name": "praterie"},
      {"id": 40, "name": "coltivi"},
      {"id": 50, "name": "aree costruite"},
      {"id": 60, "name": "suolo nudo o vegetazione rada"},
      {"id": 70, "name": "neve e ghiaccio"},
      {"id": 80, "name": "acque permanenti"},
      {"id": 90, "name": "zone umide erbacee"},
      {"id": 95, "name": "mangrovieti"},
      {"id": 100, "name": "muschi e licheni"}
    ]
  }
}
```

- `owner_region`: `-3` non classificato/copertura mancante; `-2` terra estera di contesto; `-1` acqua; `>= 0` indice di `regions`. La pipeline non deve trasformare dati mancanti in acqua o terra.
- Per le celle con terra italiana, la regione è assegnata con campionamento deterministico: centro più sei punti a metà raggio, uno per ciascuna direzione. Vince il codice più frequente tra i campioni che ricadono in una regione; i pareggi favoriscono il campione centrale e poi il codice ISTAT minore. Se nessun campione ricade in una regione, si usa la regione con la maggiore intersezione areale; se i confini regionali generalizzati non coprono una piccola porzione comunale, si usa il codice regionale del comune con la maggiore intersezione.
- `land_area_km2` è la superficie italiana nella cella secondo i confini comunali generalizzati ISTAT, non l'area dell'esagono intero. Vale `0` per celle senza territorio italiano.
- `land_area_km2` deriva dall'intersezione geometrica in EPSG:3035 fra l'esagono e l'unione dei confini comunali ISTAT; è serializzata al metro quadrato. La precisione numerica non implica accuratezza territoriale al metro: resta quella delle geometrie generalizzate della fonte.
- `owner_region`: per una cella che interseca territorio italiano prevale sempre la regione italiana, anche se la cella è mista costa/acqua. Per le altre celle, la maggioranza dei sette campioni determina `-2` (terra estera di contesto) o `-1` (acqua).
- `water` è un ID di `tables.water`: `0` significa terra, `1` acqua. La classificazione usa la maggioranza degli stessi sette campioni e i poligoni di terra Natural Earth 1:10m. È un contesto cartografico generalizzato, non una classificazione idrografica; il dettaglio di laghi e fiumi è fornito separatamente da `hydro.geojson`.
- `cover` usa i codici di classe originali ESA WorldCover 2021 v200; `0` indica classe sconosciuta o campione NoData. Per ogni cella con territorio italiano viene scelta la classe modale fra i campioni validi negli stessi sette punti terrestri usati per elevazione e regioni; in caso di parità prevale il codice minore. È un campionamento puntuale, non un conteggio areale né una classificazione a risoluzione di 10 m per esagono: la griglia ha raggio 5 km.
- `sources` cita gli ID in `sources.json` che definiscono geometrie amministrative, contesto terra/acqua, elevazione e copertura del suolo.
- `water` può essere `null` se la copertura è sconosciuta; `0` e gli altri ID restano categorie definite dalla tabella.
- `elevation_m` è la quota in metri del DSM Copernicus GLO-90 (release 2021), arrotondata al metro. Per ogni cella con territorio italiano si usa la mediana dei valori raster nei punti terrestri fra i sette campioni geometrici standard. Se nessuno dei sette punti cade nel territorio comunale, si campiona un punto rappresentativo dell'intersezione terra-cella; il report registra questi fallback. `null` indica che il raster non ha fornito un valore valido.
- GLO-90 è un modello digitale di superficie, non un modello del solo suolo nudo: edifici e vegetazione possono influenzare la quota. La mediana dei punti è un riepilogo per cella, non una media areale; le celle senza territorio italiano non ricevono valori.
- ESA WorldCover 2021 v200 classifica il territorio in 11 categorie e ha licenza CC BY 4.0. Il piccolo indice tile viene conservato e hashato; i COG 10 m necessari sono letti via HTTP Range e i relativi URL/tile ID sono registrati in `sources.json` e nel report di risoluzione, senza scaricare localmente i tile completi. Attribuzione per la mappa: `© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium.`
- Campi di nuovi temi non vanno aggiunti senza aggiornare questo contratto e i controlli automatici.

L'assegnazione regionale serve per contorni, selezione e controlli. Non sostituisce la vera aggregazione dei valori comunali usata per le lenti.

La pipeline esegue inoltre una regressione geografica su punti rappresentativi di isole, costa, laguna e montagne. Verifica regione e superficie per le isole, una cella costiera parziale, una classe WorldCover d'acqua nella laguna veneta e quote minime in cinque rilievi. Questi punti sono controlli di regressione, non una fonte geografica né una prova di accuratezza uniforme dell'intera costa.

### `hexes.geojson` per il browser

- Il builder esporta una feature Polygon WGS84 per ogni cella con territorio italiano. La geometria è l'esagono intero, proiettato da EPSG:3035 a EPSG:4326; lungo coste e isole può quindi estendersi sul mare.
- `Feature.id` e `properties.cell_index` contengono l'indice row-major di `world.json`. Il browser usa tale indice per unire le geometrie agli array di `world.json` e `lenses.json`; i valori non vengono duplicati nel GeoJSON.
- Il membro GeoJSON `world_sha256` lega le geometrie alla precisa versione di `world.json`. `pipeline check` controlla hash, numero e ordine delle celle, anelli chiusi e coordinate geografiche.
- `python -m scripts.pipeline lenses` rigenera le lenti e le geometrie; `python -m scripts.pipeline all` ricostruisce l'intera sequenza.

### `hydro.geojson` per i layer idrografici

- Il builder combina i quattro archivi Natural Earth 1:10m di laghi, fiumi e supplementi europei, ritagliandoli al rettangolo geografico di `hexes.geojson` con un margine di 0,75 gradi. Le geometrie rimangono in WGS84.
- Il documento è una `FeatureCollection` con `version`, `hexes_sha256`, `clip_bounds`, gli ID `sources` e le feature. L'hash lega il ritaglio alla versione delle geometrie esagonali; `pipeline check` lo convalida.
- Ogni feature ha un ID progressivo e proprietà `kind` (`lake` o `river`), `source_id`, `name`, `feature_class` e `scale_rank`. I laghi sono `Polygon`/`MultiPolygon`; i fiumi e gli assi lacustri sono `LineString`/`MultiLineString`. Duplicati geometrici identici fra fonte base e supplemento vengono emessi una sola volta.
- Il builder rifiuta output privi di almeno un elemento per ciascun tipo, geometrie non valide non riparabili e input con hash o fonti non validi. L'interfaccia consente di attivare/disattivare entrambi i layer, anche nella vista regionale.
- Natural Earth 1:10m è generalizzato; i supplementi europei basati su CCM 2.1 (2008) comprendono elementi selezionati. Il layer è solo contesto cartografico, non un inventario idrografico esaustivo né un dato di portata o qualità dell'acqua.
- `python -m scripts.pipeline hydro` rigenera il file dopo `fetch` e `lenses`; `python -m scripts.pipeline all` esegue l'intera sequenza.

### `transport.geojson` per strade e ferrovie

- Il progetto usa le geometrie Natural Earth 1:10m (vintage 5.1.1) ritagliate al rettangolo geografico di `hexes.geojson` con margine di 0,75 gradi. È stata scelta questa fonte generalizzata e di pubblico dominio invece di scaricare una rete OSM di maggior dettaglio, che suggerirebbe una completezza incompatibile con la scala della griglia.
- Il documento è una `FeatureCollection` WGS84 con `version`, `hexes_sha256`, `clip_bounds`, gli ID `sources`, `source_files`, `attribution` e le feature. Ogni `source_files` contiene percorso, URL, data/ora di acquisizione, SHA-256 e byte; il browser mostra l'attribuzione Natural Earth e la data di acquisizione quando il layer è attivo.
- Ogni feature ha `kind` (`road` o `rail`), `source_id`, `name`, `feature_class` e `scale_rank`; le geometrie sono `LineString` o `MultiLineString`. I duplicati geometrici identici per tipo sono emessi una sola volta. Le rotte classificate `Ferry` sono escluse dal layer stradale.
- Le linee sono un contesto cartografico generalizzato, non una rete completa, aggiornata in tempo reale o adatta a navigazione/analisi di accessibilità. La fonte Natural Earth è di pubblico dominio; l'attribuzione mostrata identifica comunque il produttore.
- `python -m scripts.pipeline transport` genera il file dopo `fetch` e `lenses`; `pipeline check` confronta hash e metadati incorporati con i file sorgente correnti.

## 5. `lenses.json`

```json
{
  "version": 1,
  "world_sha256": "<sha256 del world.json usato>",
  "grid": {"layout": "odd-r-pointy-top", "radius_km": 5.0, "cols": 123, "rows": 180,
           "origin_m": {"easting": 0.0, "northing": 0.0}},
  "groups": [{"id": "population", "name": "Popolazione"}],
  "build": {"population_2026": 0, "age_65_plus_2026": 0},
  "lenses": [{
    "id": "population",
    "group": "population",
    "name": "Popolazione residente",
    "unit": "residenti",
    "format": "int",
    "scale": "linear",
    "domain": [0, 100000],
    "ramp": ["#f3f4e8", "#176b4d"],
    "higher_is": "neutral",
    "sources": ["istat_population_municipality"],
    "vintage": "2026-01-01",
    "spatial_method": "da definire per la granularità disponibile",
    "description": "Popolazione residente attribuita alle celle.",
    "note": "La distribuzione interna al comune dipende dalla granularità della fonte.",
    "values": [null]
  }]
}
```

- `values` è row-major e ha la stessa lunghezza degli array di `world.json`; `null` per celle estere, acqua, fuori copertura o senza dato.
- `format` iniziale: `int`, `float`, `pct`, `eur`, `km2`, `years`; le percentuali sono frazioni 0–1. Ogni eventuale estensione va documentata.
- `scale`: `linear` o `log`; `domain` è finito e coerente con la scala; `ramp` contiene colori CSS validi.
- `sources` cita gli ID in `sources.json`; `spatial_method` descrive come il dato è stato trasformato/aggregato.
- `world_sha256` e `grid` legano gli array alla specifica build di `world.json`; la pipeline rifiuta output riferiti a un mondo diverso. `build` conserva i totali sorgente per i controlli di riconciliazione.
- Conteggi e somme devono conservare i totali della fonte. Per rapporti, aggregare numeratore e denominatore separatamente prima di calcolare il rapporto; non fare la media semplice di percentuali comunali.
- L'uso di una stima raster o di una ripartizione comunale deve essere dichiarato: una cella più piccola non implica che la fonte originale avesse quella precisione.
- Nella build iniziale, `population`, `density`, `age_65_plus` e `percent_over_64` usano totali POSAS comunali 2026 calibrati entro ciascun comune sui pesi spaziali della griglia censuaria ISTAT 2021 da 1 km². `density` divide per l'area terrestre italiana della cella; `percent_over_64` è `null` quando il conteggio della popolazione è zero. Conteggi e densità sono zero (non `null`) sulle celle italiane senza residenti stimati.

## 6. `sources.json` e manifest dei download

Ogni fonte ha un ID stabile e descrive almeno:

```text
id, title, publisher, homepage, license, description, used_for, vintage,
files[{file, url, retrieved, sha256, bytes}]
```

- Il manifest locale della cache registra gli stessi metadati per ogni download. `retrieved` è `null` per un file già presente nel repository quando non è nota la data di acquisizione.
- Una fonte raster COG interrogata via HTTP Range può registrare il file indice locale in `files` e gli URL degli asset remoti usati in `remote_assets`; i tile remoti non sono presentati come file locali né come hash verificati.
- L'output web cita solo i file effettivamente usati nell'ultima elaborazione, quando la pipeline può determinarlo.
- Codice e dataset hanno licenze distinte. Una fonte senza licenza/termini di riuso chiariti non entra nel pacchetto pubblicato.

## 7. Regole per i dati comunali e la popolazione

- Un record amministrativo usa `codice_comune` e `codice_regione` come stringhe, più `nome`, `periodo` e variabili originali.
- I nomi non sono chiavi: fusioni, soppressioni e variazioni territoriali si risolvono con codici e tavole ufficiali di raccordo.
- La baseline verificata è POSAS 2026, stima al 1° gennaio 2026, abbinata ai confini ISTAT della stessa data. I 377 codici comunali sardi aggiornati dal 1° gennaio sono convertiti tramite la tavola ufficiale ISTAT; i totali per età, sesso e regione riconciliano con la serie regionale 2026.
- La priorità per distribuire la popolazione su esagoni è: dato ufficiale più fine (ad esempio sezioni di censimento) → griglia/raster di popolazione riutilizzabile e compatibile, calibrata sui totali ISTAT → in assenza di entrambi, metodo di fallback esplicito e dichiarato nell'interfaccia.
- Il fallback non viene descritto come distribuzione reale; non si usa una ripartizione uniforme della popolazione su tutta la superficie comunale senza un caveat evidente.
- Se il metodo produce conteggi frazionari, l'arrotondamento deve conservare il totale comunale (metodo dei resti maggiori o equivalente, con pareggio deterministico).
- Le risorse ISTAT di popolazione su griglia da 1 km² e le sezioni censuarie attualmente verificate sono riferite al censimento 2021. Non rappresentano la stima POSAS 2026: la griglia 2021 è usata solo come profilo spaziale, ricondotto ai comuni tramite overlay e calibrato ai totali POSAS 2026. I dati griglia non contengono un codice comunale; le celle sono attribuite ai comuni tramite il centro e, se cade fuori dai confini, tramite la massima intersezione areale. Per portare i pesi agli esagoni si usa il centro della cella; nelle assegnazioni di confine o in celle il cui centro ricade su acqua, si sceglie l'esagono terrestre con la maggiore intersezione con la porzione comunale della cella. I totali comunali senza pesi 2021 utilizzabili ricadono su pesi proporzionali all'area terrestre comunale negli esagoni; per il 65+ senza profilo specifico si riusano i pesi totali. Le allocazioni sono intere, deterministiche e il conteggio 65+ è limitato dalla popolazione di ogni esagono.
- Il campo `Y_GE65` è trattato come peso spaziale indipendente e non come conteggio da sommare o partizione esatta di `TOT_P_2021`: sono state osservate celle in cui i due campi non si riconciliano. Il processo registra anche celle della griglia non attribuibili ai confini 2026; i loro conteggi 2021 non entrano nei pesi, mentre la calibrazione mantiene invariati i totali POSAS 2026.
- I metadati ArcGIS consultati non dichiarano una licenza specifica per il layer. Il catalogo cita la nota legale generale ISTAT (CC BY 4.0 salvo diversa indicazione); verificare che questa base si applichi al layer prima della redistribuzione pubblica.

## 8. Criteri automatici di accettazione

La futura pipeline `check` deve almeno verificare:

1. Tutti i codici comunali statistici e geografici si abbinano univocamente; gli unmatched sono elencati e bloccano la build se non sono spiegati.
2. Sono presenti tutte le 20 regioni e il territorio nazionale copre anche Sicilia e Sardegna; confini e trasformazioni producono geometrie valide.
3. Ogni array per cella ha lunghezza `cols * rows`; gli indici amministrativi rientrano nei valori documentati.
4. Nessuna popolazione o superficie è negativa; valori percentuali e rapporti hanno denominatori e intervalli validi.
5. Le somme per cella riconciliano con i totali sorgente; se anno o definizione differiscono, il confronto è disabilitato e la differenza spiegata, non nascosta.
6. La stessa versione di input genera lo stesso contenuto statistico e geometrico; i timestamp dei manifest sono metadati e non devono rendere casuali i JSON della mappa.
7. Baseline di dimensione proposta per la prima griglia: `world.json` + lenti ≤ 10 MB non compressi; Fase 4 misura anche gzip e caricamento reale, e può rivedere il target motivandolo.
8. `hydro.geojson` deve riferirsi all'hash corrente di `hexes.geojson`, contenere geometrie WGS84 valide entro il ritaglio e includere almeno un elemento per ogni tipo dichiarato.
9. `transport.geojson` deve riferirsi all'hash corrente di `hexes.geojson`, contenere geometrie WGS84 valide entro il ritaglio e riconciliare hash, URL e data di acquisizione con il manifest corrente.
10. I punti di controllo geografici per isole, costa, laguna e montagne devono ricadere nelle categorie/regioni attese e avere area terrestre o quota coerenti; l'esito è verificato da `pipeline check`.

La Fase 4 ha generato `web/data/world.json` con raggio iniziale di 5 km. La Fase 5 genera `web/data/lenses.json` usando la griglia ISTAT 2021 esclusivamente come profilo spaziale calibrato ai totali POSAS 2026; il report locale registra le celle non assegnate e i fallback. `world.json` e `lenses.json` occupano insieme circa 1,67 MB non compressi, entro il budget iniziale di 10 MB.
