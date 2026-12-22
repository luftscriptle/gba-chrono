"""Trouve RomStation, mGBA et la ROM sur ce PC. Forçable dans donnees/chemins.json : {"mgba": "...", "rom": "..."}"""
import hashlib
import json
import winreg
import zipfile
from pathlib import Path

ICI = Path(__file__).resolve().parent
FICHIER = ICI / "donnees" / "chemins.json"
SHA1 = "b9fe05a8080e124b67bce6a623234ee3b518a2c1"  # Wario Land 4 (USA, Europe), la version testée


def forces():
    try:
        d = json.loads(FICHIER.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def romstation():
    """Dossier d'installation de RomStation, ou None."""
    pistes = []
    for racine in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for cle in (r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
                    r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"):
            try:
                with winreg.OpenKey(racine, cle) as k:
                    for i in range(winreg.QueryInfoKey(k)[0]):
                        try:
                            with winreg.OpenKey(k, winreg.EnumKey(k, i)) as s:
                                if "romstation" in winreg.QueryValueEx(s, "DisplayName")[0].lower():
                                    pistes.append(Path(winreg.QueryValueEx(s, "InstallLocation")[0]))
                        except OSError:
                            pass
            except OSError:
                pass
    pistes += [Path(f"{l}:/RomStation") for l in "CDEF"]
    return next((p for p in pistes if (p / "RomStation.exe").exists()), None)


def mgba():
    if f := forces().get("mgba"):
        return Path(f) if Path(f).exists() else None
    r = romstation()
    trouves = sorted(r.glob("app/emulators/downloads/mGBA/files/*/mGBA.exe")) if r else []
    return trouves[-1] if trouves else None


def contenu(rom):
    """Octets de la ROM (dans un .gba ou un .zip), ou None."""
    try:
        if rom.suffix.lower() != ".zip":
            return rom.read_bytes()
        with zipfile.ZipFile(rom) as z:
            noms = [n for n in z.namelist() if n.lower().endswith(".gba") and z.getinfo(n).file_size <= 1 << 25]
            return z.read(noms[0]) if noms else None
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        return None


def rom():
    """(chemin, version testée ?) ; (None, False) si rien. La version USA/Europe exacte d'abord."""
    if f := forces().get("rom"):
        d = contenu(Path(f))
        return (Path(f), hashlib.sha1(d).hexdigest() == SHA1) if d else (None, False)
    r = romstation()
    if not r:
        return None, False
    autre = None
    for motif in ("app/cache/scripts/unpack/*/*ario*and*4*.gba", "app/games/downloads/*ario*and*4*/files/**/*.gba",
                  "app/games/downloads/*ario*and*4*/files/**/*.zip"):
        for f in sorted(r.glob(motif)):
            d = contenu(f)
            if not d or d[0xAC:0xB0] != b"AWAE":
                continue
            if hashlib.sha1(d).hexdigest() == SHA1:
                return f, True
            autre = autre or f
    return autre, False
