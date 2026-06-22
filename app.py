"""
app.py — Programa principal del Tablero KPI (Streamlit).

CÓMO SE EJECUTA:
    streamlit run app.py

Esto abre una página en tu navegador (normalmente http://localhost:8501).

CÓMO ESTÁ ORGANIZADO ESTE ARCHIVO (de arriba a abajo):
  1. Configuración de la página
  2. Carga de datos (subir Excel, o usar la última carga guardada)
  3. Las pestañas del dashboard, cada una como su propia función
  4. El programa principal que junta todo

Los cálculos "de fondo" (leer el Excel, calcular semáforos, guardar en la
base de datos) NO están aquí — están en datos.py, calculos.py y base_datos.py.
Este archivo solo se encarga de DIBUJAR la pantalla.
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import json

import base_datos as bd
from datos import leer_excel, construir_tabla_unica, fechas_disponibles
from calculos import calcular_indicadores, resumen_cumplimiento, generar_texto_resumen, COLOR_HEX, ETIQUETA_ESTADO

# ----------------------------------------------------------------------------
# 1. Configuración de la página
# ----------------------------------------------------------------------------

st.set_page_config(
    page_title="Tablero KPI Operacional",
    page_icon="💧",
    layout="wide",
)

bd.inicializar()

# ----------------------------------------------------------------------------
# Estilo visual "sala de control" — esto es CSS (el lenguaje que define cómo
# se ve una página web). No es Python, pero no necesitas escribirlo: ya está
# armado aquí. Si quieres cambiar un color, busca el código HEX (ej #2FA8C4)
# y reemplázalo por otro. Cada bloque tiene un comentario diciendo qué pinta.
# ----------------------------------------------------------------------------
st.markdown("""
<style>
    /* Fuente monoespaciada para los números, como en un tablero industrial */
    @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600;700&display=swap');

    /* Números de las métricas grandes (st.metric) en fuente mono y más grandes */
    div[data-testid="stMetricValue"] {
        font-family: 'JetBrains Mono', monospace;
        font-size: 1.7rem;
        font-weight: 700;
    }
    div[data-testid="stMetricLabel"] {
        font-size: 0.8rem;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: #9AABBD;
    }

    /* Tarjetas (los bloques con borde que usa st.container(border=True)) con
       un toque de borde izquierdo de color, como "luces de bahía" de sala de
       control. El color por defecto es el acento celeste. */
    div[data-testid="stVerticalBlockBorderWrapper"] {
        border-left: 3px solid #2FA8C4 !important;
        border-radius: 4px !important;
        background-color: #141B24;
    }

    /* Pestañas (Resumen, Procesos, etc.) con mayúsculas y espaciado, look
       más "panel de control" que pestañas normales */
    button[data-baseweb="tab"] {
        text-transform: uppercase;
        font-size: 0.8rem;
        font-weight: 600;
        letter-spacing: 0.04em;
    }

    /* Texto del resumen automático (st.info) con borde celeste a la izquierda */
    div[data-testid="stAlertContainer"] {
        border-left: 3px solid #2FA8C4;
        background-color: rgba(47,168,196,0.08);
    }

    /* Tipografía de los títulos principales, más condensada e industrial */
    h1, h2, h3 {
        font-family: 'Arial Narrow', sans-serif;
        letter-spacing: 0.01em;
        text-transform: uppercase;
    }

    /* Tablas (st.dataframe) con números alineados y fuente mono para que se
       lean como en un panel de instrumentos */
    div[data-testid="stDataFrame"] * {
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.85rem;
    }
