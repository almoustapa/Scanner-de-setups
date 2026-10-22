"""Scanner de setups : direction D1 -> configuration H1 -> confirmation M15.

Envoie des notifications Telegram. Ne passe AUCUN ordre : c'est toi qui valides
visuellement ta checklist avant d'entrer.

Étapes (cf. chapitres 2 et 9 de l'ebook) :
  1. D1  : direction du marché (sommets / creux). Ventes seulement si baissier,
           achats seulement si haussier.
  2. H1  : cassure d'une zone d'accumulation dans le sens du D1, puis retest,
           avec le prix du bon côté de la SMA 50.
  3. M15 : le prix touche la zone et une bougie englobante se forme.
"""
import json
import os
import sys
import time
from zoneinfo import ZoneInfo

import pandas as pd
import requests

# ------------------------------------------------------------------ RÉGLAGES
PAIRS = ["EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD", "NZD/USD",
         "USD/CAD", "USD/CHF", "EUR/GBP", "EUR/JPY", "GBP/JPY"]

PARAMS = {
    "pivot_n": 3,             # D1 : bougies de chaque côté d'un sommet / creux
    "min_len": 10,            # H1 : longueur minimale de la zone (en bougies)
    "max_len": 40,            # H1 : longueur maximale de la zone
    "max_range_atr": 4.0,     # H1 : hauteur max de la zone (multiple de l'ATR 14)
    "touch_tol": 0.15,        # tolérance de "touche" des bords (part de la hauteur)
    "breakout_body_atr": 0.8, # corps minimal de la bougie de cassure (multiple de l'ATR)
    "max_age": 24,            # la cassure doit dater de moins de 24 bougies H1
    "retest_tol": 0.20,       # tolérance du retest (part de la hauteur)
    "sma": 50,                # période de la moyenne mobile
}
CALL_DELAY = 8            # secondes entre deux appels API (offre gratuite : 8 / minute)
MAX_CALLS_PER_RUN = 60    # garde-fou
STATE_FILE = "state.json"
TZ_LOCAL = ZoneInfo("Africa/Niamey")


# ------------------------------------------------------------------ DONNÉES
class Api:
    def __init__(self, key):
        self.key = key
        self.calls = 0
        self.errors = []

    def candles(self, pair, interval, size):
        if self.calls >= MAX_CALLS_PER_RUN:
            raise RuntimeError("limite d'appels par passage atteinte")
        if self.calls:
            time.sleep(CALL_DELAY)
        self.calls += 1
        r = requests.get(
            "https://api.twelvedata.com/time_series",
            params={"symbol": pair, "interval": interval, "outputsize": size,
                    "timezone": "UTC", "order": "ASC", "apikey": self.key},
            timeout=30,
        )
        data = r.json()
        if data.get("status") == "error" or "values" not in data:
            raise RuntimeError(f"{pair} {interval} : {data.get('message', data)}")
        df = pd.DataFrame(data["values"])
        df["datetime"] = pd.to_datetime(df["datetime"], utc=True)
        for c in ("open", "high", "low", "close"):
            df[c] = df[c].astype(float)
        return df.sort_values("datetime").reset_index(drop=True)


def closed_only(df, minutes, now):
    """Retire la bougie en cours de formation."""
    end = df["datetime"] + pd.Timedelta(minutes=minutes)
    return df[end <= now].reset_index(drop=True)


def add_indicators(df, sma_n=50):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    df["atr"] = tr.rolling(14).mean()
    df["sma"] = df["close"].rolling(sma_n).mean()
    return df


# ------------------------------------------------------------------ 1. D1
def pivots(df, n):
    highs, lows = [], []
    for i in range(n, len(df) - n):
        if df["high"].iloc[i] == df["high"].iloc[i - n:i + n + 1].max():
            highs.append(df["high"].iloc[i])
        if df["low"].iloc[i] == df["low"].iloc[i - n:i + n + 1].min():
            lows.append(df["low"].iloc[i])
    return highs, lows


def d1_direction(df, n=3):
    highs, lows = pivots(df, n)
    if len(highs) < 2 or len(lows) < 2:
        return "neutre"
    hh, hl = highs[-1] > highs[-2], lows[-1] > lows[-2]
    if hh and hl:
        return "haussier"
    if not hh and not hl:
        return "baissier"
    return "neutre"


