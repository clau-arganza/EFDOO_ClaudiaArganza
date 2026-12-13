# Invernadero inteligente

Aplicación web en Python para simular y controlar la temperatura, la humedad del suelo y la iluminación de un invernadero. La interfaz está hecha con NiceGUI y SQLite guarda el historial y la configuración.

## Cómo ejecutar el proyecto

Se necesita **Python 3.13**. La primera ejecución requiere conexión a internet si todavía hay que instalar NiceGUI.

1. Abre la carpeta del proyecto en Visual Studio Code.
2. Abre `app.py` y pulsa **▶ Run Python File**.
3. Si faltan dependencias, el programa prepara el entorno `.venv` e instala las que figuran en `requirements.txt`. Cuando termine, iniciará la aplicación y abrirá la web en el navegador.

Si la pestaña no se abre automáticamente, entra en [el panel del invernadero](http://127.0.0.1:8080).

### Ejecutar desde la terminal

Desde la carpeta del proyecto, en **macOS o Linux**:

```bash
python3.13 app.py
```

En **Windows**:

```powershell
py -3.13 app.py
```

Deja la terminal abierta mientras uses la web. Para detener la aplicación, pulsa **Control + C**. El archivo `invernadero.db` se crea automáticamente al arrancar. Si ya existe, se conserva su historial.

## Qué se puede hacer desde el panel

- **Consultar los sensores.** El panel muestra las lecturas cada dos segundos. Al abrir una tarjeta, se ven los valores de la última hora, el mínimo, el máximo y la media. La barra indica el objetivo del perfil y los límites de riesgo. **¿Por qué pasa esto?** explica la lectura y la respuesta del equipo.
- **Ver el estado de la planta.** La planta permanece visible al hacer scroll y cambia de aspecto según el estado más desfavorable de los sensores. Un mensaje identifica el sensor y la lectura que provocan el cambio. El diseño se adapta al ancho de la pantalla y el selector **Vista previa** permite probar tamaños de ordenador, tablet y móvil.
- **Recibir y revisar avisos.** Las alarmas críticas aparecen en el centro de la pantalla. Se registran en el historial y se pueden marcar como revisadas. Si la lectura sale del rango de riesgo, la alarma puede resolverse aunque siga pendiente de revisión.
- **Ajustar un perfil de cultivo.** Los perfiles **General**, **Tomate (demo)** y **Lechuga (demo)** cambian las referencias del panel y los límites de alarma crítica. Sus valores son ilustrativos y editables. Los horarios y umbrales de los equipos se ajustan por separado.
- **Programar los equipos.** La climatización, el riego y la iluminación tienen un umbral de encendido, otro de apagado y una franja horaria. Dos horas iguales permiten funcionamiento durante todo el día. El riego manual admite 10, 20 o 30 segundos y termina al agotarse el tiempo, alcanzar el límite superior de humedad o pulsar **Detener riego**.
- **Consultar el parte de 24 horas.** Muestra la temperatura mínima y su hora, los riegos manuales iniciados, las alertas críticas y las que están pendientes de revisión. Desde el último incidente se puede abrir su gráfica. Si hay menos de 24 horas de datos, el parte indica cuándo se hicieron la primera y la última lectura del periodo.

## Prueba rápida

1. Pulsa **Caída de temperatura** y observa la alarma y el cambio en la planta.
2. Pulsa **Entendido** y abre la tarjeta **Temperatura** para consultar la lectura y el diagnóstico.
3. Abre **Parte de 24 horas** y pulsa **Ver gráfica** para recuperar el incidente.

## Arquitectura

- `app.py` construye la interfaz con NiceGUI y ejecuta la simulación en una tarea asíncrona compartida entre pestañas.
- `invernadero.py` contiene el modelo de sensores, los equipos automáticos, los perfiles y el acceso a SQLite. `Invernadero` coordina cada ciclo y delega las lecturas, las decisiones de encendido y el registro en las clases correspondientes.
- `Sensor` es la clase abstracta. Los tres tipos de sensor heredan de ella e implementan su propia `variacion()`. El controlador usa la misma llamada `medir()` para todos, lo que permite aplicar polimorfismo.
- `SistemaAutomatico` encapsula el estado del equipo y evalúa sus umbrales y su horario. `RangosSensor` define los límites de cada perfil. `BaseDatos` guarda las lecturas y los eventos de cada ciclo en una transacción.

## Diagrama de clases

```mermaid
classDiagram
    class Sensor {
        <<abstract>>
        -float _valor
        +valor
        +fijar(valor)
        +medir(equipo_activo)
        +variacion(equipo_activo)
    }
    class SensorTemperatura {
        +variacion(equipo_activo)
    }
    class SensorHumedad {
        +variacion(equipo_activo)
    }
    class SensorLuz {
        +cambiar_luz_exterior(valor)
        +variacion(equipo_activo)
    }
    class RangosSensor {
        +float optimo
        +float ideal_min
        +float ideal_max
        +float critico_min
        +float critico_max
        +estado(valor)
        +es_critico(valor)
        +posicion(valor)
    }
    class Horario {
        +str desde
        +str hasta
        +permite(momento)
    }
    class SistemaAutomatico {
        -bool _activo
        +activo
        +configurar(encendido, apagado, horario)
        +evaluar(momento, manual)
    }
    class Invernadero {
        +ciclo()
        +guardar_perfil(nombre, rangos)
        +iniciar_riego_manual(segundos)
        +detener_riego_manual()
    }
    class BaseDatos {
        +registrar_ciclo(momento, sistemas, cambios)
        +datos_incidente(identificador, sensor)
        +parte_24_horas()
    }

    Sensor <|-- SensorTemperatura
    Sensor <|-- SensorHumedad
    Sensor <|-- SensorLuz
    Sensor --> "1" RangosSensor
    SistemaAutomatico --> "1" Sensor
    SistemaAutomatico --> "1" Horario
    Invernadero "1" *-- "3" SistemaAutomatico
    Invernadero --> "1" BaseDatos
```