</style>
""", unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# 2. Carga de datos: subir Excel nuevo, o continuar con la última carga
# ----------------------------------------------------------------------------

def pantalla_inicial():
    """Se muestra cuando todavía no hay ninguna carga seleccionada en esta sesión."""
    st.title("💧 Tablero KPI Operacional")
    st.caption("Sube el Excel semanal (2 hojas: Config_KPI y Datos_Diarios) para comenzar.")

    archivo = st.file_uploader("Excel del tablero", type=["xlsx", "xlsm"])

    if archivo is not None:
        try:
            config, diarios = leer_excel(archivo)
            tabla, fechas, huerfanos = construir_tabla_unica(config, diarios)
            tabla = calcular_indicadores(tabla, fechas)

            if huerfanos:
                st.warning(
                    f"Aviso: hay {len(huerfanos)} kpi_id en 'Datos_Diarios' que no existen en "
                    f"'Config_KPI', por lo que no se mostrarán: {', '.join(list(huerfanos)[:5])}"
                    + ("..." if len(huerfanos) > 5 else "")
                )

            carga_id = bd.guardar_carga(archivo.name, tabla, fechas)
            st.session_state["carga_id"] = carga_id
            st.success(f"Archivo cargado correctamente: {len(tabla)} indicadores, {len(fechas)} días ({fechas[0]} a {fechas[-1]}).")
            st.rerun()

        except ValueError as e:
            st.error(str(e))
        except Exception as e:
            st.error(f"Ocurrió un error inesperado al procesar el archivo: {e}")

    st.divider()
    cargas_previas = bd.listar_cargas()
    if cargas_previas:
        st.caption("O continúa con una carga anterior:")
        for c in cargas_previas[:8]:
            col1, col2 = st.columns([3, 1])
            with col1:
                st.text(f"{c['nombre_archivo']}  ·  {c['fecha_min']} → {c['fecha_max']}")
            with col2:
                if st.button("Abrir", key=f"abrir_{c['id']}"):
                    st.session_state["carga_id"] = c["id"]
                    st.rerun()


def cargar_datos_de_sesion():
    """Devuelve (tabla, fechas, carga_info) de la carga activa en esta sesión,
    leyendo desde la base de datos (no desde el Excel original — así también
    funciona al reabrir una carga antigua sin tener el archivo a mano)."""
    carga_id = st.session_state.get("carga_id")
    if carga_id is None:
        return None, None, None

    kpis_guardados = bd.obtener_kpis_de_carga(carga_id)
    if not kpis_guardados:
        return None, None, None

    cargas = {c["id"]: c for c in bd.listar_cargas()}
    carga_info = cargas.get(carga_id)

    filas = []
    fechas_set = set()
    for k in kpis_guardados:
        diarios = json.loads(k["diarios_json"]) if k["diarios_json"] else {}
        fechas_set.update(diarios.keys())
        fila = {
            "kpi_id": k["kpi_id"], "Nombre del KPI": k["nombre"], "Área": k["area"],
            "Grupo": k["grupo"], "Unidad": k["unidad"],
            "real_calculado": k["real_calculado"], "meta_ppto": k["meta_ppto"],
            "meta_desafio": k["meta_desafio"], "diferencia_ppto": k["diferencia_ppto"],
            "diferencia": k["diferencia_ppto"], "pct_cumplimiento": k["pct_cumplimiento"],
            "estado": k["estado"],
            **diarios,
        }
        filas.append(fila)

    tabla = pd.DataFrame(filas)
    fechas = sorted(fechas_set)
    return tabla, fechas, carga_info


# ----------------------------------------------------------------------------
# 3. Pestaña: Resumen
# ----------------------------------------------------------------------------

def chip_estado(estado):
    """Devuelve un texto cortito con color para mostrar el semáforo."""
    emojis = {"verde": "🟢", "amarillo": "🟡", "rojo": "🔴", "gris": "⚪"}
    return f"{emojis.get(estado,'⚪')} {ETIQUETA_ESTADO.get(estado,'—')}"


def tarjeta_color(titulo, valor, subtitulo, color_hex):
    """
    Dibuja una 'tarjeta' con una franja de color a la izquierda, como las
    luces de una sala de control. No usa una librería especial: es HTML
    simple escrito directo aquí, con el color puesto a mano según el estado
    (verde/amarillo/rojo) de cada caso. Si quieres cambiar el look, este es
    el lugar — son solo estilos CSS dentro del texto, no lógica de programa.
    """
    st.markdown(f"""
    <div style="
        border-left: 4px solid {color_hex};
        background-color: #141B24;
        border-radius: 4px;
        padding: 14px 18px;
        margin-bottom: 10px;
    ">
        <div style="color:#9AABBD; font-size:0.75rem; text-transform:uppercase; letter-spacing:0.05em;">{titulo}</div>
        <div style="font-family:'JetBrains Mono',monospace; font-size:1.6rem; font-weight:700; color:#EDF1F5;">{valor}</div>
        <div style="color:#9AABBD; font-size:0.8rem; margin-top:2px;">{subtitulo}</div>
    </div>
    """, unsafe_allow_html=True)


def pestaña_resumen(tabla, fechas, carga_info, desviaciones):
    st.subheader("Resumen Ejecutivo de Turno")
    st.caption(f"Periodo: {fechas[0]} → {fechas[-1]}  ·  Archivo: {carga_info['nombre_archivo']}")

    resumen = resumen_cumplimiento(tabla)
    pct_general = round(resumen['verde']/resumen['total']*100) if resumen['total'] else 0

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        color = COLOR_HEX["verde"] if pct_general >= 70 else (COLOR_HEX["amarillo"] if pct_general >= 50 else COLOR_HEX["rojo"])
        tarjeta_color("Cumplimiento general", f"{pct_general}%", f"{resumen['verde']} de {resumen['total']} en meta", color)
    with col2:
        tarjeta_color("Indicadores en meta", f"{resumen['verde']} / {resumen['total']}", "Total monitoreado", COLOR_HEX["verde"])
    with col3:
        color = COLOR_HEX["amarillo"] if resumen["amarillo"] > 0 else COLOR_HEX["verde"]
        tarjeta_color("En alerta", resumen["amarillo"], "Dentro de tolerancia", color)
    with col4:
        color = COLOR_HEX["rojo"] if resumen["rojo"] > 0 else COLOR_HEX["verde"]
        tarjeta_color("En desviación", resumen["rojo"], "Requieren causa raíz y plan", color)

    st.divider()

    st.markdown("##### 🔎 Resumen automático del turno")
    texto = generar_texto_resumen(tabla, desviaciones, fechas[0], fechas[-1])
    st.info(texto)

    st.divider()

    st.markdown("##### Estado por área")
    areas = tabla.groupby("Área").agg(
        total=("kpi_id", "count"),
        verdes=("estado", lambda s: (s == "verde").sum()),
        rojos=("estado", lambda s: (s == "rojo").sum()),
    ).reset_index()

    cols = st.columns(3)
    for i, (_, fila) in enumerate(areas.iterrows()):
        with cols[i % 3]:
            estado_area = "rojo" if fila["rojos"] > 0 else ("verde" if fila["verdes"] == fila["total"] else "amarillo")
            color = COLOR_HEX[estado_area]
            tarjeta_color(fila["Área"], f"{fila['verdes']} / {fila['total']}", f"{ETIQUETA_ESTADO[estado_area]}", color)


# ----------------------------------------------------------------------------
# 4. Pestaña: Procesos (detalle por área)
# ----------------------------------------------------------------------------

def pestaña_procesos(tabla, fechas):
    st.subheader("KPI por Proceso")

    grupos = ["Todos"] + sorted(tabla["Grupo"].dropna().unique().tolist())
    grupo_elegido = st.selectbox("Filtrar por grupo", grupos)

    tabla_filtrada = tabla if grupo_elegido == "Todos" else tabla[tabla["Grupo"] == grupo_elegido]

    for area in tabla_filtrada["Área"].dropna().unique():
        sub = tabla_filtrada[tabla_filtrada["Área"] == area]
        n_rojo = (sub["estado"] == "rojo").sum()
        n_amarillo = (sub["estado"] == "amarillo").sum()
        titulo_estado = "🔴" if n_rojo else ("🟡" if n_amarillo else "🟢")

        with st.expander(f"{titulo_estado}  {area}  —  {len(sub)} indicadores", expanded=(n_rojo > 0)):
            mostrar = sub[["Nombre del KPI", "Unidad", "real_calculado", "meta_ppto", "diferencia_ppto", "pct_cumplimiento", "estado"]].copy()
            mostrar.columns = ["Indicador", "Unidad", "Real", "Plan (Ppto.)", "Diferencia", "% Cumpl.", "Estado"]
            mostrar["Estado"] = mostrar["Estado"].apply(chip_estado)
            mostrar["Real"] = mostrar["Real"].round(2)
            mostrar["Plan (Ppto.)"] = mostrar["Plan (Ppto.)"].round(2)
            mostrar["Diferencia"] = mostrar["Diferencia"].round(2)
            mostrar["% Cumpl."] = mostrar["% Cumpl."].round(1)
            st.dataframe(mostrar, width='stretch', hide_index=True)


# ----------------------------------------------------------------------------
# 5. Pestaña: Comparativo (gráficos Real vs Plan)
# ----------------------------------------------------------------------------

def pestaña_comparativo(tabla, fechas):
    st.subheader("Real vs. Plan")

    opciones = (tabla["Área"] + " · " + tabla["Nombre del KPI"]).tolist()
    elegido = st.selectbox("Selecciona un indicador", opciones)
    fila = tabla.iloc[opciones.index(elegido)]

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Real (suma del periodo)", f"{fila['real_calculado']:,.1f}" if pd.notna(fila['real_calculado']) else "—")
    col2.metric("Meta Ppto.", f"{fila['meta_ppto']:,.1f}" if pd.notna(fila['meta_ppto']) else "—")
    col3.metric("Diferencia", f"{fila['diferencia_ppto']:,.1f}" if pd.notna(fila['diferencia_ppto']) else "—")
    col4.metric("% Cumplimiento", f"{fila['pct_cumplimiento']:.0f}%" if pd.notna(fila['pct_cumplimiento']) else "—")

    valores_diarios = [fila.get(f) for f in fechas]
    ppto_diario_linea = [fila["meta_ppto"] / len(fechas) if pd.notna(fila["meta_ppto"]) else None] * len(fechas)

    fig = go.Figure()
    fig.add_trace(go.Bar(x=fechas, y=valores_diarios, name="Real", marker_color="#2FA8C4"))
    fig.add_trace(go.Scatter(x=fechas, y=ppto_diario_linea, name="Ppto. Diario", line=dict(color="#9AABBD", dash="dash")))
    fig.update_layout(height=380, margin=dict(t=30, b=10), legend=dict(orientation="h", y=1.1))
    st.plotly_chart(fig, width='stretch')


# ----------------------------------------------------------------------------
# 6. Pestaña: Desviaciones
# ----------------------------------------------------------------------------

def pestaña_desviaciones(tabla, carga_id):
    st.subheader("Gestión de Desviaciones")

    with st.expander("➕ Nueva desviación"):
        with st.form("nueva_desviacion", clear_on_submit=True):
            titulo = st.text_input("Título")
            col1, col2 = st.columns(2)
            with col1:
                area = st.selectbox("Área (opcional)", [""] + sorted(tabla["Área"].dropna().unique().tolist()))
                impacto = st.number_input("Impacto (número, opcional)", value=0.0, step=1.0)
            with col2:
                impacto_unidad = st.text_input("Unidad del impacto (ej: ton)")
                responsable = st.text_input("Responsable")
            enviado = st.form_submit_button("Crear desviación")
            if enviado and titulo.strip():
                bd.crear_desviacion(
                    titulo=titulo.strip(), area=area or None,
                    impacto=impacto if impacto != 0 else None,
                    impacto_unidad=impacto_unidad or None,
                    responsable=responsable or None, carga_id=carga_id,
                )
                st.success("Desviación creada.")
                st.rerun()

    desviaciones = bd.listar_desviaciones()
    if not desviaciones:
        st.caption("Aún no hay desviaciones registradas.")
        return

    for d in desviaciones:
        with st.container(border=True):
            col1, col2 = st.columns([3, 1])
            with col1:
                st.markdown(f"**{d['titulo']}**")
                st.caption(d.get("area") or "—")
            with col2:
                if d.get("impacto") is not None:
                    st.metric("Impacto", f"{d['impacto']:,.0f} {d.get('impacto_unidad') or ''}")

            causa = st.text_area("Causa raíz", value=d.get("causa_raiz") or "", key=f"causa_{d['id']}")
            plan = st.text_area("Plan de acción", value=d.get("plan") or "", key=f"plan_{d['id']}")

            col3, col4, col5 = st.columns(3)
            with col3:
                responsable = st.text_input("Responsable", value=d.get("responsable") or "", key=f"resp_{d['id']}")
            with col4:
                fecha_compromiso = st.text_input("Fecha compromiso (AAAA-MM-DD)", value=d.get("fecha_compromiso") or "", key=f"fecha_{d['id']}")
            with col5:
                estado = st.selectbox("Estado", ["Pendiente", "En proceso", "Cerrado"],
                                       index=["Pendiente", "En proceso", "Cerrado"].index(d.get("estado", "Pendiente")),
                                       key=f"estado_{d['id']}")

            col_guardar, col_borrar = st.columns([1, 1])
            with col_guardar:
                if st.button("Guardar cambios", key=f"guardar_{d['id']}"):
                    bd.actualizar_desviacion(d["id"], causa_raiz=causa, plan=plan, responsable=responsable,
                                              fecha_compromiso=fecha_compromiso, estado=estado)
                    st.success("Guardado.")
                    st.rerun()
            with col_borrar:
                if st.button("Eliminar", key=f"borrar_{d['id']}"):
                    bd.eliminar_desviacion(d["id"])
                    st.rerun()


# ----------------------------------------------------------------------------
# 7. Pestaña: Ranking (top desviaciones por impacto)
# ----------------------------------------------------------------------------

def pestaña_ranking():
    st.subheader("Top Desviaciones del Periodo")

    desviaciones = bd.listar_desviaciones()
    con_impacto = [d for d in desviaciones if d.get("impacto") is not None]
    con_impacto.sort(key=lambda d: abs(d["impacto"]), reverse=True)

    if not con_impacto:
        st.caption("Aún no hay desviaciones con impacto cuantificado.")
        return

    df = pd.DataFrame(con_impacto)[["titulo", "area", "impacto", "impacto_unidad", "estado"]]
    df.columns = ["Desviación", "Área", "Impacto", "Unidad", "Estado"]

    fig = px.bar(df, x="Impacto", y="Desviación", orientation="h", color="Impacto",
                 color_continuous_scale=["#34C77B", "#E8B931", "#E15252"])
    fig.update_layout(height=max(300, 60 * len(df)), margin=dict(t=20))
    st.plotly_chart(fig, width='stretch')

    st.dataframe(df, width='stretch', hide_index=True)


# ----------------------------------------------------------------------------
# 8. Programa principal
# ----------------------------------------------------------------------------

def main():
    if "carga_id" not in st.session_state:
        pantalla_inicial()
        return

    tabla, fechas, carga_info = cargar_datos_de_sesion()

    if tabla is None:
        # La carga guardada en sesión ya no existe o no tiene datos: volver al inicio
        del st.session_state["carga_id"]
        pantalla_inicial()
        return

    with st.sidebar:
        st.markdown("### 💧 Tablero KPI")
        st.caption(f"Carga activa: {carga_info['nombre_archivo']}")
        st.caption(f"Periodo: {fechas[0]} → {fechas[-1]}")
        if st.button("📤 Subir otro Excel"):
            del st.session_state["carga_id"]
            st.rerun()

        cargas_previas = bd.listar_cargas()
        if len(cargas_previas) > 1:
            st.divider()
            st.caption("Historial de cargas")
            ids_ordenados = [c["id"] for c in cargas_previas]
            etiquetas = {c["id"]: f"{c['nombre_archivo']} ({c['fecha_min']}→{c['fecha_max']}) · carga #{c['id']}" for c in cargas_previas}
            indice_actual = ids_ordenados.index(carga_info["id"]) if carga_info["id"] in ids_ordenados else 0
            id_elegido = st.selectbox("Ver otra carga", ids_ordenados, index=indice_actual, format_func=lambda i: etiquetas[i])
            if id_elegido != carga_info["id"]:
                st.session_state["carga_id"] = id_elegido
                st.rerun()

    desviaciones = bd.listar_desviaciones()

    tab1, tab2, tab3, tab4, tab5 = st.tabs(["📊 Resumen", "🏭 Procesos", "📈 Comparativo", "⚠️ Desviaciones", "🏆 Ranking"])
    with tab1:
        pestaña_resumen(tabla, fechas, carga_info, desviaciones)
    with tab2:
        pestaña_procesos(tabla, fechas)
    with tab3:
        pestaña_comparativo(tabla, fechas)
    with tab4:
        pestaña_desviaciones(tabla, carga_info["id"])
    with tab5:
        pestaña_ranking()


if __name__ == "__main__":
    main()
