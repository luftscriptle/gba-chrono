"""Lance Wario Land 4 (le mGBA de RomStation, mêmes réglages et sauvegarde) et le chrono, sauf ce qui tourne déjà."""
import subprocess
import sys
from pathlib import Path
from tkinter import messagebox

import chemins

ICI = Path(__file__).resolve().parent


def tourne(motif):
    sortie = subprocess.run(["powershell", "-NoProfile", "-Command",
                             "Get-CimInstance Win32_Process | ForEach-Object { $_.Name + ' ' + $_.CommandLine }"],
                            capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW).stdout
    return any(motif(l.lower()) for l in sortie.splitlines())


if not tourne(lambda l: "chrono.pyw" in l):
    subprocess.Popen([str(Path(sys.executable).with_name("pythonw.exe")), str(ICI / "chrono.pyw")], cwd=ICI)

if not tourne(lambda l: l.startswith("mgba.exe")):
    mgba, (rom, _), romstation = chemins.mgba(), chemins.rom(), chemins.romstation()
    if mgba and rom:
        subprocess.Popen([str(mgba), "-f", str(rom)], cwd=mgba.parent)
    elif romstation:  # jeu ou émulateur pas encore téléchargé : on passe par RomStation
        subprocess.Popen([str(romstation / "RomStation.exe")])
    else:
        messagebox.showerror("Wario Land 4", "RomStation est introuvable.\nLance le jeu toi-même dans mGBA : "
                             "le chrono, lui, est ouvert et le détectera.")
