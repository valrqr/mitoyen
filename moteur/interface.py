"""
interface.py — L'interface web du syndic.

Des pages HTML servies par le moteur lui-même (Jinja2), rendues vivantes par htmx :
un clic sur « Confirmer » met à jour la ligne sans recharger la page. Pas de
framework JavaScript, pas de service externe : la police et htmx sont servis par
l'application.

Connexion : un mot de passe (INTERFACE_MOT_DE_PASSE, à défaut MOTEUR_TOKEN) ouvre une
session signée de 8 heures. Offre hébergée (MITOYEN_ACCES=code) : chacun se connecte avec un
code reçu par e-mail et ne voit que ses copropriétés (core/acces.py). Les PDF sont ceux des routes existantes de l'API, qui
acceptent la session du syndic à la place de la clé.

Les écrans de séance d'AG sur tablette et le suivi de chantier relèvent du dépôt privé.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import tempfile
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape

from . import api as A
from . import demo

ICI = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(ICI / "templates"))
routeur = APIRouter(prefix="/app", include_in_schema=False)
statiques = StaticFiles(directory=str(ICI / "static"))
# Empreinte de la feuille de style : après une mise à jour, le navigateur recharge la nouvelle au lieu de garder
# l'ancienne en cache (sinon une page récente s'afficherait avec un style périmé).
VERSION_CSS = hashlib.sha256((ICI / "static" / "app.css").read_bytes()).hexdigest()[:10]

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


# --------------------------------------------------------------------------- #
# Outils de présentation
# --------------------------------------------------------------------------- #
def euros(m) -> str:
    from avis_appel import euros as e
    return e(Decimal(str(m)))


def euros_rond(m) -> str:
    from avis_appel import euros_rond as e
    return e(Decimal(str(m)))


def date_fr(d, longue: bool = False) -> str:
    if not d:
        return ""
    d = date.fromisoformat(d) if isinstance(d, str) else d
    if longue:
        return f"{JOURS[d.weekday()]} {d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]} {d.year}"
    return f"{d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]} {d.year}"


templates.env.filters.update(euros=euros, euros_rond=euros_rond, date_fr=date_fr)


# --------------------------------------------------------------------------- #
# Points d'extension, pour les modules complémentaires
# --------------------------------------------------------------------------- #
RUBRIQUES_EXTENSIONS: list[tuple[str, str, str]] = []   # (onglet, chemin sous /app/<copro>, libellé)
TACHES_EXTENSIONS: list = []                              # fonctions (copro, fiche, jour) -> liste de tâches
LIENS_AG_EXTENSIONS: list[tuple[str, str]] = []           # (libellé, chemin sous /app/<copro>/ag/<id>)


def ajouter_module(rubriques=(), taches=(), gabarits: Path | None = None, liens_ag=()) -> None:
    """Un module complémentaire ajoute ses rubriques, ses tâches du tableau de bord et ses gabarits.
    Ses gabarits passent avant ceux du moteur, mais ne doivent pas en reprendre les noms."""
    from jinja2 import ChoiceLoader, FileSystemLoader
    RUBRIQUES_EXTENSIONS.extend(r for r in rubriques if r not in RUBRIQUES_EXTENSIONS)
    TACHES_EXTENSIONS.extend(t for t in taches if t not in TACHES_EXTENSIONS)
    LIENS_AG_EXTENSIONS.extend(l for l in liens_ag if l not in LIENS_AG_EXTENSIONS)
    if gabarits is not None:
        templates.env.loader = ChoiceLoader([FileSystemLoader(str(gabarits)), templates.env.loader])


templates.env.globals["rubriques_extensions"] = RUBRIQUES_EXTENSIONS

# Icônes Material Symbols (moteur/icones/README.md), intégrées en SVG dans les pages
_ICONES = {f.stem: re.search(r'<path d="([^"]+)"', f.read_text()).group(1)
           for f in (Path(__file__).parent / "icones").glob("*.svg")}
ICONES_RUBRIQUES = {
    "tableau": "dashboard", "impayes": "money_off", "appels": "request_quote", "comptes": "account_balance",
    "ag": "groups", "consultations": "how_to_vote", "travaux": "construction", "plan": "date_range",
    "signalements": "flag", "coproprietaires": "contacts", "obligations": "fact_check", "documents": "folder",
}


def icone(nom: str, classe: str = "") -> Markup:
    """Une icône en SVG, décorative (le texte qui l'accompagne porte le sens) ; vide si elle n'existe pas."""
    d = _ICONES.get(nom)
    if not d:
        return Markup("")
    classes = escape(f"icone {classe}".strip())   # le nom de classe ne peut pas sortir de l'attribut
    # bandit : tracé interne, classe échappée
    return Markup(f'<svg class="{classes}" viewBox="0 -960 960 960" aria-hidden="true" focusable="false">'  # nosec B704
                  f'<path d="{d}"/></svg>')


templates.env.globals["icone"] = icone
templates.env.globals["version_css"] = VERSION_CSS
templates.env.globals["icones_rubriques"] = ICONES_RUBRIQUES
# La barre latérale suit le rythme d'un mandat : des intertitres, sans sous-menus ni clic en plus.
# Une rubrique ajoutée par un module et absente d'ici se range dans « L'immeuble ».
GROUPES_RUBRIQUES = [
    ("Au quotidien", ("impayes", "signalements")),
    ("Chaque trimestre", ("appels", "comptes", "bascule")),
    ("Chaque année", ("ag", "consultations", "obligations")),
    ("Les travaux", ("travaux", "chantiers", "plan")),
    ("L'immeuble", ("coproprietaires", "documents")),
]


def grouper_rubriques(rubriques: list) -> list[tuple[str, list]]:
    places = {cle for _, cles in GROUPES_RUBRIQUES for cle in cles}
    groupes = []
    for titre, cles in GROUPES_RUBRIQUES:
        dedans = [r for cle in cles for r in rubriques if r[0] == cle]
        if titre == "L'immeuble":
            dedans = [r for r in rubriques if r[0] not in places and r[0] != "tableau"] + dedans
        if dedans:
            groupes.append((titre, dedans))
    return groupes


templates.env.globals["grouper_rubriques"] = grouper_rubriques
templates.env.globals["liens_ag_extensions"] = LIENS_AG_EXTENSIONS


def aujourdhui(request: Request) -> date:
    """La date du jour, ou celle de la démonstration (?au=2027-05-20, gardée en session).
    En mode démonstration (demo.py), la date est fixée par MITOYEN_DEMO_AU."""
    if demo.actif():
        return demo.jour()
    au = request.query_params.get("au")
    if au:
        try:
            request.session["au"] = date.fromisoformat(au).isoformat()
        except ValueError:
            pass
    if request.query_params.get("au") == "":
        request.session.pop("au", None)
    return date.fromisoformat(request.session["au"]) if request.session.get("au") else date.today()


def connecte(request: Request) -> bool:
    return A.session_valide(request)


def copros_visibles(request: Request) -> list[str]:
    """Toutes les copropriétés avec le mot de passe unique ; celles du compte avec le code e-mail."""
    toutes = A.lister_copros()
    autorisees = A.copros_autorisees(request)
    return toutes if autorisees is None else [c for c in toutes if c in autorisees]


def page(request: Request, gabarit: str, copro: str | None = None, **ctx) -> HTMLResponse:
    fiche = A.fiche_de(copro) if copro else None
    ctx.setdefault("onglet", gabarit.split(".")[0])
    return templates.TemplateResponse(request, gabarit, {
        "copro": copro, "fiche": fiche, "copros": copros_visibles(request), "jour": aujourdhui(request),
        "jour_demo": None if demo.actif() else request.session.get("au"),
        "message": request.session.pop("message", None), "demo": demo.actif(), "demo_ouverte": demo.ouverte(),
        "petite_copro": bool(fiche) and A.consultation.regime(fiche)["applicable"], "mode_code": _code_actif(),
        "absence": A.absence.charger(A.DOSSIER_DATA, copro) if copro else None, **ctx})


def exiger(request: Request, copro: str | None = None) -> None:
    if not connecte(request):
        raise HTTPException(303, headers={"Location": "/app/connexion"})
    if copro is not None:
        if copro not in copros_visibles(request):
            raise HTTPException(404, "Copropriété inconnue")


def retour(chemin: str, message: str | None = None, request: Request | None = None) -> RedirectResponse:
    if message and request is not None:
        request.session["message"] = message
    return RedirectResponse(chemin, status_code=303)


def mot_de_passe_attendu() -> str:
    return os.getenv("INTERFACE_MOT_DE_PASSE") or A.TOKEN


# --------------------------------------------------------------------------- #
# Connexion
# --------------------------------------------------------------------------- #
@routeur.get("/connexion", response_class=HTMLResponse)
def connexion_page(request: Request):
    return page(request, "connexion.html", erreur=None, mode_code=_code_actif(), etape="adresse")


def _code_actif() -> bool:
    """Connexion par code e-mail : offre hébergée, hors démonstration."""
    return A.code_actif()


@routeur.post("/connexion", response_class=HTMLResponse)
def connexion(request: Request, mot_de_passe: str = Form(...)):
    if _code_actif():
        raise HTTPException(404)
    ip = request.client.host if request.client else "?"
    maintenant = datetime.now()
    echecs = [t for t in _ECHECS_MOT_DE_PASSE.get(ip, []) if t > maintenant - FENETRE_ESSAIS]
    if len(echecs) >= ESSAIS_MOT_DE_PASSE:
        _ECHECS_MOT_DE_PASSE[ip] = echecs
        return page(request, "connexion.html", erreur="Trop d'essais : réessayez dans 15 minutes.")
    attendu = mot_de_passe_attendu()
    if attendu and hmac.compare_digest(mot_de_passe.encode(), attendu.encode()):
        _ECHECS_MOT_DE_PASSE.pop(ip, None)
        request.session.clear()
        request.session["syndic"] = True
        return retour("/app", None)
    _ECHECS_MOT_DE_PASSE[ip] = echecs + [maintenant]
    return page(request, "connexion.html", erreur="Mot de passe incorrect.")


# Mot de passe unique : 10 échecs par adresse IP et par quart d'heure au plus (en mémoire :
# un seul processus uvicorn ; l'IP réelle vient de Caddy par --proxy-headers).
ESSAIS_MOT_DE_PASSE = 10
FENETRE_ESSAIS = timedelta(minutes=15)
_ECHECS_MOT_DE_PASSE: dict[str, list[datetime]] = {}


MESSAGE_CODE = ("Si cette adresse a accès à Mitoyen, un code à 6 chiffres vient de lui être envoyé. "
                "Il est valable 10 minutes.")


@routeur.post("/connexion/code/demande", response_class=HTMLResponse)
def connexion_demande_code(request: Request, adresse: str = Form(...)):
    """Toujours la même réponse, que l'adresse ait un compte ou non."""
    if not _code_actif():
        raise HTTPException(404)
    try:
        a = A.acces.normaliser(adresse)
    except A.acces.AccesInvalide as e:
        return page(request, "connexion.html", erreur=str(e), mode_code=True, etape="adresse")
    erreur = None
    code = A.acces.demander_code(A.DOSSIER_DATA, A.SECRET_SESSION, a)
    if code:
        try:
            A.courriel.envoyer(a, "Votre code de connexion Mitoyen",
                               f"Bonjour,\n\nVotre code de connexion à Mitoyen : {code}\n\n"
                               "Il est valable 10 minutes et ne sert qu'une fois.\n"
                               "Si vous n'avez pas demandé ce code, ignorez ce message : "
                               "personne ne peut se connecter sans lui.\n\nMitoyen")
        except A.courriel.CourrielIndisponible:
            erreur = "L'envoi du code a échoué. Réessayez dans quelques minutes."
    request.session.clear()
    request.session["adresse_en_cours"] = a
    return page(request, "connexion.html", erreur=erreur, mode_code=True, etape="code", adresse=a,
                info=None if erreur else MESSAGE_CODE)


@routeur.post("/connexion/code", response_class=HTMLResponse)
def connexion_code(request: Request, code: str = Form(...)):
    if not _code_actif():
        raise HTTPException(404)
    a = request.session.get("adresse_en_cours")
    if not a:
        return retour("/app/connexion")
    c = A.acces.verifier_code(A.DOSSIER_DATA, A.SECRET_SESSION, a, code)
    if not c:
        return page(request, "connexion.html", erreur="Code incorrect ou expiré. Vérifiez-le, ou demandez-en un nouveau.",
                    mode_code=True, etape="code", adresse=a)
    suite = request.session.get("suite") if _suite_sure(request.session.get("suite")) else "/app"
    request.session.clear()
    appareil = A.acces.ouvrir_appareil(A.DOSSIER_DATA, a, request.headers.get("user-agent"))
    request.session.update({"syndic": True, "compte": a, "copros": c["copros"], "appareil": appareil,
                            "code_le": datetime.now().isoformat(timespec="seconds")})
    return retour(suite)


@routeur.post("/connexion/demo")
def connexion_demo(request: Request):
    """Démonstration ouverte au public : entrée en un clic, sans mot de passe."""
    if not demo.ouverte():
        raise HTTPException(404)
    request.session.clear()
    request.session["syndic"] = True
    copros = A.lister_copros()
    return retour(f"/app/{demo.COPRO}" if demo.COPRO in copros else "/app")


@routeur.post("/deconnexion")
def deconnexion(request: Request):
    if _code_actif() and request.session.get("compte"):
        A.acces.fermer_appareil(A.DOSSIER_DATA, request.session["compte"], ident=request.session.get("appareil"))
    request.session.clear()
    return retour("/app/connexion")


# --------------------------------------------------------------------------- #
# Mes appareils, et code redemandé pour les actions sensibles (offre hébergée)
# --------------------------------------------------------------------------- #
def _suite_sure(suite: str | None) -> bool:
    """Une adresse de retour interne à l'application, jamais vers un autre site."""
    return bool(suite) and re.fullmatch(r"/app(/[A-Za-z0-9_\-./]*)?(\?[A-Za-z0-9_=&\-.%]*)?", suite) is not None \
        and "//" not in suite and ".." not in suite


def exiger_confirmation(request: Request) -> None:
    """Action sensible : avec le code e-mail, le dernier code doit dater de moins de 15 minutes,
    sinon on le redemande puis on revient ici."""
    if not _code_actif() or A.acces.confirmation_recente(request.session.get("code_le")):
        return
    suite = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    raise HTTPException(303, headers={"Location": f"/app/confirmer?suite={quote(suite, safe='/')}"})


@routeur.get("/confirmer", response_class=HTMLResponse)
def confirmer_page(request: Request, suite: str = "/app"):
    exiger(request)
    if not _code_actif():
        raise HTTPException(404)
    if not _suite_sure(suite):
        suite = "/app"
    a = request.session["compte"]
    code = A.acces.demander_code(A.DOSSIER_DATA, A.SECRET_SESSION, a)
    erreur = None
    if code:
        try:
            A.courriel.envoyer(a, "Votre code de confirmation Mitoyen",
                               f"Bonjour,\n\nPour confirmer une action sensible dans Mitoyen, saisissez ce code : {code}\n\n"
                               "Il est valable 10 minutes et ne sert qu'une fois.\n"
                               "Si vous n'êtes pas à l'origine de cette demande, ouvrez « Mes appareils » "
                               "et déconnectez les appareils que vous ne reconnaissez pas.\n\nMitoyen")
        except A.courriel.CourrielIndisponible:
            erreur = "L'envoi du code a échoué. Réessayez dans quelques minutes."
    else:
        erreur = "Trop de codes demandés : patientez un quart d'heure avant d'en redemander un."
    request.session["suite"] = suite
    return page(request, "confirmer.html", erreur=erreur, adresse=a, suite=suite, onglet="confirmer")


@routeur.post("/confirmer", response_class=HTMLResponse)
def confirmer(request: Request, code: str = Form(...)):
    exiger(request)
    if not _code_actif():
        raise HTTPException(404)
    a = request.session["compte"]
    suite = request.session.get("suite") if _suite_sure(request.session.get("suite")) else "/app"
    if not A.acces.verifier_code(A.DOSSIER_DATA, A.SECRET_SESSION, a, code):
        return page(request, "confirmer.html", erreur="Code incorrect ou expiré.", adresse=a, suite=suite,
                    onglet="confirmer")
    request.session["code_le"] = datetime.now().isoformat(timespec="seconds")
    request.session.pop("suite", None)
    return retour(suite)


@routeur.get("/appareils", response_class=HTMLResponse)
def appareils_page(request: Request):
    exiger(request)
    if not _code_actif():
        raise HTTPException(404)
    s = request.session
    return page(request, "appareils.html", onglet="appareils",
                appareils=A.acces.appareils(A.DOSSIER_DATA, s["compte"], s.get("appareil")))


@routeur.post("/appareils/tous")
def appareils_tous(request: Request):
    exiger(request)
    if not _code_actif():
        raise HTTPException(404)
    n = A.acces.fermer_tous(A.DOSSIER_DATA, request.session["compte"])
    request.session.clear()
    request.session["message"] = (f"{n} appareil{'s' if n > 1 else ''} déconnecté{'s' if n > 1 else ''}, "
                                  "y compris celui-ci. Reconnectez-vous avec un nouveau code.")
    return retour("/app/connexion")


@routeur.post("/appareils/{cle}/fermer")
def appareils_fermer(request: Request, cle: str):
    exiger(request)
    if not _code_actif() or not re.fullmatch(r"[a-f0-9]{32}", cle):
        raise HTTPException(404)
    s = request.session
    courant = any(x["courant"] and x["cle"] == cle for x in A.acces.appareils(A.DOSSIER_DATA, s["compte"], s.get("appareil")))
    if not A.acces.fermer_appareil(A.DOSSIER_DATA, s["compte"], cle=cle):
        raise HTTPException(404)
    if courant:
        s.clear()
        return retour("/app/connexion")
    return retour("/app/appareils", "Appareil déconnecté.", request)


@routeur.get("", response_class=HTMLResponse)
def accueil(request: Request):
    exiger(request)
    copros = copros_visibles(request)
    if not copros and not demo.actif():
        return retour("/app/nouvelle")
    if len(copros) == 1:
        return retour(f"/app/{copros[0]}")
    noms = {}
    for c in copros:
        try:
            noms[c] = A.fiche_de(c)["copropriete"]["nom"]
        except Exception:                # fiche illisible : l'identifiant suffit
            noms[c] = c
    return page(request, "choix.html", onglet="choix", noms=noms)


# --------------------------------------------------------------------------- #
# Mise en route d'une nouvelle copropriété (core/mise_en_route.py)
# Déclarées avant /{copro} : « nouvelle » n'est jamais un identifiant de copropriété.
# --------------------------------------------------------------------------- #
MR = A.mise_en_route
LIGNES_PAR_DEFAUT = {"lots": 6, "coproprietaires": 4, "postes": 6, "contrats": 3}


def _proprietaire_brouillon(request: Request) -> str:
    return request.session.get("compte") or "syndic"


def _exiger_mise_en_route(request: Request) -> None:
    exiger(request)
    if demo.actif():
        raise HTTPException(404)


def _brouillon(request: Request, ident: str) -> dict:
    try:
        return MR.charger(A.DOSSIER_DATA, ident, _proprietaire_brouillon(request))
    except KeyError:
        raise HTTPException(404, "Mise en route introuvable") from None


def _page_etape(request: Request, ident: str, b: dict, etape: str, v: dict | None = None,
                erreurs: list[str] | None = None, plus: dict | None = None, statut: int = 200):
    v = dict(v if v is not None else MR.a_plat(etape, b))
    lignes = {}
    for nom, defaut in LIGNES_PAR_DEFAUT.items():
        cle = "_lignes" if nom in ("lots", "coproprietaires") else f"_{nom}"
        deja = int(v.get(cle) or 0) if nom == etape or (etape == "budget" and nom in ("postes", "contrats")) else 0
        lignes[nom] = max(defaut, deja) + int((plus or {}).get(nom, 0))
    ctx = {"ident": ident, "b": b, "etape": etape, "v": v, "erreurs": erreurs or [], "lignes": lignes,
           "etapes": MR.ETAPES, "faites": set(b["etapes"]), "departs": MR.DEPARTS, "types_lot": MR.TYPES_LOT,
           "periodes": MR.PERIODES, "onglet": "nouvelle"}
    if etape == "verifier":
        ctx["verif"] = MR.verifier(b)
    r = page(request, "mise_en_route.html", **ctx)
    r.status_code = statut
    return r


@routeur.get("/nouvelle", response_class=HTMLResponse)
def mise_en_route_debut(request: Request):
    _exiger_mise_en_route(request)
    ident = request.session.get("mise_en_route")
    if ident:
        try:
            b = MR.charger(A.DOSSIER_DATA, ident, _proprietaire_brouillon(request))
            return retour(f"/app/nouvelle/{ident}/{MR.etape_suivante(b)}")
        except KeyError:
            pass
    ident = MR.nouveau(A.DOSSIER_DATA, _proprietaire_brouillon(request))
    request.session["mise_en_route"] = ident
    return retour(f"/app/nouvelle/{ident}/depart")


@routeur.get("/nouvelle/{ident}/{etape}", response_class=HTMLResponse)
def mise_en_route_etape(request: Request, ident: str, etape: str):
    _exiger_mise_en_route(request)
    b = _brouillon(request, ident)
    if not MR.accessible(b, etape):
        return retour(f"/app/nouvelle/{ident}/{MR.etape_suivante(b)}")
    return _page_etape(request, ident, b, etape)


@routeur.post("/nouvelle/{ident}/abandonner")
def mise_en_route_abandon(request: Request, ident: str):
    _exiger_mise_en_route(request)
    _brouillon(request, ident)
    MR.supprimer(A.DOSSIER_DATA, ident, _proprietaire_brouillon(request))
    request.session.pop("mise_en_route", None)
    return retour("/app", "Mise en route abandonnée : le brouillon est supprimé.", request)


@routeur.post("/nouvelle/{ident}/creer")
def mise_en_route_creer(request: Request, ident: str):
    _exiger_mise_en_route(request)
    b = _brouillon(request, ident)
    if not MR.accessible(b, "verifier"):
        return retour(f"/app/nouvelle/{ident}/{MR.etape_suivante(b)}")
    try:
        slug = MR.creer(b, A.DOSSIER_CONFIG)
    except MR.SaisieInvalide as e:
        return _page_etape(request, ident, b, "verifier", erreurs=e.erreurs, statut=422)
    if A.mode_code() and request.session.get("compte"):
        c = A.acces.donner_acces(A.DOSSIER_DATA, request.session["compte"], slug, "syndic")
        request.session["copros"] = c["copros"]
    MR.supprimer(A.DOSSIER_DATA, ident, _proprietaire_brouillon(request))
    request.session.pop("mise_en_route", None)
    return retour(f"/app/{slug}", "La copropriété est créée. Pensez aux coordonnées du compte bancaire séparé et aux "
                  "dates des diagnostics (rubrique Obligations).", request)


@routeur.post("/nouvelle/{ident}/{etape}", response_class=HTMLResponse)
async def mise_en_route_enregistrer(request: Request, ident: str, etape: str):
    _exiger_mise_en_route(request)
    b = _brouillon(request, ident)
    if etape not in dict(MR.ETAPES) or etape == "verifier" or not MR.accessible(b, etape):
        raise HTTPException(404)
    form = await request.form()
    brut = {k: form.get(k) for k in form.keys()}
    if etape == "syndic":
        brut["conseil"] = form.getlist("conseil")
    action = form.get("action") or ""
    if action.startswith("ajouter_"):
        quoi = action.removeprefix("ajouter_")
        return _page_etape(request, ident, b, etape, v=brut, plus={quoi: 5})
    et = b["etapes"]
    try:
        if etape == "depart":
            valeurs = MR.lire_depart(brut)
        elif etape == "immeuble":
            deja = (et.get("immeuble") or {}).get("identifiant")
            valeurs = MR.lire_immeuble(brut, set(A.lister_copros()) - {deja})
        elif etape == "lots":
            valeurs = MR.lire_lots(brut)
        elif etape == "coproprietaires":
            valeurs = MR.lire_coproprietaires(brut, et["lots"]["lots"])
        elif etape == "syndic":
            valeurs = MR.lire_syndic(brut, et["coproprietaires"]["coproprietaires"])
        else:
            valeurs = MR.lire_budget(brut, et["lots"]["cles"])
    except MR.SaisieInvalide as e:
        return _page_etape(request, ident, b, etape, v=brut, erreurs=e.erreurs, statut=422)
    b = MR.enregistrer(A.DOSSIER_DATA, ident, _proprietaire_brouillon(request), etape, valeurs)
    # Les lots ont changé : l'attribution des propriétaires est à refaire
    if etape == "lots" and "coproprietaires" in b["etapes"]:
        cp = b["etapes"]["coproprietaires"]
        nums = {str(l["numero"]) for l in valeurs["lots"]}
        if set(cp["proprietaires"]) != nums:
            b["etapes"].pop("coproprietaires")
            MR._ecrire(A.DOSSIER_DATA, ident, b)
    return retour(f"/app/nouvelle/{ident}/{MR.etape_suivante(b)}")


# --------------------------------------------------------------------------- #
# Tableau de bord : ce qui est à faire
# --------------------------------------------------------------------------- #
def _etat_impayes(fiche, copro, jour):
    if not A.banque.charger_operations(A.DOSSIER_DATA, copro):
        return None
    return A.impayes.etat(fiche, A.DOSSIER_SORTIE, A.DOSSIER_DATA, copro, jour)


def _appels(fiche, copro):
    import json
    ex = fiche["budget_previsionnel"]["exercice"]
    res = []
    for t, mmjj in enumerate(fiche["appels_de_fonds"]["dates_exigibilite"], 1):
        mm, jj = (int(x) for x in mmjj.split("-"))
        f = A.dossier_appel(A.DOSSIER_SORTIE, copro, ex, t) / "envoi.json"
        e = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
        res.append({"trimestre": t, "exercice": ex, "date": date(ex, mm, jj), "statut": e["statut"] if e else None,
                    "total": e.get("total") if e else None, "nb": len(e["avis"]) if e else 0})
    return res


def _prochaine_ag(copro, jour):
    futures = [a for a in A.assemblee.lister_ag(A.DOSSIER_DATA, copro)
               if a["date"] >= jour.isoformat() and not a["depouillee"]]
    return futures[0] if futures else None


def _mois_demande(texte: str | None, jour: date) -> tuple[int, int]:
    m = re.fullmatch(r"(20\d\d)-(0[1-9]|1[0-2])", texte or "")
    return (int(m.group(1)), int(m.group(2))) if m else (jour.year, jour.month)


@routeur.get("/{copro}", response_class=HTMLResponse)
def tableau_de_bord(request: Request, copro: str, mois: str | None = None):
    exiger(request, copro)
    jour = aujourdhui(request)
    calendrier_mois = A.agenda.mois(*_mois_demande(mois, jour), A.evenements_agenda(copro, jour), jour)
    fiche = A.fiche_de(copro)
    ech = A.rapport_echeancier(copro, fiche, jour, 120)
    imp = _etat_impayes(fiche, copro, jour)
    ag = _prochaine_ag(copro, jour)
    a_faire = []
    if imp:
        n = sum(1 for p in imp["relances"] if p["etat"] == "a_preparer")
        if imp["a_confirmer"]:
            n_c = len(imp["a_confirmer"])
            a_faire.append({"texte": f"{n_c} paiement{'s' if n_c > 1 else ''} à confirmer",
                            "detail": "Des virements reconnus par le nom ou le montant attendent votre accord.",
                            "lien": f"/app/{copro}/impayes#a-confirmer", "niveau": "urgent"})
        if n:
            a_faire.append({"texte": f"{n} relance{'s' if n > 1 else ''} à préparer", "detail": "Mitoyen a préparé la liste ; la lettre "
                            "se génère en un clic.", "lien": f"/app/{copro}/impayes#relances", "niveau": "urgent"})
        for p in imp["relances"]:
            if p["etat"] == "delai_expire":
                a_faire.append({"texte": f"Mise en demeure sans effet : {p['nom']}", "detail": p["message"],
                                "lien": f"/app/{copro}/impayes#relances", "niveau": "urgent"})
    if ag:
        cal = A.assemblee.calendrier(fiche, A.ag_de(copro, ag["id"]), jour)
        limite = date.fromisoformat(cal["limite_notification"])
        if 0 <= (limite - jour).days <= 14:
            a_faire.append({"texte": "Convocations de l'AG à notifier",
                            "detail": f"Au plus tard le {date_fr(limite)} pour l'AG du {date_fr(ag['date'])}, avec le "
                                      "formulaire de vote par correspondance.",
                            "lien": f"/app/{copro}/ag/{ag['id']}",
                            "niveau": "urgent" if (limite - jour).days <= 7 else "important"})
    # Les affiches ponctuelles de l'AG : l'avis quand partent les convocations, les décisions juste après
    for x in A.assemblee.lister_ag(A.DOSSIER_DATA, copro):
        dx, ecart = date.fromisoformat(x["date"]), (date.fromisoformat(x["date"]) - jour).days
        if not x["depouillee"] and 7 <= ecart <= 35:
            a_faire.append({"texte": "Afficher l'avis d'assemblée dans le hall",
                            "detail": f"Pour l'AG du {date_fr(dx)} : date, programme et comment voter sans venir. "
                                      "À retirer après la réunion.", "lien": f"/app/{copro}/ag/{x['id']}#affiche",
                            "niveau": "", "date": dx})
        elif x["depouillee"] and -14 <= ecart <= 0:
            a_faire.append({"texte": "Afficher les décisions de l'assemblée dans le hall",
                            "detail": f"AG du {date_fr(dx)} : adopté ou rejeté, sans vote nominatif. "
                                      "À laisser environ un mois.", "lien": f"/app/{copro}/ag/{x['id']}#affiche",
                            "niveau": ""})
    for a in _appels(fiche, copro):
        if a["statut"] != "valide" and 0 <= (a["date"] - jour).days <= 45:
            a_faire.append({"texte": f"Appel de fonds du {a['trimestre']}{'er' if a['trimestre'] == 1 else 'e'} "
                                     f"trimestre à {'valider' if a['statut'] else 'préparer'}",
                            "detail": f"Exigible le {date_fr(a['date'])}.", "lien": f"/app/{copro}/appels",
                            "niveau": "urgent" if (a["date"] - jour).days <= 21 else "important"})
            break
    for al in ech["alertes"]:
        if al["type"] == "impayes":
            continue
        if al["niveau"] in ("urgent", "important") or len(a_faire) < 6:
            a_faire.append({"texte": al["titre"], "detail": al["message"],
                            "date": al.get("date"), "niveau": al["niveau"],
                            "lien": f"/app/{copro}/obligations" if al["type"] == "obligation" else None})
    a_faire.extend(A.signalements.taches(A.DOSSIER_DATA, copro, fiche, jour))
    absent = A.absence.charger(A.DOSSIER_DATA, copro)
    if A.absence.prevue(absent, jour) and (date.fromisoformat(absent["du"]) - jour).days <= 14:
        n = len(_a_preparer(copro, fiche, absent, jour))
        if n:
            a_faire.append({"texte": f"Départ le {date_fr(absent['du'])} : {n} chose{'s' if n > 1 else ''} à préparer",
                            "detail": "Ce qui tombe pendant votre absence, à faire avant de partir.",
                            "lien": f"/app/{copro}/absence", "niveau": "important"})
    for ext in TACHES_EXTENSIONS:
        a_faire.extend(ext(copro, fiche, jour))
    ordre = {"urgent": 0, "important": 1}
    a_faire.sort(key=lambda x: ordre.get(x["niveau"], 2))
    solde_ft = (fiche["fonds_travaux"].get("solde") or {}).get("montant")
    return page(request, "tableau.html", copro, a_faire=a_faire[:10], reste=max(0, len(a_faire) - 10), imp=imp,
                ag=ag, solde_ft=solde_ft, appels=_appels(fiche, copro), cal=calendrier_mois)


@routeur.get("/{copro}/agenda", response_class=HTMLResponse)
def agenda_page(request: Request, copro: str):
    exiger(request, copro)
    jour = aujourdhui(request)
    ev = [e for e in A.evenements_agenda(copro, jour) if jour <= e["date"] <= jour + timedelta(days=365)]
    return page(request, "agenda.html", copro, onglet="tableau", evenements=ev, lien=A.lien_agenda(copro))


@routeur.post("/{copro}/agenda/partage")
def agenda_partage(request: Request, copro: str, action: str = Form(...)):
    exiger(request, copro)
    if action not in ("activer", "couper", "renouveler"):
        raise HTTPException(400)
    A.agenda.partager(A.DOSSIER_DATA, copro, action != "couper", renouveler=action == "renouveler")
    return retour(f"/app/{copro}/agenda#abonnement",
                  {"activer": "Lien d'abonnement créé : ajoutez-le à votre agenda.",
                   "couper": "Lien d'abonnement coupé : les agendas abonnés ne se mettent plus à jour.",
                   "renouveler": "Nouveau lien créé : l'ancien ne fonctionne plus, abonnez-vous avec le nouveau."}[action],
                  request)


# --------------------------------------------------------------------------- #
# Je pars en vacances
# --------------------------------------------------------------------------- #
def _a_preparer(copro, fiche, absent, jour):
    ag = _prochaine_ag(copro, jour)
    if ag:
        cal = A.assemblee.calendrier(fiche, A.ag_de(copro, ag["id"]), jour)
        ag = {"id": ag["id"], "date": ag["date"], "limite_notification": cal["limite_notification"]}
    horizon = max(1, (date.fromisoformat(absent["au"]) - jour).days + A.absence.MARGE_RETOUR_JOURS)
    alertes = A.rapport_echeancier(copro, fiche, jour, horizon)["alertes"]
    taches = A.absence.a_preparer(absent, jour, _appels(fiche, copro),
                                  fiche["appels_de_fonds"].get("envoi_jours_avant", 21), ag, alertes)
    liens = {"appels": f"/app/{copro}/appels"}
    for t in taches:
        t["lien"] = f"/app/{copro}/ag/{t['ag']}" if t["lien_type"] == "ag" else liens.get(t["lien_type"])
    return taches


@routeur.get("/{copro}/aide", response_class=HTMLResponse)
def aide_page(request: Request, copro: str):
    """Ce que couvre le support : l'outil, pas la gestion de la copropriété."""
    exiger(request, copro)
    return page(request, "aide.html", copro, onglet=None, support=os.getenv("INTERFACE_SUPPORT", "").strip())


@routeur.get("/{copro}/absence", response_class=HTMLResponse)
def absence_page(request: Request, copro: str):
    exiger(request, copro)
    jour = aujourdhui(request)
    fiche = A.fiche_de(copro)
    absent = A.absence.charger(A.DOSSIER_DATA, copro)
    relais_cs = [c for c in A.fiche_copro.actuels(fiche)
                 if c["id"] in fiche["gouvernance"].get("conseil_syndical", [])
                 and c["id"] != fiche["gouvernance"]["syndic"]["coproprietaire_id"]]
    plafond = request.query_params.get("plafond", "")
    return page(request, "absence.html", copro, onglet="tableau", a=absent, jour=jour,
                taches=_a_preparer(copro, fiche, absent, jour) if absent else [],
                en_cours=A.absence.en_cours(absent, jour), lien_relais=A.lien_relais(copro),
                avis=A.absence.avis_voisins(absent, max(jour, date.fromisoformat(absent["du"]))) if absent else None,
                suggestions=relais_cs, plafond=plafond,
                resolution=A.absence.resolution_delegation((absent.get("relais") or {}).get("nom", "") if absent else "",
                                                           int(plafond) if plafond.isdigit() else 0))


@routeur.post("/{copro}/absence")
async def absence_enregistrer(request: Request, copro: str):
    exiger(request, copro)
    form = await request.form()
    try:
        a = A.absence.enregistrer(A.DOSSIER_DATA, copro, {k: str(v) for k, v in form.items()}, aujourdhui(request))
    except A.absence.AbsenceInvalide as e:
        return retour(f"/app/{copro}/absence", f"Non enregistré : {e}", request)
    return retour(f"/app/{copro}/absence", f"Absence enregistrée du {date_fr(a['du'])} au {date_fr(a['au'])}.", request)


@routeur.post("/{copro}/absence/annuler")
def absence_annuler(request: Request, copro: str):
    exiger(request, copro)
    A.absence.annuler(A.DOSSIER_DATA, copro)
    return retour(f"/app/{copro}/absence", "Absence supprimée : tout redevient normal, et l'ancien lien du relais ne "
                  "fonctionne plus.", request)


# --------------------------------------------------------------------------- #
# Impayés
# --------------------------------------------------------------------------- #
@routeur.get("/{copro}/impayes", response_class=HTMLResponse)
def impayes_page(request: Request, copro: str):
    exiger(request, copro)
    jour = aujourdhui(request)
    fiche = A.fiche_de(copro)
    imp = _etat_impayes(fiche, copro, jour)
    regs = {r["id"]: r for r in A.impayes.charger_relances(A.DOSSIER_DATA, copro)}
    return page(request, "impayes.html", copro, imp=imp, relances_reg=regs,
                coproprietaires=sorted(fiche["coproprietaires"], key=lambda c: c["nom"]))


@routeur.post("/{copro}/impayes/releve")
async def impayes_releve(request: Request, copro: str, fichier: UploadFile = File(...)):
    exiger(request, copro)
    contenu = await fichier.read(A.banque.TAILLE_MAX + 1)
    try:
        r = A.banque.importer(A.DOSSIER_DATA, copro, contenu, fichier.filename or "releve.csv", aujourdhui(request))
    except A.banque.ReleveInvalide as e:
        return retour(f"/app/{copro}/impayes", f"Relevé refusé : {e}", request)
    msg = (f"Relevé importé : {r['nouvelles']} opération(s) nouvelle(s)"
           + (f", {r['deja_connues']} déjà connue(s)" if r["deja_connues"] else "")
           + (f", {len(r['ignorees'])} ligne(s) illisible(s)" if r["ignorees"] else "") + ".")
    return retour(f"/app/{copro}/impayes", msg, request)


@routeur.post("/{copro}/impayes/operations/{op_id}", response_class=HTMLResponse)
def impayes_affecter(request: Request, copro: str, op_id: str, statut: str = Form(...),
                     coproprietaire: str | None = Form(None)):
    exiger(request, copro)
    fiche = A.fiche_de(copro)
    try:
        A.impayes.affecter(fiche, A.DOSSIER_DATA, copro, op_id, statut, coproprietaire, aujourdhui(request))
    except A.impayes.RecouvrementInvalide as e:
        return HTMLResponse(f'<tr><td colspan="5" class="erreur">{e}</td></tr>')
    nom = next((c["nom"] for c in fiche["coproprietaires"] if c["id"] == coproprietaire), "")
    texte = f"Rattaché à {nom}." if statut == "confirme" else "Ignoré : sans rapport avec les charges."
    return templates.TemplateResponse(request, "_ligne_faite.html", {"texte": texte, "colonnes": 5,
                                                                     "copro": copro, "op_id": op_id})


@routeur.post("/{copro}/impayes/relances/{cid}", response_class=HTMLResponse)
def impayes_preparer(request: Request, copro: str, cid: str):
    exiger(request, copro)
    fiche = A.fiche_de(copro)
    jour = aujourdhui(request)
    try:
        A.impayes.preparer_relance(fiche, A.DOSSIER_SORTIE, A.DOSSIER_DATA, copro, cid,
                                   A.DOSSIER_SORTIE / copro / "recouvrement", jour)
    except A.impayes.RecouvrementInvalide as e:
        return HTMLResponse(f'<tr><td colspan="5" class="erreur">{e}</td></tr>')
    return _ligne_relance(request, copro, cid, jour)


@routeur.post("/{copro}/impayes/relances/{cid}/envoi", response_class=HTMLResponse)
def impayes_envoyee(request: Request, copro: str, cid: str, relance: str = Form(...), envoyee_le: date = Form(...),
                    moyen: str = Form("email"), presentee_le: str = Form("")):
    exiger(request, copro)
    fiche = A.fiche_de(copro)
    try:
        A.impayes.marquer(fiche, A.DOSSIER_DATA, copro, relance, "envoyee", envoyee_le, moyen,
                          date.fromisoformat(presentee_le) if presentee_le else None)
    except (A.impayes.RecouvrementInvalide, ValueError) as e:
        return HTMLResponse(f'<tr><td colspan="5" class="erreur">{e}</td></tr>')
    return _ligne_relance(request, copro, cid, aujourdhui(request))


def _ligne_relance(request, copro, cid, jour):
    fiche = A.fiche_de(copro)
    imp = A.impayes.etat(fiche, A.DOSSIER_SORTIE, A.DOSSIER_DATA, copro, jour)
    p = next((x for x in imp["relances"] if x["coproprietaire"] == cid), None)
    regs = {r["id"]: r for r in A.impayes.charger_relances(A.DOSSIER_DATA, copro)}
    return templates.TemplateResponse(request, "_ligne_relance.html",
                                      {"p": p, "copro": copro, "relances_reg": regs, "jour": jour})


# --------------------------------------------------------------------------- #
# Appels de fonds
# --------------------------------------------------------------------------- #
@routeur.get("/{copro}/appels", response_class=HTMLResponse)
def appels_page(request: Request, copro: str):
    exiger(request, copro)
    fiche = A.fiche_de(copro)
    return page(request, "appels.html", copro, appels=_appels(fiche, copro))


@routeur.post("/{copro}/appels/{trimestre}")
def appels_generer(request: Request, copro: str, trimestre: int, final: bool = Form(False)):
    exiger(request, copro)
    fiche = A.fiche_de(copro)
    try:
        r = A.generer_appel(fiche, copro, trimestre, A.DOSSIER_SORTIE, final)
    except A.FicheInvalide as e:
        return retour(f"/app/{copro}/appels", "Fiche invalide : " + " ; ".join(e.erreurs[:3]), request)
    msg = (f"{len(r['avis'])} avis {'validés et prêts à envoyer' if final else 'générés en version PROJET : relisez le récapitulatif'}"
           f" ({r['total']}).")
    return retour(f"/app/{copro}/appels", msg, request)


# --------------------------------------------------------------------------- #
# Assemblées générales
# --------------------------------------------------------------------------- #
@routeur.get("/{copro}/ag", response_class=HTMLResponse)
def ag_page(request: Request, copro: str):
    exiger(request, copro)
    jour = aujourdhui(request)
    ags = A.assemblee.lister_ag(A.DOSSIER_DATA, copro)
    return page(request, "ag.html", copro, ags=sorted(ags, key=lambda a: a["date"], reverse=True),
                odj=A.odj_type(copro)["resolutions"], date_conseillee=(jour + timedelta(days=45)).isoformat())


def question_saisie(ligne: str) -> dict:
    """« Remplacement de la porte du hall ; 4 800 € ; 2 appels » → titre, montant, échéances.
    Le montant et le nombre d'appels sont facultatifs."""
    morceaux = [m.strip() for m in ligne.split(";")]
    q = {"titre": morceaux[0][:200]}
    for m in morceaux[1:]:
        n = re.fullmatch(r"(?:en\s+)?(\d{1,2})\s*appels?", m, re.I)
        if n:
            q["echeances"] = int(n.group(1))
        elif m:
            montant = A.quote_part.lire_montant(m)         # MontantInvalide si illisible
            if montant is not None:
                q["montant"] = montant
    return q


@routeur.post("/{copro}/ag")
def ag_creer(request: Request, copro: str, date_ag: date = Form(...), heure: str = Form(...), lieu: str = Form(...),
             titre: str = Form("Assemblée générale ordinaire"), visio: str = Form(""), odj_type: bool = Form(False),
             autres: str = Form("")):
    exiger(request, copro)
    resolutions = []
    if odj_type:
        resolutions += [A.ResolutionAG(**{k: r[k] for k in ("titre", "majorite", "cout") if k in r},
                                       texte=r.get("texte", ""))
                        for r in A.odj_type(copro, date_ag)["resolutions"]]
    try:
        resolutions += [A.ResolutionAG(**question_saisie(l)) for l in autres.splitlines() if len(l.strip()) >= 3]
        corps = A.NouvelleAG(date=date_ag, heure=heure, lieu=lieu, titre=titre, visio=visio or None,
                             resolutions=resolutions)
        a = A.creer_ag(corps, copro)
    except HTTPException as e:
        return retour(f"/app/{copro}/ag", f"AG non créée : {e.detail}", request)
    except ValueError as e:
        return retour(f"/app/{copro}/ag", f"AG non créée : {e}", request)
    msg = "AG préparée." + (" " + " ".join(a["points_ajoutes"]) + "." if a.get("points_ajoutes") else "")
    return retour(f"/app/{copro}/ag/{a['id']}", msg, request)


@routeur.get("/{copro}/ag/{ag_id}", response_class=HTMLResponse)
def ag_detail(request: Request, copro: str, ag_id: str):
    exiger(request, copro)
    jour = aujourdhui(request)
    fiche = A.fiche_de(copro)
    a = A.ag_de(copro, ag_id)
    cal = A.assemblee.calendrier(fiche, a, jour)
    rap = A.rappel_ag.rappels(fiche, a, copro, jour)
    couts = {}
    for r in a["resolutions"]:
        c = A.quote_part.cout(fiche, r)
        if c:
            couts[r["num"]] = {"total": sum((m for m, _ in c["composantes"]), Decimal(0)), **c}
    dossier = A.dossier_convocations(copro, ag_id)
    conv = None
    if (dossier / f"convocations_{ag_id}.zip").is_file():
        conv = {"lot": (dossier / "courrier" / "lot_postal.pdf").is_file(),
                "electronique": (dossier / "recommande_electronique.zip").is_file(),
                "nb": len(list((dossier / "par_coproprietaire").glob("*.pdf")))}
    return page(request, "ag_detail.html", copro, onglet="ag", a=a, cal=cal, rappel=rap, couts=couts,
                coproprietaires=sorted(fiche["coproprietaires"], key=lambda c: c["nom"]), conv=conv,
                comptes_a_approuver=any(A.convocation.approuve_les_comptes(r) for r in a["resolutions"]))


@routeur.post("/{copro}/ag/{ag_id}/convocations")
def ag_preparer_convocations(request: Request, copro: str, ag_id: str, consultation_pieces: str = Form("")):
    exiger(request, copro)
    try:
        res = A.api_preparer_convocations(A.PreparationConvocations(consultation_pieces=consultation_pieces[:200]),
                                          copro, ag_id, aujourdhui(request))
    except (HTTPException, ValueError) as e:
        return retour(f"/app/{copro}/ag/{ag_id}", f"Convocations non préparées : {getattr(e, 'detail', e)}", request)
    msg = (f"{res['nb_convocations']} convocations prêtes, avec {len(res['documents_communs'])} document"
           f"{'s' if len(res['documents_communs']) > 1 else ''} joint{'s' if len(res['documents_communs']) > 1 else ''} "
           "à toutes. Elles sont inscrites au registre des envois.")
    if res["manquants"]:
        msg += " À compléter : " + " ".join(res["manquants"])
    return retour(f"/app/{copro}/ag/{ag_id}#convocations", msg, request)


FICHIERS_CONVOCATIONS = {"tout": "convocations_{ag}.zip", "lot": "courrier/lot_postal.pdf",
                         "electronique": "recommande_electronique.zip"}


@routeur.get("/{copro}/ag/{ag_id}/convocations/{quoi}")
def ag_telecharger_convocations(request: Request, copro: str, ag_id: str, quoi: str):
    exiger(request, copro)
    A.ag_de(copro, ag_id)
    if quoi not in FICHIERS_CONVOCATIONS:
        raise HTTPException(404)
    chemin = A.dossier_convocations(copro, ag_id) / FICHIERS_CONVOCATIONS[quoi].format(ag=ag_id)
    if not chemin.is_file():
        raise HTTPException(404, "Les convocations n'ont pas encore été préparées")
    return FileResponse(chemin, filename=chemin.name, headers={"Cache-Control": "no-store"},
                        media_type="application/pdf" if chemin.suffix == ".pdf" else "application/zip")


# --------------------------------------------------------------------------- #
# Copropriétaires : le tableau d'interphone
# --------------------------------------------------------------------------- #
ETAGES = {-1: "Sous-sol", 0: "Rez-de-chaussée"}


@routeur.get("/{copro}/coproprietaires", response_class=HTMLResponse)
def coproprietaires_page(request: Request, copro: str):
    exiger(request, copro)
    jour = aujourdhui(request)
    fiche = A.fiche_de(copro)
    imp = _etat_impayes(fiche, copro, jour)
    syndic = fiche["gouvernance"]["syndic"]["coproprietaire_id"]
    conseil = set(fiche["gouvernance"].get("conseil_syndical", []))
    mt = {d["coproprietaire"] for d in A.meubles_tourisme.actives(A.meubles_tourisme.charger(A.DOSSIER_DATA, copro), jour)}
    cartes = []
    for c in A.fiche_copro.actuels(fiche):
        lots = sorted((l for l in fiche["lots"] if l["proprietaire"] == c["id"]), key=lambda l: l["numero"])
        hab = [l for l in lots if l["type"] not in ("cave", "parking")] or lots
        canal = A.papier.canal(fiche, c["id"], jour)["canal"]
        cartes.append({"c": c, "lots": lots, "etage": max((l.get("etage", 0) for l in hab), default=0),
                       "canal": canal, "role": "Syndic" if c["id"] == syndic else "Conseil syndical" if c["id"] in conseil else None,
                       "impaye": imp["comptes"][c["id"]]["impaye"] if imp else None, "meuble_tourisme": c["id"] in mt})
    etages = {}
    for k in sorted(cartes, key=lambda k: (-k["etage"], k["lots"][0]["numero"] if k["lots"] else 0)):
        nom = ETAGES.get(k["etage"], f"{k['etage']}{'er' if k['etage'] == 1 else 'e'} étage")
        etages.setdefault(nom, []).append(k)
    anciens = [{"c": c, "solde": imp["comptes"].get(c["id"], {}).get("impaye") if imp else None}
               for c in fiche["coproprietaires"] if c.get("ancien")]
    j = A.fiche_edition.journal(A.DOSSIER_DATA, copro)
    return page(request, "coproprietaires.html", copro, etages=etages, anciens=anciens,
                historique=A.fiche_edition.historique(fiche, j)[:30])


def _saisie_formulaire(f, prefixe: str = "") -> dict:
    """Les champs d'un copropriétaire tels que postés par le formulaire."""
    noms = ("nom", "email", "telephone", "adresse", "envoi", "demande_papier_le", "demande_papier_moyen",
            "aidant_nom", "aidant_email", "aidant_consentement_le")
    saisie = {k: (f.get(prefixe + k) or "").strip() for k in noms if (prefixe + k) in f}
    saisie["grands_caracteres"] = f.get(prefixe + "grands_caracteres") == "on"
    return saisie


@routeur.get("/{copro}/coproprietaires/changement", response_class=HTMLResponse)
def coproprietaires_changement_page(request: Request, copro: str, lots: str = "", le: str = "", mutation: str = ""):
    exiger(request, copro)
    fiche = A.fiche_de(copro)
    choisis = {int(x) for x in re.findall(r"\d+", lots)}
    noms = {c["id"]: c["nom"] for c in fiche["coproprietaires"]}
    par_proprio: dict[str, list] = {}
    for l in sorted(fiche["lots"], key=lambda x: x["numero"]):
        par_proprio.setdefault(l["proprietaire"], []).append(l)
    return page(request, "coproprietaire_changement.html", copro, onglet="coproprietaires",
                par_proprio=[(noms[cid], ls) for cid, ls in sorted(par_proprio.items(), key=lambda x: noms[x[0]])],
                choisis=choisis, le=le or aujourdhui(request).isoformat(), mutation=mutation,
                actuels=sorted(A.fiche_copro.actuels(fiche), key=lambda c: c["nom"]),
                moyens=A.papier.MOYENS_DEMANDE)


@routeur.post("/{copro}/coproprietaires/changement")
async def coproprietaires_changement(request: Request, copro: str):
    exiger(request, copro)
    f = await request.form()
    try:
        numeros = [int(x) for x in f.getlist("lots")]
        le = date.fromisoformat(f.get("le") or "")
    except ValueError:
        return retour(f"/app/{copro}/coproprietaires/changement", "Choisissez les lots et la date du changement.", request)
    motif = f.get("motif") or "vente"
    try:
        if f.get("qui") == "nouveau":
            cid, fiche = A.fiche_edition.changer_proprietaire(
                A.DOSSIER_DATA, copro, A.fiche_de_base(copro), numeros, le,
                nouveau_saisie=_saisie_formulaire(f, "n_"), motif=motif)
        else:
            cid, fiche = A.fiche_edition.changer_proprietaire(
                A.DOSSIER_DATA, copro, A.fiche_de_base(copro), numeros, le, nouveau=f.get("existant"), motif=motif)
    except A.fiche_edition.FicheInvalide as e:
        lots = ",".join(map(str, numeros))
        return retour(f"/app/{copro}/coproprietaires/changement?lots={lots}&le={le.isoformat()}"
                      f"&mutation={f.get('mutation') or ''}", str(e), request)
    if f.get("mutation"):
        try:
            A.etat_date.marquer_fiche_a_jour(A.DOSSIER_DATA, copro, f.get("mutation"))
        except A.etat_date.EtatDateInvalide:
            pass
    nom = next(c["nom"] for c in fiche["coproprietaires"] if c["id"] == cid)
    s = "s" if len(numeros) > 1 else ""
    return retour(f"/app/{copro}/coproprietaires", f"Lot{s} {', '.join(map(str, sorted(numeros)))} inscrit{s} "
                  f"au nom de {nom}.", request)


@routeur.get("/{copro}/coproprietaires/fiche.yaml")
def coproprietaires_fiche_yaml(request: Request, copro: str):
    """La fiche à jour, pour l'archiver ou remplacer config/<copro>.yaml (les commentaires ne suivent pas)."""
    exiger(request, copro)
    exiger_confirmation(request)
    import yaml
    texte = ("# Fiche à jour exportée par Mitoyen le " + aujourdhui(request).isoformat()
             + " : base config/ + modifications faites dans l'interface.\n"
             + yaml.safe_dump(A.fiche_de(copro), allow_unicode=True, sort_keys=False))
    return Response(texte, media_type="text/yaml; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{copro}.yaml"'})


@routeur.get("/{copro}/coproprietaires/{cid}", response_class=HTMLResponse)
def coproprietaire_page(request: Request, copro: str, cid: str):
    exiger(request, copro)
    fiche = A.fiche_de(copro)
    c = next((x for x in fiche["coproprietaires"] if x["id"] == cid), None)
    if c is None:
        raise HTTPException(404, "Copropriétaire inconnu")
    lots = sorted((l for l in fiche["lots"] if l["proprietaire"] == cid), key=lambda l: l["numero"])
    j = [m for m in A.fiche_edition.journal(A.DOSSIER_DATA, copro)
         if m.get("id") == cid or cid in (m.get("ancien"), m.get("nouveau"))
         or (m.get("coproprietaire") or {}).get("id") == cid]
    return page(request, "coproprietaire.html", copro, onglet="coproprietaires", c=c, lots=lots,
                moyens=A.papier.MOYENS_DEMANDE, historique=A.fiche_edition.historique(fiche, j))


@routeur.post("/{copro}/coproprietaires/{cid}")
async def coproprietaire_modifier(request: Request, copro: str, cid: str):
    exiger(request, copro)
    f = await request.form()
    try:
        A.fiche_edition.modifier_coproprietaire(A.DOSSIER_DATA, copro, A.fiche_de_base(copro), cid,
                                                _saisie_formulaire(f), aujourdhui(request), f.get("motif") or "")
    except A.fiche_edition.FicheInvalide as e:
        return retour(f"/app/{copro}/coproprietaires/{cid}", str(e), request)
    return retour(f"/app/{copro}/coproprietaires/{cid}", "Fiche mise à jour.", request)


# --------------------------------------------------------------------------- #
# Travaux : dossiers et devis
# --------------------------------------------------------------------------- #
QUI_DECIDE = {"assemblee_generale": "L'assemblée générale", "conseil_syndical": "Le conseil syndical",
              "syndic": "Le syndic", "syndic_urgence": "Le syndic (urgence)", "a_determiner": "À déterminer"}


def _fourchette(comp) -> tuple | None:
    montants = [d["montant_ttc"] for d in comp["devis"] if not d["expire"]] or [d["montant_ttc"] for d in comp["devis"]]
    return (min(montants), max(montants)) if montants else None


@routeur.get("/{copro}/travaux", response_class=HTMLResponse)
def travaux_page(request: Request, copro: str):
    exiger(request, copro)
    jour = aujourdhui(request)
    fiche = A.fiche_de(copro)
    dossiers = []
    for x in reversed(A.travaux.lister_dossiers(A.DOSSIER_DATA, copro)):
        d = A.travaux.charger_dossier(A.travaux.dossier_dir(A.DOSSIER_DATA, copro, x["id"]))
        synth = A.travaux.synthese(fiche, d, jour)
        dossiers.append({**x, "fourchette": _fourchette(synth["comparatif"]),
                         "qui": QUI_DECIDE.get(synth["aiguillage"]["circuit"], ""),
                         "nb_alertes": len(synth["comparatif"]["alertes"]), "plan_ligne": d.get("plan_ligne")})
    return page(request, "travaux.html", copro, dossiers=dossiers, natures=A.travaux.NATURES,
                cles=fiche["cles_repartition"], a_un_plan=bool(A.plan_travaux.plan_de(fiche)))


@routeur.post("/{copro}/travaux")
def travaux_creer(request: Request, copro: str, titre: str = Form(...), description: str = Form(""),
                  nature: str = Form("reparation"), cle: str = Form("generales"), urgence: bool = Form(False)):
    exiger(request, copro)
    try:
        d = A.travaux.creer_dossier(A.DOSSIER_DATA, copro, A.fiche_de(copro), titre[:120], description[:4000],
                                    nature, urgence, cle, aujourdhui(request))
    except A.travaux.DossierInvalide as e:
        return retour(f"/app/{copro}/travaux", f"Dossier non créé : {e}", request)
    return retour(f"/app/{copro}/travaux/{d['id']}", "Dossier ouvert. Ajoutez les devis au fur et à mesure.", request)


def _dossier(copro: str, dossier_id: str) -> dict:
    chemin = A.travaux.dossier_dir(A.DOSSIER_DATA, copro, dossier_id)
    if "/" in dossier_id or ".." in dossier_id or not (chemin / "dossier.yaml").is_file():
        raise HTTPException(404, "Dossier de travaux introuvable")
    return A.travaux.charger_dossier(chemin)


@routeur.get("/{copro}/travaux/{dossier_id}", response_class=HTMLResponse)
def travaux_dossier(request: Request, copro: str, dossier_id: str):
    exiger(request, copro)
    jour = aujourdhui(request)
    fiche = A.fiche_de(copro)
    synth = A.travaux.synthese(fiche, _dossier(copro, dossier_id), jour)
    comp = synth["comparatif"]
    # Les devis dans leur ordre d'arrivée : l'interface ne classe ni ne met en avant aucun devis
    devis = sorted(comp["devis"], key=lambda x: int(x["id"][1:]))
    for x in devis:
        alertes = (x.get("verification") or {}).get("alertes") or []
        x["verif"] = (None if not x.get("verification") else
                      f"{len(alertes)} point{'s' if len(alertes) > 1 else ''} à regarder" if alertes else "Vérifiée")
    ordre = [x["id"] for x in devis]
    fourchette = _fourchette(comp)
    ecart_plan = None
    if synth["dossier"].get("estimation_plan") and fourchette:   # rapportée à l'estimation, sans désigner de devis
        est = Decimal(synth["dossier"]["estimation_plan"])
        ecart_plan = [((m - est) / est * 100).quantize(Decimal("1")) for m in fourchette]
    return page(request, "travaux_dossier.html", copro, onglet="travaux", d=synth["dossier"], comp=comp,
                devis=devis, ordre=ordre, aig=synth["aiguillage"], fourchette=fourchette, ecart_plan=ecart_plan,
                qui=QUI_DECIDE.get(synth["aiguillage"]["circuit"], ""), natures=A.travaux.NATURES)


@routeur.post("/{copro}/travaux/{dossier_id}/devis")
async def travaux_devis(request: Request, copro: str, dossier_id: str, entreprise: str = Form(...),
                        montant_ht: str = Form(...), taux_tva: str = Form("10"), delai_jours: str = Form(""),
                        valide_jusqu_au: str = Form(""), remarques: str = Form(""),
                        fichier: UploadFile | None = File(None)):
    exiger(request, copro)
    d = _dossier(copro, dossier_id)
    pdf = None
    if fichier is not None and fichier.filename:
        pdf = await fichier.read(A.travaux.TAILLE_MAX_PDF + 1)
    try:
        validite = date.fromisoformat(valide_jusqu_au) if valide_jusqu_au else None
        delai = int(delai_jours) if delai_jours.strip() else None
        x = A.travaux.ajouter_devis(A.DOSSIER_DATA, copro, d, entreprise[:120], montant_ht, taux_tva, delai,
                                    validite, remarques[:2000], pdf, aujourdhui(request))
    except (A.travaux.DossierInvalide, ValueError) as e:
        return retour(f"/app/{copro}/travaux/{dossier_id}#ajouter", f"Devis non ajouté : {e}", request)
    return retour(f"/app/{copro}/travaux/{dossier_id}", f"Devis {x['id']} de {x['entreprise']} ajouté.", request)


# --------------------------------------------------------------------------- #
# Plan pluriannuel de travaux
# --------------------------------------------------------------------------- #
def _graphique(proj) -> dict:
    """Les barres du graphique : par année, la part prise sur le fonds et l'appel en plus."""
    annees = proj["annees"]
    haut = max([a["montant_travaux"] for a in annees] + [Decimal(1)])
    barres = []
    for a in annees:
        barres.append({"annee": a["annee"], "travaux": a["montant_travaux"], "fonds": a["pris_sur_fonds"],
                       "appel": a["appel_complementaire"], "solde": a["solde_fin"],
                       "h_fonds": float(a["pris_sur_fonds"] / haut * 100),
                       "h_appel": float(a["appel_complementaire"] / haut * 100)})
    return {"barres": barres, "haut": haut}


def _simulation(fiche, suivi, cotisation, indexation) -> dict:
    proj = A.plan_travaux.projection(fiche, suivi, cotisation, indexation)
    lissage = A.plan_travaux.cotisation_lissee(fiche, suivi, indexation)
    cmin = A.plan_travaux.cotisation_minimale(fiche)
    return {"proj": proj, "lissage": lissage, "cmin": cmin, "graphique": _graphique(proj),
            "en_bref": A.plan_travaux.en_bref(fiche, proj, lissage, cmin),
            "appels": proj["totaux"]["appels_complementaires"]}


def _decimal(texte: str | None, defaut=None):
    if texte is None or not str(texte).strip():
        return defaut
    try:
        v = Decimal(str(texte).replace(",", ".").replace(" ", "").replace(" ", ""))
    except Exception:
        return defaut
    return v if v >= 0 else defaut


@routeur.get("/{copro}/plan", response_class=HTMLResponse)
def plan_page(request: Request, copro: str):
    exiger(request, copro)
    fiche = A.fiche_de(copro)
    if not A.plan_travaux.plan_de(fiche):
        return page(request, "plan.html", copro, plan=None)
    erreurs = A.plan_travaux.valider_plan(fiche)
    if erreurs:
        return page(request, "plan.html", copro, plan=None, erreurs=erreurs)
    suivi = A.plan_travaux.charger_suivi(A.DOSSIER_DATA, copro)
    sim = _simulation(fiche, suivi, None, 0)
    return page(request, "plan.html", copro, plan=A.plan_travaux.plan_de(fiche),
                lignes=A.plan_travaux.lignes(fiche, suivi), statuts=A.plan_travaux.STATUTS,
                conformite=A.plan_travaux.conformite(fiche, aujourdhui(request), suivi),
                sim=sim, cotisation=sim["proj"]["cotisation"], indexation=0)


@routeur.get("/{copro}/plan/simulation", response_class=HTMLResponse)
def plan_simulation(request: Request, copro: str, cotisation: str = "", indexation: str = ""):
    exiger(request, copro)
    fiche = A.fiche_de(copro)
    if not A.plan_travaux.plan_de(fiche):
        raise HTTPException(404, "Pas de plan de travaux")
    suivi = A.plan_travaux.charger_suivi(A.DOSSIER_DATA, copro)
    idx = min(_decimal(indexation, Decimal(0)), Decimal(20))
    sim = _simulation(fiche, suivi, _decimal(cotisation), idx)
    return templates.TemplateResponse(request, "_plan_simulation.html", {"copro": copro, "sim": sim,
                                      "indexation": idx})


@routeur.post("/{copro}/plan/lignes/{ligne}/dossier")
def plan_ouvrir_dossier(request: Request, copro: str, ligne: str):
    exiger(request, copro)
    try:
        d = A.plan_travaux.ouvrir_dossier(A.DOSSIER_DATA, copro, A.fiche_de(copro), ligne, aujourdhui(request))
    except (A.plan_travaux.PlanInvalide, A.travaux.DossierInvalide) as e:
        return retour(f"/app/{copro}/plan#lignes", f"Dossier non ouvert : {e}", request)
    return retour(f"/app/{copro}/travaux/{d['id']}", "Dossier ouvert depuis le plan de travaux : les devis seront "
                  "comparés à son estimation.", request)


@routeur.post("/{copro}/plan/lignes/{ligne}")
def plan_suivre_ligne(request: Request, copro: str, ligne: str, statut: str = Form(...), annee: str = Form(""),
                      montant_reel: str = Form(""), note: str = Form("")):
    exiger(request, copro)
    try:
        A.plan_travaux.mettre_a_jour_ligne(A.DOSSIER_DATA, copro, A.fiche_de(copro), ligne, statut,
                                           int(annee) if annee.strip() else None, _decimal(montant_reel),
                                           note[:500], aujourdhui(request))
    except (A.plan_travaux.PlanInvalide, ValueError) as e:
        return retour(f"/app/{copro}/plan#lignes", f"Ligne non mise à jour : {e}", request)
    return retour(f"/app/{copro}/plan#lignes", f"Ligne {ligne} mise à jour.", request)


# --------------------------------------------------------------------------- #
# Règlement de copropriété en clair
# --------------------------------------------------------------------------- #
@routeur.get("/{copro}/reglement", response_class=HTMLResponse)
def reglement_page(request: Request, copro: str):
    exiger(request, copro)
    r = A.reglement.charger(A.DOSSIER_DATA, copro)
    textes = {k: A.reglement.en_texte(v) for k, v in (r or {}).get("themes", {}).items()}
    return page(request, "reglement.html", copro, onglet="documents", r=r, themes=A.reglement.THEMES, textes=textes,
                ia=bool(os.getenv("MISTRAL_API_KEY")), si_non_respect=A.reglement.SI_NON_RESPECT,
                points=(r or {}).get("points_a_verifier", []), lien=A.lien_reglement(copro),
                partage=A.reglement.reglages(A.DOSSIER_DATA, copro))


@routeur.post("/{copro}/reglement/partage")
def reglement_partage(request: Request, copro: str, action: str = Form(...), integral: str = Form("")):
    exiger(request, copro)
    try:
        A.reglement.partager(A.DOSSIER_DATA, copro, action != "couper", renouveler=action == "renouveler",
                             integral=integral == "1" if action != "couper" else None)
    except A.reglement.ReglementInvalide as e:
        return retour(f"/app/{copro}/reglement#partage", str(e), request)
    msg = {"couper": "Partage coupé : l'ancien lien ne fonctionne plus.",
           "renouveler": "Nouveau lien créé : l'ancien ne fonctionne plus.",
           "reglages": "Réglages du partage enregistrés."}.get(action, "Lien de consultation créé.")
    return retour(f"/app/{copro}/reglement#partage", msg, request)


@routeur.post("/{copro}/reglement/import")
async def reglement_import(request: Request, copro: str, fichier: UploadFile = File(...)):
    exiger(request, copro)
    try:
        r = A.reglement.importer(A.DOSSIER_DATA, copro, await fichier.read(A.reglement.TAILLE_MAX_PDF + 1),
                                 fichier.filename or "reglement.pdf", aujourdhui(request))
    except A.reglement.ReglementInvalide as e:
        return retour(f"/app/{copro}/reglement", f"Règlement non importé : {e}", request)
    return retour(f"/app/{copro}/reglement", f"{len(r['articles'])} articles trouvés. Lancez la rédaction de la "
                  "version en clair.", request)


@routeur.post("/{copro}/reglement/redaction")
def reglement_redaction(request: Request, copro: str):
    exiger(request, copro)
    r = A.reglement.charger(A.DOSSIER_DATA, copro)
    if not r:
        return retour(f"/app/{copro}/reglement", "Importez d'abord le règlement.", request)
    try:
        r = A.reglement.rediger(A.DOSSIER_DATA, copro, r)
    except A.resume_ia.IAIndisponible as e:
        return retour(f"/app/{copro}/reglement", f"Rédaction impossible : {e}", request)
    n = sum(len(v) for v in r["themes"].values())
    return retour(f"/app/{copro}/reglement", f"{n} règles rédigées et vérifiées contre le texte. Relisez chaque "
                  "thème avant de valider.", request)


@routeur.post("/{copro}/reglement")
async def reglement_enregistrer(request: Request, copro: str):
    exiger(request, copro)
    form = await request.form()
    r = A.reglement.charger(A.DOSSIER_DATA, copro)
    if not r:
        raise HTTPException(404)
    try:
        A.reglement.modifier(A.DOSSIER_DATA, copro, r, {k: str(form.get(f"t_{k}", "")) for k in A.reglement.THEMES
                                                         if f"t_{k}" in form})
        if form.get("action") == "valider":
            A.reglement.valider(A.DOSSIER_DATA, copro, r, aujourdhui(request))
    except A.reglement.ReglementInvalide as e:
        return retour(f"/app/{copro}/reglement", f"Non enregistré : {e}", request)
    return retour(f"/app/{copro}/reglement", "Version validée : elle rejoint les packs nouvel arrivant."
                  if form.get("action") == "valider" else "Enregistré.", request)


# --------------------------------------------------------------------------- #
# Documents
# --------------------------------------------------------------------------- #
@routeur.post("/{copro}/documents/affiche")
async def documents_reglages_affiche(request: Request, copro: str):
    exiger(request, copro)
    f = await request.form()
    try:
        A.affiche_hall.enregistrer(A.DOSSIER_DATA, copro,
                                   {cle: f.getlist(cle) for cle, _ in A.affiche_hall.COLLECTES}, f.getlist("menage"),
                                   str(f.get("consigne_bacs", "")), str(f.get("encombrants", "")),
                                   [str(x) for x in f.getlist("regles")] if f.get("regles_envoyees") else None)
    except A.affiche_hall.ReglagesInvalides as e:
        return retour(f"/app/{copro}/documents?sujet=hall#sujet", f"Réglages non enregistrés : {e}", request)
    return retour(f"/app/{copro}/documents?sujet=hall#sujet", "Réglages enregistrés : ils figurent sur la "
                  "prochaine affiche imprimée.", request)


SUJETS_DOCUMENTS = {
    "hall": ("campaign", "Afficher dans le hall", "Affiches pour les parties communes"),
    "copropriete": ("description", "Présenter la copropriété", "Fiche synthétique, plan de travaux, bulletin de santé"),
    "reglement": ("gavel", "Le règlement en clair", "Le règlement rangé par thèmes, en langage courant"),
    "arrivant": ("key", "Accueillir un nouvel arrivant", "Pack de bienvenue, pour un propriétaire ou un locataire"),
    "vente": ("sell", "Une vente", "Dossier pour le notaire, état daté, suivi"),
    "meubles": ("luggage", "Meublés de tourisme", "Déclarations reçues et information des copropriétaires"),
    "syndic": ("swap_horiz", "Changer de syndic", "Toutes les données, dans des formats ouverts"),
}


@routeur.get("/{copro}/documents", response_class=HTMLResponse)
def documents_page(request: Request, copro: str, sujet: str | None = None):
    exiger(request, copro)
    jour = aujourdhui(request)
    fiche = A.fiche_de(copro)
    reg = A.meubles_tourisme.charger(A.DOSSIER_DATA, copro)
    par_proprio = {}
    for l in fiche["lots"]:
        par_proprio.setdefault(l["proprietaire"], []).append(l)
    noms = {c["id"]: c["nom"] for c in fiche["coproprietaires"]}
    groupes = [{"nom": noms[cid], "lots": sorted(ls, key=lambda l: l["numero"])}
               for cid, ls in sorted(par_proprio.items(), key=lambda x: noms[x[0]])]
    logements = [l for l in fiche["lots"] if l["type"] not in ("cave", "parking")]
    reglement = A.reglement.charger(A.DOSSIER_DATA, copro)
    a_faire = []                                # ce qui attend le syndic sur cette page, en tête
    if reglement and not reglement.get("valide_le"):
        a_faire.append({"sujet": "reglement", "texte": "Relire et valider la version en clair du règlement"})
    attente = [d for d in reg if not d.get("inscrite_ag") and not d.get("fin_le")]
    if attente:
        a_faire.append({"sujet": "meubles", "texte": f"{len(attente)} déclaration{'s' if len(attente) > 1 else ''} de "
                        "meublé de tourisme à présenter à la prochaine AG"})
    return page(request, "documents.html", copro, groupes=groupes, logements=logements, reglement=reglement,
                telechargement=request.session.pop("telechargement", None),
                mt=reg, mt_actives=len(A.meubles_tourisme.actives(reg, jour)),
                eligibilite=A.meubles_tourisme.eligibilite(fiche), a_faire_docs=a_faire,
                affiche=(aff := A.affiche_hall.reglages(A.DOSSIER_DATA, copro)), collectes=A.affiche_hall.COLLECTES,
                jours_semaine=A.affiche_hall.JOURS,
                regles_dispo=A.affiche_hall.regles_disponibles(reglement),
                regles_cochees=[x["cle"] for x in A.affiche_hall.regles_choisies(reglement, aff)],
                max_regles=A.affiche_hall.MAX_REGLES, themes_reglement=A.reglement.THEMES,
                sujets=SUJETS_DOCUMENTS, sujet=sujet if sujet in SUJETS_DOCUMENTS else None)


@routeur.post("/{copro}/documents/vente")
def documents_vente(request: Request, copro: str, lots: list[int] = Form(...)):
    exiger(request, copro)
    try:
        fiche = A.fiche_de(copro)
        comptes = A.comptes_vendeur_complets(fiche, copro, lots, aujourdhui(request))
        r = A.vente.generer_dossier(fiche, lots, A.DOSSIER_SORTIE / copro / "ventes", A.DOSSIER_DATA,
                                    copro, comptes, False, aujourdhui(request))
    except A.vente.VenteInvalide as e:
        return retour(f"/app/{copro}/documents?sujet=vente#sujet", f"Dossier non créé : {e}", request)
    request.session["telechargement"] = f"/copros/{copro}/ventes/{r['id']}.zip"
    a_completer = len(r["a_completer"])
    return retour(f"/app/{copro}/documents?sujet=vente#sujet", "Dossier de vente prêt"
                  + (f", {a_completer} rubrique(s) à compléter d'après vos comptes." if a_completer else "."), request)


# --------------------------------------------------------------------------- #
# Obligations de l'immeuble
# --------------------------------------------------------------------------- #
@routeur.get("/{copro}/obligations", response_class=HTMLResponse)
def obligations_page(request: Request, copro: str, erreur: str | None = None):
    exiger(request, copro)
    jour = aujourdhui(request)
    fiche = A.fiche_de(copro)
    liste = A.obligations_de(copro, fiche, jour)
    return page(request, "obligations.html", copro, onglet="obligations", liste=liste,
                resolutions={r["obligation"]: r for r in A.obligations.resolutions(liste)},
                resume=A.obligations.resume(liste), jour=jour, erreur=erreur,
                journal=list(reversed(A.obligations.journal(A.DOSSIER_DATA, copro)))[:10],
                titres={o["id"]: o["titre"] for o in A.obligations.CATALOGUE})


@routeur.post("/{copro}/obligations/{oid}")
def obligations_declarer(request: Request, copro: str, oid: str, action: str = Form(...), fait_le: str = Form(""),
                         motif: str = Form(""), note: str = Form("")):
    exiger(request, copro)
    try:
        A.obligations.declarer(A.DOSSIER_DATA, copro, oid, aujourdhui(request),
                               fait_le=fait_le if action == "fait" else None,
                               non_concerne=motif if action == "non_concerne" else None, note=note)
    except A.obligations.DeclarationInvalide as e:
        return obligations_page(request, copro, erreur=str(e))
    return retour(f"/app/{copro}/obligations#{oid}", "Déclaration enregistrée, avec sa date.", request)


# --------------------------------------------------------------------------- #
# Plan de relève
# --------------------------------------------------------------------------- #
@routeur.get("/{copro}/releve", response_class=HTMLResponse)
def releve_page(request: Request, copro: str, erreur: str | None = None, form: dict | None = None):
    exiger(request, copro)
    jour = aujourdhui(request)
    fiche = A.fiche_de(copro)
    r = A.releve.charger(A.DOSSIER_DATA, copro)
    etat = A.releve.etat(fiche, r, jour)
    noms = {c["id"]: c["nom"] for c in fiche["coproprietaires"]}
    cs = fiche["gouvernance"].get("conseil_syndical") or []
    candidats = [{"id": c["id"], "nom": c["nom"], "cs": c["id"] in cs} for c in A.fiche_copro.actuels(fiche)
                 if c["id"] != fiche["gouvernance"]["syndic"]["coproprietaire_id"]]
    candidats.sort(key=lambda c: (not c["cs"], c["nom"]))
    f = form or {}
    for i, sp in enumerate(r["suppleants"], 1):
        f.setdefault(f"suppleant{i}", sp["id"]); f.setdefault(f"role{i}", sp["role"]); f.setdefault(f"accord{i}", sp["accord_le"])
    return page(request, "releve.html", copro, onglet="documents", r=r, etat=etat,
                prets=sum(1 for x in etat if x["ok"]), cooperatif=A.releve.cooperatif(fiche),
                candidats=candidats, roles=A.releve.ROLES, f=f, erreur=erreur, lien=A.lien_releve(copro),
                noms=noms, telechargements=list(reversed(r["telechargements"]))[:8],
                acces_dossier=A.releve.acces_dossier(fiche, r))


@routeur.post("/{copro}/releve")
async def releve_enregistrer(request: Request, copro: str):
    exiger(request, copro)
    form = {k: str(v) for k, v in (await request.form()).items()}
    try:
        A.releve.enregistrer(A.DOSSIER_DATA, copro, A.fiche_de(copro), form, aujourdhui(request))
    except A.releve.ReleveInvalide as e:
        return releve_page(request, copro, erreur=str(e), form=form)
    return retour(f"/app/{copro}/releve", "Suppléants enregistrés.", request)


@routeur.post("/{copro}/releve/partage")
def releve_partage(request: Request, copro: str, action: str = Form(...)):
    exiger(request, copro)
    try:
        A.releve.partager(A.DOSSIER_DATA, copro, action != "couper", renouveler=action == "renouveler")
    except A.releve.ReleveInvalide as e:
        return retour(f"/app/{copro}/releve", str(e), request)
    return retour(f"/app/{copro}/releve#lien", {"couper": "Lien coupé : l'ancien ne fonctionne plus.",
                                                "renouveler": "Nouveau lien créé : l'ancien ne fonctionne plus."}
                  .get(action, "Lien du suppléant créé. Envoyez-le-lui."), request)


@routeur.get("/{copro}/releve/convocation.pdf")
def releve_convocation_syndic(request: Request, copro: str):
    exiger(request, copro)
    return FileResponse(A.convocation_releve(copro, aujourdhui(request)), media_type="application/pdf",
                        filename="projet_convocation.pdf")


@routeur.get("/{copro}/releve/dossier.zip")
def releve_dossier_syndic(request: Request, copro: str):
    exiger(request, copro)
    chemin = A.dossier_releve(copro, aujourdhui(request))
    A.releve.noter_telechargement(A.DOSSIER_DATA, copro, "dossier", "syndic")
    return FileResponse(chemin, media_type="application/zip", filename=chemin.name)


@routeur.get("/{copro}/transmission", response_class=HTMLResponse)
def transmission_page(request: Request, copro: str, erreur: str | None = None, form: dict | None = None):
    exiger(request, copro)
    fiche = A.fiche_de(copro)
    base = A.DOSSIER_SORTIE / copro / "transmission"
    precedents = []
    for f in sorted(base.glob("*/transmission.json"), reverse=True):
        r = json.loads(f.read_text(encoding="utf-8"))
        precedents.append({**r, "dossier": f.parent.name})
    cs = (fiche.get("appels_de_fonds") or {}).get("compte_separe") or {}
    return page(request, "transmission.html", copro, onglet="documents", precedents=precedents, erreur=erreur, f=form or {},
                compte=cs, fonds_travaux=fiche.get("fonds_travaux") or {})


@routeur.post("/{copro}/transmission")
async def transmission_creer(request: Request, copro: str):
    exiger(request, copro)
    exiger_confirmation(request)
    form = {k: v for k, v in (await request.form()).items() if isinstance(v, str)}
    try:
        r = A.preparer_transmission(copro, form, aujourdhui(request))
    except A.transmission.TransmissionInvalide as e:
        return transmission_page(request, copro, erreur=str(e), form=form)
    return retour(f"/app/{copro}/transmission", f"Dossier de transfert prêt ({r['fichiers_archives']} fichiers "
                  "d'archives).", request)


@routeur.get("/{copro}/transmission/{dossier}/{nom}.zip")
def transmission_zip(request: Request, copro: str, dossier: str, nom: str):
    exiger(request, copro)
    exiger_confirmation(request)
    if not re.fullmatch(r"\d{8}", dossier) or not re.fullmatch(r"dossier_transfert_[a-z0-9_-]+_\d{8}", nom):
        raise HTTPException(404)
    chemin = A.DOSSIER_SORTIE / copro / "transmission" / dossier / f"{nom}.zip"
    if not chemin.is_file():
        raise HTTPException(404)
    return FileResponse(chemin, media_type="application/zip", filename=chemin.name)


@routeur.post("/{copro}/documents/meubles-tourisme")
def documents_mt(request: Request, copro: str, lot: int = Form(...), recue_le: date = Form(...),
                 residence_principale: str = Form("")):
    exiger(request, copro)
    try:
        A.meubles_tourisme.enregistrer(A.fiche_de(copro), A.DOSSIER_DATA, copro, lot, recue_le, "proprietaire",
                                       {"oui": True, "non": False}.get(residence_principale))
    except A.meubles_tourisme.DeclarationInvalide as e:
        return retour(f"/app/{copro}/documents?sujet=meubles#sujet", f"Déclaration refusée : {e}", request)
    return retour(f"/app/{copro}/documents?sujet=meubles#sujet", "Déclaration enregistrée. Le point d'information sera ajouté "
                  "à la prochaine AG que vous préparerez.", request)


# --------------------------------------------------------------------------- #
# Signalements des copropriétaires
# --------------------------------------------------------------------------- #
SID = re.compile(r"^S\d{14}[0-9a-f]{4}$")


def _sid(sid: str) -> str:
    if not SID.match(sid):
        raise HTTPException(404, "Signalement inconnu")
    return sid


@routeur.get("/{copro}/signalements", response_class=HTMLResponse)
def signalements_page(request: Request, copro: str, tous: int = 0):
    exiger(request, copro)
    S = A.signalements
    fiche = A.fiche_de(copro)
    donnees = S.charger(A.DOSSIER_DATA, copro)
    liste = [x for x in donnees["signalements"] if tous or x["statut"] in S.OUVERTS]
    rang = {"recu": 0, "en_cours": 1}
    liste.sort(key=lambda x: (rang.get(x["statut"], 2), x["niveau"] != "urgent"))   # stable : plus récents d'abord
    for x in liste:
        x["limite_assurance"] = S.limite_declaration(fiche, x)
    return page(request, "signalements.html", copro, liste=liste, tous=tous, lien=A.lien_signalement(copro),
                categories=S.CATEGORIES, statuts=S.STATUTS, niveaux=S.NIVEAUX,
                nb_fermes=sum(1 for x in donnees["signalements"] if x["statut"] not in S.OUVERTS),
                astreintes=S.astreintes(fiche))


@routeur.get("/{copro}/signalements/affiche.pdf")
def signalements_affiche(request: Request, copro: str):
    exiger(request, copro)
    # Au moins un meublé de tourisme déclaré : l'affiche est aussi en anglais, pour les voyageurs
    meubles = A.meubles_tourisme.actives(A.meubles_tourisme.charger(A.DOSSIER_DATA, copro), aujourdhui(request))
    pdf = A.signalements.affiche(A.fiche_de(copro), A.lien_signalement(copro), anglais=bool(meubles))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="affiche_signalements_{copro}.pdf"',
                             "Cache-Control": "no-store"})


