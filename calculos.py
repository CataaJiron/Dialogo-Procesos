"""
calculos.py — Toda la lógica de "qué significan los números".

Regla de comparación (definida por el usuario): el Real (suma de los días
cargados) se compara contra:
  - Ppto. Diario × cantidad de días cargados
  - Desafío Diario × cantidad de días cargados

Ambos "Ppto. Diario" y "Desafío Diario" se escriben a mano en Config_KPI —
el programa NO los calcula ni los promedia, solo los multiplica por la
cantidad de días que efectivamente vienen en Datos_Diarios.

Separar esto en su propio archivo significa que si mañana quieres cambiar
la regla de "cuándo es alerta vs desviación", solo tocas ESTE archivo.
"""

import pandas as pd
from datos import calcular_real_acumulado


def categoria_kpi(unidad):
    """
    Clasifica un KPI como 'volumen' o 'factor' mirando su unidad:
      - Si la unidad tiene un '/' (algo "por" algo, ej: kwh/Ton, MMBTU/KNO3,
        NaNO3/Mg L, Mg/NaNO3) o es un porcentaje (%) -> es un FACTOR o
        RELACIÓN (eficiencia energética, factor de consumo de insumos, o
        una proporción química entre dos componentes) -> categoría 'factor'.
      - Si es una unidad simple (ton, m3, gpl) -> es VOLUMEN o CANTIDAD
        producida/cosechada -> categoría 'volumen'.

    Esto permite separar, en el resumen automático, los problemas de
    producción/volumen (cuánto se hizo) de los problemas de factores y
    relaciones (eficiencia energética, consumo de insumos, proporciones
    químicas) -- son preguntas distintas y no conviene mezclarlas en la
    misma frase.
    """
    if unidad is None or (isinstance(unidad, float) and pd.isna(unidad)):
        return "volumen"
    unidad_texto = str(unidad).strip()
    if "/" in unidad_texto or unidad_texto == "%":
        return "factor"
    return "volumen"


def es_mayor_mejor(fila):
    valor = str(fila.get("¿Mayor es mejor?", "SI")).strip().upper()
    return valor != "NO"


def estado_semaforo(real, meta, mayor_mejor):
    """
    Devuelve 'verde', 'amarillo' o 'rojo' comparando 'real' contra una 'meta'
    (que puede ser Ppto×días o Desafío×días, según se use esta función).
    """
    if real is None or meta is None or pd.isna(real) or pd.isna(meta):
        return "gris"

    diferencia = real - meta
    favorable = diferencia >= 0 if mayor_mejor else diferencia <= 0

    if favorable:
        return "verde"

    tolerancia = abs(meta) * 0.02
    if tolerancia == 0 or abs(diferencia) <= tolerancia:
        return "amarillo"

    return "rojo"


COLOR_HEX = {"verde": "#34C77B", "amarillo": "#E8B931", "rojo": "#E15252", "gris": "#9AABBD"}
ETIQUETA_ESTADO = {"verde": "Cumple", "amarillo": "Alerta", "rojo": "Desviación", "gris": "Sin datos"}


