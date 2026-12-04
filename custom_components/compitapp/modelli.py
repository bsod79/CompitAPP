"""Modelli dati comuni a tutti i registri elettronici.

Ogni provider (Argo, ClasseViva, …) converte le risposte della propria API in questi
oggetti: il resto dell'integrazione non conosce i formati dei singoli registri.
Questo modulo non dipende da Home Assistant.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, fields
from datetime import date, datetime
from typing import Any, ClassVar

# Tipi di elemento gestiti, nell'ordine in cui compaiono nello Snapshot
TIPI = ("compiti", "voti", "assenze", "note", "comunicazioni", "promemoria", "lezioni")


def _norm(testo: Any) -> str:
    return re.sub(r"\s+", " ", str(testo or "")).strip().lower()


def _hash(*parti: Any) -> str:
    return hashlib.sha1("\x1f".join(_norm(p) for p in parti).encode("utf-8")).hexdigest()[:16]


def a_data(valore: Any) -> date | None:
    """Converte '2026-03-04', '2026-03-04T10:00:00+01:00', '20260304', date, datetime in date."""
    if valore is None or valore == "":
        return None
    if isinstance(valore, datetime):
        return valore.date()
    if isinstance(valore, date):
        return valore
    s = str(valore).strip()
    for fmt, n in (("%Y-%m-%d", 10), ("%Y%m%d", 8), ("%d/%m/%Y", 10)):
        try:
            return datetime.strptime(s[:n], fmt).date()
        except ValueError:
            continue
    return None


_VOTO_FRAZIONI = {"½": 0.5, "1/2": 0.5, "mezzo": 0.5}


def parse_voto(valore: Any) -> float | None:
    """Valore numerico di un voto scritto come lo scrivono i docenti.

    '7' → 7, '7,5' → 7.5, '7+' → 7.25, '7-' → 6.75, '6½' / '6 1/2' → 6.5,
    '6/7' e '6-7' → 6.5. Giudizi ('ottimo', 'NC', …) → None.
    """
    if valore is None:
        return None
    if isinstance(valore, (int, float)):
        n = float(valore)
        return n if 0 <= n <= 10 else None
    s = str(valore).strip().lower().replace(",", ".")
    if not s:
        return None
    for k, v in _VOTO_FRAZIONI.items():
        m = re.fullmatch(rf"(\d{{1,2}})\s*{re.escape(k)}", s)
        if m:
            return _in_scala(int(m.group(1)) + v)
    if m := re.fullmatch(r"(\d{1,2}(?:\.\d+)?)", s):
        return _in_scala(float(m.group(1)))
    if m := re.fullmatch(r"(\d{1,2})\s*(\+{1,2}|-{1,2})", s):
        delta = 0.25 * len(m.group(2))
        return _in_scala(int(m.group(1)) + (delta if m.group(2)[0] == "+" else -delta))
    if m := re.fullmatch(r"(\d{1,2})\s*[/-]\s*(\d{1,2})", s):
        a, b = int(m.group(1)), int(m.group(2))
        if b == a + 1:
            return _in_scala((a + b) / 2)
    return None


def _in_scala(n: float) -> float | None:
    return round(n, 2) if 0 <= n <= 10 else None


@dataclass
class _Elemento:
    """Base: ogni elemento ha una chiave stabile per riconoscere i duplicati."""

    _CAMPI_CHIAVE: ClassVar[tuple[str, ...]] = ()

    @property
    def chiave(self) -> str:
        uid = getattr(self, "uid", None)
        if uid:
            return str(uid)
        return _hash(*(getattr(self, c) for c in self._CAMPI_CHIAVE))

    @property
    def giorno(self) -> date | None:
        return getattr(self, "data", None)

    def a_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for f in fields(self):
            v = getattr(self, f.name)
            out[f.name] = v.isoformat() if isinstance(v, date) else (list(v) if isinstance(v, tuple) else v)
        return out

    @classmethod
    def da_dict(cls, d: dict[str, Any]):
        kwargs = {}
        for f in fields(cls):
            if f.name not in d:
                continue
            v = d[f.name]
            if "date" in str(f.type) and v is not None:
                v = a_data(v)
            kwargs[f.name] = v
        return cls(**kwargs)


@dataclass
class Compito(_Elemento):
    data: date                      # data di consegna
    materia: str
    testo: str
    assegnato_il: date | None = None
    docente: str = ""
    uid: str | None = None
    _CAMPI_CHIAVE: ClassVar[tuple[str, ...]] = ("data", "materia", "testo")


@dataclass
class Voto(_Elemento):
    data: date
    materia: str
    valore: str                     # come lo mostra il registro: '7+', '6½', 'ottimo'
    numero: float | None = None     # valore numerico per le medie (None = non numerico)
    tipo: str = ""                  # scritto / orale / pratico
    descrizione: str = ""
    docente: str = ""
    fa_media: bool = True
    uid: str | None = None
    _CAMPI_CHIAVE: ClassVar[tuple[str, ...]] = ("data", "materia", "valore", "tipo")


@dataclass
class Assenza(_Elemento):
    data: date
    tipo: str                       # assenza / ritardo / uscita / altro
    giustificata: bool = False
    descrizione: str = ""
    ora: int | None = None
    uid: str | None = None
    _CAMPI_CHIAVE: ClassVar[tuple[str, ...]] = ("data", "tipo", "ora")


@dataclass
class Nota(_Elemento):
    data: date
    testo: str
    docente: str = ""
    categoria: str = "disciplinare"  # disciplinare / annotazione / richiamo / sanzione
    uid: str | None = None
    _CAMPI_CHIAVE: ClassVar[tuple[str, ...]] = ("data", "testo")


@dataclass
class Comunicazione(_Elemento):
    data: date
    titolo: str
    testo: str = ""
    mittente: str = ""
    categoria: str = ""
    url: str = ""
    allegati: list[str] = field(default_factory=list)
    letta: bool | None = None
    uid: str | None = None
    _CAMPI_CHIAVE: ClassVar[tuple[str, ...]] = ("data", "titolo")


@dataclass
class Promemoria(_Elemento):
    data: date
    testo: str
    docente: str = ""
    uid: str | None = None
    _CAMPI_CHIAVE: ClassVar[tuple[str, ...]] = ("data", "testo")


@dataclass
class Lezione(_Elemento):
    data: date
    ora: int
    materia: str
    docente: str = ""
    argomento: str = ""
    _CAMPI_CHIAVE: ClassVar[tuple[str, ...]] = ("data", "ora", "materia")


CLASSI: dict[str, type[_Elemento]] = {
    "compiti": Compito,
    "voti": Voto,
    "assenze": Assenza,
    "note": Nota,
    "comunicazioni": Comunicazione,
    "promemoria": Promemoria,
    "lezioni": Lezione,
}


@dataclass(frozen=True)
class Alunno:
    """Un figlio collegato a un account. `id` deve restare stabile nel tempo."""

    id: str
    nome: str
    cognome: str = ""
    classe: str = ""
    scuola: str = ""
    extra: dict[str, Any] = field(default_factory=dict, compare=False, hash=False)

    @property
    def nome_completo(self) -> str:
        return f"{self.nome} {self.cognome}".strip()

    def a_dict(self) -> dict[str, Any]:
        return {"id": self.id, "nome": self.nome, "cognome": self.cognome,
                "classe": self.classe, "scuola": self.scuola, "extra": dict(self.extra)}

    @classmethod
    def da_dict(cls, d: dict[str, Any]) -> Alunno:
        return cls(id=str(d["id"]), nome=d.get("nome", ""), cognome=d.get("cognome", ""),
                   classe=d.get("classe", ""), scuola=d.get("scuola", ""), extra=dict(d.get("extra") or {}))


@dataclass
class Snapshot:
    """Quello che un provider ha letto dal registro per un alunno in un ciclo di aggiornamento.

    `rimossi`: uid eliminati dal registro (es. operazioni 'D' di Argo). Un uid `x` rimuove
    anche gli elementi con uid `x#…` (es. i compiti di una riga di registro cancellata).
    `completo`: True se il provider restituisce sempre tutto (non solo le variazioni).
    """

    alunno: Alunno
    compiti: list[Compito] = field(default_factory=list)
    voti: list[Voto] = field(default_factory=list)
    assenze: list[Assenza] = field(default_factory=list)
    note: list[Nota] = field(default_factory=list)
    comunicazioni: list[Comunicazione] = field(default_factory=list)
    promemoria: list[Promemoria] = field(default_factory=list)
    lezioni: list[Lezione] = field(default_factory=list)
    rimossi: set[str] = field(default_factory=set)

    def per_tipo(self):
        for tipo in TIPI:
            yield tipo, getattr(self, tipo)