@routeur.post("/{copro}/signalements/lien")
def signalements_nouveau_lien(request: Request, copro: str):
    exiger(request, copro)
    A.signalements.jeton(A.DOSSIER_DATA, copro, renouveler=True)
    return retour(f"/app/{copro}/signalements#lien", "Nouveau lien créé : l'ancien ne fonctionne plus. Imprimez la nouvelle "
                  "affiche et remplacez celle du hall.", request)


@routeur.post("/{copro}/signalements/{sid}")
def signalements_maj(request: Request, copro: str, sid: str, statut: str = Form(...), note_publique: str = Form("")):
    exiger(request, copro)
    try:
        A.signalements.mettre_a_jour(A.DOSSIER_DATA, copro, _sid(sid), statut, note_publique)
    except KeyError:
        raise HTTPException(404, "Signalement inconnu")
    except A.signalements.SignalementInvalide as e:
        return retour(f"/app/{copro}/signalements#{sid}", str(e), request)
    return retour(f"/app/{copro}/signalements#{sid}", "Signalement mis à jour.", request)


@routeur.post("/{copro}/signalements/{sid}/assurance")
def signalements_assurance(request: Request, copro: str, sid: str):
    exiger(request, copro)
    try:
        A.signalements.marquer_declare(A.DOSSIER_DATA, copro, _sid(sid))
    except StopIteration:
        raise HTTPException(404, "Signalement inconnu")
    return retour(f"/app/{copro}/signalements#{sid}", "Déclaration à l'assurance notée.", request)


