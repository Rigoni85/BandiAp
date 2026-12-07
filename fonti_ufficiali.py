"""Lettura limitata di pagine e allegati delle fonti ufficiali."""

import html
import re
import subprocess
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ASCOLI = "https://www.comune.ap.it/"
FONTI = (
    ("Ambito Territoriale Sociale 22", ASCOLI + "flex/cm/pages/ServeBLOB.php/L/IT/IDPagina/12126", "ATS 22"),
    ("Comune di Ascoli Piceno", ASCOLI + "flex/cm/pages/ServeBLOB.php/L/IT/IDPagina/6951", "Comune di Ascoli Piceno"),
    ("Provincia di Ascoli Piceno", "https://www.provincia.ap.it/it/news?type=3", "Provincia di Ascoli Piceno"),
    ("Invitalia", "https://www.invitalia.it/per-le-imprese/incentivi-e-strumenti", "Italia"),
    (
        "GSE",
        "https://www.gse.it/servizi-per-te/efficienza-energetica/conto-termico-3-0",
        "Italia",
    ),
)
HOST_UFFICIALI = {
    "www.regione.marche.it", "static.regione.marche.it", "contenuti.regione.marche.it",
    "bandi.regione.marche.it",
    "www.marche.camcom.it", "galpiceno.it", "www.galpiceno.it", "www.comune.ap.it",
    "www.provincia.ap.it", "www.invitalia.it", "www.gse.it", "assistenza.clienti.gse.it",
}
LINK = re.compile(r'<a\b[^>]*\bhref=["\']([^"\']+)["\'][^>]*>(.*?)</a>', re.I | re.S)


def url_ufficiale(url):
    try:
        parti = urlsplit(url)
        return parti.scheme == "https" and parti.netloc.lower() in HOST_UFFICIALI
    except ValueError:
        return False


class RedirectUfficiale(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not url_ufficiale(newurl):
            raise ValueError(f"Reindirizzamento fuori dalle fonti ufficiali ({urlsplit(newurl).hostname})")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def scarica_risorsa(url, limite=4_000_000):
    if not url_ufficiale(url):
        raise ValueError("Indirizzo fuori dalle fonti ufficiali")
    richiesta = Request(url, headers={"User-Agent": "BandiAP/11", "Accept-Language": "it-IT"})
    with build_opener(RedirectUfficiale()).open(richiesta, timeout=9) as risposta:
        dati = risposta.read(limite + 1)
        if len(dati) > limite:
            raise ValueError("Risorsa oltre il limite di dimensione")
        return dati


def link_ufficiali(pagina, base):
    for href, etichetta in LINK.findall(pagina):
        url = urljoin(base, html.unescape(href))
        if url_ufficiale(url):
            yield url, etichetta


def testo_pdf(dati):
    if not dati.startswith(b"%PDF-"):
        raise ValueError("Documento PDF non valido")
    processo = subprocess.run(
        ["pdftotext", "-f", "1", "-l", "60", "-layout", "-", "-"],
        input=dati, capture_output=True, timeout=10, check=True,
    )
    return " ".join(processo.stdout[:400_000].decode("utf-8", errors="replace").split())


def allegato_bando(pagina, base, pulisci):
    for url, etichetta in link_ufficiali(pagina, base):
        testo = pulisci(etichetta).lower()
        if not re.search(r"\.pdf(?:[?#]|$)|(?:/|%3a)pdf(?:[?#/]|$)|/download", url, re.I):
            continue
        if not re.search(r"\b(bando|avviso)\b", testo):
            continue
        if re.search(r"\b(modello|graduatoria|rettifica|proroga|modulistica)\b", testo):
            continue
        try:
            estratto = testo_pdf(scarica_risorsa(url, limite=8_000_000))
            if estratto:
                return estratto, url
        except (OSError, ValueError, subprocess.SubprocessError) as errore:
            print(f"PDF da verificare {url}: {errore}")
        continue
    return "", ""
