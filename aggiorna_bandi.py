import json
import re
import html as html_lib
import hashlib
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs
from zoneinfo import ZoneInfo
from fonti_ufficiali import FONTI, allegato_bando, link_ufficiali, scarica_risorsa, url_ufficiale


# ============================================================
# BandiAP - Motore automatico bandi
# VERSIONE 11
# ============================================================

VERSIONE = "11.0"

BASE_DIR = Path(__file__).resolve().parent
BANDI_FILE = BASE_DIR / "bandi.json"

OGGI = datetime.now(ZoneInfo("Europe/Rome")).date()
ANNO = OGGI.year


REGIONE_URL = (
    "https://www.regione.marche.it/"
    "Entra-in-Regione/Bandi-e-opportunita/Bandi-attivi"
)

CAMERA_URL = (
    "https://www.marche.camcom.it/"
    "fai-crescere-la-tua-impresa/bandi-e-contributi"
)

GAL_URL = "https://galpiceno.it/bandi/"


# ============================================================
# TESTO
# ============================================================

def pulisci_html(testo):

    if not testo:
        return ""

    testo = re.sub(
        r"<script.*?</script>",
        " ",
        testo,
        flags=re.I | re.S,
    )

    testo = re.sub(
        r"<style.*?</style>",
        " ",
        testo,
        flags=re.I | re.S,
    )

    testo = re.sub(
        r"<[^>]+>",
        " ",
        testo,
    )

    testo = html_lib.unescape(testo)

    return re.sub(
        r"\s+",
        " ",
        testo,
    ).strip()


def normalizza(testo):

    testo = pulisci_html(testo).lower()

    sostituzioni = {
        "à": "a",
        "è": "e",
        "é": "e",
        "ì": "i",
        "ò": "o",
        "ù": "u",
        "’": "'",
    }

    for a, b in sostituzioni.items():
        testo = testo.replace(a, b)

    testo = re.sub(
        r"[^a-z0-9]+",
        " ",
        testo,
    )

    return re.sub(
        r"\s+",
        " ",
        testo,
    ).strip()


# ============================================================
# DOWNLOAD
# ============================================================

def scarica(url):

    return scarica_risorsa(url).decode("utf-8", errors="replace")


# ============================================================
# DATABASE
# ============================================================

def carica_database():
    # Fail closed: never overwrite an unreadable database.
    with BANDI_FILE.open("r", encoding="utf-8") as f:
        dati = json.load(f)
    if isinstance(dati, dict):
        dati = dati.get("bandi")
    valida_database(dati)
    return dati


def valida_database(dati):
    if not isinstance(dati, list):
        raise ValueError("Database non valido")
    visti = set()
    for bando in dati:
        if not isinstance(bando, dict) or not all(
            isinstance(bando.get(campo), str) and bando[campo].strip()
            for campo in ("nome", "ente", "url")
        ):
            raise ValueError("Record incompleto nel database")
        identita = str(bando.get("id", ""))
        if (
            bando.get("id") is None or not identita or identita in visti
            or not url_ufficiale(bando["url"])
            or any(bando.get(c) and not url_ufficiale(bando[c]) for c in ("urlPdf", "urlVerifica"))
        ):
            raise ValueError(f"Identità o fonte non valida: {identita}")
        visti.add(identita)


