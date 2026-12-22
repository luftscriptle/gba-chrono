"""Historique des essais (SQLite) et export des inputs de la meilleure run."""
import json
import re
import sqlite3
import unicodedata
import zlib
from datetime import datetime
from pathlib import Path

from suivi import IMG, REUSSI, Essai

PASSAGES = {
    0: ("Entrée", {0: "Hall of Hieroglyphs", 4: "Spoiled Rotten (boss)"}),
    1: ("Émeraude", {0: "Palm Tree Paradise", 1: "Wildflower Fields", 2: "Mystic Lake", 3: "Monsoon Jungle",
                     4: "Cractus (boss)"}),
    2: ("Rubis", {0: "The Curious Factory", 1: "The Toxic Landfill", 2: "40 Below Fridge", 3: "Pinball Zone",
                  4: "Cuckoo Condor (boss)"}),
    3: ("Topaze", {0: "Toy Block Tower", 1: "The Big Board", 2: "Doodle Woods", 3: "Domino Row",
                   4: "Aerodent (boss)"}),
    4: ("Saphir", {0: "Crescent Moon Village", 1: "Arabian Night", 2: "Fiery Cavern", 3: "Hotel Horror",
                   4: "Catbat (boss)"}),
    5: ("Pyramide d'or", {0: "Golden Passage", 4: "Golden Diva (boss)"}),
}
DIFFICULTES = ["Normal", "Hard", "S-Hard"]
TOUCHES = ["A", "B", "Select", "Start", "Droite", "Gauche", "Haut", "Bas", "R", "L"]


def nom_niveau(passage, numero):
    return PASSAGES.get(passage, ("", {}))[1].get(numero, f"Passage {passage} niveau {numero + 1}")


def format_temps(s):
    if s is None:
        return "–"
    c = round(s * 100)
    return f"{c // 6000}:{c // 100 % 60:02d}.{c % 100:02d}"


def noms_touches(masque):
    return "+".join(n for i, n in enumerate(TOUCHES) if masque >> i & 1) or "-"


