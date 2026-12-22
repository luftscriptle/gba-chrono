"""Chrono Wario Land 4 : temps par niveau et inputs de la meilleure run. Lancer avant ou après le jeu.

Ctrl+Alt+O : overlay / tableau complet.   Ctrl+Alt+P : overlay à gauche / à droite.
Ctrl+Alt+J : joueur suivant.              Ctrl+Alt+N : qui a fait la dernière run ?
À la manette, hors d'un niveau : L + R + Select = joueur suivant.
"""
import json
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import ttk

from base import DIFFICULTES, PASSAGES, Base, format_temps, nom_niveau
from memoire import Jeu, fenetres_wl4, u32
from neuf import Neuf
from overlay import Overlay, Raccourcis
from partage import Classement, Reseau, nettoyer_nom
from video import Camera, Filmeur, Magasin, lancer_export
from suivi import ECHEC, IPS, REUSSI, Suivi

DOSSIER = Path(__file__).resolve().parent
FOND, TEXTE, GRIS, VERT, ROUGE, OR = "#15161c", "#f0f0f0", "#8a8d99", "#5ad17f", "#ff6b6b", "#ffd24a"


L_R_SELECT = 0x304  # bits des touches GBA


class Lecteur(threading.Thread):
    """Lit le jeu dans son propre fil : en continu pendant un niveau, au ralenti sinon."""

    def __init__(self, anciens, finis):
        super().__init__(daemon=True)
        self.suivi, self.finis = Suivi(anciens), finis
        self.connecte, self.etat = False, None
        self.neuf = True  # rendre les niveaux déjà finis « comme neufs »
        self.magasin = Magasin(DOSSIER / "donnees" / "images_temp")
        self.proteges = {}  # exports en cours : id(essai) -> images à garder
        self.derniere_image = None

    def filmer(self, filmeur, e):
        """Une image vidéo par image du jeu, pendant les niveaux."""
        if e.mode not in (2, 4, 5, 7) or e.image == self.derniere_image:
            return None
        self.derniere_image = e.image
        return filmeur.filmer()

    def ranger(self):
        """Libère les images vidéo qui ne peuvent plus servir."""
        anciens = list(self.suivi.anciens)
        for a in anciens[:-15]:  # trop vieux pour une reprise de savestate avec vidéo
            if any(v is not None for v in a.vues):
                a.vues = [None] * len(a)
        gardes = set(self.suivi.essai.vues if self.suivi.essai else ())
        for a in anciens[-15:]:
            gardes.update(a.vues)
        for ids in list(self.proteges.values()):
            gardes.update(ids)
        self.magasin.nettoyer(gardes)

    def run(self):
        jeu = Jeu()
        camera = Camera(jeu)
        filmeur = Filmeur(camera, self.magasin)
        filmeur.start()
        neuf = Neuf(jeu, DOSSIER / "donnees" / "bits_a_remettre.json")
        while True:
            try:
                if not self.connecte:
                    self.connecte = jeu.connecter()
                    if not self.connecte:
                        time.sleep(1)
                        continue
                    camera.oublier()
                    neuf.remettre()  # au cas où le chrono s'est arrêté en pleine entrée de niveau
                e = jeu.lire()
                if e is None:
                    self.connecte = False
                    continue
                self.etat = e
                neuf.actif = self.neuf
                neuf.voir(e)
                vue = self.filmer(filmeur, e)
                if fini := self.suivi.voir(e, time.perf_counter(), vue):
                    filmeur.attendre()
                    fini.plan = self.magasin.plan(fini.vues) if fini.resultat == REUSSI else None
                    if fini.plan and any(fini.plan):
                        self.proteges[id(fini)] = set(fini.vues)
                    self.finis.put(fini)
                    self.ranger()
                s = self.suivi.essai
                if self.neuf and s and not s.parti and s.avec_objets and e.mode == 2 and (
                        3 in e.joyaux or e.cd == 3 or e.keyzer == 2):
                    jeu.remettre_a_neuf()  # pendant l'intro, avant que Wario soit contrôlable
                if self.suivi.essai and not self.suivi.en_pause:
                    jeu.attendre_image(e.image)
                else:
                    time.sleep(0.004)
            except Exception:
                with (DOSSIER / "erreurs.log").open("a", encoding="utf-8") as f:
                    f.write(traceback.format_exc())
                time.sleep(1)


