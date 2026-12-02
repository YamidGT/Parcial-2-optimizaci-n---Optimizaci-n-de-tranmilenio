"""Modelos del Parcial 2 (Escenario 1: corredor NQS con lluvia).

Bloque A:
  - construir_od(): matriz origen-destino de la hora pico (modelo gravitacional).
  - generar_servicios(): servicios candidatos (corriente + expresos) con frecuencias.
  - resolver_milp(): seleccion de servicios, paradas y frecuencias (PuLP / HiGHS).
  - dijkstra() y a_estrella(): ruta mas corta en la red de servicios.

Todos los parametros estan en PARAMS. Los marcados PROVISIONAL deben quedar
justificados en supuestos.md antes de la entrega.
Requiere haber corrido preparar_datos.py (genera datos/nqs_red.csv).
"""
from __future__ import annotations

import csv
import json
import heapq
import math
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pulp

BASE = Path(__file__).resolve().parent / "datos"

PARAMS = {
    "v_c": 25.0,            # km/h velocidad comercial (O1)
    "tau_min": 0.5,         # min de parada por estacion (O3, PROVISIONAL)
    "layover_min": 5.0,     # min de regulacion en cada terminal (PROVISIONAL)
    "Q": 220,               # pax/bus: promedio ponderado articulados y biarticulados (O2)
    "c_bus_h": 550_000,     # COP por bus-hora sin combustible (O4, PROVISIONAL)
    "v_tiempo_h": 9_600,    # COP por hora de usuario (O5, PROVISIONAL)
    "beta": 0.10,           # 1/km, disuasion del modelo gravitacional (D3, PROVISIONAL)
    "flota_troncal": 2203,  # buses troncales (Informe #99)
    "frecuencias": (6, 10, 15, 20, 30, 40),  # buses/h por servicio
}

DIAS_NO_HABILES = {2, 3, 4, 9, 10, 11, 16, 17, 23, 24, 30}


# ---------------------------------------------------------------- datos
@dataclass
class Red:
    codigos: list[str]
    nombres: list[str]
    km: np.ndarray                 # km acumulado sobre el eje
    salidas_dia: np.ndarray
    demanda_15: dict[str, np.ndarray]   # intervalo -> salidas por estacion

    @property
    def n(self) -> int:
        return len(self.codigos)


SENA = "07009"
VECINAS_SENA = ("07113", "07008")   # Santa Isabel y Calle 30 Sur


def indice(red: Red, codigo: str) -> int:
    """Posicion de una estacion en la red a partir de su codigo (ej. "07000" = Portal Sur)."""
    return red.codigos.index(codigo)


def _haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def _participacion_sena() -> dict:
    """Fraccion de las salidas de SENA + Santa Isabel + Calle 30 Sur que corresponde a SENA
    en cada intervalo de 15 min (dia habil, noviembre de 2023, cuando SENA operaba)."""
    with open(BASE / "sena_participacion.csv", encoding="utf-8") as fh:
        return {r["intervalo"]: float(r["participacion"]) for r in csv.DictReader(fh)}


def repartir_sena(demanda: dict, codigos: list[str]) -> dict:
    """Escenario con SENA abierta: le devuelve a SENA su parte historica de la demanda
    que en 2024 absorbieron sus vecinas. El total de la zona se conserva."""
    part = _participacion_sena()
    k, a, b = codigos.index(SENA), codigos.index(VECINAS_SENA[0]), codigos.index(VECINAS_SENA[1])
    salida = {}
    for h, arr in demanda.items():
        arr = arr.copy()
        s = part.get(h, 0.0)
        zona = arr[a] + arr[b] + arr[k]
        arr[k] = s * zona
        arr[a] *= (1 - s)
        arr[b] *= (1 - s)
        salida[h] = arr
    return salida


def cargar_red(incluir_sena: bool = False) -> Red:
    """Red NQS. incluir_sena=True agrega SENA (cerrada en 2024) entre Santa Isabel y
    Calle 30 Sur, con coordenadas oficiales y demanda estimada (repartir_sena)."""
    with open(BASE / "nqs_red.csv", encoding="utf-8") as fh:
        filas = list(csv.DictReader(fh))
    codigos = [f["codigo"] for f in filas]
    with open(BASE / "nqs_demanda_15min.csv", encoding="utf-8") as fh:
        lector = csv.reader(fh)
        cab = next(lector)
        assert cab[1:] == codigos, "el orden de estaciones no coincide"
        dem = {r[0]: np.array([float(x) for x in r[1:]]) for r in lector}
    nombres = [f["nombre"] for f in filas]
    lat = [float(f["lat"]) for f in filas]
    lon = [float(f["lon"]) for f in filas]
    salidas_dia = [float(f["salidas_dia_habil"]) for f in filas]
    if incluir_sena:
        gj = json.loads((BASE / "geo" / "estaciones_troncales.geojson").read_text(encoding="utf8"))
        p = next(f["properties"] for f in gj["features"] if str(f["properties"]["num_est"]) == SENA)
        pos = codigos.index(VECINAS_SENA[0]) + 1
        codigos.insert(pos, SENA)
        nombres.insert(pos, p["nom_est"])
        lat.insert(pos, p["latitud"])
        lon.insert(pos, p["longitud"])
        salidas_dia.insert(pos, 0.0)
        dem = {h: np.insert(arr, pos, 0.0) for h, arr in dem.items()}
        dem = repartir_sena(dem, codigos)
        salidas_dia = list(sum(dem.values()))
    km = [0.0]
    for i in range(1, len(codigos)):
        km.append(km[-1] + _haversine_km(lat[i - 1], lon[i - 1], lat[i], lon[i]))
    return Red(codigos=codigos, nombres=nombres, km=np.array(km),
               salidas_dia=np.array(salidas_dia), demanda_15=dem)


def participacion_nqs(red: Red) -> float:
    """Fraccion de las salidas troncales (dia habil) que ocurren en la NQS."""
    with open(BASE / "salidas" / "salidas_troncal_nov2024.csv", encoding="cp1252", newline="") as fh:
        filas = list(csv.reader(fh, delimiter=";"))
    cols = [i for i, d in zip(range(5, 36), range(1, 32)) if d not in DIAS_NO_HABILES]
    total = 0.0
    for r in filas[1:]:
        if len(r) < 36 or not r[1]:
            continue
        for i in cols:
            v = r[i].strip()
            if v.replace(".", "", 1).isdigit():
                total += float(v)
    total /= len(cols)
    return float(red.salidas_dia.sum() / total)


FRANJAS = {"mañana": ("06:00", "08:00"), "mediodía": ("12:00", "14:00"), "tarde": ("18:00", "20:00")}
ESPEJO = {"mañana": "tarde", "mediodía": "mediodía", "tarde": "mañana"}


def ventana_pico(red: Red, manana: bool = True) -> list[str]:
    """Intervalos de 15 min de la franja pico de la manana (06-08) o de la tarde (18-20)."""
    return intervalos_franja(red.demanda_15, "mañana" if manana else "tarde")


def intervalos_franja(demanda: dict, franja: str) -> list[str]:
    ini, fin = FRANJAS[franja]
    return [h for h in sorted(demanda) if ini <= h < fin]


def salidas_por_hora(demanda: dict, franja: str) -> np.ndarray:
    """Salidas promedio por hora de cada estacion dentro de la franja."""
    horas = intervalos_franja(demanda, franja)
    return sum(demanda[h] for h in horas) * 4.0 / len(horas)


