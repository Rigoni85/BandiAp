import copy
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import aggiorna_bandi as motore
from fonti_ufficiali import allegato_bando, testo_pdf, url_ufficiale

URL = motore.REGIONE_URL + "?idb=123"
ENTE = "Regione Marche"


class CatalogoTest(unittest.TestCase):
    def setUp(self):
        oggi = patch.object(motore, "OGGI", date(2026, 12, 4))
        oggi.start()
        self.addCleanup(oggi.stop)

    def avviso(self, testo, titolo="Contributi per famiglie", pdf=""):
        return motore.valuta_avviso(titolo, URL, ENTE, ENTE, testo, pdf, id_fonte="123")

    def test_scadenza_inclusiva_e_beneficiari(self):
        bando = self.avviso("Scadenza: venerdì 4 dicembre 2026")["bando"]
        self.assertEqual(bando["stato"], "APERTO")
        self.assertEqual(bando["beneficiarioTipo"], "PERSONA_FISICA")
        self.assertEqual(bando["scadenza"], "2026-12-04")
        self.assertEqual(self.avviso("Scadenza: 03/12/2026")["esito"], "SCADUTO")

    def test_apertura_futura(self):
        testo = "Presentazione delle domande dal 10/12/2026 al 31/01/2027"
        bando = self.avviso(testo)["bando"]
        self.assertEqual(bando["stato"], "PROGRAMMATO")
        self.assertEqual(bando["prossimaApertura"], "2026-12-10")

    def test_date_conflittuali_e_non_rilevanti(self):
        self.assertEqual(self.avviso("Scadenza: 10/12/2026 Scadenza: 20/12/2026")["esito"], "DA_VERIFICARE")
        self.assertEqual(self.avviso("Spese sostenute dal 10/12/2026 al 15/01/2027")["esito"], "DA_VERIFICARE")

    def test_territorio_e_beneficiario(self):
        self.assertEqual(self.avviso("Scadenza: 30/12/2026", "Bando GAL Montefeltro per famiglie")["esito"], "FUORI_TERRITORIO")
        self.assertEqual(self.avviso("Scadenza: 30/12/2026", "Voucher generico")["esito"], "ESCLUSO")
        self.assertEqual(self.avviso("Scadenza: 30/12/2026", "Bando per le PMI")["bando"]["beneficiarioTipo"], "IMPRESA")

    def test_beneficiario_diretto_prevale_sul_titolo(self):
        testo = "Soggetti ammessi beneficiari: Ambiti Territoriali Sociali delle Marche Scadenza: 30/12/2026"
        self.assertEqual(self.avviso(testo)["esito"], "ESCLUSO")

    def test_pdf_con_scadenza(self):
        risultato = self.avviso("", pdf="Scadenza per la presentazione delle domande: 20/12/2026")
        self.assertEqual(risultato["bando"]["scadenza"], "2026-12-20")

    def test_scadenza_pdf_in_conflitto_con_pagina_o_elenco(self):
        pdf = "Scadenza: 20/12/2026"
        self.assertEqual(self.avviso("Scadenza: 15/12/2026", pdf=pdf)["esito"], "DA_VERIFICARE")
        esito = motore.valuta_avviso(
            "Contributi per famiglie", URL, ENTE, ENTE, "", pdf, scadenza_elenco="2026-12-15",
        )
        self.assertEqual(esito["esito"], "DA_VERIFICARE")

    def test_sospensione_delle_domande_nel_pdf(self):
        esito = self.avviso("Scadenza: 20/12/2026", pdf="Sospesa la presentazione delle domande")
        self.assertEqual(esito["esito"], "CHIUSO")

    def test_avvisi_provinciali_da_elenco_ufficiale(self):
        ente = "Provincia di Ascoli Piceno"
        base = "https://www.provincia.ap.it/it/news?type=3"
        scheda = "https://www.provincia.ap.it/it/news/contributo-famiglie"
        pagina = '<a href="/it/news/contributo-famiglie">Contributo per famiglie</a>'
        with patch.object(motore, "FONTI", [(ente, base, ente)]), \
                patch.object(motore, "controlla_autoimpiego", return_value={}), \
                patch.object(motore, "scarica", side_effect=[pagina, "Scadenza: 20/12/2026"]):
            risultati = motore.controlla_fonti_aggiuntive()
        self.assertEqual(risultati[1]["bando"]["url"], scheda)
        self.assertEqual(risultati[1]["bando"]["territorio"], ente)

    def test_pdf_alternativo_quando_il_primo_allegato_non_e_leggibile(self):
        pagina = '<a href="/primo.pdf">Bando</a><a href="/secondo.pdf">Avviso</a>'
        with patch("fonti_ufficiali.scarica_risorsa", side_effect=[b"HTML", b"%PDF-"]), \
                patch("fonti_ufficiali.subprocess.run") as processo:
            processo.return_value.stdout = b"Scadenza: 20/12/2026"
            estratto, url = allegato_bando(pagina, URL, str.strip)

        self.assertEqual(estratto, "Scadenza: 20/12/2026")
        self.assertTrue(url.endswith("/secondo.pdf"))
        comando = processo.call_args.args[0]
        self.assertEqual(comando[comando.index("-l") + 1], "60")

    def test_catalogo_storico_con_gal_fuori_territorio(self):
        record = self.avviso("Scadenza: 30/12/2026")["bando"]
        record.update(nome="GAL Fermano Leader: avviso per famiglie", beneficiari="")
        motore.aggiorna_database([record], [])
        self.assertEqual(record["stato"], "FUORI_TERRITORIO")

    def test_avviso_comunale_locazione(self):
        testo = (
            "Possono presentare domanda di contributo i nuclei familiari conduttori di immobili "
            "in possesso dei requisiti. Le domande dovranno essere presentate "
            "entro le ore 12:00 del giorno 23/12/2026."
        )
        bando = self.avviso(testo, titolo="Contributo al canone di locazione")["bando"]
        self.assertEqual(bando["beneficiarioTipo"], "PERSONA_FISICA")
        self.assertEqual(bando["scadenzaTesto"], "23 dicembre 2026 alle 12:00")

    def test_scadenza_pdf_con_ora_e_data_in_punti(self):
        pdf = "Sottoscritto dal richiedente, ENTRO E NON OLTRE LE ORE 23:59 DEL GIORNO 16.11.2026"
        self.assertEqual(self.avviso("", pdf=pdf)["esito"], "SCADUTO")

    def test_sportello_verificato(self):
        testo = (
            "Lazio, Umbria e Marche. 35 anni non ancora compiuti. "
            "Nei limiti delle risorse finanziarie disponibili. Stato incentivo o strumento Attivo."
        )
        with patch.object(motore, "scarica", return_value=testo):
            self.assertEqual(motore.controlla_autoimpiego()["bando"]["tipoScadenza"], "ESAURIMENTO_FONDI")
        with patch.object(motore, "scarica", return_value=testo + " Sportello chiuso."):
            self.assertEqual(motore.controlla_autoimpiego()["esito"], "CHIUSO")

    def test_pdf_reale(self):
        contenuto = b"BT /F1 14 Tf 50 700 Td (Scadenza: 20/12/2026) Tj ET"
        oggetti = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            f"<< /Length {len(contenuto)} >>\nstream\n".encode() + contenuto + b"\nendstream",
        ]
        pdf = b"%PDF-1.4\n"
        indirizzi = []
        for numero, oggetto in enumerate(oggetti, 1):
            indirizzi.append(len(pdf))
            pdf += f"{numero} 0 obj\n".encode() + oggetto + b"\nendobj\n"
        indice = len(pdf)
        pdf += b"xref\n0 6\n0000000000 65535 f \n"
        pdf += b"".join(f"{n:010} 00000 n \n".encode() for n in indirizzi)
        pdf += f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{indice}\n%%EOF\n".encode()
        self.assertIn("20/12/2026", testo_pdf(pdf))

    def test_deduplicazione_senza_perdita_editoriale(self):
        primo = self.avviso("Scadenza: 30/12/2026")
        manuale = dict(primo["bando"], id="manuale", fonteAutomatica=False, descrizione="Testo redazionale")
        manuale["url"] = URL.replace("www.regione", "static.regione")
        catalogo = [manuale]
        iniziale = copy.deepcopy(catalogo)
        motore.aggiorna_database(catalogo, [primo])
        self.assertEqual(catalogo, iniziale)
        distinti = dict(primo["bando"], id="altro", idFonte="124", url=URL.replace("123", "124"))
        motore.aggiorna_database(catalogo, [{"esito": "PUBBLICABILE", "bando": distinti}])
        self.assertEqual(len(catalogo), 2)

    def test_idempotenza_e_chiusura_esplicita(self):
        catalogo = []
        aperto = self.avviso("Scadenza: 30/12/2026")
        motore.aggiorna_database(catalogo, [aperto, copy.deepcopy(aperto)])
        self.assertEqual(len(catalogo), 1)
        motore.aggiorna_database(catalogo, [self.avviso("Sportello chiuso")])
        self.assertEqual(catalogo[0]["stato"], "CHIUSO")

    def test_catalogo_invalido_non_sovrascritto(self):
        with tempfile.TemporaryDirectory() as cartella:
            file = Path(cartella) / "bandi.json"
            file.write_text('{"bandi": 42}')
            with patch.object(motore, "BANDI_FILE", file):
                with self.assertRaises(ValueError):
                    motore.carica_database()
                with self.assertRaises(ValueError):
                    motore.salva_database([{"nome": "record incompleto"}])
            self.assertEqual(file.read_text(), '{"bandi": 42}')

    def test_indisponibilita_fonte_preserva_record(self):
        record = self.avviso("Scadenza: 30/12/2026")["bando"]
        prima = copy.deepcopy(record)
        with patch.object(motore, "scarica", side_effect=OSError("Fonte indisponibile")):
            esito = motore.leggi_avviso(record["nome"], URL, ENTE, ENTE)
        catalogo = [record]
        motore.aggiorna_database(catalogo, [esito])
        self.assertEqual(catalogo, [prima])

    def test_proroga_verificata_conserva_identita_e_testo(self):
        record = self.avviso("Scadenza: 30/11/2026")
        self.assertEqual(record["esito"], "SCADUTO")
        bando = self.avviso("Scadenza: 30/12/2026")["bando"]
        bando.update(stato="SCADUTO", fonteAutomatica=False, descrizione="Testo editoriale")
        catalogo = [bando]
        proroga = {
            "stato": "approvato", "azione": "proroga",
            "verificatoIl": "2026-12-04", "urlEvidenza": URL,
            "bando": {"url": URL, "scadenza": "2027-01-15"},
        }
        motore.applica_revisioni(catalogo, [proroga])
        motore.applica_revisioni(catalogo, [proroga])
        self.assertEqual(len(catalogo), 1)
        self.assertEqual(bando["scadenza"], "2027-01-15")
        self.assertEqual(bando["stato"], "APERTO")
        self.assertEqual(bando["descrizione"], "Testo editoriale")

    def test_proposta_pdf_richiede_approvazione(self):
        with patch.object(motore, "scarica_risorsa", return_value=b"%PDF-"), patch(
            "fonti_ufficiali.testo_pdf", return_value="Scadenza: 23/12/2026",
        ):
            proposta = motore.proponi_pdf(URL)
        self.assertEqual(proposta["dateRilevate"], ["2026-12-23"])
        catalogo = []
        motore.applica_revisioni(catalogo, [proposta])
        self.assertEqual(catalogo, [])

    def test_url_ufficiali(self):
        self.assertTrue(url_ufficiale(URL))
        self.assertFalse(url_ufficiale("https://www.regione.marche.it.example.com/bando.pdf"))
        self.assertFalse(url_ufficiale("https://www.regione.marche.it@example.com/bando.pdf"))


if __name__ == "__main__":
    unittest.main()
