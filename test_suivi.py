"""Simule des parties complètes : python -m unittest"""
import ctypes
import os
import random
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from base import Base
from memoire import Etat, Jeu, k32
from neuf import Neuf, adresse
from overlay import place
from suivi import ABANDON, ECHEC, IMG, REUSSI, Suivi


class Partie:
    def __init__(self, suivi=None, depart=1000):
        self.s, self.t, self.finis = suivi or Suivi(), 0.0, []
        self.e = Etat(depart & 0xFF, depart, 4, 0, 1, 0, 2, 0, 1, 0, 0, 100, 100, 0)

    def jouer(self, n, pas=1, **ch):
        for _ in range(n):
            graine = self.e.graine + pas
            if (graine * 40503 >> 4) % 50 == 0:  # le jeu tire un nombre : la graine saute
                graine = graine * 31421 + 6927
            self.e = replace(self.e, image=(self.e.image + pas) & 0xFF, graine=graine & 0xFFFF, **ch)
            self.t += pas / 60
            for _ in range(3):  # plusieurs lectures par image
                if f := self.s.voir(self.e, self.t):
                    self.finis.append(f)
                self.t += .0001

    def entrer(self, joyaux=(1, 1, 1, 1), keyzer=1):
        self.jouer(5, mode=1, sous_mode=0, sortie=2, pause=0, joyaux=joyaux, keyzer=keyzer)  # sortie=2 périmée du niveau précédent
        self.jouer(1, mode=2, sous_mode=0)
        self.jouer(20, sous_mode=1, attente=1000)
        self.jouer(50, sous_mode=2)
        self.e.attente = 0

    def sortir(self, type_):
        self.jouer(1, sous_mode=6)            # type de sortie pas encore écrit
        self.jouer(30, sous_mode=6, sortie=type_)
        self.jouer(5, mode=1, sous_mode=0x14)

    def charger(self, etat):
        self.e = replace(etat)
        self.t += .01


class FauxJeu:
    def __init__(self):
        self.ram = bytearray(0x2000)

    def lire_octets(self, o, n):
        return bytes(self.ram[o:o + n])

    def ecrire_octets(self, o, d):
        self.ram[o:o + len(d)] = d
        return True


