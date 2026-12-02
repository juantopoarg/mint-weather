#!/usr/bin/env python3
"""Actualizador automático: compara la versión local con la del repositorio e instala la nueva."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

REPO = "juantopoarg/mint-weather"
BRANCH = "main"
RAW = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/mint-weather@liwko"
FILES = ["desklet.js", "settings-schema.json", "smn.py", "stylesheet.css", "actualizar.py", "icon.png", "metadata.json"]
HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = re.compile(r"^\d{1,4}(\.\d{1,4}){1,3}$")


def fetch(name):
    response = subprocess.run(
        ["curl", "--disable", "--silent", "--fail", "--location", "--proto", "=https", "--proto-redir", "=https",
         "--max-time", "20", "--max-filesize", "1048576", f"{RAW}/{name}"],
        capture_output=True, check=True, timeout=25)
    return response.stdout


def key(version):
    return tuple(int(part) for part in version.split("."))


def validate(name, data):
    if not data:
        raise ValueError(f"{name} vacío")
    if name.endswith(".json"):
        json.loads(data)
    elif name.endswith(".py"):
        compile(data, name, "exec")
    elif name == "desklet.js" and b"function main(metadata, id)" not in data:
        raise ValueError("desklet.js incompleto")


def run():
    with open(os.path.join(HERE, "metadata.json"), encoding="utf-8") as handle:
        local = json.load(handle)
    remote = json.loads(fetch("metadata.json"))
    if remote.get("uuid") != local.get("uuid") or not VERSION.match(str(remote.get("version", ""))):
        raise ValueError("metadata remota inválida")
    if key(remote["version"]) <= key(local["version"]):
        return {"status": "current", "version": local["version"]}
    files = {name: fetch(name) for name in FILES}
    for name, data in files.items():
        validate(name, data)
    backup = os.path.join(os.path.expanduser("~/.local/share/mint-widgets-respaldos"),
                          f"mint-weather-update-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}")
    os.makedirs(os.path.dirname(backup), exist_ok=True)
    shutil.copytree(HERE, backup)
    for name in FILES:  # metadata.json va al final: la versión solo avanza si todo se copió
        fd, temp = tempfile.mkstemp(dir=HERE, prefix=".upd-")
        with os.fdopen(fd, "wb") as handle:
            handle.write(files[name])
        os.replace(temp, os.path.join(HERE, name))
    return {"status": "updated", "version": remote["version"], "from": local["version"]}


if __name__ == "__main__":
    try:
        print(json.dumps(run(), ensure_ascii=True))
    except (OSError, ValueError, SyntaxError, subprocess.SubprocessError):
        print(json.dumps({"status": "error"}))
        sys.exit(1)
