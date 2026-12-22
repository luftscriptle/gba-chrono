"""Joueurs, classement et échange entre PC : python -m unittest"""
import tempfile
import time
import unittest
import zlib
from pathlib import Path

from base import Base
from partage import Classement, Reseau, coder, decoder, nettoyer_nom, valider
from suivi import IMG, REUSSI, Essai


def run(base, images, joueur, cle=(1, 0, 0), complet=True):
    e = Essai(*cle)
    e.images, e.comptees, e.resultat = bytearray(IMG.size), images, REUSSI
    e.joyaux, e.keyzer = (4, True) if complet else (2, False)
    base.enregistrer(e, joueur)
    return e.id


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.a, self.b = (Classement(Base(Path(self.tmp.name) / n / "donnees")) for n in "ab")

    def tearDown(self):
        for c in (self.a, self.b):
            c.base.db.close()
        self.tmp.cleanup()

    def test_un_pc_deux_joueurs(self):
        run(self.a.base, 5000, "Alice"); run(self.a.base, 4000, "Bob"); run(self.a.base, 4500, "Alice")
        run(self.a.base, 100, "Alice", complet=False)  # sans les joyaux : ne compte pas
        self.assertEqual(self.a.niveau((1, 0, 0)), [(4000, "Bob"), (4500, "Alice")])
        self.assertEqual(self.a.score(0), [("Bob", 1), ("Alice", 0)])

    def test_replay_du_record_de_chacun(self):
        b = self.a.base
        bob, alice = run(b, 5000, "Bob"), run(b, 4000, "Alice")
        b.videos.mkdir()
        for i in (bob, alice):
            (b.videos / f"{i}.mp4").touch()
        for _ in range(70):
            run(b, 6000, "Alice", cle=(1, 1, 0))
        for i in (bob, alice):  # Bob n'a pas le record, mais garde son meilleur temps
            self.assertTrue(b.video(i))
            self.assertTrue(b.essai(i).images)

    def test_anciennes_runs_adoptees(self):
        run(self.a.base, 5000, None)
        self.assertEqual(self.a.niveau((1, 0, 0)), [])
        self.a.base.adopter("Alice"); self.a.base.adopter("Bob")
        self.assertEqual(self.a.niveau((1, 0, 0)), [(5000, "Alice")])

    def test_correction_se_propage(self):
        id_ = run(self.a.base, 5000, "Alice")
        self.assertTrue(self.b.recevoir(self.a.pc, self.a.base.records()))
        self.assertFalse(self.b.recevoir(self.a.pc, self.a.base.records()))
        self.a.base.nommer(id_, "Bob")
        self.b.recevoir(self.a.pc, self.a.base.records())
        self.assertEqual(self.b.niveau((1, 0, 0)), [(5000, "Bob")])
        # et c'est gardé après redémarrage
        self.assertEqual(Classement(self.b.base).niveau((1, 0, 0)), [(5000, "Bob")])

    def test_messages_douteux(self):
        for m in (b"", b"bonjour", zlib.compress(b"[]"), zlib.compress(b"{}"), zlib.compress(b"[" * 100000),
                  zlib.compress(b" " * 50_000_000), zlib.compress(b'{"wl4_chrono":1,"pc":3,"records":[]}')):
            self.assertIsNone(decoder(m))
        ok = [1, 0, 0, "Bob", 4000, "2026-12-21"]
        self.assertEqual(valider([ok, [9, 0, 0, "x", 1, ""], [1, 0, 0, "", 1, ""], [1, 0, 0, "x", -5, ""], 3, None,
                                  [True, 0, 0, "x", 1, ""]]), [ok])
        self.assertEqual(nettoyer_nom("  Pa\nul\t" + "x" * 50), "Pa ul xxxxxxxxxx")
        self.assertEqual(decoder(coder("a" * 32, [ok])), ("a" * 32, [ok]))

    def test_deux_pc_en_reseau(self):
        run(self.a.base, 5000, "Alice"); run(self.b.base, 4000, "Bob")
        ra = Reseau(self.a.pc, port=0, diffuser=False, periode=.1)
        # b ne connaît que l'adresse de a ; a découvre b et lui répond
        rb = Reseau(self.b.pc, [("127.0.0.1", ra.s.getsockname()[1])], port=0, diffuser=False, periode=.1)
        for r, c in ((ra, self.a), (rb, self.b)):
            r.publier(c.base.records()); r.start()
        time.sleep(1)
        for r, c in ((ra, self.a), (rb, self.b)):
            c.recevoir(*r.recus.get(timeout=3))
            self.assertEqual(r.connectes(), 1)
            self.assertEqual(c.niveau((1, 0, 0)), [(4000, "Bob"), (5000, "Alice")])


if __name__ == "__main__":
    unittest.main()
