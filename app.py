from importlib.util import find_spec
from pathlib import Path
import os
import shutil
import subprocess
import sys


def preparar_entorno():
    # Si VS Code ya ha elegido un Python 3.13 con NiceGUI, se usa ese.
    if sys.version_info[:2] == (3, 13) and find_spec("nicegui") is not None:
        return

    proyecto = Path(__file__).resolve().parent
    entorno = proyecto / ".venv"
    python_entorno = (
        entorno / "Scripts" / "python.exe"
        if os.name == "nt"
        else entorno / "bin" / "python"
    )

    # Busca Python 3.13 aunque el botón Run haya arrancado otro Python.
    if sys.version_info[:2] == (3, 13):
        python_base = [sys.executable]
    elif os.name == "nt" and shutil.which("py"):
        python_base = ["py", "-3.13"]
    elif shutil.which("python3.13"):
        python_base = ["python3.13"]
    else:
        raise SystemExit("Instala Python 3.13 y vuelve a ejecutar app.py.")

    comprobacion = [
        "-c",
        "import sys; sys.exit(sys.version_info[:2] != (3, 13))",
    ]

    try:
        if not python_entorno.exists():
            print("Preparando el entorno del invernadero...", flush=True)
            subprocess.run(
                [*python_base, "-m", "venv", str(entorno)],
                check=True,
            )

        version = subprocess.run([str(python_entorno), *comprobacion])
        if version.returncode != 0:
            raise SystemExit(
                "El entorno .venv de este proyecto debe crearse con Python 3.13."
            )

        print("Comprobando las dependencias del invernadero...", flush=True)
        subprocess.run(
            [
                str(python_entorno), "-m", "pip", "install",
                "-r", str(proyecto / "requirements.txt"),
            ],
            check=True,
        )

        # Vuelve a lanzar app.py con el intérprete que acaba de preparar.
        subprocess.run(
            [str(python_entorno), str(proyecto / "app.py")],
            cwd=proyecto,
            check=True,
        )
        raise SystemExit(0)

    except KeyboardInterrupt:
        raise SystemExit(0)
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(
            "No se pudo arrancar el invernadero. "
            "Comprueba que Python 3.13 está instalado y que hay conexión a internet."
        ) from error


if __name__ == "__main__":
    preparar_entorno()
import asyncio
from datetime import datetime
import logging
from pathlib import Path
import sqlite3

from nicegui import app, ui

from invernadero import (
    PERFILES_CULTIVO,
    BaseDatos,
    Horario,
    Invernadero,
    RangosSensor,
    tendencia_humedad,
)


base_datos = BaseDatos(Path(__file__).with_name("invernadero.db"))
invernadero = Invernadero(base_datos)
tarea_simulacion = None
logger = logging.getLogger(__name__)

COLORES = {
    "Climatización": "#9c452a",
    "Riego": "#17637a",
    "Iluminación": "#785409",
}

ICONOS = {
    "Climatización": "thermostat",
    "Riego": "water_drop",
    "Iluminación": "light_mode",
}

