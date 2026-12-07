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
- **Coordinate browser:** coordinate proiettate espresse in chilometri rispetto a un'origine salvata nei dati; origine in alto a sinistra e Y crescente verso il basso. Solo export geografici come GeoJSON usano `EPSG:4326` lon/lat.
- Nessun calcolo di area, distanza, densità o aggregazione spaziale viene eseguito direttamente in gradi geografici.

## 3. Griglia

La griglia di produzione segue la convenzione usaciv: esagoni pointy-top in layout `odd-r`, righe dispari spostate a destra, memorizzazione row-major:

```text
index = row * cols + col
x_center = sqrt(3) * radius_km * (col + 0.5 * (row mod 2))
y_center = 1.5 * radius_km * row
```

- `radius_km` è la distanza dal centro al vertice, non il diametro né la distanza tra centri.
- Il raggio **non è ancora fissato**: nella Fase 4 saranno confrontati 5, 7.5 e 10 km e scelto il livello che offre dettaglio utile senza rendere i dati e il rendering troppo pesanti.
- La griglia Python e quella JavaScript devono condividere gli stessi fixture di test: centri, indici, vicini, celle ai limiti e casi di arrotondamento.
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
  "regions": [],
  "owner_region": [-3],
  "land_area_km2": [0.0],
  "water": [null],
  "elevation_m": [null],
  "cover": [0],
  "tables": {
    "water": [{"id": 0, "name": "land"}],
    "cover": [{"id": 0, "name": "unknown"}]
  }
}
```

- `owner_region`: `-3` non classificato/copertura mancante; `-2` terra estera di contesto; `-1` acqua; `>= 0` indice di `regions`. La pipeline non deve trasformare dati mancanti in acqua o terra.
- Per le celle con terra italiana, la regione è assegnata con campionamento geometrico deterministico (centro più sei punti interni); vince la maggioranza, i pareggi favoriscono il punto centrale e poi il codice ISTAT minore.
- `land_area_km2` è la superficie effettiva di territorio italiano nella cella, non l'area dell'esagono intero. Vale `0` per celle senza territorio italiano.
- `water` è un ID di `tables.water`; `cover` è un ID di `tables.cover`. Le tabelle espongono il significato e la regola di classificazione di ogni ID.
- `water` può essere `null` se la copertura è sconosciuta; `0` e gli altri ID restano categorie definite dalla tabella.
- `elevation_m` è opzionale e `null` se la fonte non fornisce copertura sufficiente.
- Campi di nuovi temi non vanno aggiunti senza aggiornare questo contratto e i controlli automatici.

L'assegnazione regionale serve per contorni, selezione e controlli. Non sostituisce la vera aggregazione dei valori comunali usata per le lenti.

## 5. `lenses.json`

```json
{
  "version": 1,
  "groups": [{"id": "people", "name": "Popolazione"}],
  "lenses": [{
    "id": "population",
    "group": "people",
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
- Conteggi e somme devono conservare i totali della fonte. Per rapporti, aggregare numeratore e denominatore separatamente prima di calcolare il rapporto; non fare la media semplice di percentuali comunali.
- L'uso di una stima raster o di una ripartizione comunale deve essere dichiarato: una cella più piccola non implica che la fonte originale avesse quella precisione.

## 6. `sources.json` e manifest dei download

Ogni fonte ha un ID stabile e descrive almeno:

```text
id, title, publisher, homepage, license, description, used_for, vintage,
files[{file, url, retrieved, sha256, bytes}]
```

- Il manifest locale della cache registra gli stessi metadati per ogni download. `retrieved` è `null` per un file già presente nel repository quando non è nota la data di acquisizione.
- L'output web cita solo i file effettivamente usati nell'ultima elaborazione, quando la pipeline può determinarlo.
- Codice e dataset hanno licenze distinte. Una fonte senza licenza/termini di riuso chiariti non entra nel pacchetto pubblicato.

## 7. Regole per i dati comunali e la popolazione

- Un record amministrativo usa `codice_comune` e `codice_regione` come stringhe, più `nome`, `periodo` e variabili originali.
- I nomi non sono chiavi: fusioni, soppressioni e variazioni territoriali si risolvono con codici e tavole ufficiali di raccordo.
- La baseline verificata è POSAS 2026, stima al 1° gennaio 2026, abbinata ai confini ISTAT della stessa data. I 377 codici comunali sardi aggiornati dal 1° gennaio sono convertiti tramite la tavola ufficiale ISTAT; i totali per età, sesso e regione riconciliano con la serie regionale 2026.
- La priorità per distribuire la popolazione su esagoni è: dato ufficiale più fine (ad esempio sezioni di censimento) → griglia/raster di popolazione riutilizzabile e compatibile, calibrata sui totali ISTAT → in assenza di entrambi, metodo di fallback esplicito e dichiarato nell'interfaccia.
- Il fallback non viene descritto come distribuzione reale; non si usa una ripartizione uniforme della popolazione su tutta la superficie comunale senza un caveat evidente.
- Se il metodo produce conteggi frazionari, l'arrotondamento deve conservare il totale comunale (metodo dei resti maggiori o equivalente, con pareggio deterministico).
- Le risorse ISTAT di popolazione su griglia da 1 km² e le sezioni censuarie attualmente verificate sono riferite al censimento 2021. Non rappresentano la stima POSAS 2026; il loro uso come pesi spaziali richiede calibrazione sui totali 2026 e un caveat esplicito sul diverso vintage. La griglia censuaria non contiene un codice comunale e i metadati ArcGIS consultati non dichiarano una licenza specifica; verificare entrambi i punti prima dell'uso come fonte pubblicabile.

## 8. Criteri automatici di accettazione

La futura pipeline `check` deve almeno verificare:

1. Tutti i codici comunali statistici e geografici si abbinano univocamente; gli unmatched sono elencati e bloccano la build se non sono spiegati.
2. Sono presenti tutte le 20 regioni e il territorio nazionale copre anche Sicilia e Sardegna; confini e trasformazioni producono geometrie valide.
3. Ogni array per cella ha lunghezza `cols * rows`; gli indici amministrativi rientrano nei valori documentati.
4. Nessuna popolazione o superficie è negativa; valori percentuali e rapporti hanno denominatori e intervalli validi.
5. Le somme per cella riconciliano con i totali sorgente; se anno o definizione differiscono, il confronto è disabilitato e la differenza spiegata, non nascosta.
6. La stessa versione di input genera lo stesso contenuto statistico e geometrico; i timestamp dei manifest sono metadati e non devono rendere casuali i JSON della mappa.
7. Baseline di dimensione proposta per la prima griglia: `world.json` + lenti ≤ 10 MB non compressi; Fase 4 misura anche gzip e caricamento reale, e può rivedere il target motivandolo.

Questi contratti sono una specifica iniziale; la scelta della risoluzione e il metodo di popolazione vengono confermati soltanto dopo le verifiche di Fase 2 e Fase 4.
