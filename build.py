"""Build the KiCad Plugin and Content Manager (PCM) package.

    python build.py

Makes, in dist/:
  - <id>_v<version>.zip              the package: upload it to the GitHub release
  - metadata_for_kicad_repo.json     the entry for the KiCad add-ons repository merge request
                                     (download URL, SHA256 and sizes filled in)
"""
import hashlib
import json
import os
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_URL = "https://github.com/BPS-Corp/kicad-export-all"
SKIP_DIRS = {"__pycache__"}
SKIP_FILES = {"export_all_defaults.json"}


def main():
    with open(os.path.join(HERE, "metadata.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    ver = meta["versions"][0]["version"]
    ident = meta["identifier"]

    # the plugin's own version must match
    init = open(os.path.join(HERE, "plugins", "__init__.py"), encoding="utf-8").read()
    assert '__version__ = "%s"' % ver in init, "plugins/__init__.py __version__ does not match metadata.json"

    dist = os.path.join(HERE, "dist")
    os.makedirs(dist, exist_ok=True)
    zip_name = "%s_v%s.zip" % (ident.replace(".", "_"), ver)
    zip_path = os.path.join(dist, zip_name)

    install_size = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for folder in ("plugins", "resources"):
            for root, dirs, files in os.walk(os.path.join(HERE, folder)):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                for f in sorted(files):
                    if f in SKIP_FILES or f.endswith(".pyc"):
                        continue
                    full = os.path.join(root, f)
                    arc = os.path.relpath(full, HERE).replace(os.sep, "/")
                    z.write(full, arc)
                    install_size += os.path.getsize(full)
        pkg_meta = json.dumps(meta, indent=2, ensure_ascii=False) + "\n"
        z.writestr("metadata.json", pkg_meta)
        install_size += len(pkg_meta.encode("utf-8"))

    data = open(zip_path, "rb").read()
    repo_meta = json.loads(json.dumps(meta))
    repo_meta["versions"][0].update({
        "download_url": "%s/releases/download/v%s/%s" % (REPO_URL, ver, zip_name),
        "download_sha256": hashlib.sha256(data).hexdigest(),
        "download_size": len(data),
        "install_size": install_size,
    })
    out = os.path.join(dist, "metadata_for_kicad_repo.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(repo_meta, fh, indent=2, ensure_ascii=False)
        fh.write("\n")

    print("package :", zip_path, "(%d bytes)" % len(data))
    print("sha256  :", repo_meta["versions"][0]["download_sha256"])
    print("repo md :", out)
    print("release : tag v%s, attach %s" % (ver, zip_name))


if __name__ == "__main__":
    main()
