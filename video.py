"""Vidéo des runs : capture de l'image GBA dans mGBA, stockage temporaire, export MP4.

mGBA (interface Qt) garde la dernière image terminée dans un QByteArray de 240x160 pixels RGBX. On le
retrouve par son en-tête, sans dépendre de la carte graphique, et on le copie à chaque image du jeu
(~0,1 ms). Un fil à part compresse les images sans perte dans des fichiers de segments ; une run
réussie est ensuite exportée en MP4 (une image vidéo par image du jeu, alignée sur les inputs) par un
processus à part, pour ne pas ralentir la lecture du jeu.
"""
import ctypes as C
import json
import queue
import threading
import shutil
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

import cv2
import numpy as np

from memoire import MBI, k32

L, H = 240, 160
TAILLE = L * H * 4
IPS = 59.7275
PAR_SEGMENT = 3600  # images par fichier de segment (~1 min)
ZOOM = 4            # agrandissement du MP4 : garde les pixels nets malgré la compression
ENTETE = 24         # QArrayData de Qt 5 : ref (int), taille (int), capacité (31 bits), décalage (int64) = 24
CAPACITE_FINIE = 256 * 224 * 4 + 1  # le tampon de l'image terminée ; l'autre est en cours de dessin


def est_tampon(entete):
    ref, taille, capacite, _, decalage = struct.unpack("<iiIIq", entete)
    return 0 < ref < 100 and taille == TAILLE and capacite & 0x7FFFFFFF == CAPACITE_FINIE and decalage == ENTETE


class Camera:
    def __init__(self, jeu):
        self.jeu, self.adresse, self.essaye = jeu, None, 0.0
        self.buf = C.create_string_buffer(ENTETE + TAILLE)

    def oublier(self):
        self.adresse, self.essaye = None, 0.0

    def trouver(self):
        """Cherche l'image terminée dans la mémoire de mGBA (~0,2 s)."""
        self.adresse, a, m, lu = None, 0, MBI(), C.c_size_t()
        motif = struct.pack("<i", TAILLE)
        while a < 0x7FFFFFFF0000 and k32.VirtualQueryEx(self.jeu.h, a, C.byref(m), C.sizeof(m)):
            if m.etat == 0x1000 and m.prot == 4 and m.type == 0x20000 and TAILLE < m.taille <= 1 << 28:
                zone = C.create_string_buffer(m.taille)
                if k32.ReadProcessMemory(self.jeu.h, m.base, zone, m.taille, C.byref(lu)):
                    d, i = zone.raw, -1
                    while (i := d.find(motif, i + 1)) >= 0:
                        if i >= 4 and i % 4 == 0 and i + 20 <= len(d) and est_tampon(d[i - 4:i + 20]):
                            self.adresse = m.base + i - 4
                            return True
            a = m.base + m.taille
        return False

    def image(self):
        """Dernière image terminée (octets RGBX), ou None."""
        if self.adresse is None:
            if time.monotonic() - self.essaye < 3:
                return None
            trouve = self.trouver()
            self.essaye = time.monotonic()
            if not trouve:
                return None
        lu, n = C.c_size_t(), ENTETE + TAILLE
        if (not k32.ReadProcessMemory(self.jeu.h, self.adresse, self.buf, n, C.byref(lu)) or lu.value != n
                or not est_tampon(self.buf[:ENTETE])):
            self.adresse = None  # mGBA a déplacé le tampon : on le recherchera
            return None
        return self.buf[ENTETE:n]


