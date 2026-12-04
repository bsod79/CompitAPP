"""Provider Argo DidUP Famiglia (portaleargo.it).

Login OAuth2 con PKCE come l'app ufficiale; poi un profilo per ogni figlio collegato
all'account. La dashboard restituisce le variazioni dalla data indicata: al primo
aggiornamento si chiede tutto l'anno scolastico, poi solo le novità (l'archivio conserva
il resto). Le righe con `operazione == 'D'` sono cancellazioni.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import secrets
from datetime import date, datetime, timedelta
from typing import Any

import aiohttp
from yarl import URL

from ..modelli import (Alunno, Assenza, Comunicazione, Compito, Lezione, Nota, Promemoria,
                       Snapshot, Voto, a_data, parse_voto)
from .base import TIMEOUT, ErroreAutenticazione, ErroreConnessione, ErroreProvider, Provider

_LOGGER = logging.getLogger(__name__)

ENDPOINT = "https://www.portaleargo.it/appfamiglia/api/rest/"
AUTH_URL = "https://auth.portaleargo.it/oauth2/auth"
LOGIN_URL = "https://www.portaleargo.it/auth/sso/login"
TOKEN_URL = "https://auth.portaleargo.it/oauth2/token"
REDIRECT_URI = "it.argosoft.didup.famiglia.new://login-callback"
CLIENT_ID = "72fd6dea-d0ab-4bb9-8eaa-3ac24c84886c"
SCOPE = "openid offline profile user.roles argo"
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

_RE_CHALLENGE = re.compile(r"login_challenge=([0-9a-f]+)")
_RE_CODE = re.compile(r"[?&]code=([0-9a-zA-Z\-_.]+)")

# Opzioni della dashboard (usate se il login non ne restituisce)
OPZIONI_DASHBOARD = {
    "ARGOMENTI_LEZIONE": True, "ASSENZE_PER_DATA": True, "COMPITI_ASSEGNATI": True,
    "NOTE_DISCIPLINARI": True, "ORARIO_SCOLASTICO": True, "PROMEMORIA_CLASSE": True,
    "VALUTAZIONI_GIORNALIERE": True, "VALUTAZIONI_PERIODICHE": True, "VOTI_GIUDIZI": True,
    "IGNORA_OPZIONE_VOTI_DOCENTI": True, "GIUSTIFICAZIONI_ASSENZE": True, "DOCENTI_CLASSE": True,
}

_TIPO_ASSENZA = {"A": "assenza", "I": "ritardo", "R": "ritardo", "U": "uscita", "E": "uscita"}
_TIPO_VOTO = {"S": "scritto", "O": "orale", "P": "pratico", "N": "orale"}


class ArgoProvider(Provider):
    id = "argo"
    nome = "Argo DidUP Famiglia"
    campi_extra = ("codice_scuola",)

    def __init__(self, sessione: aiohttp.ClientSession, credenziali: dict[str, Any]) -> None:
        super().__init__(sessione, credenziali)
        self._access_token: str | None = None
        self._scadenza: datetime | None = None
        self._profili: dict[str, dict[str, Any]] = {}

    @property
    def codice_scuola(self) -> str:
        return str(self._credenziali.get("codice_scuola", "")).strip().upper()

    # ── autenticazione ───────────────────────────────────────────────────────
    async def _oauth(self) -> None:
        verifier = secrets.token_hex(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        params = {
            "redirect_uri": REDIRECT_URI, "client_id": CLIENT_ID, "response_type": "code",
            "prompt": "login", "state": secrets.token_urlsafe(32), "scope": SCOPE,
            "code_challenge": challenge, "code_challenge_method": "S256",
        }
        # Sessione dedicata: il flusso OAuth ha bisogno dei cookie, che non vanno condivisi
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(), timeout=TIMEOUT,
                                         headers={"User-Agent": USER_AGENT}) as s:
            try:
                async with s.get(AUTH_URL, params=params) as r:
                    urls = [str(h.url) for h in r.history] + [str(r.url)]
                m = next((m for u in urls if (m := _RE_CHALLENGE.search(u))), None)
                if not m:
                    raise ErroreConnessione("Argo: login_challenge non trovato")
                dati = {
                    "challenge": m.group(1), "client_id": CLIENT_ID, "prefill": "true",
                    "famiglia_customer_code": self.codice_scuola, "username": self.username,
                    "password": self.password, "login": "true",
                }
                async with s.post(LOGIN_URL, data=dati, allow_redirects=False) as r:
                    location = r.headers.get("Location")
                    base = r.url
                if not location:
                    raise ErroreAutenticazione("Argo: codice scuola, utente o password errati")
                for _ in range(10):
                    if m := _RE_CODE.search(location):
                        break
                    url = base.join(URL(location))
                    async with s.get(url, allow_redirects=False) as r:
                        location = r.headers.get("Location") or ""
                        base = r.url
                else:
                    raise ErroreConnessione("Argo: codice di autorizzazione non ricevuto")
                async with s.post(TOKEN_URL, data={
                    "code": m.group(1), "grant_type": "authorization_code",
                    "redirect_uri": REDIRECT_URI, "code_verifier": verifier, "client_id": CLIENT_ID,
                }) as r:
                    token = await r.json(content_type=None)
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                raise ErroreConnessione(f"Argo non raggiungibile: {err}") from err
        if not isinstance(token, dict) or "access_token" not in token:
            raise ErroreAutenticazione("Argo: token non ricevuto")
        self._access_token = token["access_token"]
        self._scadenza = datetime.now() + timedelta(seconds=int(token.get("expires_in", 3600)) - 120)

    async def login(self) -> list[Alunno]:
        await self._oauth()
        risposta = await self._richiesta("POST", "login", None, json={
            "clientID": secrets.token_urlsafe(64),
            "lista-x-auth-token": "[]",
            "x-auth-token-corrente": "null",
            "lista-opzioni-notifiche": "{}",
        }, riprova=False)
        profili = risposta.get("data") or []
        if not profili:
            raise ErroreAutenticazione("Argo: nessun profilo associato all'account")

        self._profili = {}
        alunni: list[Alunno] = []
        for i, prof in enumerate(profili):
            if prof.get("profiloDisabilitato"):
                continue
            prof = {**prof, "codMin": prof.get("codMin") or self.codice_scuola}
            try:
                info = (await self._richiesta("GET", "profilo", prof, riprova=False)).get("data") or {}
            except ErroreProvider as err:
                _LOGGER.debug("Argo: profilo %s non leggibile: %s", i, err)
                info = {}
            alunno = alunno_da_profilo(prof, info, i)
            opzioni = prof.get("opzioni")
            if isinstance(opzioni, list) and opzioni:
                opzioni = {o.get("chiave"): o.get("valore") for o in opzioni if o.get("chiave")}
            self._profili[alunno.id] = {
                **prof,
                "opzioni_dashboard": opzioni if isinstance(opzioni, dict) and opzioni else OPZIONI_DASHBOARD,
                "inizio_anno": alunno.extra.get("inizio_anno"),
            }
            alunni.append(alunno)
        return alunni

    # ── richieste ────────────────────────────────────────────────────────────
    def _headers(self, profilo: dict[str, Any] | None) -> dict[str, str]:
        h = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Authorization": f"Bearer {self._access_token}",
        }
        if profilo:
            h["x-auth-token"] = str(profilo.get("token", ""))
            h["x-cod-min"] = str(profilo.get("codMin", self.codice_scuola))
        return h

    async def _richiesta(self, metodo: str, percorso: str, profilo: dict[str, Any] | None,
                         json: dict | None = None, riprova: bool = True) -> dict[str, Any]:
        try:
            async with self._sessione.request(metodo, ENDPOINT + percorso, json=json,
                                              headers=self._headers(profilo), timeout=TIMEOUT) as r:
                stato = r.status
                corpo = await r.json(content_type=None) if stato < 400 else None
        except (aiohttp.ClientError, TimeoutError) as err:
            raise ErroreConnessione(f"Argo non raggiungibile: {err}") from err
        except ValueError:
            stato, corpo = 0, None   # risposta vuota o non JSON: di solito sessione scaduta

        scaduta = stato in (401, 403) or (stato < 400 and not corpo)
        if scaduta:
            if riprova and profilo is not None:
                _LOGGER.debug("Argo: sessione scaduta su %s, nuovo login", percorso)
                await self.login()
                nuovo = self._profili.get(profilo.get("_alunno_id", ""))
                return await self._richiesta(metodo, percorso, nuovo or profilo, json=json, riprova=False)
            if stato in (401, 403):
                raise ErroreAutenticazione(f"Argo: accesso negato ({stato})")
            raise ErroreConnessione(f"Argo: risposta non valida da {percorso}")
        if stato >= 400:
            raise ErroreConnessione(f"Argo: errore {stato} da {percorso}")
        if not isinstance(corpo, dict):
            raise ErroreConnessione(f"Argo: risposta inattesa da {percorso}")
        return corpo

    async def scarica(self, alunno: Alunno, ultimo_sync: datetime | None) -> Snapshot:
        if not self._profili or not self._access_token or (self._scadenza and datetime.now() >= self._scadenza):
            await self.login()
        profilo = self._profili.get(alunno.id)
        if profilo is None:
            raise ErroreProvider(f"Argo: l'alunno {alunno.nome_completo} non è più collegato all'account")
        profilo["_alunno_id"] = alunno.id

        if ultimo_sync:
            dal = datetime.combine(ultimo_sync.date() - timedelta(days=1), datetime.min.time())
        else:
            inizio = a_data(profilo.get("inizio_anno")) or _inizio_anno(date.today())
            dal = datetime.combine(inizio, datetime.min.time())
        risposta = await self._richiesta("POST", "dashboard/dashboard", profilo, json={
            "dataultimoaggiornamento": dal.strftime("%Y-%m-%d %H:%M:%S"),
            "opzioni": json.dumps(profilo["opzioni_dashboard"]),
        })
        dati = (risposta.get("data") or {}).get("dati") or []
        return analizza_dashboard(alunno, dati)


def _inizio_anno(oggi: date) -> date:
    return date(oggi.year if oggi.month >= 9 else oggi.year - 1, 9, 1)


def _primo(d: dict[str, Any], *chiavi: str, default: Any = "") -> Any:
    for k in chiavi:
        v = d.get(k)
        if v not in (None, ""):
            return v
    return default


def _docente(v: Any) -> str:
    return re.sub(r"^\(?\s*(prof\.?(ssa)?\s+)?|\)\s*$", "", str(v or ""), flags=re.I).strip()


def alunno_da_profilo(login: dict[str, Any], profilo: dict[str, Any], indice: int) -> Alunno:
    """Alunno da un elemento della risposta di login e dalla risposta di `profilo`."""
    a = profilo.get("alunno") or {}
    scheda = profilo.get("scheda") or {}
    classe = scheda.get("classe") or {}
    scuola = scheda.get("scuola") or {}
    cod_min = str(login.get("codMin", "")).upper()
    pk = a.get("pk")
    alunno_id = f"{cod_min}:{pk}" if pk else f"{cod_min}:{login.get('username', '')}:{indice}"
    nome = (a.get("nome") or "").strip().title()
    cognome = (a.get("cognome") or "").strip().title()
    if not nome:
        nome = (a.get("nominativo") or "").strip().title() or f"Figlio {indice + 1}"
    return Alunno(
        id=alunno_id,
        nome=nome,
        cognome=cognome,
        classe=f"{classe.get('desDenominazione', '')}{classe.get('desSezione', '')}".strip(),
        scuola=(scuola.get("descrizione") or "").strip(),
        extra={"inizio_anno": (profilo.get("anno") or {}).get("dataInizio")},
    )


def analizza_dashboard(alunno: Alunno, dati: list[dict[str, Any]]) -> Snapshot:
    """Converte `data.dati` della dashboard Argo in uno Snapshot."""
    snap = Snapshot(alunno=alunno)

    def cancellato(riga: dict, prefisso: str) -> bool:
        if riga.get("operazione") == "D":
            if riga.get("pk"):
                snap.rimossi.add(f"{prefisso}:{riga['pk']}")
            return True
        return False

    def uid(riga: dict, prefisso: str) -> str | None:
        return f"{prefisso}:{riga['pk']}" if riga.get("pk") else None

    for sez in dati:
        for r in sez.get("registro") or []:
            if cancellato(r, "reg"):
                continue
            giorno = a_data(r.get("datGiorno"))
            materia = (r.get("materia") or "").strip()
            docente = _docente(r.get("docente"))
            ora = r.get("ora")
            if giorno and materia and isinstance(ora, int):
                snap.lezioni.append(Lezione(data=giorno, ora=ora, materia=materia, docente=docente,
                                            argomento=(r.get("attivita") or "").strip()))
            for i, c in enumerate(r.get("compiti") or []):
                consegna = a_data(c.get("dataConsegna"))
                testo = (c.get("compito") or "").strip()
                if consegna and testo:
                    base = uid(r, "reg")
                    snap.compiti.append(Compito(
                        data=consegna, materia=materia or "Compito", testo=testo,
                        assegnato_il=giorno, docente=docente,
                        uid=f"{base}#{i}" if base else None,
                    ))

        for v in (sez.get("voti") or []) + (sez.get("votiGiornalieri") or []):
            if cancellato(v, "voto"):
                continue
            giorno = a_data(_primo(v, "datGiorno", "data"))
            materia = (_primo(v, "desMateria", "materia")).strip()
            numero_api = _primo(v, "valore", "decValore", "decVoto", default=None)
            valore = str(_primo(v, "codCodice", "codVoto", default=numero_api if numero_api is not None else "")).strip()
            if not giorno or not materia or not valore:
                continue
            numero = numero_api if isinstance(numero_api, (int, float)) and 0 < numero_api <= 10 else parse_voto(valore)
            snap.voti.append(Voto(
                data=giorno, materia=materia, valore=valore, numero=numero,
                tipo=_TIPO_VOTO.get(str(v.get("codTipo", "")).upper(), ""),
                descrizione=str(_primo(v, "descrizioneProva", "desCommento")).strip(),
                docente=_docente(v.get("docente")), uid=uid(v, "voto"),
            ))

        for a in (sez.get("appello") or []) + (sez.get("assenze") or []):
            if cancellato(a, "app"):
                continue
            tipo = _TIPO_ASSENZA.get(str(_primo(a, "codEvento")).upper())
            giorno = a_data(_primo(a, "data", "datAssenza", "datGiorno"))
            if not tipo or not giorno:
                continue
            giust = _primo(a, "giustificata", "flgGiustificata", default=None)
            if isinstance(giust, str):
                giustificata = giust.upper() == "S"
            elif isinstance(giust, bool):
                giustificata = giust
            else:
                giustificata = not a.get("daGiustificare", False)
            snap.assenze.append(Assenza(
                data=giorno, tipo=tipo, giustificata=giustificata,
                descrizione=str(_primo(a, "descrizione", "desAssenza", "nota")).strip(),
                uid=uid(a, "app"),
            ))

        for n in sez.get("noteDisciplinari") or []:
            if cancellato(n, "nota"):
                continue
            giorno = a_data(_primo(n, "datNota", "data", "datEvento"))
            testo = str(_primo(n, "desNota", "nota", "testo", "descrizione")).strip()
            if giorno and testo:
                snap.note.append(Nota(data=giorno, testo=testo, docente=_docente(n.get("docente")),
                                      categoria="disciplinare", uid=uid(n, "nota")))

        for b in sez.get("bacheca") or []:
            if cancellato(b, "bac"):
                continue
            giorno = a_data(_primo(b, "data", "datPubblicazione", "datEvento"))
            messaggio = str(_primo(b, "desMessaggio", "messaggio")).strip()
            titolo = str(_primo(b, "desOggetto", "oggetto")).strip() or messaggio.split("\n")[0][:120]
            if not giorno or not titolo:
                continue
            allegati = [str(_primo(x, "descrizioneFile", "nomeFile")) for x in b.get("listaAllegati") or []]
            snap.comunicazioni.append(Comunicazione(
                data=giorno, titolo=titolo, testo=messaggio if messaggio != titolo else "",
                mittente=str(_primo(b, "desMittente", "autore")).strip(),
                categoria=str(b.get("categoria") or "").strip(), url=str(b.get("url") or ""),
                allegati=[x for x in allegati if x],
                letta=bool(b.get("isPresaVisione")) if "isPresaVisione" in b else None,
                uid=f"bac:{b['pk']}" if b.get("pk") else (str(b["uid"]) if b.get("uid") else None),
            ))

        for b in sez.get("bachecaAlunno") or []:
            if cancellato(b, "baca"):
                continue
            giorno = a_data(_primo(b, "data", "datEvento"))
            titolo = str(_primo(b, "desOggetto", "messaggio", "nomeFile")).strip()
            if giorno and titolo:
                snap.comunicazioni.append(Comunicazione(
                    data=giorno, titolo=titolo[:200], testo=titolo if len(titolo) > 200 else "",
                    categoria="Alunno",
                    allegati=[b["nomeFile"]] if b.get("nomeFile") else [],
                    letta=bool(b.get("isPresaVisione")) if "isPresaVisione" in b else None,
                    uid=uid(b, "baca"),
                ))

        for p in sez.get("promemoria") or []:
            if cancellato(p, "prom"):
                continue
            giorno = a_data(_primo(p, "datGiorno", "data"))
            testo = str(_primo(p, "desAnnotazioni", "testo")).strip()
            if giorno and testo:
                snap.promemoria.append(Promemoria(data=giorno, testo=testo,
                                                  docente=_docente(p.get("docente")), uid=uid(p, "prom")))
    return snap
