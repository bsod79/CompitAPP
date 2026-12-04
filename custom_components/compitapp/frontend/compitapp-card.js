/*
 * CompitAPP card per le dashboard di Home Assistant.
 *
 *   type: custom:compitapp-card
 *   entity: sensor.marco_rossi_registro   # il sensore "Registro" del figlio
 *   vista: riepilogo | compiti | voti | orario | comunicazioni | assenze | lezioni | famiglia
 *   giorni: 7          # vista compiti: quanti giorni mostrare
 *   titolo: "..."      # facoltativo; false per nasconderlo
 *
 * La vista "famiglia" non richiede `entity`: mostra tutti i figli (o quelli in `entities`).
 * Nessuna dipendenza esterna: un solo file, colori presi dal tema di Home Assistant.
 */

const VERSIONE = "2.0.0";

const VISTE = {
  riepilogo: "Riepilogo",
  compiti: "Compiti",
  voti: "Andamento voti",
  orario: "Orario",
  comunicazioni: "Comunicazioni",
  assenze: "Assenze",
  lezioni: "Argomenti delle lezioni",
  famiglia: "Famiglia",
};

const GIORNI = ["Domenica", "Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato"];
const GIORNI_BREVI = ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab"];
const MESI = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"];

const MATERIE = [
  ["motori", "⚽", 142], ["italiano", "📝", 38], ["storia", "📜", 330], ["tecnologia", "💻", 174],
  ["inglese", "🇬🇧", 217], ["religione", "✝️", 270], ["matematica", "🔢", 245], ["arte", "🎨", 350],
  ["scienze", "🔬", 160], ["geografia", "🌍", 48], ["musica", "🎵", 199], ["laboratorio", "🧪", 186],
  ["francese", "🗣️", 292], ["spagnolo", "🗣️", 292], ["tedesco", "🗣️", 292], ["latino", "🏺", 25],
  ["greco", "🏺", 25], ["fisica", "⚛️", 190], ["chimica", "⚗️", 100], ["informatica", "💻", 174],
  ["filosofia", "🤔", 260], ["educazione civica", "🏛️", 24],
];

const TIPI_ASSENZA = { assenza: "Assenza", ritardo: "Ritardo", uscita: "Uscita anticipata" };

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function infoMateria(materia) {
  const m = (materia || "").toLowerCase();
  const trovata = MATERIE.find(([k]) => m.includes(k));
  if (trovata) return { emoji: trovata[1], hue: trovata[2] };
  let h = 0;
  for (const c of m) h = (h * 31 + c.charCodeAt(0)) % 360;
  return { emoji: "📚", hue: h };
}

const isoLocale = (d) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const daIso = (s) => {
  const [y, m, d] = String(s).slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d);
};
const piuGiorni = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);

function etichettaGiorno(iso, oggi) {
  const d = daIso(iso);
  const diff = Math.round((d - oggi) / 86400000);
  if (diff === 0) return "Oggi";
  if (diff === 1) return "Domani";
  if (diff === -1) return "Ieri";
  return `${GIORNI[d.getDay()]} ${d.getDate()} ${MESI[d.getMonth()]}`;
}
const dataBreve = (iso) => {
  const d = daIso(iso);
  return `${d.getDate()} ${MESI[d.getMonth()]}`;
};

function classeVoto(n, soglia) {
  if (n === null || n === undefined) return "neutro";
  if (n < soglia) return "male";
  if (n < soglia + 1) return "medio";
  return "bene";
}
const fmtNum = (n) => (n === null || n === undefined ? "—" : Number(n).toLocaleString("it-IT", { maximumFractionDigits: 2 }));

const chip = (materia) => {
  const { emoji, hue } = infoMateria(materia);
  return `<span class="chip" style="--h:${hue}">${emoji} ${esc(materia)}</span>`;
};

