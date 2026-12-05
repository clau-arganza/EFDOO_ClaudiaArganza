import asyncio
import logging
from pathlib import Path
import sqlite3

from nicegui import app, ui

from invernadero import BaseDatos, Horario, Invernadero


base_datos = BaseDatos(Path(__file__).with_name("invernadero.db"))
invernadero = Invernadero(base_datos)
tarea_simulacion = None
logger = logging.getLogger(__name__)

COLORES = {
    "Climatización": "#e17b5b",
    "Riego": "#3697a9",
    "Iluminación": "#b08026",
}
ICONOS = {
    "Climatización": "thermostat",
    "Riego": "water_drop",
    "Iluminación": "light_mode",
}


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
    ui.colors(primary="#276749", secondary="#567567")
    ui.query("body").style("background: #f0f4ee; color: #1d3128")

    etiquetas = {}
    nombres = list(invernadero.sistemas)
    nombre_inicial = nombres[0]

    columnas = [
        {"name": "fecha", "label": "Fecha", "field": "fecha", "align": "left"},
        {"name": "sistema", "label": "Sistema", "field": "sistema", "align": "left"},
        {"name": "tipo", "label": "Tipo", "field": "tipo", "align": "left"},
        {"name": "mensaje", "label": "Evento", "field": "mensaje", "align": "left"},
        {"name": "estado", "label": "Estado", "field": "estado", "align": "left"},
    ]

    def actualizar_panel() -> None:
        for nombre, sistema in invernadero.sistemas.items():
            valor, estado = etiquetas[nombre]
            valor.set_text(f"{sistema.sensor.valor:g} {sistema.sensor.unidad}")

            if sistema.activo:
                estado.set_text("● En funcionamiento")
                estado.style("color: #276749")
            elif sistema.requiere_alerta():
                estado.set_text("● Fuera de horario · alerta")
                estado.style("color: #a35528")
            else:
                estado.set_text("○ En espera")
                estado.style("color: #567567")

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
            if evento["tipo"] == "Alerta":
                situacion = "Resuelta" if evento["resuelta"] else "Activa"
                revision = "revisada" if evento["revisada"] else "pendiente"
                estado = f"{situacion} · {revision}"

                if not evento["revisada"]:
                    pendientes[evento["id"]] = f"{fecha} · {evento['mensaje']}"

            filas.append({**evento, "fecha": fecha, "estado": estado})

        tabla.rows = filas
        tabla.update()

        if pendientes != selector_alerta.options:
            seleccion = selector_alerta.value
            selector_alerta.set_options(
                pendientes,
                value=seleccion if seleccion in pendientes else None,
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
            revisada = base_datos.revisar_alerta(identificador)
            if revisada:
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

    with ui.column().classes("w-full max-w-6xl mx-auto px-4 py-8 gap-5"):
        with ui.row().classes("items-center gap-3"):
            ui.icon("eco", size="42px").style("color: #276749")
            with ui.column().classes("gap-0"):
                ui.label("Invernadero inteligente").classes("text-3xl font-bold")
                ui.label("Lecturas simuladas cada 2 segundos").classes("text-gray-600")

        with ui.element("div").classes("grid grid-cols-1 md:grid-cols-3 gap-4 w-full"):
            for nombre, sistema in invernadero.sistemas.items():
                with ui.card().classes("w-full p-5 rounded-xl"):
                    with ui.row().classes("items-center gap-2"):
                        ui.icon(ICONOS[nombre], size="26px").style(
                            f"color: {COLORES[nombre]}"
                        )
                        ui.label(sistema.sensor.nombre).classes("font-semibold")
                    valor = ui.label().classes("text-4xl font-bold")
                    ui.label(nombre).classes("text-sm text-gray-600")
                    estado = ui.label().classes("text-sm font-semibold")
                    etiquetas[nombre] = (valor, estado)

        with ui.card().classes("w-full p-5 rounded-xl"):
            ui.label("Simular una situación").classes("text-lg font-semibold")
            with ui.row().classes("gap-2"):
                ui.button(
                    "Ola de calor",
                    icon="thermostat",
                    on_click=lambda: ejecutar_escenario(invernadero.simular_calor),
                ).props("outline no-caps")
                ui.button(
                    "Suelo seco",
                    icon="water_drop",
                    on_click=lambda: ejecutar_escenario(invernadero.simular_suelo_seco),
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

        with ui.card().classes("w-full p-5 rounded-xl"):
            ui.label("Horarios y umbrales").classes("text-xl font-semibold")
            selector_sistema = ui.select(
                nombres, value=nombre_inicial, label="Sistema", on_change=cargar_configuracion
            ).classes("w-56")
            unidad = ui.label().classes("text-sm text-gray-600")

            with ui.element("div").classes("grid grid-cols-2 md:grid-cols-4 gap-4 w-full"):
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
                selector_alerta = ui.select({}, label="Alerta pendiente").classes(
                    "w-full md:w-96"
                )
                boton_revisar = ui.button(
                    "Marcar como revisada", on_click=revisar_alerta
                ).props("no-caps")

            tabla = ui.table(
                columns=columnas, rows=[], row_key="id", pagination=8
            ).classes("w-full")

    cargar_configuracion()
    refrescar()
    ui.timer(2.0, refrescar)


if __name__ == "__main__":
    ui.run(title="Invernadero inteligente", port=8080, reload=False)