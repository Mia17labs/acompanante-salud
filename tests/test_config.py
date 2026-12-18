import pytest

from acompanante.config import cargar_env, leer_config


def test_minutos_entre_revisiones_por_defecto():
    assert leer_config({}).minutos_entre_revisiones == 5


def test_minutos_entre_revisiones_desde_el_entorno():
    assert leer_config({"MINUTOS_ENTRE_REVISIONES": "2"}).minutos_entre_revisiones == 2


def test_hora_aviso_vispera_por_defecto():
    assert leer_config({}).hora_aviso_vispera == "21:00"


def test_hora_aviso_vispera_desde_el_entorno():
    assert leer_config({"HORA_AVISO_VISPERA": "20:30"}).hora_aviso_vispera == "20:30"


@pytest.mark.parametrize("hora", ["8:30", "8.30"])
def test_hora_aviso_dia_acepta_dos_y_punto(hora):
    assert leer_config({"HORA_AVISO_DIA": hora}).hora_aviso_dia == hora


def test_configuracion_entero_mal_avisa_en_espanol():
    with pytest.raises(ValueError, match="DIAS_ANTES tiene que ser un número entero"):
        leer_config({"DIAS_ANTES": "abc"})


def test_configuracion_zona_horaria_mala_avisa_en_espanol():
    with pytest.raises(ValueError, match="ZONA_HORARIA"):
        leer_config({"ZONA_HORARIA": "Marte/Fobos"})


def test_configuracion_hora_mala_avisa_en_espanol():
    with pytest.raises(ValueError, match="HORA_AVISO_DIA"):
        leer_config({"HORA_AVISO_DIA": "mañana"})


def test_configuracion_canal_malo_avisa_en_espanol():
    with pytest.raises(ValueError, match="CANAL"):
        leer_config({"CANAL": "paloma"})


def test_configuracion_minutos_cero_avisa():
    with pytest.raises(ValueError, match="MINUTOS_ENTRE_REVISIONES"):
        leer_config({"MINUTOS_ENTRE_REVISIONES": "0"})


def test_cargar_env_quita_comentario_en_linea(tmp_path, monkeypatch):
    ruta = tmp_path / ".env"
    ruta.write_text("CANAL=telegram # para el móvil\n", encoding="utf-8")
    monkeypatch.delenv("CANAL", raising=False)
    valores = cargar_env(ruta)
    monkeypatch.delenv("CANAL", raising=False)
    assert valores["CANAL"] == "telegram"
