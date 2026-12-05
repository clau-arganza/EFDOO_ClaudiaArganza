# Invernadero inteligente

Aplicación web en Python para simular el control de temperatura, humedad del
suelo e iluminación de un invernadero. La interfaz está desarrollada con
NiceGUI y la persistencia se realiza mediante SQLite.

## Ejecución en macOS

Se requiere Python 3.10 o posterior. Desde la carpeta del proyecto:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Abre `http://localhost:8080`. La base de datos `invernadero.db` se crea
automáticamente al iniciar la aplicación.

## Funcionamiento

- La simulación actualiza los sensores cada dos segundos. Si un equipo está
  encendido, su efecto se refleja en las siguientes lecturas.
- Cada sistema tiene un umbral de encendido, otro de apagado y una franja
  en la que se permite su funcionamiento. Se admiten franjas que cruzan
  medianoche. Dos horas iguales representan disponibilidad todo el día.
- Una alerta se registra cuando se alcanza el umbral de encendido. Puede
  aparecer fuera del horario permitido del equipo. El usuario puede marcarla
  como revisada. La resolución se registra al salir del umbral de alerta.
- SQLite guarda las lecturas, los cambios de estado de los equipos, las
  alertas y la configuración.
- Los botones de simulación permiten reproducir una ola de calor, suelo seco
  o poca luz durante la presentación.

Los valores iniciales sirven para la simulación y pueden modificarse
desde el panel.

## Arquitectura

`app.py` crea la interfaz y ejecuta la simulación periódica. `invernadero.py`
contiene el modelo y el acceso a SQLite. `Invernadero` coordina cada ciclo
y delega las lecturas en los sensores, las decisiones de encendido en los
sistemas automáticos y el registro en `BaseDatos`.

- **Abstracción.** `Sensor` define la interfaz común para medir y exige
  que sus subclases implementen `variacion()`.
- **Herencia.** Los sensores de temperatura, humedad y luz heredan de
  `Sensor`.
- **Polimorfismo.** Cada sistema utiliza `medir()` con su sensor. La
  implementación de `variacion()` depende del tipo de sensor.
- **Encapsulamiento.** La lectura y el estado del equipo se consultan
  mediante propiedades. Se modifican a través de métodos del modelo.
- **Excepciones.** El panel informa de configuraciones inválidas y errores
  de SQLite. Los registros de un ciclo se escriben en una transacción.

La simulación utiliza una tarea asíncrona que cede el control entre ciclos.
Cada pestaña actualiza su vista a partir del mismo estado, por lo que abrir
otra pestaña no inicia otra simulación.

## Diagrama de clases

```mermaid
classDiagram
    class Sensor {
        <<abstract>>
        +valor
        +medir(equipo_activo)
        +variacion(equipo_activo)
    }
    class SensorTemperatura
    class SensorHumedad
    class SensorLuz
    class Horario {
        +desde
        +hasta
        +permite(momento)
    }
    class SistemaAutomatico {
        +activo
        +configurar(encendido, apagado, horario)
        +evaluar(momento)
    }
    class Invernadero {
        +ciclo()
        +simular_calor()
        +simular_suelo_seco()
        +simular_poca_luz()
    }
    class BaseDatos {
        +registrar_ciclo(momento, sistemas, cambios)
        +guardar_configuracion(sistema)
        +revisar_alerta(identificador)
    }

    Sensor <|-- SensorTemperatura
    Sensor <|-- SensorHumedad
    Sensor <|-- SensorLuz
    Invernadero "1" *-- "3" SistemaAutomatico
    SistemaAutomatico "1" --> "1" Sensor
    SistemaAutomatico "1" *-- "1" Horario
    Invernadero "1" --> "1" BaseDatos
```