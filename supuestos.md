# Supuestos del modelo (Escenario 1: TransMilenio, corredor NQS con lluvia)

Cada fila dice de dónde sale el valor o por qué se asume. Las filas marcadas **POR CONFIRMAR** son parámetros sin dato: el grupo debe fijar el valor y escribir la justificación antes de entregar (un dato sin explicación cuenta como error de modelado).

## Alcance y red
| # | Supuesto | Justificación / fuente |
|---|---|---|
| S1 | La red es un corredor lineal de 27 estaciones: La Castellana → Ricaurte (zona E, 11) y Comuneros → San Mateo (zona G, 16). Longitud del eje: 21,6 km. | PDF del parcial pide las líneas E y G. Orden norte→sur por coordenadas de `estaciones_troncales.geojson`. |
| S2 | Tygua–San José y Guatoque–Veraguas quedan fuera del eje. | Están en el ramal de la Carrera 10 (trazado TZ007), no sobre la NQS. Verificar en el mapa oficial vigente. |
| S3 | Dos casos para la estación temporalmente cerrada de la NQS (SENA). **Caso actual (por defecto):** SENA excluida. **Caso con SENA:** se agrega entre Santa Isabel y Calle 30 Sur con sus coordenadas oficiales; su demanda en cada intervalo de 15 min es su participación histórica en la zona (SENA / (SENA + Santa Isabel + Calle 30 Sur), día hábil de noviembre de 2023, ~12,7 %), y esa cantidad se descuenta de las dos vecinas. | SENA figura cerrada en el Informe #99 y no aparece en las salidas de noviembre de 2024; sí aparece en noviembre de 2023 (`datos/salidas/salidas_troncal_nov2023.csv`). Se supone que sus usuarios se fueron a las vecinas mientras estuvo cerrada y volverían al reabrir. Es la única estación cerrada sobre la NQS; las demás del informe están en otras troncales. |
| S4 | "Ampliación San Mateo" (57503) se suma a San Mateo (07503). | Es la misma terminal ampliada. Se suman sus salidas. |
| S5 | Distancia entre estaciones = distancia haversine entre coordenadas. | Aproxima el trazado; el error es pequeño en tramos casi rectos. |

## Demanda
| # | Supuesto | Justificación / fuente |
|---|---|---|
| D1 | Demanda por estación = salidas promedio de día hábil por intervalo de 15 min (noviembre de 2024). | `salidas_troncal_nov2024.csv`. Es el dato oficial más cercano a afluencia. Es de hace dos años; se declara. |
| D2 | Día hábil: se excluyen sábados, domingos y los festivos del 4 y 11 de noviembre de 2024 (19 días). | Calendario de festivos de Colombia. |
| D3 | Franjas pico: mañana 06–08, mediodía 12–14 y tarde 18–20. Para cada franja, la matriz origen-destino es un promedio por hora. Destinos = salidas por hora en la franja. Orígenes = salidas por hora en la franja espejo (mañana ↔ tarde, por la simetría del viaje de ida y regreso; el mediodía es su propio espejo). Distribución gravitacional doblemente acotada (Furness). Los bloques A, B y C usan la franja de la mañana. | Franjas definidas por el grupo como las de mayor congestión. Las salidas muestran dirección: en la mañana hacia el norte y el centro, en la tarde hacia el sur. |
| D4 | Tipos de día: noviembre de 2024 empieza en viernes. Se promedian las salidas de cada día de la semana; los festivos (4 y 11, ambos lunes) van aparte. Muestra: 2 lunes, 4 martes, 4 miércoles, 4 jueves, 5 viernes, 5 sábados, 4 domingos y 2 festivos. | Lunes y festivos tienen pocos días; sus resultados son menos robustos. |

