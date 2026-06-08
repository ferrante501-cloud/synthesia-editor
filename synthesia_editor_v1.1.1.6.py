"""
Synthesia Script Editor — assistente alla scrittura per instructional designer
================================================================================
Tutto il testo scritto e' SPEECH (parlato). I delimitatori sono TAG che indicano
il tipo di scena; il testo a video (overlay) si marca con apici singoli '...'.

SINTASSI
  ogni a capo            -> una slide
  "virgolette doppie"    -> Citazione / Domanda retorica  (se finisce con ?)
  **doppio asterisco**   -> Dato numerico / Statistica
  <parentesi angolari>   -> Metafora / Analogia / evocativo (output con media)
  - riga (oppure * o •)  -> Elenco (un bullet per riga)
  testo A | testo B      -> Confronto
  'apici singoli'        -> TESTO A VIDEO (overlay). Lascia uno spazio prima dell'apice.

Logica DETERMINISTICA, locale. Avvio:
    pip install streamlit pandas
    streamlit run synthesia_editor.py
"""

import re
import json
import pandas as pd
import streamlit as st

# ============================================================================
# PARAMETRI / REGOLE (dalla guida)
# ============================================================================

CPS_DEFAULT = 12.0
ELENCO_MAX_BULLETS = 5
ELENCO_MAX_BULLET_CHARS = 40

TEMPLATES_ALL = [
    "SOLO TITOLO", "CITAZIONE", "DEFINIZIONE", "AVATAR + CITAZIONE", "SOLO AVATAR",
    "ELENCO CON IMMAGINE", "ELENCO CON VIDEO", "ELENCO CON AVATAR",
    "AVATAR CON IMMAGINE", "AVATAR CON VIDEO", "VIDEO SCHERMO INTERO",
    "TABELLA", "GRAFICO", "CONFRONTO",
]
ELENCO_TEMPLATES = {"ELENCO CON IMMAGINE", "ELENCO CON VIDEO", "ELENCO CON AVATAR"}

# Limite del testo a video per template (ELENCO gestito a parte).
# CITAZIONE: testo grande, max ~3 righe (≈150 caratteri), centrale o a sinistra con avatar.
OVERLAY_LIMITS = {
    "SOLO TITOLO": 60, "CITAZIONE": 150, "AVATAR + CITAZIONE": 150, "DEFINIZIONE": 200,
    "AVATAR CON IMMAGINE": 90, "AVATAR CON VIDEO": 90, "SOLO AVATAR": 0,
    "VIDEO SCHERMO INTERO": 40, "TABELLA": 200, "GRAFICO": 80, "CONFRONTO": 120,
}

SCENES = {
    "Hook":                      {"dur": (10, 15), "templates": ["AVATAR CON IMMAGINE", "AVATAR CON VIDEO", "CITAZIONE", "SOLO TITOLO"], "analitica": False},
    "Domanda retorica":          {"dur": (5, 20),  "templates": ["SOLO TITOLO", "SOLO AVATAR", "AVATAR CON IMMAGINE"], "analitica": False},
    "Intermezzo / Collegamento": {"dur": (5, 15),  "templates": ["SOLO AVATAR"], "analitica": False},
    "Citazione":                 {"dur": (15, 25), "templates": ["CITAZIONE", "SOLO TITOLO", "AVATAR + CITAZIONE"], "analitica": True},
    "Definizione":               {"dur": (15, 25), "templates": ["DEFINIZIONE", "CITAZIONE", "SOLO TITOLO"], "analitica": True},
    "Definizione scientifica":   {"dur": (10, 40), "templates": ["DEFINIZIONE", "CITAZIONE"], "analitica": True},
    "Principio o regola":        {"dur": (20, 45), "templates": ["DEFINIZIONE", "CITAZIONE", "SOLO TITOLO"], "analitica": True},
    "Etimologia":                {"dur": (15, 30), "templates": ["DEFINIZIONE", "CITAZIONE"], "analitica": True},
    "Concetto semplice":         {"dur": (10, 60), "templates": ["AVATAR CON IMMAGINE", "AVATAR CON VIDEO", "SOLO AVATAR"], "analitica": True},
    "Avatar da solo":            {"dur": (10, 60), "templates": ["SOLO AVATAR"], "analitica": True},
    "Elenco":                    {"dur": (20, 40), "templates": ["ELENCO CON IMMAGINE", "ELENCO CON VIDEO", "ELENCO CON AVATAR"], "analitica": True},
    "Processo":                  {"dur": (30, 60), "templates": ["ELENCO CON IMMAGINE", "TABELLA"], "analitica": True},
    "Classificazione":           {"dur": (20, 40), "templates": ["TABELLA", "ELENCO CON IMMAGINE"], "analitica": True},
    "Confronto":                 {"dur": (20, 40), "templates": ["CONFRONTO", "TABELLA"], "analitica": True},
    "Prima / Dopo":              {"dur": (30, 50), "templates": ["CONFRONTO"], "analitica": True},
    "Errore comune":             {"dur": (15, 30), "templates": ["CONFRONTO"], "analitica": True},
    "Dato numerico / Statistica":{"dur": (15, 50), "templates": ["GRAFICO"], "analitica": True},
    "Metafora / Analogia":       {"dur": (15, 50), "templates": ["VIDEO SCHERMO INTERO", "AVATAR CON VIDEO", "AVATAR CON IMMAGINE", "SOLO AVATAR"], "analitica": False},
    "Scenario":                  {"dur": (30, 60), "templates": ["AVATAR CON VIDEO", "AVATAR CON IMMAGINE"], "analitica": False},
    "Caso studio":               {"dur": (45, 90), "templates": ["AVATAR CON VIDEO"], "analitica": False},
    "Sintesi / Recap":           {"dur": (10, 20), "templates": ["ELENCO CON IMMAGINE", "AVATAR + CITAZIONE", "SOLO TITOLO"], "analitica": True},
}

