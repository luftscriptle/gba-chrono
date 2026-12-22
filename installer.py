"""Installation : python installer.py --joueur Prénom [Prénom2 ...]     Diagnostic seul : python installer.py --verifier"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent


def ligne(ok, texte, conseil=""):
    print(("[OK] " if ok else "[!!] ") + texte + (f"\n     -> {conseil}" if conseil and not ok else ""))
    return bool(ok)


def modules():
    try:
        import cv2, numpy, PIL.ImageTk, tkinter  # noqa: F401,E401
        return True
    except ImportError as e:
        print("    ", e)
        return False


def verifier():
    import chemins
    ok = ligne(sys.maxsize > 2 ** 32, "Python 64 bits", "installer Python 64 bits")
    ok &= ligne(modules(), "Modules Python", "python -m pip install -r requirements.txt")
    r, m, (rom, testee) = chemins.romstation(), chemins.mgba(), chemins.rom()
    ok &= ligne(r or m, f"RomStation : {r}", "installer RomStation (romstation.fr), ou remplir donnees/chemins.json")
    ok &= ligne(m, f"mGBA : {m}", "dans RomStation, télécharger puis lancer une fois Wario Land 4 (il installe mGBA)")
    ok &= ligne(rom, f"Jeu : {rom}", "dans RomStation, télécharger Wario Land 4, version USA/Europe (pas le patch FR)")
    if rom:
        ligne(testee, "Version du jeu identique à celle testée",
              "autre version : le chrono peut mal lire le jeu, préférer la version USA/Europe")
    return ok


def raccourci(nom, script, icone):
    exe = Path(sys.executable).with_name("pythonw.exe")
    q = lambda t: "'" + str(t).replace("'", "''") + "'"
    ps = (f"$d=[Environment]::GetFolderPath('Desktop');$l=(New-Object -ComObject WScript.Shell).CreateShortcut("
          f"(Join-Path $d {q(nom + '.lnk')}));$l.TargetPath={q(exe)};$l.Arguments={q(chr(34) + str(ICI / script) + chr(34))};"
          f"$l.WorkingDirectory={q(ICI)};" + (f"$l.IconLocation={q(str(icone) + ',0')};" if icone else "") + "$l.Save()")
    return subprocess.run(["powershell", "-NoProfile", "-Command", ps]).returncode == 0


def main():
    for flux in (sys.stdout, sys.stderr):
        flux.reconfigure(errors="replace")
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--joueur", nargs="+", default=[], help="prénoms affichés sur les records")
    a.add_argument("--verifier", action="store_true", help="ne rien installer, juste diagnostiquer")
    a = a.parse_args()
    if sys.version_info < (3, 9) or sys.platform != "win32":
        sys.exit("Il faut Windows et Python 3.9 ou plus récent.")
    if a.verifier:
        sys.exit(not verifier())
    if not modules():
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(ICI / "requirements.txt")], check=True)
    import chemins
    from partage import lire_json, nettoyer_nom
    if noms := [n for n in map(nettoyer_nom, a.joueur) if n]:
        f = ICI / "donnees" / "reglages.json"
        f.parent.mkdir(exist_ok=True)
        r = lire_json(f, {})
        r["joueur"], r["joueurs"] = noms[0], sorted({*r.get("joueurs", []), *noms})
        f.write_text(json.dumps(r), encoding="utf-8")
        ligne(True, f"Joueurs : {', '.join(noms)}")
    icone = chemins.mgba()
    for nom, script in (("Wario Land 4 + chrono", "lancer.pyw"), ("Replays Wario Land 4", "replays.pyw")):
        ligne(raccourci(nom, script, icone), f"Raccourci sur le Bureau : {nom}")
    print()
    pret = verifier()
    print("\nTout est prêt : lance « Wario Land 4 + chrono » depuis le Bureau." if pret
          else "\nIl reste les points [!!] ci-dessus.")
    sys.exit(not pret)


if __name__ == "__main__":
    main()
