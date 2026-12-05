from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path
import math
import random
import sqlite3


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
    minimo = -10.0
    maximo = 60.0

    def variacion(self, equipo_activo: bool) -> float:
        if equipo_activo:
            return -1.6
        return (24 - self._valor) * 0.12 + random.uniform(-0.15, 0.15)


class SensorHumedad(Sensor):
    nombre = "Humedad del suelo"
    unidad = "%"

    def variacion(self, equipo_activo: bool) -> float:
        if equipo_activo:
            return 5.0
        return -random.uniform(0.1, 0.4)


class SensorLuz(Sensor):
    nombre = "Luz"
    unidad = "lx"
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

    def evaluar(self, momento: time) -> bool | None:
        anterior = self._activo
        valor = self.sensor.valor

        if not self.horario.permite(momento):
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

                CREATE TABLE IF NOT EXISTS eventos (
                    id INTEGER PRIMARY KEY,
                    fecha TEXT NOT NULL,
                    sistema TEXT NOT NULL,
                    tipo TEXT NOT NULL,
                    mensaje TEXT NOT NULL,
                    revisada INTEGER NOT NULL DEFAULT 0,
                    resuelta INTEGER NOT NULL DEFAULT 0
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
        cambios: list[tuple[str, str]],
    ) -> None:
        fecha = momento.isoformat(timespec="seconds")
        with self.conexion() as db:
            db.executemany(
                "INSERT INTO lecturas (fecha, sensor, valor) VALUES (?, ?, ?)",
                [(fecha, s.sensor.nombre, s.sensor.valor) for s in sistemas],
            )
            db.executemany(
                """
                INSERT INTO eventos (fecha, sistema, tipo, mensaje)
                VALUES (?, ?, 'Equipo', ?)
                """,
                [(fecha, nombre, mensaje) for nombre, mensaje in cambios],
            )

            alertas_abiertas = {
                fila["sistema"]
                for fila in db.execute(
                    "SELECT sistema FROM eventos WHERE tipo = 'Alerta' AND resuelta = 0"
                )
            }

            for sistema in sistemas:
                sensor = sistema.sensor
                if sistema.requiere_alerta():
                    if sistema.nombre not in alertas_abiertas:
                        db.execute(
                            """
                            INSERT INTO eventos (fecha, sistema, tipo, mensaje)
                            VALUES (?, ?, 'Alerta', ?)
                            """,
                            (
                                fecha,
                                sistema.nombre,
                                f"{sensor.nombre} fuera del umbral: "
                                f"{sensor.valor:g} {sensor.unidad}",
                            ),
                        )
                elif sistema.nombre in alertas_abiertas:
                    db.execute(
                        """
                        UPDATE eventos SET resuelta = 1
                        WHERE tipo = 'Alerta' AND sistema = ? AND resuelta = 0
                        """,
                        (sistema.nombre,),
                    )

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
                ORDER BY CASE WHEN tipo = 'Alerta' AND revisada = 0 THEN 0 ELSE 1 END,
                         id DESC
                LIMIT 40
                """
            ).fetchall()
        return [dict(fila) for fila in filas]

    def revisar_alerta(self, identificador: int) -> bool:
        with self.conexion() as db:
            resultado = db.execute(
                """
                UPDATE eventos SET revisada = 1
                WHERE id = ? AND tipo = 'Alerta' AND revisada = 0
                """,
                (identificador,),
            )
            return resultado.rowcount == 1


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

        for fila in base_datos.leer_configuracion():
            sistema = self.sistemas[fila["sistema"]]
            sistema.configurar(
                fila["encendido"],
                fila["apagado"],
                Horario(fila["desde"], fila["hasta"]),
            )

    def ciclo(self, medir: bool = True) -> None:
        momento = datetime.now()
        sistemas = list(self.sistemas.values())
        cambios = []

        for sistema in sistemas:
            if medir:
                sistema.sensor.medir(sistema.activo)

            nuevo_estado = sistema.evaluar(momento.time())
            if nuevo_estado is not None:
                mensaje = "Equipo encendido" if nuevo_estado else "Equipo apagado"
                cambios.append((sistema.nombre, mensaje))

        self.base_datos.registrar_ciclo(momento, sistemas, cambios)

    def simular_calor(self) -> None:
        self.temperatura.fijar(36)
        self.ciclo(medir=False)

    def simular_suelo_seco(self) -> None:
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