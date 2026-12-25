"""The Helper's French (ADR 0014), keyed by the English text passed to i18n.t() or marked with i18n.N_() (see i18n.py). A plain module, so
the packaged program carries it with no data file. tests/test_helper_i18n.py lists the texts that have no French yet."""

FR = {
    # ------------------------------------------------------------------ start, link, errors (__main__.py, app.py, login.py, live.py)
    "KamaKit Helper is already running: look for its icon in the notification area, next to the clock. To start another version, quit that one first: right-click its icon, then Quit KamaKit Helper.":
        "KamaKit Helper est déjà lancé : son icône est dans la zone de notification, à côté de l'horloge. Pour lancer une autre version, quittez d'abord celle-ci : clic droit sur son icône, puis Quitter KamaKit Helper.",
    "KamaKit Helper is linked": "KamaKit Helper est relié",
    "It runs from the icon next to the clock (right-click it for options). Now log in to your character in the game, or go back to the character list and choose it again.":
        "Il fonctionne depuis l'icône à côté de l'horloge (clic droit pour les options). Connectez-vous maintenant à votre personnage dans le jeu, ou revenez à la liste des personnages et choisissez-le à nouveau.",
    "KamaKit Helper stopped because of an error. The details are in the log: {path}":
        "KamaKit Helper s'est arrêté à cause d'une erreur. Les détails sont dans le journal : {path}",
    "KamaKit Helper could not be linked: {reason}. Start it again to get a new code.":
        "KamaKit Helper n'a pas pu être relié : {reason}. Relancez-le pour obtenir un nouveau code.",
    "Link KamaKit Helper": "Relier KamaKit Helper",
    "Your browser opened. Check that the code is {code}, then approve.": "Votre navigateur s'est ouvert. Vérifiez que le code est {code}, puis approuvez.",
    "Restarting to link a different account…": "Redémarrage pour relier un autre compte…",
    "Windows would not change that.": "Windows a refusé ce changement.",
    "Starting with Windows is for the downloaded program.": "Le lancement avec Windows est réservé au programme téléchargé.",
    "Run it with --login to link another account.": "Lancez-le avec --login pour relier un autre compte.",
    "It will start when you log in to Windows.": "Il se lancera à l'ouverture de votre session Windows.",
    "It will no longer start with Windows.": "Il ne se lancera plus avec Windows.",
    "Could not watch the network ({errors}). Run KamaKit Helper as administrator: right-click, Run as administrator.":
        "Impossible de surveiller le réseau ({errors}). Lancez KamaKit Helper en administrateur : clic droit, Exécuter en tant qu'administrateur.",
    "The capture did not start. Run KamaKit Helper as administrator (right-click, Run as administrator). With --iface the capture also needs Npcap.":
        "La capture n'a pas démarré. Lancez KamaKit Helper en administrateur (clic droit, Exécuter en tant qu'administrateur). Avec --iface, la capture demande aussi Npcap.",
    "no network address": "aucune adresse réseau",
    "the code expired before it was approved": "le code a expiré avant d'être approuvé",
    "the site answered HTTP {code}": "le site a répondu HTTP {code}",
    "cannot reach the site ({reason})": "impossible de joindre le site ({reason})",
    "the link failed": "la liaison a échoué",
    "you refused the link": "vous avez refusé la liaison",
    "the code expired": "le code a expiré",

    # ------------------------------------------------------------------ tray icon (menu.py)
    "never": "jamais",
    "{n} s ago": "il y a {n} s",
    "{n} min ago": "il y a {n} min",
    "{n} h ago": "il y a {n} h",
    "KamaKit Helper: waiting for you to approve the link": "KamaKit Helper : en attente de votre approbation",
    "KamaKit Helper: not linked": "KamaKit Helper : non relié",
    "KamaKit Helper: connected · {character}": "KamaKit Helper : connecté · {character}",
    "KamaKit Helper: connected": "KamaKit Helper : connecté",
    "KamaKit Helper: cannot reach kamakit.com": "KamaKit Helper : kamakit.com injoignable",
    "KamaKit Helper: starting": "KamaKit Helper : démarrage",
    "Waiting for you to approve the link in your browser…": "En attente de votre approbation dans le navigateur…",
    "Linked to {account}": "Lié à {account}",
    "Linked to your KamaKit account": "Lié à votre compte KamaKit",
    "KamaKit: connected": "KamaKit : connecté",
    "KamaKit: cannot be reached, will retry": "KamaKit : injoignable, nouvel essai bientôt",
    "KamaKit: connecting…": "KamaKit : connexion…",
    "Character: {name}": "Personnage : {name}",
    "Game: seen, but this game version is new: KamaKit Helper needs an update":
        "Jeu : détecté, mais cette version du jeu est nouvelle : KamaKit Helper doit être mis à jour",
    "Game: seen, waiting for you to log in to a character": "Jeu : détecté, en attente de la connexion d'un personnage",
    "Game: watching, not seen yet": "Jeu : en surveillance, pas encore détecté",
    "Last update sent: {when}": "Dernier envoi : {when}",
    "Settings…": "Paramètres…",
    "Open KamaKit": "Ouvrir KamaKit",
    "My quests": "Mes quêtes",
    "Helper page": "Page du Helper",
    "Start with Windows": "Lancer avec Windows",
    "Link a different account": "Relier un autre compte",
    "Open the log": "Ouvrir le journal",
    "Quit KamaKit Helper": "Quitter KamaKit Helper",

    # ------------------------------------------------------------------ Settings window (settings.py, hotkeys.py, i18n.py)
    "KamaKit Helper settings": "Paramètres de KamaKit Helper",
    "Version {version}": "Version {version}",
    "Status": "État",
    "Status unavailable ({error})": "État indisponible ({error})",
    "Language": "Langue",
    "Automatic (account language)": "Automatique (langue du compte)",
    "Keyboard shortcuts": "Raccourcis clavier",
    "They work while the game is in front. Click a key, then press the new one (Esc cancels).":
        "Ils fonctionnent quand le jeu est au premier plan. Cliquez sur une touche, puis appuyez sur la nouvelle (Échap pour annuler).",
    "Reset to defaults": "Rétablir les valeurs par défaut",
    "Close": "Fermer",
    "Press a key…": "Appuyez sur une touche…",
    "Show or hide the Quest Tracker": "Afficher ou masquer le suivi de quêtes",
    "Show or hide Perceptor Watch": "Afficher ou masquer la veille percepteurs",
    "Show or hide the Macros window": "Afficher ou masquer la fenêtre des macros",
    "Your paste key in the game (it copies the next list item)": "Votre touche coller dans le jeu (copie l'objet suivant de la liste)",
    "{key} cannot be used: choose F1 to F12, a letter or a digit, with Ctrl, Alt or Shift if you like":
        "{key} n'est pas utilisable : choisissez F1 à F12, une lettre ou un chiffre, avec Ctrl, Alt ou Maj si vous voulez",
    "{key} is already used to {action}": "{key} sert déjà à {action}",
    "{key} alone would fire while you type in the game's chat: add Ctrl, Alt or Shift":
        "{key} seul se déclencherait pendant que vous écrivez dans le chat du jeu : ajoutez Ctrl, Alt ou Maj",

    # ------------------------------------------------------------------ quest tracker over the game (overlay/window.py, model.py)
    "A firewall or antivirus hides the game from KamaKit": "Un pare-feu ou un antivirus cache le jeu à KamaKit",
    "Game: its replies are hidden by a firewall or antivirus": "Jeu : ses réponses sont cachées par un pare-feu ou un antivirus",
    "Your firewall or antivirus hides the game's replies from KamaKit Helper. Allow KamaKitHelper.exe in it, then log in to the game again.":
        "Votre pare-feu ou votre antivirus cache les réponses du jeu à KamaKit Helper. Autorisez-y KamaKitHelper.exe, puis reconnectez-vous au jeu.",
    "Please relogin to sync with KamaKit": "Reconnectez-vous pour synchroniser avec KamaKit",
    "Press {key} to show the Quest Tracker": "Appuyez sur {key} pour afficher le suivi de quêtes",
    "No quest watched. Press the target\nbutton on a quest in the dashboard.": "Aucune quête suivie. Cliquez sur la cible\nd'une quête sur le site.",
    "{name} · lvl {level}": "{name} · Niv. {level}",
    " (Complete {quest})": " (Terminer {quest})",
    "Quest line finished: every quest in {area} is done. Select a new quest on the website.":
        "Suite de quêtes terminée : toutes les quêtes de {area} sont faites. Choisissez une nouvelle quête sur le site.",
    "Open this quest's page on the Dofus Wiki": "Ouvrir la page de cette quête sur le Dofus Wiki",
    "Hide the quest tracker. Press {key} in the game to bring it back.": "Masquer le suivi de quêtes. Appuyez sur {key} dans le jeu pour le réafficher.",
    "Calibrate the arrows. Click on the characters or NPCs it asks for, so the arrows line up with the game.":
        "Calibrer les flèches. Cliquez sur les personnages ou PNJ demandés, pour aligner les flèches sur le jeu.",
    "Arrows over NPCs, doors and map exits: shown. Click to hide them.": "Flèches sur les PNJ, portes et sorties de carte : affichées. Cliquez pour les masquer.",
    "Arrows over NPCs, doors and map exits: hidden. Click to show them.": "Flèches sur les PNJ, portes et sorties de carte : masquées. Cliquez pour les afficher.",
    "Copy each step's /travel coordinates to the clipboard automatically: on. Click to turn it off.":
        "Copie auto des coordonnées /travel de chaque étape dans le presse-papiers : activée. Cliquez pour la couper.",
    "Copy each step's /travel coordinates to the clipboard automatically: off. Click to turn it on.":
        "Copie auto des coordonnées /travel de chaque étape dans le presse-papiers : coupée. Cliquez pour l'activer.",
    "You started a new quest": "Vous avez commencé une nouvelle quête",
    "Switch the guide to it?": "Suivre cette quête dans le guide ?",
    "Yes": "Oui",
    "No": "Non",
    "your character": "votre personnage",
    "an NPC": "un PNJ",
    "Calibrating": "Calibrage",
    "Calibrating {n}/{total}: click the feet of {target}": "Calibrage {n}/{total} : cliquez sur les pieds de {target}",
    "Left click: place   ·   Right click: save and finish   ·   Middle click: cancel":
        "Clic gauche : placer   ·   Clic droit : enregistrer et terminer   ·   Clic molette : annuler",

    # ------------------------------------------------------------------ item and monster cards (overlay/window.py, overlay/items.py)
    "Loading…": "Chargement…",
    "Loading monster…": "Chargement du monstre…",
    "Item {id}": "Objet {id}",
    "Craft": "Craft",
    "level {level}": "niveau {level}",
    "Level {level}": "Niv. {level}",
    "You own {n}": "Vous en avez {n}",
    "You own none": "Vous n'en avez aucun",
    "RECIPE": "RECETTE",
    "NEED": "REQUIS",
    "OWNED": "POSSÉDÉ",
    "{bonus}% zone": "{bonus} % zone",
    "* Default zone bonus": "* Bonus de zone par défaut",
    "Area unknown": "Zone inconnue",
    "Zone bonus {bonus}%": "Bonus de zone {bonus} %",
    "Zone bonus {bonus}% (default)": "Bonus de zone {bonus} % (par défaut)",
    "unknown": "inconnu",
    "Unknown": "Inconnu",
    "Average level {level}": "Niveau moyen {level}",
    "Kamas/Hour": "Kamas/heure",
    "Special encounter · excluded from Farm estimates": "Rencontre spéciale · exclue des estimations de farm",
    "TOP DROPS": "MEILLEURS DROPS",
    "DROP %": "DROP %",
    "KAMAS/HOUR": "KAMAS/HEURE",
    "{kamas}/h": "{kamas}/h",
    "No priced resource or consumable drops.": "Aucune ressource ni consommable avec un prix parmi les drops.",

    # ------------------------------------------------------------------ Perceptor Watch (overlay/perceptors.py, overlay/window.py)
    "Perceptor Watch": "Veille percepteurs",
    "Press {key} to show Perceptor Watch": "Appuyez sur {key} pour afficher la veille percepteurs",
    "Position": "Position",
    "Kamas": "Kamas",
    "Pods": "Pods",
    "+{n} more": "+{n} autres",

    # ------------------------------------------------------------------ Macros (overlay/macros.py, overlay/macrowin.py)
    "New macro": "Nouvelle macro",
    "Edit macro": "Modifier la macro",
    "Command (copied when you click the icon)": "Commande (copiée quand vous cliquez sur l'icône)",
    "Save": "Enregistrer",
    "Cancel": "Annuler",
    "Delete": "Supprimer",
    "Symbols": "Symboles",
    "Equipment": "Équipements",
    "Resources": "Ressources",
    "Consumables": "Consommables",
    "Runes": "Runes",
    "Generic": "Divers",

    # resource highlight (helper/gathering.py)
    "Switch the resource highlight on or off": "Activer ou couper la mise en évidence des ressources",
    "Resource highlight on ({key})": "Mise en évidence des ressources activée ({key})",
    "Resource highlight off ({key})": "Mise en évidence des ressources coupée ({key})",
    "Lv {level}": "Niv. {level}",
}
