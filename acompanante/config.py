"""Lee la configuración del archivo .env y de las variables de entorno."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from acompanante.textos import parsear_hora


def _limpiar_valor(valor: str) -> str:
    """Quita espacios, comillas y comentarios al final de la línea."""
    valor = valor.strip()
    if not valor:
        return ""
    if valor[0] in ('"', "'"):
        comilla = valor[0]
        fin = valor.find(comilla, 1)
        if fin != -1:
            return valor[1:fin]
        return valor[1:]
    return re.split(r"\s+#", valor, maxsplit=1)[0].strip()


def cargar_env(ruta: str | Path = ".env") -> dict[str, str]:
    """Lee un archivo .env sencillo (CLAVE=valor). Las líneas con # se ignoran.

    No sobrescribe variables que ya existan en el entorno.
    """
    valores: dict[str, str] = {}
    ruta = Path(ruta)
    if not ruta.exists():
        return valores
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        valores[clave.strip()] = _limpiar_valor(valor)
    for clave, valor in valores.items():
        os.environ.setdefault(clave, valor)
    return valores


@dataclass
class Config:
    ruta_bd: str = "datos/salud.db"
    zona_horaria: str = "Europe/Madrid"
    dias_antes: int = 2
    hora_aviso_previo: str = "10:00"
    hora_aviso_vispera: str = "21:00"
    hora_aviso_dia: str = "07:30"
    minutos_entre_revisiones: int = 5
    canal: str = "consola"
    telegram_token: str = ""
    telegram_chat_id: str = ""
    ia_proveedor: str = "ninguno"
    ia_api_key: str = ""
    ia_modelo: str = ""
    ia_url_base: str = ""


def _entero(e: dict[str, str], clave: str, defecto: int, minimo: int) -> int:
    texto = e.get(clave, str(defecto)).strip()
    try:
        valor = int(texto)
    except (TypeError, ValueError):
        raise ValueError(
            f"{clave} tiene que ser un número entero. Por ejemplo: {defecto}"
        ) from None
    if valor < minimo:
        raise ValueError(f"{clave} tiene que ser {minimo} o más")
    return valor


def _hora(e: dict[str, str], clave: str, defecto: str) -> str:
    texto = e.get(clave, defecto).strip()
    try:
        parsear_hora(texto)
    except ValueError:
        raise ValueError(
            f"{clave} tiene que ser una hora como {defecto}. Por ejemplo: 8:30"
        ) from None
    return texto


def _zona(e: dict[str, str]) -> str:
    zona = e.get("ZONA_HORARIA", "Europe/Madrid").strip()
    try:
        ZoneInfo(zona)
    except Exception:
        raise ValueError(
            f"ZONA_HORARIA no es una zona horaria válida: '{zona}'. "
            "Por ejemplo: Europe/Madrid"
        ) from None
    return zona


def leer_config(entorno: dict[str, str] | None = None) -> Config:
    """Crea la configuración a partir del entorno (o de un diccionario, en las pruebas)."""
    e = os.environ if entorno is None else entorno
    canal = e.get("CANAL", "consola").strip().lower()
    if canal not in ("consola", "telegram"):
        raise ValueError(
            f"CANAL tiene que ser 'consola' o 'telegram', no '{canal}'"
        )
    proveedor = e.get("IA_PROVEEDOR", "ninguno").strip().lower()
    return Config(
        ruta_bd=e.get("RUTA_BD", "datos/salud.db").strip(),
        zona_horaria=_zona(e),
        dias_antes=_entero(e, "DIAS_ANTES", 2, 0),
        hora_aviso_previo=_hora(e, "HORA_AVISO_PREVIO", "10:00"),
        hora_aviso_vispera=_hora(e, "HORA_AVISO_VISPERA", "21:00"),
        hora_aviso_dia=_hora(e, "HORA_AVISO_DIA", "07:30"),
        minutos_entre_revisiones=_entero(e, "MINUTOS_ENTRE_REVISIONES", 5, 1),
        canal=canal,
        telegram_token=e.get("TELEGRAM_TOKEN", "").strip(),
        telegram_chat_id=e.get("TELEGRAM_CHAT_ID", "").strip(),
        ia_proveedor=proveedor,
        ia_api_key=e.get("IA_API_KEY", "").strip(),
        ia_modelo=e.get("IA_MODELO", "").strip(),
        ia_url_base=e.get("IA_URL_BASE", "").strip(),
    )
