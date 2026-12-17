import pytest

from acompanante import db
from acompanante.bot import atender_mensajes
from acompanante.conversacion import AYUDA, FOTO_NO_SOPORTADA, Respuesta
from acompanante.notificador import ErrorDeEnvio


def test_atender_responde_solo_al_chat_autorizado(cfg, monkeypatch):
    cfg.telegram_token = "123:ABC"
    cfg.telegram_chat_id = "999"
    enviados = []
    offsets = []

    class TelegramFalso:
        def __init__(self, token, chat_id):
            self.chat_id = chat_id

        def enviar(self, texto):
            enviados.append((self.chat_id, texto))

    def leer_falsos(token, offset=None, abrir=None):
        offsets.append(offset)
        return [
            {"update_id": 5, "chat_id": "999", "texto": "/ayuda"},
            {"update_id": 6, "chat_id": "1000", "texto": "/ayuda"},
        ]

    monkeypatch.setattr("acompanante.bot.NotificadorTelegram", TelegramFalso)
    monkeypatch.setattr("acompanante.bot.leer_mensajes", leer_falsos)

    con = db.conectar(cfg.ruta_bd)
    siguiente = atender_mensajes(con, cfg)
    con.close()

    assert offsets == [None]
    assert enviados == [("999", AYUDA)]
    assert siguiente == 7


def test_atender_no_contesta_a_otra_cuenta(cfg, monkeypatch):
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
            {"update_id": 8, "chat_id": "1000", "texto": "/proximas"},
        ],
    )

    con = db.conectar(cfg.ruta_bd)
    siguiente = atender_mensajes(con, cfg)
    con.close()

    assert enviados == []
    assert siguiente == 9


def test_atender_avisa_de_que_todavia_no_lee_fotos(cfg, monkeypatch):
    cfg.telegram_token = "123:ABC"
    cfg.telegram_chat_id = "999"
    enviados = []
    llamadas = []

    class TelegramFalso:
        def __init__(self, token, chat_id):
            self.chat_id = chat_id

        def enviar(self, texto):
            enviados.append((self.chat_id, texto))

    def responder_falso(*args, **kwargs):
        llamadas.append(1)
        return "no debería llamarse"

    monkeypatch.setattr("acompanante.bot.NotificadorTelegram", TelegramFalso)
    monkeypatch.setattr(
        "acompanante.bot.leer_mensajes",
        lambda token, offset=None, abrir=None: [
            {"update_id": 20, "chat_id": "999", "texto": "", "foto": "foto-1"},
        ],
    )
    monkeypatch.setattr("acompanante.bot.responder", responder_falso)

    con = db.conectar(cfg.ruta_bd)
    siguiente = atender_mensajes(con, cfg)
    con.close()

    assert llamadas == []
    assert enviados == [("999", FOTO_NO_SOPORTADA)]
    assert siguiente == 21


def test_atender_guarda_offset_aunque_falle_el_envio(cfg, monkeypatch):
    cfg.telegram_token = "123:ABC"
    cfg.telegram_chat_id = "999"

    class TelegramQueFalla:
        def __init__(self, token, chat_id):
            pass

        def enviar(self, texto):
            raise ErrorDeEnvio("sin red")

    offsets = []

    def leer(token, offset=None, abrir=None):
        offsets.append(offset)
        if offset is None:
            return [{"update_id": 10, "chat_id": "999", "texto": "/tension 130 85", "foto": ""}]
        return []

    monkeypatch.setattr("acompanante.bot.NotificadorTelegram", TelegramQueFalla)
    monkeypatch.setattr("acompanante.bot.leer_mensajes", leer)

    con = db.conectar(cfg.ruta_bd)
    with pytest.raises(ErrorDeEnvio):
        atender_mensajes(con, cfg)
    guardado = db.obtener_estado(con, "telegram_offset")
    siguiente = atender_mensajes(con, cfg, int(guardado))
    tomas = db.listar_tensiones(con)
    con.close()

    assert guardado == "11"
    assert siguiente == 11
    assert offsets == [None, 11]
    assert len(tomas) == 1


