# ItaCiv

Mappa interattiva dell'Italia ispirata a [usaciv](https://karpathy.ai/usaciv/).

## MVP: popolazione regionale 2026

La prima vista usa il CSV `data/raw/file_POSAS_2026_it_Regioni.csv`, con popolazione residente stimata al 1° gennaio 2026 per regione, età e sesso. I confini regionali provengono dall'archivio generalizzato ISTAT 2026. Questa versione mostra valori regionali: non stima dati comunali e non ripartisce la popolazione su esagoni.

Il CSV include una nota finale sulla validazione dello stato civile; questa variabile non è usata nella mappa demografica per età e sesso.

### Generare i dati

Richiede Python 3.10+ e la dipendenza `pyshp`:

```bash
python -m pip install -r requirements.txt
python scripts/build_population_geojson.py
```

La pipeline scarica l'archivio geografico ISTAT in `data/source/` (ignorato da Git) e genera `web/data/it-pop-2026.geojson`.

### Avviare la mappa

Servire la cartella `web/` con un server HTTP locale, ad esempio:

```bash
python -m http.server 8000 --directory web
```

Aprire quindi <http://localhost:8000>. La mappa usa MapLibre GL JS e una basemap pubblica via CDN; per visualizzarla è necessaria una connessione internet.

### Fonti

- [ISTAT — Popolazione residente per età e sesso, 1° gennaio 2026](https://demo.istat.it/)
- [ISTAT — Confini delle unità amministrative a fini statistici](https://www.istat.it/notizia/confini-delle-unita-amministrative-a-fini-statistici-al-1-gennaio-2018-2/)
- [Archivio confini generalizzati 2026](https://www.istat.it/storage/cartografia/confini_amministrativi/generalizzati/2026/Limiti01012026_g.zip)

Verificare le condizioni di licenza/riutilizzo indicate dai rispettivi produttori prima di redistribuire i dati. Consultare [ROADMAP.md](ROADMAP.md) per stato, limiti e prossimi passi.
