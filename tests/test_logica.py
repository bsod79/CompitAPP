"""Test della logica che non dipende da Home Assistant: voti, archivio, orario, testi, parser."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from custom_components.compitapp.archivio import Archivio
from custom_components.compitapp.modelli import (Alunno, Compito, Comunicazione, Lezione,
                                                 Snapshot, Voto, parse_voto)
from custom_components.compitapp.orario import ricostruisci_orario
from custom_components.compitapp.providers.argo import alunno_da_profilo, analizza_dashboard
from custom_components.compitapp.providers.classeviva import (_dividi_nome, analizza_classeviva,
                                                              id_numerico)
from custom_components.compitapp.testo import riepilogo_compiti

ALUNNO = Alunno(id="A1", nome="Marco", cognome="Rossi")
ADESSO = datetime(2026, 12, 3, 18, 0)
OGGI = ADESSO.date()


@pytest.mark.parametrize(("valore", "atteso"), [
    ("7", 7.0), ("7,5", 7.5), ("7.5", 7.5), ("7+", 7.25), ("7-", 6.75), ("6½", 6.5),
    ("6 1/2", 6.5), ("6/7", 6.5), ("6-7", 6.5), ("10", 10.0), (8, 8.0),
    ("ottimo", None), ("NC", None), ("", None), (None, None), ("11", None), ("5/9", None),
])
def test_parse_voto(valore, atteso):
    assert parse_voto(valore) == atteso


def test_chiave_stabile_e_uid():
    a = Compito(data=OGGI, materia="Italiano", testo="Pag. 12  es. 3")
    b = Compito(data=OGGI, materia="italiano", testo="pag. 12 es. 3")
    assert a.chiave == b.chiave                     # spazi e maiuscole non contano
    assert Compito(data=OGGI, materia="X", testo="Y", uid="reg:1#0").chiave == "reg:1#0"


def test_testi_lunghi_non_duplicano():
    """Il vecchio add-on rinotificava i compiti oltre i 500 caratteri a ogni sync."""
    arch = Archivio()
    lungo = "x" * 2000
    snap = Snapshot(alunno=ALUNNO, compiti=[Compito(data=OGGI + timedelta(days=1), materia="Mat", testo=lungo)])
    arch.aggiorna(snap, ADESSO)
    assert not arch.aggiorna(snap, ADESSO + timedelta(minutes=30))


def test_archivio_novita():
    arch = Archivio()
    domani = OGGI + timedelta(days=1)
    primo = Snapshot(alunno=ALUNNO, compiti=[Compito(data=domani, materia="Mat", testo="es. 1")])
    assert not arch.aggiorna(primo, ADESSO), "il primo aggiornamento non genera notifiche"

    secondo = Snapshot(alunno=ALUNNO, compiti=[
        Compito(data=domani, materia="Mat", testo="es. 1"),          # già visto
        Compito(data=domani, materia="Ita", testo="tema"),           # nuovo
        Compito(data=OGGI - timedelta(days=2), materia="Sto", testo="vecchio"),  # nuovo ma scaduto
    ], voti=[Voto(data=OGGI, materia="Mat", valore="8", numero=8.0)])
    nov = arch.aggiorna(secondo, ADESSO)
    assert [c.materia for c in nov.elementi["compiti"]] == ["Ita"]
    assert len(nov.elementi["voti"]) == 1

    dati = arch.dati(ALUNNO, OGGI)
    assert len(dati.compiti) == 3
    assert dati.media() == 8.0


def test_archivio_due_fratelli_stessa_circolare():
    """Con l'add-on la circolare arrivava solo al primo fratello (uid UNIQUE globale)."""
    arch = Archivio()
    sorella = Alunno(id="A2", nome="Giulia")
    for al in (ALUNNO, sorella):
        arch.aggiorna(Snapshot(alunno=al), ADESSO)
    circolare = Comunicazione(data=OGGI, titolo="Sciopero", uid="bac:99")
    for al in (ALUNNO, sorella):
        nov = arch.aggiorna(Snapshot(alunno=al, comunicazioni=[circolare]), ADESSO)
        assert len(nov.elementi["comunicazioni"]) == 1


def test_archivio_rimossi_e_pulizia():
    arch = Archivio()
    vecchio = Compito(data=OGGI - timedelta(days=90), materia="A", testo="vecchio")
    riga = [Compito(data=OGGI, materia="B", testo="1", uid="reg:5#0"),
            Compito(data=OGGI, materia="B", testo="2", uid="reg:5#1")]
    arch.aggiorna(Snapshot(alunno=ALUNNO, compiti=[vecchio, *riga]), ADESSO)
    dati = arch.dati(ALUNNO, OGGI)
    assert [c.testo for c in dati.compiti] == ["1", "2"]         # il compito di 90 giorni fa è scartato

    arch.aggiorna(Snapshot(alunno=ALUNNO, rimossi={"reg:5"}), ADESSO)
    assert arch.dati(ALUNNO, OGGI).compiti == []


