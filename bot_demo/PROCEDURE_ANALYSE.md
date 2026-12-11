# Procédure d'analyse automatique (Claude)

Cette procédure est suivie à chaque lancement programmé. Tout se fait en français.

## Étapes
1. Lire `bot_demo/METHODE_ALMOU.md` en entier. Ces règles priment sur tout le reste.
2. Lire `bot_demo/etat_bot.json` : si la semaine est bloquée (2 gagnants, 2 perdants ou 3 trades), ne créer AUCUN plan. Noter seulement l'analyse dans le journal.
3. Lire `bot_demo/plans.json` :
   - ne jamais modifier un plan `ouvert` ;
   - un plan `en_attente` depuis plus de 72 h : passer son statut à `expire` ;
   - un plan `en_attente` toujours valable : le laisser tel quel (ne pas le recréer).
4. Pour chaque indice de `bot_demo/donnees/` (R_10, R_25, R_50, R_75, R_100) sans plan actif :
   - installer matplotlib si besoin (`pip install matplotlib --break-system-packages`) ;
   - depuis `bot_demo/`, lancer `python graphique.py <symbole> D1 --nb 200` puis regarder l'image ;
   - D1 : tendance de fond, zone de départ, zone visée (au moins 2 réactions sur les clôtures). Pas de direction claire ou prix déjà dans la zone visée -> pas de plan ;
   - lancer `python graphique.py <symbole> H1 --nb 150`, repérer l'impulsion mère, puis relancer avec `--fibo <début> <fin>` ;
   - H1 : zone 0,5-0,618 + ancienne zone de réaction (clôtures), SMA 50 du bon côté, le prix doit être en retracement (pas en pleine impulsion) ;
   - stop derrière le dernier pic/creux, TP à RR 3 sans dépasser la zone D1 visée, niveau BE = dernier creux/sommet du retracement, niveau d'annulation = zone suivante.
   - Si et seulement si toutes les cases sont cochées : ajouter le plan dans `plans.json` (format décrit dans METHODE_ALMOU.md, `cree_ts` = epoch actuel, `analyse` rédigée en français, clair et court).
5. Ajouter en haut de `bot_demo/journal_analyses.md` un court compte rendu daté (heure du Niger) : pour chaque indice, la décision et la raison en une ou deux lignes.
6. Enregistrer et pousser : `git add bot_demo/plans.json bot_demo/journal_analyses.md`, message « analyse Claude <date> », puis `git pull --rebase` et `git push`. Ne pousser que ces fichiers.

## Rappels
- Dans le doute, pas de plan. Mieux vaut rater un trade que d'en prendre un mauvais.
- Un seul plan actif par indice.
- Le bot annonce lui-même les nouveaux plans sur Telegram.
- Compte DÉMO uniquement.