const CSS = `
  :host { --cap-gap: 12px; --cap-radius: 10px; }
  ha-card { overflow: hidden; }
  .testa { display: flex; align-items: center; gap: 12px; padding: 16px 16px 4px; }
  .avatar { width: 40px; height: 40px; border-radius: 50%; flex: none; display: grid; place-items: center;
    font-weight: 700; color: #fff; background: hsl(var(--h) 55% 50%); }
  .testa .nome { font-size: 1.1rem; font-weight: 600; line-height: 1.2; }
  .testa .sotto { color: var(--secondary-text-color); font-size: .85rem; }
  .corpo { padding: 8px 16px 16px; }
  .vuoto { color: var(--secondary-text-color); padding: 16px 0; text-align: center; }
  .avviso { margin: 8px 16px 0; padding: 8px 12px; border-radius: var(--cap-radius);
    background: color-mix(in srgb, var(--warning-color, #f59e0b) 15%, transparent); font-size: .85rem; }
  .piede { color: var(--secondary-text-color); font-size: .75rem; padding: 0 16px 12px; text-align: right; }

  .chip { display: inline-flex; align-items: center; gap: 4px; padding: 2px 10px; border-radius: 999px;
    font-size: .78rem; font-weight: 600; white-space: nowrap; max-width: 100%; overflow: hidden; text-overflow: ellipsis;
    background: hsl(var(--h) 70% 50% / .16);
    color: color-mix(in srgb, hsl(var(--h) 70% 45%) 60%, var(--primary-text-color)); }

  .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 8px; margin-bottom: 12px; }
  .tile { background: var(--secondary-background-color); border-radius: var(--cap-radius); padding: 10px 12px; }
  .tile .val { font-size: 1.6rem; font-weight: 700; line-height: 1.1; }
  .tile .lab { color: var(--secondary-text-color); font-size: .78rem; margin-top: 2px; }
  .tile .mini { color: var(--secondary-text-color); font-size: .75rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

  .bene { color: var(--success-color, #16a34a); } .medio { color: var(--warning-color, #d97706); }
  .male { color: var(--error-color, #dc2626); } .neutro { color: var(--secondary-text-color); }

  .giorno { margin-top: 12px; }
  .giorno:first-child { margin-top: 0; }
  .giorno h4 { margin: 0 0 6px; font-size: .8rem; text-transform: uppercase; letter-spacing: .04em;
    color: var(--secondary-text-color); display: flex; justify-content: space-between; }
  .compito { display: flex; gap: 10px; padding: 8px 0; border-bottom: 1px solid var(--divider-color); }
  .compito:last-child { border-bottom: none; }
  .compito .contenuto { min-width: 0; flex: 1; }
  .compito .testo { margin-top: 4px; font-size: .9rem; line-height: 1.4; white-space: pre-line; cursor: pointer;
    display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
  .compito.aperto .testo { -webkit-line-clamp: unset; display: block; }
  .compito.fatto .testo, .compito.fatto .chip { opacity: .5; }
  .compito.fatto .testo { text-decoration: line-through; }
  .spunta { flex: none; width: 22px; height: 22px; margin-top: 1px; border-radius: 6px; cursor: pointer;
    border: 2px solid var(--secondary-text-color); background: none; display: grid; place-items: center; padding: 0;
    color: var(--text-primary-color, #fff); }
  .spunta.si { background: var(--primary-color); border-color: var(--primary-color); }
  .spunta svg { width: 14px; height: 14px; }

  .filtri { display: flex; gap: 6px; overflow-x: auto; padding-bottom: 8px; scrollbar-width: none; }
  .filtri button { border: 1px solid var(--divider-color); background: none; color: var(--primary-text-color);
    border-radius: 999px; padding: 4px 12px; font: inherit; font-size: .8rem; cursor: pointer; white-space: nowrap; }
  .filtri button.attivo { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }

  svg.grafico { width: 100%; height: auto; display: block; max-height: 260px; }
  svg.grafico .asse { stroke: var(--divider-color); stroke-width: 1; }
  svg.grafico .soglia { stroke: var(--error-color, #dc2626); stroke-dasharray: 4 4; stroke-width: 1; opacity: .6; }
  svg.grafico .media { fill: none; stroke: var(--primary-color); stroke-width: 2; }
  svg.grafico text { fill: var(--secondary-text-color); font-size: 10px; }
  svg.grafico circle { stroke: var(--card-background-color, #fff); stroke-width: 1; }
  .legenda { display: flex; gap: 14px; font-size: .75rem; color: var(--secondary-text-color); margin: 2px 0 10px; }
  .legenda i { display: inline-block; width: 14px; height: 3px; vertical-align: middle; margin-right: 4px; background: var(--primary-color); }

  .barre { display: grid; gap: 6px; margin-top: 4px; }
  .barra { display: grid; grid-template-columns: minmax(90px, 38%) 1fr 40px; align-items: center; gap: 8px; font-size: .85rem; cursor: pointer; }
  .barra .nome-m { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .barra .traccia { height: 8px; border-radius: 4px; background: var(--secondary-background-color); overflow: hidden; }
  .barra .riemp { height: 100%; border-radius: 4px; background: currentColor; }
  .barra .num { text-align: right; font-weight: 600; }

  .lista-voti { margin-top: 12px; }
  .riga { display: flex; align-items: center; gap: 10px; padding: 7px 0; border-bottom: 1px solid var(--divider-color); font-size: .9rem; }
  .riga:last-child { border-bottom: none; }
  .riga .data { color: var(--secondary-text-color); font-size: .78rem; width: 52px; flex: none; }
  .riga .principale { flex: 1; min-width: 0; }
  .riga .secondario { color: var(--secondary-text-color); font-size: .8rem; overflow: hidden; text-overflow: ellipsis; }
  .voto { flex: none; min-width: 38px; height: 38px; padding: 0 4px; border-radius: 50%; display: grid; place-items: center;
    font-weight: 700; background: color-mix(in srgb, currentColor 14%, transparent); }

  .tabs { display: flex; gap: 4px; margin-bottom: 10px; }
  .tabs button { flex: 1; border: none; border-radius: 8px; padding: 6px 0; font: inherit; font-size: .82rem; cursor: pointer;
    background: var(--secondary-background-color); color: var(--primary-text-color); }
  .tabs button.attivo { background: var(--primary-color); color: var(--text-primary-color, #fff); font-weight: 600; }
  .tabs button.oggi:not(.attivo) { outline: 2px solid var(--primary-color); outline-offset: -2px; }
  .slot { display: flex; align-items: center; gap: 10px; padding: 6px 0; }
  .slot .ora { width: 26px; height: 26px; flex: none; border-radius: 50%; display: grid; place-items: center; font-size: .8rem;
    font-weight: 700; color: #fff; background: hsl(var(--h) 60% 48%); }
  .slot .doc { color: var(--secondary-text-color); font-size: .78rem; }
  .nota-piccola { color: var(--secondary-text-color); font-size: .75rem; margin-top: 8px; }

  .comunicazione { padding: 9px 0; border-bottom: 1px solid var(--divider-color); }
  .comunicazione:last-child { border-bottom: none; }
  .comunicazione .titolo { font-weight: 600; font-size: .92rem; }
  .comunicazione .meta { color: var(--secondary-text-color); font-size: .76rem; margin-bottom: 2px; }
  .comunicazione .testo { font-size: .85rem; margin-top: 3px; color: var(--secondary-text-color);
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .punto { display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: var(--primary-color); margin-right: 6px; }

  .figlio { display: flex; gap: 12px; padding: 12px 0; border-bottom: 1px solid var(--divider-color); cursor: pointer; }
  .figlio:last-child { border-bottom: none; }
  .figlio .info { flex: 1; min-width: 0; }
  .figlio .riga-alta { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }
  .figlio .materie { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 6px; }
  .figlio .stat { color: var(--secondary-text-color); font-size: .82rem; }
`;

