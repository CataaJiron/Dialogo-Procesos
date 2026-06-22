"""
base_datos.py — Guarda el historial de cargas en un archivo SQLite.

SQLite no es un "programa" que se instala: es solo un archivo (tablero.db)
que vive en la misma carpeta del programa, como cualquier archivo de Excel.
Python ya trae todo lo necesario para leerlo y escribirlo (librería sqlite3,
viene incluida, no hay que instalar nada adicional).

Aquí se guarda:
  - cada carga de Excel que se sube (con fecha y nombre de archivo)
  - los valores de cada KPI para esa carga (para poder ver el historial)
  - las desviaciones (causa raíz, plan, responsable) que la persona escribe
"""

import sqlite3
import json
from pathlib import Path
from datetime import datetime
from contextlib import contextmanager

RUTA_BD = Path(__file__).parent / "tablero.db"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS cargas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre_archivo TEXT NOT NULL,
    fecha_carga TEXT NOT NULL,
    mes TEXT NOT NULL,            -- '2026-06', util para listar cargas por mes
    fecha_min TEXT,
    fecha_max TEXT,
    cantidad_dias INTEGER
);

CREATE TABLE IF NOT EXISTS kpi_valores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    carga_id INTEGER NOT NULL REFERENCES cargas(id) ON DELETE CASCADE,
    kpi_id TEXT NOT NULL,
    nombre TEXT,
    area TEXT,
    grupo TEXT,
    unidad TEXT,
    real_calculado REAL,
    meta_ppto REAL,
    meta_desafio REAL,
    diferencia_ppto REAL,
    pct_cumplimiento REAL,
    estado TEXT,
    diarios_json TEXT             -- valores dia por dia, guardados como texto JSON
);
CREATE INDEX IF NOT EXISTS idx_kpi_valores_carga ON kpi_valores(carga_id);

CREATE TABLE IF NOT EXISTS desviaciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    carga_id INTEGER REFERENCES cargas(id) ON DELETE SET NULL,
    titulo TEXT NOT NULL,
    area TEXT,
    kpi_id TEXT,
    causa_raiz TEXT DEFAULT '',
    impacto REAL,
    impacto_unidad TEXT,
    plan TEXT DEFAULT '',
    responsable TEXT,
    fecha_compromiso TEXT,
    estado TEXT NOT NULL DEFAULT 'Pendiente',
    creado_en TEXT NOT NULL
);
"""


@contextmanager
def conexion():
    con = sqlite3.connect(RUTA_BD)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def inicializar():
    with conexion() as con:
        con.executescript(ESQUEMA)


def guardar_carga(nombre_archivo, tabla_calculada, fechas):
    """Guarda una nueva carga completa: la fila en 'cargas' y todas las filas
    de KPI en 'kpi_valores'. Devuelve el id de la carga creada."""
    mes = fechas[0][:7] if fechas else None
    with conexion() as con:
        cur = con.execute(
            "INSERT INTO cargas (nombre_archivo, fecha_carga, mes, fecha_min, fecha_max, cantidad_dias) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (nombre_archivo, datetime.now().isoformat(), mes, fechas[0] if fechas else None,
             fechas[-1] if fechas else None, len(fechas)),
        )
        carga_id = cur.lastrowid

        filas = []
        for _, fila in tabla_calculada.iterrows():
            diarios = {f: fila.get(f) for f in fechas if f in fila.index}
            diarios_limpio = {k: (None if _es_nan(v) else v) for k, v in diarios.items()}
            filas.append((
                carga_id, fila["kpi_id"], fila.get("Nombre del KPI"), fila.get("Área"),
                fila.get("Grupo"), fila.get("Unidad"),
                _valor_o_none(fila.get("real_calculado")),
                _valor_o_none(fila.get("meta_ppto")),
                _valor_o_none(fila.get("meta_desafio")),
                _valor_o_none(fila.get("diferencia_ppto")),
                _valor_o_none(fila.get("pct_cumplimiento")),
                fila.get("estado"),
                json.dumps(diarios_limpio),
            ))
        con.executemany(
            "INSERT INTO kpi_valores (carga_id, kpi_id, nombre, area, grupo, unidad, "
            "real_calculado, meta_ppto, meta_desafio, diferencia_ppto, pct_cumplimiento, estado, diarios_json) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            filas,
        )
    return carga_id


def _es_nan(v):
    try:
        return v != v  # NaN no es igual a si mismo
    except Exception:
        return False


def _valor_o_none(v):
    if v is None or _es_nan(v):
        return None
    return float(v)


def listar_cargas():
    with conexion() as con:
        filas = con.execute(
            "SELECT id, nombre_archivo, fecha_carga, mes, fecha_min, fecha_max, cantidad_dias "
            "FROM cargas ORDER BY fecha_carga DESC"
        ).fetchall()
        return [dict(f) for f in filas]


def ultima_carga_id():
    with conexion() as con:
        fila = con.execute("SELECT id FROM cargas ORDER BY fecha_carga DESC LIMIT 1").fetchone()
        return fila["id"] if fila else None


def obtener_kpis_de_carga(carga_id):
    with conexion() as con:
        filas = con.execute("SELECT * FROM kpi_valores WHERE carga_id=?", (carga_id,)).fetchall()
        return [dict(f) for f in filas]


# ---------------------------------------------------------------------------
# Desviaciones
# ---------------------------------------------------------------------------

def listar_desviaciones():
    with conexion() as con:
        filas = con.execute("SELECT * FROM desviaciones ORDER BY id DESC").fetchall()
        return [dict(f) for f in filas]


def crear_desviacion(titulo, area=None, kpi_id=None, impacto=None, impacto_unidad=None,
                      causa_raiz="", plan="", responsable=None, fecha_compromiso=None,
                      estado="Pendiente", carga_id=None):
    with conexion() as con:
        cur = con.execute(
            "INSERT INTO desviaciones (carga_id, titulo, area, kpi_id, causa_raiz, impacto, "
            "impacto_unidad, plan, responsable, fecha_compromiso, estado, creado_en) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (carga_id, titulo, area, kpi_id, causa_raiz, impacto, impacto_unidad, plan,
             responsable, fecha_compromiso, estado, datetime.now().isoformat()),
        )
        return cur.lastrowid


def actualizar_desviacion(desviacion_id, **campos):
    if not campos:
        return
    set_clause = ", ".join(f"{k}=?" for k in campos)
    with conexion() as con:
        con.execute(f"UPDATE desviaciones SET {set_clause} WHERE id=?", (*campos.values(), desviacion_id))


def eliminar_desviacion(desviacion_id):
    with conexion() as con:
        con.execute("DELETE FROM desviaciones WHERE id=?", (desviacion_id,))
