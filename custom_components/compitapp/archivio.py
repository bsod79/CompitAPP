"""Archivio locale dei dati di ogni alunno e rilevamento delle novità.

I registri non restituiscono sempre tutto (Argo per esempio manda solo le variazioni e solo
le lezioni recenti): l'archivio unisce quello che arriva a ogni aggiornamento, riconosce
gli elementi nuovi tramite la loro chiave stabile e scarta quelli troppo vecchi.
Questo modulo non dipende da Home Assistant: lo stato si salva come dict JSON.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from .modelli import CLASSI, TIPI, Alunno, Compito, Snapshot, _Elemento, parse_voto
from .orario import giorni_di_scuola, ricostruisci_orario

# Quanto a lungo si conserva ciascun tipo di elemento (giorni nel passato)
CONSERVA_GIORNI = {
    "compiti": 60,
    "promemoria": 60,
    "lezioni": 150,
    "comunicazioni": 365,
}
# Voti, assenze e note valgono per l'anno scolastico in corso
PER_ANNO_SCOLASTICO = ("voti", "assenze", "note")


def inizio_anno_scolastico(oggi: date) -> date:
    return date(oggi.year if oggi.month >= 9 else oggi.year - 1, 9, 1)


def _e_novita(tipo: str, el: _Elemento, oggi: date) -> bool:
    """Un elemento mai visto merita una notifica? (es. non un compito già scaduto)"""
    d = el.giorno
    if d is None:
        return True
    if tipo in ("compiti", "promemoria"):
        return d >= oggi
    if tipo == "lezioni":
        return False
    return d >= oggi - timedelta(days=30)


@dataclass
class Novita:
    alunno: Alunno
    elementi: dict[str, list[_Elemento]] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return any(self.elementi.values())


class Archivio:
    VERSIONE = 1

    def __init__(self, dati: dict[str, Any] | None = None) -> None:
        dati = dati or {}
        self._alunni: dict[str, dict[str, Any]] = dati.get("alunni", {})

    def a_dict(self) -> dict[str, Any]:
        return {"versione": self.VERSIONE, "alunni": self._alunni}

    def _stato(self, alunno_id: str) -> dict[str, Any]:
        stato = self._alunni.setdefault(alunno_id, {})
        stato.setdefault("inizializzato", False)
        stato.setdefault("ultimo_sync", None)
        stato.setdefault("fatti", [])
        elementi = stato.setdefault("elementi", {})
        for tipo in TIPI:
            elementi.setdefault(tipo, {})
        return stato

    def ultimo_sync(self, alunno_id: str) -> datetime | None:
        v = self._alunni.get(alunno_id, {}).get("ultimo_sync")
        return datetime.fromisoformat(v) if v else None

    def aggiorna(self, snap: Snapshot, adesso: datetime) -> Novita:
        """Unisce lo snapshot all'archivio. Restituisce gli elementi nuovi
        (nessuno al primo aggiornamento di un alunno, per non inondare di notifiche)."""
        oggi = adesso.date()
        stato = self._stato(snap.alunno.id)
        elementi = stato["elementi"]
        novita = Novita(snap.alunno)

        for uid in snap.rimossi:
            for archivio_tipo in elementi.values():
                for k in [k for k in archivio_tipo if k == uid or k.startswith(uid + "#")]:
                    del archivio_tipo[k]

        for tipo, lista in snap.per_tipo():
            archivio_tipo = elementi[tipo]
            for el in lista:
                k = el.chiave
                if k not in archivio_tipo and stato["inizializzato"] and _e_novita(tipo, el, oggi):
                    novita.elementi.setdefault(tipo, []).append(el)
                archivio_tipo[k] = el.a_dict()

        self._pulisci(stato, oggi)
        stato["inizializzato"] = True
        stato["ultimo_sync"] = adesso.isoformat()
        return novita

    def _pulisci(self, stato: dict[str, Any], oggi: date) -> None:
        inizio_anno = inizio_anno_scolastico(oggi).isoformat()
        for tipo, archivio_tipo in stato["elementi"].items():
            if tipo in PER_ANNO_SCOLASTICO:
                limite = inizio_anno
            elif tipo in CONSERVA_GIORNI:
                limite = (oggi - timedelta(days=CONSERVA_GIORNI[tipo])).isoformat()
            else:
                continue
            for k in [k for k, v in archivio_tipo.items() if (v.get("data") or "9999") < limite]:
                del archivio_tipo[k]
        compiti = stato["elementi"]["compiti"]
        stato["fatti"] = [k for k in stato["fatti"] if k in compiti]

    def imposta_fatto(self, alunno_id: str, chiave: str, fatto: bool) -> bool:
        stato = self._stato(alunno_id)
        if chiave not in stato["elementi"]["compiti"]:
            return False
        fatti = set(stato["fatti"])
        fatti.add(chiave) if fatto else fatti.discard(chiave)
        stato["fatti"] = sorted(fatti)
        return True

    def dati(self, alunno: Alunno, oggi: date | None = None) -> DatiAlunno:
        stato = self._stato(alunno.id)
        oggetti = {
            tipo: [CLASSI[tipo].da_dict(v) for v in stato["elementi"][tipo].values()]
            for tipo in TIPI
        }
        ultimo = stato.get("ultimo_sync")
        return DatiAlunno(
            alunno=alunno,
            fatti=set(stato["fatti"]),
            ultimo_sync=datetime.fromisoformat(ultimo) if ultimo else None,
            oggi=oggi,
            **oggetti,
        )


@dataclass
class DatiAlunno:
    """Vista in sola lettura dei dati di un alunno, già ordinati e con i calcoli più comuni."""

    alunno: Alunno
    compiti: list = field(default_factory=list)
    voti: list = field(default_factory=list)
    assenze: list = field(default_factory=list)
    note: list = field(default_factory=list)
    comunicazioni: list = field(default_factory=list)
    promemoria: list = field(default_factory=list)
    lezioni: list = field(default_factory=list)
    fatti: set[str] = field(default_factory=set)
    ultimo_sync: datetime | None = None
    oggi: date | None = None

    def __post_init__(self) -> None:
        self.compiti.sort(key=lambda c: (c.data, c.materia.lower()))
        self.promemoria.sort(key=lambda p: p.data)
        for lista in (self.voti, self.assenze, self.note, self.comunicazioni):
            lista.sort(key=lambda e: e.data, reverse=True)
        self.orario = ricostruisci_orario(self.lezioni, self.oggi)

    # ── compiti ──────────────────────────────────────────────────────────────
    def compiti_tra(self, dal: date, al: date) -> list[Compito]:
        return [c for c in self.compiti if dal <= c.data <= al]

    def e_fatto(self, compito: Compito) -> bool:
        return compito.chiave in self.fatti

    # ── voti ─────────────────────────────────────────────────────────────────
    def _numeri(self, voti) -> list[float]:
        out = []
        for v in voti:
            if not v.fa_media:
                continue
            n = v.numero if v.numero is not None else parse_voto(v.valore)
            if n is not None:
                out.append(n)
        return out

    def media(self) -> float | None:
        n = self._numeri(self.voti)
        return round(sum(n) / len(n), 2) if n else None

    def medie_per_materia(self) -> dict[str, float]:
        per: dict[str, list] = {}
        for v in self.voti:
            per.setdefault(v.materia, []).append(v)
        out = {}
        for materia, voti in sorted(per.items()):
            n = self._numeri(voti)
            if n:
                out[materia] = round(sum(n) / len(n), 2)
        return out

    # ── orario ───────────────────────────────────────────────────────────────
    def orario_del_giorno(self, giorno: date) -> list[dict]:
        return [s for s in self.orario if s["giorno"] == giorno.weekday()]

    def giorno_di_scuola(self, giorno: date) -> bool:
        return giorno.weekday() in giorni_di_scuola(self.orario)