@routeur.get("/{copro}/signalements/{sid}/photo.jpg")
def signalements_photo(request: Request, copro: str, sid: str):
    exiger(request, copro)
    chemin = A.signalements.chemin_photo(A.DOSSIER_DATA, copro, _sid(sid))
    if chemin is None:
        raise HTTPException(404, "Pas de photo")
    return FileResponse(chemin, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


# --------------------------------------------------------------------------- #
# Comptabilité en partie double
# --------------------------------------------------------------------------- #
COMPTE = re.compile(r"^\d{2,4}(\.[A-Z0-9-]{1,30})?$")


def _montant(texte: str | None) -> Decimal | None:
    """Un montant saisi à la française, signe compris : « -1 234,50 » ; vide = None."""
    if texte is None or not str(texte).strip():
        return None
    t = str(texte).replace(" ", "").replace(" ", "").replace(" ", "").replace("€", "").replace(",", ".")
    try:
        return Decimal(t)
    except Exception:
        raise A.compta.ComptaInvalide(f"Montant illisible : « {texte} »")


def _comptes_charge() -> list[tuple[str, str]]:
    return [(c, l) for c, l in A.compta.PLAN.items() if c.startswith("6")]


def _balance_groupee(bal: dict) -> list[dict]:
    """La balance par classe, chaque compte avec ses comptes auxiliaires (4501.CP03…) repliés dessous."""
    C = A.compta
    comptes: dict[str, dict] = {}
    for c, v in bal.items():
        racine = c.split(".")[0]
        g = comptes.setdefault(racine, {"compte": racine, "libelle": C.libelle_compte(racine), "debit": C.ZERO,
                                        "credit": C.ZERO, "aux": []})
        g["debit"] += v["debit"]
        g["credit"] += v["credit"]
        if "." in c:
            g["aux"].append({"compte": c, **v, "libelle": c.split(".", 1)[1]})
    classes: dict[str, dict] = {}
    for racine in sorted(comptes):
        g = comptes[racine]
        g["solde"] = g["debit"] - g["credit"]
        cl = classes.setdefault(racine[0], {"classe": racine[0], "libelle": C.CLASSES.get(racine[0], ""), "comptes": []})
        cl["comptes"].append(g)
    return list(classes.values())


def _noms_aux(fiche: dict) -> dict:
    """4501.CP03 -> « 4501 · Mme Rossi » : les comptes des copropriétaires par leur nom."""
    return {c["id"]: c["nom"] for c in fiche["coproprietaires"]}


@routeur.get("/{copro}/comptes", response_class=HTMLResponse)
def comptes_page(request: Request, copro: str, vue: str | None = None):
    exiger(request, copro)
    C = A.compta
    jour = aujourdhui(request)
    fiche = A.fiche_de(copro)
    st = C.charger(A.DOSSIER_DATA, copro)
    e = C.etat(fiche, A.DOSSIER_SORTIE, A.DOSSIER_DATA, copro, jour)
    reglees = {a.get("facture") for a in st["depenses"].values() if a.get("facture")}
    a_affecter, recettes = [], []
    for x in e["journal"]:
        if x["source"] != "attente":
            continue
        banque = next(l for l in x["lignes"] if l["compte"] == "512")
        ligne = {"id": x["piece"], "date": x["date"], "libelle": x["libelle"], "montant": banque["debit"] - banque["credit"]}
        (a_affecter if ligne["montant"] < 0 else recettes).append(ligne)
    bal = e["balance"]
    total_d = sum((v["debit"] for v in bal.values()), C.ZERO)
    total_c = sum((v["credit"] for v in bal.values()), C.ZERO)
    factures = sorted(st["factures"], key=lambda f: f["date"], reverse=True)
    for f in factures:
        f["reglee"] = f["id"] in reglees
    noms = _noms_aux(fiche)
    for cl in (classes := _balance_groupee(bal)):
        for g in cl["comptes"]:
            for a in g["aux"]:
                a["libelle"] = noms.get(a["libelle"], a["libelle"].replace("-", " ").title())
    controles = [{**c, "detail": re.sub(r"-?\d+\.\d{2}", lambda m: euros(m.group()), c["detail"])}
                 for c in e["controles"]]
    return page(request, "comptes.html", copro, e=e, controles=controles, ouverture=st["ouverture"],
                factures=factures, a_affecter=a_affecter, recettes=recettes, classes=classes,
                total_debit=total_d, total_credit=total_c, comptes_charge=_comptes_charge(),
                factures_ouvertes=[f for f in factures if not f["reglee"]],
                cles=A.fiche_de(copro)["cles_repartition"],
                operations_votees=[o for o in st["operations_votees"] if not o.get("cloturee_le")],
                coproprietaires=sorted(fiche["coproprietaires"], key=lambda c: c["nom"]),
                ouverture_ok=st["ouverture"] is not None, tout_ok=all(c["ok"] for c in e["controles"]),
                # Trois onglets : ce qui attend (par défaut), la balance, la reprise des soldes
                vue=vue if vue in ("a-traiter", "balance", "ouverture") else "a-traiter",
                a_traiter=len(a_affecter) + len([f for f in factures if not f["reglee"]]))


@routeur.post("/{copro}/comptes/ouverture")
async def comptes_ouverture(request: Request, copro: str):
    exiger(request, copro)
    fiche = A.fiche_de(copro)
    f = await request.form()
    try:
        jour = date.fromisoformat(str(f.get("date", "")))
    except ValueError:
        return retour(f"/app/{copro}/comptes?vue=ouverture", "Soldes non enregistrés : indiquez la date de reprise.", request)
    try:
        soldes = {c["id"]: _montant(f.get(f"solde_{c['id']}")) or 0 for c in fiche["coproprietaires"]}
        fournisseurs = {}
        for ligne in str(f.get("fournisseurs", "")).splitlines():
            if ligne.strip():
                nom, _, m = ligne.rpartition(";")
                if not nom.strip():
                    raise A.compta.ComptaInvalide(f"Ligne fournisseur illisible : « {ligne.strip()} » (attendu : Nom ; montant)")
                fournisseurs[nom.strip()] = _montant(m) or 0
        A.compta.definir_ouverture(A.DOSSIER_DATA, copro, jour, _montant(f.get("banque")) or 0, soldes,
                                   _montant(f.get("fonds_travaux")) or 0, fournisseurs)
    except A.compta.ComptaInvalide as e:
        return retour(f"/app/{copro}/comptes?vue=ouverture", f"Soldes non enregistrés : {e}", request)
    return retour(f"/app/{copro}/comptes?vue=ouverture", "Soldes d'ouverture enregistrés.", request)


@routeur.post("/{copro}/comptes/factures")
async def comptes_facture(request: Request, copro: str, fournisseur: str = Form(...),
                          jour: date = Form(..., alias="date"), montant: str = Form(...), compte: str = Form(...),
                          libelle: str = Form(""), cle: str = Form(""), operation: str = Form(""),
                          piece: UploadFile | None = File(None)):
    exiger(request, copro)
    C = A.compta
    try:
        st = C.charger(A.DOSSIER_DATA, copro)
        if cle and cle not in A.fiche_de(copro)["cles_repartition"]:
            raise C.ComptaInvalide("Clé de répartition inconnue")
        op = next((o for o in st["operations_votees"] if o["id"] == operation), None)
        if operation and op is None:
            raise C.ComptaInvalide("Opération votée inconnue")
        f = C.ajouter_facture(A.DOSSIER_DATA, copro, fournisseur, jour, _montant(montant) or 0, compte,
                              libelle or C.libelle_compte(compte), cle=(op or {}).get("cle") or cle or None,
                              operation=operation or None)
    except A.compta.ComptaInvalide as e:
        return retour(f"/app/{copro}/comptes?vue=a-traiter#factures", f"Facture non enregistrée : {e}", request)
    suite = ""
    if piece is not None and piece.filename:
        try:
            A.pieces.ajouter(A.DOSSIER_DATA, copro, f"facture:{f['id']}", await piece.read(A.pieces.TAILLE_MAX + 1),
                             piece.filename, aujourdhui(request))
            suite = " Pièce jointe."
        except A.pieces.PieceInvalide as e:
            suite = f" La pièce n'a pas été jointe : {e}"
    return retour(f"/app/{copro}/comptes?vue=a-traiter#factures", f"Facture {f['id']} enregistrée : {euros(f['montant'])} "
                  f"chez {f['fournisseur']}.{suite}", request)


@routeur.get("/{copro}/comptes/pieces", response_class=HTMLResponse)
def comptes_pieces(request: Request, copro: str, exercice: int | None = None):
    exiger(request, copro)
    c = A.comptes_consultables(A.fiche_de(copro), copro, exercice, aujourdhui(request))
    return page(request, "pieces.html", copro, onglet="comptes", c=c, lien=A.lien_comptes(copro))


@routeur.post("/{copro}/comptes/pieces")
async def comptes_pieces_joindre(request: Request, copro: str, cle: str = Form(...), exercice: str = Form(""),
                                 fichier: UploadFile = File(...)):
    exiger(request, copro)
    cible = f"/app/{copro}/comptes/pieces" + (f"?exercice={int(exercice)}" if exercice.isdigit() else "")
    try:
        A.pieces.ajouter(A.DOSSIER_DATA, copro, cle, await fichier.read(A.pieces.TAILLE_MAX + 1),
                         fichier.filename or "piece", aujourdhui(request))
    except A.pieces.PieceInvalide as e:
        return retour(cible, f"Pièce non jointe : {e}", request)
    return retour(cible, "Pièce jointe.", request)


@routeur.post("/{copro}/comptes/pieces/privee")
def comptes_pieces_privee(request: Request, copro: str, cle: str = Form(...), privee: str = Form(...),
                          exercice: str = Form("")):
    exiger(request, copro)
    cible = f"/app/{copro}/comptes/pieces" + (f"?exercice={int(exercice)}" if exercice.isdigit() else "")
    try:
        A.pieces.rendre_privee(A.DOSSIER_DATA, copro, cle, privee == "1")
    except A.pieces.PieceInvalide as e:
        return retour(cible, str(e), request)
    return retour(cible, "Pièce privée : visible sur demande seulement." if privee == "1"
                  else "Pièce visible des copropriétaires.", request)


@routeur.post("/{copro}/comptes/pieces/retirer")
def comptes_pieces_retirer(request: Request, copro: str, cle: str = Form(...), exercice: str = Form("")):
    exiger(request, copro)
    cible = f"/app/{copro}/comptes/pieces" + (f"?exercice={int(exercice)}" if exercice.isdigit() else "")
    try:
        A.pieces.retirer(A.DOSSIER_DATA, copro, cle)
    except A.pieces.PieceInvalide as e:
        return retour(cible, str(e), request)
    return retour(cible, "Pièce retirée.", request)


@routeur.get("/{copro}/comptes/pieces/voir/{cle}")
def comptes_pieces_voir(request: Request, copro: str, cle: str):
    exiger(request, copro)
    f = A.pieces.fichier(A.DOSSIER_DATA, copro, cle)
    if f is None:
        raise HTTPException(404, "Pièce introuvable")
    return FileResponse(f[0], media_type=f[1], headers={"Content-Disposition": "inline", "Cache-Control": "no-store"})


@routeur.post("/{copro}/comptes/pieces/partage")
def comptes_pieces_partage(request: Request, copro: str, action: str = Form(...)):
    exiger(request, copro)
    A.pieces.partager(A.DOSSIER_DATA, copro, action != "couper", renouveler=action == "renouveler")
    msg = {"couper": "Partage coupé : l'ancien lien ne fonctionne plus.",
           "renouveler": "Nouveau lien créé : l'ancien ne fonctionne plus."}.get(action, "Lien de consultation créé.")
    return retour(f"/app/{copro}/comptes/pieces#partage", msg, request)


@routeur.post("/{copro}/comptes/depenses/{op_id}", response_class=HTMLResponse)
def comptes_affecter(request: Request, copro: str, op_id: str, choix: str = Form(...), fournisseur: str = Form("")):
    exiger(request, copro)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", op_id):
        raise HTTPException(404)
    C = A.compta
    try:
        if choix.startswith("facture:"):
            fid = choix.split(":", 1)[1]
            fac = next((f for f in C.charger(A.DOSSIER_DATA, copro)["factures"] if f["id"] == fid), None)
            if fac is None:
                raise C.ComptaInvalide("Facture inconnue")
            C.affecter_depense(A.DOSSIER_DATA, copro, op_id, facture=fid)
            texte = f"Rattaché à la facture {fid} ({fac['fournisseur']})."
        elif choix.startswith("compte:"):
            cpt = choix.split(":", 1)[1]
            C.affecter_depense(A.DOSSIER_DATA, copro, op_id, compte=cpt, fournisseur=fournisseur)
            texte = f"Dépense directe : {cpt} {C.libelle_compte(cpt)}."
        else:
            raise C.ComptaInvalide("Choisissez une facture ou un compte de charge")
    except C.ComptaInvalide as e:
        return HTMLResponse(f'<tr><td colspan="4" class="erreur">{e}</td></tr>')
    return templates.TemplateResponse(request, "_ligne_faite.html", {"texte": texte, "colonnes": 4,
                                                                     "copro": copro, "op_id": op_id})


@routeur.get("/{copro}/comptes/compte/{compte}", response_class=HTMLResponse)
def comptes_grand_livre(request: Request, copro: str, compte: str):
    exiger(request, copro)
    if not COMPTE.match(compte):
        raise HTTPException(404, "Compte inconnu")
    C = A.compta
    fiche = A.fiche_de(copro)
    e = C.etat(fiche, A.DOSSIER_SORTIE, A.DOSSIER_DATA, copro, aujourdhui(request))
    mouvements = C.grand_livre(e["journal"], compte)
    racine, _, aux = compte.partition(".")
    nom = _noms_aux(fiche).get(aux, aux.replace("-", " ").title()) if aux else ""
    return page(request, "grand_livre.html", copro, onglet="comptes", compte=compte,
                libelle=C.libelle_compte(racine) + (f" — {nom}" if nom else ""), mouvements=mouvements,
                solde=mouvements[-1]["solde"] if mouvements else C.ZERO, au=e["au"])


# --------------------------------------------------------------------------- #
# Annexes comptables (à joindre à la convocation de l'AG)
# --------------------------------------------------------------------------- #
def _exercice_clos(fiche: dict, jour: date) -> int:
    """Le dernier exercice clos à cette date (celui dont on présente les comptes)."""
    return jour.year if A.annexes.periode(fiche, jour.year)[1] < jour.isoformat() else jour.year - 1


def _postes_texte(postes: list[dict]) -> str:
    return "\n".join(f"{p['libelle']} ; {p['cle']} ; {str(p['montant']).replace('.', ',')}" for p in postes)


@routeur.get("/{copro}/comptes/annexes", response_class=HTMLResponse)
def comptes_annexes(request: Request, copro: str, exercice: int | None = None):
    exiger(request, copro)
    fiche = A.fiche_de(copro)
    jour = aujourdhui(request)
    N = exercice or _exercice_clos(fiche, jour)
    if not 2000 <= N <= 2100:
        raise HTTPException(404)
    res = A.annexes.calculer(fiche, A.DOSSIER_SORTIE, A.DOSSIER_DATA, copro, N, jour)
    res["controles"] = [{**c, "detail": re.sub(r"-?\d+\.\d{2}", lambda m: euros(m.group()), c["detail"])}
                        for c in res["controles"]]
    budgets = A.compta.budgets(fiche, A.DOSSIER_DATA, copro)
    modele = budgets.get(N + 1) or budgets.get(N) or fiche["budget_previsionnel"]["postes"]
    saisie = {k: _postes_texte(budgets.get(k) or modele) for k in (N, N + 1, N + 2)}
    st = A.compta.charger(A.DOSSIER_DATA, copro)
    return page(request, "annexes.html", copro, onglet="comptes", r=res, N=N, montant=A.annexes.montant,
                saisie=saisie, connus={k: k in budgets for k in (N, N + 1, N + 2)},
                evolution=A.evolution_budget.evolution(fiche, budgets),
                cles=fiche["cles_repartition"], operations=st["operations_votees"])


@routeur.get("/{copro}/comptes/annexes.pdf")
def comptes_annexes_pdf(request: Request, copro: str, exercice: int):
    exiger(request, copro)
    if not 2000 <= exercice <= 2100:
        raise HTTPException(404)
    fiche = A.fiche_de(copro)
    res = A.annexes.calculer(fiche, A.DOSSIER_SORTIE, A.DOSSIER_DATA, copro, exercice, aujourdhui(request))
    with tempfile.TemporaryDirectory() as d:
        pdf = A.annexes.generer_pdf(fiche, res, Path(d) / "annexes.pdf").read_bytes()
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="annexes_comptables_{exercice}_{copro}.pdf"',
                             "Cache-Control": "no-store"})


