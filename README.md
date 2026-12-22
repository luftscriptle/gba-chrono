# Chrono Wario Land 4, à plusieurs

Chronomètre chaque niveau de Wario Land 4 (GBA, dans le mGBA de RomStation), garde les records avec le nom du joueur,
et filme les runs. Fait pour se passer la manette sur un même PC.

## Installer (Windows)

Le plus simple : ouvrir ce dossier dans Claude Code et écrire **« installe tout »**. Claude suit `CLAUDE.md`.

À la main :

1. Installer [RomStation](https://www.romstation.fr), y télécharger Wario Land 4 (**USA/Europe**, pas le patch FR) et le
   lancer une fois. Le jeu n'est pas fourni ici.
2. Installer Python 3.9 ou plus récent, 64 bits.
3. Dans ce dossier : `python installer.py --joueur Prénom1 Prénom2`
4. Lancer **« Wario Land 4 + chrono »** depuis le Bureau.

## Jouer à plusieurs

Avant de passer la manette, hors d'un niveau : **L + R + Select** passe au joueur suivant (ou Ctrl+Alt+J au clavier).
L'overlay affiche en haut qui joue. Chacun garde son meilleur temps et son replay sur chaque niveau.

Deux PC sur la même box ? Cocher « Partager les records avec un autre PC » dans le tableau des deux, et autoriser Python
dans l'alerte du pare-feu.

Un temps ne compte comme record qu'avec les 4 joyaux et la clé (sauf boss et Golden Passage). Les difficultés sont séparées.

| Raccourci | Effet |
|---|---|
| Ctrl+Alt+J | joueur suivant |
| Ctrl+Alt+N | corriger qui a fait la dernière run, ou ajouter un nom |
| Ctrl+Alt+O | overlay / tableau complet |
| Ctrl+Alt+P | overlay à gauche / à droite |