def calcular_indicadores(tabla, fechas):
    """
    A partir de la tabla combinada (Config + Diarios), calcula para cada KPI:
    - real (suma de los días disponibles en Datos_Diarios)
    - meta_ppto = Ppto. Diario × cantidad de días cargados
    - meta_desafio = Desafío Diario × cantidad de días cargados
    - diferencia y % de cumplimiento contra cada meta
    - estado del semáforo (se usa la meta de Ppto. como semáforo principal)

    Devuelve la misma tabla con estas columnas nuevas agregadas.
    """
    tabla = tabla.copy()
    n_dias = len(fechas)

    tabla["real_calculado"] = tabla.apply(lambda f: calcular_real_acumulado(f, fechas), axis=1)
    tabla["mayor_es_mejor_bool"] = tabla.apply(es_mayor_mejor, axis=1)

    tabla["meta_ppto"] = tabla["Ppto. Diario"] * n_dias
    tabla["meta_desafio"] = tabla["Desafío Diario"] * n_dias

    tabla["diferencia_ppto"] = tabla["real_calculado"] - tabla["meta_ppto"]
    tabla["diferencia_desafio"] = tabla["real_calculado"] - tabla["meta_desafio"]

    tabla["pct_cumplimiento_ppto"] = tabla.apply(
        lambda f: (f["real_calculado"] / f["meta_ppto"] * 100)
        if pd.notna(f["real_calculado"]) and pd.notna(f["meta_ppto"]) and f["meta_ppto"] != 0
        else None,
        axis=1,
    )
    tabla["pct_cumplimiento_desafio"] = tabla.apply(
        lambda f: (f["real_calculado"] / f["meta_desafio"] * 100)
        if pd.notna(f["real_calculado"]) and pd.notna(f["meta_desafio"]) and f["meta_desafio"] != 0
        else None,
        axis=1,
    )

    # El semáforo principal del dashboard se basa en el cumplimiento vs. Ppto.
    # (el desafío queda disponible como columna adicional para quien lo quiera ver)
    tabla["estado"] = tabla.apply(
        lambda f: estado_semaforo(f["real_calculado"], f["meta_ppto"], f["mayor_es_mejor_bool"]),
        axis=1,
    )

    # Alias retrocompatibles para el resto del programa (que lee "diferencia"
    # y "pct_cumplimiento" pensando en la meta principal = Ppto.)
    tabla["diferencia"] = tabla["diferencia_ppto"]
    tabla["pct_cumplimiento"] = tabla["pct_cumplimiento_ppto"]

    return tabla


def resumen_cumplimiento(tabla):
    """Cuenta cuántos KPIs están en cada estado. Devuelve un diccionario simple."""
    conteo = tabla["estado"].value_counts().to_dict()
    return {
        "verde": conteo.get("verde", 0),
        "amarillo": conteo.get("amarillo", 0),
        "rojo": conteo.get("rojo", 0),
        "gris": conteo.get("gris", 0),
        "total": len(tabla),
    }


def detectar_desviaciones_automaticas(tabla, maximo=5, categoria=None):
    """
    Mira la tabla de KPIs ya calculada y devuelve, sin que el usuario tenga
    que escribir nada, los indicadores en estado 'rojo' ordenados por el
    tamaño de su diferencia (de mayor a menor problema). Esto es lo que el
    resumen automático usa cuando todavía no hay desviaciones registradas
    a mano en la pestaña 'Desviaciones'.

    Si se pasa 'categoria' ('volumen' o 'factor'), solo se consideran los
    KPIs de esa categoría -- así se pueden generar listas separadas para
    "problemas de producción" vs "problemas de factores/eficiencia".

    Devuelve una lista de diccionarios con la misma forma que una desviación
    manual (titulo, area, impacto, impacto_unidad), para poder reusar el
    mismo texto de resumen sin duplicar lógica.
    """
    en_rojo = tabla[tabla["estado"] == "rojo"].copy()
    if categoria is not None:
        en_rojo = en_rojo[en_rojo["Unidad"].apply(categoria_kpi) == categoria]
    if en_rojo.empty:
        return []

    en_rojo["magnitud"] = en_rojo["diferencia_ppto"].abs()
    en_rojo = en_rojo.sort_values("magnitud", ascending=False)

    detectadas = []
    for _, fila in en_rojo.head(maximo).iterrows():
        detectadas.append({
            "titulo": fila["Nombre del KPI"],
            "area": fila["Área"],
            "impacto": fila["diferencia_ppto"],
            "impacto_unidad": fila["Unidad"],
            "causa_raiz": None,   # una desviación detectada automáticamente
            "plan": None,         # todavía no tiene causa raíz ni plan -- eso
            "automatica": True,   # lo escribe una persona después, si quiere
        })
    return detectadas