def affiche(t, vieux):
    """Record vérifié, sinon ancien temps dont on ignore s'il avait tous les objets."""
    return format_temps(t) if t is not None or vieux is None else f"{format_temps(vieux)} ?"


def objets(e):
    """(texte, couleur) des joyaux et de la clé pris dans la run en cours."""
    if 3 in e.joyaux or e.keyzer == 2:
        return "Objets déjà pris\ndans la sauvegarde", ROUGE
    pris = sum(j in (1, 2) for j in e.joyaux)
    texte = "◆" * pris + "◇" * (4 - pris) + ("   Clé ✓" if e.keyzer == 1 else "   Clé –")
    return texte, VERT if pris == 4 and e.keyzer == 1 else OR


class ChoixJoueur(tk.Toplevel):
    """Petite fenêtre « qui joue ? ». Échap ou fermeture : on ne change rien."""

    def __init__(self, parent, titre, noms, choisi, suite):
        super().__init__(parent, bg=FOND, padx=20, pady=14)
        self.title("Chrono Wario Land 4")
        self.suite = suite
        self.attributes("-topmost", True)
        self.resizable(False, False)
        tk.Label(self, text=titre, bg=FOND, fg=TEXTE, font=("Segoe UI", 13, "bold")).pack(pady=(0, 8))
        for nom in noms:
            tk.Button(self, text=nom, command=lambda n=nom: self.valider(n), bg=VERT if nom == choisi else "#2a2c36",
                      fg=FOND if nom == choisi else TEXTE, relief="flat", font=("Segoe UI", 12, "bold")
                      ).pack(fill="x", pady=2)
        tk.Label(self, text="Nouveau joueur" if noms else "Ton prénom", bg=FOND, fg=GRIS).pack(pady=(8, 0))
        self.champ = tk.Entry(self, font=("Segoe UI", 13), justify="center")
        self.champ.pack(fill="x")
        tk.Button(self, text="OK", command=lambda: self.valider(self.champ.get() or choisi), bg="#2a2c36", fg=TEXTE,
                  relief="flat").pack(fill="x", pady=(8, 0))
        self.bind("<Return>", lambda _: self.valider(self.champ.get() or choisi))
        self.bind("<Escape>", lambda _: self.fermer())
        self.protocol("WM_DELETE_WINDOW", self.fermer)
        self.update_idletasks()
        self.geometry(f"+{(self.winfo_screenwidth() - self.winfo_reqwidth()) // 2}+{self.winfo_screenheight() // 3}")
        self.lift()
        self.focus_force()
        self.champ.focus_set()

    def valider(self, nom):
        if nom := nettoyer_nom(nom or ""):
            self.fermer()
            self.suite(nom)

    def fermer(self):
        self.destroy()
        for hwnd, _ in fenetres_wl4()[:1]:
            u32.SetForegroundWindow(hwnd)  # rend le clavier au jeu