ESTILOS = """
:root {
    --fondo-invernadero: #1d4336;
    --verde-superficie: #e8f2e3;
    --verde-borde: #b7cdb5;
    --tinta-invernadero: #193329;
    --tinta-secundaria: #3a5549;
}

body { background: var(--fondo-invernadero); color: var(--tinta-invernadero); }
.panel-invernadero { width: 100%; max-width: 1152px; min-width: 0; }
.panel-invernadero.vista-ordenador { max-width: 1280px; }
.panel-invernadero.vista-tablet { max-width: 768px; }
.panel-invernadero.vista-movil { max-width: 390px; }

.panel-invernadero .q-card,
.encabezado-invernadero,
.fila-perfil,
.q-card.detalle-sensor {
    background: var(--verde-superficie);
    color: var(--tinta-invernadero);
    border: 1px solid var(--verde-borde);
}

.encabezado-invernadero, .fila-perfil {
    border-radius: 14px;
    padding: 8px 14px;
}

.panel-invernadero .q-table__container,
.detalle-sensor .q-table__container {
    background: #edf5e9;
    color: var(--tinta-invernadero);
}

.panel-invernadero .q-field__label,
.detalle-sensor .q-field__label,
.panel-invernadero .text-gray-600,
.detalle-sensor .text-gray-600 { color: var(--tinta-secundaria); }

#configuracion-equipos { scroll-margin-top: 145px; }

.tarjetas-sensores, .campos-configuracion {
    display: grid;
    width: 100%;
    gap: 12px;
}
.tarjetas-sensores {
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 245px), 1fr));
}
.campos-configuracion {
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 180px), 1fr));
}

.tarjeta-sensor {
    display: block;
    text-align: left;
    width: 100%;
    padding: 18px;
    background: var(--verde-superficie);
    color: var(--tinta-invernadero);
    border: 1px solid var(--verde-borde);
    border-radius: 14px;
    cursor: pointer;
}
.tarjeta-sensor:hover { background: #dcebd7; border-color: #50785e; }
.tarjeta-sensor:focus-visible { outline: 3px solid #276749; outline-offset: 3px; }

.detalle-sensor { width: min(660px, calc(100vw - 32px)); max-width: 100%; }
.detalle-sensor.vista-movil { width: min(358px, calc(100vw - 32px)); }

.q-card.aviso-critico {
    width: min(420px, calc(100vw - 32px));
    max-width: 100%;
    background: #f9eeeb;
    color: #621d1d;
}

.escala-sensor { position: relative; height: 12px; border-radius: 10px; }
.marcador-sensor {
    position: absolute;
    top: 50%;
    transform: translate(-50%, -50%);
    width: 19px;
    height: 19px;
    border: 3px solid white;
    border-radius: 50%;
    background: #182f26;
    box-shadow: 0 0 0 1px #182f26;
}

.estado-planta {
    position: sticky;
    top: 8px;
    z-index: 5;
    display: grid;
    grid-template-columns: 90px minmax(0, 1fr);
    gap: 12px;
    align-items: center;
    width: 100%;
    padding: 7px 14px;
    border: 1px solid var(--verde-borde);
    border-radius: 14px;
    background: #e0efd9;
    color: var(--tinta-invernadero);
    box-shadow: 0 4px 12px #112c2459;
    --hoja-luz: #78a869;
    --hoja-base: #2f673e;
    --hoja-borde: #1e4d30;
    --tallo: #386340;
    --caida: 0deg;
    --curva: 0deg;
    --altura: 1;
    --ritmo-balanceo: 4.8s;
}

.estado-planta[data-nivel="vigilar"] {
    background: #f3edc9;
    border-color: #c3ad64;
    --hoja-luz: #a4a05a;
    --hoja-base: #656c36;
    --hoja-borde: #4c5329;
    --tallo: #5b6540;
    --caida: 17deg;
    --curva: 9deg;
    --altura: .94;
}

.estado-planta[data-nivel="riesgo"] {
    background: #f2e0d3;
    border-color: #b98165;
    --hoja-luz: #aa7a51;
    --hoja-base: #71422b;
    --hoja-borde: #533423;
    --tallo: #71553b;
    --caida: 39deg;
    --curva: 20deg;
    --altura: .84;
    --ritmo-balanceo: 6s;
}

.planta-dibujo {
    position: relative;
    width: 88px;
    height: 94px;
    isolation: isolate;
}
.planta-dibujo::before {
    content: "";
    position: absolute;
    left: 10px;
    bottom: 1px;
    width: 68px;
    height: 9px;
    border-radius: 50%;
    background: #392b2625;
}
.planta-suelo {
    position: absolute;
    left: 21px;
    bottom: 22px;
    width: 46px;
    height: 7px;
    border-radius: 50%;
    background: radial-gradient(ellipse at 42% 70%, #775b44, #442e23 80%);
    z-index: 2;
}
.planta-maceta {
    position: absolute;
    left: 23px;
    bottom: 4px;
    width: 42px;
    height: 22px;
    border-radius: 2px 2px 11px 11px;
    background: linear-gradient(95deg, #86513d, #bf886d 38%, #935e49 84%);
    box-shadow: inset 0 3px 0 #e7b29566, inset 0 -3px 0 #6b423a38;
}
.planta-movimiento {
    position: absolute;
    z-index: 3;
    width: 88px;
    height: 68px;
    left: 0;
    bottom: 26px;
    transform-origin: 50% 100%;
    animation: balanceo-planta var(--ritmo-balanceo) ease-in-out infinite alternate;
}
.planta-brote {
    position: absolute;
    inset: 0;
    transform-origin: 50% 100%;
    transform: rotate(var(--curva)) scaleY(var(--altura));
    transition: transform 650ms ease;
}
.planta-tallo {
    position: absolute;
    width: 13px;
    height: 61px;
    left: 41px;
    bottom: 0;
    border-left: 3px solid var(--tallo);
    border-radius: 68% 0 0 28%;
    transition: border-color 650ms ease;
}
.planta-hoja {
    position: absolute;
    bottom: var(--posicion);
    width: var(--ancho);
    height: var(--alto);
    border: 1px solid var(--hoja-borde);
    background:
        linear-gradient(var(--nervio), transparent 46%, #f6f7ce55 49%, transparent 54%),
        linear-gradient(153deg, var(--hoja-luz), var(--hoja-base) 70%, var(--hoja-borde));
    box-shadow: inset 0 2px 5px #f4ffd829;
    transition: transform 650ms ease, border-color 650ms ease;
}
.planta-hoja.izquierda {
    right: 46px;
    border-radius: 7% 86% 13% 86%;
    transform-origin: right bottom;
    transform: rotate(calc(var(--angulo) - var(--caida)));
}
.planta-hoja.derecha {
    left: 42px;
    border-radius: 86% 7% 86% 13%;
    transform-origin: left bottom;
    transform: rotate(calc(var(--angulo) + var(--caida)));
}

.planta-estado { font-weight: 700; font-size: 1.05rem; line-height: 1.2; }
.planta-motivo { color: #334e42; line-height: 1.3; overflow-wrap: anywhere; }
.estado-planta[data-nivel="vigilar"] .planta-motivo { color: #614715; }
.estado-planta[data-nivel="riesgo"] .planta-motivo { color: #702c21; }

@keyframes balanceo-planta {
    from { transform: rotate(-1.6deg); }
    to { transform: rotate(1.6deg); }
}
@media (prefers-reduced-motion: reduce) {
    .planta-movimiento { animation: none; }
    .planta-brote, .planta-hoja, .planta-tallo { transition: none; }
}
"""


def fecha_grafica(fecha: str) -> int:
    return int(datetime.fromisoformat(fecha).timestamp() * 1000)


def formato_fecha(fecha: str) -> str:
    return datetime.fromisoformat(fecha).strftime("%d/%m/%Y · %H:%M:%S")


def fondo_escala(rangos: RangosSensor) -> str:
    puntos = [
        rangos.posicion(valor)
        for valor in (
            rangos.critico_min,
            rangos.ideal_min,
            rangos.ideal_max,
            rangos.critico_max,
        )
    ]
    colores = ("#d15252", "#efb951", "#36916c", "#efb951", "#d15252")
    tramos = zip(colores, [0, *puntos], [*puntos, 100])
    colores_gradiente = ", ".join(
        f"{color} {inicio:g}% {fin:g}%" for color, inicio, fin in tramos
    )
    return f"linear-gradient(to right, {colores_gradiente})"


async def simular_periodicamente() -> None:
    while True:
        try:
            invernadero.ciclo()
        except sqlite3.Error:
            logger.exception("No se pudo guardar un ciclo del invernadero.")
        await asyncio.sleep(2)


async def iniciar_simulacion() -> None:
    global tarea_simulacion
    tarea_simulacion = asyncio.create_task(simular_periodicamente())


async def detener_simulacion() -> None:
    if tarea_simulacion is not None:
        tarea_simulacion.cancel()
        await asyncio.gather(tarea_simulacion, return_exceptions=True)