def construir_od(red: Red, beta: float | None = None, iteraciones: int = 200,
                 franja: str = "mañana", demanda: dict | None = None) -> np.ndarray:
    """Matriz OD promedio por hora de una franja pico (pax/h).

    Franjas: manana 06-08, mediodia 12-14, tarde 18-20.
    Destinos D_j: salidas por hora en la franja.
    Origenes O_i: salidas por hora en la franja espejo (manana <-> tarde, por la
    simetria del viaje de ida y regreso; el mediodia es su propio espejo), escaladas
    para que sum(O) = sum(D). Distribucion doblemente acotada (Furness) con
    disuasion exp(-beta * distancia). demanda permite usar otro tipo de dia.
    """
    beta = PARAMS["beta"] if beta is None else beta
    demanda = red.demanda_15 if demanda is None else demanda
    D = salidas_por_hora(demanda, franja)
    O = salidas_por_hora(demanda, ESPEJO[franja])
    O = O * D.sum() / O.sum()
    dist = np.abs(red.km[:, None] - red.km[None, :])
    F = np.exp(-beta * dist)
    np.fill_diagonal(F, 0.0)
    T = F * O[:, None]
    for _ in range(iteraciones):
        T *= (D / np.maximum(T.sum(axis=0), 1e-12))[None, :]
        T *= (O / np.maximum(T.sum(axis=1), 1e-12))[:, None]
    return T


# ------------------------------------------------------------ servicios
@dataclass
class Servicio:
    nombre: str
    paradas: tuple[int, ...]        # indices de estaciones, en orden
    f: float                        # buses/h
    patron: str                     # identificador del patron (sin frecuencia)
    corriente: bool = False
    T_ciclo_h: float = 0.0
    buses: int = 0
    pos: dict[int, int] = field(default_factory=dict)


def tiempo_tramo_h(red: Red, i: int, j: int, lluvia: float) -> float:
    return abs(red.km[j] - red.km[i]) / PARAMS["v_c"] * (1.0 + lluvia)


def tiempo_en_vehiculo_h(red: Red, s: Servicio, o: int, d: int, lluvia: float) -> float:
    """Recorrido de o a d mas las paradas intermedias del servicio."""
    intermedias = abs(s.pos[d] - s.pos[o]) - 1
    return tiempo_tramo_h(red, o, d, lluvia) + intermedias * PARAMS["tau_min"] / 60.0


def _completar(red: Red, s: Servicio, lluvia: float) -> Servicio:
    a, b = s.paradas[0], s.paradas[-1]
    ida = tiempo_tramo_h(red, a, b, lluvia) + (len(s.paradas) - 1) * PARAMS["tau_min"] / 60.0
    s.T_ciclo_h = 2 * ida + 2 * PARAMS["layover_min"] / 60.0
    s.buses = math.ceil(s.f * s.T_ciclo_h)
    s.pos = {e: k for k, e in enumerate(s.paradas)}
    return s


TERMINALES_NORTE = ("07101", "07107", "07111")   # La Castellana, U. Nacional, Ricaurte
TERMINALES_SUR = ("07000", "07503")               # Portal Sur, San Mateo
PARADAS_K = (2, 4, 6, 8)


def patrones_candidatos(red: Red, od: np.ndarray, cerradas: frozenset[int] = frozenset(),
                        norte=TERMINALES_NORTE, sur=TERMINALES_SUR, ks=PARADAS_K):
    """Corriente + expresos entre terminales con las k estaciones de mas demanda."""
    abiertas = [i for i in range(red.n) if i not in cerradas]
    pats = {"Corriente": tuple(abiertas)}
    flujo = od.sum(axis=0) + od.sum(axis=1)          # pax que suben o bajan
    norte = [indice(red, c) if isinstance(c, str) else c for c in norte]
    sur = [indice(red, c) if isinstance(c, str) else c for c in sur]
    for a in norte:
        for b in sur:
            if a in cerradas or b in cerradas:
                continue
            medio = [i for i in range(a + 1, b) if i not in cerradas]
            orden = sorted(medio, key=lambda i: -flujo[i])
            for k in ks:
                paradas = tuple(sorted([a, b] + orden[:k]))
                nombre = f"E{red.codigos[a][-3:]}-{red.codigos[b][-3:]}-k{k}"
                pats[nombre] = paradas
    return pats


def generar_servicios(red: Red, od: np.ndarray, lluvia: float = 0.0,
                      cerradas: frozenset[int] = frozenset(), **kw) -> list[Servicio]:
    """kw: norte, sur, ks (para instancias mas grandes en el Bloque C)."""
    servicios = []
    for nombre, paradas in patrones_candidatos(red, od, cerradas, **kw).items():
        for f in PARAMS["frecuencias"]:
            s = Servicio(f"{nombre}@{f}", paradas, float(f), nombre, nombre == "Corriente")
            servicios.append(_completar(red, s, lluvia))
    return servicios


# ----------------------------------------------------------------- MILP
@dataclass
class ResultadoMILP:
    estado: str
    objetivo: float
    costo_operacion: float
    costo_usuarios: float
    elegidos: list[Servicio]
    buses: int
    flota: int
    segundos: float
    horas_usuario: float
    precio_sombra_flota: float | None = None
    detalle_carga: dict = field(default_factory=dict)
    duales_demanda: dict = field(default_factory=dict)   # (o,d) -> COP por pax adicional
    flujos: dict = field(default_factory=dict)   # servicio -> pasajeros, carga_max, horas_vehiculo


