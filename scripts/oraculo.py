#!/usr/bin/env python3
"""Oráculo local de calidad del Acompañante de salud.

Revisa sintaxis, tipado obsoleto, secretos, archivos prohibidos y, si se
quiere, ejecuta las pruebas. No instala nada y solo lee archivos del proyecto.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

RAIZ_POR_DEFECTO = Path(__file__).resolve().parents[1]

TIPOS_OBSOLETOS = {
    "List": "list[...]",
    "Dict": "dict[...]",
    "Set": "set[...]",
    "FrozenSet": "frozenset[...]",
    "Tuple": "tuple[...]",
    "Type": "type[...]",
    "Optional": "X | None",
    "Union": "X | Y",
}
MODULOS_RETIRADOS = {
    "imp": "importlib",
    "distutils": "setuptools o la biblioteca estándar actual",
}
CARPETAS_IGNORADAS = {
    ".git",
    ".venv",
    "venv",
    "datos",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".wrangler",
    ".venv-workers",
}
PATRONES_SECRETOS = (
    (
        "token-telegram",
        re.compile(r"(?<!\d)\d{8,10}:[A-Za-z0-9_-]{35}(?!\w)"),
        "Posible token de Telegram en el repositorio.",
    ),
    (
        "clave-privada",
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        "Parece una clave privada en el repositorio.",
    ),
    (
        "clave-api",
        re.compile(r"sk-[A-Za-z0-9]{20,}"),
        "Posible clave de API en el repositorio.",
    ),
)
PATRONES_GITIGNORE = (".env", "datos/", "*.db", ".dev.vars", ".DS_Store")


@dataclass
class Hallazgo:
    archivo: str
    linea: int
    codigo: str
    mensaje: str


def _archivos_python(raiz: Path) -> list[Path]:
    archivos = []
    for ruta in sorted(raiz.rglob("*.py")):
        partes = set(ruta.relative_to(raiz).parts)
        if partes & CARPETAS_IGNORADAS:
            continue
        archivos.append(ruta)
    return archivos


def _relativa(ruta: Path, raiz: Path) -> str:
    try:
        return str(ruta.relative_to(raiz))
    except ValueError:
        return str(ruta)


def revisar_sintaxis(raiz: Path) -> list[Hallazgo]:
    """Comprueba que todos los archivos de Python se pueden compilar."""
    hallazgos: list[Hallazgo] = []
    for ruta in _archivos_python(raiz):
        try:
            texto = ruta.read_text(encoding="utf-8")
        except OSError as error:
            hallazgos.append(
                Hallazgo(_relativa(ruta, raiz), 0, "lectura", f"No se puede leer: {error}")
            )
            continue
        try:
            compile(texto, str(ruta), "exec")
        except SyntaxError as error:
            hallazgos.append(
                Hallazgo(
                    _relativa(ruta, raiz),
                    error.lineno or 0,
                    "sintaxis",
                    f"Error de sintaxis: {error.msg}",
                )
            )
    return hallazgos


def revisar_tipado_obsoleto(raiz: Path) -> list[Hallazgo]:
    """Busca tipado antiguo y APIs retiradas con el árbol de sintaxis."""
    hallazgos: list[Hallazgo] = []
    for ruta in _archivos_python(raiz):
        try:
            texto = ruta.read_text(encoding="utf-8")
            arbol = ast.parse(texto, filename=str(ruta))
        except (OSError, SyntaxError):
            continue
        relativa = _relativa(ruta, raiz)
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.ImportFrom) and nodo.module == "typing":
                for alias in nodo.names:
                    if alias.name in TIPOS_OBSOLETOS:
                        hallazgos.append(
                            Hallazgo(
                                relativa,
                                nodo.lineno,
                                "tipado-obsoleto",
                                f"Usa {TIPOS_OBSOLETOS[alias.name]} en lugar de typing.{alias.name}.",
                            )
                        )
            elif isinstance(nodo, ast.Import):
                for alias in nodo.names:
                    raiz_modulo = alias.name.split(".")[0]
                    if raiz_modulo in MODULOS_RETIRADOS:
                        hallazgos.append(
                            Hallazgo(
                                relativa,
                                nodo.lineno,
                                "modulo-retirado",
                                f"El módulo {raiz_modulo} está retirado; usa {MODULOS_RETIRADOS[raiz_modulo]}.",
                            )
                        )
            elif isinstance(nodo, ast.Attribute):
                if (
                    isinstance(nodo.value, ast.Name)
                    and nodo.value.id == "typing"
                    and nodo.attr in TIPOS_OBSOLETOS
                ):
                    hallazgos.append(
                        Hallazgo(
                            relativa,
                            nodo.lineno,
                            "tipado-obsoleto",
                            f"Usa {TIPOS_OBSOLETOS[nodo.attr]} en lugar de typing.{nodo.attr}.",
                        )
                    )
                if nodo.attr in ("utcnow", "utcfromtimestamp"):
                    hallazgos.append(
                        Hallazgo(
                            relativa,
                            nodo.lineno,
                            "api-obsoleta",
                            f"No uses {nodo.attr}(); usa datetime.now(timezone.utc).",
                        )
                    )
                if (
                    nodo.attr == "makeSuite"
                    and isinstance(nodo.value, ast.Name)
                    and nodo.value.id == "unittest"
                ):
                    hallazgos.append(
                        Hallazgo(
                            relativa,
                            nodo.lineno,
                            "api-obsoleta",
                            "unittest.makeSuite está obsoleto; usa TestLoader.",
                        )
                    )
    return hallazgos


def _archivos_del_proyecto(raiz: Path) -> list[Path]:
    if (raiz / ".git").exists() and shutil.which("git"):
        resultado = subprocess.run(
            ["git", "-C", str(raiz), "ls-files"],
            capture_output=True,
            text=True,
        )
        if resultado.returncode == 0:
            return [raiz / ruta for ruta in resultado.stdout.splitlines() if ruta]
    archivos = []
    for ruta in raiz.rglob("*"):
        if not ruta.is_file():
            continue
        partes = set(ruta.relative_to(raiz).parts)
        if partes & CARPETAS_IGNORADAS:
            continue
        if ruta.name == ".env":
            continue
        archivos.append(ruta)
    return sorted(archivos)


def revisar_secretos(raiz: Path) -> list[Hallazgo]:
    """Busca tokens y claves privadas con formato real en archivos del proyecto."""
    hallazgos: list[Hallazgo] = []
    for ruta in _archivos_del_proyecto(raiz):
        try:
            texto = ruta.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        relativa = _relativa(ruta, raiz)
        for codigo, patron, mensaje in PATRONES_SECRETOS:
            for coincidencia in patron.finditer(texto):
                linea = texto.count("\n", 0, coincidencia.start()) + 1
                hallazgos.append(Hallazgo(relativa, linea, codigo, mensaje))
    return hallazgos


def revisar_proteccion(raiz: Path) -> list[Hallazgo]:
    """Revisa .gitignore, archivos rastreados y basura de macOS."""
    hallazgos: list[Hallazgo] = []
    gitignore = raiz / ".gitignore"
    if not gitignore.exists():
        hallazgos.append(
            Hallazgo(".gitignore", 0, "gitignore", "Falta el archivo .gitignore.")
        )
    else:
        lineas = {
            linea.strip()
            for linea in gitignore.read_text(encoding="utf-8").splitlines()
            if linea.strip() and not linea.strip().startswith("#")
        }
        for patron in PATRONES_GITIGNORE:
            if patron not in lineas:
                hallazgos.append(
                    Hallazgo(
                        ".gitignore",
                        0,
                        "gitignore",
                        f"Falta el patrón {patron} en .gitignore.",
                    )
                )
    if (raiz / ".git").exists() and shutil.which("git"):
        resultado = subprocess.run(
            ["git", "-C", str(raiz), "ls-files"],
            capture_output=True,
            text=True,
        )
        if resultado.returncode == 0:
            for archivo in resultado.stdout.splitlines():
                nombre = Path(archivo).name
                if (
                    archivo == ".env"
                    or archivo.startswith("datos/")
                    or archivo.endswith(".db")
                    or nombre == ".DS_Store"
                    or nombre.startswith("._")
                ):
                    hallazgos.append(
                        Hallazgo(
                            archivo,
                            0,
                            "archivo-prohibido",
                            "Este archivo sensible no debería estar rastreado por git.",
                        )
                    )
    for ruta in raiz.rglob("*"):
        partes = set(ruta.relative_to(raiz).parts)
        if partes & CARPETAS_IGNORADAS:
            continue
        if ruta.is_file() and (
            ruta.name == ".DS_Store" or ruta.name.startswith("._")
        ):
            hallazgos.append(
                Hallazgo(
                    _relativa(ruta, raiz),
                    0,
                    "basura-macos",
                    "Hay un archivo basura de macOS; bórralo.",
                )
            )
    return hallazgos


def ejecutar_pruebas(raiz: Path) -> dict:
    """Ejecuta pytest en la raíz indicada y devuelve el resultado."""
    try:
        resultado = subprocess.run(
            [sys.executable, "-m", "pytest", "-q"],
            cwd=str(raiz),
            capture_output=True,
            text=True,
            timeout=180,
        )
        salida = (resultado.stdout + resultado.stderr).strip()
        codigo = resultado.returncode
    except Exception as error:  # noqa: BLE001
        salida = f"No se han podido ejecutar las pruebas: {error}"
        codigo = 1
    resumen = salida.splitlines()[-1] if salida else ""
    return {"ejecutadas": True, "codigo": codigo, "resumen": resumen}


def revisar_todo(raiz: Path) -> list[Hallazgo]:
    hallazgos: list[Hallazgo] = []
    for revision in (
        revisar_sintaxis,
        revisar_tipado_obsoleto,
        revisar_secretos,
        revisar_proteccion,
    ):
        hallazgos.extend(revision(raiz))
    return hallazgos


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Oráculo de calidad del proyecto")
    parser.add_argument(
        "--raiz",
        default=str(RAIZ_POR_DEFECTO),
        help="Carpeta del proyecto que se quiere revisar.",
    )
    parser.add_argument(
        "--sin-pruebas",
        action="store_true",
        help="No ejecuta pytest; solo hace las revisiones estáticas.",
    )
    parser.add_argument("--json", action="store_true", help="Muestra el resultado en JSON.")
    args = parser.parse_args(argv)

    raiz = Path(args.raiz).resolve()
    hallazgos = revisar_todo(raiz)
    pruebas = {"ejecutadas": False, "codigo": 0, "resumen": "no ejecutadas"}
    if not args.sin_pruebas:
        pruebas = ejecutar_pruebas(raiz)
    ok = not hallazgos and (not pruebas["ejecutadas"] or pruebas["codigo"] == 0)

    if args.json:
        print(
            json.dumps(
                {
                    "ok": ok,
                    "raiz": str(raiz),
                    "hallazgos": [asdict(hallazgo) for hallazgo in hallazgos],
                    "pruebas": pruebas,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if ok else 1

    print("Oráculo del Acompañante de salud")
    print(f"Revisando: {raiz}")
    if hallazgos:
        print(f"Hallazgos: {len(hallazgos)}")
        for hallazgo in hallazgos:
            ubicacion = hallazgo.archivo
            if hallazgo.linea:
                ubicacion += f":{hallazgo.linea}"
            print(f" - {ubicacion} [{hallazgo.codigo}] {hallazgo.mensaje}")
    else:
        print("Hallazgos: ninguno")
    if pruebas["ejecutadas"]:
        estado = "correctas" if pruebas["codigo"] == 0 else "con fallos"
        print(f"Pruebas: {estado} ({pruebas['resumen']})")
    else:
        print("Pruebas: no ejecutadas (--sin-pruebas)")
    print("Resultado: todo correcto" if ok else "Resultado: hay cosas que revisar")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
