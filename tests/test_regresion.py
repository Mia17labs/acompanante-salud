"""Pruebas de regresión: fijan comportamientos importantes de la aplicación.

Usan siempre datos inventados y no se conectan a Internet.
"""

from datetime import date, datetime, time

from acompanante import conversacion, db
from acompanante.cli import main
from acompanante.config import Config
from acompanante.modelos import Cita, EntradaHistorial, Medicacion, Tarea, Tension
from acompanante.recordatorios import (
    avisos_pendientes,
    momentos_de_aviso,
    tareas_pendientes,
    texto_aviso,
)
from acompanante.textos import cuando, dias_texto, fecha_larga, parsear_dias


def nunca(_id, _tipo):
    return False


def cita_analitica(hora=8, minuto=30):
    return Cita(
        id=1,
        titulo="Analítica de ejemplo",
        tipo="analitica",
        fecha_hora=datetime(2026, 11, 12, hora, minuto),
        lugar="Centro de ejemplo",
        preparacion=["Ve en ayunas", "Lleva el volante"],
    )


def test_fechas_limite_y_textos_relativos():
    assert fecha_larga(date(2028, 2, 29)) == "martes 29 de febrero"
    assert fecha_larga(date(2026, 11, 12)) == "jueves 12 de noviembre"
    assert cuando(date(2027, 1, 1), date(2026, 12, 31)) == "mañana"
    assert cuando(date(2026, 12, 31), date(2027, 1, 1)) == "ya pasó"
    assert parsear_dias("lunes, jueves") == [0, 3]
    assert dias_texto([0, 3]) == "lunes y jueves"


def test_momentos_de_aviso_de_analitica_y_cita_temprana():
    cfg = Config()
    momentos = momentos_de_aviso(cita_analitica(), cfg)
    assert momentos["previo"] == datetime(2026, 11, 10, 10, 0)
    assert momentos["vispera"] == datetime(2026, 11, 11, 21, 0)
    assert momentos["dia"] == datetime(2026, 11, 12, 7, 30)

    temprana = momentos_de_aviso(cita_analitica(hora=7, minuto=45), cfg)
    assert temprana["dia"] == datetime(2026, 11, 12, 6, 45)

    vacuna = Cita(
        id=2,
        titulo="Vacuna de ejemplo",
        tipo="vacuna",
        fecha_hora=datetime(2026, 11, 12, 11, 0),
        preparacion=["Lleva la tarjeta sanitaria"],
    )
    assert "vispera" not in momentos_de_aviso(vacuna, cfg)


def test_aviso_del_mismo_dia_tiene_prioridad_y_texto_claro():
    avisos = avisos_pendientes(
        [cita_analitica()], datetime(2026, 11, 12, 8, 0), Config(), nunca
    )
    assert len(avisos) == 1
    assert avisos[0].tipo == "dia"
    assert avisos[0].cubre == ["previo", "vispera", "dia"]
    texto = avisos[0].texto
    assert "Hoy, jueves 12 de noviembre, a las 8:30: Analítica de ejemplo." in texto
    assert "Dónde: Centro de ejemplo." in texto
    assert "1. Ve en ayunas." in texto
    assert "2. Lleva el volante." in texto


def test_texto_aviso_no_repite_el_ayuno_si_no_hay_vispera():
    texto = texto_aviso(cita_analitica(), datetime(2026, 11, 12, 8, 0), "dia")
    assert "No comas nada más" not in texto


def test_tareas_semanales_solo_avisan_el_dia_y_a_su_hora():
    tarea = Tarea(id=1, titulo="Tomar la tensión", dias=[0, 3], hora=time(9, 0))
    lunes = datetime(2026, 11, 16, 9, 0)
    assert len(tareas_pendientes([tarea], lunes, nunca)) == 1
    assert tareas_pendientes([tarea], datetime(2026, 11, 16, 8, 59), nunca) == []
    assert tareas_pendientes([tarea], lunes, lambda _id, _fecha: True) == []
    pausada = Tarea(
        id=2, titulo="Otra tarea", dias=[0], hora=time(9, 0), activa=False
    )
    assert tareas_pendientes([pausada], lunes, nunca) == []