class Base:
    def __init__(self, dossier):
        self.dossier = Path(dossier)
        self.dossier.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.dossier / "essais.sqlite")
        self.db.execute("""CREATE TABLE IF NOT EXISTS essais(
            id INTEGER PRIMARY KEY, date TEXT, passage INT, numero INT, difficulte INT, resultat TEXT,
            comptees INT, temps REAL, chargements INT, manquees INT, joyaux INT, cd INT, keyzer INT, images BLOB, complet INT)""")
        # Table à part : un chrono d'une version précédente peut continuer à écrire dans `essais`.
        self.db.execute("CREATE TABLE IF NOT EXISTS joueurs(id INTEGER PRIMARY KEY, nom TEXT NOT NULL)")
        if "complet" not in [c[1] for c in self.db.execute("PRAGMA table_info(essais)")]:
            # Essais d'avant la vérification des objets : NULL = non vérifié (sans objet pour les boss).
            with self.db:
                self.db.execute("ALTER TABLE essais ADD COLUMN complet INT")
                self.db.execute("UPDATE essais SET complet=1 WHERE numero=4 OR passage=5")

    def meilleur(self, cle):
        """(temps, id) de la meilleure run réussie avec tous les objets, ou None."""
        return self.db.execute("SELECT temps, id FROM essais WHERE passage=? AND numero=? AND difficulte=? AND "
                               "resultat=? AND complet=1 ORDER BY comptees, id LIMIT 1", (*cle, REUSSI)).fetchone()

    def nommer(self, id_, nom):
        """Dit (ou corrige) qui a fait l'essai."""
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO joueurs VALUES(?,?)", (id_, nom))

    def adopter(self, nom):
        """Attribue à `nom` les essais sans joueur (faits avant qu'on demande les noms)."""
        with self.db:
            self.db.execute("INSERT INTO joueurs SELECT id, ? FROM essais WHERE id NOT IN (SELECT id FROM joueurs)",
                            (nom,))

    def joueurs(self):
        """{id de l'essai: nom}"""
        return dict(self.db.execute("SELECT id, nom FROM joueurs"))

    def records(self):
        """[[passage, numero, difficulte, nom, images, date]] : meilleur temps valide de chaque joueur de ce PC."""
        return [list(r) for r in self.db.execute("""SELECT passage, numero, difficulte, nom, comptees, date FROM (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY passage, numero, difficulte, nom ORDER BY comptees, e.id) r
            FROM essais e JOIN joueurs j ON j.id=e.id WHERE resultat=? AND complet=1)
            WHERE r=1 ORDER BY passage, numero, difficulte, nom""", (REUSSI,))]

    def resume(self, difficulte):
        """{(passage, numero): (record, temps ancien non vérifié, nb valides, nb essais)}"""
        return {(p, n): (t, vieux, r, c) for p, n, t, vieux, r, c in self.db.execute(
            "SELECT passage, numero, MIN(CASE WHEN resultat=?1 AND complet=1 THEN temps END), "
            "MIN(CASE WHEN resultat=?1 AND complet IS NULL THEN temps END), "
            "SUM(resultat=?1 AND complet IS 1), COUNT(*) "
            "FROM essais WHERE difficulte=?2 GROUP BY passage, numero", (REUSSI, difficulte))}

    def enregistrer(self, essai, joueur=None):
        """Ajoute l'essai. Renvoie (record battu ?, ancien meilleur temps)."""
        avant = self.meilleur(essai.cle)
        with self.db:
            self.db.execute("INSERT INTO essais VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                datetime.now().isoformat(timespec="seconds"), *essai.cle, essai.resultat, essai.comptees,
                essai.temps, essai.chargements, essai.manquees, essai.joyaux, essai.cd, essai.keyzer,
                zlib.compress(bytes(essai.images)), int(essai.complet)))
            essai.id = self.db.execute("SELECT MAX(id) FROM essais").fetchone()[0]
            if joueur:
                self.db.execute("INSERT OR REPLACE INTO joueurs VALUES(?,?)", (essai.id, joueur))
            # Les inputs ne sont gardés que pour les 60 derniers essais et le record de chacun ; les temps, toujours.
            self.db.execute("""UPDATE essais SET images=NULL WHERE images IS NOT NULL
                AND id NOT IN (SELECT id FROM essais ORDER BY id DESC LIMIT 60)
                AND id NOT IN (SELECT id FROM (SELECT e.id, ROW_NUMBER() OVER (PARTITION BY passage, numero, difficulte, nom
                    ORDER BY complet IS NOT 1, comptees, e.id) r FROM essais e LEFT JOIN joueurs j ON j.id=e.id
                    WHERE resultat=?) WHERE r=1)""", (REUSSI,))
        self.ranger_videos()
        record = essai.resultat == REUSSI and essai.complet and (avant is None or essai.temps < avant[0])
        if record:
            self.exporter(essai)
        return record, avant[0] if avant else None

    @property
    def videos(self):
        return self.dossier / "videos"

    def video(self, id_):
        f = self.videos / f"{id_}.mp4"
        return f if f.exists() else None

    def ranger_videos(self, recentes=10):
        """Garde la vidéo du record de chaque joueur (y compris anciens non vérifiés) et des 10 dernières runs réussies."""
        if not self.videos.exists():
            return
        gardes = {i for (i,) in self.db.execute("""SELECT id FROM (SELECT e.id, ROW_NUMBER() OVER (
            PARTITION BY passage, numero, difficulte, nom, complet IS 1 ORDER BY comptees, e.id) r
            FROM essais e LEFT JOIN joueurs j ON j.id=e.id WHERE resultat=?) WHERE r=1""", (REUSSI,))}
        gardes |= {i for (i,) in self.db.execute(
            "SELECT id FROM essais WHERE resultat=? ORDER BY id DESC LIMIT ?", (REUSSI, recentes))}
        for f in self.videos.glob("*.mp4"):
            if f.stem.isdigit() and int(f.stem) not in gardes:
                f.unlink(missing_ok=True)

    def essai(self, id_):
        """(infos, Essai avec ses images) d'un essai enregistré."""
        r = self.db.execute("SELECT passage, numero, difficulte, resultat, comptees, chargements, manquees, joyaux, "
                            "cd, keyzer, complet, images, date, temps FROM essais WHERE id=?", (id_,)).fetchone()
        e = Essai(*r[:3])
        e.resultat, e.comptees, e.chargements, e.manquees, e.joyaux, e.cd, e.keyzer = r[3:10]
        e.id, e.date, e.complet_enregistre = id_, r[12], r[10]
        e.images = bytearray(zlib.decompress(r[11])) if r[11] else bytearray()
        return e

    def liste(self):
        """Essais dont on peut revoir quelque chose (inputs ou vidéo), les plus récents d'abord."""
        return self.db.execute("SELECT id, passage, numero, difficulte, resultat, temps, complet, date, "
                               "images IS NOT NULL FROM essais ORDER BY id DESC").fetchall()

    def derniers(self, n=60):
        """Essais récents, pour reconnaître les savestates d'une session précédente."""
        res = []
        for p, num, d, r, c, ch, m, blob in self.db.execute(
                "SELECT passage, numero, difficulte, resultat, comptees, chargements, manquees, images FROM essais "
                "WHERE images IS NOT NULL ORDER BY id DESC LIMIT ?", (n,)):
            e = Essai(p, num, d)
            e.images, e.comptees, e.resultat = bytearray(zlib.decompress(blob)), c, r
            e.chargements, e.manquees, e.parti = ch, m, True
            e.vues = [None] * len(e)
            res.append(e)
        return res[::-1]

    def exporter(self, essai):
        """Écrit (en remplaçant) les inputs du record dans meilleures_runs/."""
        p, n, d = essai.cle
        nom = unicodedata.normalize("NFKD", nom_niveau(p, n)).encode("ascii", "ignore").decode()
        nom = re.sub(r"\W+", "_", nom).strip("_")
        dossier = self.dossier.parent / "meilleures_runs"
        dossier.mkdir(exist_ok=True)
        suites = []  # [touches, durée en images, dans le chrono]
        for *_, touches, compte in IMG.iter_unpack(bytes(essai.images)):
            if suites and suites[-1][0] == touches and suites[-1][2] == compte:
                suites[-1][1] += 1
            else:
                suites.append([touches, 1, compte])
        entete = {"niveau": nom_niveau(p, n), "difficulte": DIFFICULTES[d], "temps": format_temps(essai.temps),
                  "images": essai.comptees, "date": datetime.now().isoformat(timespec="seconds"),
                  "savestates_chargees": essai.chargements, "images_manquees": essai.manquees,
                  "joyaux": essai.joyaux, "cd": essai.cd, "keyzer": essai.keyzer}
        lignes = ["# " + json.dumps(entete, ensure_ascii=False), "debut_image;duree_images;touches;chrono"]
        debut = 0
        for touches, duree, compte in suites:
            lignes.append(f"{debut};{duree};{noms_touches(touches)};{compte}")
            debut += duree
        final = dossier / f"{p}-{n + 1}_{nom}_{DIFFICULTES[d]}.csv"
        tmp = final.with_suffix(".tmp")
        tmp.write_text("\n".join(lignes) + "\n", encoding="utf-8")
        tmp.replace(final)
        return final
