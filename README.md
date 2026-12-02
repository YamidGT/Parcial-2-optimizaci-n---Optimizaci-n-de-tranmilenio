# Parcial 2 – Optimización del corredor NQS de TransMilenio con lluvia

Parcial 2 aplicado de Optimización (Universidad Nacional de Colombia, 2026), Escenario 1. ¿Qué servicios (corriente y expresos) operar en la troncal NQS (líneas E y G), con qué paradas y frecuencias, para minimizar el costo de operación más el tiempo de los usuarios en la hora pico? ¿Y cómo cambia esa decisión con lluvia, con una estación cerrada, según la franja pico (06–08, 12–14, 18–20) y según el día de la semana?

## Modelos
| Bloque | Modelo | Herramienta |
|---|---|---|
| A | MILP de selección de servicios, paradas y frecuencias; ruta más corta con Dijkstra y A\* | PuLP + HiGHS |
| B | Frecuencia óptima no lineal con espera y hacinamiento; KKT y Hessiana (convexidad) | KKT a mano, `scipy.optimize.minimize` (SLSQP), descenso de gradiente y Newton |
| C | Simulated Annealing contra el MILP exacto; frontera de Pareto por ε-restricción | Python + PuLP |
| Sensibilidad | Lluvia +20 % y +40 %, estación cerrada (Ricaurte, Paloquemao), Pareto con lluvia | – |
| Franjas y días | Franjas pico 06–08, 12–14 y 18–20; mejor día de la semana por ruta y franja | Simulación de eventos discretos |
| Simulación visual | Animación de los buses y las filas en el corredor, seco vs lluvia | matplotlib (animación en el notebook) |
| Estación cerrada | Dos casos: sin SENA (actual) y con SENA reabierta | – |
| Parámetros | Sensibilidad de los parámetros sin dato público (c, τ, β) y de v y κ | – |

## Estructura
- `preparar_datos.py`: arma la red NQS (27 estaciones) y la demanda a partir de los datos abiertos.
- `nqs_modelo.py`: todos los modelos (matriz OD por franja, MILP, Dijkstra/A\*, KKT, SA, Pareto, sensibilidad, demanda por día, simulación y animación).
- `parcial2_nqs.ipynb`: notebook que corre de principio a fin, con la formulación de cada bloque.
- `supuestos.md`: supuestos con su justificación y fuente. **Respaldado** = hay fuente; **PROVISIONAL** = sin dato público, sometido a sensibilidad (sección 15 del notebook).
- `datos/`: datos abiertos descargados (estaciones, trazados, rutas, salidas por estación, flota, informe de oferta y demanda), más la red procesada.
- `documento/`: informe del parcial (`Informe_Parcial2_NQS.docx`, 10 páginas más anexos, organizado por las unidades del curso), resumen del proyecto y avance del Bloque A.

## Cómo ejecutar
**En Google Colab:** abrir [el notebook en Colab](https://colab.research.google.com/github/YamidGT/Parcial-2-optimizaci-n---Optimizaci-n-de-tranmilenio/blob/main/parcial2_nqs.ipynb) y usar *Entorno de ejecución → Ejecutar todo*. La primera celda de código clona este repositorio, instala las dependencias y prepara los datos. Para solo ver los resultados no hace falta ejecutar: el notebook está guardado con sus salidas.

**En local:**
```bash
pip install "pulp>=4.1" highspy numpy scipy pandas matplotlib networkx jupyter
python preparar_datos.py
jupyter nbconvert --to notebook --execute --inplace parcial2_nqs.ipynb
```
Probado con Python 3.13, PuLP 4.1 con el solver HiGHS (paquete highspy), NumPy 2.5, SciPy 1.18, pandas 3.0, matplotlib 3.10 y networkx 3.7. La ejecución en modo completo tarda unos 20 minutos, sobre todo por las ~45 resoluciones del MILP. Con `MODO_RAPIDO = True` (al inicio del notebook) tarda unos 8–10 minutos.

## Fuentes de datos
- Portal de Datos Abiertos de Bogotá: salidas del sistema troncal por franja horaria, flota vinculada.
- Portal de datos abiertos de TransMilenio: estaciones troncales, trazados troncales, servicios.
- TRANSMILENIO S.A., Estadísticas de oferta y demanda del SITP, trimestre II de 2026 (Informe #99).
- Decreto 007 de 2026 (tarifa).