FILLER = ["oggi parleremo", "in questa lezione", "in questo video", "oggi vediamo",
          "oggi parliamo", "benvenuti", "iniziamo dicendo", "prima di tutto",
          "cominciamo", "in questo modulo", "in questo corso"]

ESEMPIO = (
    '"I dati particolari sono la categoria più sensibile dei dati personali."\n'
    "Parliamo dei 'dati particolari', cioè le informazioni più intime che ci riguardano.\n"
    "- Dati sanitari\n"
    "- Dati biometrici\n"
    "- Convinzioni religiose\n"
    "<Immagina i tuoi dati come un diario aperto che chiunque può sfogliare>\n"
    "**Il 73% delle persone non legge mai la privacy policy prima di accettare**\n"
    "Prima del GDPR i dati giravano liberi | Dopo, servono regole precise e consenso.\n"
    "In sintesi, le regole esistono per 'proteggerti'."
)

BULLET_RE = re.compile(r"^\s*[-*•]\s+(.+)$")
ANGLE_RE = re.compile(r"<(.+?)>")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
DQUOTE_RE = re.compile(r'"(.+?)"')
# overlay: apice singolo preceduto da spazio/inizio e chiuso prima di spazio/punteggiatura
# (cosi' gli apostrofi italiani l' po' c'e' non vengono scambiati per overlay)
OVERLAY_RE = re.compile(r"(?:(?<=\s)|^)'([^']+?)'(?=[\s.,;:!?)\]]|$)")


# ============================================================================
# MOTORE
# ============================================================================

def parse_slides(raw: str):
    """Ogni a capo = una slide. Righe-bullet consecutive = una sola slide ELENCO."""
    lines = raw.split("\n")
    slides, i = [], 0
    while i < len(lines):
        if not lines[i].strip():
            i += 1
            continue
        if BULLET_RE.match(lines[i]):
            items = []
            while i < len(lines) and BULLET_RE.match(lines[i]):
                items.append(BULLET_RE.match(lines[i]).group(1).strip())
                i += 1
            slides.append({"kind": "elenco", "items": items})
        else:
            slides.append({"kind": "line", "text": lines[i].strip()})
            i += 1
    return slides


def clean_speech(text: str) -> str:
    """Tutto e' parlato: togli i marcatori, tieni le parole."""
    s = ANGLE_RE.sub(r"\1", text)        # <x> -> x
    s = BOLD_RE.sub(r"\1", s)            # **x** -> x
    s = OVERLAY_RE.sub(r"\1", s)        # 'x' -> x
    s = s.replace('"', "")               # togli virgolette doppie
    s = s.replace("|", " / ")            # confronto: A | B -> A / B
    s = re.sub(r"\s+", " ", s).strip()
    return s


