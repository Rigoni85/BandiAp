# BandiAP

Catalogo gratuito di agevolazioni per persone fisiche, imprese e professionisti nelle Marche, con priorità alla provincia di Ascoli Piceno.

Il sito statico legge `bandi.json`. GitHub Actions aggiorna il catalogo con Python e Poppler. Le schede richiedono un beneficiario ammissibile, un territorio compatibile e una scadenza riconoscibile. I PDF con testo selezionabile possono completare i dati della pagina. Le scansioni richiedono verifica editoriale.

Fonti considerate dal motore: elenco generale e CSR della Regione Marche, Camera di Commercio delle Marche, GAL Piceno, Comune di Ascoli Piceno, ATS 22, Invitalia e Conto Termico GSE. Le ultime quattro integrazioni coprono i collegamenti individuati nelle pagine configurate. La copertura dipende dalle informazioni che ogni fonte rende disponibili.

## Verifica

Con Python 3.12 e `pdftotext` installato:

```sh
python -m unittest discover -s tests -v
python aggiorna_bandi.py --dry-run
python -m http.server 8000
```

Per verificare una modifica usare il ramo di sviluppo e controllare l'anteprima Vercel. Il workflow pianificato salva il catalogo solo su `main`. Git conserva la cronologia del catalogo per il ripristino.