# ------------------------------------------------------------------ 2. H1
def _try_break(df, b, direction, p):
    """Cherche une zone d'accumulation cassée par la bougie d'indice b."""
    c = df.iloc[b]
    atr = df["atr"].iloc[b - 1]
    if pd.isna(atr):
        return None
    body = abs(c["close"] - c["open"])
    if body < p["breakout_body_atr"] * atr:
        return None
    for length in range(p["max_len"], p["min_len"] - 1, -1):
        if b - length < 0:
            continue
        seg = df.iloc[b - length:b]
        top, bot = seg["high"].max(), seg["low"].min()
        height = top - bot
        if height <= 0 or height > p["max_range_atr"] * atr:
            continue
        tol = p["touch_tol"] * height
        if (seg["high"] >= top - tol).sum() < 2 or (seg["low"] <= bot + tol).sum() < 2:
            continue
        post = df.iloc[b + 1:]
        if direction == "baissier" and c["close"] < bot:
            if (post["close"] > bot + 0.5 * height).any():
                return None  # zone reprise par le prix : cassure invalidée
            retest = bool((post["high"] >= bot - p["retest_tol"] * height).any())
        elif direction == "haussier" and c["close"] > top:
            if (post["close"] < top - 0.5 * height).any():
                return None
            retest = bool((post["low"] <= top + p["retest_tol"] * height).any())
        else:
            continue
        return {"direction": direction, "zone_top": float(top), "zone_bot": float(bot),
                "break_time": df["datetime"].iloc[b].isoformat(), "retest": retest}
    return None


def find_accumulation_break(df, direction, p):
    """Cassure récente d'une zone d'accumulation, dans le sens du D1,
    avec le prix du bon côté de la SMA 50."""
    n = len(df)
    last, sma = df["close"].iloc[-1], df["sma"].iloc[-1]
    if pd.isna(sma):
        return None
    if direction == "baissier" and last >= sma:
        return None
    if direction == "haussier" and last <= sma:
        return None
    for b in range(n - 1, max(n - 1 - p["max_age"], p["min_len"]), -1):
        setup = _try_break(df, b, direction, p)
        if setup:
            return setup
    return None


# ------------------------------------------------------------------ 3. M15
def confirm_m15(df, direction, zone_top, zone_bot, p):
    """Bougie englobante dans le sens voulu, sur une zone touchée."""
    if len(df) < 5:
        return False
    a, b = df.iloc[-2], df.iloc[-1]
    tol = p["retest_tol"] * (zone_top - zone_bot)
    last3 = df.iloc[-3:]
    if direction == "baissier":
        engulf = (a["close"] > a["open"] and b["close"] < b["open"]
                  and b["open"] >= a["close"] and b["close"] <= a["open"])
        touched = last3["high"].max() >= zone_bot - tol
    else:
        engulf = (a["close"] < a["open"] and b["close"] > b["open"]
                  and b["open"] <= a["close"] and b["close"] >= a["open"])
        touched = last3["low"].min() <= zone_top + tol
    return bool(engulf and touched)


# ------------------------------------------------------------------ ÉTAT / TELEGRAM
def load_state():
    base = {"d1": {}, "setups": {}, "h1_hour": "", "sent": []}
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                base.update(json.load(f))
        except (ValueError, OSError):
            pass
    return base


def save_state(state):
    state["sent"] = state["sent"][-500:]
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


def notify(text):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    print(text, "\n")
    if not token or not chat:
        print("(Telegram non configuré : message affiché seulement)")
        return
    requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                  data={"chat_id": chat, "text": text}, timeout=30)


def loc(iso):
    return pd.Timestamp(iso).tz_convert(TZ_LOCAL).strftime("%d/%m %H:%M")


def label(pair):
    return pair.replace("/", "")


def side(direction):
    return "VENTE" if direction == "baissier" else "ACHAT"