class Tests(unittest.TestCase):
    def test_neuf_efface_puis_remet(self):
        with tempfile.TemporaryDirectory() as d:
            j, note = FauxJeu(), Path(d) / "note.json"
            a = adresse(1, 3)
            j.ram[a] = 0b111111 | 0x80  # tout pris (+ un bit qui ne nous regarde pas)
            n = Neuf(j, note)
            e = Etat(0, 0, 1, 3, 0, 0, 0, 0, 1, 0x13, 0, 0, 0, 0)
            n.voir(e)
            self.assertEqual(j.ram[a], 0x80)                       # entrée : bits effacés
            n.voir(replace(e, mode=2, sous_mode=0)); self.assertEqual(j.ram[a], 0x80)   # init pas encore faite
            j.ram[a] |= 0b000001                                    # (pris pendant l'init : jamais perdu)
            n.voir(replace(e, mode=2, sous_mode=1)); self.assertEqual(j.ram[a], 0xBF)   # niveau lancé : remis
            self.assertFalse(note.exists())
            # chrono arrêté en pleine entrée : remis au prochain démarrage
            n.voir(e); self.assertEqual(j.ram[a], 0x80)
            Neuf(j, note).remettre(); self.assertEqual(j.ram[a], 0xBF)
            # entrée annulée (retour à la carte) : remis aussi
            n.voir(e); n.voir(replace(e, sous_mode=0x23)); self.assertEqual(j.ram[a], 0xBF)
            # désactivé, ou boss : on ne touche à rien
            n.actif = False; n.voir(e); self.assertEqual(j.ram[a], 0xBF)
            n.actif = True; j.ram[adresse(1, 4)] = 0xFF; n.voir(replace(e, numero=4)); self.assertEqual(j.ram[adresse(1, 4)], 0xFF)

    def test_remettre_a_neuf(self):
        """Sur de la vraie mémoire de processus (le nôtre) : seules les valeurs « déjà pris » changent."""
        for avant, apres in ((b"\x03\x03\x03\x03\x03\x02", bytes(6)), (b"\x01\x03\x00\x02\x01\x01", b"\x01\x00\x00\x02\x01\x01")):
            ram = ctypes.create_string_buffer(b"\x03" * 0x2000, 0x2000)
            ctypes.memmove(ctypes.addressof(ram) + 0xC07, avant, 6)
            j = Jeu()
            j.h, j.iwram = k32.OpenProcess(0x0438, False, os.getpid()), ctypes.addressof(ram)
            self.assertTrue(j.remettre_a_neuf())
            self.assertEqual(ram.raw, b"\x03" * 0xC07 + apres + b"\x03" * (0x2000 - 0xC0D))
            self.assertFalse(j.remettre_a_neuf())  # rien à refaire
            j.fermer()

    def test_bande_noire(self):
        self.assertEqual(place(2560, 1440, "gauche"), (0, 200, True))
        self.assertEqual(place(2560, 1440, "droite"), (2360, 200, True))
        self.assertEqual(place(720, 480, "droite"), (550, 170, False))  # fenêtré, sans bande

    def test_reussi_pause_exclue(self):
        p = Partie(); p.entrer()
        p.jouer(600, touches=1)
        p.jouer(20, sous_mode=3, pause=1); p.jouer(500, mode=4, sous_mode=0)
        p.jouer(20, mode=2, sous_mode=1, pause=0); p.jouer(300, sous_mode=2, touches=16)
        p.sortir(2)
        self.assertEqual([(f.resultat, f.comptees, f.manquees) for f in p.finis], [(REUSSI, 900, 0)])

    def test_boss_echec_abandon(self):
        for type_, attendu in ((5, REUSSI), (1, ECHEC), (0, ECHEC), (4, ECHEC)):
            p = Partie(); p.entrer(); p.jouer(100); p.sortir(type_)
            self.assertEqual([f.resultat for f in p.finis], [attendu])
        p = Partie(); p.entrer(); p.jouer(100); p.jouer(5, pause=1, mode=4); p.jouer(5, mode=1)
        self.assertEqual([f.resultat for f in p.finis], [ABANDON])

    def test_debordement_compteur_et_images_manquees(self):
        p = Partie(depart=65400); p.entrer(); p.jouer(100); p.jouer(50, pas=2); p.sortir(2)
        self.assertEqual((p.finis[0].comptees, p.finis[0].manquees), (200, 50))

    def test_savestate_dans_essai(self):
        p = Partie(); p.entrer(); p.jouer(100); sauv = p.e
        p.jouer(400); p.charger(sauv); p.jouer(50); p.sortir(2)
        f = p.finis[-1]
        self.assertEqual((f.resultat, f.comptees, f.chargements), (REUSSI, 150, 1))

    def test_savestate_apres_fin_et_avant_depart(self):
        p = Partie(); p.entrer(); sauv = p.e
        p.jouer(300); p.sortir(2); p.charger(sauv); p.jouer(200); p.sortir(2)
        self.assertEqual([f.comptees for f in p.finis if f.resultat == REUSSI], [300, 200])

    def test_savestates_au_hasard(self):
        """Quel que soit le moment rechargé (compteur proche ou non), le temps final est exact."""
        for graine in range(300):
            h = random.Random(graine)
            p = Partie(depart=h.randrange(65536)); p.entrer()
            n = h.randrange(1, 600); p.jouer(n); sauv = p.e
            p.jouer(h.randrange(260, 900)); p.charger(sauv)
            m = h.randrange(5, 400); p.jouer(m); p.sortir(2)
            f = p.finis[-1]
            self.assertEqual((f.resultat, f.comptees, f.chargements), (REUSSI, n + m, 1), graine)

    def test_savestate_inconnue(self):
        p = Partie(); p.jouer(5)
        p.charger(replace(p.e, image=(p.e.image + 90) & 0xFF, graine=40000, mode=2, sous_mode=2)); p.jouer(100); p.sortir(2)
        self.assertEqual(p.finis, [])

    def test_base_remplace_seulement_si_mieux(self):
        with tempfile.TemporaryDirectory() as d:
            b = Base(Path(d) / "donnees")
            def run(n, touche):
                p = Partie(); p.entrer(); p.jouer(n, touches=touche); p.sortir(2)
                return b.enregistrer(p.finis[0])[0]
            csv = lambda: next((Path(d) / "meilleures_runs").glob("*.csv")).read_text("utf-8")
            self.assertTrue(run(300, 1)); self.assertIn(";300;A;1", csv())
            self.assertFalse(run(400, 2)); self.assertIn(";300;A;1", csv())
            self.assertTrue(run(200, 2 | 16)); self.assertIn(";200;B+Droite;1", csv())
            self.assertEqual(b.resume(1)[(4, 0)][1:], (None, 3, 3))
            # plus rapide mais incomplet, ou objets déjà dans la sauvegarde : jamais un record
            for j, k, manque in (((1, 1, 0, 1), 1, "3/4 joyaux"), ((1, 1, 1, 1), 0, "pas de clé"),
                                 ((3, 3, 3, 3), 2, "objets déjà dans la sauvegarde")):
                p = Partie(); p.entrer(j, k); p.jouer(50); p.sortir(2)
                self.assertEqual(p.finis[0].manque, manque)
                self.assertFalse(b.enregistrer(p.finis[0])[0])
            self.assertIn(";200;B+Droite;1", csv())
            # une savestate d'une session précédente est reconnue
            p = Partie(Suivi(b.derniers())); p.jouer(2)
            g, n, salle, x, y, t, _ = IMG.unpack_from(b.derniers()[-1].images, 100 * IMG.size)
            p.charger(replace(p.e, image=n, graine=g, mode=2, sous_mode=2, touches=t)); p.jouer(10); p.sortir(2)
            self.assertEqual(p.finis[0].chargements, 1)
            b.db.close()


if __name__ == "__main__":
    unittest.main()
