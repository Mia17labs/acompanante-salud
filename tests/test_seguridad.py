"""Pruebas de seguridad: autorización, inyección, secretos y entradas raras.

Usan datos inventados y no se conectan a Internet.
"""

import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from acompanante import conversacion, db
from acompanante.bot import atender_mensajes
from acompanante.config import Config
from acompanante.modelos import Cita, Tension
from acompanante.notificador import ErrorDeEnvio, NotificadorTelegram

RAIZ = Path(__file__).resolve().parents[1]
PATRON_TELEGRAM = re.compile(r"(?<!\d)\d{8,10}:[A-Za-z0-9_-]{35}(?!\w)")
PATRON_CLAVE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")


def archivos_versionados(raiz: Path) -> list[str]:
    resultado = subprocess.run(
        ["git", "-C", str(raiz), "ls-files", "-z"],
        capture_output=True,
        check=True,
    )
    return [os.fsdecode(ruta) for ruta in resultado.stdout.split(b"\0") if ruta]


def buscar_tokens_reales(raiz: Path) -> list[str]:
    if shutil.which("git") and (raiz / ".git").exists():
        rutas = [raiz / ruta for ruta in archivos_versionados(raiz)]
    else:
        rutas = [
            ruta
            for ruta in raiz.rglob("*")
            if ruta.is_file()
            and not any(
                parte in {".git", ".venv", "datos", "__pycache__"}
                for parte in ruta.parts
            )
            and ruta.name != ".env"
        ]
    encontrados = []
    for ruta in rutas:
        try:
            texto = ruta.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if PATRON_TELEGRAM.search(texto) or PATRON_CLAVE.search(texto):
            encontrados.append(str(ruta.relative_to(raiz)))
    return encontrados


def test_el_bot_ignora_mensajes_de_otro_chat(cfg, monkeypatch):
    cfg.telegram_token = "123:ABC"
    cfg.telegram_chat_id = "999"
    enviados = []

    class TelegramFalso:
        def __init__(self, token, chat_id):
            self.chat_id = chat_id

        def enviar(self, texto):
            enviados.append((self.chat_id, texto))

    monkeypatch.setattr("acompanante.bot.NotificadorTelegram", TelegramFalso)
    monkeypatch.setattr(
        "acompanante.bot.leer_mensajes",
        lambda token, offset=None, abrir=None: [
            {"update_id": 7, "chat_id": "1000", "texto": "/citas", "foto": ""},
        ],
    )

    con = db.conectar(cfg.ruta_bd)
    atender_mensajes(con, cfg)
    con.close()

    assert enviados == []


def test_mensajes_sql_peligrosos_se_guardan_como_texto(cfg):
    titulo = "Analítica'; DROP TABLE citas; --"
    lugar = 'Centro "de ejemplo"; DELETE FROM citas;'
    con = db.conectar(cfg.ruta_bd)
    db.guardar_cita(
        con,
        Cita(titulo=titulo, fecha_hora=datetime(2026, 11, 12, 8, 30), lugar=lugar),
    )
    citas = db.listar_citas(con)
    con.close()

    assert len(citas) == 1
    assert citas[0].titulo == titulo
    assert citas[0].lugar == lugar


def test_gitignore_bloquea_secretos_datos_y_respaldos():
    lineas = {
        linea.strip()
        for linea in (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()
        if linea.strip() and not linea.strip().startswith("#")
    }
    for patron in (".env", "datos/", "*.db", ".dev.vars", ".wrangler/", "*.bak.sql"):
        assert patron in lineas


def test_no_hay_archivos_sensibles_rastreados_por_git():
    if shutil.which("git") is None or not (RAIZ / ".git").exists():
        pytest.skip("No hay repositorio git en este entorno")
    archivos = archivos_versionados(RAIZ)
    prohibidos = [
        archivo
        for archivo in archivos
        if archivo == ".env"
        or archivo.startswith("datos/")
        or archivo.endswith(".db")
        or archivo.endswith(".bak")
        or Path(archivo).name == ".DS_Store"
    ]
    assert prohibidos == []


def test_el_env_de_ejemplo_no_trae_claves():
    valores = {}
    for linea in (RAIZ / ".env.example").read_text(encoding="utf-8").splitlines():
        limpia = linea.strip()
        if limpia and not limpia.startswith("#") and "=" in limpia:
            clave, valor = limpia.split("=", 1)
            valores[clave.strip()] = valor.strip()
    assert valores.get("TELEGRAM_TOKEN", "") == ""
    assert valores.get("IA_API_KEY", "") == ""
    assert valores.get("IA_PROVEEDOR", "ninguno") in ("", "ninguno")


def test_un_error_de_red_sin_url_no_anade_el_token():
    """Un fallo genérico sin la URL no añade el token.

    El saneamiento de errores que sí incluyen la URL de la petición se hará
    en un cambio separado del notificador; esta prueba no cubre ese caso.
    """
    token = "123456789:CLAVE_DE_PRUEBA_INVENTADA"

    def abrir_falla(peticion, timeout=None):
        raise RuntimeError("fallo de red inventado")

    notificador = NotificadorTelegram(token, "999", abrir=abrir_falla)
    with pytest.raises(ErrorDeEnvio) as error:
        notificador.enviar("Hola")
    assert token not in str(error.value)
    assert "fallo de red inventado" in str(error.value)


def test_no_hay_tokens_reales_en_archivos_del_repositorio():
    assert buscar_tokens_reales(RAIZ) == []


def test_detector_encuentra_token_en_archivo_con_tilde(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("No hay git en este entorno")
    subprocess.run(
        ["git", "-C", str(tmp_path), "init"], capture_output=True, check=True
    )
    token = "123456789:" + ("A" * 35)
    (tmp_path / "revisión.txt").write_text(f"TOKEN={token}\n", encoding="utf-8")
    subprocess.run(
        ["git", "-C", str(tmp_path), "add", "revisión.txt"],
        capture_output=True,
        check=True,
    )
    assert buscar_tokens_reales(tmp_path) == ["revisión.txt"]


def test_no_se_usan_eval_exec_ni_ordenes_del_sistema_en_la_app():
    prohibidas = ("eval(", "exec(", "os.system(", "subprocess.Popen(", "shell=True")
    encontradas = []
    for ruta in sorted((RAIZ / "acompanante").glob("*.py")):
        texto = ruta.read_text(encoding="utf-8")
        for prohibida in prohibidas:
            if prohibida in texto:
                encontradas.append((ruta.name, prohibida))
    assert encontradas == []


def test_entradas_raras_no_rompen_la_aplicacion(cfg):
    momento = datetime(2026, 11, 12, 8, 30)
    with pytest.raises(ValueError):
        Cita(titulo="   ", fecha_hora=momento)
    with pytest.raises(ValueError):
        Tension(fecha_hora=momento, alta=0, baja=80)
    with pytest.raises(ValueError):
        Tension(fecha_hora=momento, alta=80, baja=120)

    con = db.conectar(cfg.ruta_bd)
    respuesta = conversacion.responder(con, cfg, "<script>alert('x')</script>")
    assert (
        "No te he entendido" in respuesta
        or "No hay IA configurada" in respuesta
        or "Todavía no puedo" in respuesta
    )
    con.close()