@routeur.post("/{copro}/comptes/cloture")
def comptes_cloture(request: Request, copro: str, exercice: int = Form(...), approuve_le: date = Form(...)):
    exiger(request, copro)
    cible = f"/app/{copro}/comptes/annexes?exercice={exercice}#cloture"
    try:
        A.compta.cloturer_exercice(A.fiche_de(copro), A.DOSSIER_SORTIE, A.DOSSIER_DATA, copro, exercice, approuve_le,
                                   aujourdhui(request))
    except A.compta.ComptaInvalide as e:
        return retour(cible, f"Exercice {exercice} non clos : {e}", request)
    return retour(cible, f"Exercice {exercice} clos : les charges sont réparties entre les copropriétaires, et "
                  "l'exercice ne reçoit plus de pièce. Pensez à télécharger l'archive.", request)


@routeur.post("/{copro}/comptes/cloture/rouvrir")
def comptes_rouvrir(request: Request, copro: str, exercice: int = Form(...), motif: str = Form("")):
    exiger(request, copro)
    cible = f"/app/{copro}/comptes/annexes?exercice={exercice}#cloture"
    try:
        A.compta.rouvrir_exercice(A.DOSSIER_DATA, copro, exercice, motif, aujourdhui(request))
    except A.compta.ComptaInvalide as e:
        return retour(cible, str(e), request)
    return retour(cible, f"Exercice {exercice} rouvert. La raison est conservée dans l'historique.", request)


