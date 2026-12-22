"""Replays Wario Land 4 : choisir une run, la revoir avec les touches pressées.

Espace : lecture/pause.  ← → : image par image.  Maj+← → : ±1 s.  Début : retour au départ.
"""
import ctypes
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import cv2
import numpy as np
from PIL import Image, ImageTk

from base import DIFFICULTES, PASSAGES, TOUCHES, Base, format_temps, nom_niveau
from suivi import IMG, IPS, REUSSI

DOSSIER = Path(__file__).resolve().parent
FOND, PANNEAU, TEXTE, GRIS, VERT, ROUGE, OR = "#15161c", "#1f2029", "#f0f0f0", "#8a8d99", "#5ad17f", "#ff6b6b", "#ffd24a"
ECHELLE = 3
L, H = 240 * ECHELLE, 160 * ECHELLE
VITESSES = ["0.25", "0.5", "1", "2", "4"]
BIT = {n: i for i, n in enumerate(TOUCHES)}


class Manette(tk.Canvas):
    """Dessin des touches GBA, allumées quand elles sont pressées."""

    def __init__(self, parent):
        super().__init__(parent, width=L, height=110, bg=FOND, highlightthickness=0)
        self.formes = {}
        c = lambda n, *xy, f=self.create_rectangle, **k: self.formes.setdefault(n, f(*xy, **k))
        cx, cy, t = 150, 62, 18
        c("Haut", cx - t / 2, cy - 1.5 * t, cx + t / 2, cy - t / 2)
        c("Bas", cx - t / 2, cy + t / 2, cx + t / 2, cy + 1.5 * t)
        c("Gauche", cx - 1.5 * t, cy - t / 2, cx - t / 2, cy + t / 2)
        c("Droite", cx + t / 2, cy - t / 2, cx + 1.5 * t, cy + t / 2)
        self.create_rectangle(cx - t / 2, cy - t / 2, cx + t / 2, cy + t / 2, fill="#2a2c36", outline="")
        c("B", 520, 62, 552, 94, f=self.create_oval)
        c("A", 575, 40, 607, 72, f=self.create_oval)
        c("Select", 300, 80, 345, 94, f=self.create_oval)
        c("Start", 375, 80, 420, 94, f=self.create_oval)
        c("L", 60, 8, 200, 24)
        c("R", 520, 8, 660, 24)
        for n, (x, y) in {"A": (591, 56), "B": (536, 78), "L": (130, 16), "R": (590, 16),
                          "Select": (322, 104), "Start": (397, 104)}.items():
            self.create_text(x, y, text=n, fill=GRIS, font=("Segoe UI", 8, "bold"))
        self.montrer(0)

    def montrer(self, masque):
        for n, f in self.formes.items():
            allume = masque >> BIT[n] & 1
            self.itemconfig(f, fill=OR if allume else "#2a2c36", outline="")