class Fenetre(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Chrono Wario Land 4")
        self.configure(bg=FOND)
        self.attributes("-topmost", True)
        self.base = Base(DOSSIER / "donnees")
        self.finis = queue.Queue()
        self.lecteur = Lecteur(self.base.derniers(), self.finis)
        self.diff = tk.StringVar(value=DIFFICULTES[0])
        self.diff_jeu = None
        self.record_cle, self.record = None, None
        self.fichier_reglages = DOSSIER / "donnees" / "reglages.json"
        self.reglages = {"overlay": True, "cote": "gauche", "neuf": True, "joueur": "", "joueurs": [], "adresses": [], "reseau": False}
        try:
            self.reglages.update(json.loads(self.fichier_reglages.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        self.overlay = Overlay(self)
        self.dialogue, self.derniere_run = None, None  # derniere_run : (id, clé, joueur)
        if self.reglages["joueur"]:
            self.base.adopter(self.reglages["joueur"])
        self.classement = Classement(self.base, DOSSIER / "records_depart.json")
        self.reseau, self.combo = None, False  # réseau fermé par défaut : pas d'alerte du pare-feu sur un seul PC
        if self.reglages["reseau"]:
            self.ouvrir_reseau()
        self.passage, self.tics, self.cachee = None, 0, False
        self.touches = queue.Queue()
        self.exports = []  # (processus, clé de protection)
        Raccourcis("OPJN", self.touches).start()

        lab = lambda taille, couleur=TEXTE, police="Segoe UI": tk.Label(
            self, bg=FOND, fg=couleur, font=(police, taille, "bold"))
        self.niveau, self.temps = lab(14), lab(40, police="Consolas")
        self.cible, self.objets, self.message = lab(11, GRIS), lab(11, GRIS), lab(11, GRIS)
        for w in (self.niveau, self.temps, self.cible, self.objets, self.message):
            w.pack(padx=16, pady=2)

        barre = tk.Frame(self, bg=FOND)
        barre.pack(fill="x", padx=12, pady=(8, 2))
        box = ttk.Combobox(barre, textvariable=self.diff, values=DIFFICULTES, state="readonly", width=8)
        box.pack(side="left")
        box.bind("<<ComboboxSelected>>", lambda _: self.remplir())
        tk.Button(barre, text="Overlay (Ctrl+Alt+O)", command=lambda: self.touches.put("O"), bg="#2a2c36", fg=TEXTE,
                  relief="flat").pack(side="left", padx=8)
        tk.Button(barre, text="Replays", bg="#2a2c36", fg=TEXTE, relief="flat",
                  command=lambda: subprocess.Popen([sys.executable, str(DOSSIER / "replays.pyw")], cwd=DOSSIER)
                  ).pack(side="left")
        ligne = tk.Frame(self, bg=FOND)
        ligne.pack(fill="x", padx=12, pady=2)
        self.bouton_joueur = tk.Button(ligne, command=self.demander_joueur, bg="#2a2c36", fg=OR, relief="flat",
                                       font=("Segoe UI", 11, "bold"))
        self.bouton_joueur.pack(side="left")
        self.score = tk.Label(ligne, bg=FOND, fg=TEXTE, font=("Segoe UI", 11, "bold"))
        self.score.pack(side="left", padx=12)
        self.etat_reseau = tk.Label(ligne, bg=FOND, fg=GRIS)
        self.etat_reseau.pack(side="right")
        self.en_reseau = tk.BooleanVar(value=self.reglages["reseau"])
        tk.Checkbutton(self, text="Partager les records avec un autre PC de la même box", variable=self.en_reseau,
                       command=self.changer_reseau, bg=FOND, fg=TEXTE, selectcolor=FOND, activebackground=FOND,
                       activeforeground=TEXTE).pack(anchor="w", padx=12)
        self.neuf = tk.BooleanVar(value=self.reglages["neuf"])
        self.lecteur.neuf = self.reglages["neuf"]
        tk.Checkbutton(self, text="Rejouer les niveaux finis comme neufs (joyaux et clé à reprendre)",
                       variable=self.neuf, command=self.changer_neuf, bg=FOND, fg=TEXTE, selectcolor=FOND,
                       activebackground=FOND, activeforeground=TEXTE).pack(anchor="w", padx=12)
        self.total = tk.Label(barre, bg=FOND, fg=OR, font=("Segoe UI", 11, "bold"))
        self.total.pack(side="right")

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Treeview", background=FOND, fieldbackground=FOND, foreground=TEXTE, rowheight=22,
                        borderwidth=0)
        self.table = ttk.Treeview(self, columns=("temps", "joueur", "suite", "essais"), height=26)
        for c, t, w in (("#0", "Niveau", 230), ("temps", "Meilleur temps", 110), ("joueur", "Par", 100),
                        ("suite", "Les autres", 190), ("essais", "Valides / essais", 110)):
            self.table.heading(c, text=t)
            self.table.column(c, width=w, anchor="w" if c == "#0" else "center")
        self.table.tag_configure("passage", foreground=OR)
        self.table.pack(fill="both", expand=True, padx=12, pady=(2, 12))

        self.remplir()
        self.lecteur.start()
        self.rafraichir()
        if not self.reglages["joueur"]:
            self.after(500, self.demander_joueur)

    def remplir(self):
        d = DIFFICULTES.index(self.diff.get())
        res, tous = self.base.resume(d), self.classement.tout(d)
        if self.reseau:
            self.reseau.publier(self.base.records())
        self.record_cle = None  # le record à battre a pu changer
        self.table.delete(*self.table.get_children())
        total, faits, nb = 0, 0, 0
        for p, (nom, niveaux) in PASSAGES.items():
            parent = self.table.insert("", "end", text=nom, open=True, tags=("passage",))
            for n, titre in niveaux.items():
                _, vieux, valides, essais = res.get((p, n), (None, None, 0, 0))
                rangs = tous.get((p, n), [])
                t = rangs[0][0] / IPS if rangs else None
                autres = "  ".join(f"{nom} {format_temps(i / IPS)}" for i, nom in rangs[1:3])
                self.table.insert(parent, "end", text=titre,
                                  values=(affiche(t, vieux), rangs[0][1] if rangs else "", autres,
                                          f"{valides} / {essais}" if essais else ""))
                nb += 1
                if t is not None:
                    total, faits = total + t, faits + 1
        self.total.config(text=f"Somme des records : {format_temps(total)}  ({faits}/{nb})")
        score = "  –  ".join(f"{nom} {nb}" for nom, nb in self.classement.score(d)[:4])
        self.score.config(text=f"Records : {score}" if score else "")
        self.overlay.score.config(text=score.replace("  –  ", "\n"))
        self.montrer_joueur()
        self.remplir_overlay(res, tous, total)

    def montrer_joueur(self):
        nom = self.reglages["joueur"]
        self.bouton_joueur.config(text=f"Joueur : {nom or '?'}  (Ctrl+Alt+J)")
        self.overlay.joueur.config(text=nom and f"► {nom}")

    def noms(self):
        """Joueurs qui se passent la manette sur ce PC. Hors réseau, ceux des records de départ aussi."""
        autres = [] if self.reseau else self.classement.noms()
        return sorted({*self.reglages["joueurs"], *self.base.joueurs().values(), *autres, self.reglages["joueur"]} - {""})

    def ouvrir_reseau(self):
        self.reseau = Reseau(self.classement.pc, self.reglages["adresses"])
        self.reseau.publier(self.base.records())
        self.reseau.start()

    def changer_reseau(self):
        self.reglages["reseau"] = self.en_reseau.get()
        self.sauver_reglages()
        if self.reseau:
            self.reseau.arret = True
            self.reseau.s.close()  # tout de suite, pour pouvoir rouvrir le même port
            self.reseau = None
        if self.reglages["reseau"]:
            self.ouvrir_reseau()

    def combo_manette(self, e):
        """L + R + Select hors d'un niveau : au joueur suivant, sans toucher au clavier."""
        appuye = bool(e and self.lecteur.connecte and not self.lecteur.suivi.essai
                      and e.mode == 1 and e.touches & L_R_SELECT == L_R_SELECT)
        if appuye and not self.combo:
            self.touches.put("J")
        self.combo = appuye

    def demander(self, titre, choisi, suite):
        if self.dialogue and self.dialogue.winfo_exists():
            self.dialogue.fermer()
        self.dialogue = ChoixJoueur(self, titre, self.noms(), choisi, suite)

    def demander_joueur(self):
        self.demander("Qui joue ?", self.reglages["joueur"], self.changer_joueur)

    def changer_joueur(self, nom):
        self.reglages["joueur"] = nom
        self.reglages["joueurs"] = sorted({*self.reglages["joueurs"], nom})
        self.sauver_reglages()
        self.base.adopter(nom)
        self.remplir()
        self.message.config(text=f"À {nom} de jouer !", fg=OR)
        self.overlay.dernier.config(text=f"À {nom}\nde jouer !", fg=OR)

    def corriger_run(self):
        """Ctrl+Alt+N : la dernière run finie a été faite par quelqu'un d'autre."""
        if not self.derniere_run:
            return
        id_, cle, joueur = self.derniere_run

        def suite(nom):
            self.base.nommer(id_, nom)
            self.derniere_run = (id_, cle, nom)
            self.reglages["joueurs"] = sorted({*self.reglages["joueurs"], nom})
            self.sauver_reglages()
            self.remplir()
            texte = f"{nom_niveau(*cle[:2])} : run attribuée à {nom}"
            self.message.config(text=texte, fg=TEXTE)
            self.overlay.dernier.config(text=f"Run de {nom}", fg=TEXTE)

        self.demander(f"Qui a fait la dernière run ?\n({nom_niveau(*cle[:2])})", joueur, suite)

    def recevoir(self):
        """Records arrivés d'un autre PC."""
        while self.reseau and not self.reseau.recus.empty():
            avant = [self.classement.tout(d) for d in range(3)]
            if not self.classement.recevoir(*self.reseau.recus.get()):
                continue
            self.remplir()
            for d in range(3):
                for cle, rangs in self.classement.tout(d).items():
                    ancien = avant[d].get(cle)
                    if ancien and rangs[0][0] < ancien[0][0]:
                        texte = f"{rangs[0][1]} prend le record\n{nom_niveau(*cle)}\n{format_temps(rangs[0][0] / IPS)}"
                        self.message.config(text=texte.replace("\n", " · "), fg=ROUGE)
                        self.overlay.dernier.config(text=texte, fg=ROUGE)

    def remplir_overlay(self, res, tous, total):
        nom, niveaux = PASSAGES.get(self.passage, ("", {}))
        lignes = []
        for n, t in niveaux.items():
            rangs = tous.get((self.passage, n), [])
            vieux = res.get((self.passage, n), (None, None))[1]
            lignes.append((t, "\n".join(f"{format_temps(i / IPS)} {j}" for i, j in rangs[:2]) or affiche(None, vieux)))
        self.overlay.remplir(nom, lignes, f"Total\n{format_temps(total)}")

    def raccourci(self, lettre):
        if lettre == "J":
            noms = self.noms()
            if len(noms) < 2:
                return self.demander_joueur()
            i = noms.index(self.reglages["joueur"]) if self.reglages["joueur"] in noms else -1
            return self.changer_joueur(noms[(i + 1) % len(noms)])
        if lettre == "N":
            return self.corriger_run()
        if lettre == "O":
            self.reglages["overlay"] = not self.reglages["overlay"]
        else:
            self.reglages["cote"] = "droite" if self.reglages["cote"] == "gauche" else "gauche"
        self.sauver_reglages()
        self.tics = 0

    def changer_neuf(self):
        self.reglages["neuf"] = self.lecteur.neuf = self.neuf.get()
        self.sauver_reglages()

    def sauver_reglages(self):
        self.fichier_reglages.write_text(json.dumps(self.reglages), encoding="utf-8")

    def placer(self):
        """Montre l'overlay ou le tableau. Sans jeu détecté, toujours le tableau."""
        actif = self.reglages["overlay"] and self.lecteur.connecte
        if actif:
            self.overlay.suivre(self.reglages["cote"])
        elif self.overlay.visible:
            self.overlay.withdraw()
            self.overlay.visible = False
        if actif != self.cachee:
            self.cachee = actif
            self.withdraw() if actif else self.deiconify()

    def annoncer(self, essai):
        joueur = self.reglages["joueur"]
        rangs = self.classement.niveau(essai.cle)  # tous joueurs et PC confondus, avant cette run
        self.base.enregistrer(essai, joueur)
        self.derniere_run = (essai.id, essai.cle, joueur)
        record = essai.resultat == REUSSI and essai.complet and (not rangs or essai.comptees < rangs[0][0])
        ancien = rangs[0][0] / IPS if rangs else None
        perso = next((i for i, nom in rangs if nom == joueur), None)
        mieux = essai.resultat == REUSSI and essai.complet and perso is not None and essai.comptees < perso
        if getattr(essai, "plan", None) and any(essai.plan):
            self.base.videos.mkdir(exist_ok=True)
            p = lancer_export(essai.plan, self.base.videos / f"{essai.id}.mp4",
                              DOSSIER / "donnees" / "images_temp" / f"export_{essai.id}.json")
            self.exports.append((p, id(essai)))
        nom = nom_niveau(*essai.cle[:2])
        if essai.resultat == REUSSI:
            texte, couleur = f"{nom} : {format_temps(essai.temps)}", TEXTE
            if record:
                gain = f" (-{ancien - essai.temps:.2f} s sur {rangs[0][1]})" if ancien else ""
                texte, couleur = f"★ RECORD de {joueur or '?'}  {texte}{gain}", VERT
            elif not essai.complet:
                texte, couleur = f"NON VALIDE  {texte} ({essai.manque})", ROUGE
            else:
                texte += f" (+{essai.temps - ancien:.2f} s sur {rangs[0][1]})" + "  · record perso" * mieux
            if essai.chargements:
                texte += f"  · {essai.chargements} savestate(s)"
        else:
            texte = f"{nom} : {'raté' if essai.resultat == ECHEC else 'abandonné'} à {format_temps(essai.temps)}"
            couleur = GRIS
        self.message.config(text=texte, fg=couleur)
        self.temps.config(text=format_temps(essai.temps), fg=couleur)
        if essai.resultat == REUSSI:
            court = f"★ RECORD ★\n{joueur}" if record else "Record perso" if mieux else "Fini"
            if not essai.complet:
                court = f"Non valide\n{essai.manque}"
            elif ancien is not None:
                court += f"\n{essai.temps - ancien:+.2f} s / {rangs[0][1]}"
        else:
            court = "Raté" if essai.resultat == ECHEC else "Abandonné"
        self.overlay.dernier.config(text=court, fg=couleur)
        self.record_cle = None
        self.remplir()

    def report_callback_exception(self, *erreur):
        with (DOSSIER / "erreurs.log").open("a", encoding="utf-8") as f:
            f.write("".join(traceback.format_exception(*erreur)))

    def rafraichir(self):
        self.after(33, self.rafraichir)  # en premier : une erreur ne doit pas figer l'affichage
        while not self.finis.empty():
            self.annoncer(self.finis.get())
        self.recevoir()
        e, essai = self.lecteur.etat, self.lecteur.suivi.essai
        if not self.lecteur.connecte:
            self.niveau.config(text="En attente de mGBA + Wario Land 4…", fg=GRIS)
        elif essai:
            if essai.cle != self.record_cle:
                self.record_cle, self.rangs = essai.cle, self.classement.niveau(essai.cle)
                self.record = self.rangs[0][0] / IPS if self.rangs else None
            self.niveau.config(text=nom_niveau(*essai.cle[:2]), fg=TEXTE)
            moi = next((i for i, nom in self.rangs[1:] if nom == self.reglages["joueur"]), None)
            self.cible.config(text=f"Record : {format_temps(self.record)}"
                              + (f"\n{self.rangs[0][1]}" if self.rangs else "")
                              + (f"\nToi : {format_temps(moi / IPS)}" if moi else ""))
            retard = self.record is not None and essai.temps > self.record
            self.temps.config(text=format_temps(essai.temps), fg=ROUGE if retard else TEXTE)
        else:
            en_cours = e and e.mode in (2, 4)
            self.niveau.config(text="Niveau déjà commencé : chrono au prochain départ" if en_cours
                               else "Entre dans un niveau", fg=GRIS)
        if e and self.lecteur.connecte and (e.difficulte, e.passage) != (self.diff_jeu, self.passage):
            self.diff_jeu, self.passage = e.difficulte, e.passage
            self.diff.set(DIFFICULTES[e.difficulte])
            self.remplir()
        if not self.temps.cget("text"):
            self.temps.config(text=format_temps(0))
        if e and essai and essai.avec_objets and self.lecteur.connecte:
            texte, couleur = objets(e)
        else:
            texte, couleur = "", GRIS
        self.objets.config(text=texte, fg=couleur)
        self.combo_manette(e)
        while not self.touches.empty():
            self.raccourci(self.touches.get())
        for source, cible in ((self.niveau, self.overlay.niveau), (self.temps, self.overlay.temps),
                              (self.cible, self.overlay.record), (self.objets, self.overlay.objets)):
            cible.config(text=source.cget("text"), fg=source.cget("fg"))
        for p, cle in [x for x in self.exports if x[0].poll() is not None]:
            self.exports.remove((p, cle))
            self.lecteur.proteges.pop(cle, None)
            self.base.ranger_videos()
        if self.tics % 8 == 0:  # ~4 fois par seconde
            self.placer()
            nb = self.reseau.connectes() if self.reseau else 0
            self.etat_reseau.config(text="" if not self.reseau else
                                    "Partage indisponible" if self.reseau.erreur else
                                    f"● {nb} autre(s) PC en ligne" if nb else "Aucun autre PC trouvé",
                                    fg=VERT if nb else GRIS)
        self.tics += 1


if __name__ == "__main__":
    Fenetre().mainloop()
