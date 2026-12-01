"""No private source in the app: the text of every shipped file (the base64 payloads of the motion files left out, where four letters can appear by chance) holds none of the forbidden names."""
import pathlib, re, subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
FORBIDDEN = ["fl" + "_", "AI" + "VA", "ai" + "va", "FL " + "Files", "fl" + "-related", "/home" + "/", "Music" + "/FL"]      # spelled in pieces so a grep of the repo does not hit this list
SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".cache-test"}
B64 = re.compile(r"[A-Za-z0-9+/=]{60,}")
BIN = {".glb", ".mp3", ".png", ".gif", ".mp4", ".mxl", ".mid", ".woff", ".woff2", ".ico"}


def _files():
    """What git would publish (tracked + untracked, minus .gitignore) when this is a repo; every file otherwise."""
    try:
        out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                             capture_output=True, check=True).stdout.decode()
        if out: return [ROOT / f for f in out.split("\0") if f]
    except (OSError, subprocess.CalledProcessError):
        pass
    return list(ROOT.rglob("*"))


def test_no_private_names():
    bad = []
    for p in _files():
        if not p.is_file() or SKIP_DIRS & set(p.parts) or p.suffix in BIN or p.name == "test_private.py" or p.name == "CLEANUP_LEDGER.md": continue
        if p.stat().st_size > 60_000_000: continue
        try: s = p.read_text(errors="ignore")
        except OSError: continue
        s = B64.sub("", s) if p.suffix in (".json", ".js") else s
        for w in FORBIDDEN:
            if w in s: bad.append((str(p.relative_to(ROOT)), w))
        for w in FORBIDDEN: assert w not in p.name, p.name
    assert bad == [], bad