class Magasin:
    """Images de la session, compressées sans perte, par segments ; un identifiant entier par image."""

    def __init__(self, dossier):
        self.dossier = Path(dossier)
        shutil.rmtree(self.dossier, ignore_errors=True)
        self.dossier.mkdir(parents=True)
        self.index = {}       # id -> (segment, début, longueur)
        self.suivant = 0
        self.fichiers = {}
        self.verrou = threading.Lock()

    def reserver(self):
        """Numéro de la prochaine image ; elle sera remplie plus tard (ou jamais : l'export redouble la précédente)."""
        i = self.suivant
        self.suivant += 1
        return i

    def remplir(self, i, rgbx):
        paquet = zlib.compress(np.frombuffer(rgbx, np.uint8).reshape(-1, 4)[:, 2::-1].tobytes(), 1)  # en BGR
        seg = i // PAR_SEGMENT
        with self.verrou:
            f = self.fichiers.get(seg)
            if f is None:
                f = self.fichiers[seg] = open(self.dossier / f"{seg}.bin", "ab")
            debut = f.tell()
            f.write(paquet)
            self.index[i] = (seg, debut, len(paquet))

    def plan(self, vues):
        """Ce qu'il faut à l'export : [[fichier, début, longueur] ou None] par image."""
        with self.verrou:
            for f in self.fichiers.values():
                f.flush()
            index = dict(self.index)
        res = []
        for v in vues:
            s = index.get(v) if v is not None else None
            res.append([str(self.dossier / f"{s[0]}.bin"), s[1], s[2]] if s else None)
        return res

    def nettoyer(self, gardes):
        """Supprime les segments dont aucune image n'est encore utile (gardes : ids)."""
        utiles = {i // PAR_SEGMENT for i in gardes if i is not None}
        utiles.add(self.suivant // PAR_SEGMENT)  # segment en cours d'écriture
        with self.verrou:
            for seg in [s for s in self.fichiers if s not in utiles]:
                self.fichiers.pop(seg).close()
                (self.dossier / f"{seg}.bin").unlink(missing_ok=True)
            self.index = {i: v for i, v in self.index.items() if v[0] in utiles}


class Filmeur(threading.Thread):
    """Copie l'image tout de suite, la compresse dans son propre fil."""

    def __init__(self, camera, magasin):
        super().__init__(daemon=True)
        self.camera, self.magasin = camera, magasin
        self.file = queue.Queue(maxsize=240)

    def filmer(self):
        """Numéro de l'image vidéo de l'image du jeu en cours, ou None."""
        image = self.camera.image()
        if image is None or self.file.full():
            return None
        i = self.magasin.reserver()
        self.file.put_nowait((i, image))
        return i

    def attendre(self):
        self.file.join()

    def run(self):
        while True:
            i, image = self.file.get()
            try:
                self.magasin.remplir(i, image)
            except (OSError, ValueError):
                pass  # disque plein, etc. : l'export redoublera l'image précédente
            finally:
                self.file.task_done()


def lancer_export(plan, mp4, tache):
    """Exporte dans un autre processus. Renvoie le Popen."""
    tache.write_text(json.dumps({"plan": plan, "mp4": str(mp4)}), encoding="utf-8")
    exe = Path(sys.executable).with_name("pythonw.exe")
    return subprocess.Popen([str(exe if exe.exists() else sys.executable), str(Path(__file__).resolve()), str(tache)],
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                            | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))


def exporter(plan, mp4):
    mp4 = Path(mp4)
    tmp = mp4.with_name(mp4.stem + ".tmp.mp4")
    sortie = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"mp4v"), IPS, (L * ZOOM, H * ZOOM))
    noir = np.zeros((H * ZOOM, L * ZOOM, 3), np.uint8)
    derniere, ouverts = noir, {}
    try:
        for p in plan:
            if p:
                f = ouverts.get(p[0]) or ouverts.setdefault(p[0], open(p[0], "rb"))
                f.seek(p[1])
                paquet = f.read(p[2])
                if paquet[:2] == b"\xff\xd8":  # JPEG d'un chrono lancé avant le changement de capture
                    img = cv2.imdecode(np.frombuffer(paquet, np.uint8), cv2.IMREAD_COLOR)
                else:
                    img = np.frombuffer(zlib.decompress(paquet), np.uint8).reshape(H, L, 3)
                derniere = cv2.resize(img, (L * ZOOM, H * ZOOM), interpolation=cv2.INTER_NEAREST)
            sortie.write(derniere)
    finally:
        sortie.release()
        for f in ouverts.values():
            f.close()
    tmp.replace(mp4)


if __name__ == "__main__":
    tache = Path(sys.argv[1])
    t = json.loads(tache.read_text(encoding="utf-8"))
    exporter(t["plan"], t["mp4"])
    tache.unlink(missing_ok=True)
