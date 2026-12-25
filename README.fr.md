# KamaKit Helper

*[English version](README.md)*

KamaKit Helper est un petit programme Windows gratuit qui relie Dofus à votre compte [KamaKit](https://kamakit.com). Pendant que vous
jouez, il tient vos pages KamaKit à jour (quêtes, inventaire et banque, succès, prix que vous consultez à l'hôtel de vente) et affiche
un guide de quête par-dessus le jeu.

Voici son code source complet. Vous pouvez lire exactement ce qu'il fait, et compiler le programme vous-même au lieu de le télécharger.

## Ce qu'il fait, et ce qu'il ne fait jamais

| Il fait | Il ne fait jamais |
|---|---|
| Lire le trafic réseau du jeu sur votre ordinateur, sans le modifier | Envoyer quoi que ce soit au jeu, cliquer ou taper à votre place |
| Envoyer ce qui a changé (quêtes, objets, succès, prix vus) à votre compte KamaKit | Voir ou envoyer votre mot de passe Dofus ou votre connexion |
| Afficher un guide par-dessus le jeu : l'étape de quête, des flèches, des fiches d'objets, la mise en évidence des ressources | Enregistrer le trafic du jeu sur le disque |
| Copier une commande `/travel` ou un nom d'objet dans le presse-papiers quand vous cliquez dessus | Se mettre à jour tout seul ou télécharger du code |

**Pourquoi il demande les droits d'administrateur :** Windows ne laisse qu'un administrateur lire le trafic réseau. Le Helper lit le
trafic du jeu avec les sockets bruts de Windows (`src/kamakit/helper/live.py`) ; aucun pilote à installer. Pour trouver la
connexion au serveur du jeu, il demande aussi à Windows quelles connexions Dofus a ouvertes (`src/kamakit/helper/connections.py`).

**Le seul réglage de Windows qu'il change :** à chaque démarrage, il remplace les règles entrantes du Pare-feu Windows pour ce fichier
par une règle qui l'autorise, nommée `KamaKit Helper` (`src/kamakit/helper/firewall.py`). Sans elle, Windows peut cacher ce que le jeu
reçoit. La règle ne concerne que ce programme, et le Helper n'accepte aucune connexion. Pour la supprimer, en administrateur :
`netsh advfirewall firewall delete rule name="KamaKit Helper"`.

**Ce qu'il envoie, et où :** uniquement au site KamaKit auquel vous l'avez relié (`https://kamakit.com` par défaut), avec le jeton de
votre compte. Le jeton est enregistré dans `%APPDATA%\KamaKit\helper.json`, un dossier que les autres utilisateurs de Windows ne
peuvent pas lire. Vous pouvez le délier à tout moment depuis la page Compte de KamaKit. Quand il n'arrive pas à lire correctement le
jeu, il envoie aussi un court rapport du problème (les ports et types de connexion utilisés par le jeu, combien de ses messages ont été
reconnus ; jamais une adresse, un nom ni ce que vous avez tapé), que le site garde 30 jours (`src/kamakit/helper/live.py`,
`src/kamakit/helper/__main__.py`).

## L'utiliser

1. Téléchargez `KamaKitHelper.exe` sur [kamakit.com/helper](https://kamakit.com/helper), ou compilez-le vous-même (ci-dessous).
2. Lancez-le et acceptez la demande d'administrateur.
3. Votre navigateur s'ouvre : connectez-vous à KamaKit, vérifiez que le code correspond, et approuvez.
4. Connectez-vous à votre personnage dans Dofus. Le Helper vit sous forme d'icône près de l'horloge : clic droit pour les options.

## Vérifier que le téléchargement correspond à ce code

Chaque version publiée ici indique le SHA-256 du programme publié sur kamakit.com et le commit à partir duquel il a été compilé. Dans
PowerShell :

```powershell
Get-FileHash .\KamaKitHelper.exe -Algorithm SHA256
```

La valeur doit être celle des notes de version. Un programme que vous compilez vous-même fait la même chose mais n'aura pas le même
SHA-256 (les outils de compilation y inscrivent la date et les chemins).

## Le compiler vous-même (Windows)

Il vous faut [Python 3.13](https://www.python.org/downloads/) (cochez « Add python.exe to PATH » à l'installation) et ce code (le
bouton vert **Code**, puis **Download ZIP**, décompressé où vous voulez). Ensuite, dans PowerShell, dans le dossier du code :

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python build.py
```

Le programme est écrit dans `dist\KamaKitHelper.exe`, et la dernière ligne affiche son SHA-256. Cela prend une à deux minutes.

**Pour le lancer depuis le code** (développement) : `.venv\Scripts\python -m pip install pillow`, puis, dans un terminal ouvert en
administrateur, `set PYTHONPATH=src` et `.venv\Scripts\python -m kamakit.helper`. Options utiles : `--demo` (un guide d'exemple à
l'écran, sans le jeu), `--dry-run` (affiche ce qui serait envoyé au lieu de l'envoyer), `--trace` (une ligne par message du jeu),
`--help` pour toutes.

## Où se trouve quoi

| Dossier | Contenu |
|---|---|
| `src/kamakit/helper/` | le programme : démarrage, lecture du réseau, envoi au site, icône, réglages (son `__init__.py` liste chaque fichier) |
| `src/kamakit/helper/overlay/` | tout ce qui est dessiné par-dessus le jeu |
| `src/kamakit/quests/events.py` | transforme les messages du jeu en événements (quêtes, objets, succès, marché) |
| `src/kamakit/client/` | l'état du jeu suivi à partir des messages (personnage, carte, inventaire) |
| `src/kamakit/protocol/` | la lecture des messages du jeu : découpage, décodage, les noms des messages de chaque version |
| `src/kamakit/pathing/`, `economy/`, `wealth/` | géométrie et sorties des cartes ; lecture des prix ; valeur de l'inventaire |
| `build.py`, `entry.py` | la compilation du programme |

## Questions, problèmes, sécurité

Ouvrez une « issue » sur ce dépôt. Si vous trouvez un problème de sécurité, merci de ne pas publier les détails : écrivez d'abord à
l'adresse indiquée sur [kamakit.com](https://kamakit.com).

## Licence

MIT (voir [LICENSE](LICENSE)). La police Huninn est sous licence SIL Open Font License. Dofus est un jeu d'Ankama ; KamaKit n'est pas
affilié à Ankama.