@routeur.get("/{copro}/comptes/export.zip")
def comptes_export(request: Request, copro: str, exercice: int):
    exiger(request, copro)
    exiger_confirmation(request)
    if not 2000 <= exercice <= 2100:
        raise HTTPException(404)
    import export_compta
    fiche = A.fiche_de(copro)
    jour = aujourdhui(request)
    res = A.annexes.calculer(fiche, A.DOSSIER_SORTIE, A.DOSSIER_DATA, copro, exercice, jour)
    E = A.compta.journal_complet(fiche, A.DOSSIER_SORTIE, A.DOSSIER_DATA, copro)
    try:
        with tempfile.TemporaryDirectory() as d:
            pdf = A.annexes.generer_pdf(fiche, res, Path(d) / "annexes.pdf").read_bytes()
    except Exception:                          # l'archive reste utile sans les annexes
        pdf = None
    z = export_compta.archive(fiche, E, exercice, res["du"], res["au"], res["controles"], res["cloture"], pdf, jour)
    return Response(z, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="comptes_{exercice}_{copro}.zip"',
                             "Cache-Control": "no-store"})


@routeur.post("/{copro}/comptes/budgets")
def comptes_budget(request: Request, copro: str, exercice: int = Form(...), postes: str = Form(""),
                   retour_exercice: int = Form(...)):
    exiger(request, copro)
    cible = f"/app/{copro}/comptes/annexes?exercice={retour_exercice}#budgets"
    C = A.compta
    cles = A.fiche_de(copro)["cles_repartition"]
    try:
        lignes = []
        for brute in postes.splitlines():
            if not brute.strip():
                continue
            morceaux = [m.strip() for m in brute.split(";")]
            if len(morceaux) != 3 or not morceaux[0]:
                raise C.ComptaInvalide(f"Ligne illisible : « {brute.strip()} » (attendu : Libellé ; clé ; montant)")
            if morceaux[1] not in cles:
                raise C.ComptaInvalide(f"Clé inconnue « {morceaux[1]} » (clés : {', '.join(cles)})")
            m = _montant(morceaux[2])
            if m is None:
                raise C.ComptaInvalide(f"Montant illisible : « {morceaux[2]} »")
            lignes.append({"libelle": morceaux[0], "cle": morceaux[1], "montant": m})
        if not lignes:
            raise C.ComptaInvalide("Le budget n'a aucun poste")
        C.enregistrer_budget(A.DOSSIER_DATA, copro, exercice, lignes)
    except C.ComptaInvalide as e:
        return retour(cible, f"Budget {exercice} non enregistré : {e}", request)
    return retour(cible, f"Budget {exercice} enregistré : {euros(sum(l['montant'] for l in lignes))}.", request)