const SPUNTA_SVG = `<svg viewBox="0 0 24 24"><path fill="currentColor" d="M9 16.2 4.8 12l-1.4 1.4L9 19 21 7l-1.4-1.4z"/></svg>`;

class CompitappCard extends HTMLElement {
  constructor() {
    super();
    this._aperti = new Set();
    this._fattiLocali = new Map();
    this._filtroMateria = null;
    this._giornoOrario = null;
  }

  static getStubConfig(hass) {
    const entita = Object.keys(hass.states).find(
      (id) => id.startsWith("sensor.") && hass.states[id].attributes.compitapp_card
    );
    return { entity: entita || "", vista: "riepilogo" };
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "entity", selector: { entity: { filter: { integration: "compitapp", domain: "sensor", device_class: "timestamp" } } } },
        {
          name: "vista", required: true,
          selector: { select: { mode: "dropdown", options: Object.entries(VISTE).map(([value, label]) => ({ value, label })) } },
        },
        { name: "giorni", selector: { number: { min: 1, max: 30, mode: "box" } } },
        { name: "titolo", selector: { text: {} } },
      ],
      computeLabel: (s) =>
        ({ entity: "Figlio (sensore «Registro»)", vista: "Vista", giorni: "Giorni da mostrare (vista Compiti)", titolo: "Titolo" })[s.name],
      computeHelper: (s) =>
        s.name === "entity" ? "Non serve per la vista Famiglia, che mostra tutti i figli." : undefined,
    };
  }

  setConfig(config) {
    const vista = config.vista || "riepilogo";
    if (!VISTE[vista]) throw new Error(`Vista sconosciuta: ${vista}`);
    if (vista !== "famiglia" && !config.entity) throw new Error("Indica l'entità «Registro» del figlio (sensor.<nome>_registro)");
    this._config = { giorni: 7, ...config, vista };
    this._firma = null;
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    const firma = this._entita().map((id) => hass.states[id]?.last_updated ?? "-").join("|");
    if (firma === this._firma) return;
    this._firma = firma;
    this._fattiLocali.clear();
    this._render();
  }

  getCardSize() {
    return { riepilogo: 4, compiti: 5, voti: 7, orario: 6, famiglia: 4 }[this._config?.vista] ?? 4;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  _entita() {
    if (!this._config) return [];
    if (this._config.vista !== "famiglia") return [this._config.entity];
    if (Array.isArray(this._config.entities) && this._config.entities.length) return this._config.entities;
    if (!this._hass) return [];
    return Object.keys(this._hass.states)
      .filter((id) => id.startsWith("sensor.") && this._hass.states[id].attributes.compitapp_card)
      .sort();
  }

  _oggi() {
    const d = new Date();
    return new Date(d.getFullYear(), d.getMonth(), d.getDate());
  }

  _render() {
    if (!this._config || !this._hass) return;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (ev) => this._click(ev));
    }
    let html;
    if (this._config.vista === "famiglia") {
      html = this._vistaFamiglia();
    } else {
      const stato = this._hass.states[this._config.entity];
      if (!stato || !stato.attributes.compitapp_card) {
        html = `<ha-card><div class="avviso">Entità ${esc(this._config.entity)} non trovata o non è un sensore «Registro» di CompitAPP.</div><div class="corpo"></div></ha-card>`;
      } else {
        html = this._cardAlunno(stato);
      }
    }
    this.shadowRoot.innerHTML = `<style>${CSS}</style>${html}`;
  }

  _testa(a, titoloVista) {
    if (this._config.titolo === false) return "";
    const { hue } = infoMateria(a.alunno.nome + a.alunno.cognome);
    const iniziali = (a.alunno.nome[0] || "?") + (a.alunno.cognome[0] || "");
    const titolo = this._config.titolo || `${a.alunno.nome}`;
    const sotto = [titoloVista, a.alunno.classe].filter(Boolean).join(" · ");
    return `<div class="testa"><div class="avatar" style="--h:${hue}">${esc(iniziali.toUpperCase())}</div>
      <div><div class="nome">${esc(titolo)}</div><div class="sotto">${esc(sotto)}</div></div></div>`;
  }

  _cardAlunno(stato) {
    const a = stato.attributes;
    const vista = this._config.vista;
    const corpo = this[`_vista_${vista}`](a);
    const errore = a.errore ? `<div class="avviso">⚠️ Ultimo aggiornamento non riuscito: ${esc(a.errore)}</div>` : "";
    let piede = "";
    if (stato.state && stato.state !== "unknown" && stato.state !== "unavailable") {
      const d = new Date(stato.state);
      const oggi = isoLocale(d) === isoLocale(new Date());
      const ora = d.toLocaleTimeString("it-IT", { hour: "2-digit", minute: "2-digit" });
      piede = `<div class="piede">Aggiornato ${oggi ? "alle " + ora : "il " + dataBreve(isoLocale(d)) + " alle " + ora}</div>`;
    }
    return `<ha-card>${this._testa(a, VISTE[vista])}${errore}<div class="corpo">${corpo}</div>${piede}</ha-card>`;
  }

  // ── viste ────────────────────────────────────────────────────────────────
  _fatto(c) {
    return this._fattiLocali.has(c.id) ? this._fattiLocali.get(c.id) : c.fatto;
  }

  _compito(c, a, compatto = false) {
    const fatto = this._fatto(c);
    const spunta = a.todo_entity
      ? `<button class="spunta ${fatto ? "si" : ""}" data-azione="fatto" data-id="${esc(c.id)}" data-todo="${esc(a.todo_entity)}"
           title="${fatto ? "Segna da fare" : "Segna come fatto"}">${fatto ? SPUNTA_SVG : ""}</button>`
      : "";
    const aperto = this._aperti.has(c.id) ? "aperto" : "";
    return `<div class="compito ${fatto ? "fatto" : ""} ${aperto}">${spunta}
      <div class="contenuto">${chip(c.materia)}
      <div class="testo" data-azione="apri" data-id="${esc(c.id)}" ${compatto ? 'style="-webkit-line-clamp:2"' : ""}>${esc(c.testo)}</div></div></div>`;
  }

  _vista_compiti(a) {
    const oggi = this._oggi();
    const dal = isoLocale(oggi);
    const al = isoLocale(piuGiorni(oggi, Number(this._config.giorni) - 1));
    const compiti = (a.compiti || []).filter((c) => c.data >= dal && c.data <= al);
    if (!compiti.length) return `<div class="vuoto">Nessun compito nei prossimi ${this._config.giorni} giorni 🎉</div>`;
    const perGiorno = new Map();
    compiti.forEach((c) => perGiorno.set(c.data, [...(perGiorno.get(c.data) || []), c]));
    return [...perGiorno.entries()]
      .map(([giorno, lista]) => {
        const fatti = lista.filter((c) => this._fatto(c)).length;
        return `<div class="giorno"><h4><span>${esc(etichettaGiorno(giorno, oggi))}</span>
          <span>${fatti ? `${fatti}/${lista.length} fatti` : lista.length}</span></h4>
          ${lista.map((c) => this._compito(c, a)).join("")}</div>`;
      })
      .join("");
  }

  _vista_riepilogo(a) {
    const oggi = this._oggi();
    const domani = isoLocale(piuGiorni(oggi, 1));
    const compitiDomani = (a.compiti || []).filter((c) => c.data === domani);
    const fattiDomani = compitiDomani.filter((c) => this._fatto(c)).length;
    const ultimo = (a.voti || [])[0];
    const comunicazioni = a.comunicazioni || [];
    const conLettura = comunicazioni.some((c) => c.letta !== null && c.letta !== undefined);
    const nuove = conLettura
      ? comunicazioni.filter((c) => c.letta === false).length
      : comunicazioni.filter((c) => c.data >= isoLocale(piuGiorni(oggi, -7))).length;

    const tiles = `<div class="tiles">
      <div class="tile"><div class="val">${compitiDomani.length}</div><div class="lab">Compiti per domani</div>
        <div class="mini">${compitiDomani.length ? `${fattiDomani} fatti` : "nessuno 🎉"}</div></div>
      <div class="tile"><div class="val ${classeVoto(a.media, a.soglia)}">${fmtNum(a.media)}</div><div class="lab">Media generale</div>
        <div class="mini">${(a.voti || []).length} voti</div></div>
      <div class="tile"><div class="val ${classeVoto(ultimo?.numero, a.soglia)}">${esc(ultimo?.valore ?? "—")}</div>
        <div class="lab">Ultimo voto</div><div class="mini">${esc(ultimo ? `${ultimo.materia} · ${dataBreve(ultimo.data)}` : "")}</div></div>
      <div class="tile"><div class="val">${nuove}</div><div class="lab">${conLettura ? "Comunicazioni da leggere" : "Comunicazioni (7 gg)"}</div>
        <div class="mini">${esc(comunicazioni[0]?.titolo ?? "")}</div></div>
    </div>`;

    const promemoria = (a.promemoria || []).filter((p) => p.data <= isoLocale(piuGiorni(oggi, 3)));
    const listaDomani = compitiDomani.length
      ? `<div class="giorno"><h4><span>Compiti per domani</span></h4>${compitiDomani.map((c) => this._compito(c, a, true)).join("")}</div>`
      : "";
    const listaPromemoria = promemoria.length
      ? `<div class="giorno"><h4><span>Promemoria</span></h4>${promemoria
          .map((p) => `<div class="riga"><span class="data">${esc(dataBreve(p.data))}</span><span class="principale">📌 ${esc(p.testo)}</span></div>`)
          .join("")}</div>`
      : "";
    return tiles + listaDomani + listaPromemoria;
  }

  _vista_voti(a) {
    const voti = a.voti || [];
    if (!voti.length) return `<div class="vuoto">Ancora nessun voto quest'anno</div>`;
    const soglia = a.soglia ?? 6;
    const materie = Object.keys(a.medie || {});
    const filtro = this._filtroMateria && materie.includes(this._filtroMateria) ? this._filtroMateria : null;
    const scelti = voti.filter((v) => !filtro || v.materia === filtro);

    const filtri = `<div class="filtri"><button data-azione="materia" data-materia="" class="${filtro ? "" : "attivo"}">Tutte</button>${materie
      .map((m) => `<button data-azione="materia" data-materia="${esc(m)}" class="${filtro === m ? "attivo" : ""}">${infoMateria(m).emoji} ${esc(m)}</button>`)
      .join("")}</div>`;

    const barre = filtro
      ? ""
      : `<div class="giorno"><h4><span>Media per materia</span></h4><div class="barre">${Object.entries(a.medie || {})
          .sort((x, y) => x[1] - y[1])
          .map(([m, media]) => `<div class="barra ${classeVoto(media, soglia)}" data-azione="materia" data-materia="${esc(m)}">
              <span class="nome-m" style="color:var(--primary-text-color)">${infoMateria(m).emoji} ${esc(m)}</span>
              <span class="traccia"><span class="riemp" style="display:block;width:${Math.max(4, media * 10)}%"></span></span>
              <span class="num">${fmtNum(media)}</span></div>`)
          .join("")}</div></div>`;

    const elenco = `<div class="lista-voti giorno"><h4><span>${filtro ? esc(filtro) : "Ultimi voti"}</span></h4>${scelti
      .slice(0, filtro ? 30 : 8)
      .map((v) => `<div class="riga"><span class="data">${esc(dataBreve(v.data))}</span>
          <span class="principale">${filtro ? esc(v.tipo || "voto") : chip(v.materia)}
          ${v.descrizione ? `<div class="secondario">${esc(v.descrizione)}</div>` : ""}</span>
          <span class="voto ${classeVoto(v.fa_media === false ? null : v.numero, soglia)}">${esc(v.valore)}</span></div>`)
      .join("")}</div>`;

    return filtri + this._grafico(scelti, soglia) + barre + elenco;
  }

  _grafico(voti, soglia) {
    const punti = voti.filter((v) => typeof v.numero === "number" && v.fa_media !== false).slice().reverse();
    if (punti.length < 2) return "";
    const W = 380, H = 170, sx = 24, dx = 8, su = 8, giu = 20;
    const t = punti.map((v) => daIso(v.data).getTime());
    const t0 = Math.min(...t), t1 = Math.max(...t);
    const yMin = Math.max(0, Math.floor(Math.min(soglia - 1, ...punti.map((v) => v.numero)))), yMax = 10;
    const X = (tt) => sx + (t1 === t0 ? (W - sx - dx) / 2 : ((tt - t0) / (t1 - t0)) * (W - sx - dx));
    const Y = (n) => su + (1 - (n - yMin) / (yMax - yMin)) * (H - su - giu);

    let somma = 0;
    const media = punti.map((v, i) => ((somma += v.numero), [X(t[i]), Y(somma / (i + 1))]));
    const linee = [];
    for (let n = yMin; n <= yMax; n += 1) {
      if ((yMax - yMin) > 6 && n % 2) continue;
      linee.push(`<line class="asse" x1="${sx}" x2="${W - dx}" y1="${Y(n)}" y2="${Y(n)}"/><text x="${sx - 6}" y="${Y(n) + 4}" text-anchor="end">${n}</text>`);
    }
    const colore = { bene: "var(--success-color, #16a34a)", medio: "var(--warning-color, #d97706)", male: "var(--error-color, #dc2626)" };
    const cerchi = punti
      .map((v, i) => `<circle cx="${X(t[i]).toFixed(1)}" cy="${Y(v.numero).toFixed(1)}" r="4" fill="${colore[classeVoto(v.numero, soglia)]}"><title>${esc(`${dataBreve(v.data)} · ${v.materia}: ${v.valore}`)}</title></circle>`)
      .join("");
    const mesi = [];
    const inizio = new Date(t0);
    for (let d = new Date(inizio.getFullYear(), inizio.getMonth() + (inizio.getDate() > 1 ? 1 : 0), 1); d.getTime() <= t1; d = new Date(d.getFullYear(), d.getMonth() + 1, 1)) {
      mesi.push(`<text x="${X(d.getTime())}" y="${H - 6}" text-anchor="middle">${MESI[d.getMonth()]}</text>`);
    }
    return `<svg class="grafico" viewBox="0 0 ${W} ${H}" role="img" aria-label="Andamento dei voti">
      ${linee.join("")}
      <line class="soglia" x1="${sx}" x2="${W - dx}" y1="${Y(soglia)}" y2="${Y(soglia)}"/>
      <polyline class="media" points="${media.map((p) => p.map((n) => n.toFixed(1)).join(",")).join(" ")}"/>
      ${cerchi}${mesi.join("")}</svg>
      <div class="legenda"><span><i></i>media progressiva</span><span><i style="background:var(--error-color,#dc2626);opacity:.6"></i>sufficienza (${fmtNum(soglia)})</span></div>`;
  }

  _vista_orario(a) {
    const orario = a.orario || [];
    if (!orario.length) {
      return `<div class="vuoto">L'orario si ricostruisce dalle lezioni registrate: si completa durante la prima settimana di scuola.</div>`;
    }
    const giorni = [...new Set(orario.map((s) => s.giorno))].sort();
    const visibili = [0, 1, 2, 3, 4, ...(giorni.includes(5) ? [5] : [])];
    const oggiIdx = (new Date().getDay() + 6) % 7; // 0 = lunedì
    let scelto = this._giornoOrario;
    if (scelto === null || !visibili.includes(scelto)) scelto = visibili.includes(oggiIdx) ? oggiIdx : visibili[0];
    const tabs = `<div class="tabs">${visibili
      .map((g) => `<button data-azione="giorno" data-giorno="${g}" class="${g === scelto ? "attivo" : ""} ${g === oggiIdx ? "oggi" : ""}">${GIORNI_BREVI[g]}</button>`)
      .join("")}</div>`;
    const slot = orario.filter((s) => s.giorno === scelto);
    const righe = slot.length
      ? slot
          .map((s) => {
            const { hue } = infoMateria(s.materia);
            return `<div class="slot"><span class="ora" style="--h:${hue}">${s.ora}</span>
              <div>${chip(s.materia)}${s.docente ? `<div class="doc">${esc(s.docente)}</div>` : ""}</div></div>`;
          })
          .join("")
      : `<div class="vuoto">Nessuna lezione</div>`;
    return tabs + righe + `<div class="nota-piccola">Ricostruito dalle lezioni del registro</div>`;
  }

  _vista_comunicazioni(a) {
    const lista = a.comunicazioni || [];
    if (!lista.length) return `<div class="vuoto">Nessuna comunicazione</div>`;
    return lista
      .slice(0, 15)
      .map((c) => {
        const meta = [dataBreve(c.data), c.categoria, c.mittente].filter(Boolean).join(" · ");
        const allegati = (c.allegati || []).length ? ` · 📎 ${c.allegati.length}` : "";
        const titolo = c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.titolo)}</a>` : esc(c.titolo);
        return `<div class="comunicazione"><div class="meta">${c.letta === false ? '<span class="punto"></span>' : ""}${esc(meta)}${allegati}</div>
          <div class="titolo">${titolo}</div>${c.testo ? `<div class="testo">${esc(c.testo)}</div>` : ""}</div>`;
      })
      .join("");
  }

  _vista_assenze(a) {
    const lista = a.assenze || [];
    const conta = (t) => lista.filter((x) => x.tipo === t).length;
    const daGiust = lista.filter((x) => !x.giustificata).length;
    const tiles = `<div class="tiles">
      <div class="tile"><div class="val">${conta("assenza")}</div><div class="lab">Assenze</div></div>
      <div class="tile"><div class="val">${conta("ritardo")}</div><div class="lab">Ritardi</div></div>
      <div class="tile"><div class="val">${conta("uscita")}</div><div class="lab">Uscite anticipate</div></div>
      <div class="tile"><div class="val ${daGiust ? "male" : ""}">${daGiust}</div><div class="lab">Da giustificare</div></div></div>`;
    const righe = lista
      .slice(0, 15)
      .map((x) => `<div class="riga"><span class="data">${esc(dataBreve(x.data))}</span>
          <span class="principale">${esc(TIPI_ASSENZA[x.tipo] || x.tipo)}${x.descrizione ? `<div class="secondario">${esc(x.descrizione)}</div>` : ""}</span>
          <span class="${x.giustificata ? "bene" : "male"}" style="font-size:.78rem">${x.giustificata ? "giustificata" : "da giustificare"}</span></div>`)
      .join("");
    return tiles + (righe || `<div class="vuoto">Nessuna assenza 🎉</div>`);
  }

  _vista_lezioni(a) {
    const lista = a.lezioni || [];
    if (!lista.length) return `<div class="vuoto">Nessun argomento registrato di recente</div>`;
    const oggi = this._oggi();
    const perGiorno = new Map();
    lista.forEach((l) => perGiorno.set(l.data, [...(perGiorno.get(l.data) || []), l]));
    return [...perGiorno.entries()]
      .slice(0, 7)
      .map(([g, ls]) => `<div class="giorno"><h4><span>${esc(etichettaGiorno(g, oggi))}</span></h4>${ls
        .sort((x, y) => x.ora - y.ora)
        .map((l) => `<div class="compito"><div class="contenuto">${chip(l.materia)}<div class="testo">${esc(l.argomento)}</div></div></div>`)
        .join("")}</div>`)
      .join("");
  }

  _vistaFamiglia() {
    const ids = this._entita();
    const oggi = this._oggi();
    const domani = isoLocale(piuGiorni(oggi, 1));
    const titolo = this._config.titolo === false ? "" : `<div class="testa"><div><div class="nome">${esc(this._config.titolo || "Famiglia")}</div>
      <div class="sotto">Compiti di domani e andamento</div></div></div>`;
    if (!ids.length) {
      return `<ha-card>${titolo}<div class="corpo"><div class="vuoto">Nessun figlio configurato in CompitAPP</div></div></ha-card>`;
    }
    const righe = ids
      .map((id) => {
        const st = this._hass.states[id];
        if (!st || !st.attributes.compitapp_card) return "";
        const a = st.attributes;
        const comp = (a.compiti || []).filter((c) => c.data === domani);
        const fatti = comp.filter((c) => this._fatto(c)).length;
        const ultimo = (a.voti || [])[0];
        const { hue } = infoMateria(a.alunno.nome + a.alunno.cognome);
        const iniziali = (a.alunno.nome[0] || "?") + (a.alunno.cognome[0] || "");
        return `<div class="figlio" data-azione="info" data-entita="${esc(id)}">
          <div class="avatar" style="--h:${hue}">${esc(iniziali.toUpperCase())}</div>
          <div class="info"><div class="riga-alta"><strong>${esc(a.alunno.nome)}</strong>
            <span class="stat">media <b class="${classeVoto(a.media, a.soglia)}">${fmtNum(a.media)}</b>${ultimo ? ` · ultimo <b class="${classeVoto(ultimo.numero, a.soglia)}">${esc(ultimo.valore)}</b>` : ""}</span></div>
            <div class="stat">${comp.length ? `${comp.length} compiti per domani${fatti ? ` (${fatti} fatti)` : ""}` : "Nessun compito per domani 🎉"}</div>
            ${comp.length ? `<div class="materie">${comp.map((c) => chip(c.materia)).join("")}</div>` : ""}
            ${a.errore ? `<div class="stat male">⚠️ ${esc(a.errore)}</div>` : ""}</div></div>`;
      })
      .join("");
    return `<ha-card>${titolo}<div class="corpo">${righe}</div></ha-card>`;
  }

  // ── interazioni ──────────────────────────────────────────────────────────
  _click(ev) {
    const el = ev.target.closest("[data-azione]");
    if (!el) return;
    const azione = el.dataset.azione;
    if (azione === "fatto") {
      ev.stopPropagation();
      const stato = this._hass.states[this._config.entity];
      const compito = (stato?.attributes.compiti || []).find((c) => c.id === el.dataset.id);
      if (!compito) return;
      const nuovo = !this._fatto(compito);
      this._fattiLocali.set(compito.id, nuovo);
      this._render();
      this._hass
        .callService("todo", "update_item", { item: compito.id, status: nuovo ? "completed" : "needs_action" }, { entity_id: el.dataset.todo })
        .catch((err) => {
          this._fattiLocali.delete(compito.id);
          this._render();
          console.error("CompitAPP: aggiornamento compito non riuscito", err);
        });
    } else if (azione === "apri") {
      const id = el.dataset.id;
      this._aperti.has(id) ? this._aperti.delete(id) : this._aperti.add(id);
      this._render();
    } else if (azione === "materia") {
      this._filtroMateria = el.dataset.materia || null;
      this._render();
    } else if (azione === "giorno") {
      this._giornoOrario = Number(el.dataset.giorno);
      this._render();
    } else if (azione === "info") {
      const evento = new Event("hass-more-info", { bubbles: true, composed: true });
      evento.detail = { entityId: el.dataset.entita };
      this.dispatchEvent(evento);
    }
  }
}

if (!customElements.get("compitapp-card")) {
  customElements.define("compitapp-card", CompitappCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "compitapp-card",
    name: "CompitAPP",
    description: "Compiti, voti, orario e comunicazioni dal registro elettronico.",
    preview: true,
    documentationURL: "https://github.com/bsod79/CompitAPP",
  });
  console.info(`%c CompitAPP card %c ${VERSIONE} `, "background:#4f46e5;color:#fff;border-radius:3px 0 0 3px", "background:#e2e8f0;color:#111;border-radius:0 3px 3px 0");
}
