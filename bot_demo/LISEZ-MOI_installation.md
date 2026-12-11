# Bot démo — installation (environ 15 minutes)

## Comment ça fonctionne
1. **Claude analyse** (pendant vos séances, puis automatiquement 2 à 3 fois par jour) et écrit les plans dans `plans.json`.
2. **Le bot** tourne sur GitHub toutes les 30 minutes. À chaque bougie H1 clôturée :
   - il annule un plan si le prix atteint la zone d'annulation ;
   - il ouvre la position sur le **compte DÉMO** si l'englobante confirme (corps au-delà de la ligne, SMA 50 du bon côté, RR ≥ 3) ;
   - il met le break-even quand une bougie clôture au-delà du niveau BE ;
   - il respecte la règle des 3 trades par semaine ;
   - il vous prévient sur Telegram à chaque étape.
3. Il enregistre aussi les bougies D1 et H1 des V10, V25, V50, V75 et V100 dans `donnees/`, pour les analyses automatiques de Claude.

**Sécurité :** le bot refuse de trader si le compte n'est pas un compte démo. Il fait trois vérifications : la variable MODE, le type de compte et l'adresse de connexion.

---

## Étape 1 : ajouter les fichiers dans votre dépôt GitHub (celui du scanner)
1. Dans votre dépôt, cliquez sur **Add file → Upload files**.
2. Déposez le **dossier `bot_demo`** complet : `bot_demo.py`, `plans.json`, `etat_bot.json`, `requirements.txt`, `METHODE_ALMOU.md`, `graphique.py` et ce fichier.
3. Ouvrez le dossier `.github/workflows`, puis cliquez sur **Add file → Create new file**. Nommez-le `bot_demo.yml` et collez-y le contenu du fichier `bot_demo.yml`. Validez avec **Commit changes**.

## Étape 2 : créer votre accès à l'API Deriv (jeton personnel)
1. Allez sur **developers.deriv.com** et connectez-vous avec votre compte Deriv.
2. Dans le **Dashboard**, enregistrez une nouvelle application de type **PAT (Personal Access Token)**. Notez son **App ID**.
3. Générez un **jeton personnel (PAT)** avec le droit **trade**.
4. Vérifiez que vous avez un **compte démo Options** (solde virtuel de 10 000 $). Sinon, créez-le depuis votre espace Deriv.

⚠️ Ce jeton est comme un mot de passe. Ne l'envoyez à personne, pas même à Claude dans la conversation. Collez-le seulement dans les secrets GitHub (étape 3).

## Étape 3 : ajouter les secrets sur GitHub
Dans votre dépôt, ouvrez **Settings → Secrets and variables → Actions → New repository secret** :

| Nom du secret | Valeur |
|---|---|
| `DERIV_APP_ID` | l'App ID de l'étape 2 |
| `DERIV_PAT` | le jeton personnel de l'étape 2 |
| `DERIV_DEMO_ACCOUNT_ID` | (facultatif) le numéro du compte démo, par exemple DOT90004580 |

Les secrets Telegram (`TELEGRAM_BOT_TOKEN` et `TELEGRAM_CHAT_ID`) existent déjà grâce au scanner. Le bot les réutilise.

## Étape 4 : tester
1. Ouvrez l'onglet **Actions**, puis **Bot demo (execution des plans)**, puis **Run workflow**. Cochez **test** et lancez.
2. Sur Telegram, vous devez recevoir :
   - « 🤖 Test du bot démo : message reçu. »
   - « 🤖 Connexion DÉMO OK — compte DOT…, solde 10000 USD »
3. Relancez avec **simulation** coché : le bot évalue les plans V25 et V50 sans trader et affiche sa décision dans le journal.
4. C'est tout : ensuite, il tourne seul toutes les 30 minutes.

## Étape 5 : donner l'accès à Claude
Envoyez à Claude le **nom de votre dépôt** (par exemple `almou/scanner-trading`). Claude :
- se connecte au dépôt (vous validez l'accès) ;
- crée sa **tâche programmée d'analyse** (2 à 3 fois par jour) : il lit les bougies dans `donnees/`, applique `METHODE_ALMOU.md` et écrit les nouveaux plans dans `plans.json` ;
- vous envoie chaque nouveau plan sur Telegram.

---

## À savoir
- **Type de contrat :** via l'API, Deriv trade les indices synthétiques en **Multipliers**. Le bot convertit le SL et le TP (en prix) en montants en dollars. La perte au stop vaut environ 1,5 % du solde.
- **Break-even :** sur les Multipliers, le stop ne peut pas être exactement à 0. Le bot le place au niveau des frais (quelques centimes).
- **Délai :** GitHub peut lancer le bot avec 5 à 15 minutes de retard. L'entrée se fait donc parfois un peu après la clôture de la bougie.
- **Suivi :** chaque trade et chaque annulation sont enregistrés dans `plans.json` et `etat_bot.json`. On s'en servira pour repérer les lacunes et corriger.
