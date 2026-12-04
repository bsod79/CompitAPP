"""Testi pronti per notifiche e mail (testo semplice e HTML). Non dipende da Home Assistant."""
from __future__ import annotations

from datetime import date
from html import escape
from itertools import groupby

from .modelli import Assenza, Comunicazione, Compito, Nota, Promemoria, Voto, _Elemento, a_data

GIORNI = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"]
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
        "agosto", "settembre", "ottobre", "novembre", "dicembre"]

_EMOJI_MATERIE = [
    ("motori", "⚽"), ("italiano", "📝"), ("storia", "📜"), ("tecnologia", "💻"),
    ("inglese", "🇬🇧"), ("religione", "✝️"), ("matematica", "🔢"), ("arte", "🎨"),
    ("scienze", "🔬"), ("geografia", "🌍"), ("musica", "🎵"), ("laboratorio", "🧪"),
    ("francese", "🗣️"), ("spagnolo", "🗣️"), ("tedesco", "🗣️"), ("latino", "🏺"),
    ("greco", "🏺"), ("fisica", "⚛️"), ("chimica", "⚗️"), ("informatica", "💻"),
    ("filosofia", "🤔"), ("educazione civica", "🏛️"),
]

TIPO_ASSENZA = {"assenza": "Assenza", "ritardo": "Ritardo", "uscita": "Uscita anticipata"}


def emoji_materia(materia: str) -> str:
    m = (materia or "").lower()
    return next((e for k, e in _EMOJI_MATERIE if k in m), "📚")


def data_ita(d: date | str | None) -> str:
    d = a_data(d)
    if d is None:
        return ""
    return f"{GIORNI[d.weekday()]} {d.day} {MESI[d.month - 1]}"


def _periodo(dal: date, al: date, oggi: date) -> str:
    if dal == al:
        if dal == oggi:
            return "oggi"
        if (dal - oggi).days == 1:
            return "domani"
        return data_ita(dal).lower()
    return f"da {data_ita(dal).lower()} a {data_ita(al).lower()}"


def riepilogo_compiti(
    nome: str,
    compiti: list[Compito],
    dal: date,
    al: date,
    oggi: date,
    fatti: set[str] | None = None,
    orario: list[dict] | None = None,
) -> dict[str, str]:
    """Testo e HTML dei compiti di un alunno in un periodo (per mail, notify, TTS…)."""
    fatti = fatti or set()
    periodo = _periodo(dal, al, oggi)
    titolo = f"Compiti di {nome} per {periodo}"
    un_giorno = dal == al

    righe: list[str] = [titolo, ""]
    html: list[str] = [
        f'<h2 style="margin:0 0 12px;font-family:sans-serif">📚 {escape(titolo)}</h2>'
    ]
    if not compiti:
        righe.append("Nessun compito 🎉")
        html.append('<p style="font-family:sans-serif">Nessun compito 🎉</p>')
    for giorno, gruppo in groupby(compiti, key=lambda c: c.data):
        if not un_giorno:
            righe.append(f"📅 {data_ita(giorno)}")
            html.append(
                f'<h3 style="margin:16px 0 6px;font-family:sans-serif;color:#4f46e5">'
                f"📅 {escape(data_ita(giorno))}</h3>"
            )
        html.append('<table style="border-collapse:collapse;width:100%;font-family:sans-serif">')
        for c in gruppo:
            spunta = " ✅" if c.chiave in fatti else ""
            righe.append(f"{emoji_materia(c.materia)} {c.materia}{spunta}\n{c.testo}")
            html.append(
                '<tr><td style="padding:8px;border-bottom:1px solid #e2e8f0;vertical-align:top;'
                f'white-space:nowrap;font-weight:600">{emoji_materia(c.materia)} {escape(c.materia)}{spunta}</td>'
                '<td style="padding:8px;border-bottom:1px solid #e2e8f0;white-space:pre-line">'
                f"{escape(c.testo)}</td></tr>"
            )
        html.append("</table>")
        righe.append("")

    if orario:
        righe.append(f"🗓️ Orario di {periodo}")
        html.append(f'<h3 style="margin:16px 0 6px;font-family:sans-serif">🗓️ Orario di {escape(periodo)}</h3><ol style="font-family:sans-serif">')
        for s in orario:
            righe.append(f"{s['ora']}ª {emoji_materia(s['materia'])} {s['materia']}")
            html.append(f"<li value=\"{int(s['ora'])}\">{escape(s['materia'])}</li>")
        html.append("</ol>")

    return {"titolo": titolo, "testo": "\n".join(righe).strip(), "html": "".join(html)}


def messaggio_novita(tipo: str, nome: str, el: _Elemento) -> tuple[str, str]:
    """(titolo, messaggio) in testo semplice per l'evento di un elemento nuovo."""
    if isinstance(el, Compito):
        return (f"📚 Nuovo compito per {nome}",
                f"{emoji_materia(el.materia)} {el.materia} — per {data_ita(el.data)}\n{el.testo}")
    if isinstance(el, Voto):
        extra = f"\n{el.descrizione}" if el.descrizione else ""
        tipo_voto = f" ({el.tipo})" if el.tipo else ""
        return (f"⭐ Nuovo voto per {nome}", f"{el.materia}: {el.valore}{tipo_voto}{extra}")
    if isinstance(el, Assenza):
        stato = "giustificata" if el.giustificata else "da giustificare"
        return (f"🏠 {TIPO_ASSENZA.get(el.tipo, el.tipo.capitalize())} — {nome}",
                f"{data_ita(el.data)} ({stato})")
    if isinstance(el, Nota):
        docente = f" — {el.docente}" if el.docente else ""
        return (f"⚠️ Nota ({el.categoria}) per {nome}", f"{data_ita(el.data)}{docente}\n{el.testo}")
    if isinstance(el, Comunicazione):
        corpo = el.titolo + (f"\n{el.testo[:500]}" if el.testo else "")
        return (f"📢 Comunicazione scuola — {nome}", corpo)
    if isinstance(el, Promemoria):
        docente = f" — {el.docente}" if el.docente else ""
        return (f"📋 Promemoria per {nome}", f"{data_ita(el.data)}{docente}\n{el.testo}")
    return (f"CompitAPP — {nome}", tipo)
