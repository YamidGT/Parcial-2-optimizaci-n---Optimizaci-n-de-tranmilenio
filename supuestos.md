# Supuestos del modelo (Escenario 1: TransMilenio, corredor NQS con lluvia)

Cada fila dice de dónde sale el valor o por qué se asume. Estado de los parámetros sin dato directo (revisión del 1 de diciembre de 2026): **Respaldado** = hay fuente que sostiene el valor; **PROVISIONAL** = no hay dato público y el valor se justifica por cálculo o por práctica estándar, por eso se somete a sensibilidad en la sección 15 del notebook. Un dato sin explicación cuenta como error de modelado.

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
| O3 | **PROVISIONAL (sin dato público).** Tiempo de parada τ = 0,5 min y regulación en terminal de 5 min. | No hay medición publicada del tiempo de parada de los buses troncales. El único dato cercano es el tiempo de ingreso a la estación (72 s, estudio de la Personería citado por El Espectador), que mide otra cosa. El pago es previo al abordaje, lo que acorta la parada. Se usa un valor típico de BRT y la sección 15 del notebook prueba 20 y 40 s. |
| O4 | **PROVISIONAL (sin dato público).** Costo por bus-hora c = 550.000 COP, sin combustible. | A los concesionarios se les paga por kilómetro (pago fijo + por vehículo + por km recorrido; La Silla Vacía, prepliegos de licitación), pero las tarifas de remuneración no son públicas. Cadena de cálculo: costo técnico ≈ 2 × tarifa (el Distrito subsidia ~50 %) ≈ 7.100 COP/pax × IPK troncal ≈ 4,5 pax/km (Informe #99) × 25 km/h ≈ 800.000 COP/h; menos ~30 % de combustible (supuesto). La sección 15 prueba 400.000 y 800.000. |
| O5 | **Respaldado (valor conservador).** Valor del tiempo v = 9.600 COP/h. | Salario mínimo 2026 de $1.750.905, vigente por el Decreto 0159 de 2026 (transitorio, tras la suspensión del Decreto 1469 de 2025; el pleito en el Consejo de Estado sigue abierto). Jornada máxima de 42 h desde el 15 de julio de 2026 (Ley 2101 de 2021): 42 × 52 / 12 ≈ 182 h al mes. En la literatura de Bogotá: $109 por minuto de espera en TransMilenio (tesis Uniandes, 2017, ≈ 6.500 COP/h de 2017) y US$0,14 por minuto en vehículo (Gutiérrez-Torres y Cantillo-Maza, DYNA, 2014). El valor usado está en el rango bajo. La frontera de Pareto muestra que la decisión solo cambia si v supera ~37.000 COP/h; la sección 15 prueba 6.500, 20.000 y 40.000. |
| O6 | Flota disponible N = 414 buses en la NQS. | 2.203 buses troncales × 18,8 % (participación de la NQS en las salidas troncales de día hábil, calculada en `nqs_modelo.participacion_nqs`). El modelo base usa 168, así que el supuesto no es crítico. |
| O8 | **PROVISIONAL (supuesto de modelado).** Disuasión del modelo gravitacional β = 0,10 por km. | No hay una cifra oficial de distancia media por viaje en las troncales. Con β = 0,10 la distancia media es de ~9 km en un eje de 21,6 km. La sección 15 prueba 0,05 y 0,20. |
| O7 | Tarifa $3.550 (no se optimiza). | Decreto 007 de 2026. Fijada por decreto. |
| O9 | **Respaldado (valor conservador).** Hacinamiento (Bloque B y simulación): el tiempo en vehículo se pondera por 1 + κ·ρ², con ρ = ocupación del tramo crítico y κ = 1 (a bus lleno el tiempo vale el doble). | Wardman y Whelan (2011), *Transport Reviews* 31(3), 379–398, meta-análisis de 135 valoraciones: viajar de pie vale en promedio 2,35 veces el tiempo normal; sentado con 60–100 % de ocupación, 1,15 veces. En un bus troncal lleno la mayoría va de pie, lo que sugiere κ ≈ 1,35: κ = 1 subestima un poco el hacinamiento. Sin este término (κ = 0), la capacidad fija todas las frecuencias y el Bloque B no decide nada. La sección 15 prueba 0,5, 1,35 y 2. |

## Estrés (lluvia)
| # | Supuesto | Justificación / fuente |
|---|---|---|
| E1 | Lluvia: tiempos de recorrido +20 % y +40 %. | Niveles indicados en el PDF del parcial. |
| E2 | Estación cerrada: una estación de alta demanda (Ricaurte o Paloquemao). | SENA ya es el cierre real de la base; el estrés cierra otra para ver cambios en la decisión. |
| E3 | **Razonable.** Con una estación cerrada, sus viajes se reparten mitad y mitad entre la estación anterior y la siguiente. La caminata se cuenta a 4,5 km/h (1,25 m/s) sobre la distancia media a esas vecinas. Los buses pasan sin parar. | Las mediciones de velocidad peatonal van de ~1,0 a 1,5 m/s según el lugar y el grupo (tesis PUCP; estudio de Tunja en Tecnura). Solo afecta el costo de los cierres, no las decisiones. No se modela el transbordo con otras troncales (en Ricaurte, con Américas), así que el impacto del cierre de Ricaurte queda subestimado. |

## Simulación (secciones 12 y 13)
| # | Supuesto | Justificación / fuente |
|---|---|---|
| M1 | Simulación de paso fijo (15 s). Los pasajeros llegan de forma continua según la matriz OD y hacen fila por destino. Suben al primer bus que pare en su destino (primero en llegar, primero en subir) hasta llenar la capacidad Q. Tiempo de parada fijo τ. | Simplificación estándar de corredor BRT. No modela la elección del pasajero entre corriente y expreso ni los tiempos de parada que crecen con el número de pasajeros. |
| M2 | Para comparar días se usa el plan de día hábil de cada franja (Bloque A) en todos los tipos de día. | Los fines de semana TransMilenio reduce el servicio, así que la simulación es optimista para sábado y domingo. Se complementa con el costo de operación por pasajero. |
| M3 | Con lluvia y "misma flota", el intervalo entre buses se alarga en la misma proporción que el ciclo del servicio. | Con flota fija, un ciclo más largo implica menos buses por hora. |

## Fuera de alcance (según el PDF)
Combustible y densidad poblacional no se modelan.


## Fuentes de la revisión de parámetros
- Decreto 0159 de 2026 (salario mínimo transitorio): https://allabogados.com/noticias/decreto-0159-de-2026-salario-minimo-2026/
- Jornada de 42 horas desde julio de 2026 (Ley 2101 de 2021): https://www.bloomberglinea.com/latinoamerica/colombia/a-quienes-si-y-a-quienes-no-les-aplica-la-reduccion-de-la-jornada-laboral-desde-hoy-en-colombia/
- Sandoval López, V. (2017). Análisis del valor subjetivo del tiempo por uso del transporte público en Bogotá. Universidad de los Andes: https://kujane.minciencias.gov.co/Record/UNIANDES2_6029ebb9f39075a22fd341d40dbeee5c/Description
- Gutiérrez-Torres, M. y Cantillo-Maza, V. (2014). Estimación clásica y bayesiana del valor subjetivo del tiempo. DYNA: https://revistas.unal.edu.co/index.php/dyna/article/view/40863
- Wardman, M. y Whelan, G. (2011). Twenty years of rail crowding valuation studies. Transport Reviews 31(3), 379–398: https://ideas.repec.org/a/taf/transr/v31y2011i3p379-398.html
- Esquema de remuneración por kilómetro: https://www.lasillavacia.com/silla-nacional/bogota/traiga-o-no-mas-buses-limpios-penalosa-mantendra-su-modelo-en-transmilenio/
- Tiempo de ingreso a estaciones (Personería, vía El Espectador): https://www.elespectador.com/bogota/el-73-de-pasajeros-no-deja-salir-primero-y-otras-reveladoras-cifras-de-transmilenio/
- Velocidades peatonales medidas (tesis PUCP): https://tesis.pucp.edu.pe/bitstreams/6320a5fb-dcae-4187-8db4-ea91493c3b4c/download