def score_scenes(text: str, is_first: bool):
    t = text.lower()
    sc = {k: 0.0 for k in SCENES}
    why = {k: "" for k in SCENES}

    def add(k, v, reason):
        sc[k] += v
        if reason and not why[k]:
            why[k] = reason

    add("Concetto semplice", 0.5, "spiegazione discorsiva")
    if is_first:
        add("Hook", 0.9, "prima scena")
    if re.search(r"(deriva dal|dal latino|dal greco|etimolog|origine della parola)", t):
        add("Etimologia", 1.7, "origine del termine")
    if re.search(r"(scientificamente|in biologia|in fisica|in chimica|in medicina|definizione scientifica)", t):
        add("Definizione scientifica", 1.5, "chiave scientifica")
    if re.search(r"\b(è|e'|sono|si definisce|si intende|significa|consiste|rappresenta)\b", t):
        add("Definizione", 1.3, "struttura «X è/sono...»")
    if re.search(r"(bisogna|occorre|si deve|non si deve|obbligatori|vietato|la regola|il principio|per legge|non si \w+ mai|mai senza|deve essere|base giuridica)", t):
        add("Principio o regola", 1.4, "enuncia una regola")
    if re.search(r"(prima e dopo|prima/dopo|trasformazione|si trasforma|prima era|adesso invece|ora invece)", t):
        add("Prima / Dopo", 1.5, "trasformazione")
    if re.search(r"\b(prima|poi|successivamente|infine|step|fase|passo|passaggi|sequenza)\b", t):
        add("Processo", 1.1, "sequenza")
    if re.search(r"(è come se|come se|immagina che|è come|sono come|un po' come)", t):
        add("Metafora / Analogia", 1.4, "linguaggio figurato")
    if re.search(r"(immagina che|supponi|poniamo|un dipendente|situazione in cui)", t):
        add("Scenario", 1.1, "scenario")
    if re.search(r"\b(errore|sbagliato|non fare|evita)\b", t):
        add("Errore comune", 0.8, "mette in guardia")
    if re.search(r"(in sintesi|in conclusione|ricapitolando|riassumendo|ricorda che|per riassumere)", t):
        add("Sintesi / Recap", 1.5, "chiusura")
    best = max(sc, key=lambda k: sc[k])
    return best, why[best] or "spiegazione"


def detect_scene(text: str, is_first: bool):
    """Tipo di scena dal TAG (prioritario) o, in mancanza, da parole-chiave."""
    if ANGLE_RE.search(text):
        return "Metafora / Analogia", "media fra <>"
    if BOLD_RE.search(text):
        return "Dato numerico / Statistica", "grassetto **…** (dato)"
    dq = DQUOTE_RE.search(text)
    if dq:
        if dq.group(1).strip().endswith("?"):
            return "Domanda retorica", "virgolette con ?"
        return "Citazione", "testo fra virgolette doppie"
    if "|" in text:
        return "Confronto", "due lati separati da |"
    return score_scenes(text, is_first)


def analyze(slide: dict, is_first: bool):
    if slide["kind"] == "elenco":
        items = slide["items"]
        return {"scene": "Elenco", "why": "elenco puntato", "speech": "; ".join(items),
                "overlay": "", "bullets": items, "visual": "",
                "suggested": SCENES["Elenco"]["templates"], "dur": SCENES["Elenco"]["dur"]}
    text = slide["text"]
    scene, why = detect_scene(text, is_first)
    speech = clean_speech(text)
    overlays = [o.strip() for o in OVERLAY_RE.findall(text)]
    overlay = " · ".join(overlays)
    # se e' una citazione/domanda senza overlay esplicito, il virgolettato va a video
    if not overlay and scene in ("Citazione", "Domanda retorica"):
        dq = DQUOTE_RE.search(text)
        if dq:
            overlay = dq.group(1).strip()
    visual = ""
    am = ANGLE_RE.search(text)
    if am:
        visual = am.group(1).strip()
    return {"scene": scene, "why": why, "speech": speech, "overlay": overlay,
            "bullets": [], "visual": visual,
            "suggested": SCENES.get(scene, {}).get("templates", ["AVATAR CON IMMAGINE"]),
            "dur": SCENES.get(scene, {}).get("dur", (15, 30))}