app.on_startup(iniciar_simulacion)
app.on_shutdown(detener_simulacion)


@ui.page("/")
def panel():
    ui.colors(primary="#214e3b", secondary="#476451")
    ui.add_head_html(f"<style>{ESTILOS}</style>")

    nombres = list(invernadero.sistemas)
    nombre_inicial = nombres[0]
    etiquetas = {}
    detalle_actual = None
    riesgos_anteriores = set()
    avisos_pendientes = {}
    opciones_incidentes = {}
    ultimo_incidente_parte = None
    candidatos_perfil = {}
    sensor_editado = nombre_inicial

    columnas = [
        {"name": "fecha", "label": "Fecha", "field": "fecha", "align": "left"},
        {"name": "sistema", "label": "Sistema", "field": "sistema", "align": "left"},
        {"name": "tipo", "label": "Tipo", "field": "tipo", "align": "left"},
        {"name": "mensaje", "label": "Evento", "field": "mensaje", "align": "left"},
        {"name": "estado", "label": "Estado", "field": "estado", "align": "left"},
    ]

    def cambiar_vista(evento) -> None:
        clase = {
            "Ordenador": "vista-ordenador",
            "Tablet": "vista-tablet",
            "Móvil": "vista-movil",
        }.get(evento.value, "")

        for elemento in (panel_principal, tarjeta_detalle):
            elemento.classes(
                remove="vista-ordenador vista-tablet vista-movil",
                add=clase,
            )

    def cerrar_aviso() -> None:
        avisos_pendientes.clear()
        aviso_critico.close()

    def actualizar_alarma(riesgos: dict) -> None:
        nonlocal riesgos_anteriores

        alarma.set_visibility(bool(riesgos))
        texto_alarma.set_text(" · ".join(riesgos.values()))

        for clave, mensaje in riesgos.items():
            if clave not in riesgos_anteriores:
                avisos_pendientes[clave] = mensaje

        riesgos_anteriores = set(riesgos)

        if avisos_pendientes:
            mensaje_aviso.set_text(" · ".join(avisos_pendientes.values()))
            if not aviso_critico.value:
                aviso_critico.open()

    def actualizar_planta(riesgos: dict, vigilancia: list[str]) -> None:
        if riesgos:
            nivel_planta = "riesgo"
            estado = "Riesgo en el cultivo"
            motivo = " · ".join(riesgos.values())
        elif vigilancia:
            nivel_planta = "vigilar"
            estado = "Conviene vigilar"
            motivo = " · ".join(vigilancia)
        else:
            nivel_planta = "optimo"
            estado = "Condiciones óptimas"
            motivo = "Temperatura, humedad y luz dentro del rango del perfil."

        if bloque_planta.props.get("data-nivel") != nivel_planta:
            bloque_planta.props(f'data-nivel="{nivel_planta}"')

        planta_estado.set_text(estado)
        planta_motivo.set_text(motivo)

    def actualizar_diagnostico() -> None:
        sistema = invernadero.sistemas[detalle_actual]
        sensor = sistema.sensor
        valor = sensor.valor
        rangos = sensor.rangos
        lecturas = base_datos.ultimas_lecturas(sensor.nombre, 2)

        anterior = ""
        if len(lecturas) == 2:
            anterior = f" Lectura anterior: {lecturas[0]['valor']:g} {sensor.unidad}."

        diagnostico_lectura.set_text(
            f"Qué está pasando: {valor:g} {sensor.unidad}. "
            f"{rangos.estado(valor)}.{anterior}"
        )

        permitido = sistema.horario.permite(datetime.now().time())
        if detalle_actual == "Riego" and invernadero.segundos_riego:
            accion = "El riego manual está en marcha."
        elif detalle_actual == "Climatización" and valor <= rangos.critico_min:
            accion = "La climatización solo enfría y no puede calentar."
        elif sistema.activo:
            accion = f"{sistema.nombre} está en funcionamiento."
        elif not permitido:
            accion = f"{sistema.nombre} está fuera de su horario."
        else:
            accion = f"{sistema.nombre} está en espera según sus umbrales."

        diagnostico_accion.set_text(f"Qué hace el sistema: {accion}")

        consejo = "Sigue las próximas lecturas y los límites del perfil."
        if detalle_actual == "Climatización":
            if valor <= rangos.critico_min:
                consejo = "Comprueba si hay puertas abiertas y si hay calefacción disponible."
            elif valor >= rangos.critico_max:
                consejo = "Revisa la ventilación y la sombra."
        elif detalle_actual == "Riego":
            if valor < rangos.ideal_min:
                consejo = "Comprueba el horario, la disponibilidad de agua y los goteros."
            elif valor > rangos.ideal_max:
                consejo = "Revisa el drenaje y evita añadir más agua."
        elif valor < rangos.ideal_min:
            consejo = "Comprueba el horario y el estado de las lámparas."
        elif valor > rangos.ideal_max:
            consejo = "Revisa si hace falta sombrear el cultivo."

        diagnostico_consejo.set_text(f"Qué revisar: {consejo}")

    def ir_a_configuracion() -> None:
        selector_sistema.set_value(detalle_actual)
        cargar_configuracion()
        dialogo.close()
        ui.run_javascript(
            "document.getElementById('configuracion-equipos').scrollIntoView()"
        )

    def iniciar_riego() -> None:
        try:
            invernadero.iniciar_riego_manual(duracion_riego.value)
            actualizar_panel()
        except ValueError as error:
            ui.notify(str(error), type="warning")
        except sqlite3.Error:
            ui.notify("No se pudo registrar el riego manual.", type="negative")

    def detener_riego() -> None:
        ejecutar_escenario(invernadero.detener_riego_manual)

    def cargar_campos_perfil() -> None:
        rango = candidatos_perfil[sensor_perfil.value]
        sensor = invernadero.sistemas[sensor_perfil.value].sensor
        unidad_perfil.set_text(f"Valores en {sensor.unidad}")
        valores = (
            rango.critico_min,
            rango.ideal_min,
            rango.optimo,
            rango.ideal_max,
            rango.critico_max,
        )
        for campo, valor in zip(campos_perfil, valores):
            campo.set_value(valor)

    def guardar_campos_perfil(nombre: str) -> None:
        valores = [campo.value for campo in campos_perfil]
        if any(valor is None for valor in valores):
            raise ValueError("Rellena todos los límites del perfil.")

        bajo, minimo, objetivo, maximo, alto = valores
        rango = candidatos_perfil[nombre]
        candidatos_perfil[nombre] = RangosSensor(
            objetivo, minimo, maximo, bajo, alto, rango.escala_min, rango.escala_max
        )

    def cambiar_sensor_perfil(evento) -> None:
        nonlocal sensor_editado

        if sensor_editado != evento.value:
            try:
                guardar_campos_perfil(sensor_editado)
            except ValueError as error:
                ui.notify(str(error), type="warning")
                sensor_perfil.set_value(sensor_editado)
                return

        sensor_editado = evento.value
        cargar_campos_perfil()

    def cargar_perfil_editor() -> None:
        perfil = perfil_editor.value
        if perfil == "Personalizado":
            rangos = {
                nombre: sistema.sensor.rangos
                for nombre, sistema in invernadero.sistemas.items()
            }
        else:
            rangos = PERFILES_CULTIVO[perfil]

        candidatos_perfil.clear()
        candidatos_perfil.update(rangos)
        cargar_campos_perfil()

    def guardar_perfil_editor() -> None:
        try:
            guardar_campos_perfil(sensor_perfil.value)
            nombre = perfil_editor.value
            if candidatos_perfil != PERFILES_CULTIVO.get(nombre):
                nombre = "Personalizado"

            invernadero.guardar_perfil(nombre, candidatos_perfil)
            editor_perfil.close()
            actualizar_panel()
            ui.notify(f"Perfil activo: {nombre}", type="positive")

        except ValueError as error:
            ui.notify(str(error), type="warning")
        except sqlite3.Error:
            ui.notify("No se pudo guardar el perfil.", type="negative")

    def abrir_perfiles() -> None:
        perfil_editor.set_value(invernadero.perfil)
        cargar_perfil_editor()
        editor_perfil.open()

    def abrir_incidente() -> None:
        identificador = selector_incidente.value
        if identificador not in opciones_incidentes:
            ui.notify("Selecciona una alerta del historial.", type="warning")
            return

        incidente = opciones_incidentes[identificador]
        mostrar_incidente(identificador, incidente["sistema"])

    def mostrar_incidente(identificador: int, nombre_sistema: str) -> None:
        sensor = invernadero.sistemas[nombre_sistema].sensor

        try:
            evento, lecturas, acciones = base_datos.datos_incidente(identificador, sensor)
        except (ValueError, sqlite3.Error) as error:
            logger.warning("No se pudo cargar el incidente: %s", error)
            ui.notify("No se pudo cargar el incidente.", type="negative")
            return

        titulo_incidente.set_text(evento["mensaje"])
        inicio = evento["fecha"].replace("T", " ")
        fin = evento["resuelta_en"]

        if fin:
            situacion = "Resuelta: " + fin.replace("T", " ")
        else:
            situacion = (
                "Resuelta sin hora registrada" if evento["resuelta"] else "Alerta activa"
            )

        estado_incidente.set_text(f"Inicio: {inicio} · {situacion}")

        marcas = [{"name": "Inicio", "xAxis": fecha_grafica(evento["fecha"])}]
        if fin:
            marcas.append({"name": "Resolución", "xAxis": fecha_grafica(fin)})

        for accion in acciones[:8]:
            if accion["fecha"] not in (evento["fecha"], fin):
                marcas.append(
                    {
                        "name": accion["mensaje"],
                        "xAxis": fecha_grafica(accion["fecha"]),
                        "lineStyle": {"color": "#64748b", "type": "dashed"},
                        "label": {"show": False},
                    }
                )

        grafica_incidente.options["yAxis"]["name"] = sensor.unidad
        grafica_incidente.options["series"][0].update(
            data=[[fecha_grafica(fila["fecha"]), fila["valor"]] for fila in lecturas],
            markLine={"label": {"formatter": "{b}"}, "data": marcas},
        )
        grafica_incidente.update()

        acciones_incidente.set_text(
            "\n".join(
                f"{fila['fecha'].replace('T', ' ')} · {fila['mensaje']}"
                for fila in acciones
            )
            or "No hay cambios del equipo registrados en este intervalo."
        )

        if dialogo_parte.value:
            dialogo_parte.close()

        dialogo_incidente.open()

    def cargar_parte() -> bool:
        nonlocal ultimo_incidente_parte

        try:
            parte = base_datos.parte_24_horas()
        except sqlite3.Error:
            ui.notify("No se pudo consultar el parte.", type="negative")
            return False

        if parte["primera"]:
            cobertura_parte.set_text(
                f"Primera lectura: {formato_fecha(parte['primera'])} · "
                f"Última lectura: {formato_fecha(parte['ultima'])}"
            )
        else:
            cobertura_parte.set_text("Todavía no hay lecturas en las últimas 24 horas.")

        minima = parte["temperatura_minima"]
        minima_parte.set_text(
            f"{minima['valor']:g} °C · {formato_fecha(minima['fecha'])}"
            if minima else "Sin lecturas de temperatura en este periodo."
        )
        riego_parte.set_text(str(parte["riegos"]))
        alertas_parte.set_text(
            f"{parte['criticas']} registradas · "
            f"{parte['criticas_pendientes']} pendientes de revisar"
        )

        ultimo_incidente_parte = parte["ultimo_incidente"]
        if ultimo_incidente_parte:
            incidente = ultimo_incidente_parte
            incidente_parte.set_text(
                f"{incidente['mensaje']} · {formato_fecha(incidente['fecha'])}"
            )
        else:
            incidente_parte.set_text("Sin incidentes registrados en este periodo.")

        boton_incidente_parte.set_visibility(ultimo_incidente_parte is not None)
        return True

    def abrir_parte() -> None:
        if cargar_parte():
            dialogo_parte.open()

    def abrir_incidente_del_parte() -> None:
        if ultimo_incidente_parte:
            mostrar_incidente(
                ultimo_incidente_parte["id"],
                ultimo_incidente_parte["sistema"],
            )

    def actualizar_detalle() -> None:
        sensor = invernadero.sistemas[detalle_actual].sensor
        rangos = sensor.rangos
        lectura_detalle.set_text(
            f"{sensor.valor:g} {sensor.unidad} · {rangos.estado(sensor.valor)}"
        )
        limites.set_text(
            f"Objetivo: {rangos.optimo:g} {sensor.unidad}. "
            f"Rango óptimo: {rangos.ideal_min:g}–{rangos.ideal_max:g} {sensor.unidad}. "
            f"Riesgo: ≤ {rangos.critico_min:g} o ≥ {rangos.critico_max:g} {sensor.unidad}."
        )
        escala.style(replace=f"background: {fondo_escala(rangos)}")
        marcador.style(replace=f"left: {rangos.posicion(sensor.valor):g}%")

    def cargar_ultima_hora() -> None:
        sensor = invernadero.sistemas[detalle_actual].sensor
        filas = base_datos.lecturas_ultima_hora(sensor.nombre)
        tabla_sensor.rows = [
            {
                **fila,
                "fecha": fila["fecha"].replace("T", " "),
                "estado": sensor.rangos.estado(fila["valor"]),
            }
            for fila in filas
        ]
        tabla_sensor.update()

        if filas:
            valores = [fila["valor"] for fila in filas]
            resumen.set_text(
                f"{len(filas)} lecturas · Mín. {min(valores):g} · Máx. {max(valores):g} "
                f"· Media {sum(valores) / len(valores):.1f} {sensor.unidad}"
            )
        else:
            resumen.set_text("Todavía no hay lecturas registradas en la última hora.")

    def abrir_detalle(nombre: str) -> None:
        nonlocal detalle_actual

        detalle_actual = nombre
        sensor = invernadero.sistemas[nombre].sensor
        titulo_detalle.set_text(sensor.nombre)
        unidad_tabla.set_text(f"Valores en {sensor.unidad}")
        explicacion.set_value(False)
        actualizar_detalle()
        cargar_ultima_hora()
        dialogo.open()

    def actualizar_panel() -> None:
        riesgos = {}
        vigilancia = []

        for nombre, sistema in invernadero.sistemas.items():
            valor, estado, nivel = etiquetas[nombre]
            sensor = sistema.sensor
            rangos = sensor.rangos
            estado_sensor = rangos.estado(sensor.valor)

            nivel.set_text(estado_sensor)
            valor.set_text(f"{sensor.valor:g} {sensor.unidad}")

            if rangos.es_critico(sensor.valor):
                riesgos[(nombre, estado_sensor)] = (
                    f"{sensor.nombre}: {sensor.valor:g} {sensor.unidad}. {estado_sensor}."
                )
                nivel.style("color: #852820")
            elif not rangos.ideal_min <= sensor.valor <= rangos.ideal_max:
                sentido = "por debajo" if sensor.valor < rangos.ideal_min else "por encima"
                vigilancia.append(
                    f"{sensor.nombre}: {sensor.valor:g} {sensor.unidad}, "
                    f"{sentido} del rango óptimo."
                )
                nivel.style("color: #665013")
            else:
                nivel.style("color: #325743")

            if sistema.activo:
                estado.set_text("● En funcionamiento")
                estado.style("color: #276749")
            elif sistema.requiere_alerta():
                estado.set_text("● Fuera de horario · alerta")
                estado.style("color: #81411e")
            else:
                estado.set_text("○ En espera")
                estado.style("color: #3a5549")

        actualizar_alarma(riesgos)
        actualizar_planta(riesgos, vigilancia)

        perfil_activo.set_text(f"Perfil activo · {invernadero.perfil}")
        segundos = invernadero.segundos_riego
        estado_riego.set_text(
            f"Riego manual activo · {segundos} s restantes" if segundos else "Modo automático"
        )
        iniciar_manual.set_enabled(not segundos)
        detener_manual.set_enabled(bool(segundos))

        tendencia = tendencia_humedad(
            base_datos.ultimas_lecturas(invernadero.humedad.nombre, 4),
            invernadero.sistemas["Riego"],
        )
        aviso_tendencia.set_visibility(bool(tendencia))
        texto_tendencia.set_text(tendencia)

        if detalle_actual is not None and dialogo.value:
            actualizar_detalle()
            if explicacion.value:
                actualizar_diagnostico()

        nombre = selector_grafica.value
        sistema = invernadero.sistemas[nombre]
        lecturas = base_datos.ultimas_lecturas(sistema.sensor.nombre)
        grafica.options["xAxis"]["data"] = [fila["fecha"][11:19] for fila in lecturas]
        grafica.options["yAxis"]["name"] = sistema.sensor.unidad
        grafica.options["series"][0].update(
            name=sistema.sensor.nombre,
            data=[fila["valor"] for fila in lecturas],
            itemStyle={"color": COLORES[nombre]},
        )
        grafica.update()

        eventos = base_datos.ultimos_eventos()
        filas = []
        pendientes = {}

        for evento in eventos:
            fecha = evento["fecha"].replace("T", " ")
            estado = ""

            if evento["tipo"] in ("Alerta", "Alerta crítica"):
                situacion = "Resuelta" if evento["resuelta"] else "Activa"
                revision = "revisada" if evento["revisada"] else "pendiente"
                estado = f"{situacion} · {revision}"

                if not evento["revisada"]:
                    pendientes[evento["id"]] = f"{fecha} · {evento['mensaje']}"

            filas.append({**evento, "fecha": fecha, "estado": estado})

        tabla.rows = filas
        tabla.update()

        opciones_incidentes.clear()
        opciones_incidentes.update(
            (evento["id"], evento)
            for evento in eventos
            if evento["tipo"] in ("Alerta", "Alerta crítica")
        )

        opciones = {
            clave: f"{evento['fecha'].replace('T', ' ')} · {evento['mensaje']}"
            for clave, evento in opciones_incidentes.items()
        }

        if opciones != selector_incidente.options:
            seleccion = selector_incidente.value
            selector_incidente.set_options(
                opciones, value=seleccion if seleccion in opciones else None
            )
        boton_incidente.set_enabled(bool(opciones))

        if pendientes != selector_alerta.options:
            seleccion = selector_alerta.value
            selector_alerta.set_options(
                pendientes, value=seleccion if seleccion in pendientes else None
            )
        boton_revisar.set_enabled(bool(pendientes))

    def refrescar() -> None:
        try:
            actualizar_panel()
        except sqlite3.Error:
            logger.exception("No se pudo actualizar el panel.")

    def ejecutar_escenario(accion) -> None:
        try:
            accion()
            actualizar_panel()
        except sqlite3.Error:
            ui.notify("No se pudo guardar la simulación.", type="negative")

    def revisar_alerta() -> None:
        identificador = selector_alerta.value
        if identificador is None:
            ui.notify("Selecciona una alerta primero.", type="warning")
            return

        try:
            if base_datos.revisar_alerta(identificador):
                ui.notify("Alerta marcada como revisada.", type="positive")
            actualizar_panel()
        except sqlite3.Error:
            ui.notify("No se pudo actualizar la alerta.", type="negative")

    def cargar_configuracion() -> None:
        sistema = invernadero.sistemas[selector_sistema.value]
        campo_encendido.set_value(sistema.encendido)
        campo_apagado.set_value(sistema.apagado)
        campo_desde.set_value(sistema.horario.desde)
        campo_hasta.set_value(sistema.horario.hasta)
        unidad.set_text(f"Unidad de los umbrales · {sistema.sensor.unidad}")

    def guardar_configuracion() -> None:
        sistema = invernadero.sistemas[selector_sistema.value]
        anterior = (sistema.encendido, sistema.apagado, sistema.horario)

        try:
            if campo_encendido.value is None or campo_apagado.value is None:
                raise ValueError("Rellena los dos umbrales.")

            sistema.configurar(
                float(campo_encendido.value),
                float(campo_apagado.value),
                Horario(campo_desde.value, campo_hasta.value),
            )

            try:
                base_datos.guardar_configuracion(sistema)
            except sqlite3.Error:
                sistema.configurar(*anterior)
                raise

        except ValueError as error:
            ui.notify(str(error), type="warning")
            return
        except sqlite3.Error:
            ui.notify("No se pudo guardar la configuración.", type="negative")
            return

        ui.notify("Configuración guardada.", type="positive")

    with ui.dialog() as dialogo, ui.card().classes("detalle-sensor p-4 gap-3") as tarjeta_detalle:
        with ui.row().classes("w-full items-center justify-between"):
            titulo_detalle = ui.label().classes("text-2xl font-bold")
            ui.button(icon="close", on_click=dialogo.close).props(
                'flat round aria-label="Cerrar detalle"'
            )
        lectura_detalle = ui.label().classes("text-xl font-semibold")

        with ui.element("div").classes("w-full px-3 py-2"):
            with ui.element("div").classes("escala-sensor") as escala:
                marcador = ui.element("div").classes("marcador-sensor")

        with ui.row().classes("w-full justify-between text-xs gap-1"):
            ui.label("Bajo")
            ui.label("Objetivo")
            ui.label("Alto")

        limites = ui.label().classes("text-sm")
        ui.label("Rangos orientativos de la simulación").classes("text-xs text-gray-600")

        with ui.expansion("¿Por qué pasa esto?", icon="help_outline").classes("w-full") as explicacion:
            diagnostico_lectura = ui.label().classes("text-sm")
            diagnostico_accion = ui.label().classes("text-sm")
            diagnostico_consejo = ui.label().classes("text-sm")
            ui.button("Ver horarios y umbrales", on_click=ir_a_configuracion).props(
                "flat no-caps"
            )

        explicacion.on_value_change(
            lambda evento: actualizar_diagnostico() if evento.value else None
        )

        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Lecturas de la última hora").classes("text-lg font-semibold")
            ui.button("Actualizar", icon="refresh", on_click=cargar_ultima_hora).props(
                "flat no-caps"
            )

        resumen = ui.label().classes("text-sm")
        unidad_tabla = ui.label().classes("text-xs")
        tabla_sensor = ui.table(
            columns=[
                {"name": "fecha", "label": "Fecha y hora", "field": "fecha"},
                {"name": "valor", "label": "Lectura", "field": "valor"},
                {"name": "estado", "label": "Estado", "field": "estado"},
            ],
            rows=[],
            row_key="id",
            pagination=8,
        ).classes("w-full min-w-0")

    with ui.dialog().props('persistent aria-label="Alarma crítica"') as aviso_critico:
        with ui.card().classes("aviso-critico p-5 gap-4 border-2 border-red-500"):
            with ui.row().classes("items-center gap-2 text-red-900"):
                ui.icon("warning", size="30px")
                ui.label("Alarma crítica").classes("text-2xl font-bold")

            mensaje_aviso = ui.label().classes("text-lg text-red-900")
            ui.button("Entendido", color="red", on_click=cerrar_aviso).props(
                "unelevated no-caps"
            ).classes("w-full")

    with ui.dialog() as dialogo_incidente, ui.card().classes("detalle-sensor p-4 gap-3"):
        ui.label("Repetición del incidente").classes("text-sm text-gray-600")
        titulo_incidente = ui.label().classes("text-xl font-bold")
        estado_incidente = ui.label().classes("text-sm")
        grafica_incidente = ui.echart(
            {
                "animation": False,
                "tooltip": {"trigger": "axis"},
                "grid": {"left": 52, "right": 20, "top": 30, "bottom": 35},
                "xAxis": {"type": "time"},
                "yAxis": {"type": "value", "scale": True},
                "series": [{"type": "line", "showSymbol": False, "data": []}],
            }
        ).classes("w-full h-64")

        ui.label("Acciones del equipo").classes("font-semibold")
        acciones_incidente = ui.label().classes("text-sm whitespace-pre-line")
        ui.button("Cerrar", on_click=dialogo_incidente.close).props("flat no-caps")

    with ui.dialog() as dialogo_parte, ui.card().classes("detalle-sensor p-4 gap-3"):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Parte de las últimas 24 horas").classes("text-xl font-bold")
            ui.button(icon="close", on_click=dialogo_parte.close).props(
                'flat round aria-label="Cerrar parte"'
            )

        cobertura_parte = ui.label().classes("text-sm text-gray-600")

        with ui.element("div").classes("campos-configuracion"):
            with ui.column().classes("gap-1"):
                ui.label("Temperatura mínima").classes("font-semibold")
                minima_parte = ui.label()

            with ui.column().classes("gap-1"):
                ui.label("Riegos manuales iniciados").classes("font-semibold")
                riego_parte = ui.label()

            with ui.column().classes("gap-1"):
                ui.label("Alertas críticas").classes("font-semibold")
                alertas_parte = ui.label()

        ui.separator()
        ui.label("Último incidente").classes("font-semibold")
        incidente_parte = ui.label()

        with ui.row().classes("w-full items-center"):
            boton_incidente_parte = ui.button(
                "Ver gráfica", icon="show_chart", on_click=abrir_incidente_del_parte
            ).props("no-caps")
            ui.button("Actualizar", icon="refresh", on_click=cargar_parte).props(
                "flat no-caps"
            )

    with ui.dialog() as editor_perfil, ui.card().classes("detalle-sensor p-4 gap-3"):
        ui.label("Perfil de cultivo").classes("text-xl font-bold")
        ui.label(
            "Ajusta los rangos de la barra y las alarmas críticas. "
            "Los equipos se configuran en Horarios y umbrales."
        ).classes("text-sm")

        perfil_editor = ui.select(
            [*PERFILES_CULTIVO, "Personalizado"],
            value="General",
            label="Perfil",
            on_change=cargar_perfil_editor,
        ).classes("w-full")

        sensor_perfil = ui.select(
            nombres,
            value=nombre_inicial,
            label="Sistema",
            on_change=cambiar_sensor_perfil,
        ).classes("w-full")

        unidad_perfil = ui.label().classes("text-sm")
        with ui.element("div").classes("campos-configuracion"):
            campos_perfil = [
                ui.number(etiqueta)
                for etiqueta in (
                    "Riesgo bajo",
                    "Óptimo mínimo",
                    "Objetivo",
                    "Óptimo máximo",
                    "Riesgo alto",
                )
            ]

        with ui.row():
            ui.button("Aplicar perfil", on_click=guardar_perfil_editor).props("no-caps")
            ui.button("Cerrar", on_click=editor_perfil.close).props("flat no-caps")

    with ui.column().classes("panel-invernadero mx-auto px-3 py-5 gap-4") as panel_principal:
        with ui.row().classes("encabezado-invernadero w-full items-center justify-between gap-3"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("eco", size="32px").style("color: #276749")
                ui.label("Invernadero inteligente").classes("text-2xl font-bold")

            ui.select(
                ["Automática", "Ordenador", "Tablet", "Móvil"],
                value="Automática",
                label="Vista previa",
                on_change=cambiar_vista,
            ).classes("w-40 max-w-full")

        with ui.element("section").classes("estado-planta").props(
            'aria-label="Estado del cultivo" data-nivel="optimo"'
        ) as bloque_planta:
            with ui.element("div").classes("planta-dibujo").props('aria-hidden="true"'):
                ui.element("div").classes("planta-maceta")
                ui.element("div").classes("planta-suelo")

                with ui.element("div").classes("planta-movimiento"):
                    with ui.element("div").classes("planta-brote"):
                        ui.element("div").classes("planta-tallo")
                        hojas = [
                            ("izquierda", 15, 36, 16, 22, 23),
                            ("derecha", 23, 38, 17, -19, -23),
                            ("izquierda", 33, 30, 14, 24, 24),
                            ("derecha", 41, 28, 13, -25, -23),
                            ("izquierda", 50, 23, 12, 34, 24),
                            ("derecha", 55, 20, 10, -37, -23),
                        ]
                        for lado, posicion, ancho, alto, angulo, nervio in hojas:
                            ui.element("div").classes(f"planta-hoja {lado}").style(
                                f"--posicion: {posicion}px; --ancho: {ancho}px; "
                                f"--alto: {alto}px; --angulo: {angulo}deg; "
                                f"--nervio: {nervio}deg"
                            )

            with ui.column().classes("gap-1 min-w-0"):
                planta_estado = ui.label().classes("planta-estado").props('role="status"')
                planta_motivo = ui.label().classes("planta-motivo text-sm")

        with ui.element("section").props('role="alert"').classes(
            "w-full bg-red-100 border-2 border-red-500 rounded-xl p-4"
        ) as alarma:
            with ui.row().classes("items-center gap-2 text-red-900"):
                ui.icon("warning", size="28px")
                ui.label("Alarma crítica").classes("text-xl font-bold")
            texto_alarma = ui.label().classes("text-lg font-semibold text-red-900")
            ui.label(
                "Abre el sensor afectado para comprobar los límites y las lecturas."
            ).classes("text-sm text-red-900")
        alarma.set_visibility(False)

        with ui.element("section").props('role="status"').classes(
            "w-full bg-amber-100 border border-amber-500 rounded-xl p-4"
        ) as aviso_tendencia:
            ui.label("Preaviso · humedad a la baja").classes("font-bold")
            texto_tendencia = ui.label().classes("text-sm")
        aviso_tendencia.set_visibility(False)

        with ui.row().classes("fila-perfil w-full items-center justify-between"):
            perfil_activo = ui.label().classes("font-semibold")
            with ui.row().classes("items-center gap-2"):
                ui.button("Parte de 24 horas", icon="summarize", on_click=abrir_parte).props(
                    "outline no-caps"
                )
                ui.button("Perfil de cultivo", icon="eco", on_click=abrir_perfiles).props(
                    "flat no-caps"
                )

        with ui.element("div").classes("tarjetas-sensores"):
            for nombre, sistema in invernadero.sistemas.items():
                with ui.element("button").props('type="button"').classes(
                    "tarjeta-sensor"
                ).on("click", lambda _, equipo=nombre: abrir_detalle(equipo)):
                    with ui.row().classes("items-center gap-2"):
                        ui.icon(ICONOS[nombre], size="26px").style(
                            f"color: {COLORES[nombre]}"
                        )
                        ui.label(sistema.sensor.nombre).classes("font-semibold")

                    valor = ui.label().classes("text-3xl font-bold")
                    nivel = ui.label().classes("text-sm font-semibold")
                    estado = ui.label().classes("text-sm")
                    ui.label("Ver detalle →").classes("text-sm mt-2 text-green-900")
                    etiquetas[nombre] = (valor, estado, nivel)

        with ui.card().classes("w-full p-5 rounded-xl"):
            ui.label("Riego manual").classes("text-lg font-semibold")
            estado_riego = ui.label().classes("text-sm font-semibold")
            ui.label(
                "El riego manual puede funcionar fuera del horario. Termina al cumplirse "
                "el tiempo o al llegar al límite superior del rango óptimo."
            ).classes("text-sm")

            with ui.row().classes("w-full items-center"):
                duracion_riego = ui.select(
                    {10: "10 s", 20: "20 s", 30: "30 s"}, value=10, label="Duración"
                )
                iniciar_manual = ui.button(
                    "Iniciar riego", icon="water_drop", on_click=iniciar_riego
                ).props("no-caps")
                detener_manual = ui.button(
                    "Detener riego", on_click=detener_riego
                ).props("outline no-caps")

        with ui.card().classes("w-full p-5 rounded-xl"):
            ui.label("Simular una situación").classes("text-lg font-semibold")
            with ui.row().classes("gap-2"):
                ui.button(
                    "Ola de calor",
                    icon="thermostat",
                    on_click=lambda: ejecutar_escenario(invernadero.simular_calor),
                ).props("outline no-caps")
                ui.button(
                    "Caída de temperatura",
                    icon="ac_unit",
                    on_click=lambda: ejecutar_escenario(invernadero.simular_frio),
                ).props("outline no-caps")
                ui.button(
                    "Suelo seco",
                    icon="water_drop",
                    on_click=lambda: ejecutar_escenario(invernadero.simular_suelo_seco),
                ).props("outline no-caps")
                ui.button(
                    "Humedad a la baja",
                    icon="trending_down",
                    on_click=lambda: ejecutar_escenario(invernadero.simular_descenso_humedad),
                ).props("outline no-caps")
                ui.button(
                    "Poca luz",
                    icon="cloud",
                    on_click=lambda: ejecutar_escenario(invernadero.simular_poca_luz),
                ).props("outline no-caps")
                ui.button(
                    "Recuperar luz natural",
                    icon="wb_sunny",
                    on_click=lambda: ejecutar_escenario(invernadero.recuperar_luz_natural),
                ).props("flat no-caps")

        with ui.card().classes("w-full p-5 rounded-xl"):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label("Evolución de las lecturas").classes("text-xl font-semibold")
                selector_grafica = ui.select(
                    nombres,
                    value=nombre_inicial,
                    label="Sistema",
                    on_change=refrescar,
                ).classes("w-48")

            grafica = ui.echart(
                {
                    "animation": False,
                    "tooltip": {"trigger": "axis"},
                    "grid": {"left": 65, "right": 25, "top": 35, "bottom": 35},
                    "xAxis": {"type": "category", "data": []},
                    "yAxis": {"type": "value", "scale": True},
                    "series": [{"type": "line", "smooth": True, "data": []}],
                }
            ).classes("w-full h-64")

        with ui.card().props('id="configuracion-equipos"').classes("w-full p-5 rounded-xl"):
            ui.label("Horarios y umbrales").classes("text-xl font-semibold")
            selector_sistema = ui.select(
                nombres, value=nombre_inicial, label="Sistema", on_change=cargar_configuracion
            ).classes("w-56")
            unidad = ui.label().classes("text-sm text-gray-600")

            with ui.element("div").classes("campos-configuracion"):
                campo_encendido = ui.number("Umbral de encendido")
                campo_apagado = ui.number("Umbral de apagado")
                campo_desde = ui.input("Desde").props("type=time")
                campo_hasta = ui.input("Hasta").props("type=time")

            ui.label(
                "Si las dos horas coinciden, el sistema puede funcionar todo el día."
            ).classes("text-sm text-gray-600")
            ui.button("Guardar configuración", on_click=guardar_configuracion).props(
                "no-caps"
            )

        with ui.card().classes("w-full p-5 rounded-xl"):
            ui.label("Alertas e historial").classes("text-xl font-semibold")

            with ui.row().classes("w-full items-center"):
                selector_alerta = ui.select({}, label="Alerta pendiente").classes("w-full md:w-96")
                boton_revisar = ui.button(
                    "Marcar como revisada", on_click=revisar_alerta
                ).props("no-caps")

            with ui.row().classes("w-full items-center"):
                selector_incidente = ui.select({}, label="Incidente del historial").classes(
                    "w-full md:w-96"
                )
                boton_incidente = ui.button(
                    "Ver incidente", icon="replay", on_click=abrir_incidente
                ).props("outline no-caps")

            with ui.element("div").classes("w-full overflow-x-auto"):
                tabla = ui.table(
                    columns=columnas,
                    rows=[],
                    row_key="id",
                    pagination=8,
                ).classes("w-full")

    cargar_configuracion()
    refrescar()
    ui.timer(2.0, refrescar)


if __name__ == "__main__":
    ui.run(
        title="Invernadero inteligente",
        port=8080,
        reload=False,
        show=True,
    )