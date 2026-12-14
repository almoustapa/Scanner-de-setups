#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BOT D'EXÉCUTION DÉMO — stratégie d'Almou (HEOA)
================================================
Rôle : exécuter AUTOMATIQUEMENT les plans de trade écrits par Claude
dans plans.json, sur le compte DÉMO Deriv uniquement.

Le bot n'analyse pas le marché : l'analyse (D1, Fibonacci H1, zones,
checklist) est faite par Claude. Le bot applique mécaniquement :
  1. Annulation : si le prix atteint le niveau d'annulation avant l'entrée.
  2. Confirmation (H1 ou M15 selon le plan, bougie clôturée) :
       - englobante dans le sens du plan (corps qui englobe le corps précédent),
       - clôture par le CORPS au-delà de la ligne de déclenchement,
       - SMA 50 du bon côté,
       - RR réel (clôture -> TP) au moins égal au RR minimum, sinon on attend un retest.
  3. Entrée : contrat Multipliers (MULTUP / MULTDOWN) avec SL et TP côté serveur.
  4. Break-even : quand une bougie (H1 ou M15) clôture par le corps au-delà du niveau BE.
  5. Règles du jour (démo) : 3 trades max par jour ; 2 gagnants ou 2 perdants = journée finie.
  6. Notifications Telegram à chaque étape.