class Replays(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Replays Wario Land 4")
        self.configure(bg=FOND)
        self.base = Base(DOSSIER / "donnees")
        self.video = None
        self.essai, self.n, self.i = None, 0, 0
        self.lecture, self.t0, self.i0 = False, 0.0, 0
        self.pos_video = -1

        gauche = tk.Frame(self, bg=FOND)
        gauche.pack(side="left", fill="y", padx=(10, 4), pady=10)
        self.diff = tk.StringVar(value="Toutes")
        ttk.Combobox(gauche, textvariable=self.diff, values=["Toutes"] + DIFFICULTES, state="readonly",
                     width=10).pack(anchor="w")
        self.diff.trace_add("write", lambda *_: self.remplir())
        self.tous = tk.BooleanVar(value=False)
        tk.Checkbutton(gauche, text="Afficher aussi les essais ratés", variable=self.tous, command=self.remplir,
                       bg=FOND, fg=TEXTE, selectcolor=FOND, activebackground=FOND).pack(anchor="w", pady=4)
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Treeview", background=PANNEAU, fieldbackground=PANNEAU, foreground=TEXTE, rowheight=22)
        self.arbre = ttk.Treeview(gauche, columns=("temps", "info"), height=30, selectmode="browse")
        for col, titre, w in (("#0", "Run", 230), ("temps", "Temps", 80), ("info", "", 120)):
            self.arbre.heading(col, text=titre)
            self.arbre.column(col, width=w, anchor="w" if col == "#0" else "center")
        self.arbre.tag_configure("titre", foreground=OR)
        self.arbre.tag_configure("record", foreground=VERT)
        self.arbre.tag_configure("rate", foreground=GRIS)
        self.arbre.pack(fill="y", expand=True)
        self.arbre.bind("<<TreeviewSelect>>", self.choisir)

        droite = tk.Frame(self, bg=FOND)
        droite.pack(side="left", fill="both", expand=True, padx=(4, 10), pady=10)
        self.titre = tk.Label(droite, bg=FOND, fg=TEXTE, font=("Segoe UI", 14, "bold"), text="Choisis une run à gauche")
        self.titre.pack(anchor="w")
        self.ecran = tk.Canvas(droite, width=L, height=H, bg="#000000", highlightthickness=0)
        self.ecran.pack(pady=6)
        self.manette = Manette(droite)
        self.manette.pack()
        self.infos = tk.Label(droite, bg=FOND, fg=TEXTE, font=("Consolas", 13, "bold"))
        self.infos.pack(pady=2)
        self.curseur = ttk.Scale(droite, from_=0, to=1, orient="horizontal", length=L, command=self.glisser)
        self.curseur.pack()
        barre = tk.Frame(droite, bg=FOND)
        barre.pack(pady=6)
        bouton = lambda t, f: tk.Button(barre, text=t, command=f, width=4, bg="#2a2c36", fg=TEXTE, relief="flat",
                                        font=("Segoe UI", 12)).pack(side="left", padx=3)
        bouton("⏮", lambda: self.aller(0))
        bouton("◀◀", lambda: self.aller(self.i - round(IPS)))
        bouton("◀", lambda: self.aller(self.i - 1))
        bouton("⏯", self.basculer)
        bouton("▶", lambda: self.aller(self.i + 1))
        bouton("▶▶", lambda: self.aller(self.i + round(IPS)))
        self.vitesse = tk.StringVar(value="1")
        tk.Label(barre, text="  Vitesse ×", bg=FOND, fg=GRIS).pack(side="left")
        ttk.Combobox(barre, textvariable=self.vitesse, values=VITESSES, state="readonly", width=5).pack(side="left")
        self.vitesse.trace_add("write", lambda *_: self.recaler())

        self.bind("<space>", lambda _: self.basculer())
        self.bind("<Left>", lambda _: self.aller(self.i - 1))
        self.bind("<Right>", lambda _: self.aller(self.i + 1))
        self.bind("<Shift-Left>", lambda _: self.aller(self.i - round(IPS)))
        self.bind("<Shift-Right>", lambda _: self.aller(self.i + round(IPS)))
        self.bind("<Home>", lambda _: self.aller(0))
        self.remplir()
        self.boucle()

    # --- liste des runs ---
    def remplir(self):
        self.arbre.delete(*self.arbre.get_children())
        d = self.diff.get()
        records = {}
        lignes = self.base.liste()
        for id_, p, n, df, res, t, complet, date, a_images in lignes:
            if res == REUSSI and complet == 1 and (t < records.get((p, n, df), (1e9,))[0]):
                records[(p, n, df)] = (t, id_)
        noeuds, joueurs = {}, self.base.joueurs()
        for id_, p, n, df, res, t, complet, date, a_images in sorted(lignes, key=lambda r: (r[1], r[2], r[3], r[5])):
            if d != "Toutes" and DIFFICULTES[df] != d:
                continue
            video = self.base.video(id_)
            if not (video or a_images) or (res != REUSSI and not self.tous.get()):
                continue
            cle = (p, n, df)
            if cle not in noeuds:
                noeuds[cle] = self.arbre.insert("", "end", text=f"{PASSAGES[p][0]} · {nom_niveau(p, n)} · "
                                                f"{DIFFICULTES[df]}", open=True, tags=("titre",))
            record = records.get(cle, (0, None))[1] == id_
            etat = ("★ record" if record else "valide" if complet == 1 else "non valide" if complet == 0
                    else "non vérifié") if res == REUSSI else {"echec": "raté"}.get(res, "abandon")
            info = ("🎬 " if video else "") + etat
            self.arbre.insert(noeuds[cle], "end", iid=str(id_), text=" · ".join([date.replace("T", " ")[:16]] + [joueurs[id_]] * (id_ in joueurs)),
                              values=(format_temps(t), info),
                              tags=("record",) if record else () if res == REUSSI else ("rate",))

    def choisir(self, _=None):
        sel = self.arbre.selection()
        if not sel or not sel[0].isdigit():
            return
        if self.video:
            self.video.release()
        self.essai = e = self.base.essai(int(sel[0]))
        f = self.base.video(e.id)
        self.video = cv2.VideoCapture(str(f)) if f else None
        self.pos_video = -1
        self.lignes = list(IMG.iter_unpack(bytes(e.images)))
        self.n = len(self.lignes)
        if self.video and not self.n:
            self.n = int(self.video.get(cv2.CAP_PROP_FRAME_COUNT))
        self.chrono = np.cumsum([l[6] for l in self.lignes]) if self.lignes else np.zeros(1)
        objets = "" if not e.avec_objets else f" · {e.joyaux}/4 joyaux · clé {'✓' if e.keyzer else '–'}"
        self.titre.config(text=f"{nom_niveau(*e.cle[:2])} ({DIFFICULTES[e.cle[2]]}) · "
                               f"{format_temps(e.comptees / IPS)}{objets}"
                               + (f" · {nom}" if (nom := self.base.joueurs().get(e.id)) else "")
                               + ("" if self.video else " · pas de vidéo, inputs seulement"))
        self.curseur.config(to=max(self.n - 1, 1))
        self.lecture = False
        self.aller(0)

    # --- lecture ---
    def basculer(self):
        if self.essai:
            self.lecture = not self.lecture
            if self.i >= self.n - 1:
                self.i = 0
            self.recaler()

    def recaler(self):
        self.t0, self.i0 = time.perf_counter(), self.i

    def glisser(self, v):
        i = int(float(v))
        if i != self.i:
            self.i = i
            self.recaler()
            self.afficher()

    def aller(self, i):
        if not self.essai:
            return
        self.i = max(0, min(self.n - 1, i))
        self.recaler()
        self.afficher()

    def boucle(self):
        if self.lecture and self.essai:
            i = self.i0 + int((time.perf_counter() - self.t0) * IPS * float(self.vitesse.get()))
            if i >= self.n - 1:
                i, self.lecture = self.n - 1, False
            if i != self.i:
                self.i = i
                self.afficher()
        self.after(1 if self.lecture else 15, self.boucle)

    def image_video(self, i):
        if 0 < i - self.pos_video <= 60:  # avancer image par image est bien plus rapide que se repositionner
            for _ in range(i - self.pos_video - 1):
                self.video.grab()
        else:
            self.video.set(cv2.CAP_PROP_POS_FRAMES, i)
        ok, img = self.video.read()
        self.pos_video = i if ok else -1
        if ok and img.shape[1] != 240:  # retrouver les vrais pixels du jeu
            img = cv2.resize(img, (240, 160), interpolation=cv2.INTER_AREA)
        return img if ok else None

    def afficher(self):
        e, i = self.essai, self.i
        self.curseur.set(i)
        ligne = self.lignes[i] if i < len(self.lignes) else None
        img = self.image_video(i) if self.video else None
        if img is not None:
            rgb = cv2.cvtColor(cv2.resize(img, (L, H), interpolation=cv2.INTER_NEAREST), cv2.COLOR_BGR2RGB)
            self.photo = ImageTk.PhotoImage(Image.fromarray(rgb))
            self.ecran.delete("all")
            self.ecran.create_image(0, 0, image=self.photo, anchor="nw")
        elif ligne:
            self.trajet(i)
        touches = ligne[5] if ligne else 0
        self.manette.montrer(touches)
        t = self.chrono[min(i, len(self.chrono) - 1)] / IPS if ligne else i / IPS
        hors = "" if not ligne or ligne[6] else "   (hors chrono)"
        self.infos.config(text=f"{format_temps(t)} / {format_temps(e.comptees / IPS)}    image {i + 1}/{self.n}{hors}")

    def trajet(self, i):
        """Sans vidéo : le chemin de Wario dans la salle en cours, et sa position."""
        salle = self.lignes[i][2]
        debut = i
        while debut > 0 and self.lignes[debut - 1][2] == salle:
            debut -= 1
        fin = i
        while fin < self.n - 1 and self.lignes[fin + 1][2] == salle:
            fin += 1
        pts = np.array([(l[3], l[4]) for l in self.lignes[debut:fin + 1]], float)
        lo, hi = pts.min(0), pts.max(0)
        ech = min((L - 40) / max(hi[0] - lo[0], 1), (H - 60) / max(hi[1] - lo[1], 1))
        xy = (pts - lo) * ech + [20, 40]
        self.ecran.delete("all")
        self.ecran.create_text(10, 10, anchor="nw", fill=GRIS, font=("Segoe UI", 10),
                               text=f"Pas de vidéo pour cette run · salle {salle} · chemin de Wario")
        if len(xy) > 1:
            self.ecran.create_line(*xy[:i - debut + 1].ravel(), fill=OR, width=2) if i > debut else None
            self.ecran.create_line(*xy[i - debut:].ravel(), fill="#3a3c48", width=1) if i < fin else None
        x, y = xy[i - debut]
        self.ecran.create_oval(x - 6, y - 6, x + 6, y + 6, fill=VERT, outline="")


if __name__ == "__main__":
    ctypes.windll.winmm.timeBeginPeriod(1)  # minuterie précise, pour une lecture fluide
    Replays().mainloop()