def test_archivio_serializzazione_e_fatti():
    arch = Archivio()
    c = Compito(data=OGGI, materia="Mat", testo="es")
    arch.aggiorna(Snapshot(alunno=ALUNNO, compiti=[c]), ADESSO)
    assert arch.imposta_fatto(ALUNNO.id, c.chiave, True)
    assert not arch.imposta_fatto(ALUNNO.id, "inesistente", True)
    copia = Archivio(arch.a_dict())
    dati = copia.dati(ALUNNO, OGGI)
    assert dati.e_fatto(dati.compiti[0])
    assert dati.compiti[0].data == OGGI
    assert copia.ultimo_sync(ALUNNO.id) == ADESSO


def test_voti_che_non_fanno_media():
    arch = Archivio()
    arch.aggiorna(Snapshot(alunno=ALUNNO, voti=[
        Voto(data=OGGI, materia="Mat", valore="4", numero=4.0, fa_media=False),
        Voto(data=OGGI, materia="Mat", valore="8", numero=8.0, tipo="orale"),
        Voto(data=OGGI, materia="Ita", valore="6+", tipo="scritto"),
    ]), ADESSO)
    dati = arch.dati(ALUNNO, OGGI)
    assert dati.medie_per_materia() == {"Ita": 6.25, "Mat": 8.0}


def test_orario_ricostruito():
    lunedi = date(2026, 11, 30)
    lezioni = []
    for settimana in range(3):
        base = lunedi - timedelta(weeks=settimana)
        lezioni += [Lezione(data=base, ora=1, materia="MATEMATICA", docente="M. ROSSI"),
                    Lezione(data=base, ora=2, materia="ITALIANO"),
                    Lezione(data=base + timedelta(days=1), ora=1, materia="INGLESE")]
    orario = ricostruisci_orario(lezioni, oggi=lunedi + timedelta(days=2))
    assert {(s["giorno"], s["ora"], s["materia"]) for s in orario} == {
        (0, 1, "Matematica"), (0, 2, "Italiano"), (1, 1, "Inglese")}
    assert orario[0]["docente"] == "M. Rossi"


def test_riepilogo_html_sicuro():
    c = Compito(data=OGGI + timedelta(days=1), materia="Mat", testo="calcola 3 < 5 & <b>")
    r = riepilogo_compiti("Marco", [c], c.data, c.data, OGGI)
    assert r["titolo"] == "Compiti di Marco per domani"
    assert "3 < 5" in r["testo"]
    assert "&lt;b&gt;" in r["html"] and "<b>" not in r["html"]
    vuoto = riepilogo_compiti("Marco", [], OGGI, OGGI, OGGI)
    assert "Nessun compito" in vuoto["testo"]


# ── Argo ────────────────────────────────────────────────────────────────────
def test_argo_dashboard():
    dati = [{
        "registro": [
            {"pk": 10, "datGiorno": "2026-12-01", "ora": 2, "materia": "MATEMATICA",
             "docente": "(Prof. ROSSI MARIO)", "attivita": "Frazioni",
             "compiti": [{"compito": "Es. 1-5 pag. 30", "dataConsegna": "2026-12-04"},
                         {"compito": "Studiare", "dataConsegna": "2026-12-05"}]},
            {"pk": 11, "operazione": "D"},
        ],
        "voti": [{"pk": 1, "datGiorno": "2026-11-20", "desMateria": "ITALIANO", "codCodice": "7+",
                  "valore": 7.25, "codTipo": "S", "descrizioneProva": "Tema"}],
        "votiGiornalieri": [{"datGiorno": "2026-11-21", "desMateria": "STORIA", "codVoto": "6½"}],
        "appello": [{"pk": 2, "data": "2026-11-25", "codEvento": "A", "giustificata": "N"},
                    {"pk": 3, "data": "2026-11-26", "codEvento": "I", "daGiustificare": False},
                    {"pk": 4, "data": "2026-11-27", "codEvento": "X"}],
        "bacheca": [{"pk": 5, "data": "2026-11-28", "messaggio": "Uscita didattica al museo",
                     "categoria": "Circolari", "autore": "Dirigente",
                     "listaAllegati": [{"nomeFile": "a.pdf"}], "isPresaVisione": False}],
        "promemoria": [{"pk": 6, "datGiorno": "2026-12-10", "desAnnotazioni": "Portare il flauto",
                        "docente": "Prof.ssa BIANCHI"}],
        "noteDisciplinari": [],
    }]
    snap = analizza_dashboard(ALUNNO, dati)
    assert [(c.data.isoformat(), c.uid) for c in snap.compiti] == [("2026-12-04", "reg:10#0"), ("2026-12-05", "reg:10#1")]
    assert snap.compiti[0].docente == "ROSSI MARIO"
    assert snap.lezioni[0].argomento == "Frazioni"
    assert snap.rimossi == {"reg:11"}
    assert [(v.valore, v.numero, v.tipo) for v in snap.voti] == [("7+", 7.25, "scritto"), ("6½", 6.5, "")]
    assert [(a.tipo, a.giustificata) for a in snap.assenze] == [("assenza", False), ("ritardo", True)]
    com = snap.comunicazioni[0]
    assert (com.titolo, com.mittente, com.allegati, com.letta) == ("Uscita didattica al museo", "Dirigente", ["a.pdf"], False)
    assert snap.promemoria[0].docente == "BIANCHI"