def resolver_milp(red: Red, od: np.ndarray, flota: int, lluvia: float = 0.0,
                  cerradas: frozenset[int] = frozenset(), relajar: bool = False,
                  fijar: dict[str, int] | None = None,
                  servicios: list[Servicio] | None = None,
                  peso_operacion: float = 1.0, peso_usuarios: float = 1.0,
                  limite_operacion: float | None = None,
                  limite_seg: int = 120) -> ResultadoMILP:
    """Seleccion de servicios, paradas y frecuencia (formulacion en el notebook).

    relajar=True resuelve la relajacion LP (y en [0,1]) para obtener el precio
    sombra de la restriccion de flota. fijar={nombre_servicio: 0/1} fija variables.
    """
    t0 = time.perf_counter()
    if servicios is None:
        servicios = generar_servicios(red, od, lluvia, cerradas)
    c, v, Q = PARAMS["c_bus_h"], PARAMS["v_tiempo_h"], PARAMS["Q"]

    # pares OD con demanda (las estaciones cerradas no generan ni atraen viajes)
    pares = [(o, d) for o in range(red.n) for d in range(red.n)
             if o != d and od[o, d] > 1e-6 and o not in cerradas and d not in cerradas]

    m = pulp.LpProblem("seleccion_servicios_NQS", pulp.LpMinimize)
    cat = pulp.LpContinuous if relajar else pulp.LpBinary
    # PuLP >= 4 crea variables desde el problema (m.add_variable)
    y = {s.nombre: m.add_variable(f"y_{k}", lowBound=0, upBound=1, cat=cat)
         for k, s in enumerate(servicios)}
    sirve = {}   # (o,d) -> lista de servicios que paran en ambas
    for s in servicios:
        for (o, d) in pares:
            if o in s.pos and d in s.pos:
                sirve.setdefault((o, d), []).append(s)
    idx = {s.nombre: k for k, s in enumerate(servicios)}
    x = {(o, d, s.nombre): m.add_variable(f"x_{o}_{d}_{idx[s.nombre]}", lowBound=0)
         for (o, d), lst in sirve.items() for s in lst}

    costo_op = pulp.lpSum(c * s.buses * y[s.nombre] for s in servicios)
    costo_us = pulp.lpSum(
        v * (tiempo_en_vehiculo_h(red, s, o, d, lluvia) + 1.0 / (2.0 * s.f)) * x[o, d, s.nombre]
        for (o, d), lst in sirve.items() for s in lst)
    m += peso_operacion * costo_op + peso_usuarios * costo_us

    # 1. demanda atendida
    for (o, d) in pares:
        m += pulp.lpSum(x[o, d, s.nombre] for s in sirve.get((o, d), [])) == od[o, d], f"dem_{o}_{d}"
    # 2. solo servicios operados
    for (o, d), lst in sirve.items():
        for s in lst:
            m += x[o, d, s.nombre] <= od[o, d] * y[s.nombre]
    # 3. capacidad por tramo, sentido y servicio
    for s in servicios:
        for sentido in (1, -1):
            for k in range(len(s.paradas) - 1):
                i, j = s.paradas[k], s.paradas[k + 1]
                cruzan = [x[o, d, s.nombre] for (o, d) in pares
                          if o in s.pos and d in s.pos and (d - o) * sentido > 0
                          and min(o, d) <= min(i, j) and max(o, d) >= max(i, j)]
                if cruzan:
                    m += pulp.lpSum(cruzan) <= Q * s.f * y[s.nombre]
    # 4. flota
    m += pulp.lpSum(s.buses * y[s.nombre] for s in servicios) <= flota, "flota"
    # 5. el corriente opera con exactamente una frecuencia; cada patron a lo sumo una
    patrones = {}
    for s in servicios:
        patrones.setdefault(s.patron, []).append(y[s.nombre])
    for p, ys in patrones.items():
        if p == "Corriente":
            m += pulp.lpSum(ys) == 1, "corriente"
        else:
            m += pulp.lpSum(ys) <= 1
    for nombre, valor in (fijar or {}).items():
        m += y[nombre] == valor, f"fijar_{idx[nombre]}"
    if limite_operacion is not None:          # epsilon-restriccion (Pareto, Bloque C)
        m += costo_op <= limite_operacion, "epsilon_operacion"

    stats = m.solve(pulp.HiGHS(msg=False, timeLimit=limite_seg))   # PuLP 4 trae HiGHS
    estado = stats.status.name          # Optimal, Infeasible, TimeLimit, ...
    seg = time.perf_counter() - t0
    if not stats.has_solution or estado not in ("Optimal", "TimeLimit"):
        return ResultadoMILP(estado, math.inf, math.inf, math.inf, [], 0, flota, seg, math.inf)

    elegidos = [s for s in servicios if (y[s.nombre].value() or 0) > 1e-6]
    op, us = pulp.value(costo_op), pulp.value(costo_us)
    sombra, duales = None, {}
    if relajar:
        for cons in m.constraints():
            if cons.name == "flota":
                sombra = cons.pi
            elif cons.name.startswith("dem_"):
                _, o, d = cons.name.split("_")
                duales[(int(o), int(d))] = cons.pi
    carga = {s.nombre: float(y[s.nombre].value()) for s in elegidos}
    # flujos de cada servicio elegido: pasajeros totales y carga del tramo critico
    flujos = {}
    for s in elegidos:
        xs = {(o, d): x[o, d, s.nombre].value() or 0.0 for (o, d) in pares if (o, d, s.nombre) in x}
        tramo_max = 0.0
        for sentido in (1, -1):
            for k in range(len(s.paradas) - 1):
                i, j = s.paradas[k], s.paradas[k + 1]
                tramo_max = max(tramo_max, sum(val for (o, d), val in xs.items()
                                               if (d - o) * sentido > 0 and min(o, d) <= min(i, j)
                                               and max(o, d) >= max(i, j)))
        flujos[s.nombre] = {"pasajeros": sum(xs.values()), "carga_max": tramo_max,
                            "horas_vehiculo": sum(val * tiempo_en_vehiculo_h(red, s, o, d, lluvia)
                                                  for (o, d), val in xs.items())}
    return ResultadoMILP(estado, op + us, op, us, elegidos,
                         int(round(sum(s.buses * (y[s.nombre].value() or 0) for s in servicios))),
                         flota, seg, us / v, sombra, carga, duales, flujos)


# ------------------------------------------------- ruta mas corta (A2)
def grafo_servicios(red: Red, servicios: list[Servicio], lluvia: float = 0.0):
    """Grafo dirigido: nodo estacion 'i' y nodos de anden (servicio, i).

    Abordar: i -> (s,i) con costo espera 1/(2f). Viajar: (s,i) -> (s,j) siguiente
    parada en cada sentido. Bajar: (s,i) -> i con costo 0. Costos en horas.
    """
    G: dict = {}

    def arco(u, w, c):
        G.setdefault(u, []).append((w, c))
        G.setdefault(w, [])

    for s in servicios:
        for e in s.paradas:
            arco(("est", e), ("srv", s.nombre, e), 1.0 / (2.0 * s.f))
            arco(("srv", s.nombre, e), ("est", e), 0.0)
        for k in range(len(s.paradas) - 1):
            i, j = s.paradas[k], s.paradas[k + 1]
            c = tiempo_tramo_h(red, i, j, lluvia) + PARAMS["tau_min"] / 60.0
            arco(("srv", s.nombre, i), ("srv", s.nombre, j), c)
            arco(("srv", s.nombre, j), ("srv", s.nombre, i), c)
    return G


def _estacion(nodo) -> int:
    return nodo[1] if nodo[0] == "est" else nodo[2]


def a_estrella(G, red: Red, origen: int, destino: int, heuristica: bool = True):
    """A*; con heuristica=False es Dijkstra. Devuelve (costo_h, ruta, expandidos)."""
    v_max = PARAMS["v_c"]           # ningun arco es mas rapido que v_c (admisible)

    def h(nodo):
        return abs(red.km[_estacion(nodo)] - red.km[destino]) / v_max if heuristica else 0.0

    ini, fin = ("est", origen), ("est", destino)
    g = {ini: 0.0}
    padre = {ini: None}
    cola = [(h(ini), 0, ini)]
    cerrados, contador, expandidos = set(), 1, 0
    while cola:
        _, _, u = heapq.heappop(cola)
        if u in cerrados:
            continue
        cerrados.add(u)
        expandidos += 1
        if u == fin:
            break
        for w, c in G[u]:
            nuevo = g[u] + c
            if nuevo < g.get(w, math.inf):
                g[w], padre[w] = nuevo, u
                heapq.heappush(cola, (nuevo + h(w), contador, w))
                contador += 1
    ruta, u = [], fin
    while u is not None:
        ruta.append(u)
        u = padre.get(u)
    return g.get(fin, math.inf), ruta[::-1], expandidos


def dijkstra(G, red: Red, origen: int, destino: int):
    return a_estrella(G, red, origen, destino, heuristica=False)


def describir_ruta(red: Red, ruta) -> str:
    tramos, actual = [], None
    for nodo in ruta:
        if nodo[0] == "srv":
            srv, e = nodo[1], nodo[2]
            if actual is None or actual[0] != srv:
                actual = [srv, e, e]
                tramos.append(actual)
            else:
                actual[2] = e
        else:
            actual = None
    return " | ".join(f"{srv.split('@')[0]}: {red.nombres[a]} -> {red.nombres[b]}"
                      for srv, a, b in tramos)


# ------------------------------------------------- Bloque B (no lineal)
# Frecuencia optima con espera y hacinamiento:
#   min Z(f) = sum_s  c T_s f_s  +  v D_s/(2 f_s)  +  v H_s (1 + kappa (L_s/(Q f_s))^2)
#   s.a.  sum_s T_s f_s <= N        (lambda >= 0)   flota
#         f_s >= L_s / Q            (mu_s  >= 0)    capacidad del tramo critico
# D_s pax/h del servicio, H_s horas-pasajero en vehiculo, L_s carga del tramo critico.
# Z es convexa en f > 0, asi que KKT es necesario y suficiente.
PARAMS.setdefault("kappa", 1.0)   # PROVISIONAL: a bus lleno el tiempo en vehiculo vale el doble


@dataclass
class ResultadoFrecuencias:
    metodo: str
    f: np.ndarray                # buses/h por servicio
    lam: float                   # multiplicador de la flota (COP/h por bus)
    mu: np.ndarray               # multiplicadores de capacidad minima
    costo_operacion: float
    costo_espera: float
    costo_viaje: float           # tiempo en vehiculo con hacinamiento
    buses: float
    factible: bool = True
    segundos: float = 0.0

    @property
    def objetivo(self) -> float:
        return self.costo_operacion + self.costo_espera + self.costo_viaje


