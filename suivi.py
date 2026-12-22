"""Transforme les photos de la RAM en essais chronométrés, image par image."""
import struct
from collections import deque

IPS = 59.7275  # images par seconde d'une GBA
IMG = struct.Struct("<HBBHHHB")  # graine, image, salle, x, y, touches, compte-dans-le-chrono

M_SELECTION, M_NIVEAU, M_PAUSE, M_QUITTER, M_BOUTIQUE = 1, 2, 4, 5, 7
DANS_NIVEAU = {M_NIVEAU, M_PAUSE, M_QUITTER, M_BOUTIQUE}
REUSSI, ECHEC, ABANDON = "reussi", "echec", "abandon"


class Essai:
    def __init__(self, passage, numero, difficulte):
        self.cle = (passage, numero, difficulte)
        self.images = bytearray()
        self.vues = []          # par image : id de l'image vidéo (video.Magasin), ou None
        self.comptees = 0
        self.parti = False      # Wario est-il contrôlable ?
        self.chargements = 0    # savestates chargées pendant l'essai
        self.manquees = 0       # images non vues (touches recopiées)
        self.resultat = None
        self.joyaux, self.cd, self.keyzer = 0, False, False  # pris pendant cette run
        self.deja = False       # des objets étaient déjà dans la sauvegarde

    def __len__(self):
        return len(self.images) // IMG.size

    @property
    def avec_objets(self):
        """Les boss et le Golden Passage n'ont ni joyaux à trouver ni Keyzer."""
        return self.cle[1] < 4 and self.cle[0] != 5

    @property
    def complet(self):
        return not self.avec_objets or (self.joyaux == 4 and self.keyzer)

    @property
    def manque(self):
        if self.complet:
            return ""
        if self.deja:
            return "objets déjà dans la sauvegarde"
        return ", ".join([f"{self.joyaux}/4 joyaux"] * (self.joyaux < 4) + ["pas de clé"] * (not self.keyzer))

    def noter_objets(self, e):
        self.joyaux = sum(j in (1, 2) for j in e.joyaux)
        self.cd, self.keyzer = e.cd in (1, 2), e.keyzer == 1
        self.deja = 3 in e.joyaux or e.keyzer == 2

    def __bool__(self):
        return True  # un essai encore vide existe quand même

    @property
    def temps(self):
        return self.comptees / IPS

    def ajouter(self, n, e, compte, vue=None):
        self.vues.append(vue)
        self.images += IMG.pack((e.graine - n) & 0xFFFF, (e.image - n) & 0xFF, e.salle, e.x, e.y, e.touches, compte)
        self.comptees += compte

    def chercher(self, e):
        """(indice de la dernière image connue avant l'état e, écart en images), ou None.

        Graine et compteur avancent ensemble entre deux tirages : le couple sert d'empreinte."""
        for ecart in (1, 2, 3, 4, 5, 6, 0):  # 0 : tirage (déterministe) pile après le chargement
            motif = struct.pack("<HB", (e.graine - ecart) & 0xFFFF, (e.image - ecart) & 0xFF)
            pos = self.images.rfind(motif)
            while pos >= 0:
                if pos % IMG.size == 0:
                    _, _, salle, x, y, _, _ = IMG.unpack_from(self.images, pos)
                    if salle == e.salle and abs(x - e.x) < 256 and abs(y - e.y) < 256:
                        i = pos // IMG.size
                        return (i, ecart) if ecart else (max(i - 1, 0), 1)
                pos = self.images.rfind(motif, 0, pos + 2)
        return None

    def reprendre_a(self, i):
        """Copie de l'essai coupée juste après l'image i."""
        c = Essai(*self.cle)
        c.images = self.images[:(i + 1) * IMG.size]
        c.vues = self.vues[:i + 1]
        c.comptees = sum(c.images[IMG.size - 1::IMG.size])
        c.parti = c.comptees > 0
        c.chargements, c.manquees = self.chargements + 1, self.manquees
        return c