def salva_database(database):
    valida_database(database)
    import os
    import tempfile
    fd, nome = tempfile.mkstemp(dir=BANDI_FILE.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(database, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(nome, BANDI_FILE)
    finally:
        if os.path.exists(nome):
            os.unlink(nome)


# ============================================================
# DATE
# ============================================================

MESI = {
    "gennaio": 1,
    "febbraio": 2,
    "marzo": 3,
    "aprile": 4,
    "maggio": 5,
    "giugno": 6,
    "luglio": 7,
    "agosto": 8,
    "settembre": 9,
    "ottobre": 10,
    "novembre": 11,
    "dicembre": 12,
}


def converti_data(testo):

    if not testo:
        return ""

    testo = testo.strip().lower()

    # gg/mm/aaaa
    match = re.search(
        r"([0-3]?\d)[./-]([01]?\d)[./-](20\d{2})",
        testo,
    )

    if match:

        try:

            d = datetime(
                int(match.group(3)),
                int(match.group(2)),
                int(match.group(1)),
            ).date()

            return d.isoformat()

        except ValueError:
            pass

    # gg mese aaaa
    pattern_mesi = (
        r"([0-3]?\d)\s+("
        + "|".join(MESI.keys())
        + r")\s+(20\d{2})"
    )

    match = re.search(
        pattern_mesi,
        testo,
        flags=re.I,
    )

    if match:

        try:

            d = datetime(
                int(match.group(3)),
                MESI[match.group(2).lower()],
                int(match.group(1)),
            ).date()

            return d.isoformat()

        except ValueError:
            pass

    return ""


def data_obj(data):

    try:
        return datetime.strptime(
            data,
            "%Y-%m-%d",
        ).date()

    except Exception:
        return None


def formatta_data(data):

    d = data_obj(data)

    if not d:
        return "Verificare sulla fonte ufficiale"

    nomi = [
        "",
        "gennaio",
        "febbraio",
        "marzo",
        "aprile",
        "maggio",
        "giugno",
        "luglio",
        "agosto",
        "settembre",
        "ottobre",
        "novembre",
        "dicembre",
    ]

    return (
        f"{d.day} "
        f"{nomi[d.month]} "
        f"{d.year}"
    )


# ============================================================
# FINESTRE DI PRESENTAZIONE
# ============================================================

def estrai_finestre(testo):

    risultati = []
    visti = set()

    def aggiungi(inizio, fine):
        if not inizio or not fine or inizio > fine:
            return
        chiave = (inizio, fine)
        if chiave not in visti:
            visti.add(chiave)
            risultati.append(chiave)

    pattern_num = re.compile(
        r"(?:dal|dall['’]?)\s*"
        r"([0-3]?\d[/-][01]?\d[/-]20\d{2})"
        r".{0,100}?"
        r"(?:al|fino al)\s*"
        r"([0-3]?\d[/-][01]?\d[/-]20\d{2})",
        flags=re.I,
    )

    for inizio, fine in pattern_num.findall(testo):
        aggiungi(converti_data(inizio), converti_data(fine))

    mesi_re = "|".join(MESI.keys())

    pattern_testo_anno_finale = re.compile(
        rf"(?:dal|dall['’]?)\s*"
        rf"([0-3]?\d)\s+({mesi_re})\s*"
        rf"(?:al|fino al)\s*"
        rf"([0-3]?\d)\s+({mesi_re})\s+(20\d{{2}})",
        flags=re.I,
    )

    for g1, m1, g2, m2, anno in pattern_testo_anno_finale.findall(testo):
        aggiungi(
            converti_data(f"{g1} {m1} {anno}"),
            converti_data(f"{g2} {m2} {anno}"),
        )

    pattern_testo_completo = re.compile(
        rf"(?:dal|dall['’]?)\s*"
        rf"([0-3]?\d)\s+({mesi_re})\s+(20\d{{2}})"
        rf".{{0,40}}?"
        rf"(?:al|fino al)\s*"
        rf"([0-3]?\d)\s+({mesi_re})\s+(20\d{{2}})",
        flags=re.I,
    )

    for g1, m1, a1, g2, m2, a2 in pattern_testo_completo.findall(testo):
        aggiungi(
            converti_data(f"{g1} {m1} {a1}"),
            converti_data(f"{g2} {m2} {a2}"),
        )

    risultati.sort()
    return risultati


def finestra_attuale(testo):

    finestre = estrai_finestre(testo)

    for inizio, fine in finestre:

        di = data_obj(inizio)
        df = data_obj(fine)

        if (
            di
            and df
            and di <= OGGI <= df
        ):
            return {
                "stato": "APERTO",
                "scadenza": fine,
                "prossimaApertura": "",
            }

    # Nessuna finestra attuale.
    # Cerchiamo la prossima.
    future = []

    for inizio, fine in finestre:

        di = data_obj(inizio)

        if di and di > OGGI:
            future.append(
                (inizio, fine)
            )

    if future:

        future.sort()

        return {
            "stato": "PROGRAMMATO",
            "scadenza": future[0][1],
            "prossimaApertura": future[0][0],
        }

    return None


# ============================================================
# CHIUSURE / SOSPENSIONI
# ============================================================

def chiusura_esplicita(testo):

    t = normalizza(testo)

    frasi = (
        "chiusura anticipata",
        "sportello chiuso",
        "bando chiuso",
        "avviso chiuso",
        "domande chiuse",
        "termini chiusi",
        "risorse terminate",
        "risorse esaurite",
        "fondi esauriti",
        "sospesa la possibilita di inviare nuove domande",
        "sospesa la presentazione delle domande",
        "non e piu possibile presentare",
    )

    return any(
        frase in t
        for frase in frasi
    )


# ============================================================
# CLASSIFICAZIONE BENEFICIARIO
# ============================================================

def classifica_beneficiario(
    titolo,
    beneficiari,
    note="",
):

    t = normalizza(
        titolo
        + " "
        + beneficiari
        + " "
        + note[:3000]
    )

    # PRIORITÀ: SRH03 / FORMAZIONE AGRICOLA
    # Va escluso prima della regola AGRICOLTURA, perché nel titolo compaiono
    # "imprenditori agricoli" ma i beneficiari diretti sono i soggetti erogatori.
    if (
        "srh03" in t
        or "formazione degli imprenditori agricoli" in t
    ):
        return "INTERMEDIARIO_ORGANIZZAZIONE"

    # ENTI PUBBLICI
    if any(
        x in t
        for x in (
            "beneficiari comuni",
            "contributi ai comuni",
            "contributo ai comuni",
            "comuni non capoluogo",
            "unioni di comuni",
            "egato",
            "enti locali",
            "ambiti territoriali sociali",
            "consorzio di bonifica",
        )
    ):
        return "ENTE_PUBBLICO"

    # Le parole generiche nel testo (es. un’informativa privacy) non identificano i beneficiari.
    destinatari = normalizza(beneficiari)
    titolo_n = normalizza(titolo)
    if re.search(
        r"\b(persone fisiche|famiglie|nuclei familiari|cittadini residenti|"
        r"studenti residenti|lavoratori disoccupati|donne con familiari)\b",
        destinatari + " " + titolo_n,
    ):
        if re.search(r"\b(imprese|mpmi|pmi)\b", destinatari):
            return "MISTO"
        return "PERSONA_FISICA"

    # NUOVE IMPRESE
    if any(
        x in t
        for x in (
            "creazione di nuove imprese",
            "creazione nuove imprese",
            "avvio di impresa",
            "avvio impresa",
            "nuova impresa",
            "nuove imprese",
            "startup",
            "start up",
        )
    ):
        return "NUOVA_IMPRESA"

    # AGRICOLTURA
    if any(
        x in t
        for x in (
            "imprenditori agricoli",
            "imprese agricole",
            "aziende agricole",
            "azienda agricola",
            "allevatori",
            "zootec",
        )
    ):
        return "AGRICOLTURA"

    # PROFESSIONISTI
    if any(
        x in t
        for x in (
            "liberi professionisti",
            "libero professionista",
            "lavoratori autonomi",
        )
    ):
        return "PROFESSIONISTA"

    # ETS
    if any(
        x in t
        for x in (
            "enti del terzo settore",
            "organizzazioni di volontariato",
            "associazioni di promozione sociale",
        )
    ):
        return "ASSOCIAZIONE_ETS"

    # FORMAZIONE / SOGGETTI EROGATORI
    # Se il bando riguarda l'erogazione o la presentazione di progetti formativi,
    # il beneficiario diretto è normalmente il soggetto attuatore/formatore,
    # non l'impresa o il lavoratore destinatario finale.
    if any(
        x in t
        for x in (
            "erogazione della formazione",
            "presentazione dei progetti relativi ad azioni di formazione",
            "azioni di formazione continua",
            "soggetti attuatori",
            "organismi di formazione",
            "enti di formazione",
            "agenzie formative",
        )
    ):
        return "INTERMEDIARIO_ORGANIZZAZIONE"

    # INTERMEDIARI
    if any(
        x in t
        for x in (
            "portatori di interessi collettivi",
            "fondazioni its",
            "its academy",
        )
    ):
        return "INTERMEDIARIO_ORGANIZZAZIONE"

    # IMPRESE
    if any(
        x in t
        for x in (
            "micro piccole e medie imprese",
            "micro piccole medie imprese",
            "imprese attive",
            "imprese beneficiarie",
            "imprese marchigiane",
            "imprese della regione marche",
            "mpmi",
            "pmi",
            "operatori economici",
        )
    ):
        return "IMPRESA"

    # Titoli fortemente indicativi
    titolo_n = normalizza(titolo)

    if "internazionalizzazione" in titolo_n:
        return "IMPRESA"

    return "NON_DETERMINATO"


# ============================================================
# PUBBLICABILITÀ
# ============================================================


def raffina_beneficiario_da_titolo(titolo, categoria):

    """
    Raffina la classificazione quando la Regione viene letta solo dalla
    pagina elenco e non abbiamo il dettaglio completo dei beneficiari.

    Obiettivo: evitare che una semplice parola "impresa" nel titolo
    renda pubblicabile un bando rivolto in realtà a Comuni, partenariati,
    enti formativi o altri soggetti intermediari.
    """

    t = normalizza(titolo)

    # PRIORITÀ ASSOLUTA: SRH03 / FORMAZIONE
    # I destinatari finali possono essere imprese/agricoltori, ma il bando
    # finanzia i soggetti erogatori della formazione.
    if (
        "srh03" in t
        or "formazione degli imprenditori agricoli" in t
        or "erogazione della formazione" in t
    ):
        return "INTERMEDIARIO_ORGANIZZAZIONE"

    # Esclusioni forti: il destinatario diretto non è la singola impresa.
    esclusioni = (
        "contributi ai comuni",
        "contributo ai comuni",
        "comuni per",
        "registro regionale dei comuni",
        "partenariato pubblico privato",
        "partenariati pubblico privati",
        "aggregazioni su territorio sub gal",
        "centro servizi territoriale",
        "sistema di centri servizi",
        "formazione trasversale e di base",
        "formazione continua",
        "azioni di formazione continua",
        "erogazione della formazione",
        "infrastrutture irrigue",
        "infrastrutture di bonifica",
    )

    if any(x in t for x in esclusioni):
        return "INTERMEDIARIO_ORGANIZZAZIONE"

    # Casi in cui il titolo indica chiaramente un beneficiario economico diretto.
    if any(
        x in t
        for x in (
            "aiuti alle imprese turistiche",
            "imprese di vendita di prodotti tipici",
            "allevatori",
            "imprese agricole",
            "aziende agricole",
            "imprenditori agricoli",
            "micro piccole e medie imprese",
            "pmi",
            "mpmi",
            "nuove imprese",
            "nuova impresa",
            "avvio di impresa",
            "startup",
            "start up",
        )
    ):
        if any(x in t for x in ("agricol", "allevator", "zootec")):
            return "AGRICOLTURA"
        if any(x in t for x in ("nuove imprese", "nuova impresa", "avvio di impresa", "startup", "start up")):
            return "NUOVA_IMPRESA"
        return "IMPRESA"

    # Se la classificazione originaria è già affidabile, la manteniamo.

    # MISURE ECONOMICHE CHIARAMENTE COERENTI CON BandiAP
    # Vengono recuperate solo se non già classificate da regole più specifiche.
    if categoria == "NON_DETERMINATO":

        # Imprenditorialità / nuove imprese / startup / professionisti
        if any(
            x in t
            for x in (
                "imprenditorialita giovanile",
                "sostegno alla creazione di nuove imprese",
                "creazione di nuove imprese",
                "nuove imprese",
                "start up",
                "startup",
                "spin off",
                "liberi professionisti",
                "attivita professionali",
                "studi professionali",
            )
        ):
            return "NUOVA_IMPRESA"

        # SRD14: investimenti produttivi non agricoli / servizi alle imprese
        if (
            "srd14" in t
            and any(
                x in t
                for x in (
                    "investimenti produttivi non agricoli",
                    "attivita commerciali",
                    "imprese turistiche",
                    "servizi alle imprese",
                    "microimprese",
                    "ristorazione",
                    "vendita di prodotti",
                )
            )
        ):
            return "IMPRESA"

        # Credito / liquidità / finanziamenti per imprese
        if any(
            x in t
            for x in (
                "fondo nuovo credito",
                "fondo credito nuove imprese",
                "credito nuove imprese",
                "investimenti e liquidita",
                "linea di credito agevolata",
                "rimborso dei costi sostenuti per l attivazione di fideiussioni",
                "sostegno di attivita di internazionalizzazione delle imprese",
            )
        ):
            return "IMPRESA"

        # Internazionalizzazione
        if (
            "internazionalizzazione" in t
            and any(
                x in t
                for x in (
                    "imprese",
                    "pmi",
                    "microimprese",
                )
            )
        ):
            return "IMPRESA"

    return categoria


def pubblicabile(tipo):

    return tipo in (
        "IMPRESA",
        "NUOVA_IMPRESA",
        "PROFESSIONISTA",
        "AGRICOLTURA",
        "ASSOCIAZIONE_ETS",
        "PERSONA_FISICA",
        "MISTO",
    )


def profili(tipo):

    return {
        "PERSONA_FISICA": ["persona fisica"],
        "MISTO": ["persona fisica", "impresa"],
        "IMPRESA": [
            "micro",
            "piccola",
            "media",
        ],
        "NUOVA_IMPRESA": [
            "nuova",
        ],
        "PROFESSIONISTA": [
            "professionista",
        ],
        "AGRICOLTURA": [
            "agricola",
        ],
        "ASSOCIAZIONE_ETS": [
            "associazione",
        ],
    }.get(
        tipo,
        ["altro"],
    )


# ============================================================
# SETTORI
# ============================================================

def classifica_settori(testo):

    t = normalizza(testo)

    risultato = []

    regole = {
        "casa": ("canone di locazione", "locazione residenziale"),
        "commercio": (
            "commerc",
            "retail",
        ),
        "turismo": (
            "turism",
            "ricettiv",
            "ospitalita",
        ),
        "agricoltura": (
            "agricol",
            "zootec",
            "allevator",
            "rurale",
        ),
        "artigianato": (
            "artigian",
        ),
        "industria": (
            "industr",
            "manifattur",
        ),
        "servizi": (
            "servizi",
            "profession",
        ),
        "digitale": (
            "digital",
            "ict",
            "innovazione",
            "transizione digitale",
        ),
        "pesca": (
            "pesca",
            "acquacoltura",
            "feampa",
        ),
    }

    for settore, parole in regole.items():

        if any(
            parola in t
            for parola in parole
        ):
            risultato.append(settore)

    return risultato or ["altro"]


# ============================================================
# ID
# ============================================================

def genera_id(fonte, chiave):

    valore = (
        normalizza(fonte)
        + "|"
        + normalizza(str(chiave))
    )

    return hashlib.sha256(
        valore.encode("utf-8")
    ).hexdigest()[:16]


# ============================================================
# REGIONE MARCHE
# ============================================================

DATA_ITALIANA = r"[0-3]?\d(?:[./-][01]?\d[./-]|\s+[a-zàèéìòù]+\s+)20\d{2}"
SCADENZA = re.compile(
    rf"(?:scadenza(?: (?:per la presentazione delle domande|termini partecipazione))?"
    rf"\s*[:|–—-]?|(?:domand[ae]|istanz[ae]|richiedente).{{0,85}}?\bentro(?: e non oltre)?)"
    rf"\s*(?:il\s+)?(?:le ore \d{{1,2}}[:.]\d{{2}} del\s+(?:giorno\s+)?)?"
    rf"(?:(?:lunedì|martedì|mercoledì|giovedì|venerdì|sabato|domenica)\s+)?"
    rf"({DATA_ITALIANA})", re.I,
)


def territorio_applicabile(titolo, requisiti, territorio):
    testo = normalizza(titolo)
    if re.search(r"\bgal (?:montefeltro|fermano|flaminia|colli esini|sibilla)\b", testo):
        return ""
    if re.search(r"\b(?:provincia|comune) di (?:pesaro|urbino|ancona|fermo|macerata)\b", testo + " " + normalizza(requisiti)):
        if "ascoli piceno" not in testo + " " + normalizza(requisiti):
            return ""
    if re.search(r"\b(?:solo|esclusivamente) (?:in|nelle regioni) (?:umbria|lazio|abruzzo|campania|sicilia|sardegna|puglia|calabria|basilicata|molise|toscana)\b", normalizza(requisiti)):
        return ""
    return territorio


def valuta_avviso(titolo, url, ente, territorio, testo, pdf="", url_pdf="",
                  id_fonte="", scadenza_elenco=""):
    esito = {"titolo": titolo, "url": url, "ente": ente, "idFonte": id_fonte}
    requisiti = ""
    for contenuto in (testo, pdf):
        campo = re.search(
            r"(?:soggetti ammessi beneficiari|beneficiari|destinatari|a chi si rivolge)"
            r"\s*[:|]+\s*((?:(?!\s+(?:note|scadenza|allegati|contatto|"
            r"requisiti|articolo|dotazione|modalità)\s*[:|]).){5,600})", contenuto, re.I,
        )
        if campo:
            requisiti = campo[1].strip()
            break
    if not requisiti:
        richiedenti = re.search(
            r"possono presentare domanda di contributo (.{5,200}?)(?: in possesso|[.;:])",
            testo + " " + pdf, re.I,
        )
        if richiedenti:
            requisiti = richiedenti[1].strip()
    territorio = territorio_applicabile(titolo, requisiti, territorio)
    if not territorio:
        return dict(esito, esito="FUORI_TERRITORIO")
    if chiusura_esplicita(testo) or chiusura_esplicita(pdf):
        return dict(esito, esito="CHIUSO")
    if territorio == "Italia":
        ambito = normalizza(titolo + " " + requisiti + " " + testo[:12000] + " " + pdf[:12000])
        if not re.search(r"\b(tutta italia|tutto il territorio nazionale|sull intero territorio nazionale|marche|ascoli piceno)\b", ambito):
            return dict(esito, esito="DA_VERIFICARE")
    # Una finestra deve riguardare le domande, non il periodo delle spese.
    finestre = [
        match[0] for match in re.finditer(
            r"(?:presentazione|presentat[ae]|inviat[ae]|trasmess[ae]|presentare)\b.{0,400}",
            testo + " " + pdf, re.I,
        ) if re.search(r"\b(?:domand[ae]|istanze)\b", match[0], re.I)
    ]
    finestra = finestra_attuale(" ".join(finestre))
    date_testo = {converti_data(m[1]) for m in SCADENZA.finditer(testo)} - {""}
    date_pdf = {converti_data(m[1]) for m in SCADENZA.finditer(pdf)} - {""}
    if finestra and (not date_testo or date_testo == {finestra["scadenza"]}):
        scadenza = finestra["scadenza"]
    elif len(date_testo) == 1 and not finestra:
        scadenza = next(iter(date_testo))
    elif not date_testo and len(date_pdf) == 1 and not finestra:
        scadenza = next(iter(date_pdf))
    elif not date_testo and not date_pdf and scadenza_elenco and not finestra:
        scadenza = scadenza_elenco
    else:
        return dict(esito, esito="DA_VERIFICARE")
    if date_pdf and date_pdf != {scadenza}:
        return dict(esito, esito="DA_VERIFICARE")
    if not date_testo and scadenza_elenco and scadenza_elenco != scadenza:
        return dict(esito, esito="DA_VERIFICARE")
    if not data_obj(scadenza):
        return dict(esito, esito="DA_VERIFICARE")
    if data_obj(scadenza) < OGGI:
        return dict(esito, esito="SCADUTO")

    categoria = classifica_beneficiario(titolo, requisiti)
    orari = {
        ora[1] for contenuto in (testo, pdf) for match in SCADENZA.finditer(contenuto)
        if converti_data(match[1]) == scadenza
        and (ora := re.search(r"ore (\d{1,2}:\d{2})", match[0], re.I))
    }
    scadenza_testo = formatta_data(scadenza)
    if len(orari) == 1:
        scadenza_testo += f" alle {next(iter(orari))}"
    if not requisiti:
        categoria = raffina_beneficiario_da_titolo(titolo, categoria)
    if not pubblicabile(categoria):
        return dict(esito, esito="ESCLUSO", categoria=categoria)
    dotazione = re.search(
        r"(?:dotazione finanziaria|risorse stanziate)\s*(?:[:|]|è pari a|pari a)\s*((?:€|euro)\s*[\d.,]+|[\d.,]+\s*(?:euro|€))",
        testo + " " + pdf, re.I,
    )
    stato = finestra["stato"] if finestra else "APERTO"
    return dict(esito, esito="PUBBLICABILE", bando={
        "id": genera_id(ente, id_fonte or url),
        "idFonte": id_fonte,
        "nome": titolo, "ente": ente, "stato": stato,
        "scadenza": scadenza, "scadenzaTesto": scadenza_testo,
        "prossimaApertura": finestra["prossimaApertura"] if finestra else "",
        "profili": profili(categoria), "settori": classifica_settori(titolo + " " + requisiti),
        "beneficiarioTipo": categoria, "requisiti": requisiti or "Consultare la fonte ufficiale.",
        "dotazione": dotazione[1] if dotazione else "Da verificare sulla fonte ufficiale",
        "territorio": territorio, "url": url, "urlPdf": url_pdf,
        "fonteAutomatica": True, "versioneMotore": VERSIONE, "ultimoControllo": OGGI.isoformat(),
    })


def leggi_avviso(titolo, url, ente, territorio, id_fonte="", scadenza_elenco="", pagina=None):
    try:
        if pagina is None:
            pagina = scarica(url)
    except (OSError, ValueError) as errore:
        print(f"Fonte non raggiungibile {url}: {errore}")
        return {"esito": "DA_VERIFICARE", "url": url, "titolo": titolo}
    testo = pulisci_html(pagina)
    if id_fonte and not re.search(rf"identificativo(?: bando)?\s*[:|]?\s*{id_fonte}\b", testo, re.I):
        print(f"Scheda regionale non riconosciuta: {url}")
        return {"esito": "DA_VERIFICARE", "url": url, "titolo": titolo}
    pdf, url_pdf = allegato_bando(pagina, url, pulisci_html)
    return valuta_avviso(
        titolo, url, ente, territorio, testo, pdf, url_pdf, id_fonte, scadenza_elenco,
    )


def controlla_regione():

    print()
    print("=" * 60)
    print("REGIONE MARCHE")
    print("=" * 60)

    risultati = []

    # Il filtro ufficiale CSR integra l'elenco generale.
    urls = [REGIONE_URL, f"{REGIONE_URL}?p=2", f"{REGIONE_URL}?f=3&p=1"]

    visti = set()
    candidati = []
    pagine_lette = 0

    for url_lista in urls:

        try:
            html = scarica(url_lista)

        except Exception as e:
            print(f"Errore pagina Regione {url_lista}: {e}")
            continue

        pagine_lette += 1
        testo = pulisci_html(html)

        # Ciascun record contiene:
        # titolo ... Identificativo bando : 12345 Scadenza: 23/10/2026
        pattern = re.compile(
            r"(?:Bando per la concessione di contributi|Avviso Pubblico)"
            r"\s+(.*?)\s+"
            r"Identificativo bando\s*:\s*(\d+)\s+"
            r"Scadenza\s*:\s*"
            r"([0-3]?\d[/-][01]?\d[/-]20\d{2})",
            flags=re.I | re.S,
        )

        for titolo, idb, data_testo in pattern.findall(testo):

            titolo = re.sub(r"\s+", " ", titolo).strip(" -|:")
            scadenza = converti_data(data_testo)

            if not titolo or not scadenza:
                continue

            if idb in visti:
                continue

            visti.add(idb)

            candidati.append(
                {
                    "idb": idb,
                    "titolo": titolo,
                    "scadenza": scadenza,
                }
            )

    if not pagine_lette:
        print("::warning::Regione Marche indisponibile: verifica regionale non eseguita")
    print(f"Bandi Regione letti da elenco: {len(candidati)}")

    for item in candidati:
        if data_obj(item["scadenza"]) < OGGI:
            continue
        idb = item["idb"]
        url = f"{REGIONE_URL}?idb={idb}"
        titolo = item["titolo"]
        if not territorio_applicabile(titolo, "", "Regione Marche"):
            continue
        risultato = leggi_avviso(
            titolo, url, "Regione Marche", "Regione Marche",
            id_fonte=idb, scadenza_elenco=item["scadenza"],
        )
        risultati.append(risultato)
    return risultati


def estrai_link_camera(html):

    risultati = []
    visti = set()
    pattern = re.compile(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', flags=re.I | re.S)

    for href, contenuto in pattern.findall(html):
        titolo = pulisci_html(contenuto)
        t = normalizza(titolo)
        href_dec = html_lib.unescape(href).strip()

        if len(t) < 10:
            continue
        if re.search(r"\.(?:pdf|docx?|xlsx?)(?:$|[?#])", href_dec, flags=re.I):
            continue
        if re.search(r"\.(?:pdf|docx?|xlsx?)\b", titolo, flags=re.I):
            continue
        if any(parola in t for parola in ("allegato", "modello", "modulistica", "determina", "graduatoria", "elenco")):
            continue
        if not any(parola in t for parola in ("bando", "avviso", "voucher")):
            continue

        anni = re.findall(r"\b20\d{2}\b", t)
        if anni:
            anni_recenti = [int(x) for x in anni if int(x) >= 2022]
            if anni_recenti and max(anni_recenti) < ANNO:
                continue

        url = urljoin(CAMERA_URL, href_dec)
        if not url_ufficiale(url) or urlparse(url).hostname != "www.marche.camcom.it":
            continue

        chiave = url.rstrip("/")
        if chiave in visti:
            continue
        visti.add(chiave)
        risultati.append({"titolo": titolo, "url": url})

    return risultati


def analizza_camera(link):
    return leggi_avviso(link["titolo"], link["url"], "Camera di Commercio delle Marche", "Regione Marche")


AUTOIMPIEGO_URL = "https://www.invitalia.it/incentivi-e-strumenti/autoimpiego-centro-nord"


def controlla_autoimpiego():
    titolo = "Autoimpiego Centro-Nord"
    esito = {"titolo": titolo, "url": AUTOIMPIEGO_URL, "ente": "Invitalia"}
    try:
        testo = normalizza(pulisci_html(scarica(AUTOIMPIEGO_URL)))
    except (OSError, ValueError) as errore:
        print(f"Fonte non raggiungibile {AUTOIMPIEGO_URL}: {errore}")
        return dict(esito, esito="DA_VERIFICARE")
    if chiusura_esplicita(testo):
        return dict(esito, esito="CHIUSO")
    if not all(s in testo for s in (
        "stato incentivo o strumento attivo", "umbria e marche",
        "nei limiti delle risorse finanziarie disponibili", "35 anni non ancora compiuti",
    )):
        return dict(esito, esito="DA_VERIFICARE")
    return dict(esito, esito="PUBBLICABILE", bando={
        "id": genera_id("Invitalia", AUTOIMPIEGO_URL),
        "nome": titolo, "ente": "Invitalia", "stato": "APERTO", "scadenza": "",
        "tipoScadenza": "ESAURIMENTO_FONDI",
        "scadenzaTesto": "Fino a esaurimento risorse",
        "profili": ["persona fisica", "nuova"], "settori": ["lavoro e impresa"],
        "beneficiarioTipo": "MISTO", "territorio": "Centro-Nord, incluse le Marche",
        "requisiti": "Giovani da 18 a 34 anni nelle condizioni lavorative previste dall’avviso.",
        "dotazione": "219,6 milioni di euro per la misura",
        "url": AUTOIMPIEGO_URL, "fonteAutomatica": True, "versioneMotore": VERSIONE,
        "ultimoControllo": OGGI.isoformat(),
    })


def controlla_fonti_aggiuntive():
    risultati = [controlla_autoimpiego()]
    visti = {AUTOIMPIEGO_URL}
    for ente, elenco, territorio in FONTI:
        try:
            pagina = scarica(elenco)
        except (OSError, ValueError) as errore:
            print(f"Fonte non raggiungibile {elenco}: {errore}")
            continue
        if ente == "GSE":
            risultati.append(leggi_avviso("Conto Termico 3.0", elenco, ente, territorio, pagina=pagina))
            continue
        candidati = {}
        for url, contenuto in link_ufficiali(pagina, elenco):
            titolo = pulisci_html(contenuto)
            if ente == "Invitalia":
                valido = "/incentivi-e-strumenti/" in urlparse(url).path
            else:
                percorso = urlparse(url).path
                if ente == "Provincia di Ascoli Piceno":
                    scheda = percorso.startswith("/it/news/")
                else:
                    scheda = bool(re.search(r"/IDPagina/\d+", percorso))
                valido = scheda and bool(re.search(
                    r"\b(avviso pubblico|voucher|bonus|bando|contribut[oi]|agevolazion[ei])\b", titolo, re.I
                ))
            if valido and len(titolo) >= 20 and url not in visti:
                candidati.setdefault(url, titolo)
        print(f"{ente}: {len(candidati)} schede candidate")
        for url, titolo in list(candidati.items())[:12]:
            visti.add(url)
            risultato = leggi_avviso(titolo, url, ente, territorio)
            print(f"{ente} [{risultato['esito']}]: {titolo}")
            risultati.append(risultato)
    return risultati


def controlla_camera():

    print()
    print("=" * 60)
    print("CAMERA DI COMMERCIO")
    print("=" * 60)

    try:
        html = scarica(CAMERA_URL)

    except Exception as e:

        print(f"Errore Camera: {e}")
        return []

    links = estrai_link_camera(html)

    print(
        f"Candidati Camera: {len(links)}"
    )

    risultati = []

    for link in links:

        risultato = analizza_camera(
            link
        )

        titolo = (
            risultato.get("titolo")
            or risultato.get(
                "bando", {}
            ).get("nome", "")
        )

        print(
            f"{risultato['esito']}: {titolo}"
        )

        risultati.append(
            risultato
        )

    return risultati


# ============================================================
# GAL PICENO
# ============================================================


def controlla_gal():

    print()
    print("=" * 60)
    print("GAL PICENO")
    print("=" * 60)

    try:
        html = scarica(GAL_URL)

    except Exception as e:
        print(f"Errore GAL: {e}")
        return []

    testo = pulisci_html(html)
    risultati = []
    visti = set()

    # La pagina bandi GAL contiene direttamente i bandi operativi,
    # con la formula "Scadenza per la presentazione delle domande".
    # Evitiamo i link di menu SRG05/SRG06/SRG07, che non sono
    # necessariamente bandi aperti.
    pattern = re.compile(
        r"((?:Bando|Avviso)[^§]{0,1800}?)"
        r"Scadenza\s+per\s+la\s+presentazione\s+delle\s+domande\s*:?\s*"
        r"([0-3]?\d[/-][01]?\d[/-]20\d{2})",
        flags=re.I | re.S,
    )

    matches = pattern.findall(testo)

    # Fallback specifico per le pagine che iniziano direttamente con
    # "Intervento SRGxx ..." prima della parola Bando.
    if not matches:
        pattern = re.compile(
            r"((?:Intervento\s+SR[GDH]\d{2}).{0,2200}?)"
            r"Scadenza\s+per\s+la\s+presentazione\s+delle\s+domande\s*:?\s*"
            r"([0-3]?\d[/-][01]?\d[/-]20\d{2})",
            flags=re.I | re.S,
        )
        matches = pattern.findall(testo)

    print(f"Bandi GAL con scadenza esplicita: {len(matches)}")

    for blocco, data_testo in matches:

        blocco = re.sub(r"\s+", " ", blocco).strip()
        scadenza = converti_data(data_testo)

        if not scadenza:
            continue

        # Ricava un titolo compatto dal blocco.
        titolo = blocco

        # Se nel blocco compare "Bando SRGxx..." usiamo quella porzione.
        m = re.search(
            r"(Bando\s+SR[GDH]\d{2}.*?)(?:Reg\.|Scadenza|Dotazione|Circolare)",
            blocco,
            flags=re.I | re.S,
        )

        if m:
            titolo = m.group(1).strip()

        else:
            # Altrimenti limita la lunghezza senza troncare troppo.
            titolo = titolo[:700].strip()

        titolo = re.sub(r"\s+", " ", titolo).strip(" -|:")

        # Chiave stabile: codice SRG/SRD/SRH + scadenza + titolo.
        codici = re.findall(
            r"\b(SR[GDH]\d{2})\b",
            titolo,
            flags=re.I,
        )

        codice = codici[0].upper() if codici else "GAL"
        chiave = codice + "|" + normalizza(titolo)

        if chiave in visti:
            continue

        visti.add(chiave)

        d = data_obj(scadenza)

        if not d:
            continue

        if d < OGGI:
            risultati.append(
                {
                    "esito": "CHIUSO",
                    "titolo": titolo,
                    "url": GAL_URL,
                }
            )
            print(f"CHIUSO: {titolo}")
            continue

        categoria = classifica_beneficiario(
            titolo,
            blocco,
            "",
        )

        # PPP / aggregazioni GAL sono mantenuti come opportunità
        # territoriale anche se non classificabili come impresa singola.
        if (
            categoria == "NON_DETERMINATO"
            and any(
                x in normalizza(blocco)
                for x in (
                    "partenariato pubblico privato",
                    "operatori privati",
                    "imprese",
                    "aggregazioni",
                )
            )
        ):
            categoria = "INTERMEDIARIO_ORGANIZZAZIONE"

        # Pubblica solo beneficiari effettivamente ammessi a BandiAP.
        # PPP, aggregazioni e soggetti intermediari non vengono pubblicati.
        ammesso_gal = pubblicabile(categoria)

        if not ammesso_gal:
            risultati.append(
                {
                    "esito": "ESCLUSO",
                    "titolo": titolo,
                    "url": GAL_URL,
                }
            )
            print(f"ESCLUSO: {titolo}")
            continue

        bando = {
            "id": genera_id("GAL Piceno", chiave),
            "nome": titolo,
            "ente": "GAL Piceno",
            "stato": "APERTO",
            "scadenza": scadenza,
            "scadenzaTesto": formatta_data(scadenza),
            "profili": (
                profili(categoria)
                if pubblicabile(categoria)
                else ["altro"]
            ),
            "settori": classifica_settori(
                titolo + " " + blocco
            ),
            "beneficiarioTipo": categoria,
            "descrizione": (
                "Opportunità territoriale presente "
                "nella pagina bandi del GAL Piceno."
            ),
            "requisiti": (
                "Consultare il bando ufficiale GAL Piceno."
            ),
            "dotazione": (
                "Verificare sulla fonte ufficiale"
            ),
            "territorio": "GAL Piceno",
            "url": GAL_URL,
            "fonteAutomatica": True,
            "versioneMotore": VERSIONE,
            "ultimoControllo": OGGI.isoformat(),
        }

        risultati.append(
            {
                "esito": "PUBBLICABILE",
                "bando": bando,
            }
        )

        print(
            f"PUBBLICABILE: {titolo} -> {scadenza}"
        )

    return risultati


def identita_url(url):
    if not url_ufficiale(url):
        return ""
    parti = urlparse(url)
    id_regione = parse_qs(parti.query).get("idb", [""])[0]
    if parti.hostname.endswith("regione.marche.it") and id_regione.isdecimal():
        return f"regione.marche.it?idb={id_regione}"
    if parti.path.rstrip("/") in ("", "/bandi", "/Entra-in-Regione/Bandi-e-opportunita/Bandi-attivi"):
        return ""
    return parti.netloc.lower() + parti.path.rstrip("/") + (f"?{parti.query}" if parti.query else "")


def trova_esistente(database, nuovo):
    url = identita_url(nuovo.get("url", ""))
    for bando in database:
        if nuovo.get("id") and nuovo["id"] == bando.get("id"):
            return bando
        if nuovo.get("ente") == bando.get("ente"):
            if nuovo.get("idFonte") and str(nuovo["idFonte"]) == str(bando.get("idFonte")):
                return bando
        if url and url == identita_url(bando.get("url", "")):
            return bando
    return None


def aggiorna_database(database, risultati):
    from collections import Counter

    conteggi = Counter()
    for risultato in risultati:
        esito = risultato["esito"]
        conteggi[esito] += 1
        if esito == "PUBBLICABILE":
            nuovo = risultato["bando"]
            esistente = trova_esistente(database, nuovo)
            if esistente is None:
                database.append(nuovo)
            elif esistente.get("fonteAutomatica") is True:
                esistente.update({chiave: valore for chiave, valore in nuovo.items() if chiave != "id"})
        elif esito == "CHIUSO":
            esistente = trova_esistente(database, risultato)
            if esistente and esistente.get("fonteAutomatica") is True:
                esistente["stato"] = "CHIUSO"
    for bando in database:
        scadenza = data_obj(bando.get("scadenza"))
        if bando.get("stato") in {"APERTO", "PROGRAMMATO"} and not territorio_applicabile(
            bando["nome"], bando.get("beneficiari", ""), bando.get("territorio") or "Regione Marche",
        ):
            bando["stato"] = "FUORI_TERRITORIO"
        if bando.get("stato") in {"APERTO", "PROGRAMMATO"} and scadenza and scadenza < OGGI:
            bando["stato"] = "SCADUTO"
    database.sort(key=lambda b: (
        b.get("stato") not in {"APERTO", "PROGRAMMATO"},
        b.get("scadenza") or "9999-12-31",
        b["nome"].casefold(),
    ))
    return dict(conteggi)


def applica_revisioni(database, revisioni):
    """Applica solo decisioni esplicite provenienti dalla coda nel repository."""
    if not isinstance(revisioni, list):
        raise ValueError("La coda di revisione deve essere una lista")
    for voce in revisioni:
        if voce["stato"] == "da_verificare":
            continue
        if voce["stato"] != "approvato":
            raise ValueError("Stato di revisione sconosciuto")
        verificato = data_obj(voce.get("verificatoIl"))
        if not verificato or verificato > OGGI or not url_ufficiale(voce.get("urlEvidenza", "")):
            raise ValueError("La revisione richiede una data valida e una fonte ufficiale")
        nuovo = voce["bando"]
        if not identita_url(nuovo.get("url", "")):
            raise ValueError("La revisione richiede l’URL della scheda ufficiale")
        precedente = trova_esistente(database, nuovo)
        if voce["azione"] == "proroga":
            nuova_data = data_obj(nuovo.get("scadenza"))
            if not precedente or not nuova_data or not data_obj(precedente.get("scadenza")):
                raise ValueError("Proroga senza una scheda e una scadenza corrispondenti")
            data_corrente = data_obj(precedente["scadenza"])
            if nuova_data < data_corrente:
                continue
            if nuova_data > data_corrente or precedente.get("stato") == "SCADUTO":
                precedente.update(
                    scadenza=nuova_data.isoformat(),
                    scadenzaTesto=nuovo.get("scadenzaTesto") or formatta_data(nuova_data.isoformat()),
                    stato="APERTO" if nuova_data >= OGGI else "SCADUTO",
                    urlVerifica=voce["urlEvidenza"],
                )
            continue
        if voce["azione"] != "scheda":
            raise ValueError("Azione di revisione sconosciuta")
        relativa = nuovo.get("tipoScadenza") == "RELATIVA"
        scadenza = data_obj(nuovo.get("scadenza"))
        if not (scadenza or (relativa and nuovo.get("scadenzaTesto"))):
            raise ValueError("La scheda richiede una scadenza verificabile")
        if not pubblicabile(nuovo.get("beneficiarioTipo")) or not territorio_applicabile(
            nuovo["nome"], nuovo.get("requisiti", ""), nuovo["territorio"],
        ):
            raise ValueError("Beneficiario o territorio della scheda non ammesso")
        bando = dict(
            nuovo,
            id=precedente["id"] if precedente else genera_id(nuovo["ente"], identita_url(nuovo["url"])),
            stato="SCADUTO" if scadenza and scadenza < OGGI else "APERTO",
            fonteAutomatica=False,
            ultimoControllo=verificato.isoformat(),
            urlVerifica=voce["urlEvidenza"],
        )
        if precedente is None:
            database.append(bando)
        else:
            precedente.update(bando)


def proponi_pdf(url):
    from fonti_ufficiali import testo_pdf

    testo = testo_pdf(scarica_risorsa(url, limite=8_000_000))
    date = sorted({
        data for match in SCADENZA.finditer(testo) if (data := converti_data(match[1]))
    })
    return {
        "stato": "da_verificare",
        "azione": "scheda",
        "urlEvidenza": url,
        "bando": {"urlPdf": url},
        "dateRilevate": date,
    }


def main():
    import argparse
    from copy import deepcopy

    parser = argparse.ArgumentParser(description="Aggiorna il catalogo BandiAP")
    parser.add_argument("--dry-run", action="store_true", help="Controlla le fonti senza scrivere il catalogo")
    parser.add_argument("--proponi-pdf", metavar="URL", help="Stampa una proposta da verificare")
    parser.add_argument("--solo-revisioni", action="store_true", help="Elabora soltanto la coda editoriale")
    args = parser.parse_args()
    if args.proponi_pdf:
        print(json.dumps(proponi_pdf(args.proponi_pdf), ensure_ascii=False, indent=2))
        return
    with (BASE_DIR / "revisione_bandi.json").open(encoding="utf-8") as file:
        revisioni = json.load(file)
    database = carica_database()
    iniziale = deepcopy(database)
    risultati = []
    if not args.solo_revisioni:
        from concurrent.futures import ThreadPoolExecutor

        controlli = (controlla_regione, controlla_camera, controlla_gal, controlla_fonti_aggiuntive)
        with ThreadPoolExecutor(max_workers=len(controlli)) as executor:
            verifiche = [executor.submit(controlla) for controlla in controlli]
            for verifica in verifiche:
                risultati.extend(verifica.result())
    conteggi = aggiorna_database(database, risultati)
    applica_revisioni(database, revisioni)
    valida_database(database)
    print(f"BandiAP {VERSIONE}: {len(iniziale)} → {len(database)} record; {conteggi}")
    if not args.dry_run and iniziale != database:
        salva_database(database)


if __name__ == "__main__":
    main()
