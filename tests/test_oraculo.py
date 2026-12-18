from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]


def _cargar_oraculo():
    ruta = RAIZ / "scripts" / "oraculo.py"
    especificacion = importlib.util.spec_from_file_location("oraculo_prueba", ruta)
    modulo = importlib.util.module_from_spec(especificacion)
    assert especificacion.loader is not None
    sys.modules[especificacion.name] = modulo
    especificacion.loader.exec_module(modulo)
    return modulo


oraculo = _cargar_oraculo()


def git(raiz, *argumentos):
    subprocess.run(
        ["git", "-C", str(raiz), *argumentos],
        capture_output=True,
        check=True,
    )


def test_proyecto_actual_sin_hallazgos_estaticos():
    assert oraculo.revisar_sintaxis(RAIZ) == []
    assert oraculo.revisar_tipado_obsoleto(RAIZ) == []
    assert oraculo.revisar_secretos(RAIZ) == []
    assert [
        hallazgo
        for hallazgo in oraculo.revisar_proteccion(RAIZ)
        if hallazgo.nivel == "error"
    ] == []


def test_detecta_error_de_sintaxis(tmp_path):
    (tmp_path / "roto.py").write_text("def roto(:\n    pass\n", encoding="utf-8")
    hallazgos = oraculo.revisar_sintaxis(tmp_path)
    assert len(hallazgos) == 1
    assert hallazgos[0].archivo == "roto.py"
    assert hallazgos[0].codigo == "sintaxis"
    assert hallazgos[0].linea == 1


def test_detecta_tipado_obsoleto_y_api_retirada(tmp_path):
    (tmp_path / "viejo.py").write_text(
        "from typing import List, Optional\n"
        "import imp\n"
        "from datetime import datetime\n"
        "def f(x: List[str]) -> Optional[int]:\n"
        "    datetime.utcnow()\n"
        "    return None\n",
        encoding="utf-8",
    )
    hallazgos = oraculo.revisar_tipado_obsoleto(tmp_path)
    codigos = [hallazgo.codigo for hallazgo in hallazgos]
    mensajes = " ".join(hallazgo.mensaje for hallazgo in hallazgos)
    assert "tipado-obsoleto" in codigos
    assert "modulo-retirado" in codigos
    assert "api-obsoleta" in codigos
    assert len(hallazgos) == 4
    assert "list[...]" in mensajes
    assert "X | None" in mensajes


def test_codigo_moderno_no_da_hallazgos(tmp_path):
    (tmp_path / "moderno.py").write_text(
        "from datetime import datetime, timezone\n"
        "def f(x: list[str]) -> dict[str, str | None]:\n"
        "    return {valor: None for valor in x}\n",
        encoding="utf-8",
    )
    assert oraculo.revisar_sintaxis(tmp_path) == []
    assert oraculo.revisar_tipado_obsoleto(tmp_path) == []


def test_detecta_tokens_y_claves_privadas(tmp_path):
    token = "123456789:" + "A" * 35
    marca = "-----BEGIN " + "PRIVATE KEY-----"
    (tmp_path / "secreto.py").write_text(f'TOKEN = "{token}"\n', encoding="utf-8")
    (tmp_path / "clave.txt").write_text(marca + "\n", encoding="utf-8")
    hallazgos = oraculo.revisar_secretos(tmp_path)
    codigos = {hallazgo.codigo for hallazgo in hallazgos}
    assert "token-telegram" in codigos
    assert "clave-privada" in codigos


def test_revisa_gitignore_y_basura_de_macos(tmp_path):
    (tmp_path / ".gitignore").write_text(".env\ndatos/\n*.db\n", encoding="utf-8")
    (tmp_path / "bueno.py").write_text("x = 1\n", encoding="utf-8")
    hallazgos = oraculo.revisar_proteccion(tmp_path)
    codigos = [hallazgo.codigo for hallazgo in hallazgos]
    assert "gitignore" in codigos
    assert "basura-macos" not in codigos

    (tmp_path / ".DS_Store").write_bytes(b"basura")
    codigos = [hallazgo.codigo for hallazgo in oraculo.revisar_proteccion(tmp_path)]
    assert "basura-macos" in codigos

    (tmp_path / ".gitignore").write_text(
        ".env\ndatos/\n*.db\n.dev.vars\n.DS_Store\n", encoding="utf-8"
    )
    (tmp_path / ".DS_Store").unlink()
    assert oraculo.revisar_proteccion(tmp_path) == []