class Suivi:
    """Appeler `voir(etat, instant)` le plus souvent possible. Renvoie un Essai quand il se termine."""

    def __init__(self, anciens=()):
        self.essai = None
        self.anciens = deque(anciens, maxlen=60)  # pour retrouver l'origine d'une savestate
        self.prec = None
        self.t_prec = 0.0
        self.vue = None  # dernière image vidéo capturée, donnée par le lecteur
        self.en_pause = False

    def _finir(self, resultat):
        essai, self.essai = self.essai, None
        if not essai:
            return None
        essai.resultat = resultat
        if len(essai):
            self.anciens.append(essai)
        return essai if essai.parti else None

    def _origine(self, e, n):
        """Cherche dans l'essai en cours puis les n derniers d'où vient l'état e."""
        cle = (e.passage, e.numero, e.difficulte)
        for a in ([self.essai] if self.essai else []) + list(self.anciens)[::-1][:n]:
            if a.cle == cle and (trouve := a.chercher(e)):
                return a, *trouve
        return None

    def _charger(self, e, origine):
        """Savestate chargée : l'essai reprend à ce moment-là, ou s'arrête si l'origine est inconnue."""
        fini = self._finir(ABANDON)
        if origine:
            a, i, ecart = origine
            self.essai = a.reprendre_a(i)
            self.en_pause = e.mode != M_NIVEAU or bool(e.pause)
            return self._avancer(e, ecart) or fini
        return fini

    def voir(self, e, t, vue=None):
        self.vue = vue
        p, dt = self.prec, t - self.t_prec
        self.t_prec = t
        if p is None:
            self.prec = e
            return None
        avance = (e.image - p.image) & 0xFF
        if avance == 0:
            return None  # même image (ou émulateur en pause)
        self.prec = e
        if dt > 2:  # PC figé : le compteur a pu faire plusieurs tours
            avance += 256 * max(0, round((dt * IPS - avance) / 256))

        # Marge large pour l'avance rapide ; au-delà, c'est une savestate.
        if avance > 8 + dt * 60 * 20:
            return self._charger(e, self._origine(e, 60) if e.mode in DANS_NIVEAU else None)
        if p.mode == M_SELECTION and e.mode == M_NIVEAU:
            fini = self._finir(ABANDON)
            self.essai = Essai(e.passage, e.numero, e.difficulte)
            self.en_pause = False
            self._avancer(e, 1)
            return fini
        # Graine qui saute : tirage aléatoire, ou savestate tombée par hasard sur un compteur proche.
        if (e.graine - p.graine - avance) & 0xFFFF and e.mode in DANS_NIVEAU and (o := self._origine(e, 8)):
            a, i, _ = o
            # Si l'image d'avant est aussi la même, on rejoue juste une séquence déjà vue : rien n'a été chargé.
            if IMG.unpack_from(a.images, i * IMG.size)[:2] != (p.graine, p.image):
                return self._charger(e, o)
        return self._avancer(e, avance)

    def _avancer(self, e, avance):
        s = self.essai
        if not s:
            return None
        if e.mode not in DANS_NIVEAU:
            return self._finir(ABANDON)

        if e.mode == M_NIVEAU and e.sous_mode == 6:
            # Deuxième image de la sortie : le type de sortie est forcément à jour.
            if self.sortie_vue:
                if e.sortie in (2, 5):
                    return self._finir(REUSSI)
                if e.sortie in (0, 1, 3, 4):
                    return self._finir(ECHEC)
            self.sortie_vue = True
            s.noter_objets(e)
            return None
        self.sortie_vue = False

        if not s.parti and e.mode == M_NIVEAU and e.sous_mode == 2 and e.attente == 0:
            s.parti = True
        if e.mode in (M_PAUSE, M_QUITTER) or e.pause or e.sous_mode == 7 and e.mode == M_NIVEAU:
            self.en_pause = True
        elif e.mode == M_NIVEAU and e.sous_mode == 2:
            self.en_pause = False

        compte = int(s.parti and not self.en_pause)
        s.manquees += avance - 1
        for i in range(avance - 1, -1, -1):
            s.ajouter(i, e, compte, self.vue)
        return None

    sortie_vue = False