@routeur.post("/{copro}/comptes/operations")
def comptes_operation(request: Request, copro: str, libelle: str = Form(...), cle: str = Form(...),
                      montant: str = Form(...), vote_le: date = Form(...), a_recevoir: str = Form(""),
                      retour_exercice: int = Form(...)):
    exiger(request, copro)
    cible = f"/app/{copro}/comptes/annexes?exercice={retour_exercice}#travaux"
    C = A.compta
    try:
        if cle not in A.fiche_de(copro)["cles_repartition"]:
            raise C.ComptaInvalide("Clé de répartition inconnue")
        o = C.voter_operation(A.DOSSIER_DATA, copro, libelle, cle, _montant(montant) or 0, vote_le,
                              a_recevoir=_montant(a_recevoir) or 0)
    except C.ComptaInvalide as e:
        return retour(cible, f"Opération non enregistrée : {e}", request)
    return retour(cible, f"{o['libelle']} enregistré ({euros(o['montant_vote'])}). Rattachez-y ses factures.", request)


@routeur.post("/{copro}/comptes/operations/{op_id}/cloture")
def comptes_operation_cloture(request: Request, copro: str, op_id: str, jour: date = Form(..., alias="date"),
                              retour_exercice: int = Form(...)):
    exiger(request, copro)
    cible = f"/app/{copro}/comptes/annexes?exercice={retour_exercice}#travaux"
    try:
        o = A.compta.cloturer_operation(A.DOSSIER_DATA, copro, op_id, jour)
    except A.compta.ComptaInvalide as e:
        return retour(cible, str(e), request)
    return retour(cible, f"{o['libelle']} : clôturé le {jour:%d/%m/%Y}.", request)


