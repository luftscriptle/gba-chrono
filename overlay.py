"""Colonne affichée dans une bande noire de mGBA (l'image GBA est en 3:2), transparente aux clics."""
import ctypes as C
import ctypes.wintypes as W
import os
import threading
import tkinter as tk

from memoire import fenetres_wl4, u32

NOIR, TEXTE, GRIS, OR = "#000000", "#f0f0f0", "#8a8d99", "#ffd24a"
LARGEUR_MIN = 110  # en dessous, la bande est trop étroite : petit cadre posé sur le jeu

u32.GetWindowLongPtrW.restype = C.c_ssize_t
u32.GetWindowLongPtrW.argtypes = [W.HWND, C.c_int]
u32.SetWindowLongPtrW.argtypes = [W.HWND, C.c_int, C.c_ssize_t]
u32.SetWindowPos.argtypes = [W.HWND, W.HWND, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT]
u32.GetClientRect.argtypes = [W.HWND, C.POINTER(W.RECT)]
u32.ClientToScreen.argtypes = [W.HWND, C.POINTER(W.POINT)]
u32.IsIconic.argtypes = [W.HWND]
u32.IsWindow.argtypes = [W.HWND]
STYLE = 0x80000 | 0x20 | 0x80 | 0x8000000  # LAYERED, TRANSPARENT (clics), TOOLWINDOW (pas d'Alt+Tab), NOACTIVATE
u32.WindowFromPoint.restype = W.HWND
u32.WindowFromPoint.argtypes = [W.POINT]


def place(largeur, hauteur, cote):
    """(x, largeur de colonne, dans une bande ?) à l'intérieur de la fenêtre de mGBA."""
    bande = int((largeur - min(largeur, hauteur * 3 / 2)) / 2)
    dans_bande = bande >= LARGEUR_MIN
    w = bande if dans_bande else 170
    return (0 if cote == "gauche" else largeur - w), w, dans_bande


class Raccourcis(threading.Thread):
    """Raccourcis globaux Ctrl+Alt+<lettre>, actifs même quand le jeu a le clavier."""

    def __init__(self, lettres, file):
        super().__init__(daemon=True)
        self.lettres, self.file = lettres, file

    def run(self):
        for i, c in enumerate(self.lettres):
            u32.RegisterHotKey(None, i + 1, 0x4003, ord(c))  # Ctrl + Alt, sans répétition
        m = W.MSG()
        while u32.GetMessageW(C.byref(m), None, 0, 0) > 0:
            if m.message == 0x0312:
                self.file.put(self.lettres[m.wParam - 1])


class Overlay(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent, bg=NOIR)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.visible, self.geo = False, None
        lab = lambda couleur=TEXTE: tk.Label(self, bg=NOIR, fg=couleur, bd=0, justify="center")
        self.niveau, self.temps, self.record, self.dernier = lab(), lab(), lab(GRIS), lab(GRIS)
        self.titre, self.total, self.objets = lab(OR), lab(OR), lab(OR)
        self.joueur, self.score = lab(OR), lab()
        self.liste = tk.Frame(self, bg=NOIR)
        self.lignes = []
        for w, haut in ((self.joueur, 12), (self.niveau, 10), (self.temps, 6), (self.record, 2), (self.objets, 10), (self.dernier, 14),
                        (self.titre, 26), (self.liste, 4), (self.total, 14), (self.score, 14)):
            w.pack(fill="x", pady=(haut, 0))
        self.mgba = []

    def remplir(self, titre, niveaux, total):
        """niveaux : [(nom, temps affiché)]"""
        self.titre.config(text=titre)
        self.total.config(text=total)
        for w in self.liste.winfo_children():
            w.destroy()
        self.lignes = []
        for nom, temps in niveaux:
            a = tk.Label(self.liste, text=nom, bg=NOIR, fg=GRIS, bd=0)
            b = tk.Label(self.liste, text=temps, bg=NOIR, fg=TEXTE, bd=0)
            a.pack(fill="x", pady=(6, 0))
            b.pack(fill="x")
            self.lignes += [a, b]
        if self.geo:
            self._polices(self.geo[2])

    def _polices(self, w):
        p = lambda taille, police="Segoe UI": (police, -max(9, round(w * taille)), "bold")
        for lab, taille in ((self.niveau, .095), (self.record, .085), (self.objets, .09), (self.dernier, .08), (self.titre, .085),
                            (self.total, .085), (self.joueur, .1), (self.score, .09)):
            lab.config(font=p(taille), wraplength=w - 8)
        self.temps.config(font=p(.2, "Consolas"))
        for i, lab in enumerate(self.lignes):
            lab.config(font=p(.08 if i % 2 else .072), wraplength=w - 8)

    def suivre(self, cote):
        """Se colle à mGBA. Se cache s'il est réduit ou recouvert par une autre fenêtre."""
        geo = None
        if not self.mgba or not u32.IsWindow(self.mgba[0][0]):
            self.mgba = fenetres_wl4()
        for hwnd, pid in self.mgba:
            r, o = W.RECT(), W.POINT()
            if u32.IsIconic(hwnd) or not u32.GetClientRect(hwnd, C.byref(r)) or not r.right or not r.bottom:
                continue
            u32.ClientToScreen(hwnd, C.byref(o))
            x, w, bande = place(r.right, r.bottom, cote)
            dessous = u32.WindowFromPoint(W.POINT(o.x + x + w // 2, o.y + r.bottom // 2))
            vu = W.DWORD()
            u32.GetWindowThreadProcessId(dessous, C.byref(vu))
            if vu.value in (pid, os.getpid()):
                geo = (o.x + x, o.y, w, r.bottom if bande else None, bande)
            break
        if geo is None:
            if self.visible:
                self.withdraw()
                self.visible = False
            return
        if geo != self.geo:
            self.geo = geo
            self._polices(geo[2])
            self.attributes("-alpha", 1.0 if geo[4] else 0.75)
        if not self.visible:
            self.deiconify()
            self.visible = True
        self.update_idletasks()
        h = geo[3] or self.winfo_reqheight() + 10
        self.geometry(f"{geo[2]}x{h}+{geo[0]}+{geo[1]}")
        # Tk réécrit ces styles quand il montre la fenêtre : on les remet s'il le faut.
        hwnd = int(self.wm_frame(), 16)
        style = u32.GetWindowLongPtrW(hwnd, -20)
        if style & STYLE != STYLE:
            u32.SetWindowLongPtrW(hwnd, -20, style | STYLE)
        u32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x13)  # au premier plan, sans prendre le focus
