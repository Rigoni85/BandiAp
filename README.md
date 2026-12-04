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

## Revisione editoriale

`revisione_bandi.json` accoglie schede e proroghe verificate. Per estrarre le date candidate da un PDF ufficiale:

```sh
python aggiorna_bandi.py --proponi-pdf URL_PDF_UFFICIALE
python aggiorna_bandi.py --solo-revisioni --dry-run
```

Copiare la proposta nella coda e completare URL della scheda, ente, titolo, territorio, destinatari e scadenza sulla base del documento. Le voci `da_verificare` restano fuori dal catalogo. Per approvare, indicare `stato: approvato` e `verificatoIl` in formato ISO. Le proroghe usano `azione: proroga` e riportano nel campo `bando` l'URL della scheda originale e la nuova scadenza ISO. `urlEvidenza` deve puntare al provvedimento ufficiale.

Le scadenze relative sono mostrate per 30 giorni dalla verifica editoriale. Per rinnovare la scheda, ricontrollare la fonte e aggiornare `verificatoIl`. Un guasto di acquisizione lascia disponibili le schede già verificate fino alla rispettiva scadenza. La copertura di Regione Marche e GAL Piceno è parziale quando i loro elenchi non rispondono.
