from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import astuple, dataclass
from datetime import datetime, time, timedelta
from pathlib import Path
from time import monotonic
import json
import math
import random
import sqlite3


@dataclass(frozen=True)
class RangosSensor:
    optimo: float
    ideal_min: float
    ideal_max: float
    critico_min: float
    critico_max: float
    escala_min: float
    escala_max: float

    def estado(self, valor: float) -> str:
        if valor <= self.critico_min:
            return "Riesgo por valor bajo"
        if valor >= self.critico_max:
            return "Riesgo por valor alto"
        if self.ideal_min <= valor <= self.ideal_max:
            return "Dentro del rango óptimo"
        return "Vigilar"

    def es_critico(self, valor: float) -> bool:
        return valor <= self.critico_min or valor >= self.critico_max

    def posicion(self, valor: float) -> float:
        extremo = self.escala_min if valor < self.optimo else self.escala_max
        distancia = abs(extremo - self.optimo)
        return max(0, min(100, 50 + 50 * (valor - self.optimo) / distancia))


class Sensor(ABC):
    nombre = ""
    unidad = ""
    minimo = 0.0
    maximo = 100.0

    def __init__(self, valor_inicial: float):
        self._valor = valor_inicial

    @property
    def valor(self) -> float:
        return round(self._valor, 1)

    def fijar(self, valor: float) -> None:
        self._valor = max(self.minimo, min(self.maximo, valor))

    def medir(self, equipo_activo: bool) -> float:
        self.fijar(self._valor + self.variacion(equipo_activo))
        return self.valor

    @abstractmethod
    def variacion(self, equipo_activo: bool) -> float:
        ...


class SensorTemperatura(Sensor):
    nombre = "Temperatura"
    unidad = "°C"
    rangos = RangosSensor(24, 20, 28, 12, 35, 5, 43)
    minimo = -10.0
    maximo = 60.0

    def variacion(self, equipo_activo: bool) -> float:
        if equipo_activo:
            return -1.6
        return (24 - self._valor) * 0.12 + random.uniform(-0.15, 0.15)


class SensorHumedad(Sensor):
    nombre = "Humedad del suelo"
    unidad = "%"
    rangos = RangosSensor(55, 45, 70, 25, 85, 0, 100)

    def variacion(self, equipo_activo: bool) -> float:
        if equipo_activo:
            return 5.0
        return -random.uniform(0.1, 0.4)


class SensorLuz(Sensor):
    nombre = "Luz"
    unidad = "lx"
    rangos = RangosSensor(8500, 5000, 12000, 2500, 18000, 0, 25000)
    maximo = 30000.0

    def __init__(self, valor_inicial: float):
        super().__init__(valor_inicial)
        self._luz_exterior = valor_inicial

    def cambiar_luz_exterior(self, valor: float) -> None:
        self._luz_exterior = valor

    def variacion(self, equipo_activo: bool) -> float:
        aporte_lamparas = 4500 if equipo_activo else 0
        objetivo = self._luz_exterior + aporte_lamparas
        return (objetivo - self._valor) * 0.45


@dataclass(frozen=True)
class Horario:
    desde: str = "00:00"
    hasta: str = "00:00"

    def __post_init__(self):
        for valor in (self.desde, self.hasta):
            if not isinstance(valor, str):
                raise ValueError("Introduce las dos horas con el formato HH:MM.")
            try:
                hora = time.fromisoformat(valor)
            except ValueError as error:
                raise ValueError("Introduce las horas con el formato HH:MM.") from error
            if hora.strftime("%H:%M") != valor:
                raise ValueError("Introduce las horas con el formato HH:MM.")

    def permite(self, momento: time) -> bool:
        hora = momento.strftime("%H:%M")
        if self.desde == self.hasta:
            return True
        if self.desde < self.hasta:
            return self.desde <= hora < self.hasta
        return hora >= self.desde or hora < self.hasta


