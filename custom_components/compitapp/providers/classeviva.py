"""Provider ClasseViva (Gruppo Spaggiari Parma).

Usa l'API REST dell'app mobile (web.spaggiari.eu/rest/v1). Un account genitore con più
figli riceve al login l'elenco dei profili (`choices`): per ogni figlio si fa un login con
il suo `ident`. ClasseViva restituisce sempre i dati completi del periodo richiesto.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import date, datetime, timedelta
from typing import Any

import aiohttp

from ..modelli import (Alunno, Assenza, Comunicazione, Compito, Lezione, Nota, Promemoria,
                       Snapshot, Voto, a_data, parse_voto)
from .base import TIMEOUT, ErroreAutenticazione, ErroreConnessione, Provider

_LOGGER = logging.getLogger(__name__)

BASE = "https://web.spaggiari.eu/rest/v1/"
HEADERS = {
    "User-Agent": "CVVS/std/4.1.7 Android/10",
    "Z-Dev-Apikey": "Tg1NWEwNGIgIC0K",
    "Content-Type": "application/json",
}

_TIPO_ASSENZA = {"ABA0": "assenza", "ABR0": "ritardo", "ABR1": "ritardo", "ABU0": "uscita"}
_CATEGORIA_NOTA = {"NTCL": "disciplinare", "NTTE": "annotazione", "NTWN": "richiamo", "NTST": "sanzione"}
_TIPO_VOTO = {"scritto": "scritto", "orale": "orale", "pratico": "pratico"}


def id_numerico(ident: str) -> str:
    """'S1234567X' → '1234567' (l'id usato negli URL)."""
    return re.sub(r"\D", "", ident or "")


class ClasseVivaProvider(Provider):
    id = "classeviva"
    nome = "ClasseViva Spaggiari"

    def __init__(self, sessione: aiohttp.ClientSession, credenziali: dict[str, Any]) -> None:
        super().__init__(sessione, credenziali)
        self._token: dict[str, tuple[str, datetime]] = {}   # ident → (token, scadenza)
        self._da_scelta: set[str] = set()                    # ident ottenuti da `choices`

    # ── autenticazione ───────────────────────────────────────────────────────
    async def _auth(self, ident: str | None) -> dict[str, Any]:
        try:
            async with self._sessione.post(
                BASE + "auth/login", headers=HEADERS, timeout=TIMEOUT,
                json={"ident": ident, "pass": self.password, "uid": self.username},
            ) as r:
                stato = r.status
                corpo = await r.json(content_type=None) if stato < 500 else None
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise ErroreConnessione(f"ClasseViva non raggiungibile: {err}") from err
        if stato in (400, 401, 403, 422):
            raise ErroreAutenticazione("ClasseViva: utente o password errati")
        if stato >= 400 or not isinstance(corpo, dict):
            raise ErroreConnessione(f"ClasseViva: errore {stato} al login")
        if corpo.get("token") and corpo.get("ident"):
            self._token[corpo["ident"]] = (corpo["token"], _scadenza(corpo.get("expire")))
        return corpo

    async def login(self) -> list[Alunno]:
        corpo = await self._auth(None)
        scelte = corpo.get("choices") or []
        alunni: list[Alunno] = []
        if scelte:
            # Account genitore con più figli: un profilo per figlio
            for s in scelte:
                ident = s.get("ident")
                if not ident:
                    continue
                self._da_scelta.add(ident)
                nome, cognome = _dividi_nome(s.get("name", ""))
                alunni.append(Alunno(id=ident, nome=nome, cognome=cognome, scuola=s.get("school", "") or ""))
        elif corpo.get("ident"):
            alunni.append(Alunno(id=corpo["ident"], nome=(corpo.get("firstName") or "").title(),
                                 cognome=(corpo.get("lastName") or "").title()))
        else:
            raise ErroreAutenticazione("ClasseViva: nessun alunno associato all'account")

        # La scheda dell'alunno ha nome e scuola più affidabili
        completi = []
        for a in alunni:
            try:
                card = (await self._get(a, "card")).get("card") or {}
            except (ErroreConnessione, ErroreAutenticazione) as err:
                _LOGGER.debug("ClasseViva: scheda di %s non leggibile: %s", a.id, err)
                card = {}
            completi.append(Alunno(
                id=a.id,
                nome=(card.get("firstName") or a.nome or "Studente").title(),
                cognome=(card.get("lastName") or a.cognome).title(),
                scuola=" ".join(x for x in (card.get("schName"), card.get("schDedication")) if x) or a.scuola,
            ))
        return completi

    async def _token_per(self, ident: str, forza: bool = False) -> str:
        tok = self._token.get(ident)
        if tok and not forza and datetime.now() < tok[1]:
            return tok[0]
        corpo = await self._auth(ident if ident in self._da_scelta else None)
        if ident in self._token:
            return self._token[ident][0]
        if corpo.get("token"):
            return corpo["token"]
        raise ErroreAutenticazione("ClasseViva: impossibile accedere al profilo dell'alunno")

    async def _get(self, alunno: Alunno, percorso: str, riprova: bool = True) -> dict[str, Any]:
        token = await self._token_per(alunno.id)
        url = f"{BASE}students/{id_numerico(alunno.id)}/{percorso}"
        try:
            async with self._sessione.get(url, headers={**HEADERS, "Z-Auth-Token": token},
                                          timeout=TIMEOUT) as r:
                stato = r.status
                corpo = await r.json(content_type=None) if stato < 400 else None
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise ErroreConnessione(f"ClasseViva non raggiungibile: {err}") from err
        if stato in (401, 403):
            if riprova:
                await self._token_per(alunno.id, forza=True)
                return await self._get(alunno, percorso, riprova=False)
            raise ErroreAutenticazione(f"ClasseViva: accesso negato a {percorso}")
        if stato >= 400 or not isinstance(corpo, dict):
            raise ErroreConnessione(f"ClasseViva: errore {stato} da {percorso}")
        return corpo

    async def scarica(self, alunno: Alunno, ultimo_sync: datetime | None) -> Snapshot:
        oggi = date.today()
        f = lambda d: d.strftime("%Y%m%d")  # noqa: E731
        percorsi = {
            "voti": "grades",
            "agenda": f"agenda/all/{f(oggi - timedelta(days=30))}/{f(oggi + timedelta(days=90))}",
            "assenze": "absences/details",
            "lezioni": f"lessons/{f(oggi - timedelta(days=28))}/{f(oggi)}",
            "note": "notes/all",
            "bacheca": "noticeboard",
        }
        # Il token va ottenuto una volta sola prima delle richieste in parallelo
        await self._token_per(alunno.id)
        risultati = await asyncio.gather(*(self._get(alunno, p) for p in percorsi.values()),
                                         return_exceptions=True)
        dati: dict[str, dict] = {}
        for chiave, ris in zip(percorsi, risultati):
            if isinstance(ris, ErroreAutenticazione):
                raise ris
            if isinstance(ris, Exception):
                if all(isinstance(x, Exception) for x in risultati):
                    raise ErroreConnessione(f"ClasseViva: nessun dato ricevuto ({ris})")
                _LOGGER.warning("ClasseViva: %s non disponibile per %s: %s", chiave, alunno.nome, ris)
                dati[chiave] = {}
            else:
                dati[chiave] = ris
        return analizza_classeviva(alunno, **dati)


def _scadenza(valore: Any) -> datetime:
    try:
        scad = datetime.fromisoformat(str(valore))
        if scad.tzinfo:
            scad = scad.astimezone().replace(tzinfo=None)
        return scad - timedelta(minutes=5)
    except (TypeError, ValueError):
        return datetime.now() + timedelta(minutes=60)


def _dividi_nome(nome: str) -> tuple[str, str]:
    """ClasseViva dà 'COGNOME NOME' nelle scelte: meglio separarli, la card poi corregge."""
    parti = (nome or "").strip().title().split()
    if len(parti) < 2:
        return (parti[0] if parti else "Studente"), ""
    return " ".join(parti[1:]), parti[0]


def analizza_classeviva(alunno: Alunno, voti: dict | None = None, agenda: dict | None = None,
                        assenze: dict | None = None, lezioni: dict | None = None,
                        note: dict | None = None, bacheca: dict | None = None) -> Snapshot:
    """Converte le risposte JSON di ClasseViva in uno Snapshot."""
    snap = Snapshot(alunno=alunno)

    for g in (voti or {}).get("grades") or []:
        if g.get("canceled"):
            continue
        giorno = a_data(g.get("evtDate"))
        materia = (g.get("subjectDesc") or "").strip()
        valore = str(g.get("displayValue") or "").strip()
        if not giorno or not materia or not valore:
            continue
        numero = g.get("decimalValue")
        if not isinstance(numero, (int, float)):
            numero = parse_voto(valore)
        componente = (g.get("componentDesc") or "").strip().lower()
        snap.voti.append(Voto(
            data=giorno, materia=materia, valore=valore, numero=numero,
            tipo=_TIPO_VOTO.get(componente, componente),
            descrizione=(g.get("notesForFamily") or "").strip(),
            fa_media=(g.get("color") or "").lower() != "blue",   # i voti blu non fanno media
            uid=f"cv-voto:{g['evtId']}" if g.get("evtId") else None,
        ))

    for e in (agenda or {}).get("agenda") or []:
        giorno = a_data(e.get("evtDatetimeBegin"))
        testo = (e.get("notes") or "").strip()
        if not giorno or not testo:
            continue
        uid = f"cv-ag:{e['evtId']}" if e.get("evtId") else None
        docente = (e.get("authorName") or "").strip().title()
        if e.get("evtCode") == "AGHW":
            snap.compiti.append(Compito(data=giorno, materia=(e.get("subjectDesc") or "Compito").strip(),
                                        testo=testo, docente=docente, uid=uid))
        else:
            snap.promemoria.append(Promemoria(data=giorno, testo=testo, docente=docente, uid=uid))

    for a in (assenze or {}).get("events") or []:
        tipo = _TIPO_ASSENZA.get(a.get("evtCode", ""))
        giorno = a_data(a.get("evtDate"))
        if not tipo or not giorno:
            continue
        snap.assenze.append(Assenza(
            data=giorno, tipo=tipo, giustificata=bool(a.get("isJustified")),
            descrizione=(a.get("justifReasonDesc") or "").strip(),
            ora=a.get("evtHPos") if isinstance(a.get("evtHPos"), int) else None,
            uid=f"cv-ab:{a['evtId']}" if a.get("evtId") else None,
        ))

    for lz in (lezioni or {}).get("lessons") or []:
        giorno = a_data(lz.get("evtDate"))
        ora = lz.get("evtHPos")
        materia = (lz.get("subjectDesc") or "").strip()
        if not giorno or not materia or not isinstance(ora, int):
            continue
        durata = lz.get("evtDuration") if isinstance(lz.get("evtDuration"), int) else 1
        for i in range(max(1, min(durata, 4))):
            snap.lezioni.append(Lezione(
                data=giorno, ora=ora + i, materia=materia,
                docente=(lz.get("authorName") or "").strip().title(),
                argomento=(lz.get("lessonArg") or "").strip() if i == 0 else "",
            ))

    for codice, elenco in (note or {}).items():
        if not isinstance(elenco, list):
            continue
        for n in elenco:
            giorno = a_data(n.get("evtDate"))
            testo = (n.get("evtText") or "").strip()
            if giorno and testo:
                snap.note.append(Nota(
                    data=giorno, testo=testo, docente=(n.get("authorName") or "").strip().title(),
                    categoria=_CATEGORIA_NOTA.get(codice, codice.lower()),
                    uid=f"cv-nota:{codice}:{n['evtId']}" if n.get("evtId") else None,
                ))

    for b in (bacheca or {}).get("items") or []:
        giorno = a_data(b.get("pubDT") or b.get("cntValidFrom"))
        titolo = (b.get("cntTitle") or "").strip()
        if not giorno or not titolo:
            continue
        snap.comunicazioni.append(Comunicazione(
            data=giorno, titolo=titolo, categoria=(b.get("cntCategory") or "").strip(),
            allegati=[x.get("fileName", "") for x in b.get("attachments") or [] if x.get("fileName")],
            letta=bool(b.get("readStatus")) if "readStatus" in b else None,
            uid=f"cv-bac:{b['pubId']}" if b.get("pubId") else None,
        ))
    return snap
