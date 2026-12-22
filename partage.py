"""Duel entre joueurs : classement par niveau, et échange des records entre PC du même réseau local.

Chaque PC annonce régulièrement TOUS ses records (UDP) ; ce qu'on reçoit d'un PC remplace ce qu'on savait
de lui, donc une correction (record attribué au mauvais joueur) se propage aussi. Ni compte, ni serveur.
"""
import json
import queue
import socket
import threading
import time
import uuid
import zlib
from pathlib import Path

PORT = 47404
TAILLE_MAX = 60000
NOM_MAX = 16


def nettoyer_nom(nom):
    return " ".join("".join(c if c.isprintable() else " " for c in str(nom)).split())[:NOM_MAX].strip()


def valider(brut):
    """Records reçus du réseau ou d'un fichier : ne garde que ce qui a la bonne forme."""
    res = []
    for r in brut if isinstance(brut, list) else []:
        if not isinstance(r, list) or len(r) != 6:
            continue
        p, n, d, nom, images, date = r
        if (all(type(v) is int for v in (p, n, d, images)) and 0 <= p <= 5 and 0 <= n <= 4 and 0 <= d <= 2
                and 0 < images < 10_000_000 and isinstance(nom, str) and nettoyer_nom(nom)):
            res.append([p, n, d, nettoyer_nom(nom), images, str(date)[:19]])
    return res[:2000]


def lire_json(fichier, defaut):
    try:
        d = json.loads(Path(fichier).read_text(encoding="utf-8"))
        return d if isinstance(d, type(defaut)) else defaut
    except (OSError, ValueError):
        return defaut


class Classement:
    """Records de ce PC (base) + ceux des autres PC. Un record : [passage, numero, difficulte, nom, images, date]."""

    def __init__(self, base, depart=None):
        self.base, self.dossier = base, base.dossier
        f = self.dossier / "pc.json"
        self.pc = lire_json(f, {}).get("pc")
        if not isinstance(self.pc, str):
            self.pc = uuid.uuid4().hex
            f.write_text(json.dumps({"pc": self.pc}), encoding="utf-8")
        self.autres = {pc: valider(r) for pc, r in lire_json(self.dossier / "autres_pc.json", {}).items()}
        d = lire_json(depart, {}) if depart else {}  # records livrés avec le dépôt
        if isinstance(d.get("pc"), str) and d["pc"] not in self.autres:
            self.autres[d["pc"]] = valider(d.get("records"))
        self.autres.pop(self.pc, None)

    def recevoir(self, pc, records):
        """Vrai si on a appris quelque chose."""
        records = valider(records)
        if pc == self.pc or self.autres.get(pc) == records or (pc not in self.autres and len(self.autres) >= 20):
            return False
        self.autres[pc] = records
        tmp = self.dossier / "autres_pc.tmp"
        tmp.write_text(json.dumps(self.autres, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.dossier / "autres_pc.json")
        return True

    def tout(self, difficulte):
        """{(passage, numero): [(images, nom), ...]} : le meilleur temps de chacun, le plus rapide d'abord."""
        res = {}
        for p, n, d, nom, images, date in [*self.base.records(), *(r for l in self.autres.values() for r in l)]:
            if d == difficulte:
                m = res.setdefault((p, n), {})
                if nom not in m or (images, date) < m[nom]:
                    m[nom] = (images, date)
        return {cle: [(i, nom) for i, _, nom in sorted((i, date, nom) for nom, (i, date) in m.items())]
                for cle, m in res.items()}

    def niveau(self, cle):
        return self.tout(cle[2]).get(cle[:2], [])

    def score(self, difficulte):
        """[(nom, nombre de niveaux dont il a le record)], le meilleur d'abord."""
        s = {}
        for l in self.tout(difficulte).values():
            for i, (_, nom) in enumerate(l):
                s[nom] = s.get(nom, 0) + (i == 0)
        return sorted(s.items(), key=lambda x: (-x[1], x[0]))

    def noms(self):
        return sorted({r[3] for r in self.base.records()} | {r[3] for l in self.autres.values() for r in l})


def coder(pc, records):
    return zlib.compress(json.dumps({"wl4_chrono": 1, "pc": pc, "records": records}, ensure_ascii=False).encode())


def decoder(paquet):
    """(pc, records) ou None si ce n'est pas un message du chrono."""
    try:
        z = zlib.decompressobj()
        d = json.loads(z.decompress(paquet, 1_000_000))
        if d["wl4_chrono"] == 1 and isinstance(d["pc"], str) and 8 <= len(d["pc"]) <= 40:
            return d["pc"], valider(d["records"])
    except (zlib.error, ValueError, KeyError, TypeError, RecursionError):
        pass
    return None


def adresses_diffusion():
    try:
        ips = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        ips = []
    return {"255.255.255.255"} | {ip.rsplit(".", 1)[0] + ".255" for ip in ips if not ip.startswith("127.")}


class Reseau(threading.Thread):
    """Annonce nos records toutes les 3 s et met ceux des autres dans `recus`."""

    def __init__(self, pc, adresses=(), port=PORT, diffuser=True, periode=3.0):
        super().__init__(daemon=True)
        self.pc, self.periode, self.diffuser = pc, periode, diffuser
        self.fixes = {(a, port) if isinstance(a, str) else a for a in adresses}
        self.port, self.message, self.recus = port, None, queue.Queue()
        self.vus = {}  # pc -> (adresse, instant de la dernière annonce)
        self.erreur, self.arret = None, False
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.s.settimeout(0.2)
        try:
            self.s.bind(("", port))
        except OSError as e:
            self.erreur = str(e)

    def publier(self, records):
        self.message = coder(self.pc, records)

    def connectes(self):
        return sum(time.monotonic() - t < 12 for _, t in list(self.vus.values()))

    def envoyer(self):
        m = self.message
        if m is None or len(m) > TAILLE_MAX:
            return
        cibles = set(self.fixes) | {a for a, _ in list(self.vus.values())}
        if self.diffuser:
            cibles |= {(a, self.port) for a in adresses_diffusion()}
        for c in cibles:
            try:
                self.s.sendto(m, c)
            except OSError:
                pass  # carte réseau coupée, PC éteint... on réessaiera

    def run(self):
        if self.erreur:
            return
        prochain = 0.0
        while not self.arret:
            if time.monotonic() >= prochain:
                self.envoyer()
                prochain = time.monotonic() + self.periode
            try:
                paquet, adresse = self.s.recvfrom(65535)
            except OSError:  # délai écoulé, ou Windows signale un destinataire absent
                continue
            if (d := decoder(paquet)) and d[0] != self.pc:
                if d[0] in self.vus or len(self.vus) < 20:
                    self.vus[d[0]] = (adresse, time.monotonic())
                    self.recus.put(d)
        self.s.close()