def test_argo_alunno_da_profilo():
    login = {"codMin": "sg12345", "username": "genitore"}
    profilo = {"alunno": {"nome": "MARCO", "cognome": "ROSSI", "pk": 777},
               "scheda": {"classe": {"desDenominazione": "2", "desSezione": "B"},
                          "scuola": {"descrizione": "IC Verdi"}},
               "anno": {"dataInizio": "2026-09-01"}}
    a = alunno_da_profilo(login, profilo, 0)
    assert (a.id, a.nome_completo, a.classe, a.scuola) == ("SG12345:777", "Marco Rossi", "2B", "IC Verdi")
    assert alunno_da_profilo(login, {}, 1).nome == "Figlio 2"


# ── ClasseViva ──────────────────────────────────────────────────────────────
def test_classeviva_parser():
    snap = analizza_classeviva(
        ALUNNO,
        voti={"grades": [
            {"evtId": 1, "evtDate": "2026-11-20", "subjectDesc": "MATEMATICA", "displayValue": "7½",
             "decimalValue": 7.5, "componentDesc": "Scritto", "color": "green"},
            {"evtId": 2, "evtDate": "2026-11-21", "subjectDesc": "STORIA", "displayValue": "6",
             "decimalValue": 6, "color": "blue"},
            {"evtId": 3, "evtDate": "2026-11-22", "subjectDesc": "ARTE", "displayValue": "8", "canceled": True},
        ]},
        agenda={"agenda": [
            {"evtId": 10, "evtCode": "AGHW", "evtDatetimeBegin": "2026-12-04T08:00:00+01:00",
             "notes": "Esercizi pag. 40", "subjectDesc": "INGLESE", "authorName": "VERDI ANNA"},
            {"evtId": 11, "evtCode": "AGNT", "evtDatetimeBegin": "2026-12-05T00:00:00+01:00",
             "notes": "Verifica di storia", "authorName": "NERI"},
        ]},
        assenze={"events": [{"evtId": 20, "evtCode": "ABR1", "evtDate": "2026-11-25", "isJustified": True}]},
        lezioni={"lessons": [{"evtDate": "2026-12-01", "evtHPos": 3, "evtDuration": 2,
                              "subjectDesc": "SCIENZE", "authorName": "BLU", "lessonArg": "Cellula"}]},
        note={"NTCL": [{"evtId": 30, "evtDate": "2026-11-26", "evtText": "Disturba", "authorName": "ROSSI"}],
              "NTTE": []},
        bacheca={"items": [{"pubId": 40, "pubDT": "2026-11-28T10:00:00+01:00", "cntTitle": "Sciopero",
                            "cntCategory": "Circolare", "readStatus": False,
                            "attachments": [{"fileName": "c.pdf"}]}]},
    )
    assert [(v.valore, v.numero, v.fa_media, v.tipo) for v in snap.voti] == [
        ("7½", 7.5, True, "scritto"), ("6", 6, False, "")]
    assert [(c.materia, c.data.isoformat(), c.uid) for c in snap.compiti] == [("INGLESE", "2026-12-04", "cv-ag:10")]
    assert snap.promemoria[0].testo == "Verifica di storia"
    assert snap.assenze[0].tipo == "ritardo" and snap.assenze[0].giustificata
    assert [(l.ora, l.argomento) for l in snap.lezioni] == [(3, "Cellula"), (4, "")]
    assert snap.note[0].categoria == "disciplinare"
    assert snap.comunicazioni[0].allegati == ["c.pdf"] and snap.comunicazioni[0].letta is False


def test_classeviva_utilita():
    assert id_numerico("S1234567X") == "1234567"
    assert _dividi_nome("ROSSI MARCO") == ("Marco", "Rossi")
    assert _dividi_nome("") == ("Studente", "")