def datos_frecuencias(res: ResultadoMILP, red: Red | None = None, lluvia: float = 0.0):
    """Insumos de B para los servicios elegidos en A: T, D, H, L y nombres.

    Con lluvia se recalcula el ciclo T_s y las horas en vehiculo H_s escalan con el
    tiempo de viaje en un sentido (sin la regulacion en terminal). D_s y L_s se mantienen.
    """
    T, D, H, L, nombres = [], [], [], [], []
    lay = 2 * PARAMS["layover_min"] / 60.0
    for s in res.elegidos:
        fl = res.flujos[s.nombre]
        h = fl["horas_vehiculo"]
        if red is not None and lluvia:
            s2 = _completar(red, Servicio(s.nombre, s.paradas, s.f, s.patron, s.corriente), lluvia)
            h *= (s2.T_ciclo_h - lay) / (s.T_ciclo_h - lay)
            s = s2
        T.append(s.T_ciclo_h)
        D.append(fl["pasajeros"])
        H.append(h)
        L.append(fl["carga_max"])
        nombres.append(s.patron)
    return np.array(T), np.array(D), np.array(H), np.array(L), nombres


def _costos(f, T, D, H, L, kappa=None):
    c, v, Q = PARAMS["c_bus_h"], PARAMS["v_tiempo_h"], PARAMS["Q"]
    kappa = PARAMS["kappa"] if kappa is None else kappa
    return (float(c * (f * T).sum()), float(v * (D / (2 * f)).sum()),
            float(v * (H * (1 + kappa * (L / (Q * f)) ** 2)).sum()))


def _derivada(f, T, D, H, L, kappa, lam):
    """dZ/df_s + lambda T_s  (estacionariedad sin el termino mu_s)."""
    c, v, Q = PARAMS["c_bus_h"], PARAMS["v_tiempo_h"], PARAMS["Q"]
    return (c + lam) * T - v * D / (2 * f ** 2) - 2 * v * kappa * H * L ** 2 / (Q ** 2 * f ** 3)


def _infactible(metodo, T, t0):
    nan = np.full_like(T, np.nan)
    return ResultadoFrecuencias(metodo, nan, math.nan, nan, math.inf, math.inf, math.inf,
                                math.inf, False, time.perf_counter() - t0)


def frecuencias_kkt(T, D, H, L, flota, kappa=None) -> ResultadoFrecuencias:
    """Resuelve el sistema KKT.

    Estacionariedad: (c+lambda) T_s - v D_s/(2 f^2) - 2 v kappa H_s L_s^2/(Q^2 f^3) - mu_s = 0.
    Para un lambda dado, cada f_s es la raiz (unica: la derivada crece con f) o fmin_s
    si la raiz cae por debajo (entonces mu_s > 0). lambda se ajusta por biseccion
    para que la flota se cumpla con igualdad cuando esta activa (complementariedad).
    Con kappa = 0 la raiz es cerrada: f_s = sqrt(v D_s / (2 T_s (c + lambda))) (regla de Mohring).
    """
    from scipy.optimize import brentq

    t0 = time.perf_counter()
    kappa = PARAMS["kappa"] if kappa is None else kappa
    fmin = L / PARAMS["Q"]
    if (fmin * T).sum() > flota + 1e-9:
        return _infactible("KKT", T, t0)

    def f_de(lam):
        f = np.empty_like(T)
        for i in range(len(T)):
            g = lambda x: _derivada(x, T[i], D[i], H[i], L[i], kappa, lam)
            lo = max(fmin[i], 1e-6)
            if g(lo) >= 0:          # la raiz esta por debajo de fmin: capacidad activa
                f[i] = lo
                continue
            hi = lo * 2
            while g(hi) < 0:
                hi *= 2
            f[i] = brentq(g, lo, hi, xtol=1e-12)
        return f

    lam = 0.0
    if (f_de(0.0) * T).sum() > flota:
        lo, hi = 0.0, PARAMS["c_bus_h"]
        while (f_de(hi) * T).sum() > flota:
            hi *= 2
        for _ in range(100):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if (f_de(mid) * T).sum() > flota else (lo, mid)
        lam = hi
    f = f_de(lam)
    activa = f <= fmin * (1 + 1e-9)
    mu = np.where(activa, _derivada(f, T, D, H, L, kappa, lam), 0.0)
    op, es, vi = _costos(f, T, D, H, L, kappa)
    return ResultadoFrecuencias("KKT", f, lam, np.maximum(mu, 0.0), op, es, vi,
                                float((f * T).sum()), True, time.perf_counter() - t0)


def frecuencias_scipy(T, D, H, L, flota, kappa=None) -> ResultadoFrecuencias:
    """Mismo problema con scipy.optimize.minimize (SLSQP).

    lambda se estima por diferencias finitas: -(Z(N+d) - Z(N-d)) / (2d).
    """
    from scipy.optimize import minimize

    t0 = time.perf_counter()
    kappa = PARAMS["kappa"] if kappa is None else kappa
    fmin = L / PARAMS["Q"]
    escala = 1e6
    if (fmin * T).sum() > flota + 1e-9:
        return _infactible("scipy SLSQP", T, t0)

    def resolver(N):
        obj = lambda f: sum(_costos(f, T, D, H, L, kappa)) / escala
        grad = lambda f: _derivada(f, T, D, H, L, kappa, 0.0) / escala
        cons = [{"type": "ineq", "fun": lambda f: N - (f * T).sum(), "jac": lambda f: -T}]
        return minimize(obj, fmin * 1.01, jac=grad, method="SLSQP", constraints=cons,
                        bounds=[(m, None) for m in fmin], options={"ftol": 1e-14, "maxiter": 2000})

    r = resolver(flota)
    d = 0.5
    lam = 0.0
    if (fmin * T).sum() <= flota - d:
        lam = max(-(resolver(flota + d).fun - resolver(flota - d).fun) * escala / (2 * d), 0.0)
    activa = r.x <= fmin * (1 + 1e-6)
    mu = np.where(activa, np.maximum(_derivada(r.x, T, D, H, L, kappa, lam), 0.0), 0.0)
    op, es, vi = _costos(r.x, T, D, H, L, kappa)
    return ResultadoFrecuencias("scipy SLSQP", r.x, lam, mu, op, es, vi, float((r.x * T).sum()),
                                bool(r.success), time.perf_counter() - t0)