def check_overlay(template: str, overlay: str, bullets):
    msgs = []
    if template in ELENCO_TEMPLATES:
        if len(bullets) > ELENCO_MAX_BULLETS:
            msgs.append(f"🔴 {len(bullets)} bullet: il massimo è {ELENCO_MAX_BULLETS}.")
        lunghi = [b for b in bullets if len(b) > ELENCO_MAX_BULLET_CHARS]
        if lunghi:
            msgs.append(f"⚠️ {len(lunghi)} bullet oltre {ELENCO_MAX_BULLET_CHARS} caratteri.")
        return msgs
    lim = OVERLAY_LIMITS.get(template)
    if lim is None:
        return msgs
    if lim == 0:
        if overlay.strip():
            msgs.append(f"⚠️ {template} non prevede testo a video, ma ne hai indicato.")
        return msgs
    if len(overlay) > lim:
        msgs.append(f"🔴 Testo a video {len(overlay)} car.: supera il limite di {lim} per {template}.")
    return msgs


def diagnose(speech: str, cps: float, dur_band, analitica: bool):
    chars = len(speech)
    sec = round(chars / cps, 1)
    warns = []
    low = speech.strip().lower()
    if any(low.startswith(f) for f in FILLER):
        if analitica:
            warns.append("⚠️ Scena analitica: il concetto arriva tardi. Anticipalo nei primi 3 secondi.")
        else:
            warns.append("ℹ️ Scena creativa: il ritardo del concetto può essere una scelta retorica voluta.")
    lo, hi = dur_band
    if sec < lo:
        warns.append(f"ℹ️ ~{sec}s: più corta della finestra consigliata ({lo}-{hi}s).")
    elif sec > hi:
        warns.append(f"⚠️ ~{sec}s: più lunga della finestra consigliata ({lo}-{hi}s). Valuta di dividerla.")
    return chars, sec, warns


# ============================================================================
# INTERFACCIA
# ============================================================================

st.set_page_config(page_title="Synthesia Script Editor", layout="wide")
st.title("🎬 Synthesia Script Editor")
st.caption("Scrivi il testo: lo strumento riconosce il tipo di scena dai tag e propone i template.")

with st.sidebar:
    st.subheader("✍️ Come si scrive")
    st.markdown(
        "- **a capo** → una slide\n"
        "- **\"virgolette\"** → citazione / domanda\n"
        "- **\\*\\*grassetto\\*\\*** → dato / statistica\n"
        "- **<…>** → metafora / analogia / media\n"
        "- **- riga** → elenco\n"
        "- **A | B** → confronto\n"
        "- **'apici'** → testo a video (con spazio prima)"
    )
    st.divider()
    st.subheader("📐 Limiti testo a video")
    st.markdown(
        f"- Elenco: max {ELENCO_MAX_BULLETS} bullet × {ELENCO_MAX_BULLET_CHARS} car.\n"
        "- Citazione: ~3 righe (150 car.)\n- Definizione: 200 car.\n- Solo titolo: 60 car."
    )
    st.divider()
    st.subheader("🗺️ Concetto → template")
    for nome, info in SCENES.items():
        lo, hi = info["dur"]
        st.markdown(f"**{nome}** ({lo}-{hi}s) → {', '.join(info['templates'])}")
    with st.expander("Impostazioni avanzate"):
        cps = st.slider("Caratteri al secondo (ritmo avatar)", 9.0, 16.0, CPS_DEFAULT, 0.5,
                        help="Da tarare una volta sul ritmo reale del vostro avatar.")

if "cps" not in dir():
    cps = CPS_DEFAULT

st.subheader("✍️ Testo dell'autore")
if "raw" not in st.session_state:
    st.session_state["raw"] = ESEMPIO
testo = st.text_area("Scrivi qui (vedi la legenda nella barra laterale):",
                     value=st.session_state["raw"], height=280)

slides = parse_slides(testo)
records = [analyze(s, is_first=(i == 0)) for i, s in enumerate(slides)]

tot_chars = sum(len(r["speech"]) for r in records)
tot_sec = round(tot_chars / cps, 1)
c1, c2, c3 = st.columns(3)
c1.metric("Slide", len(records))
c2.metric("Caratteri speech", tot_chars)
c3.metric("Durata stimata", f"{tot_sec:.0f}s (~{tot_sec/60:.1f} min)")

st.divider()
st.subheader("🧩 Anteprima: slide, template e avvisi")