# --------------------------------------------------------------------------- #
# Vente d'un lot : état daté, certificat de l'article 20, suivi de la mutation
# --------------------------------------------------------------------------- #
ID_ETAT_DATE = re.compile(r"^\d{8}-lots(-\d{1,4}){1,20}$")


def _groupes_lots(fiche: dict) -> list[dict]:
    par_proprio = {}
    for l in fiche["lots"]:
        par_proprio.setdefault(l["proprietaire"], []).append(l)
    noms = {c["id"]: c["nom"] for c in fiche["coproprietaires"]}
    return [{"id": cid, "nom": noms[cid], "lots": sorted(ls, key=lambda l: l["numero"])}
            for cid, ls in sorted(par_proprio.items(), key=lambda x: noms[x[0]])]


@routeur.get("/{copro}/ventes", response_class=HTMLResponse)
def ventes_page(request: Request, copro: str):
    exiger(request, copro)
    fiche = A.fiche_de(copro)
    jour = aujourdhui(request)
    noms = {c["id"]: c["nom"] for c in fiche["coproprietaires"]}
    ED = A.etat_date
    mutations = list(reversed(ED.charger_mutations(A.DOSSIER_DATA, copro)))
    E = st = bud = None
    if mutations:
        E, st, bud = ED.journal_et_budgets(fiche, A.DOSSIER_SORTIE, A.DOSSIER_DATA, copro)
    ventes = []
    for m in mutations:
        try:
            du = ED.etat_date(fiche, E, st, bud, m["lots"], date.fromisoformat(m["date_acte"]))["du_compte"]
        except ED.EtatDateInvalide:
            du = None                          # comptes non tenus à cette date
        ventes.append(ED.suivi(m, jour, du))
    for v in ventes:
        v["vendeur_nom"] = noms.get(v["vendeur"], v["vendeur"])
    return page(request, "ventes.html", copro, onglet="documents", groupes=_groupes_lots(fiche), ventes=ventes,
                compta_ouverte=A.compta.charger(A.DOSSIER_DATA, copro)["ouverture"] is not None,
                telechargement=request.session.pop("telechargement", None))