GARDE-FOUS DÉMO (le bot s'arrête si l'un d'eux échoue) :
  - la variable MODE doit valoir "demo" ;
  - le compte choisi doit être de type "demo" ;
  - l'adresse WebSocket fournie par Deriv doit contenir "/ws/demo".

Options :
  --simulation : analyse les plans et affiche ce qui serait fait, sans trader.
  --test       : envoie un message Telegram de test et vérifie la connexion démo.
  --export     : télécharge seulement les bougies dans donnees/ (aucun compte, aucun trade).
"""

import json
import os
import sys
import time
import datetime as dt

import requests
import websocket  # paquet "websocket-client"

# ---------------------------------------------------------------- CONFIGURATION
API_REST = "https://api.derivws.com"
WS_PUBLIC = "wss://api.derivws.com/trading/v1/options/ws/public"
H1 = 3600
UNITES = {"H1": 3600, "M15": 900}
FICHIER_PLANS = "plans.json"
FICHIER_ETAT = "etat_bot.json"

PARAMS = {
    "risque_pct": 1.5,        # % du solde risqué par trade (2 % maximum)
    "risque_pct_max": 2.0,
    "rr_min": 3.0,            # RR minimum à la clôture de l'englobante
    "sma": 50,
    # Compte démo : limites PAR JOUR (heure du Niger) — beaucoup d'actifs + scalping M15
    "trades_max_jour": 3,
    "gagnants_max_jour": 2,
    "perdants_max_jour": 2,
}

SIMULATION = "--simulation" in sys.argv
TEST = "--test" in sys.argv
EXPORT = "--export" in sys.argv


# ---------------------------------------------------------------- OUTILS
def maintenant():
    return int(time.time())


NIGER = dt.timezone(dt.timedelta(hours=1))


def semaine_iso(ts=None):
    """Clé de la PÉRIODE de comptage : la journée, à l'heure du Niger (UTC+1)."""
    d = dt.datetime.fromtimestamp(ts or maintenant(), dt.timezone.utc) + dt.timedelta(hours=1)
    return d.strftime("%Y-%m-%d")


def heure_niger(ts):
    return (dt.datetime.fromtimestamp(ts, dt.timezone.utc) + dt.timedelta(hours=1)).strftime("%d/%m %H:%M")


def lire_json(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return defaut


def ecrire_json(chemin, donnees):
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(donnees, f, ensure_ascii=False, indent=2)


def image_plan(plan, bougies, nb=120):
    """Graphique PNG du plan : bougies, SMA 50 et niveaux (ligne, SL, TP, BE, annulation)."""
    try:
        import io
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None
    if not bougies:
        return None
    sma = [None] * len(bougies)
    for i in range(49, len(bougies)):
        sma[i] = sum(b["c"] for b in bougies[i - 49:i + 1]) / 50
    bg, sma = bougies[-nb:], sma[-nb:]
    fig, ax = plt.subplots(figsize=(11, 6), dpi=90)
    for i, b in enumerate(bg):
        coul = "#26a69a" if b["c"] >= b["o"] else "#ef5350"
        ax.plot([i, i], [b["l"], b["h"]], color=coul, lw=0.8)
        ax.add_patch(plt.Rectangle((i - 0.35, min(b["o"], b["c"])), 0.7,
                                   max(abs(b["c"] - b["o"]), 1e-9), color=coul))
    ax.plot(range(len(bg)), [x if x else float("nan") for x in sma], color="#ff9800", lw=1.2, label="SMA 50")
    niveaux = [("Ligne d'entrée", plan.get("ligne"), "#2962ff", "-"),
               ("SL", plan.get("stop"), "#d50000", "--"),
               ("TP", plan.get("tp"), "#00c853", "--"),
               ("BE", plan.get("be"), "#9e9e9e", ":"),
               ("Annulation", plan.get("annulation"), "#000000", "-.")]
    for lib, val, coul, style in niveaux:
        if val is None:
            continue
        ax.axhline(val, color=coul, ls=style, lw=1.1)
        ax.text(len(bg) + 0.5, val, f" {lib} {val}", color=coul, va="center", fontsize=8)
    if plan.get("entree"):
        ax.axhline(plan["entree"], color="#2962ff", lw=0.8, alpha=0.5)
    ax.set_xlim(-1, len(bg) + 20)
    pas = max(1, len(bg) // 8)
    ax.set_xticks(range(0, len(bg), pas))
    ax.set_xticklabels([dt.datetime.fromtimestamp(bg[i]["t"], NIGER).strftime("%d/%m %Hh")
                        for i in range(0, len(bg), pas)], fontsize=8)
    ax.set_title(f"{plan.get('nom', plan.get('symbole'))} — {plan.get('unite', 'H1')} — "
                 f"{dt.datetime.now(NIGER).strftime('%d/%m/%Y %H:%M')} (heure du Niger)")
    ax.grid(alpha=0.2)
    ax.legend(loc="upper left", fontsize=8)
    fig.tight_layout()
    tampon = io.BytesIO()
    fig.savefig(tampon, format="png")
    plt.close(fig)
    return tampon.getvalue()


def telegram(texte, plan=None, bougies=None):
    """Envoie un message ; avec plan et bougies, envoie aussi la capture du graphique."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    print("[TELEGRAM]", texte.replace("\n", " | "))
    image = None
    if plan is not None and bougies:
        try:
            image = image_plan(plan, bougies)
        except Exception as e:  # le message part même si le graphique échoue
            print("Erreur graphique :", e)
        if image and SIMULATION:
            with open(f"capture_{plan.get('id', 'plan')}.png", "wb") as f:
                f.write(image)
    if not token or not chat or SIMULATION:
        return
    try:
        if image and len(texte) <= 1000:
            requests.post(f"https://api.telegram.org/bot{token}/sendPhoto",
                          data={"chat_id": chat, "caption": texte, "parse_mode": "HTML"},
                          files={"photo": ("graphique.png", image, "image/png")}, timeout=30)
            return
        if image:
            requests.post(f"https://api.telegram.org/bot{token}/sendPhoto",
                          data={"chat_id": chat}, files={"photo": ("graphique.png", image, "image/png")},
                          timeout=30)
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      data={"chat_id": chat, "text": texte, "parse_mode": "HTML"},
                      timeout=20)
    except requests.RequestException as e:
        print("Erreur Telegram :", e)


# ---------------------------------------------------------------- WEBSOCKET
class Connexion:
    """Petite enveloppe synchrone autour d'une connexion WebSocket Deriv."""

    def __init__(self, url):
        self.ws = websocket.create_connection(url, timeout=30)
        self.req = 0

    def envoyer(self, message):
        self.req += 1
        message = dict(message, req_id=self.req)
        self.ws.send(json.dumps(message))
        while True:
            rep = json.loads(self.ws.recv())
            if rep.get("req_id") == self.req:
                if "error" in rep:
                    raise RuntimeError(f"{rep['error'].get('code')} : {rep['error'].get('message')}")
                return rep

    def fermer(self):
        try:
            self.ws.close()
        except Exception:
            pass


# ---------------------------------------------------------------- DONNÉES
def bougies_h1(symbole, nombre=200, gran=H1):
    """Bougies CLÔTURÉES de l'unité demandée (la bougie en cours est retirée)."""
    c = Connexion(WS_PUBLIC)
    try:
        rep = c.envoyer({"ticks_history": symbole, "style": "candles",
                         "granularity": gran, "count": nombre + 1, "end": "latest"})
    finally:
        c.fermer()
    bougies = [{"t": int(b["epoch"]), "o": float(b["open"]), "h": float(b["high"]),
                "l": float(b["low"]), "c": float(b["close"])} for b in rep.get("candles", [])]
    return [b for b in bougies if b["t"] + gran <= maintenant()]


LISTE_ANALYSE = ["1HZ10V", "R_25", "R_50", "R_75", "R_100",
                 "frxEURUSD", "frxGBPUSD", "frxAUDUSD", "frxUSDJPY", "frxXAUUSD"]
D1 = 86400


def exporter_bougies(forcer=False):
    """
    Enregistre les bougies D1, H4, H1 et M15 des actifs surveillés dans donnees/,
    pour que Claude puisse faire ses analyses automatiques depuis GitHub.
    Chaque fichier est rafraîchi une fois par heure.
    """
    os.makedirs("donnees", exist_ok=True)
    c = Connexion(WS_PUBLIC)
    try:
        for sym in LISTE_ANALYSE:
            for nom_tf, gran, nb in (("H1", H1, 300), ("D1", D1, 300), ("H4", 14400, 300), ("M15", 900, 300)):
                chemin = f"donnees/{sym}_{nom_tf}.json"
                if not forcer and maintenant() - lire_json(chemin, {}).get("maj", 0) < 3000:
                    continue  # une mise à jour par heure suffit pour l'analyse
                try:
                    rep = c.envoyer({"ticks_history": sym, "style": "candles", "granularity": gran,
                                     "count": nb, "end": "latest"})
                    bg = [[int(b["epoch"]), float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"])]
                          for b in rep.get("candles", [])]
                    ecrire_json(chemin, {"symbole": sym, "unite": nom_tf, "maj": maintenant(),
                                         "colonnes": ["epoch", "open", "high", "low", "close"], "bougies": bg})
                except Exception as e:
                    print(f"Export {sym} {nom_tf} impossible :", e)
    finally:
        c.fermer()


def sma(bougies, n):
    if len(bougies) < n:
        return None
    return sum(b["c"] for b in bougies[-n:]) / n


# ---------------------------------------------------------------- RÈGLES (logique pure, testée)
def est_englobante(prec, b, sens):
    """Englobante dans le sens du plan : le corps de b englobe le corps de prec."""
    haut_b, bas_b = max(b["o"], b["c"]), min(b["o"], b["c"])
    haut_p, bas_p = max(prec["o"], prec["c"]), min(prec["o"], prec["c"])
    if sens == "achat" and not (b["c"] > b["o"] and prec["c"] < prec["o"]):
        return False
    if sens == "vente" and not (b["c"] < b["o"] and prec["c"] > prec["o"]):
        return False
    return haut_b >= haut_p and bas_b <= bas_p and (haut_b - bas_b) > (haut_p - bas_p)


def corps(b):
    return abs(b["c"] - b["o"])


def dans_le_sens(b, sens):
    return b["c"] > b["o"] if sens == "achat" else b["c"] < b["o"]


def au_dela(prix, ligne, sens):
    return prix > ligne if sens == "achat" else prix < ligne


def est_etoile(b1, b2, b3, sens):
    """Étoile du matin (achat) / du soir (vente) : grande bougie contraire, petite bougie
    d'indécision, puis grande bougie dans le sens qui reprend au moins la moitié de la première."""
    c1, c2, c3 = corps(b1), corps(b2), corps(b3)
    if c1 <= 0 or c3 <= 0:
        return False
    contraire = "vente" if sens == "achat" else "achat"
    if not (dans_le_sens(b1, contraire) and dans_le_sens(b3, sens)):
        return False
    if c2 > 0.5 * min(c1, c3):
        return False
    milieu = (b1["o"] + b1["c"]) / 2
    return au_dela(b3["c"], milieu, sens)


def est_succession(bougies, ligne, sens, corps_moyen):
    """2 à 3 bougies successives dans le sens du plan, aux corps francs (pas des bougies
    d'hésitation), qui traversent la ligne : la première ouvre avant la ligne, la dernière
    clôture au-delà."""
    for n in (2, 3):
        groupe = bougies[-n:]
        if len(groupe) < n:
            continue
        if not all(dans_le_sens(b, sens) for b in groupe):
            continue
        if not all(corps(b) >= 0.5 * corps_moyen and corps(b) >= 0.4 * (b["h"] - b["l"]) for b in groupe):
            continue
        if au_dela(groupe[0]["o"], ligne, sens):
            continue  # la série doit partir d'avant la ligne
        if au_dela(groupe[-1]["c"], ligne, sens):
            return n
    return 0


def confirmation(bougies, ligne, sens):
    """Nom de la confirmation trouvée sur la dernière bougie clôturée, ou None.
    Valides (ebook, chapitre 7) : englobante, étoile du matin/du soir,
    succession de 2 à 3 bougies qui cassent la zone par leurs corps."""
    b = bougies[-1]
    if est_englobante(bougies[-2], b, sens):
        return "englobante"
    if len(bougies) >= 3 and est_etoile(bougies[-3], bougies[-2], b, sens):
        return "étoile du matin" if sens == "achat" else "étoile du soir"
    recentes = bougies[-23:-3]
    corps_moyen = sum(corps(x) for x in recentes) / max(len(recentes), 1)
    n = est_succession(bougies, ligne, sens, corps_moyen)
    if n:
        return f"succession de {n} bougies"
    return None


def verifier_annulation(plan, bougies):
    """Vrai si une bougie clôturée depuis la création du plan a atteint le niveau d'annulation."""
    niveau = plan.get("annulation")
    if niveau is None:
        return False
    g = UNITES.get(plan.get("unite", "H1"), H1)
    for b in bougies:
        if b["t"] + g <= plan["cree_ts"]:
            continue
        if plan["sens"] == "achat" and b["l"] <= niveau:
            return True
        if plan["sens"] == "vente" and b["h"] >= niveau:
            return True
    return False


def evaluer_entree(plan, bougies, rr_min):
    """
    Regarde la DERNIÈRE bougie clôturée (H1 ou M15 selon le plan).
    Retourne (decision, raison, details) avec decision dans
    {"entrer", "attendre", "trop_loin"}.
    """
    if len(bougies) < PARAMS["sma"] + 2:
        return "attendre", "pas assez de bougies", {}
    b, prec = bougies[-1], bougies[-2]
    if b["t"] + UNITES.get(plan.get("unite", "H1"), H1) <= plan["cree_ts"]:
        return "attendre", "aucune nouvelle bougie clôturée depuis le plan", {}
    s = sma(bougies, PARAMS["sma"])
    sens, ligne, stop, tp = plan["sens"], plan["ligne"], plan["stop"], plan["tp"]

    if sens == "achat":
        if not b["c"] > ligne:
            return "attendre", "pas de clôture (corps) au-dessus de la ligne", {}
        if not b["c"] > s:
            return "attendre", f"clôture sous la SMA 50 ({s:.4f})", {}
    else:
        if not b["c"] < ligne:
            return "attendre", "pas de clôture (corps) sous la ligne", {}
        if not b["c"] < s:
            return "attendre", f"clôture au-dessus de la SMA 50 ({s:.4f})", {}

    motif = confirmation(bougies, ligne, sens)
    if not motif:
        return "attendre", "clôture au-delà de la ligne mais pas de bougie de confirmation", {}

    risque = abs(b["c"] - stop)
    gain = abs(tp - b["c"])
    if risque <= 0 or (sens == "achat" and not (stop < b["c"] < tp)) or (sens == "vente" and not (tp < b["c"] < stop)):
        return "attendre", "clôture hors de la fourchette stop/TP", {}
    rr = gain / risque
    details = {"cloture": b["c"], "rr": round(rr, 2), "sma": s, "bougie": b["t"], "motif": motif}
    if rr < rr_min - 0.01:
        return "trop_loin", f"{motif} trop loin de la zone (RR {rr:.2f} < {rr_min}) : on attend un retest", details
    return "entrer", f"{motif} confirmée, RR {rr:.2f}", details


def be_valide(position, bougies):
    """Vrai si une bougie clôturée APRÈS l'entrée a clôturé par le corps au-delà du niveau BE."""
    niveau = position.get("be")
    if niveau is None:
        return False
    g = UNITES.get(position.get("unite", "H1"), H1)
    debut = (position["entree_ts"] // g) * g  # bougie pendant laquelle on est entré
    for b in bougies:
        if b["t"] < debut:
            continue
        if position["sens"] == "achat" and b["c"] > niveau:
            return True
        if position["sens"] == "vente" and b["c"] < niveau:
            return True
    return False


def semaine_bloquee(etat):
    sem = etat.setdefault("semaines", {}).setdefault(semaine_iso(), {"trades": 0, "gagnants": 0, "perdants": 0})
    if sem["gagnants"] >= PARAMS["gagnants_max_jour"]:
        return True, "2 trades gagnants aujourd'hui : journée terminée"
    if sem["perdants"] >= PARAMS["perdants_max_jour"]:
        return True, "2 trades perdants aujourd'hui : journée terminée"
    if sem["trades"] >= PARAMS["trades_max_jour"]:
        return True, "3 trades déjà pris aujourd'hui"
    return False, ""


def calcul_taille(solde, risque_pct, entree, stop, tp, multiplicateurs):
    """
    Multipliers : gain/perte ≈ mise × multiplicateur × variation relative du prix.
    On veut : perte au stop = risque (en $), et la mise doit couvrir cette perte.
    -> notionnel N = risque × entrée / |entrée - stop| ; on prend le plus grand
       multiplicateur m tel que mise = N / m >= risque (donc m <= entrée / |entrée - stop|).
    """
    risque = round(solde * risque_pct / 100, 2)
    distance = abs(entree - stop)
    m_max = entree / distance
    possibles = sorted(m for m in multiplicateurs if m <= m_max)
    if not possibles:
        return None
    m = possibles[-1]
    notionnel = risque * entree / distance
    mise = round(notionnel / m, 2)
    sl = round(mise * m * distance / entree, 2)
    tp_montant = round(mise * m * abs(tp - entree) / entree, 2)
    return {"risque": risque, "multiplicateur": m, "mise": mise, "sl": sl, "tp": tp_montant}


# ---------------------------------------------------------------- COMPTE DÉMO
def entetes():
    return {"Authorization": f"Bearer {os.environ['DERIV_PAT']}",
            "Deriv-App-ID": os.environ["DERIV_APP_ID"],
            "Content-Type": "application/json"}


def connexion_demo():
    """Ouvre une connexion WebSocket sur le compte DÉMO, avec tous les garde-fous."""
    if os.environ.get("MODE", "").lower() != "demo":
        raise SystemExit("ARRÊT : la variable MODE doit valoir 'demo'.")
    rep = requests.get(f"{API_REST}/trading/v1/options/accounts", headers=entetes(), timeout=30)
    rep.raise_for_status()
    comptes = rep.json().get("data", [])
    demos = [c for c in comptes if c.get("account_type") == "demo" and c.get("status", "active") == "active"]
    if not demos:
        raise SystemExit("ARRÊT : aucun compte démo actif trouvé.")
    voulu = os.environ.get("DERIV_DEMO_ACCOUNT_ID")
    compte = next((c for c in demos if c.get("account_id") == voulu), demos[0]) if voulu else demos[0]
    if compte.get("account_type") != "demo":
        raise SystemExit("ARRÊT : le compte choisi n'est pas un compte démo.")
    rep = requests.post(f"{API_REST}/trading/v1/options/accounts/{compte['account_id']}/otp",
                        headers=entetes(), timeout=30)
    rep.raise_for_status()
    url = rep.json()["data"]["url"]
    if "/ws/demo" not in url:
        raise SystemExit("ARRÊT : l'adresse fournie n'est pas celle du compte démo.")
    return Connexion(url), compte


def multiplicateurs_disponibles(c, symbole, contrat, devise):
    rep = c.envoyer({"contracts_for": symbole, "currency": devise})
    for ct in rep["contracts_for"]["available"]:
        if ct.get("contract_type") == contrat and ct.get("multiplier_range"):
            return [float(m) for m in ct["multiplier_range"]]
    raise RuntimeError(f"Multipliers indisponibles pour {symbole}")


# ---------------------------------------------------------------- TRAITEMENT D'UN PLAN
def traiter_plan(plan, etat):
    sym, nom = plan["symbole"], plan.get("nom", plan["symbole"])
    unite = plan.get("unite", "H1")
    bougies = bougies_h1(sym, gran=UNITES.get(unite, H1))
    if not bougies:
        print(f"{nom} : pas de données")
        return

    # ----- plan en attente
    if plan["statut"] == "en_attente":
        if verifier_annulation(plan, bougies):
            plan["statut"] = "annule"
            plan["ferme_le"] = maintenant()
            telegram(f"❌ <b>{nom} — plan annulé</b>\nLe prix a atteint la zone d'annulation ({plan['annulation']}) avant l'entrée.", plan, bougies)
            return
        derniere = bougies[-1]["t"]
        if plan.get("derniere_bougie_vue") == derniere:
            return  # bougie déjà évaluée
        plan["derniere_bougie_vue"] = derniere

        rr_min = plan.get("rr_min", PARAMS["rr_min"])
        decision, raison, det = evaluer_entree(plan, bougies, rr_min)
        print(f"{nom} : {decision} — {raison}")
        if decision == "trop_loin":
            telegram(f"⏳ <b>{nom}</b> : {raison}.", plan, bougies)
            return
        if decision != "entrer":
            return

        bloquee, pourquoi = semaine_bloquee(etat)
        if bloquee:
            telegram(f"🛑 <b>{nom}</b> : confirmation vue, mais {pourquoi}. Pas d'entrée.", plan, bougies)
            return

        contrat = "MULTUP" if plan["sens"] == "achat" else "MULTDOWN"
        if SIMULATION:
            telegram(f"🧪 SIMULATION <b>{nom}</b> : j'entrerais en {plan['sens']} à {det['cloture']} "
                     f"(SL {plan['stop']}, TP {plan['tp']}, RR {det['rr']}).", plan, bougies)
            return

        c, compte = connexion_demo()
        try:
            solde = float(c.envoyer({"balance": 1})["balance"]["balance"])
            devise = compte.get("currency", "USD")
            mults = multiplicateurs_disponibles(c, sym, contrat, devise)
            risque_pct = min(plan.get("risque_pct", PARAMS["risque_pct"]), PARAMS["risque_pct_max"])
            taille = calcul_taille(solde, risque_pct, det["cloture"], plan["stop"], plan["tp"], mults)
            if not taille:
                telegram(f"⚠️ <b>{nom}</b> : stop trop large pour les multiplicateurs disponibles. Pas d'entrée.")
                return
            achat = c.envoyer({"buy": 1, "price": taille["mise"], "parameters": {
                "amount": taille["mise"], "basis": "stake", "contract_type": contrat,
                "currency": devise, "symbol": sym, "multiplier": taille["multiplicateur"],
                "limit_order": {"stop_loss": taille["sl"], "take_profit": taille["tp"]}}})["buy"]
        finally:
            c.fermer()

        plan.update({"statut": "ouvert", "contract_id": achat["contract_id"], "entree_ts": maintenant(),
                     "entree": det["cloture"], "taille": taille, "be_fait": False})
        sem = etat["semaines"][semaine_iso()]
        sem["trades"] += 1
        telegram(f"✅ <b>{nom} — {plan['sens'].upper()} ouvert (DÉMO)</b>\n"
                 f"Confirmation : {det.get('motif')}\nEntrée ≈ {det['cloture']} | SL {plan['stop']} | TP {plan['tp']} | RR {det['rr']}\n"
                 f"Mise {taille['mise']} $ × {taille['multiplicateur']} | risque {taille['risque']} $\n"
                 f"BE si clôture {unite} au-delà de {plan.get('be')}", plan, bougies)
        return

    # ----- position ouverte
    if plan["statut"] == "ouvert":
        if SIMULATION:
            print(f"{nom} : position ouverte (simulation, pas de suivi)")
            return
        c, _ = connexion_demo()
        try:
            poc = c.envoyer({"proposal_open_contract": 1, "contract_id": plan["contract_id"]})["proposal_open_contract"]
            if poc.get("is_sold"):
                profit = float(poc.get("profit", 0))
                plan.update({"statut": "termine", "profit": profit, "ferme_le": maintenant()})
                sem = etat["semaines"].setdefault(semaine_iso(), {"trades": 0, "gagnants": 0, "perdants": 0})
                if profit > 0.5:
                    sem["gagnants"] += 1
                    issue = "🎯 TP touché" if not plan.get("be_fait") else "🎯 gagnant"
                elif plan.get("be_fait") and profit > -plan["taille"]["risque"] * 0.2:
                    issue = "⚖️ sorti au break-even"
                else:
                    sem["perdants"] += 1
                    issue = "🔻 stop touché"
                telegram(f"<b>{nom} — trade terminé</b>\n{issue} : {profit:+.2f} $\n"
                         f"Aujourd'hui : {sem['trades']} trade(s), {sem['gagnants']} gagnant(s), {sem['perdants']} perdant(s)", plan, bougies)
                return
            if not plan.get("be_fait") and be_valide(plan, bougies):
                commission = float(poc.get("commission") or 0)
                nouveau_sl = round(max(commission, 0.10), 2)
                c.envoyer({"contract_update": 1, "contract_id": plan["contract_id"],
                           "limit_order": {"stop_loss": nouveau_sl, "take_profit": plan["taille"]["tp"]}})
                plan["be_fait"] = True
                telegram(f"🔒 <b>{nom} — break-even</b>\nUne bougie {unite} a clôturé au-delà de {plan['be']}. "
                         f"Stop ramené à l'entrée (perte max {nouveau_sl} $ de frais).", plan, bougies)
        finally:
            c.fermer()


def bougies_plan(plan):
    """Bougies de l'unité du plan, pour la capture du nouveau plan (vide en cas d'erreur)."""
    try:
        return bougies_h1(plan["symbole"], gran=UNITES.get(plan.get("unite", "H1"), H1))
    except Exception as e:
        print("Bougies indisponibles pour la capture :", e)
        return []


# ---------------------------------------------------------------- PROGRAMME PRINCIPAL
def resume_analyse(etat):
    """Envoie sur Telegram le résumé de la dernière analyse de Claude (une seule fois)."""
    try:
        texte = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_analyses.md"),
                     encoding="utf-8").read()
    except OSError:
        return
    blocs = texte.split("\n## ")
    if len(blocs) < 2:
        return
    bloc = blocs[1].strip()
    titre, _, corps_txt = bloc.partition("\n")
    if etat.get("derniere_analyse_envoyee") == titre:
        return
    if not etat.get("derniere_analyse_envoyee"):
        etat["derniere_analyse_envoyee"] = titre  # premier passage : pas de rattrapage
        return
    lignes = [l[2:] if l.startswith("- ") else l for l in corps_txt.splitlines() if l.strip()]
    message = f"📋 <b>Analyse de Claude — {titre.split(' — ')[0]}</b>\n\n" + "\n".join("• " + l for l in lignes)
    message = message.replace("`", "").replace("<", "&lt;").replace("&lt;b>", "<b>").replace("&lt;/b>", "</b>")
    if len(message) > 3900:
        message = message[:3900] + "…"
    telegram(message)
    etat["derniere_analyse_envoyee"] = titre


def main():
    if EXPORT:
        exporter_bougies(forcer=True)
        print("Export des bougies terminé :", sorted(os.listdir("donnees")))
        return
    if TEST:
        telegram("🤖 Test du bot démo : message reçu.")
        c, compte = connexion_demo()
        try:
            solde = c.envoyer({"balance": 1})["balance"]
            telegram(f"🤖 Connexion DÉMO OK — compte {compte['account_id']}, solde {solde['balance']} {solde.get('currency', '')}")
        finally:
            c.fermer()
        return

    donnees = lire_json(FICHIER_PLANS, {"plans": []})
    etat = lire_json(FICHIER_ETAT, {})
    if not SIMULATION:
        resume_analyse(etat)
    for plan in donnees.get("plans", []):
        if plan.get("statut") not in ("en_attente", "ouvert"):
            continue
        plan.setdefault("cree_ts", maintenant())
        if plan.get("statut") == "en_attente" and not plan.get("notifie") and not SIMULATION:
            fleche = "🟢 ACHAT" if plan["sens"] == "achat" else "🔴 VENTE"
            telegram(f"🧠 <b>Nouveau plan de Claude — {plan.get('nom', plan['symbole'])}</b>\n"
                     f"{fleche} si clôture {plan.get('unite', 'H1')} {'au-dessus' if plan['sens'] == 'achat' else 'en dessous'} de {plan['ligne']}\n"
                     f"SL {plan['stop']} | TP {plan['tp']} | BE {plan.get('be')} | annulation {plan.get('annulation')}\n\n"
                     f"{plan.get('analyse', '')}", plan, bougies_plan(plan))
            plan["notifie"] = True
        try:
            traiter_plan(plan, etat)
        except SystemExit as e:
            telegram(f"⛔ Bot démo arrêté : {e}")
            raise
        except Exception as e:  # une erreur sur un plan ne bloque pas les autres
            print(f"Erreur sur {plan.get('nom')} :", e)
            erreurs = etat.setdefault("erreurs_notifiees", {})
            cle = f"{plan.get('id')}-{dt.date.today()}"
            if not erreurs.get(cle):
                erreurs[cle] = True
                telegram(f"⚠️ Erreur bot démo sur {plan.get('nom')} : {e}")
    if not SIMULATION:
        ecrire_json(FICHIER_PLANS, donnees)
        ecrire_json(FICHIER_ETAT, etat)
        try:
            exporter_bougies()
        except Exception as e:
            print("Export des bougies impossible :", e)


if __name__ == "__main__":
    main()