# ------------------------------------------------------------------ PROGRAMME
def main():
    if "--test" in sys.argv:
        notify("✅ Scanner connecté : les notifications fonctionnent.")
        return

    now = pd.Timestamp.now(tz="UTC")
    state = load_state()
    force = "--force" in sys.argv
    if force:  # analyse complète immédiate : on ignore ce qui a déjà été fait aujourd'hui
        state["d1"], state["h1_hour"], state["summary_date"] = {}, "", ""
    api = Api(os.environ["TWELVEDATA_API_KEY"])

    # 1) D1 : une fois par jour
    today = now.strftime("%Y-%m-%d")
    for pair in PAIRS:
        st = state["d1"].get(pair)
        if st and st["date"] == today:
            continue
        try:
            df = closed_only(api.candles(pair, "1day", 120), 1440, now)
            state["d1"][pair] = {"date": today, "direction": d1_direction(df, PARAMS["pivot_n"])}
        except Exception as e:  # noqa: BLE001
            api.errors.append(f"D1 {pair} : {e}")
            print("D1 :", e)

    # 2) H1 : une fois par heure
    hour_key = now.strftime("%Y-%m-%dT%H")
    if state["h1_hour"] != hour_key:
        for pair in PAIRS:
            direction = state["d1"].get(pair, {}).get("direction", "neutre")
            if direction == "neutre":
                state["setups"].pop(pair, None)
                continue
            try:
                df = closed_only(api.candles(pair, "1h", 200), 60, now)
                df = add_indicators(df, PARAMS["sma"])
                setup = find_accumulation_break(df, direction, PARAMS)
            except Exception as e:  # noqa: BLE001
                api.errors.append(f"H1 {pair} : {e}")
                print("H1 :", e)
                continue
            if not setup:
                state["setups"].pop(pair, None)
                continue
            state["setups"][pair] = setup
            k1 = f"cfg|{pair}|{setup['break_time']}"
            if k1 not in state["sent"]:
                state["sent"].append(k1)
                notify(f"🔔 CONFIGURATION : {label(pair)} ({side(direction)})\n"
                       f"D1 : {direction}\n"
                       f"H1 : cassure d'une zone d'accumulation à {loc(setup['break_time'])} (heure du Niger)\n"
                       f"Zone : {setup['zone_bot']:.5f} - {setup['zone_top']:.5f}\n"
                       f"SMA 50 (H1) : du bon côté\n"
                       f"Retest : {'en cours' if setup['retest'] else 'en attente'}\n"
                       f"→ Surveille le M15 pour la bougie de confirmation.")
            k2 = f"rt|{pair}|{setup['break_time']}"
            if setup["retest"] and k2 not in state["sent"]:
                state["sent"].append(k2)
                notify(f"📍 RETEST EN COURS : {label(pair)} ({side(direction)})\n"
                       f"Le prix est revenu sur la zone {setup['zone_bot']:.5f} - {setup['zone_top']:.5f}.")
        state["h1_hour"] = hour_key

    # 3) M15 : à chaque passage, seulement pour les paires avec une configuration active
    for pair, s in list(state["setups"].items()):
        try:
            df = closed_only(api.candles(pair, "15min", 120), 15, now)
        except Exception as e:  # noqa: BLE001
            api.errors.append(f"M15 {pair} : {e}")
            print("M15 :", e)
            continue
        if confirm_m15(df, s["direction"], s["zone_top"], s["zone_bot"], PARAMS):
            t = df["datetime"].iloc[-1].isoformat()
            k3 = f"cf|{pair}|{t}"
            if k3 not in state["sent"]:
                state["sent"].append(k3)
                kind = "baissière" if s["direction"] == "baissier" else "haussière"
                notify(f"✅ CONFIRMATION : {label(pair)} ({side(s['direction'])})\n"
                       f"Englobante {kind} en M15 sur la zone ({loc(t)}, heure du Niger).\n"
                       f"→ Vérifie ta checklist complète avant d'entrer.")

    # 4) Alerte d'erreur de données (une fois par jour au maximum)
    if api.errors:
        k = f"err|{today}"
        if k not in state["sent"]:
            state["sent"].append(k)
            notify(f"⚠️ PROBLÈME DE DONNÉES : {len(api.errors)} erreur(s) sur ce passage.\n"
                   f"Première erreur : {api.errors[0]}\n"
                   f"(Détails dans l'onglet Actions de GitHub.)")

    # 5) Résumé quotidien : preuve que le scanner tourne, même sans alerte
    if state.get("summary_date") != today and (now.hour >= 6 or force) and state["d1"]:
        state["summary_date"] = today
        icons = {"baissier": "🔴 baissier", "haussier": "🟢 haussier", "neutre": "⚪ neutre"}
        lines = [f"{label(p)} : {icons.get(state['d1'].get(p, {}).get('direction', 'neutre'))}"
                 + (" (configuration active)" if p in state["setups"] else "")
                 for p in PAIRS if p in state["d1"]]
        notify("📋 RÉSUMÉ DU JOUR (direction D1)\n" + "\n".join(lines) +
               f"\nConfigurations actives : {len(state['setups'])}")

    save_state(state)


if __name__ == "__main__":
    main()