# ------------------------------------------------- Bloque C (metaheuristica)
# Espacio de busqueda: para cada patron (corriente + 24 expresos) un nivel de
# frecuencia en {apagado, 6, 10, 15, 20, 30, 40}. El corriente no se puede apagar.
# Es la MISMA instancia que el MILP del Bloque A (mismos candidatos).
class EvaluadorRapido:
    """Evalua un diseno en milisegundos con una asignacion voraz con capacidad.

    Cada par OD se asigna a sus servicios activos del mas barato al mas caro, hasta
    agotar la capacidad del tramo en ese sentido. Los pares con menos servicios
    activos van primero (los que solo puede llevar el corriente no quedan sin cupo).
    La demanda que no cabe y el exceso de flota se penalizan. Es una cota superior
    del costo exacto: la solucion final se reevalua con el MILP (y fijas).
    """

    def __init__(self, red: Red, od: np.ndarray, servicios: list[Servicio], flota: int,
                 lluvia: float = 0.0, penal_pax: float = 1e6, penal_bus: float = 5e6):
        self.red, self.od, self.flota = red, od, flota
        self.servicios = servicios
        self.penal_pax, self.penal_bus = penal_pax, penal_bus
        v = PARAMS["v_tiempo_h"]
        self.patrones = list(dict.fromkeys(s.patron for s in servicios))
        self.niveles = {p: sorted([k for k, s in enumerate(servicios) if s.patron == p],
                                  key=lambda k: servicios[k].f) for p in self.patrones}
        self.pares = sorted(((o, d) for o in range(red.n) for d in range(red.n)
                             if o != d and od[o, d] > 1e-6), key=lambda p: -od[p])
        # opciones de cada par: (indice servicio, costo por pasajero)
        self.opciones = {p: [] for p in self.pares}
        for k, s in enumerate(servicios):
            for (o, d) in self.pares:
                if o in s.pos and d in s.pos:
                    costo = v * (tiempo_en_vehiculo_h(red, s, o, d, lluvia) + 1.0 / (2.0 * s.f))
                    self.opciones[(o, d)].append((k, costo))
        for p in self.opciones:
            self.opciones[p].sort(key=lambda t: t[1])
        self.evaluaciones = 0

    def activos(self, estado: dict[str, int]) -> set[int]:
        return {self.niveles[p][n] for p, n in estado.items() if n >= 0}

    def evaluar(self, estado: dict[str, int]):
        """Devuelve (costo_penalizado, costo_operacion, costo_usuarios, pax_sin_atender, buses)."""
        self.evaluaciones += 1
        act = self.activos(estado)
        Q = PARAMS["Q"]
        cap = {}
        us, sin = 0.0, 0.0
        # primero los pares con menos servicios activos (los mas restringidos)
        orden = sorted(self.pares, key=lambda p: (sum(k in act for k, _ in self.opciones[p]), -self.od[p]))
        for (o, d) in orden:
            resto = self.od[o, d]
            lo, hi = min(o, d), max(o, d)
            sentido = 1 if d > o else -1
            for k, costo in self.opciones[(o, d)]:
                if k not in act:
                    continue
                arr = cap.get((k, sentido))
                if arr is None:
                    arr = cap[(k, sentido)] = np.full(self.red.n - 1, Q * self.servicios[k].f)
                libre = arr[lo:hi].min()
                a = min(resto, libre)
                if a > 1e-9:
                    arr[lo:hi] -= a
                    us += a * costo
                    resto -= a
                    if resto <= 1e-9:
                        break
            sin += max(resto, 0.0)
        buses = sum(self.servicios[k].buses for k in act)
        op = PARAMS["c_bus_h"] * buses
        pen = self.penal_pax * sin + self.penal_bus * max(0, buses - self.flota)
        return op + us + pen, op, us, sin, buses

    def a_fijar(self, estado: dict[str, int]) -> dict[str, int]:
        """Convierte un diseno en variables fijas para reevaluarlo con el MILP."""
        act = self.activos(estado)
        return {s.nombre: int(k in act) for k, s in enumerate(self.servicios)}


@dataclass
class ResultadoSA:
    estado: dict
    costo: float
    historia: list
    segundos: float
    evaluaciones: int


def recocido_simulado(ev: EvaluadorRapido, iteraciones: int = 3000, semilla: int = 0,
                      t0_rel: float = 0.01, tf_rel: float = 1e-5) -> ResultadoSA:
    """Simulated Annealing con enfriamiento geometrico.

    Vecindario: cambiar el nivel de frecuencia de un patron al azar (o apagarlo);
    con probabilidad 0,3 ademas se apaga otro expreso activo (intercambio).
    Aceptacion de Metropolis: exp(-delta / T).
    """
    import random

    rng = random.Random(semilla)
    t_ini = time.perf_counter()
    ev.evaluaciones = 0
    estado = {p: -1 for p in ev.patrones}
    estado["Corriente"] = len(ev.niveles["Corriente"]) - 1
    costo = ev.evaluar(estado)[0]
    mejor, mejor_costo = dict(estado), costo
    T = t0_rel * costo
    alfa = (tf_rel / t0_rel) ** (1.0 / iteraciones)
    historia = [mejor_costo]
    expresos = [p for p in ev.patrones if p != "Corriente"]
    for _ in range(iteraciones):
        vec = dict(estado)
        p = rng.choice(ev.patrones)
        tope = len(ev.niveles[p]) - 1
        opciones = [n for n in range(0 if p == "Corriente" else -1, tope + 1) if n != vec[p]]
        vec[p] = rng.choice(opciones)
        if rng.random() < 0.3:
            encendidos = [q for q in expresos if vec[q] >= 0 and q != p]
            if encendidos:
                vec[rng.choice(encendidos)] = -1
        c_vec = ev.evaluar(vec)[0]
        delta = c_vec - costo
        if delta <= 0 or rng.random() < math.exp(-delta / T):
            estado, costo = vec, c_vec
            if costo < mejor_costo:
                mejor, mejor_costo = dict(estado), costo
        T *= alfa
        historia.append(mejor_costo)
    return ResultadoSA(mejor, mejor_costo, historia, time.perf_counter() - t_ini, ev.evaluaciones)


def frontera_pareto(red: Red, od: np.ndarray, flota: int, servicios: list[Servicio],
                    puntos: int = 8, lluvia: float = 0.0):
    """Frontera costo de operacion vs horas-usuario con epsilon-restriccion.

    Extremos: (1) minimo costo de operacion factible (peso usuarios ~0),
    (2) minimo tiempo de usuarios (peso operacion ~0). Entre ambos se minimiza el
    tiempo de usuarios con costo de operacion <= epsilon.
    """
    r_op = resolver_milp(red, od, flota, lluvia, servicios=servicios,
                         peso_operacion=1.0, peso_usuarios=1e-6)
    r_us = resolver_milp(red, od, flota, lluvia, servicios=servicios,
                         peso_operacion=1e-6, peso_usuarios=1.0)
    eps = np.linspace(r_op.costo_operacion, r_us.costo_operacion, puntos)
    salida = []
    for e in eps:
        r = resolver_milp(red, od, flota, lluvia, servicios=servicios, peso_operacion=1e-6,
                          peso_usuarios=1.0, limite_operacion=float(e) + 1.0)
        if r.estado in ("Optimal", "TimeLimit"):
            salida.append({"epsilon": float(e), "costo_operacion": r.costo_operacion,
                           "horas_usuario": r.horas_usuario, "buses": r.buses,
                           "servicios": len(r.elegidos), "resultado": r})
    return salida


# ------------------------------------------------- Sensibilidad: estacion cerrada
def redistribuir_od(od: np.ndarray, cerradas) -> np.ndarray:
    """Los viajes de una estacion cerrada pasan a sus vecinas abiertas (mitad y mitad).

    Supuesto E3: quien usaba la estacion cerrada camina a la anterior o a la siguiente.
    Los viajes que quedan con origen = destino (vecinos entre si) se descartan.
    """
    od = od.copy()
    n = od.shape[0]
    for c in sorted(cerradas):
        vecinas = [i for i in (c - 1, c + 1) if 0 <= i < n and i not in cerradas]
        for v in vecinas:
            od[v, :] += od[c, :] / len(vecinas)
            od[:, v] += od[:, c] / len(vecinas)
        od[c, :] = 0.0
        od[:, c] = 0.0
    np.fill_diagonal(od, 0.0)
    return od


# ------------------------------------------------- Dias de la semana
DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
FESTIVOS_NOV_2024 = {4, 11}


def tipo_dia(dia: int) -> str:
    """Noviembre de 2024 empieza en viernes; el 4 y el 11 son festivos."""
    return "Festivo" if dia in FESTIVOS_NOV_2024 else DIAS_SEMANA[(dia + 3) % 7]