def test_carpeta_privada_ignorada_por_git_no_se_analiza(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("No hay git en este entorno")
    git(tmp_path, "init")
    (tmp_path / ".gitignore").write_text(
        ".env\ndatos/\n*.db\n.dev.vars\n.DS_Store\nprivado/\n", encoding="utf-8"
    )
    git(tmp_path, "add", ".gitignore")
    (tmp_path / "privado").mkdir()
    (tmp_path / "privado" / "roto.py").write_text("def roto(:\n", encoding="utf-8")
    token = "123456789:" + "A" * 35
    (tmp_path / "privado" / "secreto.py").write_text(
        f'TOKEN = "{token}"\n', encoding="utf-8"
    )
    assert oraculo.revisar_sintaxis(tmp_path) == []
    assert oraculo.revisar_tipado_obsoleto(tmp_path) == []
    assert oraculo.revisar_secretos(tmp_path) == []


def test_sin_git_usa_alcance_seguro(tmp_path):
    (tmp_path / "bueno.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "acompanante").mkdir()
    (tmp_path / "acompanante" / "roto.py").write_text("def roto(:\n", encoding="utf-8")
    (tmp_path / "privado").mkdir()
    (tmp_path / "privado" / "roto.py").write_text("def privado(:\n", encoding="utf-8")
    (tmp_path / ".oculta").mkdir()
    (tmp_path / ".oculta" / "roto.py").write_text("def oculta(:\n", encoding="utf-8")
    hallazgos = oraculo.revisar_sintaxis(tmp_path)
    assert [hallazgo.archivo for hallazgo in hallazgos] == ["acompanante/roto.py"]


def test_ds_store_ignorado_es_aviso_y_rastreado_es_error(tmp_path, capsys):
    if shutil.which("git") is None:
        pytest.skip("No hay git en este entorno")
    git(tmp_path, "init")
    (tmp_path / ".gitignore").write_text(
        ".env\ndatos/\n*.db\n.dev.vars\n.DS_Store\n", encoding="utf-8"
    )
    git(tmp_path, "add", ".gitignore")
    (tmp_path / ".DS_Store").write_bytes(b"basura")
    hallazgos = oraculo.revisar_proteccion(tmp_path)
    assert len(hallazgos) == 1
    assert hallazgos[0].codigo == "basura-macos"
    assert hallazgos[0].nivel == "aviso"
    codigo = oraculo.main(["--raiz", str(tmp_path), "--sin-pruebas", "--json"])
    datos = json.loads(capsys.readouterr().out)
    assert codigo == 0
    assert datos["ok"] is True
    assert datos["hallazgos"][0]["nivel"] == "aviso"

    git(tmp_path, "add", "-f", ".DS_Store")
    hallazgos = oraculo.revisar_proteccion(tmp_path)
    assert any(
        hallazgo.codigo == "archivo-prohibido" and hallazgo.nivel == "error"
        for hallazgo in hallazgos
    )
    assert not any(hallazgo.codigo == "basura-macos" for hallazgo in hallazgos)
    assert oraculo.main(["--raiz", str(tmp_path), "--sin-pruebas", "--json"]) == 1


def test_revisar_secretos_encuentra_archivo_con_tilde(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("No hay git en este entorno")
    git(tmp_path, "init")
    token = "123456789:" + "A" * 35
    (tmp_path / "revisión.txt").write_text(f"TOKEN={token}\n", encoding="utf-8")
    git(tmp_path, "add", "revisión.txt")
    hallazgos = oraculo.revisar_secretos(tmp_path)
    assert [hallazgo.archivo for hallazgo in hallazgos] == ["revisión.txt"]
    assert hallazgos[0].codigo == "token-telegram"


def test_ordena_linea_y_ejecuta_revision_completa(tmp_path):
    (tmp_path / "bueno.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text(
        ".env\ndatos/\n*.db\n.dev.vars\n.DS_Store\n", encoding="utf-8"
    )
    assert oraculo.revisar_todo(tmp_path) == []


def test_cli_json_sin_pruebas(tmp_path, capsys):
    (tmp_path / "bueno.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text(
        ".env\ndatos/\n*.db\n.dev.vars\n.DS_Store\n", encoding="utf-8"
    )
    codigo = oraculo.main(["--raiz", str(tmp_path), "--sin-pruebas", "--json"])
    datos = json.loads(capsys.readouterr().out)
    assert codigo == 0
    assert datos["ok"] is True
    assert datos["hallazgos"] == []
    assert datos["pruebas"]["ejecutadas"] is False

    (tmp_path / "viejo.py").write_text("from typing import List\n", encoding="utf-8")
    codigo = oraculo.main(["--raiz", str(tmp_path), "--sin-pruebas"])
    salida = capsys.readouterr().out
    assert codigo == 1
    assert "Hallazgos: 1" in salida
    assert "tipado-obsoleto" in salida
