"""Une los mensajes que llegan de Telegram con las respuestas de la aplicación."""

from __future__ import annotations

from acompanante import db
from acompanante.config import Config
from acompanante.conversacion import (
    FOTO_NO_SOPORTADA,
    debe_responder,
    responder,
    responder_callback,
)
from acompanante.notificador import (
    ErrorDeEnvio,
    NotificadorTelegram,
    contestar_callback,
    leer_mensajes,
)


def atender_mensajes(con, cfg: Config, offset: int | None = None, abrir=None) -> int | None:
    """Lee los mensajes nuevos y contesta solo al chat autorizado.

    Si llega una foto, avisa de que todavía no se leen papeles.
    Si llega un botón pulsado, lo atiende la aplicación.
    Guarda el offset antes de contestar para no repetir una acción si falla el envío.
    """
    mensajes = leer_mensajes(cfg.telegram_token, offset=offset, abrir=abrir)
    for mensaje in mensajes:
        offset = mensaje["update_id"] + 1
        if not debe_responder(mensaje["chat_id"], cfg):
            db.guardar_estado(con, "telegram_offset", str(offset))
            continue

        if mensaje.get("callback_data"):
            if mensaje.get("callback_id"):
                try:
                    contestar_callback(
                        cfg.telegram_token, mensaje["callback_id"], abrir=abrir
                    )
                except ErrorDeEnvio:
                    # El botón tarda unos segundos en dejar de cargar, pero la
                    # respuesta se manda igualmente.
                    pass
            respuesta = responder_callback(
                con, cfg, mensaje["callback_data"], chat_id=mensaje["chat_id"]
            )
        elif mensaje.get("foto"):
            respuesta = FOTO_NO_SOPORTADA
        else:
            respuesta = responder(
                con, cfg, mensaje["texto"], chat_id=mensaje["chat_id"]
            )

        db.guardar_estado(con, "telegram_offset", str(offset))
        notificador = NotificadorTelegram(
            cfg.telegram_token, str(mensaje["chat_id"])
        )
        partes = getattr(respuesta, "mensajes", None) or [respuesta]
        for parte in partes:
            botones = getattr(parte, "botones", None)
            if botones:
                notificador.enviar(parte, botones=botones)
            else:
                notificador.enviar(parte)
    return offset