def demanda_por_tipo_dia(red: Red) -> tuple[dict, dict]:
    """Salidas promedio por intervalo de 15 min para cada tipo de dia.

    Devuelve ({tipo: {intervalo: array por estacion}}, {tipo: numero de dias}).
    """
    pos = {c: k for k, c in enumerate(red.codigos)}
    fusiones = {"57503": "07503"}
    acum: dict = {}
    with open(BASE / "salidas" / "salidas_troncal_nov2024.csv", encoding="cp1252", newline="") as fh:
        filas = list(csv.reader(fh, delimiter=";"))
    for r in filas[1:]:
        if len(r) < 36 or not r[1]:
            continue
        codigo = r[1].split(")")[0].strip("( ")
        codigo = fusiones.get(codigo, codigo)
        if codigo not in pos:
            continue
        for dia, col in zip(range(1, 31), range(5, 35)):
            v = r[col].strip()
            if not v.replace(".", "", 1).isdigit():
                continue
            serie = acum.setdefault(dia, {}).setdefault(r[4], np.zeros(red.n))
            serie[pos[codigo]] += float(v)
    dias_por_tipo: dict = {}
    for dia in acum:
        dias_por_tipo.setdefault(tipo_dia(dia), []).append(dia)
    salida = {}
    for tipo, dias in dias_por_tipo.items():
        horas = sorted({h for d in dias for h in acum[d]})
        salida[tipo] = {h: sum(acum[d].get(h, np.zeros(red.n)) for d in dias) / len(dias) for h in horas}
        if SENA in red.codigos:
            salida[tipo] = repartir_sena(salida[tipo], red.codigos)
    return salida, {t: len(d) for t, d in dias_por_tipo.items()}


# ------------------------------------------------- Simulacion de buses
@dataclass
class ResultadoSimulacion:
    cuadros: list                   # (minuto, buses[(km, sentido, ocupacion, corriente)], colas por estacion)
    tiempos_par: dict               # (o, d) -> [suma de tiempos (min), pasajeros, suma de tiempos percibidos]
    espera_total: float             # minutos-pasajero esperando (de los que abordaron)
    abordados: float
    rezagados: float                # pasajeros que no cupieron en el primer bus que les servia
    ocupacion_max: float
    reloj_inicio: str
    llegadas: float = 0.0           # pasajeros que llegaron durante la ventana

    @property
    def pct_rezagados(self) -> float:
        return self.rezagados / max(self.llegadas, 1e-9)

    @property
    def espera_media_min(self) -> float:
        return self.espera_total / max(self.abordados, 1e-9)

    def tiempo_medio_par(self, o: int, d: int) -> float:
        suma, n, _ = self.tiempos_par.get((o, d), (0.0, 0.0, 0.0))
        return suma / n if n > 1e-9 else math.nan

    def tiempo_percibido_par(self, o: int, d: int) -> float:
        """Espera + tiempo en el bus ponderado por hacinamiento (1 + kappa rho^2), como en el Bloque B."""
        _, n, perc = self.tiempos_par.get((o, d), (0.0, 0.0, 0.0))
        return perc / n if n > 1e-9 else math.nan


def simular_corredor(red: Red, od: np.ndarray, servicios: list[Servicio], lluvia: float = 0.0,
                     minutos: int = 120, calentamiento: int = 30, drenaje: int = 60, dt: float = 0.25,
                     flota_fija: bool = False, cada: float = 2.0, semilla: int = 0,
                     reloj_inicio: str = "06:00", umbral_min: float = 5.0) -> ResultadoSimulacion:
    """Simulacion de eventos discretos (paso fijo) del corredor con los servicios elegidos.

    - Los pasajeros llegan de forma continua (flujo) segun la matriz OD (pax/h) y hacen
      cola por destino en su estacion.
    - Cada servicio despacha buses desde ambas terminales cada 60/f minutos.
    - Los buses avanzan a v_c/(1+lluvia), paran tau minutos en sus paradas, bajan a
      quienes llegan y suben a quienes van a una de sus paradas siguientes (primero en
      llegar, primero en subir) hasta llenar la capacidad Q.
    - Eleccion del pasajero: solo sube a servicios "atractivos", cuyo tiempo en vehiculo
      no supera en mas de umbral_min minutos al del servicio mas rapido para su viaje
      (quien va de Portal Sur a U. Nacional espera el expreso en vez de tomar el corriente).
    - flota_fija=True: con lluvia la flota no crece, asi que el intervalo entre buses
      se alarga en la misma proporcion que el ciclo.
    Las metricas cuentan solo a los pasajeros que llegan durante la ventana [0, minutos).
    La simulacion sigue drenaje minutos mas (con llegadas) para que terminen su viaje.
    """
    import random

    rng = random.Random(semilla)
    Q = PARAMS["Q"]
    vel = PARAMS["v_c"] / 60.0 / (1.0 + lluvia)
    tau = PARAMS["tau_min"]
    n = red.n
    fin = minutos + drenaje
    tiempos_srv = {}
    for k, s in enumerate(servicios):
        for o in s.paradas:
            for d in s.paradas:
                if o != d:
                    tiempos_srv[(k, o, d)] = tiempo_en_vehiculo_h(red, s, o, d, lluvia) * 60.0
    mejor = {}
    for (k, o, d), tv in tiempos_srv.items():
        mejor[(o, d)] = min(mejor.get((o, d), math.inf), tv)
    atractivo = {key for key, tv in tiempos_srv.items() if tv <= mejor[(key[1], key[2])] + umbral_min}

    def en_ventana(t_llegada):
        return 0 <= t_llegada < minutos

    colas = [[[] for _ in range(n)] for _ in range(n)]
    salidas = []
    for k, s in enumerate(servicios):
        intervalo = 60.0 / s.f
        if flota_fija and lluvia:
            seco = _completar(red, Servicio(s.nombre, s.paradas, s.f, s.patron, s.corriente), 0.0)
            intervalo *= s.T_ciclo_h / seco.T_ciclo_h
        for sentido in (1, -1):
            t = -calentamiento - rng.uniform(0, intervalo)
            while t < fin:
                salidas.append((t, k, sentido))
                t += intervalo
    salidas.sort()
    buses, sig_salida = [], 0
    tiempos_par: dict = {}
    espera_total = abordados = rezagados = llegadas = 0.0
    ocup_max = 0.0
    cuadros = []
    proximo_cuadro = 0.0
    t = -float(calentamiento)
    acumulado = np.zeros((n, n))
    tasa = od / 60.0
    while t < fin:
        acumulado += tasa * dt
        if abs(t - round(t)) < 1e-9:
            for o in range(n):
                for d in range(n):
                    if acumulado[o, d] > 1e-9:
                        colas[o][d].append([t, acumulado[o, d], False])
                        if en_ventana(t):
                            llegadas += acumulado[o, d]
            acumulado[:] = 0.0
        while sig_salida < len(salidas) and salidas[sig_salida][0] <= t:
            _, k, sentido = salidas[sig_salida]
            sig_salida += 1
            paradas = list(servicios[k].paradas) if sentido == 1 else list(servicios[k].paradas)[::-1]
            buses.append({"k": k, "paradas": paradas, "idx": 0, "km": red.km[paradas[0]],
                          "parado": tau, "carga": [], "pax": 0.0, "llego": False})
        vivos = []
        for b in buses:
            if b["parado"] > 0:
                if not b["llego"]:
                    b["llego"] = True
                    e = b["paradas"][b["idx"]]
                    quedan = []
                    for grupo in b["carga"]:
                        if grupo[0] == e:
                            if en_ventana(grupo[2]):
                                par = tiempos_par.setdefault((grupo[3], e), [0.0, 0.0, 0.0])
                                espera_g, viaje_g = grupo[4] - grupo[2], t - grupo[4]
                                par[0] += (t - grupo[2]) * grupo[1]
                                par[1] += grupo[1]
                                par[2] += (espera_g + viaje_g * (1 + PARAMS["kappa"] * grupo[5] ** 2)) * grupo[1]
                            b["pax"] -= grupo[1]
                        else:
                            quedan.append(grupo)
                    b["carga"] = quedan
                    for d in b["paradas"][b["idx"] + 1:]:
                        if (b["k"], e, d) not in atractivo:
                            continue
                        cola = colas[e][d]
                        while cola:
                            libre = Q - b["pax"]
                            if libre <= 1e-9:
                                for g in cola:
                                    if en_ventana(g[0]) and not g[2]:
                                        rezagados += g[1]
                                        g[2] = True
                                break
                            g = cola[0]
                            sube = min(libre, g[1])
                            if en_ventana(g[0]):
                                espera_total += (t - g[0]) * sube
                                abordados += sube
                            b["carga"].append([d, sube, g[0], e, t, 0.0])
                            b["pax"] += sube
                            g[1] -= sube
                            if g[1] <= 1e-9:
                                cola.pop(0)
                    for grupo in b["carga"]:
                        if grupo[4] == t:
                            grupo[5] = b["pax"] / Q
                    ocup_max = max(ocup_max, b["pax"] / Q)
                b["parado"] -= dt
                if b["parado"] <= 0 and b["idx"] == len(b["paradas"]) - 1:
                    continue
                vivos.append(b)
                continue
            destino = red.km[b["paradas"][b["idx"] + 1]]
            paso = vel * dt
            if abs(destino - b["km"]) <= paso:
                b["km"] = destino
                b["idx"] += 1
                b["parado"] = tau
                b["llego"] = False
            else:
                b["km"] += paso if destino > b["km"] else -paso
            vivos.append(b)
        buses = vivos
        if 0 <= t < minutos and t >= proximo_cuadro - 1e-9:
            cuadros.append((t, [(b["km"], 1 if b["paradas"][-1] > b["paradas"][0] else -1,
                                 b["pax"] / Q, servicios[b["k"]].corriente) for b in buses],
                            np.array([sum(g[1] for d in range(n) for g in colas[o][d]) for o in range(n)])))
            proximo_cuadro += cada
        t = round(t + dt, 6)
    return ResultadoSimulacion(cuadros, tiempos_par, espera_total, abordados, rezagados, ocup_max,
                               reloj_inicio, llegadas)