def test_base_de_datos_guarda_y_recupera_todos_los_tipos(tmp_path):
    con = db.conectar(tmp_path / "prueba.db")
    cita = Cita(
        titulo="Revisión de ejemplo",
        fecha_hora=datetime(2026, 11, 20, 10, 0),
        lugar="Consultorio de ejemplo",
        preparacion=["Lleva los informes"],
        notas="Nota de ejemplo",
    )
    db.guardar_cita(con, cita)
    assert cita.id is not None
    guardada = db.obtener_cita(con, cita.id)
    assert guardada.titulo == "Revisión de ejemplo"
    assert guardada.preparacion == ["Lleva los informes"]
    assert guardada.notas == "Nota de ejemplo"

    tarea = Tarea(titulo="Paseo de ejemplo", dias=[1, 5], hora=time(18, 30))
    db.guardar_tarea(con, tarea)
    assert db.listar_tareas(con)[0].dias == [1, 5]

    toma = Tension(fecha_hora=datetime(2026, 11, 10, 9, 0), alta=125, baja=80, pulso=70)
    db.guardar_tension(con, toma)
    assert db.listar_tensiones(con)[0].alta == 125

    medicacion = Medicacion(
        nombre="Medicamento de ejemplo", dosis="1 comprimido", pauta="cada 24 horas"
    )
    db.guardar_medicacion(con, medicacion)
    assert db.listar_medicaciones(con)[0].nombre == "Medicamento de ejemplo"

    entrada = EntradaHistorial(
        descripcion="Analítica de ejemplo, todo correcto", fecha=date(2026, 11, 9)
    )
    db.guardar_entrada_historial(con, entrada)
    assert db.listar_historial(con)[0].descripcion == "Analítica de ejemplo, todo correcto"
    con.close()


def test_cli_flujo_basico_sin_internet(cfg, capsys):
    assert main(
        [
            "nueva-cita",
            "--titulo",
            "Analítica de ejemplo",
            "--tipo",
            "analitica",
            "--fecha",
            "12/11/2099",
            "--hora",
            "8:30",
            "--lugar",
            "Centro de ejemplo",
        ],
        cfg,
    ) == 0
    assert "Cita guardada:" in capsys.readouterr().out

    assert main(["citas"], cfg) == 0
    salida = capsys.readouterr().out
    assert "jueves 12 de noviembre a las 8:30: Analítica de ejemplo" in salida

    assert main(["avisos", "--simular", "--ahora", "10/11/2099 10:00"], cfg) == 0
    salida = capsys.readouterr().out
    assert "Recordatorio de salud." in salida
    assert "Avisos que tocarían" in salida

    assert main(["tension", "125", "80", "--pulso", "70", "--nota", "en casa"], cfg) == 0
    assert "125 de alta, 80 de baja, pulso 70" in capsys.readouterr().out


def test_bot_flujos_basicos_sin_internet(cfg):
    con = db.conectar(cfg.ruta_bd)
    assert conversacion.responder(con, cfg, "/citas") == "No tienes citas apuntadas."
    assert "Apuntado: 130 de alta, 85 de baja, pulso 72" in conversacion.responder(
        con, cfg, "/tension 130 85 72"
    )
    tensiones = conversacion.responder(con, cfg, "/tensiones")
    assert "130 de alta" in tensiones
    assert "No tienes ningún medicamento apuntado." in conversacion.responder(
        con, cfg, "/medicacion"
    )
    assert "No tienes ninguna entrada en tu historial de salud." in conversacion.responder(
        con, cfg, "/historial"
    )
    assert "No te he entendido" in conversacion.responder(
        con, cfg, "/orden-que-no-existe"
    )
    con.close()
