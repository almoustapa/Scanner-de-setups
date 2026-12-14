# Méthode d'Almou — consignes pour l'analyse automatique de Claude

Ce fichier est relu par Claude AVANT chaque analyse automatique.
Toutes les cases sont obligatoires. Dans le doute, PAS de plan.

## 1. Cadre
- Démo uniquement tant qu'Almou n'a pas validé le passage au réel.
- Risque 1,5 % par trade (2 % maximum). Objectif RR 3.
- Compte DÉMO : 3 trades maximum PAR JOUR (heure du Niger) : 2 gagnants = journée finie, 2 perdants = journée finie, 1 + 1 = un 3e trade.
  (En réel, la règle d'Almou reste 3 trades maximum par SEMAINE.)
- Ne pas créer de plan si la journée est bloquée (voir etat_bot.json, clé = date du jour).

## 2. D1 : seulement la direction
- Tendance de fond : sommets et creux (plus hauts = haussier, plus bas = baissier).
- Zone d'où le prix est parti, zone qu'il cherche à atteindre.
- Une zone est valable si le prix y a réagi au moins 2 fois (repérée sur les CLÔTURES).
- Baissier = ventes uniquement. Haussier = achats uniquement.
- Si le prix est déjà dans la zone visée, ou au milieu d'un range sans direction : PAS de plan.
- Le Fibonacci ne se trace JAMAIS en D1.

## 2 bis. Deuxième combinaison : H4 puis M15
- Si la combinaison D1 -> H1 ne donne RIEN sur un actif, essayer H4 -> M15.
- H4 joue le rôle du D1 : tendance de fond, zone de départ, zone visée (au moins 2 réactions sur les clôtures).
- M15 joue le rôle du H1 : Fibonacci sur l'impulsion mère en M15, zone 0,5-0,618 + ancienne zone de réaction, SMA 50 du bon côté, confirmation par le corps (englobante, étoile ou succession de 2-3 bougies).
- Le plan porte alors "unite": "M15" (sinon "unite": "H1"). Le TP ne dépasse pas la zone H4 visée.
- Mêmes règles de risque, de BE et d'annulation.

## 3. H1 : la configuration
- Jamais d'entrée pendant une impulsion : on attend le retracement.
- Fibonacci tracé sur l'IMPULSION MÈRE en H1 (du début à la fin de l'impulsion qui a précédé le retracement).
- Zone d'entrée : entre 0,5 et 0,618, idéalement sur une ancienne zone de réaction (petit range) repérée sur les clôtures.
- Autre configuration valable : cassure d'une zone d'accumulation dans le sens de la tendance.
- Cassure puis retest (règle d'Almou, 14/12) : un support cassé devient résistance (et l'inverse). Almou N'ENTRE PAS au retest de l'ancien niveau. Après le retest, il repère la petite zone de MÈCHES qui s'est formée juste sous le niveau cassé (au-dessus pour un achat). La "ligne" du plan = le bout de ces mèches. Entrée quand le prix casse ces mèches par le corps ; stop AU-DESSUS de toute la zone de mèches du retest (au-dessus du plus haut des mèches de cette zone, petite marge comprise ; en dessous pour un achat), pas seulement derrière le dernier petit pic ; TP à RR 3 dans la zone visée.
  Exemple V50 du 13/12 : niveau cassé 80,40 ; zone de mèches 79,19-79,29 ; entrée 78,97 (clôture 11h) ; zone de mèches du retest 80,56-80,71 (12/12 22h - 13/12 08h) -> stop 80,80 ; TP RR 3 = 73,48 (dans la zone visée 73-75). Correction d'Almou du 14/12 : stop au-dessus de cette zone, pas à 80,56.
- SMA 50 du bon côté (sous le prix pour un achat, au-dessus pour une vente).
- Tracé d'une zone : ligne sur les clôtures (graphique en ligne), puis zone jusqu'au bout des mèches.

## 4. Entrée (exécutée par le bot)
- Séquence : le prix dépasse la zone (souvent jusqu'au 0,786), la réintègre, puis la zone est cassée PAR LE CORPS dans le sens de la tendance -> entrée à la clôture.
- Confirmations valables (ebook, chapitre 7, et précision d'Almou du 14/12) :
  1. une englobante ;
  2. une étoile du matin (achat) ou du soir (vente) ;
  3. une succession de 2 à 3 bougies franches dans le sens du trade qui cassent la zone par leurs corps.
- Ne compte PAS : des mèches, des petites bougies d'hésitation.
- Les mèches ne comptent jamais pour une cassure ou une confirmation (elles servent seulement à tracer les zones).
- Si la confirmation clôture trop loin (RR < 3), on attend un retest.

## 5. Gestion
- Stop derrière le dernier pic (ou creux).
- TP : RR 3, sans dépasser la zone D1 visée (on peut viser la zone elle-même).
- Break-even : niveau = dernier creux du retracement (vente) ou dernier sommet (achat), mèche comprise ; validé quand le CORPS d'une bougie H1 clôture au-delà.
- Après le BE : on ne touche plus à rien, BE ou TP.
- Annulation : si le prix continue jusqu'à la zone suivante AVANT l'entrée, le plan est annulé. On ne déplace pas le stop pour garder un plan.

## 6. Format d'un plan (plans.json)
```
{"id": "R_25-AAAA-MM-JJ", "nom": "Volatility 25 (V25)", "symbole": "R_25",
 "sens": "achat" | "vente", "ligne": <ligne de déclenchement>, "stop": ..., "tp": ...,
 "be": <niveau BE>, "annulation": <zone qui annule>, "rr_min": 3.0, "risque_pct": 1.5,
 "unite": "H1" | "M15",
 "statut": "en_attente", "cree_ts": <epoch actuel>, "analyse": "<explication en français>"}
```
- Un seul plan actif par indice. Ne jamais modifier un plan "ouvert".
- Un plan en_attente depuis plus de 72 h sans déclenchement : le marquer "expire".
