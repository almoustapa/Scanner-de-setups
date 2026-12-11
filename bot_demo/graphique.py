#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Outil d'analyse pour Claude : dessine les bougies (D1 ou H1) d'un indice
avec la SMA 50, les sommets/creux et, en option, un Fibonacci.

Exemples :
  python graphique.py R_25 D1
  python graphique.py R_25 H1 --nb 150 --fibo 3018 3156
Sortie : graphiques/<symbole>_<unite>.png + un résumé texte des sommets/creux.
"""
import json
import os
import sys
import datetime as dt

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def charger(sym, tf):
    with open(f"donnees/{sym}_{tf}.json", encoding="utf-8") as f:
        d = json.load(f)
    return [dict(zip(["t", "o", "h", "l", "c"], b)) for b in d["bougies"]]


def pivots(bg, n=3):
    hauts, bas = [], []
    for i in range(n, len(bg) - n):
        fen = bg[i - n:i + n + 1]
        if bg[i]["h"] == max(b["h"] for b in fen):
            hauts.append(i)
        if bg[i]["l"] == min(b["l"] for b in fen):
            bas.append(i)
    return hauts, bas


def main():
    args = sys.argv[1:]
    sym, tf = args[0], args[1]
    nb = int(args[args.index("--nb") + 1]) if "--nb" in args else 150
    fibo = None
    if "--fibo" in args:
        k = args.index("--fibo")
        fibo = (float(args[k + 1]), float(args[k + 2]))

    tout = charger(sym, tf)
    sma = [None] * len(tout)
    for i in range(49, len(tout)):
        sma[i] = sum(b["c"] for b in tout[i - 49:i + 1]) / 50
    bg, sma = tout[-nb:], sma[-nb:]

    fig, ax = plt.subplots(figsize=(16, 8), dpi=90)
    for i, b in enumerate(bg):
        coul = "#26a69a" if b["c"] >= b["o"] else "#ef5350"
        ax.plot([i, i], [b["l"], b["h"]], color=coul, lw=0.8)
        ax.add_patch(plt.Rectangle((i - 0.35, min(b["o"], b["c"])), 0.7,
                                   max(abs(b["c"] - b["o"]), 1e-9), color=coul))
    ax.plot(range(len(bg)), [s if s else float("nan") for s in sma], color="red", lw=1.2, label="SMA 50")

    hauts, bas = pivots(bg)
    for i in hauts:
        ax.annotate(f"{bg[i]['h']:.2f}", (i, bg[i]["h"]), fontsize=7, color="#555", ha="center", va="bottom")
    for i in bas:
        ax.annotate(f"{bg[i]['l']:.2f}", (i, bg[i]["l"]), fontsize=7, color="#555", ha="center", va="top")

    if fibo:
        a, b = fibo
        for niv, coul in ((0, "gray"), (0.5, "green"), (0.618, "teal"), (0.786, "c"), (1, "gray")):
            y = b - (b - a) * niv
            ax.axhline(y, color=coul, ls="--", lw=0.8)
            ax.text(0, y, f" {niv} ({y:.2f})", fontsize=8, color=coul, va="bottom")

    pas = max(1, len(bg) // 12)
    fmt = "%d/%m" if tf == "D1" else "%d/%m %Hh"
    ax.set_xticks(range(0, len(bg), pas))
    ax.set_xticklabels([dt.datetime.fromtimestamp(bg[i]["t"], dt.timezone.utc).strftime(fmt)
                        for i in range(0, len(bg), pas)], fontsize=8, rotation=30)
    ax.set_title(f"{sym} {tf} — dernière clôture {bg[-1]['c']:.4f}")
    ax.grid(alpha=0.2)
    ax.legend()
    os.makedirs("graphiques", exist_ok=True)
    sortie = f"graphiques/{sym}_{tf}.png"
    fig.tight_layout()
    fig.savefig(sortie)

    print(f"Image : {sortie}")
    print(f"Dernière clôture : {bg[-1]['c']:.4f} | SMA 50 : {sma[-1]:.4f}" if sma[-1] else "")
    print("Derniers sommets :", [(dt.datetime.fromtimestamp(bg[i]['t'], dt.timezone.utc).strftime(fmt), round(bg[i]['h'], 4)) for i in hauts[-6:]])
    print("Derniers creux   :", [(dt.datetime.fromtimestamp(bg[i]['t'], dt.timezone.utc).strftime(fmt), round(bg[i]['l'], 4)) for i in bas[-6:]])


if __name__ == "__main__":
    main()