@routeur.post("/{copro}/ventes/etat-date")
def ventes_etat_date(request: Request, copro: str, lots: list[int] = Form(...),
                     jour: date | None = Form(None, alias="date"), acquereur: str = Form(""),
                     procedures: str = Form("")):
    exiger(request, copro)
    fiche = A.fiche_de(copro)
    jour = jour or aujourdhui(request)
    E = A.etat_date
    try:
        ed = E.calculer(fiche, A.DOSSIER_SORTIE, A.DOSSIER_DATA, copro, lots, jour, procedures, acquereur)
    except E.EtatDateInvalide as e:
        return retour(f"/app/{copro}/ventes#etat-date", f"État daté non établi : {e}", request)
    vid = f"{jour:%Y%m%d}-lots-{'-'.join(str(l['numero']) for l in ed['lots'])}"
    dossier = A.DOSSIER_SORTIE / copro / "etats-dates" / vid
    dossier.mkdir(parents=True, exist_ok=True)
    f1 = E.generer_etat_date(fiche, ed, dossier / "etat_date.pdf")
    nom2 = "certificat_article_20.pdf" if ed["libre"] else "decompte_sommes_dues.pdf"
    f2 = E.generer_certificat(fiche, ed, dossier / nom2)
    import zipfile
    with zipfile.ZipFile(dossier / f"etat_date_{vid}.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.write(f1, f1.name)
        z.write(f2, f2.name)
    request.session["telechargement"] = f"/app/{copro}/ventes/etat-date/{vid}.zip"
    suite = ("le vendeur est à jour : certificat de l'article 20 joint." if ed["libre"] else
             f"le vendeur doit {euros(ed['du_compte'])} : décompte joint, à transmettre au notaire.")
    return retour(f"/app/{copro}/ventes#etat-date", f"État daté prêt ; {suite}", request)


@routeur.get("/{copro}/ventes/etat-date/{vid}.zip")
def ventes_etat_date_zip(request: Request, copro: str, vid: str):
    exiger(request, copro)
    if not ID_ETAT_DATE.match(vid):
        raise HTTPException(404)
    chemin = A.DOSSIER_SORTIE / copro / "etats-dates" / vid / f"etat_date_{vid}.zip"
    if not chemin.is_file():
        raise HTTPException(404, "État daté introuvable")
    return FileResponse(chemin, media_type="application/zip", filename=chemin.name)


@routeur.post("/{copro}/ventes/mutations")
def ventes_enregistrer(request: Request, copro: str, lots: list[int] = Form(...),
                       date_acte: date = Form(...), acquereur: str = Form(""), notaire: str = Form("")):
    exiger(request, copro)
    try:
        m = A.etat_date.enregistrer_vente(A.DOSSIER_DATA, copro, A.fiche_de(copro), lots, date_acte,
                                          acquereur, notaire)
    except A.etat_date.EtatDateInvalide as e:
        return retour(f"/app/{copro}/ventes#suivi", f"Vente non enregistrée : {e}", request)
    return retour(f"/app/{copro}/ventes#suivi", f"Vente des lots {', '.join(map(str, m['lots']))} enregistrée.", request)


@routeur.post("/{copro}/ventes/mutations/{mid}/avis")
def ventes_avis(request: Request, copro: str, mid: str, recu_le: date = Form(...)):
    exiger(request, copro)
    try:
        m = A.etat_date.avis_de_mutation(A.DOSSIER_DATA, copro, mid, recu_le)
    except A.etat_date.EtatDateInvalide as e:
        return retour(f"/app/{copro}/ventes#suivi", str(e), request)
    s = A.etat_date.suivi(m, aujourdhui(request))
    return retour(f"/app/{copro}/ventes#suivi", f"Avis de mutation enregistré : opposition possible jusqu'au "
                  f"{date.fromisoformat(s['limite_opposition']):%d/%m/%Y}.", request)


@routeur.post("/{copro}/ventes/mutations/{mid}/fiche")
def ventes_fiche(request: Request, copro: str, mid: str):
    exiger(request, copro)
    try:
        A.etat_date.marquer_fiche_a_jour(A.DOSSIER_DATA, copro, mid)
    except A.etat_date.EtatDateInvalide as e:
        return retour(f"/app/{copro}/ventes#suivi", str(e), request)
    return retour(f"/app/{copro}/ventes#suivi", "Noté : le nouveau copropriétaire est inscrit.", request)


# --------------------------------------------------------------------------- #
# Bulletin de santé de la copropriété
# --------------------------------------------------------------------------- #
@routeur.get("/{copro}/bulletin", response_class=HTMLResponse)
def bulletin_page(request: Request, copro: str):
    exiger(request, copro)
    b = A.bulletin.depuis_mitoyen(A.fiche_de(copro), A.DOSSIER_SORTIE, A.DOSSIER_DATA, copro, aujourdhui(request))
    return page(request, "bulletin.html", copro, onglet="documents", b=b, lien=A.lien_bulletin(copro))


@routeur.get("/{copro}/bulletin.pdf")
def bulletin_pdf(request: Request, copro: str):
    exiger(request, copro)
    b = A.bulletin.depuis_mitoyen(A.fiche_de(copro), A.DOSSIER_SORTIE, A.DOSSIER_DATA, copro, aujourdhui(request))
    with tempfile.TemporaryDirectory() as d:
        pdf = A.bulletin.generer_pdf(b, Path(d) / "bulletin.pdf").read_bytes()
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="bulletin_sante_{copro}.pdf"',
                             "Cache-Control": "no-store"})


@routeur.post("/{copro}/bulletin/partage")
def bulletin_partage(request: Request, copro: str, action: str = Form(...)):
    exiger(request, copro)
    if action not in ("activer", "couper", "renouveler"):
        raise HTTPException(400)
    A.bulletin.partager(A.DOSSIER_DATA, copro, action != "couper", renouveler=action == "renouveler")
    return retour(f"/app/{copro}/bulletin#partage", {"activer": "Lien public activé.", "couper": "Lien public coupé.",
                                                      "renouveler": "Nouveau lien créé : l'ancien ne fonctionne plus."}[action],
                  request)


# --------------------------------------------------------------------------- #
# Petites copropriétés : consultation écrite à l'unanimité
# --------------------------------------------------------------------------- #
def _consultation(copro: str, cid: str) -> dict:
    try:
        return A.consultation.charger(A.DOSSIER_DATA, copro, cid)
    except A.consultation.ConsultationInvalide:
        raise HTTPException(404, "Consultation inconnue")


@routeur.get("/{copro}/consultations", response_class=HTMLResponse)
def consultations_page(request: Request, copro: str):
    exiger(request, copro)
    C = A.consultation
    fiche = A.fiche_de(copro)
    regime = C.regime(fiche, A.compta.budgets(fiche, A.DOSSIER_DATA, copro))
    liste = []
    for c in C.lister(A.DOSSIER_DATA, copro):
        liste.append({**c, "res": C.resultat(c), "a_organiser": C.a_organiser(c)})
    jour = aujourdhui(request)
    return page(request, "consultations.html", copro, regime=regime, liste=liste,
                coproprietaires=sorted(fiche["coproprietaires"], key=lambda x: x["nom"]),
                date_defaut=(jour + timedelta(days=15)).isoformat())


@routeur.post("/{copro}/consultations")
def consultations_ouvrir(request: Request, copro: str, titre: str = Form(...), resolution: str = Form(...),
                         repondre_avant: date = Form(...), demandee_par: str = Form(""),
                         demandee_le: date | None = Form(None)):
    exiger(request, copro)
    C = A.consultation
    fiche = A.fiche_de(copro)
    try:
        c, jetons = C.ouvrir(A.DOSSIER_DATA, copro, fiche, titre, resolution, repondre_avant,
                             A.compta.budgets(fiche, A.DOSSIER_DATA, copro), demandee_par or None, demandee_le)
    except C.ConsultationInvalide as e:
        return retour(f"/app/{copro}/consultations#nouvelle", f"Consultation non ouverte : {e}", request)
    # les liens ne sont montrés qu'une fois : seule leur empreinte est conservée
    request.session["liens"] = {e: A.lien_consultation(copro, c["id"], j) for e, j in jetons.items()}
    return retour(f"/app/{copro}/consultations/{c['id']}", "Consultation ouverte. Envoyez à chacun son lien "
                  "personnel ; ceux qui reçoivent leurs documents par courrier ont un bulletin à imprimer.", request)


@routeur.get("/{copro}/consultations/{cid}", response_class=HTMLResponse)
def consultation_detail(request: Request, copro: str, cid: str):
    exiger(request, copro)
    C = A.consultation
    c = _consultation(copro, cid)
    fiche = A.fiche_de(copro)
    copros = {x["id"]: x for x in fiche["coproprietaires"]}
    return page(request, "consultation.html", copro, onglet="consultations", c=c, res=C.resultat(c),
                copros=copros, choix=C.CHOIX, modes=C.MODES, ouverte=C.ouverte(c),
                a_organiser=C.a_organiser(c), liens=request.session.pop("liens", None))


@routeur.post("/{copro}/consultations/{cid}/lien/{electeur}")
def consultation_lien(request: Request, copro: str, cid: str, electeur: str):
    exiger(request, copro)
    try:
        j = A.consultation.renouveler_jeton(A.DOSSIER_DATA, copro, cid, electeur)
    except A.consultation.ConsultationInvalide as e:
        raise HTTPException(404, str(e))
    request.session["liens"] = {electeur: A.lien_consultation(copro, cid, j)}
    return retour(f"/app/{copro}/consultations/{cid}", "Nouveau lien créé : l'ancien ne fonctionne plus.", request)


@routeur.post("/{copro}/consultations/{cid}/vote")
def consultation_saisie(request: Request, copro: str, cid: str, electeur: str = Form(...), choix: str = Form(...),
                        mode: str = Form(...), piece: str = Form("")):
    """Vote reçu par courrier, en personne ou par délégation : saisi par le syndic, avec la pièce."""
    exiger(request, copro)
    C = A.consultation
    c = _consultation(copro, cid)
    if mode == "lien":
        return retour(f"/app/{copro}/consultations/{cid}", "Le vote par lien se fait par le copropriétaire lui-même.",
                      request)
    try:
        C.voter(c, electeur, choix, mode, piece)
    except C.ConsultationInvalide as e:
        return retour(f"/app/{copro}/consultations/{cid}", f"Vote non enregistré : {e}", request)
    C.sauver(A.DOSSIER_DATA, copro, c)
    return retour(f"/app/{copro}/consultations/{cid}", "Vote enregistré. Conservez l'écrit : il sera annexé au "
                  "procès-verbal.", request)


@routeur.post("/{copro}/consultations/{cid}/cloture")
def consultation_cloture(request: Request, copro: str, cid: str):
    exiger(request, copro)
    try:
        A.consultation.clore(A.DOSSIER_DATA, copro, cid, None)
    except A.consultation.ConsultationInvalide as e:
        return retour(f"/app/{copro}/consultations/{cid}", str(e), request)
    return retour(f"/app/{copro}/consultations/{cid}", "Consultation close : le procès-verbal est prêt à signer.",
                  request)


@routeur.get("/{copro}/consultations/{cid}/bulletin/{electeur}.pdf")
def consultation_bulletin(request: Request, copro: str, cid: str, electeur: str):
    exiger(request, copro)
    c = _consultation(copro, cid)
    if electeur not in c["electeurs"]:
        raise HTTPException(404)
    with tempfile.TemporaryDirectory() as d:
        pdf = A.consultation.bulletin_pdf(A.fiche_de(copro), c, electeur, Path(d) / "b.pdf").read_bytes()
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="consultation_{cid}_{electeur}.pdf"', "Cache-Control": "no-store"})


@routeur.get("/{copro}/consultations/{cid}/proces-verbal.pdf")
def consultation_pv(request: Request, copro: str, cid: str):
    exiger(request, copro)
    c = _consultation(copro, cid)
    with tempfile.TemporaryDirectory() as d:
        pdf = A.consultation.proces_verbal_pdf(A.fiche_de(copro), c, Path(d) / "pv.pdf").read_bytes()
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="pv_consultation_{cid}.pdf"', "Cache-Control": "no-store"})
