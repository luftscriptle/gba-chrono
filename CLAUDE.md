# Instructions pour Claude

Outil Windows en Python : chrono par niveau pour Wario Land 4 (GBA) dans mGBA, à plusieurs sur le même PC en se passant la manette.
Le partage entre deux PC existe, mais il est désactivé par défaut.
La personne n'est pas forcément à l'aise avec l'informatique : parle simplement, en français, et fais les étapes toi-même.

## Si on te demande d'installer

1. Demande les prénoms de ceux qui vont jouer : ils s'afficheront sur les records. Si l'un d'eux est déjà dans
   `records_depart.json` (s'il existe), reprends exactement la même orthographe.
2. `python --version`. S'il manque Python (ou si c'est < 3.9 ou 32 bits), propose
   `winget install --id Python.Python.3.12 -e`, puis utilise un nouveau terminal. Évite la version du Microsoft Store.
3. `python installer.py --joueur "Prénom1" "Prénom2"` : installe `requirements.txt`, crée deux raccourcis sur le Bureau, puis
   fait un diagnostic. `python installer.py --verifier` refait le diagnostic seul.
4. Règle chaque ligne `[!!]`. RomStation, mGBA et le jeu ne sont pas dans ce dépôt :
   - RomStation s'installe depuis romstation.fr, par la personne (compte à créer) ;
   - elle y télécharge Wario Land 4 **USA/Europe** (pas le patch FR) et le lance une fois : cela installe mGBA ;
   - ne cherche pas la ROM ailleurs. Si elle a déjà mGBA et le jeu à un autre endroit, écris
     `donnees/chemins.json` : `{"mgba": "C:/.../mGBA.exe", "rom": "C:/.../Wario Land 4.gba"}`.
5. `python -m unittest` doit passer.
6. Fais lancer « Wario Land 4 + chrono » depuis le Bureau et explique L + R + Select (joueur suivant, hors d'un niveau).

## Partage entre deux PC (facultatif)

Cocher « Partager les records avec un autre PC » dans le tableau des deux PC, et autoriser Python dans l'alerte du
pare-feu. Le tableau (Ctrl+Alt+O) doit afficher « ● 1 autre(s) PC en ligne ». Sinon, dans l'ordre :

1. Chrono ouvert sur les deux PC, à la dernière version ; même box, pas de Wi-Fi « invité », pas de VPN.
2. Pare-feu : `pythonw.exe` autorisé en entrée pour le type de réseau en cours (`Get-NetConnectionProfile`), UDP 47404.
   Toute modification du pare-feu se fait avec l'accord de la personne.
3. Donner l'adresse de l'autre PC (`ipconfig`) : chrono fermé, dans `donnees/reglages.json`, `"adresses": ["192.168.1.20"]`.
   Le faire sur un seul des deux suffit souvent.

## Code

- `chrono.pyw` fenêtre et lecture ; `overlay.py` colonne dans la bande noire ; `suivi.py` début/fin des runs ;
  `memoire.py` RAM du jeu ; `neuf.py` rejouer un niveau fini ; `video.py`, `replays.pyw` vidéos ; `base.py` SQLite ;
  `partage.py` joueurs, classement, réseau ; `chemins.py`, `lancer.pyw`, `installer.py` installation.
- `donnees/` est propre à chaque PC : ne jamais le supprimer, le copier sur un autre PC ni le mettre dans Git.
- Ne modifie pas la table `essais` sans prévoir qu'un chrono plus ancien puisse encore y écrire.
- `records_depart.json` (facultatif, hors Git) : records de départ fournis par un autre joueur, remplacés dès que leur PC d'origine est vu sur le réseau.
- Erreurs : `erreurs.log`.