class SistemaAutomatico:
    def __init__(
        self,
        nombre: str,
        sensor: Sensor,
        encendido: float,
        apagado: float,
        activar_por_exceso: bool,
    ):
        self.nombre = nombre
        self.sensor = sensor
        self.activar_por_exceso = activar_por_exceso
        self.horario = Horario()
        self._activo = False
        self.configurar(encendido, apagado, self.horario)

    @property
    def activo(self) -> bool:
        return self._activo

    def configurar(self, encendido: float, apagado: float, horario: Horario) -> None:
        if not math.isfinite(encendido) or not math.isfinite(apagado):
            raise ValueError("Introduce dos umbrales numéricos.")
        if not all(
            self.sensor.minimo <= valor <= self.sensor.maximo
            for valor in (encendido, apagado)
        ):
            raise ValueError(
                f"Los umbrales deben estar entre {self.sensor.minimo:g} "
                f"y {self.sensor.maximo:g} {self.sensor.unidad}."
            )

        if self.activar_por_exceso and encendido <= apagado:
            raise ValueError("En climatización, el encendido debe superar al apagado.")
        if not self.activar_por_exceso and encendido >= apagado:
            raise ValueError("El umbral de encendido debe ser inferior al de apagado.")

        self.encendido = encendido
        self.apagado = apagado
        self.horario = horario

    def evaluar(self, momento: time, manual: bool = False) -> bool | None:
        anterior = self._activo
        valor = self.sensor.valor

        if manual:
            self._activo = True
        elif not self.horario.permite(momento):
            self._activo = False
        elif self.activar_por_exceso:
            self._activo = valor > self.apagado if anterior else valor >= self.encendido
        else:
            self._activo = valor < self.apagado if anterior else valor <= self.encendido

        if self._activo != anterior:
            return self._activo
        return None

    def requiere_alerta(self) -> bool:
        valor = self.sensor.valor
        if self.activar_por_exceso:
            return valor >= self.encendido
        return valor <= self.encendido