def reloj(inicio: str, minutos: float) -> str:
    h, m = map(int, inicio.split(":"))
    total = h * 60 + m + int(minutos)
    return f"{total // 60:02d}:{total % 60:02d}"


NOMBRES_CORTOS = {
    "07101": "La Castellana", "07102": "Calle 75", "07103": "Av. Chile", "07104": "7 de Agosto",
    "07105": "Movistar Arena", "07106": "Campín", "07107": "U. Nacional", "07108": "Av. El Dorado",
    "07109": "CAD", "07110": "Paloquemao", "07111": "Ricaurte", "07112": "Comuneros",
    "07113": "Santa Isabel", "07009": "SENA", "07008": "Calle 30 Sur", "07007": "Calle 38A Sur",
    "07006": "Gral. Santander", "07005": "Alquería", "07004": "Venecia", "07003": "Sevillana",
    "07002": "Madelena", "07001": "Perdomo", "07000": "Portal Sur", "07010": "Bosa",
    "07506": "La Despensa", "07505": "León XIII", "07504": "Terreros", "07503": "San Mateo",
}


def nombre_corto(red: Red, i: int) -> str:
    return NOMBRES_CORTOS.get(red.codigos[i], red.nombres[i])


def animar_simulaciones(red: Red, simulaciones: list, titulos: list, lluvia: list | None = None,
                        intervalo_ms: int = 220, dpi: int = 70):
    """Animacion del corredor: una fila por simulacion.

    La via troncal se dibuja como una calzada con dos carriles y las estaciones en el
    separador central (como en TransMilenio). Buses: triangulos en el sentido de marcha,
    con color segun la ocupacion; los expresos llevan borde dorado. Barras sobre
    la via: pasajeros esperando en cada estacion. lluvia=[False, True] dibuja lluvia en
    los paneles que la tengan.
    """
    import matplotlib
    import matplotlib.pyplot as plt
    from matplotlib import animation, colors
    from matplotlib.collections import LineCollection
    from matplotlib.lines import Line2D
    from matplotlib.patches import FancyBboxPatch

    plt.rcParams["animation.embed_limit"] = 60
    plt.rcParams["animation.frame_format"] = "jpeg"
    lluvia = lluvia or [False] * len(simulaciones)
    filas = len(simulaciones)
    fondo, via, texto_suave = "#f4f6fa", "#3a3f4a", "#5b6478"
    fig = plt.figure(figsize=(13, 4.1 * filas + 1.0), dpi=dpi, facecolor=fondo)
    rejilla = fig.add_gridspec(filas + 1, 1, height_ratios=[1] * filas + [0.07], hspace=0.42,
                               left=0.02, right=0.98, top=0.93, bottom=0.06)
    mapa_bus = matplotlib.colormaps["RdYlGn_r"]
    mapa_cola = matplotlib.colormaps["Blues"]
    norma = colors.Normalize(0, 1)
    km = red.km
    x0, x1 = -1.0, km[-1] + 1.0
    cola_max = max(max(c[2].max() for c in sim.cuadros) for sim in simulaciones)
    escala = 1.45 / max(cola_max, 1.0)
    destacados = {"07101", "07107", "07111", "07000", "07503"}
    corte = (km[indice(red, "07111")] + km[indice(red, "07112")]) / 2
    azar = np.random.default_rng(7)
    paneles = []
    for f, (sim, titulo, llueve) in enumerate(zip(simulaciones, titulos, lluvia)):
        ax = fig.add_subplot(rejilla[f])
        ax.set_xlim(x0, x1)
        ax.set_ylim(-1.75, 2.75)
        ax.axis("off")
        ax.add_patch(FancyBboxPatch((x0, -1.7), corte - x0, 4.4, boxstyle="round,pad=0,rounding_size=0.3",
                                    fc="#e8eef8", ec="none", zorder=0))
        ax.add_patch(FancyBboxPatch((corte, -1.7), x1 - corte, 4.4, boxstyle="round,pad=0,rounding_size=0.3",
                                    fc="#f8efe8", ec="none", zorder=0))
        ax.text((x0 + corte) / 2, 2.52, "Zona E · NQS Central", ha="center", fontsize=9, color=texto_suave)
        ax.text((corte + x1) / 2, 2.52, "Zona G · NQS Sur", ha="center", fontsize=9, color=texto_suave)
        ax.add_patch(FancyBboxPatch((x0 + 0.35, -0.55), x1 - x0 - 0.7, 1.1,
                                    boxstyle="round,pad=0,rounding_size=0.3", fc=via, ec="none", zorder=1))
        ax.plot([x0 + 0.5, x1 - 0.5], [0, 0], color="#f2c94c", lw=1.1, ls=(0, (5, 5)), zorder=2)
        ax.text(x0 + 0.55, 0.27, "◀ norte", fontsize=7, color="#c9ced8", va="center", zorder=2)
        ax.text(x1 - 0.55, -0.27, "sur ▶", fontsize=7, color="#c9ced8", va="center", ha="right", zorder=2)
        for i in range(red.n):
            grande = red.codigos[i] in destacados
            ax.add_patch(FancyBboxPatch((km[i] - 0.13, -0.09), 0.26, 0.18, boxstyle="round,pad=0,rounding_size=0.05",
                                        fc="white", ec="#9aa3b5", lw=0.6, zorder=3))
            ax.text(km[i], -0.68, nombre_corto(red, i), rotation=50, ha="right", va="top",
                    fontsize=7.4 if grande else 6.6, color="#1f2633" if grande else texto_suave,
                    fontweight="bold" if grande else "normal", zorder=3)
        barras = ax.bar(km, np.zeros(red.n), width=0.3, bottom=0.68, color=mapa_cola(0.5), ec="none", zorder=2)
        etiquetas = [ax.text(0, 0, "", fontsize=7, ha="center", va="bottom", color="#1d4f91", zorder=4)
                     for _ in range(3)]
        marcadores = {}
        for sentido, marca, y in ((-1, "<", 0.27), (1, ">", -0.27)):
            for corr in (True, False):
                marcadores[(sentido, corr)] = ax.scatter(
                    [], [], marker=marca, s=120 if corr else 135, zorder=5,
                    edgecolors="#1b1f27" if corr else "#f2c94c", linewidths=0.7 if corr else 1.6)
        ax.text(x0 + 0.1, 3.05, titulo, fontsize=11, fontweight="bold", color="#1f2633", va="bottom")
        reloj_txt = ax.text(x1 - 0.1, 3.05, "", fontsize=16, fontweight="bold", color="#1f2633",
                            ha="right", va="bottom")
        kpi_txt = ax.text(x1 - 0.1, 2.83, "", fontsize=8.5, color=texto_suave, ha="right", va="bottom")
        gotas = None
        if llueve:
            gotas = LineCollection([[(x0, 2.6), (x0 - 0.1, 2.36)]], linewidths=0.9, zorder=6)
            gotas.set_color("#5f8fcf")
            gotas.set_alpha(0.5)
            ax.add_collection(gotas)
        paneles.append((sim, barras, etiquetas, marcadores, reloj_txt, kpi_txt, gotas))
    cax = fig.add_subplot(rejilla[-1])
    barra = fig.colorbar(matplotlib.cm.ScalarMappable(norma, mapa_bus), cax=cax, orientation="horizontal")
    barra.set_label("ocupación del bus  (0 = vacío · 1 = lleno)", fontsize=9, color=texto_suave)
    barra.outline.set_visible(False)
    leyenda = [Line2D([], [], marker=">", ls="", ms=10, mfc="#9fd17a", mec="#1b1f27", label="bus corriente"),
               Line2D([], [], marker=">", ls="", ms=11, mfc="#9fd17a", mec="#f2c94c", mew=1.8, label="bus expreso (borde dorado)"),
               Line2D([], [], marker="s", ls="", ms=8, mfc=mapa_cola(0.5), mec="none", label="pasajeros esperando")]
    ley = fig.legend(handles=leyenda, loc="upper center", ncol=3, frameon=False, fontsize=9,
                     bbox_to_anchor=(0.5, 0.995))
    for t in ley.get_texts():
        t.set_color(texto_suave)
    cuadros = min(len(p[0].cuadros) for p in paneles)

    def dibujar(i):
        for sim, barras, etiquetas, marcadores, reloj_txt, kpi_txt, gotas in paneles:
            t, buses, colas = sim.cuadros[i]
            for barra, h in zip(barras, colas):
                barra.set_height(h * escala)
                barra.set_color(mapa_cola(0.35 + 0.6 * min(h / max(cola_max, 1.0), 1.0)))
            top = np.argsort(colas)[::-1][:3]
            for etq, k in zip(etiquetas, top):
                if colas[k] >= 50:
                    etq.set_position((km[k], 0.7 + colas[k] * escala))
                    etq.set_text(f"{colas[k]:,.0f}")
                else:
                    etq.set_text("")
            for (sentido, corr), sc in marcadores.items():
                sel = [b for b in buses if b[1] == sentido and b[3] == corr]
                y = 0.27 if sentido == -1 else -0.27
                sc.set_offsets(np.array([[b[0], y] for b in sel]).reshape(-1, 2))
                if sel:
                    sc.set_facecolor(mapa_bus(norma([b[2] for b in sel])))
            ocup = np.mean([b[2] for b in buses]) if buses else 0.0
            reloj_txt.set_text(reloj(sim.reloj_inicio, t))
            kpi_txt.set_text(f"buses en vía: {len(buses)}   ·   esperando: {colas.sum():,.0f} pax   ·   "
                             f"ocupación media: {ocup:.0%}")
            if gotas is not None:
                xs = azar.uniform(x0, x1, 170)
                ys = azar.uniform(-1.6, 2.7, 170)
                gotas.set_segments([[(x, y), (x - 0.1, y - 0.24)] for x, y in zip(xs, ys)])
        return []

    anim = animation.FuncAnimation(fig, dibujar, frames=cuadros, interval=intervalo_ms, blit=False)
    plt.close(fig)
    return anim


