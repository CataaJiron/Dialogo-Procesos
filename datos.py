"""
datos.py — Lectura y preparación de los datos del Tablero KPI.

Este archivo se encarga de UNA SOLA COSA: leer el Excel de 2 hojas y devolver
los datos ya organizados, listos para que el resto del programa los use.

No dibuja nada en pantalla — eso lo hacen otros archivos. Aquí solo hay
funciones de Python normales, como las que ya conoces.
"""

import pandas as pd


def leer_excel(archivo):
    """
    Recibe el archivo Excel subido por el usuario y devuelve dos tablas
    (DataFrames de pandas):

      config   -> una fila por cada KPI, con su nombre, área, presupuesto, etc.
      diarios  -> una fila por cada KPI, con sus valores día por día (columnas = fechas)

    Si el Excel no tiene las hojas esperadas, se avisa con un error claro.
    """
    try:
        hojas = pd.read_excel(archivo, sheet_name=None)
    except Exception as e:
        raise ValueError(f"No se pudo abrir el archivo Excel: {e}")

    if "Config_KPI" not in hojas:
        raise ValueError("Falta la hoja 'Config_KPI' en el archivo.")
    if "Datos_Diarios" not in hojas:
        raise ValueError("Falta la hoja 'Datos_Diarios' en el archivo.")

    config = hojas["Config_KPI"].copy()
    diarios = hojas["Datos_Diarios"].copy()

    # Normalizar nombres de columnas esperados en Config_KPI (por si alguien
    # cambió mayúsculas o espacios al editar el Excel a mano)
    config.columns = [str(c).strip() for c in config.columns]
    diarios.columns = [str(c).strip() for c in diarios.columns]

    columnas_config_necesarias = {"kpi_id", "Nombre del KPI", "Área", "Grupo", "Unidad"}
    faltantes = columnas_config_necesarias - set(config.columns)
    if faltantes:
        raise ValueError(f"A la hoja 'Config_KPI' le faltan columnas: {', '.join(faltantes)}")

    if "kpi_id" not in diarios.columns:
        raise ValueError("A la hoja 'Datos_Diarios' le falta la columna 'kpi_id'")

    # Quitar filas completamente vacías (a veces quedan al editar en Excel)
    config = config.dropna(subset=["kpi_id"]).reset_index(drop=True)
    diarios = diarios.dropna(subset=["kpi_id"]).reset_index(drop=True)

    return config, diarios


def fechas_disponibles(diarios):
    """Devuelve la lista de columnas de Datos_Diarios que son fechas (todas
    las columnas excepto 'kpi_id'), ordenadas de la más antigua a la más nueva."""
    columnas_fecha = [c for c in diarios.columns if c != "kpi_id"]
    return sorted(columnas_fecha)


def validar_un_solo_mes(fechas):
    """
    Revisa que todas las fechas (strings 'YYYY-MM-DD') pertenezcan al mismo
    mes calendario. Si no es así, lanza un error claro indicando qué meses
    se mezclaron, para que el usuario corrija el Excel antes de cargarlo.

    Esto bloquea la carga (no es solo una advertencia) porque comparar un
    periodo que cruza meses contra un presupuesto mensual no tiene sentido.
    """
    if not fechas:
        return

    meses_encontrados = set()
    for f in fechas:
        try:
            anio_mes = f[:7]  # "2026-06-14" -> "2026-06"
        except Exception:
            continue
        meses_encontrados.add(anio_mes)

    if len(meses_encontrados) > 1:
        meses_texto = ", ".join(sorted(meses_encontrados))
        raise ValueError(
            f"Las fechas de 'Datos_Diarios' mezclan más de un mes calendario ({meses_texto}). "
            f"Todas las columnas de fecha de una misma carga deben pertenecer al mismo mes. "
            f"Separa la carga en archivos distintos, uno por mes."
        )


def construir_tabla_unica(config, diarios):
    """
    Junta Config_KPI y Datos_Diarios en una sola tabla (un 'cruce' por kpi_id,
    similar a un VLOOKUP). Cada fila queda con toda la info de un KPI:
    su nombre, área, presupuesto, Y sus valores diarios.

    Devuelve esa tabla combinada, más la lista de columnas de fecha encontradas.
    """
    fechas = fechas_disponibles(diarios)
    validar_un_solo_mes(fechas)

    tabla = config.merge(diarios, on="kpi_id", how="left", suffixes=("", "_dup"))

    # Avisar (vía columna nueva) si algún kpi_id de Config_KPI no tiene datos
    # diarios, o viceversa -- esto ayuda a detectar errores de tipeo en el Excel
    ids_config = set(config["kpi_id"])
    ids_diarios = set(diarios["kpi_id"])
    tabla["_sin_datos_diarios"] = tabla["kpi_id"].apply(lambda k: k not in ids_diarios)

    huerfanos_en_diarios = ids_diarios - ids_config

    return tabla, fechas, huerfanos_en_diarios


def calcular_real_acumulado(fila, fechas):
    """Suma los valores diarios de una fila (KPI) a través de las columnas de
    fecha, ignorando los que estén vacíos. Esto reemplaza al 'Real Mes' que
    traía el Excel de ejemplo como referencia -- se recalcula siempre desde
    los datos diarios, para que sea consistente aunque agregues más días."""
    valores = [fila[f] for f in fechas if pd.notna(fila.get(f))]
    return sum(valores) if valores else None