storyboard = []
for i, r in enumerate(records, start=1):
    with st.container(border=True):
        st.markdown(f"#### Slide {i} — *{r['scene']}*  ·  ({r['why']})")

        st.markdown("**Speech (parlato):**")
        st.write(r["speech"] if r["speech"] else "_(nessun parlato)_")
        ov_show = "  |  ".join(r["bullets"]) if r["bullets"] else r["overlay"]
        if ov_show:
            st.markdown(f"**Testo a video:** {ov_show}")
        if r["visual"]:
            st.caption(f"🎞️ Media (da <>): {r['visual']}")

        sugg = r["suggested"]
        st.info("💡 **Suggeriti per questa formattazione:** " + " · ".join(sugg))

        default_idx = TEMPLATES_ALL.index(sugg[0]) if sugg and sugg[0] in TEMPLATES_ALL else 0
        scelto = st.selectbox("Template (tutti disponibili):", TEMPLATES_ALL,
                              index=default_idx, key=f"tmpl_{i}")

        if r["scene"] == "Elenco" and scelto not in ELENCO_TEMPLATES:
            st.warning("⚠️ Hai formattato un elenco ma il template scelto non è di tipo ELENCO.")
        elif scelto not in r["suggested"]:
            st.warning(f"⚠️ «{scelto}» non è tra i suggeriti per una scena «{r['scene']}». Verifica la coerenza con la guida.")

        for m in check_overlay(scelto, r["overlay"], r["bullets"]):
            (st.error if m.startswith("🔴") else st.warning)(m)

        analitica = SCENES.get(r["scene"], {}).get("analitica", True)
        chars, sec, warns = diagnose(r["speech"], cps, r["dur"], analitica)
        m1, m2, m3 = st.columns(3)
        m1.metric("Speech (car.)", chars)
        m2.metric("Durata stimata", f"{sec}s")
        m3.metric("Finestra scena", f"{r['dur'][0]}-{r['dur'][1]}s")
        for w in warns:
            (st.error if w.startswith("🔴") else st.warning if w.startswith("⚠️") else st.info)(w)

        if st.button("👁 Anteprima slide", key=f"prevbtn_{i}"):
            st.session_state[f"prev_{i}"] = not st.session_state.get(f"prev_{i}", False)
        if st.session_state.get(f"prev_{i}", False):
            st.markdown(f"**Anteprima — {scelto}** _(placeholder)_")
            pc1, pc2 = st.columns([2, 1])
            with pc1:
                st.markdown("**Testo a video (sinistra)**")
                if r["bullets"]:
                    for b in r["bullets"]:
                        st.markdown(f"- {b}")
                elif r["overlay"]:
                    st.markdown(f"> {r['overlay']}")
                else:
                    st.caption("(nessun testo a video)")
            with pc2:
                st.markdown("**Avatar (destra)**")
                st.markdown("### 👤")
            st.caption("Layout fisso: testo a sinistra, avatar a destra (come da guida).")

        storyboard.append({
            "scena": i, "tipo_scena": r["scene"], "template": scelto,
            "durata_stimata_sec": sec, "finestra_sec": f"{r['dur'][0]}-{r['dur'][1]}",
            "testo_a_video": ov_show, "visual": r["visual"],
            "voice_over": r["speech"], "takeaway": "",
        })

st.divider()
st.subheader("⬇️ Esporta lo storyboard")


def storyboard_testo(sb):
    out = []
    for s in sb:
        out.append(
            f"SCENA {s['scena']}\n"
            f"TIPO SCENA: {s['tipo_scena']}\n"
            f"TEMPLATE: {s['template']}\n"
            f"DURATA: ~{s['durata_stimata_sec']}s (finestra {s['finestra_sec']}s)\n"
            f"TESTO A VIDEO: {s['testo_a_video']}\n"
            f"MEDIA/VISUAL: {s['visual']}\n"
            f"VOICE OVER: {s['voice_over']}\n"
            f"TAKEAWAY: {s['takeaway']}\n")
    return "\n".join(out)


e1, e2, e3 = st.columns(3)
with e1:
    st.download_button("Storyboard (testo)", data=storyboard_testo(storyboard).encode("utf-8"),
                       file_name="storyboard.txt", mime="text/plain")
with e2:
    st.download_button("JSON", data=json.dumps({"cps": cps, "scene": storyboard}, ensure_ascii=False, indent=2).encode("utf-8"),
                       file_name="storyboard.json", mime="application/json")
with e3:
    st.download_button("CSV", data=pd.DataFrame(storyboard).to_csv(index=False).encode("utf-8"),
                       file_name="storyboard.csv", mime="text/csv")