def _construir_parrafo(fuente, es_automatico, etiqueta_categoria):
    """Construye un párrafo describiendo las 2 peores desviaciones de una
    lista (ya sea detectada automáticamente o registrada a mano), para una
    categoría específica (volumen o factor). Devuelve None si no hay nada
    que contar en esa categoría."""
    if not fuente:
        return None

    peor = fuente[0]
    signo = "+" if peor["impacto"] > 0 else ""
    verbo = "se detectó automáticamente en" if es_automatico else "registrada es"
    parrafo = (
        f'{etiqueta_categoria}: la mayor desviación {verbo} "{peor["titulo"]}" en '
        f'{peor.get("area") or "el área indicada"}, con una diferencia de '
        f'{signo}{peor["impacto"]:,.0f} {peor.get("impacto_unidad") or ""} respecto al plan. '
    )
    if peor.get("causa_raiz"):
        parrafo += f"Causa raíz: {peor['causa_raiz']}. "
    elif es_automatico:
        parrafo += "Aún sin causa raíz registrada. "

    if len(fuente) > 1:
        segunda = fuente[1]
        signo2 = "+" if segunda["impacto"] > 0 else ""
        parrafo += (
            f'También destaca "{segunda["titulo"]}" en {segunda.get("area") or "el área indicada"} '
            f'con diferencia de {signo2}{segunda["impacto"]:,.0f} {segunda.get("impacto_unidad") or ""}. '
        )
    if len(fuente) > 2:
        parrafo += f"Hay {len(fuente) - 2} indicador(es) adicional(es) de esta categoría en desviación."

    return parrafo


def generar_texto_resumen(tabla, desviaciones, periodo_inicio, periodo_fin):
    """
    Construye el texto del 'Resumen automático del turno', separado en 2
    bloques para no mezclar cosas distintas:

      - PRODUCCIÓN (volumen): toneladas, m3, gpl -- cuánto se hizo.
      - FACTORES Y RELACIONES: kWh/Ton, Fc., % -- qué tan eficiente fue el
        consumo de energía/insumos POR TONELADA. Este número ya viene
        normalizado por producción, así que se compara directo contra su
        propio plan, sin mezclarlo con cuánto se produjo.

    En cada bloque, se prioriza lo que el usuario haya registrado a mano en
    'Desviaciones' (tiene causa raíz); si no hay nada registrado para esa
    categoría, se detecta solo mirando los KPIs en rojo de esa categoría.

    Esto se recalcula CADA VEZ que se abre la pantalla, así que si cambian los
    datos o las desviaciones, el texto se actualiza solo, sin que nadie lo escriba.
    """
    resumen = resumen_cumplimiento(tabla)
    total = resumen["total"]
    ok = resumen["verde"]
    pct_ok = round(ok / total * 100) if total else 0

    encabezado = (
        f"Durante el periodo evaluado ({periodo_inicio} al {periodo_fin}), "
        f"el complejo cerró con {ok} de {total} indicadores dentro de meta ({pct_ok}%)."
    )

    # Separar las desviaciones manuales por categoría, según la unidad del
    # KPI al que corresponden (si existe en la tabla actual)
    unidad_por_titulo = dict(zip(tabla["Nombre del KPI"], tabla["Unidad"]))

    def categoria_de_desviacion_manual(d):
        unidad = unidad_por_titulo.get(d["titulo"])
        return categoria_kpi(unidad)

    manual_volumen = [d for d in desviaciones if d.get("impacto") is not None and categoria_de_desviacion_manual(d) == "volumen"]
    manual_factor = [d for d in desviaciones if d.get("impacto") is not None and categoria_de_desviacion_manual(d) == "factor"]

    manual_volumen.sort(key=lambda d: abs(d["impacto"]), reverse=True)
    manual_factor.sort(key=lambda d: abs(d["impacto"]), reverse=True)

    # Para cada categoría: usar lo manual si existe, sino detectar solo
    fuente_volumen = manual_volumen if manual_volumen else detectar_desviaciones_automaticas(tabla, categoria="volumen")
    es_automatico_volumen = not manual_volumen

    fuente_factor = manual_factor if manual_factor else detectar_desviaciones_automaticas(tabla, categoria="factor")
    es_automatico_factor = not manual_factor

    parrafo_volumen = _construir_parrafo(fuente_volumen, es_automatico_volumen, "Producción")
    parrafo_factor = _construir_parrafo(fuente_factor, es_automatico_factor, "Factores y relaciones")

    partes = [encabezado]
    if parrafo_volumen:
        partes.append(parrafo_volumen)
    if parrafo_factor:
        partes.append(parrafo_factor)
    if not parrafo_volumen and not parrafo_factor:
        partes.append("No se detectaron indicadores en estado de desviación durante este periodo.")

    return "\n\n".join(partes)
