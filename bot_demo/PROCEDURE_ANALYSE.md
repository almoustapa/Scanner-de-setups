# Procédure d'analyse automatique (Claude)

Cette procédure est suivie à chaque lancement programmé. Tout se fait en français.

## Étapes
0. Rafraîchir les données (la planification automatique de GitHub n'est pas fiable) :
   - lancer l'export : `gh api -X POST repos/almoustapa/Scanner-de-setups/actions/workflows/bot_demo.yml/dispatches -f ref=main -f 'inputs[export]=true'` ;
   - attendre la fin de l'exécution (vérifier toutes les 30 s avec `gh api "repos/almoustapa/Scanner-de-setups/actions/workflows/bot_demo.yml/runs?per_page=1" --jq '.workflow_runs[0]|.status+" "+(.conclusion//"")'`, 6 minutes au maximum) ;
   - puis `git pull --rebase` pour récupérer `bot_demo/donnees/`. Si l'export échoue, le noter dans le journal et analyser avec les données déjà présentes, à condition qu'elles aient moins de 3 heures (champ `maj`) ; sinon, pas de plan.
1. Lire `bot_demo/METHODE_ALMOU.md` en entier. Ces règles priment sur tout le reste.
2. Lire `bot_demo/etat_bot.json` (clé = date du jour, heure du Niger) : si la journée est bloquée (2 gagnants, 2 perdants ou 3 trades), ne créer AUCUN plan. Noter seulement l'analyse dans le journal.
3. Lire `bot_demo/plans.json` :
   - ne jamais modifier un plan `ouvert` ;
   - un plan `en_attente` depuis plus de 72 h : passer son statut à `expire` ;
   - un plan `en_attente` toujours valable : le laisser tel quel (ne pas le recréer).
4. Pour chaque actif de `bot_demo/donnees/` sans plan actif — V10 (1s) = 1HZ10V, V25 = R_25, V50 = R_50, V75 = R_75, V100 = R_100, EURUSD = frxEURUSD, GBPUSD = frxGBPUSD, AUDUSD = frxAUDUSD, USDJPY = frxUSDJPY, or XAUUSD = frxXAUUSD :
   - Forex : marché fermé le week-end (du vendredi 22 h au dimanche 22 h environ, heure UTC) -> pas de nouveau plan Forex pendant la fermeture ; stop exprimé en pips, 20-30 pips en général (plus large accepté sur GBPUSD ; sur USDJPY, 1 pip = 0,01), toujours derrière le dernier pic ;
   - Or (XAUUSD) : même fermeture le week-end que le Forex ; stop exprimé en dollars, toujours derrière le dernier pic ;
   - installer matplotlib si besoin (`pip install matplotlib --break-system-packages`) ;
   - depuis `bot_demo/`, lancer `python graphique.py <symbole> D1 --nb 200` puis regarder l'image ;
   - D1 : tendance de fond, zone de départ, zone visée (au moins 2 réactions sur les clôtures). Pas de direction claire ou prix déjà dans la zone visée -> pas de plan ;
   - lancer `python graphique.py <symbole> H1 --nb 150`, repérer l'impulsion mère, puis relancer avec `--fibo <début> <fin>` ;
   - H1 : zone 0,5-0,618 + ancienne zone de réaction (clôtures), SMA 50 du bon côté, le prix doit être en retracement (pas en pleine impulsion) ;
   - stop derrière le dernier pic/creux, TP à RR 3 sans dépasser la zone D1 visée, niveau BE = dernier creux/sommet du retracement, niveau d'annulation = zone suivante.
   - Si D1 -> H1 ne donne rien : refaire la même analyse en H4 -> M15 (`python graphique.py <symbole> H4 --nb 200`, puis `M15 --nb 200`, Fibonacci sur l'impulsion mère en M15). Plan avec "unite": "M15".
   - Si et seulement si toutes les cases sont cochées : ajouter le plan dans `plans.json` (format décrit dans METHODE_ALMOU.md, `cree_ts` = epoch actuel, `analyse` rédigée en français, clair et court).
5. Ajouter en haut de `bot_demo/journal_analyses.md` un court compte rendu daté (heure du Niger) : pour chaque indice, la décision et la raison en une ou deux lignes.
6. Enregistrer et pousser : `git add bot_demo/plans.json bot_demo/journal_analyses.md`, message « analyse Claude <date> », puis `git pull --rebase` et `git push`. Ne pousser que ces fichiers.

## Rappels
- Dans le doute, pas de plan. Mieux vaut rater un trade que d'en prendre un mauvais.
- Un seul plan actif par actif (indice ou paire).
- Les plans déjà en cours sur d'autres actifs (par exemple V25) restent suivis par le bot jusqu'à leur fin.
- Le bot annonce lui-même les nouveaux plans sur Telegram.
- Compte DÉMO uniquement.