# ------------------------------------------------- Bloque B: Hessiana y metodos numericos
def gradiente_hessiana(f, T, D, H, L, lam=0.0, kappa=None):
    """Gradiente y diagonal de la Hessiana del Lagrangiano Z(f) + lambda sum T f.

    dZ/df_s     = (c + lambda) T_s - v D_s/(2 f_s^2) - 2 v kappa H_s L_s^2/(Q^2 f_s^3)
    d2Z/df_s^2  = v D_s/f_s^3 + 6 v kappa H_s L_s^2/(Q^2 f_s^4)   (> 0)
    d2Z/df_s df_r = 0 para s != r: la Hessiana es diagonal y definida positiva.
    """
    kappa = PARAMS["kappa"] if kappa is None else kappa
    v, Q = PARAMS["v_tiempo_h"], PARAMS["Q"]
    g = _derivada(f, T, D, H, L, kappa, lam)
    h = v * D / f ** 3 + 6 * v * kappa * H * L ** 2 / (Q ** 2 * f ** 4)
    return g, h


def _lagrangiano(f, T, D, H, L, lam, kappa):
    return sum(_costos(f, T, D, H, L, kappa)) + lam * float((f * T).sum())


def descenso_gradiente(T, D, H, L, lam=0.0, kappa=None, f0=None, iteraciones=20000, tol=1e-9):
    """Descenso de gradiente proyectado sobre f >= L/Q con paso fijo 1/M.

    M es la mayor curvatura en la region factible (la Hessiana decrece con f, asi que su
    maximo esta en f = L/Q): con ese paso el metodo converge para esta funcion convexa.
    Devuelve (f, historia del Lagrangiano por iteracion).
    """
    kappa = PARAMS["kappa"] if kappa is None else kappa
    fmin = L / PARAMS["Q"]
    f = fmin * 1.5 if f0 is None else np.maximum(np.array(f0, dtype=float), fmin)
    _, h_max = gradiente_hessiana(fmin, T, D, H, L, lam, kappa)
    paso = 1.0 / h_max.max()
    historia = [_lagrangiano(f, T, D, H, L, lam, kappa)]
    for _ in range(iteraciones):
        g, _ = gradiente_hessiana(f, T, D, H, L, lam, kappa)
        nuevo = np.maximum(f - paso * g, fmin)
        if np.abs(nuevo - f).max() < tol:
            f = nuevo
            break
        f = nuevo
        historia.append(_lagrangiano(f, T, D, H, L, lam, kappa))
    return f, historia


def metodo_newton(T, D, H, L, lam=0.0, kappa=None, f0=None, iteraciones=100, tol=1e-12):
    """Metodo de Newton proyectado: f <- max(f - g/h, L/Q). Como la Hessiana es diagonal,
    cada servicio se actualiza con su propia curvatura. Devuelve (f, historia)."""
    kappa = PARAMS["kappa"] if kappa is None else kappa
    fmin = L / PARAMS["Q"]
    f = fmin * 1.5 if f0 is None else np.maximum(np.array(f0, dtype=float), fmin)
    historia = [_lagrangiano(f, T, D, H, L, lam, kappa)]
    for _ in range(iteraciones):
        g, h = gradiente_hessiana(f, T, D, H, L, lam, kappa)
        nuevo = np.maximum(f - g / h, fmin)
        if np.abs(nuevo - f).max() < tol:
            f = nuevo
            break
        f = nuevo
        historia.append(_lagrangiano(f, T, D, H, L, lam, kappa))
    return f, historia


# ------------------------------------------------- Sensibilidad de parametros
from contextlib import contextmanager


@contextmanager
def parametros(**cambios):
    """Cambia temporalmente valores de PARAMS (ej. with parametros(c_bus_h=400_000): ...)."""
    previos = {k: PARAMS[k] for k in cambios}
    PARAMS.update(cambios)
    try:
        yield
    finally:
        PARAMS.update(previos)