def test_atender_atiende_los_botones_pulsados(cfg, monkeypatch):
    cfg.telegram_token = "123:ABC"
    cfg.telegram_chat_id = "999"
    enviados = []
    contestados = []
    recibidos = []
    botones = [[{"text": "Sí", "callback_data": "confirmar_borrar_citas"}]]

    class TelegramFalso:
        def __init__(self, token, chat_id):
            self.chat_id = chat_id

        def enviar(self, texto, botones=None):
            enviados.append((self.chat_id, texto, botones))

    def contestar_falso(token, callback_id, abrir=None):
        contestados.append((token, callback_id))

    def responder_falso(con, cfg, datos, chat_id=None):
        recibidos.append((datos, chat_id))
        return Respuesta("¿La borro? Responde sí o no.", botones=botones)

    monkeypatch.setattr("acompanante.bot.NotificadorTelegram", TelegramFalso)
    monkeypatch.setattr("acompanante.bot.contestar_callback", contestar_falso)
    monkeypatch.setattr("acompanante.bot.responder_callback", responder_falso)
    monkeypatch.setattr(
        "acompanante.bot.leer_mensajes",
        lambda token, offset=None, abrir=None: [
            {
                "update_id": 40,
                "chat_id": "999",
                "texto": "",
                "foto": "",
                "callback_id": "cb-1",
                "callback_data": "borrar_cita:1",
            },
        ],
    )

    con = db.conectar(cfg.ruta_bd)
    siguiente = atender_mensajes(con, cfg)
    con.close()

    assert contestados == [("123:ABC", "cb-1")]
    assert recibidos == [("borrar_cita:1", "999")]
    assert enviados == [
        ("999", "¿La borro? Responde sí o no.", botones)
    ]
    assert siguiente == 41


def test_atender_si_falla_contestar_el_boton_sigue_respondiendo(cfg, monkeypatch):
    cfg.telegram_token = "123:ABC"
    cfg.telegram_chat_id = "999"
    enviados = []

    class TelegramFalso:
        def __init__(self, token, chat_id):
            self.chat_id = chat_id

        def enviar(self, texto, botones=None):
            enviados.append((self.chat_id, texto))

    def contestar_falla(token, callback_id, abrir=None):
        raise ErrorDeEnvio("sin red")

    monkeypatch.setattr("acompanante.bot.NotificadorTelegram", TelegramFalso)
    monkeypatch.setattr("acompanante.bot.contestar_callback", contestar_falla)
    monkeypatch.setattr(
        "acompanante.bot.responder_callback",
        lambda con, cfg, datos, chat_id=None: Respuesta("Cita borrada."),
    )
    monkeypatch.setattr(
        "acompanante.bot.leer_mensajes",
        lambda token, offset=None, abrir=None: [
            {
                "update_id": 50,
                "chat_id": "999",
                "texto": "",
                "foto": "",
                "callback_id": "cb-2",
                "callback_data": "confirmar_borrar_citas",
            },
        ],
    )

    con = db.conectar(cfg.ruta_bd)
    siguiente = atender_mensajes(con, cfg)
    con.close()

    assert enviados == [("999", "Cita borrada.")]
    assert siguiente == 51


def test_atender_manda_cada_cita_en_su_propio_mensaje(cfg, monkeypatch):
    cfg.telegram_token = "123:ABC"
    cfg.telegram_chat_id = "999"
    enviados = []

    class TelegramFalso:
        def __init__(self, token, chat_id):
            self.chat_id = chat_id

        def enviar(self, texto, botones=None):
            enviados.append((texto, botones))

    botones_1 = [[{"text": "Cambiar", "callback_data": "cambiar:1"}]]
    botones_2 = [[{"text": "Cambiar", "callback_data": "cambiar:2"}]]
    partes = [
        Respuesta("Estas son todas tus citas futuras:"),
        Respuesta("[1] Cita uno", botones=botones_1),
        Respuesta("[2] Cita dos", botones=botones_2),
    ]
    respuesta = Respuesta("\n".join(partes), mensajes=partes)

    monkeypatch.setattr("acompanante.bot.NotificadorTelegram", TelegramFalso)
    monkeypatch.setattr(
        "acompanante.bot.leer_mensajes",
        lambda token, offset=None, abrir=None: [
            {"update_id": 60, "chat_id": "999", "texto": "/citas", "foto": ""},
        ],
    )
    monkeypatch.setattr(
        "acompanante.bot.responder",
        lambda con, cfg, texto, chat_id=None, imagen=None: respuesta,
    )

    con = db.conectar(cfg.ruta_bd)
    siguiente = atender_mensajes(con, cfg)
    con.close()

    assert enviados == [
        ("Estas son todas tus citas futuras:", None),
        ("[1] Cita uno", botones_1),
        ("[2] Cita dos", botones_2),
    ]
    assert siguiente == 61