## Operación y costos (sin combustible, según el PDF)
| # | Supuesto | Justificación / fuente |
|---|---|---|
| O1 | Velocidad comercial base 25 km/h. Rango de prueba 21 a 27 km/h. | 25,2 km/h en 2024 (22,2 en pico); 21 km/h en 2023. Fuentes con metodologías distintas. |
| O2 | Capacidad del bus: articulado 160, biarticulado 250 pasajeros. En el modelo, Q = 220. | Cifras oficiales de TransMilenio. Q es el promedio ponderado de la flota troncal: 1.320 biarticulados y 610 articulados (Informe #99). |
| O3 | **PROVISIONAL.** Tiempo de parada τ = 0,5 min; regulación en terminal = 5 min. | Valor típico de BRT entre 20 y 40 s; falta una referencia. |
| O4 | **PROVISIONAL.** Costo por bus-hora c = 550.000 COP, sin combustible. | Cadena: costo técnico ≈ 2 × tarifa (el Distrito subsidia ~50 %) ≈ 7.100 COP/pax × IPK troncal ≈ 4,5 pax/km (Informe #99) × 25 km/h ≈ 800.000 COP/h; menos ~30 % de combustible (supuesto). Probar un rango de 400.000 a 800.000. |
| O5 | **PROVISIONAL.** Valor del tiempo v = 9.600 COP/h. | Salario mínimo 2026 de $1.750.905 (Decreto 1469 de 2025) / ~182 h al mes con jornada de 42 h. Verificar si el Decreto 0159 de 2026 cambió el monto. |
| O6 | Flota disponible N = 414 buses en la NQS. | 2.203 buses troncales × 18,8 % (participación de la NQS en las salidas troncales de día hábil, calculada en `nqs_modelo.participacion_nqs`). El modelo base usa 168, así que el supuesto no es crítico. |
| O8 | **PROVISIONAL.** Disuasión del modelo gravitacional β = 0,10 por km. | Da una distancia media de viaje de 9,2 km en un eje de 21,6 km. Probar 0,05 y 0,20. |
| O7 | Tarifa $3.550 (no se optimiza). | Decreto 007 de 2026. Fijada por decreto. |
| O9 | **PROVISIONAL.** Hacinamiento (Bloque B): el tiempo en vehículo se pondera por 1 + κ·ρ², con ρ = ocupación del tramo crítico y κ = 1 (a bus lleno el tiempo vale el doble). | La literatura de valoración del hacinamiento reporta multiplicadores de 1,5 a 2 para viajar de pie en alta densidad (ej. Wardman y Whelan, 2011). Falta verificar la cita y probar κ = 0,5 y 1,5. Sin este término (κ = 0), la capacidad fija todas las frecuencias y el Bloque B no decide nada. |

## Estrés (lluvia)
| # | Supuesto | Justificación / fuente |
|---|---|---|
| E1 | Lluvia: tiempos de recorrido +20 % y +40 %. | Niveles indicados en el PDF del parcial. |
| E2 | Estación cerrada: una estación de alta demanda (Ricaurte o Paloquemao). | SENA ya es el cierre real de la base; el estrés cierra otra para ver cambios en la decisión. |
| E3 | **PROVISIONAL.** Con una estación cerrada, sus viajes se reparten mitad y mitad entre la estación anterior y la siguiente. La caminata se cuenta a 4,5 km/h sobre la distancia media a esas vecinas. Los buses pasan sin parar. | Velocidad típica de caminata urbana. No se modela el transbordo con otras troncales (en Ricaurte, con Américas), así que el impacto del cierre de Ricaurte queda subestimado. |

## Simulación (secciones 12 y 13)
| # | Supuesto | Justificación / fuente |
|---|---|---|
| M1 | Simulación de paso fijo (15 s). Los pasajeros llegan de forma continua según la matriz OD y hacen fila por destino. Suben al primer bus que pare en su destino (primero en llegar, primero en subir) hasta llenar la capacidad Q. Tiempo de parada fijo τ. | Simplificación estándar de corredor BRT. No modela la elección del pasajero entre corriente y expreso ni los tiempos de parada que crecen con el número de pasajeros. |
| M2 | Para comparar días se usa el plan de día hábil de cada franja (Bloque A) en todos los tipos de día. | Los fines de semana TransMilenio reduce el servicio, así que la simulación es optimista para sábado y domingo. Se complementa con el costo de operación por pasajero. |
| M3 | Con lluvia y "misma flota", el intervalo entre buses se alarga en la misma proporción que el ciclo del servicio. | Con flota fija, un ciclo más largo implica menos buses por hora. |

## Fuera de alcance (según el PDF)
Combustible y densidad poblacional no se modelan.