class BaseDatos:
    def __init__(self, ruta: Path):
        self.ruta = ruta
        with self.conexion() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS lecturas (
                    id INTEGER PRIMARY KEY,
                    fecha TEXT NOT NULL,
                    sensor TEXT NOT NULL,
                    valor REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS lecturas_sensor_id
                    ON lecturas (sensor, id);
                CREATE INDEX IF NOT EXISTS lecturas_sensor_fecha
                    ON lecturas (sensor, fecha);

                CREATE TABLE IF NOT EXISTS eventos (
                    id INTEGER PRIMARY KEY,
                    fecha TEXT NOT NULL,
                    sistema TEXT NOT NULL,
                    tipo TEXT NOT NULL,
                    mensaje TEXT NOT NULL,
                    revisada INTEGER NOT NULL DEFAULT 0,
                    resuelta INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS perfil_cultivo (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    nombre TEXT NOT NULL,
                    rangos TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS configuracion (
                    sistema TEXT PRIMARY KEY,
                    encendido REAL NOT NULL,
                    apagado REAL NOT NULL,
                    desde TEXT NOT NULL,
                    hasta TEXT NOT NULL
                );
                """
            )
            columnas = {fila["name"] for fila in db.execute("PRAGMA table_info(eventos)")}
            if "resuelta_en" not in columnas:
                db.execute("ALTER TABLE eventos ADD COLUMN resuelta_en TEXT")

    @contextmanager
    def conexion(self):
        db = sqlite3.connect(self.ruta)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def leer_configuracion(self):
        with self.conexion() as db:
            return db.execute("SELECT * FROM configuracion").fetchall()

    def guardar_configuracion(self, sistema: SistemaAutomatico) -> None:
        with self.conexion() as db:
            db.execute(
                """
                INSERT INTO configuracion VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(sistema) DO UPDATE SET
                    encendido = excluded.encendido,
                    apagado = excluded.apagado,
                    desde = excluded.desde,
                    hasta = excluded.hasta
                """,
                (
                    sistema.nombre,
                    sistema.encendido,
                    sistema.apagado,
                    sistema.horario.desde,
                    sistema.horario.hasta,
                ),
            )

    def registrar_ciclo(
        self,
        momento: datetime,
        sistemas: list[SistemaAutomatico],
        cambios: list[tuple[str, str, str]],
    ) -> None:
        fecha = momento.isoformat(timespec="seconds")
        with self.conexion() as db:
            db.executemany(
                "INSERT INTO lecturas (fecha, sensor, valor) VALUES (?, ?, ?)",
                [(fecha, sistema.sensor.nombre, sistema.sensor.valor) for sistema in sistemas],
            )
            db.executemany(
                "INSERT INTO eventos (fecha, sistema, tipo, mensaje) VALUES (?, ?, ?, ?)",
                [(fecha, nombre, tipo, mensaje) for nombre, tipo, mensaje in cambios],
            )

            alertas_abiertas = {
                (fila["sistema"], fila["tipo"], fila["mensaje"])
                for fila in db.execute(
                    "SELECT sistema, tipo, mensaje FROM eventos "
                    "WHERE tipo IN ('Alerta', 'Alerta crítica') AND resuelta = 0"
                )
            }

            for sistema in sistemas:
                sensor = sistema.sensor
                valor = sensor.valor
                critico = sensor.rangos.es_critico(valor)

                for tipo, condicion in (
                    ("Alerta", sistema.requiere_alerta() and not critico),
                    ("Alerta crítica", critico),
                ):
                    abiertas = {
                        mensaje
                        for nombre, clase, mensaje in alertas_abiertas
                        if nombre == sistema.nombre and clase == tipo
                    }

                    if critico and tipo == "Alerta crítica":
                        sentido = (
                            "muy baja"
                            if valor <= sensor.rangos.critico_min
                            else "muy alta"
                        )
                        mensaje = f"{sensor.nombre} {sentido}"
                    else:
                        mensaje = f"{sensor.nombre} fuera del umbral"

                    vigente = {mensaje} if condicion else set()
                    for anterior in abiertas - vigente:
                        db.execute(
                            """
                            UPDATE eventos SET resuelta = 1, resuelta_en = ?
                            WHERE sistema = ? AND tipo = ? AND mensaje = ?
                                  AND resuelta = 0
                            """,
                            (fecha, sistema.nombre, tipo, anterior),
                        )

                    if condicion and mensaje not in abiertas:
                        db.execute(
                            """
                            INSERT INTO eventos (fecha, sistema, tipo, mensaje)
                            VALUES (?, ?, ?, ?)
                            """,
                            (fecha, sistema.nombre, tipo, mensaje),
                        )

    def lecturas_ultima_hora(self, sensor: str) -> list[dict]:
        ahora = datetime.now()
        desde = ahora - timedelta(hours=1)
        with self.conexion() as db:
            filas = db.execute(
                """
                SELECT id, fecha, valor FROM lecturas
                WHERE sensor = ? AND fecha BETWEEN ? AND ?
                ORDER BY fecha DESC, id DESC
                """,
                (sensor, desde.isoformat(timespec="seconds"), ahora.isoformat(timespec="seconds")),
            ).fetchall()
        return [dict(fila) for fila in filas]

    def ultimas_lecturas(self, sensor: str, limite: int = 25) -> list[dict]:
        with self.conexion() as db:
            filas = db.execute(
                """
                SELECT fecha, valor FROM lecturas
                WHERE sensor = ? ORDER BY id DESC LIMIT ?
                """,
                (sensor, limite),
            ).fetchall()
        return [dict(fila) for fila in reversed(filas)]

    def ultimos_eventos(self) -> list[dict]:
        with self.conexion() as db:
            filas = db.execute(
                """
                SELECT * FROM eventos
                ORDER BY CASE
                    WHEN tipo IN ('Alerta', 'Alerta crítica') AND revisada = 0 THEN 0
                    ELSE 1
                END, id DESC
                LIMIT 40
                """
            ).fetchall()
        return [dict(fila) for fila in filas]

    def cargar_perfil(self):
        with self.conexion() as db:
            fila = db.execute(
                "SELECT nombre, rangos FROM perfil_cultivo WHERE id = 1"
            ).fetchone()

        if fila is None:
            return None

        return fila["nombre"], {
            nombre: RangosSensor(*valores)
            for nombre, valores in json.loads(fila["rangos"]).items()
        }

    def guardar_perfil(self, nombre: str, rangos: dict[str, RangosSensor]) -> None:
        datos = json.dumps({equipo: astuple(rango) for equipo, rango in rangos.items()})
        with self.conexion() as db:
            db.execute(
                """
                INSERT INTO perfil_cultivo VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    nombre = excluded.nombre,
                    rangos = excluded.rangos
                """,
                (nombre, datos),
            )

    def parte_24_horas(self, ahora: datetime | None = None) -> dict:
        ahora = ahora or datetime.now()
        desde = (ahora - timedelta(hours=24)).isoformat(timespec="seconds")
        hasta = ahora.isoformat(timespec="seconds")

        with self.conexion() as db:
            cobertura = db.execute(
                """
                SELECT MIN(fecha) AS primera, MAX(fecha) AS ultima
                FROM lecturas WHERE fecha BETWEEN ? AND ?
                """,
                (desde, hasta),
            ).fetchone()

            minima = db.execute(
                """
                SELECT fecha, valor FROM lecturas
                WHERE sensor = ? AND fecha BETWEEN ? AND ?
                ORDER BY valor, fecha, id LIMIT 1
                """,
                (SensorTemperatura.nombre, desde, hasta),
            ).fetchone()

            conteos = db.execute(
                """
                SELECT
                    COUNT(CASE WHEN tipo = 'Alerta crítica' THEN 1 END) AS criticas,
                    COUNT(CASE WHEN tipo = 'Alerta crítica' AND revisada = 0 THEN 1 END)
                        AS criticas_pendientes,
                    COUNT(CASE WHEN tipo = 'Riego manual' AND mensaje LIKE
                        'Inicio de riego manual durante %' THEN 1 END) AS riegos
                FROM eventos WHERE fecha BETWEEN ? AND ?
                """,
                (desde, hasta),
            ).fetchone()

            ultimo = db.execute(
                """
                SELECT id, fecha, sistema, tipo, mensaje FROM eventos
                WHERE tipo IN ('Alerta', 'Alerta crítica') AND fecha BETWEEN ? AND ?
                ORDER BY fecha DESC, id DESC LIMIT 1
                """,
                (desde, hasta),
            ).fetchone()

        return {
            **dict(cobertura),
            **dict(conteos),
            "temperatura_minima": dict(minima) if minima else None,
            "ultimo_incidente": dict(ultimo) if ultimo else None,
        }

    def datos_incidente(self, identificador: int, sensor: Sensor) -> tuple:
        with self.conexion() as db:
            evento = db.execute(
                "SELECT * FROM eventos WHERE id = ? AND tipo IN ('Alerta', 'Alerta crítica')",
                (identificador,),
            ).fetchone()
            if evento is None:
                raise ValueError("Selecciona una alerta disponible.")

            inicio = datetime.fromisoformat(evento["fecha"])
            desde = (inicio - timedelta(seconds=30)).isoformat(timespec="seconds")
            ahora = datetime.now()
            if evento["resuelta_en"]:
                fin = datetime.fromisoformat(evento["resuelta_en"])
            else:
                fin = inicio if evento["resuelta"] else ahora
            hasta = min(fin + timedelta(seconds=30), ahora).isoformat(timespec="seconds")

            lecturas = db.execute(
                """
                WITH puntos AS (
                    SELECT fecha, valor, ROW_NUMBER() OVER (ORDER BY fecha, id) AS numero,
                           COUNT(*) OVER () AS total
                    FROM lecturas WHERE sensor = ? AND fecha BETWEEN ? AND ?
                )
                SELECT fecha, valor FROM puntos
                WHERE numero = 1 OR numero = total
                   OR numero % MAX(1, (total + 499) / 500) = 0
                   OR fecha = ? OR fecha = ?
                ORDER BY numero
                """,
                (sensor.nombre, desde, hasta, evento["fecha"], evento["resuelta_en"]),
            ).fetchall()

            acciones = db.execute(
                """
                SELECT fecha, mensaje FROM eventos
                WHERE sistema = ? AND tipo IN ('Equipo', 'Riego manual')
                  AND fecha BETWEEN ? AND ?
                ORDER BY fecha, id
                """,
                (evento["sistema"], desde, hasta),
            ).fetchall()

        return dict(evento), [dict(fila) for fila in lecturas], [dict(fila) for fila in acciones]

    def revisar_alerta(self, identificador: int) -> bool:
        with self.conexion() as db:
            resultado = db.execute(
                """
                UPDATE eventos SET revisada = 1
                WHERE id = ? AND tipo IN ('Alerta', 'Alerta crítica') AND revisada = 0
                """,
                (identificador,),
            )
            return resultado.rowcount == 1


PERFILES_CULTIVO = {
    "General": {
        "Climatización": SensorTemperatura.rangos,
        "Riego": SensorHumedad.rangos,
        "Iluminación": SensorLuz.rangos,
    },
    "Tomate (demo)": {
        "Climatización": RangosSensor(25, 21, 29, 13, 36, 5, 43),
        "Riego": RangosSensor(60, 48, 72, 28, 87, 0, 100),
        "Iluminación": RangosSensor(10000, 6000, 14000, 2800, 20000, 0, 25000),
    },
    "Lechuga (demo)": {
        "Climatización": RangosSensor(19, 16, 23, 9, 30, 5, 43),
        "Riego": RangosSensor(65, 50, 75, 30, 90, 0, 100),
        "Iluminación": RangosSensor(7500, 4500, 11000, 2300, 15500, 0, 25000),
    },
}


class Invernadero:
    def __init__(self, base_datos: BaseDatos):
        self.base_datos = base_datos
        self.temperatura = SensorTemperatura(24)
        self.humedad = SensorHumedad(52)
        self.luz = SensorLuz(8500)
        self.sistemas = {
            "Climatización": SistemaAutomatico(
                "Climatización", self.temperatura, 30, 26, True
            ),
            "Riego": SistemaAutomatico("Riego", self.humedad, 35, 55, False),
            "Iluminación": SistemaAutomatico("Iluminación", self.luz, 3000, 5000, False),
        }

        self.perfil = "General"
        self._riego_hasta = None
        self._pasos_descenso = 0

        guardado = base_datos.cargar_perfil()
        if guardado is not None:
            self._asignar_perfil(*guardado)

        for fila in base_datos.leer_configuracion():
            sistema = self.sistemas[fila["sistema"]]
            sistema.configurar(
                fila["encendido"],
                fila["apagado"],
                Horario(fila["desde"], fila["hasta"]),
            )

    def _asignar_perfil(self, nombre: str, rangos: dict[str, RangosSensor]) -> None:
        self.perfil = nombre
        for equipo, rango in rangos.items():
            self.sistemas[equipo].sensor.rangos = rango

    def guardar_perfil(self, nombre: str, rangos: dict[str, RangosSensor]) -> None:
        for rango in rangos.values():
            valores = (
                rango.escala_min,
                rango.critico_min,
                rango.ideal_min,
                rango.optimo,
                rango.ideal_max,
                rango.critico_max,
                rango.escala_max,
            )
            if not all(math.isfinite(valor) for valor in valores) or any(
                bajo >= alto for bajo, alto in zip(valores, valores[1:])
            ):
                raise ValueError(
                    "Ordena los valores de menor a mayor: riesgo bajo, óptimo mínimo, "
                    "objetivo, óptimo máximo y riesgo alto, dentro de la escala."
                )

        self.base_datos.guardar_perfil(nombre, rangos)
        self._asignar_perfil(nombre, rangos)
        self.ciclo(medir=False)

    def iniciar_riego_manual(self, segundos: int) -> None:
        if segundos not in (10, 20, 30):
            raise ValueError("Elige 10, 20 o 30 segundos.")
        if self._riego_hasta is not None:
            raise ValueError("El riego manual ya está en marcha.")
        if self.humedad.valor >= self.humedad.rangos.ideal_max:
            raise ValueError("La humedad ya está en el límite superior del rango óptimo.")

        self._riego_hasta = monotonic() + segundos
        self.ciclo(
            medir=False,
            cambios_extra=[
                ("Riego", "Riego manual", f"Inicio de riego manual durante {segundos} s")
            ],
        )

    def detener_riego_manual(self) -> None:
        if self._riego_hasta is None:
            return

        self._riego_hasta = None
        self.ciclo(
            medir=False,
            cambios_extra=[
                ("Riego", "Riego manual", "Riego manual cancelado por el usuario")
            ],
        )

    @property
    def segundos_riego(self) -> int:
        if self._riego_hasta is None:
            return 0
        return max(0, math.ceil(self._riego_hasta - monotonic()))

    def simular_descenso_humedad(self) -> None:
        self.humedad.fijar(46)
        self._pasos_descenso = 4
        self.ciclo(medir=False)

    def ciclo(self, medir: bool = True, cambios_extra: list | None = None) -> None:
        momento = datetime.now()
        sistemas = list(self.sistemas.values())
        cambios = list(cambios_extra or [])

        for sistema in sistemas:
            sensor = sistema.sensor
            if medir:
                if sensor is self.humedad and self._pasos_descenso and not sistema.activo:
                    sensor.fijar(sensor.valor - 3)
                    self._pasos_descenso -= 1
                else:
                    sensor.medir(sistema.activo)
                    if sensor is self.humedad:
                        self._pasos_descenso = 0

            manual = sensor is self.humedad and self._riego_hasta is not None
            if manual:
                causa = None
                if sensor.valor >= sensor.rangos.ideal_max:
                    causa = "límite superior de humedad alcanzado"
                elif self.segundos_riego == 0:
                    causa = "tiempo completado"

                if causa:
                    self._riego_hasta = None
                    manual = False
                    cambios.append(("Riego", "Riego manual", f"Fin del riego manual: {causa}"))

            nuevo_estado = sistema.evaluar(momento.time(), manual=manual)
            if nuevo_estado is not None:
                mensaje = "Equipo encendido" if nuevo_estado else "Equipo apagado"
                cambios.append((sistema.nombre, "Equipo", mensaje))

        self.base_datos.registrar_ciclo(momento, sistemas, cambios)

    def simular_calor(self) -> None:
        self.temperatura.fijar(36)
        self.ciclo(medir=False)

    def simular_frio(self) -> None:
        self.temperatura.fijar(6)
        self.ciclo(medir=False)

    def simular_suelo_seco(self) -> None:
        self._pasos_descenso = 0
        self.humedad.fijar(23)
        self.ciclo(medir=False)

    def simular_poca_luz(self) -> None:
        self.luz.cambiar_luz_exterior(2200)
        self.luz.fijar(2200)
        self.ciclo(medir=False)

    def recuperar_luz_natural(self) -> None:
        self.luz.cambiar_luz_exterior(8500)
        self.luz.fijar(8500)
        self.ciclo(medir=False)


def tendencia_humedad(lecturas: list[dict], sistema: SistemaAutomatico) -> str:
    valores = [fila["valor"] for fila in lecturas[-4:]]
    if len(valores) < 4 or sistema.activo:
        return ""

    anterior, _, _, actual = valores
    limite = max(sistema.encendido, sistema.sensor.rangos.critico_min)
    descenso = (anterior - actual) / 3

    if (
        all(a > b for a, b in zip(valores, valores[1:]))
        and descenso >= 0.25
        and actual > limite >= actual - 3 * descenso
    ):
        return (
            f"La humedad baja y se acerca al umbral de {limite:g} %. "
            "Revisa las próximas lecturas y el horario de riego."
        )

    return ""