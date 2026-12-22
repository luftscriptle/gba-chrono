"""Lecture de la RAM de Wario Land 4 dans le processus mGBA.

Écritures : Jeu.remettre_a_neuf et neuf.py, pour rejouer un niveau fini comme neuf."""
import ctypes as C
import ctypes.wintypes as W
import time
from dataclasses import dataclass

k32 = C.WinDLL("kernel32", use_last_error=True)
u32 = C.WinDLL("user32", use_last_error=True)

PROCESS_VM_READ, PROCESS_QUERY, PROCESS_ECRIRE = 0x0010, 0x0400, 0x0028
TAILLE_RAM = 0x48000  # mGBA alloue EWRAM (0x40000) + IWRAM (0x8000) d'un bloc
DEBUT_IWRAM = 0x40000


class MBI(C.Structure):
    _fields_ = [("base", C.c_uint64), ("alloc", C.c_uint64), ("alloc_prot", W.DWORD), ("_1", W.DWORD),
                ("taille", C.c_uint64), ("etat", W.DWORD), ("prot", W.DWORD), ("type", W.DWORD), ("_2", W.DWORD)]


ENUMPROC = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
k32.OpenProcess.restype = W.HANDLE
k32.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
k32.CloseHandle.argtypes = [W.HANDLE]
k32.VirtualQueryEx.argtypes = [W.HANDLE, C.c_uint64, C.POINTER(MBI), C.c_size_t]
k32.VirtualQueryEx.restype = C.c_size_t
k32.ReadProcessMemory.argtypes = [W.HANDLE, C.c_uint64, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t)]
k32.WriteProcessMemory.argtypes = k32.ReadProcessMemory.argtypes
u32.EnumWindows.argtypes = [ENUMPROC, W.LPARAM]
u32.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, C.c_int]
u32.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]


@dataclass
class Etat:
    """Une photo des variables utiles (adresses IWRAM 0x3000000 + offset)."""
    image: int        # 0x0C41 : +1 à chaque tour de la boucle du jeu, modulo 256
    graine: int       # 0x0006 : +1 par image aussi, mais saute à chaque tirage aléatoire
    passage: int      # 0x0002
    numero: int       # 0x0003 : 0-3 niveaux, 4 boss
    difficulte: int   # 0x0017
    salle: int        # 0x0024
    sortie: int       # 0x0048 : 2 vortex, 5 boss battu, 0/1/3/4 échec, 6 porte d'entrée
    pause: int        # 0x0C35
    mode: int         # 0x0C3A : 1 sélection, 2 niveau, 4 pause, ...
    sous_mode: int    # 0x0C3C : 2 jeu actif, 6 sortie de niveau, 7 pause boss
    touches: int      # 0x1844
    x: int            # 0x18AA
    y: int            # 0x18AC
    attente: int      # 0x19F6 : > 0 tant que l'intro du niveau bloque Wario
    joyaux: tuple = (0, 0, 0, 0)  # 0x0C07-0x0C0A : 0 pas pris, 1-2 pris dans cette run, 3 déjà dans la sauvegarde
    cd: int = 0       # 0x0C0B : idem
    keyzer: int = 0   # 0x0C0C : 0 pas pris, 1 pris dans cette run, 2 déjà dans la sauvegarde


def fenetres_wl4():
    """[(fenêtre, pid)] des mGBA qui font tourner le jeu."""
    trouvees = []

    def cb(hwnd, _):
        t = C.create_unicode_buffer(256)
        u32.GetWindowTextW(hwnd, t, 256)
        if t.value.startswith("mGBA") and "wario land 4" in t.value.lower():
            pid = W.DWORD()
            u32.GetWindowThreadProcessId(hwnd, C.byref(pid))
            trouvees.append((hwnd, pid.value))
        return True

    u32.EnumWindows(ENUMPROC(cb), 0)
    return trouvees


class Jeu:
    def __init__(self):
        self.h = None
        self.iwram = 0
        self.buf = C.create_string_buffer(0x2000)

    def connecter(self):
        self.fermer()
        for _, pid in fenetres_wl4():
            h = k32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY | PROCESS_ECRIRE, False, pid)
            if not h:
                continue
            self.h = h
            a, m = 0, MBI()
            while a < 0x7FFFFFFF0000 and k32.VirtualQueryEx(h, a, C.byref(m), C.sizeof(m)):
                if m.etat == 0x1000 and m.type == 0x20000 and m.taille == TAILLE_RAM and m.prot == 4:
                    self.iwram = m.base + DEBUT_IWRAM
                    e = self.lire()
                    if e and e.passage <= 6 and e.numero <= 6 and e.mode <= 13 and e.difficulte <= 2:
                        return True
                a = m.base + m.taille
            self.fermer()
        return False

    def fermer(self):
        if self.h:
            k32.CloseHandle(self.h)
        self.h = None

    def _photo(self, n, debut=0):
        lu = C.c_size_t()
        if not k32.ReadProcessMemory(self.h, self.iwram + debut, self.buf, n, C.byref(lu)) or lu.value != n:
            return None
        return self.buf.raw[:n]

    def attendre_image(self, image, duree=0.01):
        """Guette sans pause le compteur d'images : mGBA en calcule parfois 2 ou 3 d'affilée."""
        fin = time.perf_counter() + duree
        while time.perf_counter() < fin:
            d = self._photo(1, 0xC41)
            if not d or d[0] != image:
                return

    def lire_octets(self, offset, n):
        return self._photo(n, offset)

    def ecrire_octets(self, offset, donnees):
        ecrit = C.c_size_t()
        return bool(k32.WriteProcessMemory(self.h, self.iwram + offset, donnees, len(donnees), C.byref(ecrit)))

    def remettre_a_neuf(self):
        """Rend joyaux, CD et Keyzer à nouveau ramassables. La sauvegarde ne perd rien : le jeu ne fait qu'y ajouter."""
        d = self._photo(6, 0xC07)
        if not d:
            return False
        neuf = bytes([0 if v == 3 else v for v in d[:5]] + [0 if d[5] == 2 else d[5]])
        ecrit = C.c_size_t()
        return neuf != d and bool(k32.WriteProcessMemory(self.h, self.iwram + 0xC07, neuf, 6, C.byref(ecrit)))

    def lire(self):
        """Photo cohérente, ou None si l'émulateur n'est plus là."""
        for _ in range(4):
            d = self._photo(0x1A00)
            d2 = self._photo(1, 0xC41) if d else None
            if not d2:
                return None
            if d[0xC41] == d2[0]:  # le jeu n'a pas changé d'image pendant la lecture
                break
        u16 = lambda o: d[o] | d[o + 1] << 8
        return Etat(image=d[0xC41], graine=u16(6), passage=d[2], numero=d[3], difficulte=d[0x17], salle=d[0x24], sortie=d[0x48],
                    pause=d[0xC35], mode=u16(0xC3A), sous_mode=u16(0xC3C), touches=u16(0x1844) & 0x3FF,
                    x=u16(0x18AA), y=u16(0x18AC), attente=u16(0x19F6),
                    joyaux=tuple(d[0xC07:0xC0B]), cd=d[0xC0B], keyzer=d[0xC0C])
