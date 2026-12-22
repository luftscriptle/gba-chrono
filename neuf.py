"""Rejouer un niveau déjà fini « comme neuf » : joyaux, CD et Keyzer redeviennent ramassables.

Le jeu décide si le Keyzer existe dès la première image du niveau, d'après la table des objets
déjà pris (gCurrentCollection). Pendant l'animation d'entrée, on efface les 6 bits du niveau dans
cette table, et on les remet dès que le niveau a démarré. Le jeu n'écrit jamais la sauvegarde
entre ces deux moments (seulement en fin de niveau, à la mort, au menu des fichiers, aux mini-jeux).
Une note sur disque permet de remettre les bits même si le chrono s'arrête entre les deux.
"""
import json

COLLECTION = 0x0A68        # gCurrentCollection[passage][niveau], 4 octets par niveau, 6 niveaux par passage
OBJETS = 0x3F              # bits : joyaux NE SE SW NW, CD, Keyzer
ENTREE = {0x10, 0x11, 0x12, 0x13}  # derniers sous-modes de la sélection : on entre dans le niveau
FICHIER = 0x0019           # fichier de sauvegarde choisi (A/B)


def adresse(passage, numero):
    return COLLECTION + passage * 24 + numero * 4


class Neuf:
    def __init__(self, jeu, note):
        self.jeu, self.note = jeu, note
        self.actif = True

    def _attente(self):
        try:
            return json.loads(self.note.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def remettre(self):
        """Remet les bits notés (OU : rien de ce qui a été pris entre-temps n'est perdu)."""
        n = self._attente()
        if not n:
            return
        d = self.jeu.lire_octets(FICHIER, 1)
        if d is not None and (d[0], self.jeu.lire_octets(0x17, 1)[0]) == (n["fichier"], n["difficulte"]):
            a = adresse(n["passage"], n["numero"])
            octet = self.jeu.lire_octets(a, 1)[0]
            if not self.jeu.ecrire_octets(a, bytes([octet | n["bits"]])):
                return
        self.note.unlink(missing_ok=True)

    def voir(self, e):
        """À appeler à chaque lecture."""
        en_attente = self.note.exists()
        if e.mode == 1 and e.sous_mode in ENTREE:
            if en_attente or not self.actif or e.numero >= 4 or e.passage >= 5:
                return
            a = adresse(e.passage, e.numero)
            octet = self.jeu.lire_octets(a, 1)[0]
            if octet & OBJETS:
                self.note.write_text(json.dumps({
                    "passage": e.passage, "numero": e.numero, "difficulte": e.difficulte,
                    "fichier": self.jeu.lire_octets(FICHIER, 1)[0], "bits": octet & OBJETS}), encoding="utf-8")
                if not self.jeu.ecrire_octets(a, bytes([octet & ~OBJETS])):
                    self.note.unlink(missing_ok=True)
        elif en_attente and not (e.mode == 2 and e.sous_mode == 0):
            self.remettre()  # niveau lancé (objets chargés), ou entrée annulée
