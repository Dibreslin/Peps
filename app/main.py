import streamlit as st
import pandas as pd
from datetime import datetime, date, timedelta
from supabase import create_client

# ============================================
# CONFIGURACIÓN
# ============================================
st.set_page_config(
    page_title="PEP'S - Gestión de Consultorios",
    page_icon="🧠",
    layout="wide"
)

# ============================================
# CSS PERSONALIZADO - REDUCIR ESPACIOS
# ============================================
st.markdown("""
<style>
    .block-container {
        padding-top: 2rem !important;
        padding-bottom: 0.5rem !important;
        padding-left: 1rem !important;
        padding-right: 1rem !important;
    }
    h1 { font-size: 1.3rem !important; margin-top: 0.5rem !important; margin-bottom: 0.2rem !important; }
    h2 { font-size: 1.1rem !important; margin-top: 0.3rem !important; margin-bottom: 0.2rem !important; }
    h3 { font-size: 0.95rem !important; margin-top: 0.2rem !important; margin-bottom: 0.1rem !important; }
    .stElementContainer { margin-bottom: 0.2rem !important; }
    .stDataFrame { font-size: 0.8rem !important; }
    .stMetric { padding: 0.2rem !important; }
    .stForm { padding: 0.3rem !important; }
    section[data-testid="stSidebar"] { padding-top: 0.5rem !important; }
    .stColumns { gap: 0.3rem !important; }
    hr { margin: 0.3rem 0 !important; }
</style>
""", unsafe_allow_html=True)

# ============================================
# INICIALIZACIÓN
# ============================================
if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "user" not in st.session_state:
    st.session_state.user = None
if "user_name" not in st.session_state:
    st.session_state.user_name = ""
if "contador_seleccion" not in st.session_state:
    st.session_state.contador_seleccion = 0
if "contador_grilla" not in st.session_state:
    st.session_state.contador_grilla = 0


def notificar_y_refrescar(mensaje, tipo="success"):
    """Muestra una notificación después del rerun que actualiza la grilla."""
    st.session_state["peps_mensaje_pendiente"] = {"mensaje": mensaje, "tipo": tipo}
    st.rerun()


# ============================================
# CONEXIÓN A SUPABASE POR SESIÓN
# ============================================
try:
    SUPABASE_URL = st.secrets["SUPABASE_URL"]
    SUPABASE_KEY = st.secrets["SUPABASE_KEY"]

    # Cada sesión de Streamlit mantiene su propio cliente.
    if "supabase_client" not in st.session_state:
        st.session_state.supabase_client = create_client(
            SUPABASE_URL,
            SUPABASE_KEY
        )

    supabase = st.session_state.supabase_client

    # Los mensajes se conservan a través del rerun que refresca los datos.
    mensaje_pendiente = st.session_state.pop("peps_mensaje_pendiente", None)
    if mensaje_pendiente:
        tipo_mensaje = mensaje_pendiente.get("tipo", "success")
        if tipo_mensaje == "success":
            st.toast(mensaje_pendiente["mensaje"], icon="✅")
            st.success(mensaje_pendiente["mensaje"])
        elif tipo_mensaje == "warning":
            st.warning(mensaje_pendiente["mensaje"])
        else:
            st.info(mensaje_pendiente["mensaje"])

except Exception as e:
    st.error(f"❌ Error de conexión: {str(e)}")
    st.stop()



# ============================================
# FUNCIONES DE AUDITORÍA
# ============================================


def get_contexto_usuario():
    """
    Identifica al usuario autenticado y obtiene su contexto interno.
    No utiliza el email como mecanismo de identificación.
    """
    try:
        auth_user_id = st.session_state.get("auth_user_id")

        if not st.session_state.get("authenticated") or not auth_user_id:
            return None

        response = (
            supabase.table("usuarios")
            .select(
                "id_usuario, id_organizacion, email, nombre, apellido, rol"
            )
            .eq("auth_user_id", auth_user_id)
            .is_("fecha_caducacion", "null")
            .execute()
        )

        if len(response.data) != 1:
            return None

        usuario = response.data[0]

        contexto = {
            "id_usuario": usuario["id_usuario"],
            "id_organizacion": usuario["id_organizacion"],
            "email": usuario["email"],
            "nombre": usuario["nombre"],
            "apellido": usuario["apellido"],
            "rol": usuario["rol"],
            "id_profesional": None
        }

        if usuario["rol"] == "profesional":
            profesional = (
                supabase.table("profesionales")
                .select("id_profesional")
                .eq("id_usuario", usuario["id_usuario"])
                .eq("id_organizacion", usuario["id_organizacion"])
                .is_("fecha_caducacion", "null")
                .execute()
            )

            if len(profesional.data) != 1:
                return None

            contexto["id_profesional"] = (
                profesional.data[0]["id_profesional"]
            )

        elif usuario["rol"] != "admin":
            return None

        return contexto

    except Exception as e:
        st.error(f"Error identificando al usuario: {str(e)}")
        return None


def get_usuario_actual():
    """Obtiene el ID interno del usuario autenticado."""
    contexto = get_contexto_usuario()
    return contexto["id_usuario"] if contexto else None


def get_org_id():
    """Obtiene la organización del usuario autenticado."""
    contexto = get_contexto_usuario()
    return contexto["id_organizacion"] if contexto else None





def insertar_con_auditoria(tabla, data):
    """
    Inserta únicamente pacientes o turnos del profesional autenticado.
    La validación se realiza en la aplicación y nuevamente mediante RLS.
    """
    contexto = get_contexto_usuario()

    if not contexto or contexto["rol"] != "profesional":
        raise Exception("Solo un profesional autenticado puede insertar datos.")

    if tabla not in ("pacientes", "turnos"):
        raise Exception(f"Tabla no habilitada para inserción: {tabla}")

    if str(data.get("id_organizacion")) != str(contexto["id_organizacion"]):
        raise Exception("La organización no coincide con la sesión.")

    if str(data.get("id_profesional")) != str(contexto["id_profesional"]):
        raise Exception("El profesional no coincide con la sesión.")

    datos_insertar = data.copy()
    datos_insertar["fecha_alta"] = datetime.now().isoformat()
    datos_insertar["usuario_alta"] = contexto["id_usuario"]

    return supabase.table(tabla).insert(datos_insertar).execute()


def obtener_activos(tabla, columnas="*"):
    """
    Obtiene solo los registros activos (fecha_caducacion IS NULL)
    """
    try:
        response = supabase.table(tabla)\
            .select(columnas)\
            .is_("fecha_caducacion", "null")\
            .execute()
        return response
    except Exception as e:
        raise e


# ============================================
# FUNCIONES DE AUTENTICACIÓN
# ============================================

def do_login(email, password):
    try:
        response = supabase.auth.sign_in_with_password({
            "email": email,
            "password": password
        })

        if response.user and response.session:
            st.session_state.authenticated = True
            st.session_state.user = response.user.email
            st.session_state.auth_user_id = response.user.id
            st.session_state.user_name = (
                response.user.email.split("@")[0].capitalize()
            )
            return True

        return False

    except Exception as e:
        st.error(f"❌ Error de login: {str(e)}")
        return False


def do_logout():
    try:
        supabase.auth.sign_out()
    except Exception as e:
        st.warning(f"No se pudo cerrar la sesión de Auth: {str(e)}")

    st.session_state.authenticated = False
    st.session_state.user = None
    st.session_state.auth_user_id = None
    st.session_state.user_name = ""

    # Descartar el cliente para evitar reutilizar su estado.
    st.session_state.pop("supabase_client", None)

    st.rerun()


# ============================================
# FUNCIÓN cancelar_turno_y_reprogramar
# ============================================

def cancelar_turno_y_reprogramar(turno_id, motivo="Cancelado por el profesional"):
    """
    Cancela un turno y libera su horario mediante una operación
    transaccional en Supabase.
    """
    try:
        contexto = get_contexto_usuario()

        if not contexto or contexto["rol"] != "profesional":
            return {"error": "No hay un profesional autenticado"}

        response = supabase.rpc(
            "cancelar_turno_profesional",
            {
                "p_turno_id": str(turno_id),
                "p_motivo": motivo
            }
        ).execute()

        resultado = response.data

        if isinstance(resultado, dict) and resultado.get("success"):
            st.session_state.pop("turno_seleccionado", None)

            return {
                "success": True,
                "message": "Turno cancelado y horario liberado correctamente",
                "turno_original": resultado["turno_original"],
                "nuevo_turno": resultado["nuevo_turno"],
                "cancelacion_tardia": resultado["cancelacion_tardia"]
            }

        return {"error": "Supabase no confirmó la cancelación"}

    except Exception as e:
        return {"error": str(e)}





def generar_turnos_masivos(
    profesional_id, org_id, dias_seleccionados,
    hora_inicio, hora_fin, duracion, intervalo,
    fecha_desde, fecha_hasta
):
    """
    Genera horarios disponibles para el profesional autenticado.
    Evita superposiciones con turnos ya existentes.
    """
    contexto = get_contexto_usuario()
    if not contexto or contexto["rol"] != "profesional":
        return {"error": "Solo un profesional autenticado puede generar horarios."}

    if (str(profesional_id) != str(contexto["id_profesional"]) or
            str(org_id) != str(contexto["id_organizacion"])):
        return {"error": "El profesional o consultorio no coincide con la sesión."}

    if (duracion <= 0 or intervalo < 0 or hora_inicio >= hora_fin
            or fecha_desde > fecha_hasta):
        return {"error": "Los parámetros de generación no son válidos."}

    dias_map = {
        "Lunes": 0, "Martes": 1, "Miércoles": 2, "Jueves": 3,
        "Viernes": 4, "Sábado": 5, "Domingo": 6
    }
    dias_numeros = {dias_map[d] for d in dias_seleccionados if d in dias_map}
    creados = 0
    existentes = 0
    errores = []
    feriados = feriados_nacionales_argentina(fecha_desde.year)
    for anio in range(fecha_desde.year + 1, fecha_hasta.year + 1):
        feriados.update(feriados_nacionales_argentina(anio))
    dias_feriados_omitidos = 0

    fecha_actual = fecha_desde
    while fecha_actual <= fecha_hasta:
        if fecha_actual.weekday() in dias_numeros and fecha_actual in feriados:
            dias_feriados_omitidos += 1
        elif fecha_actual.weekday() in dias_numeros:
            inicio_dt = datetime.combine(fecha_actual, hora_inicio)
            fin_dt = datetime.combine(fecha_actual, hora_fin)

            while inicio_dt + timedelta(minutes=duracion) <= fin_dt:
                slot_inicio = inicio_dt.time()
                slot_fin = (inicio_dt + timedelta(minutes=duracion)).time()

                try:
                    ocupados = (
                        supabase.table("turnos")
                        .select("id_turno")
                        .eq("id_organizacion", org_id)
                        .eq("id_profesional", profesional_id)
                        .eq("fecha", fecha_actual.isoformat())
                        .is_("fecha_caducacion", "null")
                        .neq("estado", "cancelado")
                        .lt("hora_inicio", slot_fin.strftime("%H:%M:%S"))
                        .gt("hora_fin", slot_inicio.strftime("%H:%M:%S"))
                        .execute()
                    )

                    if ocupados.data:
                        existentes += 1
                    else:
                        data = {
                            "id_organizacion": org_id,
                            "id_profesional": profesional_id,
                            "fecha": fecha_actual.isoformat(),
                            "hora_inicio": slot_inicio.strftime("%H:%M:%S"),
                            "hora_fin": slot_fin.strftime("%H:%M:%S"),
                            "duracion_minutos": duracion,
                            "estado": "disponible",
                            "origen": "manual"
                        }
                        insertar_con_auditoria("turnos", data)
                        creados += 1

                except Exception as e:
                    errores.append(
                        f"{fecha_actual.isoformat()} "
                        f"{slot_inicio.strftime('%H:%M')}: {str(e)}"
                    )

                # El intervalo se agrega después de cada sesión; no se crea un turno durante ese descanso.
                inicio_dt += timedelta(minutes=duracion + intervalo)

        fecha_actual += timedelta(days=1)

    return {
        "creados": creados,
        "existentes": existentes,
        "dias_feriados_omitidos": dias_feriados_omitidos,
        "errores": errores
    }


def calcular_pascua(anio):
    """Calcula el Domingo de Pascua (algoritmo gregoriano)."""
    a = anio % 19
    b = anio // 100
    c = anio % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = ((h + l - 7 * m + 114) % 31) + 1
    return date(anio, mes, dia)


def feriados_nacionales_argentina(anio):
    """Devuelve feriados nacionales por fecha; no incluye días no laborables optativos."""
    feriados = {
        date(anio, 1, 1): "Año Nuevo",
        date(anio, 3, 24): "Día Nacional de la Memoria por la Verdad y la Justicia",
        date(anio, 4, 2): "Día del Veterano y de los Caídos en la Guerra de Malvinas",
        date(anio, 5, 1): "Día del Trabajador",
        date(anio, 5, 25): "Revolución de Mayo",
        date(anio, 6, 20): "Paso a la Inmortalidad del General Manuel Belgrano",
        date(anio, 7, 9): "Día de la Independencia",
        date(anio, 12, 8): "Inmaculada Concepción de María",
        date(anio, 12, 25): "Navidad",
    }
    pascua = calcular_pascua(anio)
    feriados[pascua - timedelta(days=48)] = "Carnaval"
    feriados[pascua - timedelta(days=47)] = "Carnaval"
    feriados[pascua - timedelta(days=2)] = "Viernes Santo"

    # Feriados trasladables según Ley 27.399, art. 6.
    trasladables = [
        (6, 17, "Paso a la Inmortalidad del General Martín Miguel de Güemes"),
        (8, 17, "Paso a la Inmortalidad del General José de San Martín"),
        (10, 12, "Día del Respeto a la Diversidad Cultural"),
        (11, 20, "Día de la Soberanía Nacional"),
    ]
    for mes, dia, nombre in trasladables:
        original = date(anio, mes, dia)
        if original.weekday() in (1, 2):  # martes o miércoles: lunes anterior
            fecha_feriado = original - timedelta(days=original.weekday())
        elif original.weekday() in (3, 4):  # jueves o viernes: lunes siguiente
            fecha_feriado = original + timedelta(days=7-original.weekday())
        elif original.weekday() == 0:
            fecha_feriado = original
        else:
            # Sábado/domingo: el traslado requiere decisión de la autoridad.
            fecha_feriado = original
        feriados[fecha_feriado] = nombre

    # Día no laborable con fines turísticos fijado oficialmente para 2026.
    if anio == 2026:
        feriados[date(2026, 12, 7)] = "Día no laborable con fines turísticos"
    return feriados


# ============================================
# FUNCIONES PARA OBTENER DATOS
# ============================================

def get_pacientes():
    """Obtiene únicamente los pacientes asignados al profesional autenticado."""
    try:
        contexto = get_contexto_usuario()

        if not contexto or contexto["rol"] != "profesional":
            return pd.DataFrame()

        response = (
            supabase.table("pacientes")
            .select("*")
            .eq("id_organizacion", contexto["id_organizacion"])
            .eq("id_profesional", contexto["id_profesional"])
            .is_("fecha_caducacion", "null")
            .order("apellido")
            .execute()
        )

        return pd.DataFrame(response.data) if response.data else pd.DataFrame()

    except Exception as e:
        st.error(f"Error al obtener pacientes: {str(e)}")
        return pd.DataFrame()


def get_turnos_hoy():
    """Obtiene los turnos del día del profesional autenticado."""
    try:
        contexto = get_contexto_usuario()

        if not contexto or contexto["rol"] != "profesional":
            return pd.DataFrame()

        hoy = date.today().strftime("%Y-%m-%d")

        response = (
            supabase.table("turnos")
            .select("*, pacientes(nombre, apellido)")
            .eq("id_organizacion", contexto["id_organizacion"])
            .eq("id_profesional", contexto["id_profesional"])
            .eq("fecha", hoy)
            .is_("fecha_caducacion", "null")
            .execute()
        )

        if response.data:
            df = pd.DataFrame(response.data)
            df["paciente_nombre"] = df["pacientes"].apply(
                lambda x: (
                    f"{x['nombre']} {x['apellido']}"
                    if isinstance(x, dict) and x
                    else "Sin asignar"
                )
            )
            return df

        return pd.DataFrame()

    except Exception as e:
        st.error(f"Error al obtener turnos de hoy: {str(e)}")
        return pd.DataFrame()


def get_disponibilidades():
    """Obtiene las disponibilidades del profesional autenticado."""
    try:
        contexto = get_contexto_usuario()

        if not contexto or contexto["rol"] != "profesional":
            return pd.DataFrame()

        response = (
            supabase.table("disponibilidades")
            .select("*")
            .eq("id_profesional", contexto["id_profesional"])
            .is_("fecha_caducacion", "null")
            .execute()
        )

        return pd.DataFrame(response.data) if response.data else pd.DataFrame()

    except Exception as e:
        st.error(f"Error al obtener disponibilidades: {str(e)}")
        return pd.DataFrame()

# ============================================
# LOGIN
# ============================================
if not st.session_state.authenticated:
    st.title("🧠 PEP'S - Sistema de Gestión")
    st.subheader("Iniciar Sesión")
    
    with st.form("login_form"):
        email = st.text_input("📧 Email", placeholder="admin@peps.com")
        password = st.text_input("🔑 Contraseña", type="password", placeholder="••••••••")
        
        if st.form_submit_button("🚀 Ingresar", use_container_width=True, type="primary"):
            if do_login(email, password):
                st.success("✅ Sesión iniciada")
                st.rerun()
    
    st.stop()


# ============================================
# MENÚ PRINCIPAL
# ============================================
contexto = get_contexto_usuario()

if not contexto:
    st.error("No se pudo validar el usuario o su cuenta.")
    st.stop()


st.sidebar.title("🧠 PEP'S")
st.sidebar.divider()
st.sidebar.write(f"👋 **{st.session_state.user_name}**")
st.sidebar.caption(f"📧 {st.session_state.user}")
st.sidebar.caption(f"Rol: {contexto['rol'].capitalize()}")
st.sidebar.caption("Versión: turnos-v1 | 27/11/2026")
st.sidebar.divider()

if st.sidebar.button("🚪 Cerrar Sesión", use_container_width=True):
    do_logout()

if contexto["rol"] == "profesional":
    opciones_menu = [
        "📅 Dashboard",
        "👤 Pacientes",
        "📆 Turnos",
        "💰 Pagos",
        "💲 Tarifas",
        "🏥 Obras Sociales",
        "⏰ Disponibilidad"
    ]
elif contexto["rol"] == "admin":
    opciones_menu = ["📊 Administración"]
else:
    st.error("Rol sin permisos para acceder a PEP'S.")
    st.stop()

menu = st.sidebar.radio(
    "📋 Navegación",
    opciones_menu,
    index=0
)

# Defensa de interfaz: el rol se valida antes de ejecutar cualquier módulo.
# La seguridad definitiva también debe estar aplicada mediante RLS en Supabase.
if contexto["rol"] == "admin" and menu != "📊 Administración":
    st.error("El administrador no tiene acceso a módulos operativos.")
    st.stop()

if contexto["rol"] == "profesional" and menu == "📊 Administración":
    st.error("No tenés permisos para acceder a la administración de plataforma.")
    st.stop()

# ============================================
# DASHBOARD
# ============================================
if menu == "📅 Dashboard":
    st.title("📅 Dashboard")
    st.caption(f"📆 {datetime.now().strftime('%A, %d de %B de %Y')}")
    
    pacientes_df = get_pacientes()
    turnos_df = get_turnos_hoy()
    disponibilidad_df = get_disponibilidades()
    
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("👥 Pacientes", len(pacientes_df))
    with col2:
        st.metric("📆 Turnos Hoy", len(turnos_df))
    with col3:
        st.metric("⏰ Horarios", len(disponibilidad_df))
    with col4:
        st.metric("💰 Ingresos", "$ 0")
    
    st.divider()
    st.subheader("📋 Turnos de Hoy")
    if not turnos_df.empty:
        st.dataframe(turnos_df[["hora_inicio", "paciente_nombre", "estado"]], use_container_width=True, hide_index=True)
    else:
        st.info("No hay turnos para hoy")

# ============================================
# PACIENTES
# ============================================
elif menu == "👤 Pacientes":
    st.title("👤 Gestión de Pacientes")
    
    tab1, tab2 = st.tabs(["📋 Lista de Pacientes", "➕ Nuevo Paciente"])
    
    with tab1:
        df = get_pacientes()
        if not df.empty:
            columnas = ["nombre", "apellido", "tipo_documento", "nro_documento", "telefono", "email"]
            st.dataframe(df[columnas], use_container_width=True, hide_index=True)
        else:
            st.info("No hay pacientes registrados")
    
    with tab2:
        with st.form("nuevo_paciente"):
            col1, col2 = st.columns(2)
            with col1:
                nombre = st.text_input("Nombre *")
                apellido = st.text_input("Apellido *")
                tipo_doc = st.selectbox("Tipo de Documento", ["DNI", "LC", "LE", "Pasaporte", "CI"])
                nro_doc = st.text_input("Número de Documento *")
            with col2:
                telefono = st.text_input("Teléfono")
                email = st.text_input("Email")
                fecha_nac = st.date_input(
                    "Fecha de Nacimiento",
                    value=None,
                    min_value=date(1900, 1, 1),
                    max_value=date.today(),
                    format="DD/MM/YYYY"
                )
            
            if st.form_submit_button("💾 Guardar Paciente"):
                if nombre and apellido and nro_doc:
                    contexto_actual = get_contexto_usuario()
                    if (not contexto_actual or contexto_actual["rol"] != "profesional"
                            or not contexto_actual.get("id_profesional")):
                        st.error("❌ No se pudo validar el profesional de la sesión")
                        st.stop()
                    org_id = contexto_actual["id_organizacion"]
                    
                    try:
                        data = {
                            "id_organizacion": org_id,
                            "id_profesional": contexto_actual["id_profesional"],
                            "nombre": nombre,
                            "apellido": apellido,
                            "tipo_documento": tipo_doc,
                            "nro_documento": nro_doc,
                            "telefono": telefono,
                            "email": email,
                            "fecha_nacimiento": fecha_nac.isoformat() if fecha_nac else None
                        }
                        insertar_con_auditoria("pacientes", data)
                        notificar_y_refrescar("Paciente guardado correctamente.")
                    except Exception as e:
                        error_msg = str(e)
                        if "duplicate key" in error_msg or "uk_paciente_org_doc" in error_msg:
                            st.warning("⚠️ **Ya existe un paciente con ese DNI** en el sistema. Verificá los datos.")
                        else:
                            st.error(f"❌ Error: {error_msg}")
                else:
                    st.warning("⚠️ Completá los campos obligatorios (*)")

# ============================================
# TURNOS
# ============================================
elif menu == "📆 Turnos":
    st.title("📆 Gestión de Turnos")

    contexto_actual = get_contexto_usuario()
    if (not contexto_actual or contexto_actual["rol"] != "profesional"
            or not contexto_actual.get("id_profesional")
            or not contexto_actual.get("id_organizacion")):
        st.error("No se pudo validar el profesional de la sesión.")
        st.stop()

    profesional_id = contexto_actual["id_profesional"]
    org_id_contexto = contexto_actual["id_organizacion"]

    st.caption("Agenda y asignación de pacientes. Los datos se limitan al profesional autenticado.")

    # Vistas de agenda: día, semana o período personalizado.
    col1, col2, col3 = st.columns([1.2, 1.5, 1.3])
    with col1:
        vista_agenda = st.selectbox(
            "Vista", ["Día", "Semana", "Mes", "Período"], key="turnos_vista_agenda"
        )
    with col2:
        fecha_referencia = st.date_input(
            "Fecha de referencia", value=date.today(), key="turnos_fecha_referencia"
        )
    with col3:
        estado_filtro_turnos = st.selectbox(
            "Estado",
            ["todos", "disponible", "programado", "confirmado", "realizado", "cancelado"],
            key="turnos_estado_filtro"
        )

    if vista_agenda == "Día":
        fecha_desde_turnos = fecha_referencia
        fecha_hasta_turnos = fecha_referencia
    elif vista_agenda == "Semana":
        fecha_desde_turnos = fecha_referencia - timedelta(days=fecha_referencia.weekday())
        fecha_hasta_turnos = fecha_desde_turnos + timedelta(days=6)
    elif vista_agenda == "Mes":
        fecha_desde_turnos = fecha_referencia.replace(day=1)
        if fecha_desde_turnos.month == 12:
            primer_dia_mes_siguiente = fecha_desde_turnos.replace(
                year=fecha_desde_turnos.year + 1, month=1, day=1
            )
        else:
            primer_dia_mes_siguiente = fecha_desde_turnos.replace(
                month=fecha_desde_turnos.month + 1, day=1
            )
        fecha_hasta_turnos = primer_dia_mes_siguiente - timedelta(days=1)
    else:
        col_desde, col_hasta = st.columns(2)
        with col_desde:
            fecha_desde_turnos = st.date_input(
                "Desde", value=fecha_referencia, key="turnos_fecha_desde_personalizado"
            )
        with col_hasta:
            fecha_hasta_turnos = st.date_input(
                "Hasta", value=fecha_referencia + timedelta(days=30),
                key="turnos_fecha_hasta_personalizado"
            )

    st.caption(
        f"Período mostrado: {fecha_desde_turnos.strftime('%d/%m/%Y')} al "
        f"{fecha_hasta_turnos.strftime('%d/%m/%Y')}"
    )

    if fecha_desde_turnos > fecha_hasta_turnos:
        st.warning("La fecha inicial no puede ser posterior a la fecha final.")
    else:
        try:
            consulta_turnos = (
                supabase.table("turnos")
                .select("*, pacientes(nombre, apellido)")
                .eq("id_organizacion", org_id_contexto)
                .eq("id_profesional", profesional_id)
                .gte("fecha", fecha_desde_turnos.isoformat())
                .lte("fecha", fecha_hasta_turnos.isoformat())
                .is_("fecha_caducacion", "null")
                .order("fecha")
                .order("hora_inicio")
            )
            if estado_filtro_turnos != "todos":
                consulta_turnos = consulta_turnos.eq("estado", estado_filtro_turnos)

            respuesta_turnos = consulta_turnos.execute()
            filas_turnos = respuesta_turnos.data or []

            if filas_turnos:
                df_turnos = pd.DataFrame(filas_turnos)
                df_turnos["paciente_nombre"] = df_turnos["pacientes"].apply(
                    lambda x: (
                        f"{x.get('nombre', '')} {x.get('apellido', '')}".strip()
                        if isinstance(x, dict) and x else "Sin asignar"
                    )
                )
                pacientes_filtro = [{"id": "todos", "nombre": "Todos los pacientes"}]
                pacientes_vistos = (
                    df_turnos[["id_paciente", "paciente_nombre"]]
                    .dropna(subset=["id_paciente"])
                    .drop_duplicates(subset=["id_paciente"])
                    .sort_values("paciente_nombre")
                )
                for _, paciente_fila in pacientes_vistos.iterrows():
                    pacientes_filtro.append({
                        "id": paciente_fila["id_paciente"],
                        "nombre": paciente_fila["paciente_nombre"]
                    })
                paciente_filtro = st.selectbox(
                    "Paciente", options=pacientes_filtro,
                    format_func=lambda x: x["nombre"],
                    key="turnos_filtro_paciente",
                )
                if paciente_filtro["id"] != "todos":
                    df_turnos = df_turnos[
                        df_turnos["id_paciente"].astype(str) == str(paciente_filtro["id"])
                    ].copy()

                if df_turnos.empty:
                    st.info("No hay turnos para el paciente y los filtros seleccionados.")
                    st.stop()

                # Estado financiero de cada turno realizado: se calcula desde sesiones e imputaciones.
                turnos_ids = df_turnos["id_turno"].dropna().astype(str).tolist()
                sesiones_agenda = []
                imputado_por_sesion_agenda = {}
                sesion_por_turno_agenda = {}
                try:
                    if turnos_ids:
                        sesiones_agenda = (
                            supabase.table("sesiones")
                            .select("id_sesion, id_turno, importe_previsto, moneda_prevista")
                            .in_("id_turno", turnos_ids)
                            .eq("id_profesional", profesional_id)
                            .is_("fecha_caducacion", "null")
                            .execute().data or []
                        )
                    ids_sesiones_agenda = [str(x["id_sesion"]) for x in sesiones_agenda]
                    if ids_sesiones_agenda:
                        imputaciones_agenda = (
                            supabase.table("pagos_imputaciones")
                            .select("id_sesion, importe")
                            .in_("id_sesion", ids_sesiones_agenda)
                            .eq("id_profesional", profesional_id)
                            .is_("fecha_caducacion", "null")
                            .execute().data or []
                        )
                        for imp_agenda in imputaciones_agenda:
                            sid = str(imp_agenda["id_sesion"])
                            imputado_por_sesion_agenda[sid] = (
                                imputado_por_sesion_agenda.get(sid, 0.0)
                                + float(imp_agenda.get("importe") or 0)
                            )
                    for sesion_agenda in sesiones_agenda:
                        sesion_por_turno_agenda[str(sesion_agenda["id_turno"])] = sesion_agenda
                except Exception as e:
                    st.error(f"No se pudo calcular el estado de cobro de la agenda: {e}")
                    st.stop()

                def estado_cobro_turno(fila_turno):
                    if str(fila_turno.get("estado", "")).lower() not in ("realizado", "realizada"):
                        return "—", "—", "—"
                    ses = sesion_por_turno_agenda.get(str(fila_turno.get("id_turno")))
                    if not ses:
                        return "Sin sesión", "—", "—"
                    previsto = ses.get("importe_previsto")
                    if previsto is None:
                        return "Sin tarifa", "—", "—"
                    previsto = float(previsto)
                    imputado = imputado_por_sesion_agenda.get(str(ses["id_sesion"]), 0.0)
                    saldo = max(0.0, previsto - imputado)
                    moneda = ses.get("moneda_prevista") or "ARS"
                    if saldo <= 0.005:
                        estado = "Cobrado totalmente"
                    elif imputado > 0.005:
                        estado = "Cobrado parcialmente"
                    else:
                        estado = "Pendiente de cobro"
                    return estado, f"{moneda} {imputado:,.2f}", f"{moneda} {saldo:,.2f}"

                estados_cobro_agenda = df_turnos.apply(estado_cobro_turno, axis=1)
                df_turnos["estado_cobro"] = [x[0] for x in estados_cobro_agenda]
                df_turnos["importe_imputado"] = [x[1] for x in estados_cobro_agenda]
                df_turnos["saldo_pendiente"] = [x[2] for x in estados_cobro_agenda]

                if vista_agenda == "Mes":
                    st.subheader("Resumen diario del mes (días con turnos)")
                    dias_mes = pd.DataFrame({
                        "Fecha": pd.date_range(
                            start=fecha_desde_turnos, end=fecha_hasta_turnos, freq="D"
                        )
                    })
                    dias_semana_es = {
                        0: "Lunes", 1: "Martes", 2: "Miércoles",
                        3: "Jueves", 4: "Viernes", 5: "Sábado", 6: "Domingo"
                    }
                    dias_mes["Día"] = dias_mes["Fecha"].dt.weekday.map(dias_semana_es)
                    conteo_diario = (
                        df_turnos.assign(
                            fecha_dt=pd.to_datetime(df_turnos["fecha"]).dt.normalize()
                        )
                        .groupby("fecha_dt")
                        .size()
                        .rename("Turnos")
                        .reset_index()
                        .rename(columns={"fecha_dt": "Fecha"})
                    )
                    resumen_mes = dias_mes.merge(conteo_diario, on="Fecha", how="left")
                    resumen_mes["Turnos"] = resumen_mes["Turnos"].fillna(0).astype(int)
                    resumen_mes["Fecha"] = resumen_mes["Fecha"].dt.strftime("%d/%m/%Y")
                    resumen_mes = resumen_mes[resumen_mes["Turnos"] > 0]
                    st.dataframe(
                        resumen_mes,
                        use_container_width=True,
                        hide_index=True
                    )

                df_agenda = df_turnos[
                    ["fecha", "hora_inicio", "hora_fin", "paciente_nombre", "estado",
                     "estado_cobro", "importe_imputado", "saldo_pendiente"]
                ].copy()
                df_agenda.columns = [
                    "Fecha", "Inicio", "Fin", "Paciente", "Estado prestación",
                    "Estado de cobro", "Imputado", "Saldo pendiente"
                ]
                st.dataframe(
                    df_agenda,
                    use_container_width=True,
                    hide_index=True
                )
                st.caption(f"Total de turnos encontrados: {len(df_turnos)}")

                # Selección inequívoca de un turno para operar.
                opciones_turnos = []
                for _, fila in df_turnos.iterrows():
                    paciente_label = fila["paciente_nombre"]
                    opciones_turnos.append({
                        "id": fila["id_turno"],
                        "label": (
                            f"{fila['fecha']} | {str(fila['hora_inicio'])[:5]} | "
                            f"{paciente_label} | {fila['estado']}"
                        )
                    })

                st.divider()
                st.subheader("Acciones sobre un turno")
                turno_elegido = st.selectbox(
                    "Seleccioná el turno",
                    options=opciones_turnos,
                    format_func=lambda x: x["label"],
                    key="turnos_accion_seleccion"
                )
                turno_seleccionado_df = df_turnos[
                    df_turnos["id_turno"] == turno_elegido["id"]
                ]
                if not turno_seleccionado_df.empty:
                    turno_actual = turno_seleccionado_df.iloc[0]
                    estado_actual = turno_actual["estado"]

                    # Vista previa de la tarifa que la RPC guardará como importe previsto.
                    # La tarifa se vuelve a validar en servidor al registrar la prestación.
                    fecha_turno_tarifa = str(turno_actual.get("fecha") or "")[:10]
                    tarifa_aplicable = None
                    tarifa_consulta_ok = False
                    try:
                        tarifas_turno = (
                            supabase.table("precios")
                            .select("importe, moneda, fecha_desde, fecha_hasta")
                            .eq("id_organizacion", org_id_contexto)
                            .eq("id_profesional", profesional_id)
                            .is_("id_espacio", "null")
                            .is_("fecha_caducacion", "null")
                            .lte("fecha_desde", fecha_turno_tarifa)
                            .execute().data or []
                        )
                        tarifas_aplicables = [
                            t for t in tarifas_turno
                            if not t.get("fecha_hasta")
                            or str(t["fecha_hasta"])[:10] >= fecha_turno_tarifa
                        ]
                        if len(tarifas_aplicables) == 1:
                            tarifa_aplicable = tarifas_aplicables[0]
                            tarifa_consulta_ok = True
                            st.success(
                                f"Importe previsto para esta prestación: "
                                f'{tarifa_aplicable.get("moneda") or "ARS"} '
                                f'{float(tarifa_aplicable.get("importe") or 0):,.2f}. '
                                "Este importe se guardará en la sesión al registrarla."
                            )
                            st.caption(
                                "El importe cobrado se mantiene independiente y no se registra "
                                "al confirmar que la prestación fue realizada."
                            )
                        elif len(tarifas_aplicables) > 1:
                            st.error(
                                "Hay tarifas superpuestas para la fecha de este turno. "
                                "No se puede registrar la prestación hasta corregirlas."
                            )
                        else:
                            st.warning(
                                f"No hay tarifa particular vigente para {fecha_turno_tarifa}. "
                                "Registrá una tarifa antes de finalizar la prestación."
                            )
                    except Exception as e:
                        st.error(f"No se pudo validar la tarifa de la prestación: {e}")

                    col_accion1, col_accion2, col_accion3 = st.columns(3)

                    with col_accion1:
                        st.markdown("**Asignar paciente**")
                        if estado_actual == "disponible":
                            pacientes_turnos = get_pacientes()
                            if not pacientes_turnos.empty:
                                pacientes_turnos = pacientes_turnos.sort_values(
                                    ["apellido", "nombre"]
                                )
                                paciente_id = st.selectbox(
                                    "Paciente",
                                    options=pacientes_turnos["id_paciente"].tolist(),
                                    format_func=lambda pid: (
                                        f"{pacientes_turnos.loc[pacientes_turnos['id_paciente'] == pid, 'apellido'].iloc[0]}, "
                                        f"{pacientes_turnos.loc[pacientes_turnos['id_paciente'] == pid, 'nombre'].iloc[0]}"
                                    ),
                                    key="turnos_paciente_a_asignar"
                                )
                                if st.button(
                                    "Asignar y programar",
                                    type="primary",
                                    key="turnos_btn_asignar"
                                ):
                                    try:
                                        actualizacion = (
                                            supabase.table("turnos")
                                            .update({
                                                "id_paciente": paciente_id,
                                                "estado": "programado"
                                            })
                                            .eq("id_turno", turno_elegido["id"])
                                            .eq("id_organizacion", org_id_contexto)
                                            .eq("id_profesional", profesional_id)
                                            .eq("estado", "disponible")
                                            .is_("fecha_caducacion", "null")
                                            .select("id_turno")
                                            .execute()
                                        )
                                        if actualizacion.data:
                                            notificar_y_refrescar("Paciente asignado y turno programado.")
                                        else:
                                            st.warning(
                                                "El turno ya no está disponible. Actualizá la agenda."
                                            )
                                    except Exception as e:
                                        st.error(f"No se pudo asignar el paciente: {str(e)}")
                            else:
                                st.info("Todavía no hay pacientes activos para asignar.")
                        else:
                            st.info(
                                "La asignación solo está habilitada para horarios disponibles. "
                                f"Estado actual: {estado_actual}."
                            )

                    with col_accion2:
                        st.markdown("**Cancelar y liberar horario**")
                        if estado_actual == "programado":
                            motivo_turno = st.text_input(
                                "Motivo (opcional)",
                                key="turnos_motivo_cancelacion"
                            )
                            if st.button(
                                "Cancelar turno",
                                key="turnos_btn_cancelar"
                            ):
                                with st.spinner("Procesando cancelación..."):
                                    resultado_cancelacion = cancelar_turno_y_reprogramar(
                                        turno_elegido["id"],
                                        motivo_turno or "Cancelado por el profesional"
                                    )
                                if resultado_cancelacion.get("error"):
                                    st.error(resultado_cancelacion["error"])
                                elif resultado_cancelacion.get("success"):
                                    notificar_y_refrescar(
                                        "Turno cancelado y horario liberado correctamente."
                                    )
                                else:
                                    st.error("Supabase no confirmó la cancelación.")
                        else:
                            st.info(
                                "La cancelación transaccional está habilitada únicamente "
                                "para turnos en estado programado."
                            )

                    with col_accion3:
                        st.markdown("**Registrar prestación**")
                        if estado_actual == "programado":
                            st.caption(
                                "Confirma que la sesión se realizó. No registra ni imputa un cobro."
                            )
                            if st.button(
                                "Registrar sesión realizada",
                                type="primary",
                                key="turnos_btn_registrar_sesion",
                                disabled=not tarifa_consulta_ok
                            ):
                                try:
                                    with st.spinner("Registrando sesión realizada..."):
                                        resultado_sesion = supabase.rpc(
                                            "peps_registrar_sesion_realizada",
                                            {"p_id_turno": str(turno_elegido["id"])}
                                        ).execute()
                                    if resultado_sesion.data:
                                        id_sesion_creada = resultado_sesion.data
                                        if isinstance(id_sesion_creada, list) and id_sesion_creada:
                                            id_sesion_creada = id_sesion_creada[0]
                                        if isinstance(id_sesion_creada, dict):
                                            id_sesion_creada = id_sesion_creada.get("id_sesion") or id_sesion_creada.get("peps_registrar_sesion_realizada")
                                        st.session_state["peps_sesion_pendiente_cobro"] = str(id_sesion_creada)
                                        notificar_y_refrescar(
                                            "Sesión realizada registrada. Completá el cobro en esta misma pantalla."
                                        )
                                    else:
                                        st.error(
                                            "Supabase no confirmó el registro de la sesión. "
                                            "Actualizá la agenda y verificá el estado."
                                        )
                                except Exception as e:
                                    st.error(
                                        f"No se pudo registrar la sesión realizada: {str(e)}"
                                    )
                        elif estado_actual in ("realizado", "realizada"):
                            # Recuperación: si la prestación ya se registró pero el formulario
                            # de cobro no llegó a mostrarse, permitir abrirlo desde el turno.
                            try:
                                sesiones_turno_realizado = (
                                    supabase.table("sesiones")
                                    .select("id_sesion, importe_previsto, moneda_prevista")
                                    .eq("id_turno", turno_elegido["id"])
                                    .eq("id_profesional", profesional_id)
                                    .is_("fecha_caducacion", "null")
                                    .limit(1)
                                    .execute().data or []
                                )
                                if sesiones_turno_realizado:
                                    sesion_turno_accion = sesiones_turno_realizado[0]
                                    sid_accion = str(sesion_turno_accion["id_sesion"])
                                    imputaciones_accion = (
                                        supabase.table("pagos_imputaciones")
                                        .select("importe")
                                        .eq("id_sesion", sid_accion)
                                        .eq("id_profesional", profesional_id)
                                        .is_("fecha_caducacion", "null")
                                        .execute().data or []
                                    )
                                    total_imputado_accion = sum(
                                        float(x.get("importe") or 0) for x in imputaciones_accion
                                    )
                                    previsto_accion = sesion_turno_accion.get("importe_previsto")
                                    moneda_accion = sesion_turno_accion.get("moneda_prevista") or "ARS"
                                    if previsto_accion is None:
                                        st.warning("La prestación está registrada, pero no tiene tarifa prevista. El cobro debe registrarse desde Pagos como crédito.")
                                    else:
                                        saldo_accion = max(0.0, float(previsto_accion) - total_imputado_accion)
                                        st.success("La prestación ya está registrada.")
                                        if saldo_accion <= 0.005:
                                            st.success(f"Cobrado totalmente · {moneda_accion} {total_imputado_accion:,.2f} / {float(previsto_accion):,.2f}")
                                        else:
                                            estado_cobro_accion = "Cobrado parcialmente" if total_imputado_accion > 0.005 else "Pendiente de cobro"
                                            st.info(f"{estado_cobro_accion} · Imputado: {moneda_accion} {total_imputado_accion:,.2f} · Saldo: {moneda_accion} {saldo_accion:,.2f}")
                                            if st.session_state.get("peps_sesion_pendiente_cobro") != sid_accion:
                                                if st.button(
                                                    "Registrar cobro de esta sesión",
                                                    type="primary",
                                                    key="turnos_btn_abrir_cobro_sesion_realizada"
                                                ):
                                                    st.session_state["peps_sesion_pendiente_cobro"] = sid_accion
                                                    st.rerun()
                                else:
                                    st.warning(
                                        "El turno figura realizado, pero no se encontró su sesión. "
                                        "No vuelvas a registrar la prestación; revisaremos el vínculo."
                                    )
                            except Exception as e:
                                st.error(f"No se pudo recuperar la sesión realizada: {e}")
                        else:
                            st.info(
                                "El registro de sesión realizada solo está habilitado "
                                "para turnos en estado programado."
                            )

                        # Si se acaba de registrar una sesión realizada, completar el cobro aquí mismo.
                        sesion_cobro_pendiente = st.session_state.get("peps_sesion_pendiente_cobro")
                        if sesion_cobro_pendiente:
                            try:
                                consulta_sesion_cobro = (
                                    supabase.table("sesiones")
                                    .select("id_sesion, id_paciente, fecha, importe_previsto, moneda_prevista")
                                    .eq("id_sesion", sesion_cobro_pendiente)
                                    .eq("id_profesional", profesional_id)
                                    .is_("fecha_caducacion", "null")
                                    .limit(1).execute().data or []
                                )
                                if consulta_sesion_cobro:
                                    sesion_cobro = consulta_sesion_cobro[0]
                                    paciente_cobro = (
                                        supabase.table("pacientes")
                                        .select("id_paciente, nombre, apellido")
                                        .eq("id_paciente", sesion_cobro["id_paciente"])
                                        .eq("id_organizacion", org_id_contexto)
                                        .eq("id_profesional", profesional_id)
                                        .is_("fecha_caducacion", "null")
                                        .limit(1).execute().data or []
                                    )
                                    if paciente_cobro:
                                        paciente_cobro = paciente_cobro[0]
                                        moneda_sesion = sesion_cobro.get("moneda_prevista") or "ARS"
                                        importe_sesion = float(sesion_cobro.get("importe_previsto") or 0)
                                        imputaciones_sesion_cobro = (
                                            supabase.table("pagos_imputaciones")
                                            .select("importe")
                                            .eq("id_sesion", sesion_cobro["id_sesion"])
                                            .eq("id_profesional", profesional_id)
                                            .is_("fecha_caducacion", "null")
                                            .execute().data or []
                                        )
                                        total_imputado_sesion_cobro = sum(
                                            float(x.get("importe") or 0) for x in imputaciones_sesion_cobro
                                        )
                                        saldo_sesion_cobro = max(0.0, importe_sesion - total_imputado_sesion_cobro)
                                        st.success(
                                            f"Sesión realizada registrada. Ahora podés cargar el cobro de "
                                            f"{paciente_cobro.get('apellido', '')}, {paciente_cobro.get('nombre', '')}."
                                        )
                                        with st.container(border=True):
                                            st.subheader("💳 Registrar cobro de esta sesión")
                                            st.caption(
                                                f"Sesión del {sesion_cobro.get('fecha')} · "
                                                f"Previsto: {moneda_sesion} {importe_sesion:,.2f} · "
                                                f"Imputado: {moneda_sesion} {total_imputado_sesion_cobro:,.2f} · "
                                                f"Saldo: {moneda_sesion} {saldo_sesion_cobro:,.2f}"
                                            )
                                            with st.form("form_cobro_inmediato_sesion_v1"):
                                                col_fc, col_ic = st.columns(2)
                                                with col_fc:
                                                    fecha_cobro_inmediato = st.date_input("Fecha del cobro", value=date.today())
                                                with col_ic:
                                                    importe_cobro_inmediato = st.number_input(
                                                        f"Importe recibido ({moneda_sesion})", min_value=0.01,
                                                        value=max(0.01, saldo_sesion_cobro), step=500.0, format="%.2f"
                                                    )
                                                medio_cobro_inmediato = st.selectbox(
                                                    "Medio de pago", ["Efectivo", "Transferencia", "Débito", "Crédito", "Mercado Pago", "Otro"]
                                                )
                                                imputar_inmediato = st.checkbox(
                                                    "Imputar este cobro a la sesión recién realizada", value=True,
                                                    help="Se imputará hasta cubrir el importe pendiente. Cualquier excedente quedará como crédito."
                                                )
                                                guardar_cobro_inmediato = st.form_submit_button(
                                                    "Guardar cobro" , type="primary", use_container_width=True
                                                )
                                            if guardar_cobro_inmediato:
                                                try:
                                                    alta_cobro = supabase.table("pagos").insert({
                                                        "id_organizacion": org_id_contexto,
                                                        "id_paciente": paciente_cobro["id_paciente"],
                                                        "id_profesional": profesional_id,
                                                        "fecha_pago": fecha_cobro_inmediato.isoformat(),
                                                        "importe": float(importe_cobro_inmediato),
                                                        "moneda": moneda_sesion,
                                                        "forma_pago": medio_cobro_inmediato,
                                                        "observaciones": f"Cobro de sesión del {sesion_cobro.get('fecha')}",
                                                        "usuario_alta": contexto_actual["id_usuario"]
                                                    }).select("id_pago").execute()
                                                    if not alta_cobro.data:
                                                        raise Exception("Supabase no devolvió el identificador del cobro.")
                                                    id_pago_nuevo = alta_cobro.data[0]["id_pago"]
                                                    mensaje_cobro = "Cobro registrado."
                                                    if imputar_inmediato and saldo_sesion_cobro > 0:
                                                        importe_imputar = min(float(importe_cobro_inmediato), saldo_sesion_cobro)
                                                        try:
                                                            supabase.rpc("peps_imputar_pago", {
                                                                "p_id_pago": id_pago_nuevo,
                                                                "p_id_sesion": sesion_cobro["id_sesion"],
                                                                "p_importe": importe_imputar
                                                            }).execute()
                                                            mensaje_cobro += f" Se imputaron {moneda_sesion} {importe_imputar:,.2f}."
                                                            if float(importe_cobro_inmediato) > importe_imputar:
                                                                mensaje_cobro += " El excedente quedó como crédito disponible."
                                                        except Exception as e:
                                                            mensaje_cobro += (
                                                                " El cobro quedó registrado como crédito, pero la imputación "
                                                                f"no se pudo completar: {e}"
                                                            )
                                                    elif importe_sesion <= 0:
                                                        mensaje_cobro += " La sesión no tiene tarifa; el cobro quedó como crédito."
                                                    else:
                                                        mensaje_cobro += " El importe quedó como crédito disponible sin imputar."
                                                    st.session_state.pop("peps_sesion_pendiente_cobro", None)
                                                    notificar_y_refrescar(mensaje_cobro)
                                                except Exception as e:
                                                    st.error(f"No se pudo registrar el cobro: {e}")
                                            if st.button("Ahora no; dejar la sesión sin cobrar", key="btn_omitir_cobro_sesion"):
                                                st.session_state.pop("peps_sesion_pendiente_cobro", None)
                                                st.info("La sesión quedó realizada. Podés registrar el cobro más tarde desde Pagos.")
                                                st.rerun()
                                else:
                                    st.warning("No se encontró la sesión pendiente de cobro. Podés registrar el pago desde Pagos.")
                                    if st.button("Cerrar aviso de cobro", key="btn_cerrar_aviso_cobro"):
                                        st.session_state.pop("peps_sesion_pendiente_cobro", None)
                                        st.rerun()
                            except Exception as e:
                                st.error(f"No se pudo preparar el cobro de la sesión: {e}")


                    st.caption(
                        "No se ofrece un selector libre de estados: las transiciones deben "
                        "respetar las reglas de negocio y la función SQL vigente."
                    )
            else:
                st.info("No hay turnos para los filtros seleccionados.")

        except Exception as e:
            st.error(f"Error al cargar o gestionar la agenda: {str(e)}")

# ============================================
# PAGOS
# ============================================
elif menu == "💰 Pagos":
    st.title("💰 Gestión de Pagos")
    st.caption("Cuenta corriente por paciente: cobros recibidos, sesiones pendientes, imputaciones y crédito disponible.")

    contexto_actual = get_contexto_usuario()
    if (not contexto_actual or contexto_actual["rol"] != "profesional"
            or not contexto_actual.get("id_profesional")):
        st.error("No se pudo validar el profesional de la sesión.")
        st.stop()

    org_id = contexto_actual["id_organizacion"]
    profesional_id = contexto_actual["id_profesional"]
    usuario_id = contexto_actual["id_usuario"]

    try:
        pacientes_pago = (
            supabase.table("pacientes")
            .select("id_paciente, nombre, apellido, nro_documento")
            .eq("id_organizacion", org_id)
            .eq("id_profesional", profesional_id)
            .is_("fecha_caducacion", "null")
            .order("apellido").order("nombre")
            .execute().data or []
        )
        pagos_registrados = (
            supabase.table("pagos")
            .select("id_pago, id_paciente, fecha_pago, importe, moneda, forma_pago, observaciones, fecha_alta")
            .eq("id_organizacion", org_id)
            .eq("id_profesional", profesional_id)
            .is_("fecha_caducacion", "null")
            .order("fecha_pago", desc=True).order("fecha_alta", desc=True)
            .execute().data or []
        )
        sesiones_realizadas = (
            supabase.table("sesiones")
            .select("id_sesion, id_paciente, fecha, hora_inicio, importe_previsto, moneda_prevista, estado")
            .eq("id_profesional", profesional_id)
            .eq("estado", "realizada")
            .is_("fecha_caducacion", "null")
            .order("fecha", desc=True)
            .execute().data or []
        )
        imputaciones = (
            supabase.table("pagos_imputaciones")
            .select("id_imputacion, id_pago, id_sesion, id_paciente, importe, fecha_imputacion")
            .eq("id_organizacion", org_id)
            .eq("id_profesional", profesional_id)
            .is_("fecha_caducacion", "null")
            .execute().data or []
        )
    except Exception as e:
        st.error(f"No se pudieron cargar los datos de cuenta corriente: {e}")
        st.stop()

    pacientes_por_id = {p["id_paciente"]: p for p in pacientes_pago}
    imputado_por_pago = {}
    imputado_por_sesion = {}
    for imp in imputaciones:
        imputado_por_pago[imp["id_pago"]] = imputado_por_pago.get(imp["id_pago"], 0) + float(imp["importe"])
        imputado_por_sesion[imp["id_sesion"]] = imputado_por_sesion.get(imp["id_sesion"], 0) + float(imp["importe"])

    tab_registrar, tab_cuenta, tab_imputar, tab_cobros = st.tabs([
        "➕ Registrar cobro", "📒 Cuenta corriente", "🔗 Imputar cobro", "📋 Historial de cobros"
    ])

    with tab_registrar:
        st.subheader("Nuevo cobro recibido")
        if not pacientes_pago:
            st.info("Todavía no hay pacientes activos asignados a este profesional.")
        else:
            opciones_pacientes = {
                f'{p["apellido"]}, {p["nombre"]} · DNI {p.get("nro_documento") or "s/d"}': p
                for p in pacientes_pago
            }
            with st.form("form_registrar_pago_v2"):
                paciente_label = st.selectbox("Paciente", list(opciones_pacientes.keys()))
                col_fecha, col_importe, col_moneda = st.columns([1, 1, 0.8])
                with col_fecha:
                    fecha_pago = st.date_input("Fecha del cobro", value=date.today())
                with col_importe:
                    importe_pago = st.number_input("Importe", min_value=0.01, value=1000.0, step=500.0, format="%.2f")
                with col_moneda:
                    moneda_pago = st.selectbox("Moneda", ["ARS", "USD"])
                forma_pago = st.selectbox("Medio de pago", ["Efectivo", "Transferencia", "Débito", "Crédito", "Mercado Pago", "Otro"])
                observaciones_pago = st.text_area("Observaciones (opcional)", max_chars=1000)
                confirmar_pago = st.form_submit_button("Guardar cobro", type="primary", use_container_width=True)
            if confirmar_pago:
                paciente_sel = opciones_pacientes[paciente_label]
                try:
                    datos_pago = {
                        "id_organizacion": org_id,
                        "id_paciente": paciente_sel["id_paciente"],
                        "id_profesional": profesional_id,
                        "fecha_pago": fecha_pago.isoformat(),
                        "importe": float(importe_pago),
                        "moneda": moneda_pago,
                        "forma_pago": forma_pago,
                        "observaciones": observaciones_pago.strip() or None,
                        "usuario_alta": usuario_id
                    }
                    supabase.table("pagos").insert(datos_pago).execute()
                    notificar_y_refrescar("Cobro registrado correctamente. El importe queda como crédito hasta imputarlo a una sesión.")
                except Exception as e:
                    st.error(f"No se pudo registrar el cobro: {e}")

    with tab_cuenta:
        st.subheader("Estado de cuenta por paciente")
        if not pacientes_pago:
            st.info("No hay pacientes activos.")
        else:
            opciones_cuenta = {f'{p["apellido"]}, {p["nombre"]}': p["id_paciente"] for p in pacientes_pago}
            paciente_cuenta_label = st.selectbox("Paciente", list(opciones_cuenta.keys()), key="cuenta_paciente")
            paciente_cuenta_id = opciones_cuenta[paciente_cuenta_label]
            sesiones_p = [x for x in sesiones_realizadas if x.get("id_paciente") == paciente_cuenta_id]
            pagos_p = [x for x in pagos_registrados if x.get("id_paciente") == paciente_cuenta_id]
            moneda_totales = {}
            for pago in pagos_p:
                moneda = pago.get("moneda") or "ARS"
                moneda_totales.setdefault(moneda, {"recibido": 0.0, "imputado": 0.0})
                moneda_totales[moneda]["recibido"] += float(pago["importe"])
                moneda_totales[moneda]["imputado"] += imputado_por_pago.get(pago["id_pago"], 0.0)
            for sesion in sesiones_p:
                moneda = sesion.get("moneda_prevista") or "ARS"
                moneda_totales.setdefault(moneda, {"recibido": 0.0, "imputado": 0.0, "deuda": 0.0})
                moneda_totales[moneda].setdefault("deuda", 0.0)
                if sesion.get("importe_previsto") is not None:
                    moneda_totales[moneda]["deuda"] += max(0.0, float(sesion["importe_previsto"]) - imputado_por_sesion.get(sesion["id_sesion"], 0.0))
            if moneda_totales:
                cols = st.columns(len(moneda_totales))
                for col, (moneda, tot) in zip(cols, sorted(moneda_totales.items())):
                    with col:
                        st.metric(f"Cobrado ({moneda})", f'{tot["recibido"]:,.2f}')
                        st.metric(f'Crédito sin aplicar ({moneda})', f'{tot["recibido"] - tot["imputado"]:,.2f}')
                        st.metric(f'Deuda de sesiones ({moneda})', f'{tot.get("deuda", 0.0):,.2f}')
            filas_cta = []
            for sesion in sesiones_p:
                previsto = sesion.get("importe_previsto")
                aplicado = imputado_por_sesion.get(sesion["id_sesion"], 0.0)
                filas_cta.append({
                    "Fecha": sesion.get("fecha"),
                    "Hora": str(sesion.get("hora_inicio") or "")[:5],
                    "Concepto": "Sesión realizada",
                    "Previsto": previsto,
                    "Imputado": aplicado,
                    "Pendiente": max(0.0, float(previsto) - aplicado) if previsto is not None else None,
                    "Moneda": sesion.get("moneda_prevista") or "ARS",
                    "Estado": "Sin tarifa histórica" if previsto is None else ("Pagada" if aplicado >= float(previsto) else ("Parcial" if aplicado > 0 else "Pendiente"))
                })
            if filas_cta:
                st.dataframe(pd.DataFrame(filas_cta), use_container_width=True, hide_index=True)
            else:
                st.info("Este paciente todavía no tiene sesiones realizadas.")
            if any(x.get("importe_previsto") is None for x in sesiones_p):
                st.warning("Hay sesiones históricas sin importe previsto. No se les asigna deuda ni se imputan automáticamente.")

    with tab_imputar:
        st.subheader("Aplicar un cobro a una sesión")
        pagos_con_saldo = []
        for pago in pagos_registrados:
            saldo = float(pago["importe"]) - imputado_por_pago.get(pago["id_pago"], 0.0)
            if saldo > 0.009:
                paciente = pacientes_por_id.get(pago.get("id_paciente"), {})
                pagos_con_saldo.append((pago, saldo, paciente))
        sesiones_con_deuda = []
        for sesion in sesiones_realizadas:
            if sesion.get("importe_previsto") is None:
                continue
            pendiente = float(sesion["importe_previsto"]) - imputado_por_sesion.get(sesion["id_sesion"], 0.0)
            if pendiente > 0.009:
                paciente = pacientes_por_id.get(sesion.get("id_paciente"), {})
                sesiones_con_deuda.append((sesion, pendiente, paciente))
        if not pagos_con_saldo:
            st.info("No hay cobros con crédito disponible para imputar.")
        elif not sesiones_con_deuda:
            st.info("No hay sesiones realizadas con deuda imputable. Los cobros disponibles permanecen como crédito.")
        else:
            pago_opciones = {}
            for pago, saldo, paciente in pagos_con_saldo:
                if (pago.get("moneda") or "ARS") != "ARS" and not any(
                    s.get("id_paciente") == pago.get("id_paciente") and (s.get("moneda_prevista") or "ARS") == (pago.get("moneda") or "ARS")
                    for s, _, _ in sesiones_con_deuda
                ):
                    continue
                label = f'{paciente.get("apellido", "Paciente")}, {paciente.get("nombre", "")} · {pago.get("fecha_pago")} · {(pago.get("moneda") or "ARS")} {saldo:,.2f}'
                pago_opciones[label] = (pago, saldo)
            if not pago_opciones:
                st.info("No hay pagos que coincidan en paciente y moneda con las sesiones pendientes.")
            else:
                pago_label = st.selectbox("Cobro disponible", list(pago_opciones.keys()), key="imputar_pago_seleccion")
                pago_sel, saldo_pago = pago_opciones[pago_label]
                sesiones_candidatas = [
                    (s, pend, pac) for s, pend, pac in sesiones_con_deuda
                    if s.get("id_paciente") == pago_sel.get("id_paciente")
                    and (s.get("moneda_prevista") or "ARS") == (pago_sel.get("moneda") or "ARS")
                ]
                sesion_opciones = {
                    f'{s.get("fecha")} {str(s.get("hora_inicio") or "")[:5]} · Pendiente {(s.get("moneda_prevista") or "ARS")} {pend:,.2f}': (s, pend)
                    for s, pend, _ in sesiones_candidatas
                }
                if sesion_opciones:
                    sesion_label = st.selectbox("Sesión a imputar", list(sesion_opciones.keys()), key="imputar_sesion_seleccion")
                    sesion_sel, pendiente_sesion = sesion_opciones[sesion_label]
                    sugerido = float(min(saldo_pago, pendiente_sesion))
                    st.caption(
                        f"Crédito disponible: {(pago_sel.get('moneda') or 'ARS')} {saldo_pago:,.2f} · "
                        f"Deuda de la sesión: {(sesion_sel.get('moneda_prevista') or 'ARS')} {pendiente_sesion:,.2f}"
                    )
                    importe_a_imputar = st.number_input(
                        "Importe a imputar", min_value=0.01,
                        max_value=sugerido,
                        value=sugerido, step=100.0, format="%.2f",
                        key=f"imputar_importe_{pago_sel['id_pago']}_{sesion_sel['id_sesion']}"
                    )
                    confirmar_imputacion = st.button(
                        "Confirmar imputación", type="primary", use_container_width=True,
                        key="btn_confirmar_imputacion_v2"
                    )
                else:
                    confirmar_imputacion = False
                    st.info("El cobro elegido no tiene sesiones pendientes compatibles.")
                if confirmar_imputacion:
                    try:
                        supabase.rpc("peps_imputar_pago", {
                            "p_id_pago": pago_sel["id_pago"],
                            "p_id_sesion": sesion_sel["id_sesion"],
                            "p_importe": float(importe_a_imputar)
                        }).execute()
                        notificar_y_refrescar("Imputación registrada correctamente.")
                    except Exception as e:
                        st.error(f"No se pudo imputar el cobro: {e}")

    with tab_cobros:
        st.subheader("Historial de cobros recibidos")
        if pagos_registrados:
            filas_pagos = []
            for pago in pagos_registrados:
                paciente = pacientes_por_id.get(pago.get("id_paciente"), {})
                aplicado = imputado_por_pago.get(pago["id_pago"], 0.0)
                filas_pagos.append({
                    "Fecha": pago.get("fecha_pago"),
                    "Paciente": f'{paciente.get("apellido", "Paciente")}, {paciente.get("nombre", "")}'.strip(", "),
                    "Recibido": float(pago.get("importe") or 0),
                    "Imputado": aplicado,
                    "Crédito": float(pago.get("importe") or 0) - aplicado,
                    "Moneda": pago.get("moneda") or "ARS",
                    "Medio": pago.get("forma_pago") or "—",
                    "Observaciones": pago.get("observaciones") or "—"
                })
            st.dataframe(pd.DataFrame(filas_pagos), use_container_width=True, hide_index=True)
            st.caption(f"{len(pagos_registrados)} cobro(s). Recibido, imputado y crédito se muestran por separado.")
        else:
            st.info("Todavía no hay cobros registrados.")

# ============================================
# TARIFAS PARTICULARES
# ============================================
elif menu == "💲 Tarifas":
    st.title("💲 Tarifas particulares")
    st.caption("Tarifas propias del profesional. Los copagos de obras sociales se administran por separado en Planes.")

    contexto_actual = get_contexto_usuario()
    if (not contexto_actual or contexto_actual["rol"] != "profesional"
            or not contexto_actual.get("id_profesional")
            or not contexto_actual.get("id_organizacion")):
        st.error("No se pudo validar el profesional de la sesión.")
        st.stop()

    org_id = contexto_actual["id_organizacion"]
    profesional_id = contexto_actual["id_profesional"]

    try:
        tarifas = (
            supabase.table("precios")
            .select("id_precio, importe, moneda, fecha_desde, fecha_hasta, fecha_alta")
            .eq("id_organizacion", org_id)
            .eq("id_profesional", profesional_id)
            .is_("id_espacio", "null")
            .is_("fecha_caducacion", "null")
            .order("fecha_desde", desc=True)
            .execute().data or []
        )
    except Exception as e:
        st.error(f"No se pudieron consultar las tarifas: {e}")
        st.stop()

    tarifa_actual = next((t for t in tarifas
                          if t.get("fecha_desde") and t.get("fecha_desde") <= date.today().isoformat()
                          and (not t.get("fecha_hasta") or t.get("fecha_hasta") >= date.today().isoformat())), None)
    if tarifa_actual:
        st.metric("Tarifa vigente", f'{tarifa_actual.get("moneda") or "ARS"} {float(tarifa_actual["importe"]):,.2f}')
        st.caption(f'Vigente desde {tarifa_actual.get("fecha_desde")}')
    else:
        st.info("No hay una tarifa vigente para hoy. Podés registrar una nueva.")

    with st.expander("➕ Registrar nueva tarifa", expanded=not bool(tarifa_actual)):
        st.warning("Al guardar, la tarifa anterior abierta se cerrará el día previo a la nueva vigencia. No se permiten cambios retroactivos.")
        with st.form("form_registrar_tarifa_v1"):
            col_importe, col_moneda, col_fecha = st.columns([1, 0.7, 1])
            with col_importe:
                importe_tarifa = st.number_input("Importe", min_value=0.01, value=10000.0, step=500.0, format="%.2f")
            with col_moneda:
                moneda_tarifa = st.selectbox("Moneda", ["ARS", "USD"])
            with col_fecha:
                fecha_desde_tarifa = st.date_input("Vigencia desde", value=date.today())
            confirmar_tarifa = st.form_submit_button("Guardar tarifa", type="primary", use_container_width=True)

        if confirmar_tarifa:
            try:
                respuesta_tarifa = supabase.rpc(
                    "peps_registrar_tarifa",
                    {
                        "p_importe": float(importe_tarifa),
                        "p_moneda": moneda_tarifa,
                        "p_fecha_desde": fecha_desde_tarifa.isoformat()
                    }
                ).execute()
                if respuesta_tarifa.data:
                    notificar_y_refrescar("Tarifa registrada correctamente.")
                else:
                    st.error("La función no devolvió el identificador de la tarifa. Verificá el registro antes de reintentar.")
            except Exception as e:
                st.error(f"No se pudo registrar la tarifa: {e}")

    st.subheader("Historial de tarifas")
    if tarifas:
        filas_tarifas = []
        for tarifa in tarifas:
            filas_tarifas.append({
                "Desde": tarifa.get("fecha_desde") or "—",
                "Hasta": tarifa.get("fecha_hasta") or "Vigente / abierta",
                "Importe": float(tarifa.get("importe") or 0),
                "Moneda": tarifa.get("moneda") or "ARS",
                "Alta": (tarifa.get("fecha_alta") or "—")[:10]
            })
        st.dataframe(pd.DataFrame(filas_tarifas), use_container_width=True, hide_index=True)
        st.caption("El historial es de solo consulta. Las tarifas anteriores se conservan para mantener trazabilidad.")
    else:
        st.info("Todavía no hay tarifas registradas para este profesional.")

# ============================================
# OBRAS SOCIALES Y PLANES
# ============================================
# ============================================
# OBRAS SOCIALES Y PLANES
# ============================================
elif menu == "🏥 Obras Sociales":
    st.title("🏥 Obras Sociales y Planes")

    contexto_actual = get_contexto_usuario()
    if (not contexto_actual or contexto_actual["rol"] != "profesional"
            or not contexto_actual.get("id_profesional")):
        st.error("No se pudo validar el profesional de la sesión.")
        st.stop()

    org_id = contexto_actual["id_organizacion"]
    usuario_id = contexto_actual["id_usuario"]

    def cargar_obras_sociales():
        return (supabase.table("obras_sociales")
                .select("id_obra_social, nombre, codigo, fecha_alta")
                .eq("id_organizacion", org_id)
                .is_("fecha_caducacion", "null")
                .order("nombre").execute().data or [])

    def cargar_planes(id_obra_social):
        return (supabase.table("planes_obra_social")
                .select("id_plan, id_obra_social, nombre, codigo, tiene_copago, importe_copago, moneda, fecha_alta")
                .eq("id_obra_social", id_obra_social)
                .is_("fecha_caducacion", "null")
                .order("nombre").execute().data or [])

    # Navegación persistente: listado de obras sociales o administración de planes.
    if "os_vista" not in st.session_state:
        st.session_state["os_vista"] = "obras"
    if "os_accion" not in st.session_state:
        st.session_state["os_accion"] = "ver"
    if "os_plan_accion" not in st.session_state:
        st.session_state["os_plan_accion"] = "ver"

    try:
        obras = cargar_obras_sociales()
    except Exception as e:
        st.error(f"No se pudieron cargar las obras sociales: {e}")
        st.stop()

    total_planes = 0
    try:
        for obra in obras:
            total_planes += len(cargar_planes(obra["id_obra_social"]))
    except Exception:
        total_planes = 0

    met1, met2, met3 = st.columns(3)
    met1.metric("Obras sociales activas", len(obras))
    met2.metric("Planes activos", total_planes)
    met3.metric("Consultorio", "Actual")
    st.divider()

    # ----------------------------------------------------
    # PANTALLA 1: OBRAS SOCIALES
    # ----------------------------------------------------
    if st.session_state["os_vista"] == "obras":
        st.subheader("Obras sociales")
        st.caption("Buscá una obra social, seleccioná una para editarla o administrá sus planes.")

        c_buscar, c_nueva = st.columns([4, 1.3])
        with c_buscar:
            busqueda_obra = st.text_input("Buscar por nombre o código", placeholder="Ej.: OSDE, 210...", key="os_busqueda").strip().lower()
        with c_nueva:
            st.write("")
            if st.button("➕ Nueva obra social", type="primary", use_container_width=True, key="os_nueva_v2"):
                st.session_state["os_accion"] = "nueva"
                st.rerun()

        obras_filtradas = [o for o in obras if not busqueda_obra
            or busqueda_obra in (o.get("nombre") or "").lower()
            or busqueda_obra in (o.get("codigo") or "").lower()]

        if obras_filtradas:
            opciones_obra = {f'{o["nombre"]}  ·  {o.get("codigo") or "Sin código"}  ·  {o["id_obra_social"][:6]}': o for o in obras_filtradas}
            labels_obra = list(opciones_obra.keys())
            seleccion_previa = st.session_state.get("os_seleccion_label")
            indice = labels_obra.index(seleccion_previa) if seleccion_previa in labels_obra else 0
            seleccion_label = st.selectbox("Obra social seleccionada", labels_obra, index=indice, key="os_selector_v2")
            obra_sel = opciones_obra[seleccion_label]
            st.session_state["os_seleccion_label"] = seleccion_label

            df_obras = pd.DataFrame([{
                "Obra social": o["nombre"], "Código": o.get("codigo") or "—",
                "Planes activos": len(cargar_planes(o["id_obra_social"]))
            } for o in obras_filtradas])
            st.dataframe(df_obras, use_container_width=True, hide_index=True,
                         height=min(360, 42 + 35 * len(df_obras)))

            b_editar, b_planes, b_baja = st.columns(3)
            with b_editar:
                if st.button("✏️ Editar seleccionada", use_container_width=True, key="os_editar_v2"):
                    st.session_state["os_accion"] = "editar"
                    st.rerun()
            with b_planes:
                if st.button("📋 Administrar planes", type="primary", use_container_width=True, key="os_planes_v2"):
                    st.session_state["os_id_planes"] = obra_sel["id_obra_social"]
                    st.session_state["os_vista"] = "planes"
                    st.session_state["os_plan_accion"] = "nuevo"
                    st.rerun()
            with b_baja:
                with st.popover("🗑️ Dar de baja"):
                    st.warning("Solo se puede dar de baja si no tiene planes activos.")
                    if st.button("Confirmar baja", key="os_confirmar_baja_v2", use_container_width=True):
                        try:
                            if cargar_planes(obra_sel["id_obra_social"]):
                                st.error("No se puede dar de baja: primero deben caducarse sus planes activos.")
                            else:
                                (supabase.table("obras_sociales").update({
                                    "fecha_caducacion": datetime.now().isoformat(),
                                    "usuario_caducacion": usuario_id
                                }).eq("id_obra_social", obra_sel["id_obra_social"])
                                  .eq("id_organizacion", org_id).is_("fecha_caducacion", "null").execute())
                                st.session_state.pop("os_seleccion_label", None)
                                notificar_y_refrescar("Obra social dada de baja.")
                        except Exception as e:
                            st.error(f"No se pudo dar de baja la obra social: {e}")
        else:
            obra_sel = None
            st.info("No hay obras sociales que coincidan con la búsqueda.")

        if st.session_state["os_accion"] in ("nueva", "editar"):
            es_nueva = st.session_state["os_accion"] == "nueva"
            if not es_nueva and not obra_sel:
                st.warning("No hay una obra social seleccionada para editar.")
            else:
                st.divider()
                st.subheader("Nueva obra social" if es_nueva else f'Editar: {obra_sel["nombre"]}')
                clave_os = "nuevo" if es_nueva else obra_sel["id_obra_social"]
                with st.form(f"form_obra_social_v2_{clave_os}"):
                    nombre_os = st.text_input("Nombre *", value="" if es_nueva else obra_sel["nombre"], max_chars=120, key=f"os_nombre_v2_{clave_os}")
                    codigo_os = st.text_input("Código", value="" if es_nueva else (obra_sel.get("codigo") or ""), max_chars=20, key=f"os_codigo_v2_{clave_os}")
                    g1, g2 = st.columns(2)
                    guardar_os = g1.form_submit_button("💾 Crear obra social" if es_nueva else "💾 Guardar cambios", type="primary", use_container_width=True)
                    cancelar_os = g2.form_submit_button("Cancelar", use_container_width=True)
                if cancelar_os:
                    st.session_state["os_accion"] = "ver"
                    st.rerun()
                if guardar_os:
                    if not nombre_os.strip():
                        st.error("El nombre de la obra social es obligatorio.")
                    else:
                        try:
                            datos_os = {"nombre": nombre_os.strip(), "codigo": codigo_os.strip() or None}
                            if es_nueva:
                                datos_os.update({"id_organizacion": org_id, "usuario_alta": usuario_id, "fecha_alta": datetime.now().isoformat()})
                                supabase.table("obras_sociales").insert(datos_os).execute()
                                st.session_state["os_accion"] = "ver"
                                notificar_y_refrescar("Obra social creada correctamente.")
                            else:
                                (supabase.table("obras_sociales").update(datos_os)
                                 .eq("id_obra_social", obra_sel["id_obra_social"]).eq("id_organizacion", org_id)
                                 .is_("fecha_caducacion", "null").execute())
                                st.session_state["os_accion"] = "ver"
                                notificar_y_refrescar("Obra social actualizada correctamente.")
                        except Exception as e:
                            st.error(f"No se pudo guardar la obra social: {e}")

    # ----------------------------------------------------
    # PANTALLA 2: PLANES DE UNA OBRA SOCIAL
    # ----------------------------------------------------
    else:
        id_obra_actual = st.session_state.get("os_id_planes")
        obra_plan = next((o for o in obras if o["id_obra_social"] == id_obra_actual), None)
        if not obra_plan:
            st.warning("La obra social seleccionada ya no está disponible. Volvé al listado.")
            if st.button("← Volver a obras sociales", key="os_volver_sin_obra"):
                st.session_state["os_vista"] = "obras"
                st.rerun()
        else:
            st.subheader(f'📋 Planes de {obra_plan["nombre"]}')
            st.caption("Después de guardar un plan, permanecés acá para cargar otro. La obra social seleccionada se conserva.")
            if st.button("← Volver a obras sociales", key="os_volver_planes"):
                st.session_state["os_vista"] = "obras"
                st.session_state["os_plan_accion"] = "ver"
                st.rerun()

            planes = cargar_planes(obra_plan["id_obra_social"])
            st.metric("Planes activos", len(planes))
            if planes:
                opciones_plan = {f'{p["nombre"]}  ·  {p.get("codigo") or "Sin código"}  ·  {p["id_plan"][:6]}': p for p in planes}
                plan_labels = list(opciones_plan.keys())
                plan_label = st.selectbox("Plan seleccionado", plan_labels, key="os_plan_selector_v2")
                plan_sel = opciones_plan[plan_label]
                df_planes = pd.DataFrame([{
                    "Plan": p["nombre"], "Código": p.get("codigo") or "—",
                    "Copago": (f'{p.get("moneda") or "ARS"} {p.get("importe_copago"):.2f}' if p.get("tiene_copago") and p.get("importe_copago") is not None else ("Sí · sin importe" if p.get("tiene_copago") else "No"))
                } for p in planes])
                st.dataframe(df_planes, use_container_width=True, hide_index=True, height=min(300, 42 + 35 * len(df_planes)))
                c_editar, c_nuevo, c_baja = st.columns(3)
                with c_editar:
                    if st.button("✏️ Editar plan", use_container_width=True, key="os_editar_plan_v2"):
                        st.session_state["os_plan_accion"] = "editar"
                        st.rerun()
                with c_nuevo:
                    if st.button("➕ Nuevo plan", type="primary", use_container_width=True, key="os_nuevo_plan_v2"):
                        st.session_state["os_plan_accion"] = "nuevo"
                        st.rerun()
                with c_baja:
                    with st.popover("🗑️ Dar de baja"):
                        st.warning("No se puede dar de baja si hay pacientes asociados al plan.")
                        if st.button("Confirmar baja", key="os_confirmar_baja_plan_v2", use_container_width=True):
                            try:
                                resultado_baja = supabase.rpc(
                                    "peps_profesional_dar_baja_plan",
                                    {
                                        "p_id_plan": str(plan_sel["id_plan"]),
                                        "p_id_obra_social": str(obra_plan["id_obra_social"]),
                                    },
                                ).execute()
                                if resultado_baja.data is True:
                                    st.session_state["os_plan_accion"] = "nuevo"
                                    notificar_y_refrescar("Plan dado de baja.")
                                else:
                                    st.error("Supabase no confirmó la baja del plan.")
                            except Exception as e:
                                st.error(f"No se pudo dar de baja el plan: {e}")
            else:
                plan_sel = None
                st.info("Esta obra social todavía no tiene planes. Podés crear el primero.")
                if st.button("➕ Crear primer plan", type="primary", key="os_primer_plan_v2"):
                    st.session_state["os_plan_accion"] = "nuevo"
                    st.rerun()

            accion_plan = st.session_state.get("os_plan_accion", "nuevo")
            if accion_plan in ("nuevo", "editar"):
                es_nuevo_plan = accion_plan == "nuevo"
                if not es_nuevo_plan and not plan_sel:
                    st.warning("Seleccioná un plan para editarlo.")
                else:
                    st.divider()
                    st.subheader("Nuevo plan" if es_nuevo_plan else f'Editar plan: {plan_sel["nombre"]}')
                    clave_plan = "nuevo" if es_nuevo_plan else plan_sel["id_plan"]
                    # Fuera del form: al cambiar el checkbox Streamlit debe rerun para habilitar los campos.
                    tiene_copago = st.checkbox(
                        "Tiene copago",
                        value=False if es_nuevo_plan else bool(plan_sel.get("tiene_copago")),
                        key=f"os_plan_copago_v2_{clave_plan}"
                    )
                    with st.form(f"form_plan_obra_social_v2_{clave_plan}"):
                        nombre_plan = st.text_input("Nombre del plan *", value="" if es_nuevo_plan else plan_sel["nombre"], max_chars=120, key=f"os_plan_nombre_v2_{clave_plan}")
                        codigo_plan = st.text_input("Código", value="" if es_nuevo_plan else (plan_sel.get("codigo") or ""), max_chars=20, key=f"os_plan_codigo_v2_{clave_plan}")
                        cp1, cp2 = st.columns(2)
                        with cp1:
                            importe_copago = st.number_input("Importe copago", min_value=0.0, step=100.0,
                                value=0.0 if es_nuevo_plan or plan_sel.get("importe_copago") is None else float(plan_sel["importe_copago"]),
                                disabled=not tiene_copago, format="%.2f", key=f"os_plan_importe_v2_{clave_plan}")
                        with cp2:
                            moneda_copago = st.text_input("Moneda", value="ARS" if es_nuevo_plan else (plan_sel.get("moneda") or "ARS"), max_chars=10, disabled=not tiene_copago, key=f"os_plan_moneda_v2_{clave_plan}")
                        p1, p2 = st.columns(2)
                        guardar_plan = p1.form_submit_button("💾 Crear plan" if es_nuevo_plan else "💾 Guardar cambios", type="primary", use_container_width=True)
                        cancelar_plan = p2.form_submit_button("Cancelar", use_container_width=True)
                    if cancelar_plan:
                        st.session_state["os_plan_accion"] = "ver"
                        st.rerun()
                    if guardar_plan:
                        if not nombre_plan.strip():
                            st.error("El nombre del plan es obligatorio.")
                        elif tiene_copago and importe_copago <= 0:
                            st.error("Indicá un importe de copago mayor que cero.")
                        elif tiene_copago and not moneda_copago.strip():
                            st.error("Indicá la moneda del copago.")
                        else:
                            try:
                                datos_plan = {"nombre": nombre_plan.strip(), "codigo": codigo_plan.strip() or None,
                                    "tiene_copago": tiene_copago,
                                    "importe_copago": importe_copago if tiene_copago else None,
                                    "moneda": moneda_copago.strip().upper() if tiene_copago else "ARS"}
                                if es_nuevo_plan:
                                    datos_plan.update({"id_obra_social": obra_plan["id_obra_social"], "usuario_alta": usuario_id, "fecha_alta": datetime.now().isoformat()})
                                    supabase.table("planes_obra_social").insert(datos_plan).execute()
                                    # Permanecer en la misma obra social y dejar listo el formulario para otro plan.
                                    st.session_state["os_plan_accion"] = "nuevo"
                                    notificar_y_refrescar("Plan creado correctamente. Podés cargar otro plan.")
                                else:
                                    (supabase.table("planes_obra_social").update(datos_plan)
                                     .eq("id_plan", plan_sel["id_plan"]).eq("id_obra_social", obra_plan["id_obra_social"])
                                     .is_("fecha_caducacion", "null").execute())
                                    st.session_state["os_plan_accion"] = "ver"
                                    notificar_y_refrescar("Plan actualizado correctamente.")
                            except Exception as e:
                                st.error(f"No se pudo guardar el plan: {e}")

# ============================================
# DISPONIBILIDAD - VERSIÓN MEJORADA
# ============================================
elif menu == "⏰ Disponibilidad":
    st.title("⏰ Gestión de Agenda")
    st.subheader("Configuración masiva de turnos")
    
    # El profesional y la cuenta se obtienen exclusivamente de la sesión autenticada.
    contexto_actual = get_contexto_usuario()
    if (not contexto_actual or contexto_actual["rol"] != "profesional"
            or not contexto_actual.get("id_profesional")):
        st.error("No se pudo validar el profesional de la sesión.")
        st.stop()

    profesional_id = contexto_actual["id_profesional"]
    org_id_contexto = contexto_actual["id_organizacion"]
    
    # ============================================
    # TABS
    # ============================================
    tab1, tab2, tab3, tab4 = st.tabs(["📋 Turnos Generados", "🔄 Generar Turnos", "📊 Resumen", "📅 Feriados"])
    
    # ============================================
    # TAB 1: Ver y gestionar turnos generados
    # ============================================
    with tab1:
        st.subheader("📋 Turnos generados")
        
        # Filtros
        col1, col2, col3 = st.columns([2, 2, 1])
        with col1:
            fecha_desde_filtro = st.date_input("📅 Desde", value=date.today())
        with col2:
            fecha_hasta_filtro = st.date_input("📅 Hasta", value=date.today() + timedelta(days=30))
        with col3:
            estado_filtro = st.selectbox(
                "Estado",
                ["todos", "disponible", "programado", "confirmado", "realizado", "cancelado"],
                key="estado_filtro_tab1"
            )
        
        try:
            # Convertir fechas a string
            fecha_desde_str = fecha_desde_filtro.strftime("%Y-%m-%d")
            fecha_hasta_str = fecha_hasta_filtro.strftime("%Y-%m-%d")
            
            # Consulta base (solo turnos activos)
            query = supabase.table("turnos")\
                .select("*")\
                .eq("id_organizacion", org_id_contexto)\
                .eq("id_profesional", profesional_id)\
                .gte("fecha", fecha_desde_str)\
                .lte("fecha", fecha_hasta_str)\
                .is_("fecha_caducacion", "null")
            
            if estado_filtro != "todos":
                query = query.eq("estado", estado_filtro)
            
            response = query.execute()
            
            if response.data:
                df = pd.DataFrame(response.data)
                
                # Usar dataframe con selección
                df_mostrar = df[["id_turno", "fecha", "hora_inicio", "hora_fin", "estado"]].copy()
                df_mostrar["fecha"] = pd.to_datetime(df_mostrar["fecha"]).dt.strftime("%Y-%m-%d")
                
                # Mostrar la grilla con selección
                event = st.dataframe(
                    df_mostrar,
                    use_container_width=True,
                    hide_index=True,
                    on_select="rerun",
                    selection_mode="single-row",
                    key="tabla_turnos",
                    column_config={
                        "id_turno": None,
                        "fecha": "📅 Fecha",
                        "hora_inicio": "🕐 Inicio",
                        "hora_fin": "🕐 Fin",
                        "estado": "📌 Estado"
                    }
                )
                
                st.caption(f"📊 Total: {len(df)} turnos")
                
                # Procesar selección de la grilla
                if event.selection and event.selection.rows:
                    idx = event.selection.rows[0]
                    turno_desde_grilla = df_mostrar.iloc[idx]["id_turno"]
                    
                    if st.session_state.get("turno_seleccionado_id") != turno_desde_grilla:
                        st.session_state["turno_seleccionado_id"] = turno_desde_grilla
                        st.session_state.contador_grilla += 1
                
                st.info(
                    "La gestión, asignación y cancelación de turnos se realiza desde "
                    "el módulo **📆 Turnos**. Esta pantalla queda para consultar "
                    "los horarios generados."
                )
            else:
                st.info("No hay turnos en el rango seleccionado")
        
        except Exception as e:
            st.error(f"❌ Error al cargar turnos: {str(e)}")
    
    # ============================================
    # TAB 2: Generar turnos masivos
    # ============================================
    with tab2:
        st.subheader("🔄 Generar turnos en masa")
        st.caption("Define una regla y el sistema generará todos los turnos automáticamente")
        
        col1, col2 = st.columns(2)
        
        with col1:
            dias = st.multiselect(
                "Días de la semana",
                options=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"],
                default=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"],
                key="dias_disponibilidad"
            )
            
            hora_inicio = st.time_input(
                "Hora de inicio",
                value=datetime.strptime("17:00", "%H:%M").time(),
                key="hora_inicio_disponibilidad"
            )
            hora_fin = st.time_input(
                "Hora de fin",
                value=datetime.strptime("20:00", "%H:%M").time(),
                key="hora_fin_disponibilidad"
            )
        
        with col2:
            duracion = st.selectbox(
                "Duración de la sesión (minutos)",
                [30, 45, 50, 60, 75, 90],
                index=1,
                key="duracion_disponibilidad"
            )
            intervalo = st.number_input(
                "Intervalo entre sesiones (minutos)",
                min_value=0,
                max_value=120,
                value=15,
                step=5,
                key="intervalo_disponibilidad"
            )
            
            fecha_desde = st.date_input(
                "Fecha de inicio",
                value=date.today(),
                key="fecha_desde_disponibilidad"
            )
            fecha_hasta = st.date_input(
                "Fecha de fin",
                value=date.today() + timedelta(days=90),
                key="fecha_hasta_disponibilidad"
            )
        
        st.divider()
        
        # Calcular turnos según los valores actuales
        total_turnos = 0
        dias_habiles = 0
        
        if dias and hora_inicio < hora_fin and fecha_desde <= fecha_hasta:
            dias_numeros = []
            for dia in dias:
                if dia == "Lunes": dias_numeros.append(0)
                elif dia == "Martes": dias_numeros.append(1)
                elif dia == "Miércoles": dias_numeros.append(2)
                elif dia == "Jueves": dias_numeros.append(3)
                elif dia == "Viernes": dias_numeros.append(4)
                elif dia == "Sábado": dias_numeros.append(5)
                elif dia == "Domingo": dias_numeros.append(6)
            
            feriados_periodo = {}
            for anio in range(fecha_desde.year, fecha_hasta.year + 1):
                feriados_periodo.update(feriados_nacionales_argentina(anio))
            dias_feriados_periodo = []
            fecha_actual = fecha_desde
            while fecha_actual <= fecha_hasta:
                if fecha_actual.weekday() in dias_numeros:
                    if fecha_actual in feriados_periodo:
                        dias_feriados_periodo.append(fecha_actual)
                    else:
                        dias_habiles += 1
                fecha_actual += timedelta(days=1)
            
            minutos_totales = int((datetime.combine(date.today(), hora_fin) - datetime.combine(date.today(), hora_inicio)).total_seconds() // 60)
            # Cuenta sesiones completas incluyendo el intervalo posterior a cada sesión,
            # pero no exige reservar un intervalo después de la última sesión.
            turnos_por_dia = (
                0 if minutos_totales < duracion
                else 1 + (minutos_totales - duracion) // (duracion + intervalo)
            )
            total_turnos = dias_habiles * turnos_por_dia
            
            st.info(f"📊 Se generarán aproximadamente **{total_turnos}** turnos en **{dias_habiles}** días laborables. Se excluyen **{len(dias_feriados_periodo)}** feriados/días no laborables configurados.")
            if dias_feriados_periodo:
                nombres_feriados = [f"{f.strftime('%d/%m/%Y')} — {feriados_periodo[f]}" for f in dias_feriados_periodo]
                st.caption("Fechas excluidas: " + "; ".join(nombres_feriados))
            
            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("📅 Días hábiles", dias_habiles)
            with col2:
                st.metric("⏰ Turnos por día", turnos_por_dia)
            with col3:
                st.metric("📌 Total", total_turnos)
        else:
            st.warning("⚠️ Configurá correctamente los parámetros para ver el resumen")
        
        st.divider()
        
        with st.form("generar_turnos_masivos"):
            confirmar = st.checkbox("✅ Confirmo que quiero generar estos turnos", value=False)
            
            if st.form_submit_button("🚀 Generar Turnos", use_container_width=True, type="primary"):
                if not confirmar:
                    st.warning("⚠️ Marcá el checkbox para confirmar la generación")
                elif not dias:
                    st.warning("⚠️ Seleccioná al menos un día")
                elif hora_inicio >= hora_fin:
                    st.warning("⚠️ La hora de inicio debe ser anterior a la hora de fin")
                elif fecha_desde > fecha_hasta:
                    st.warning("⚠️ La fecha de inicio debe ser anterior a la fecha de fin")
                elif total_turnos == 0:
                    st.warning("⚠️ No hay turnos para generar con la configuración actual")
                else:
                    org_id = get_org_id()
                    if not org_id:
                        st.error("❌ No hay organización configurada")
                        st.stop()
                    
                    with st.spinner("🔄 Generando turnos..."):
                        resultado = generar_turnos_masivos(
                            profesional_id,
                            org_id,
                            dias,
                            hora_inicio,
                            hora_fin,
                            duracion,
                            intervalo,
                            fecha_desde,
                            fecha_hasta
                        )
                    
                    if "error" in resultado:
                        st.error(f"❌ Error: {resultado['error']}")
                    else:
                        st.success(f"✅ Turnos generados correctamente")
                        col1, col2 = st.columns(2)
                        with col1:
                            st.metric("🆕 Creados", resultado["creados"])
                        with col2:
                            st.metric("📌 Ya existentes", resultado["existentes"])
                        st.caption(f"Días feriados/no laborables omitidos: {resultado.get('dias_feriados_omitidos', 0)}")
                        if resultado["errores"]:
                            with st.expander(f"⚠️ Ver {len(resultado['errores'])} errores"):
                                for error in resultado["errores"]:
                                    st.code(error)
                        
                        if resultado["creados"] > 0:
                            notificar_y_refrescar(
                                f"Generación finalizada: {resultado['creados']} turnos creados y "
                                f"{resultado['existentes']} ya existentes."
                            )
    
    # ============================================
    # TAB 3: Resumen
    # ============================================
    with tab3:
        st.subheader("📊 Resumen de la agenda")
        
        try:
            response = supabase.table("turnos")\
                .select("id_turno", count="exact")\
                .eq("id_organizacion", org_id_contexto)\
                .eq("id_profesional", profesional_id)\
                .eq("estado", "disponible")\
                .is_("fecha_caducacion", "null")\
                .execute()
            total_disponibles = response.count
            
            response = supabase.table("turnos")\
                .select("id_turno", count="exact")\
                .eq("id_organizacion", org_id_contexto)\
                .eq("id_profesional", profesional_id)\
                .eq("estado", "programado")\
                .is_("fecha_caducacion", "null")\
                .execute()
            total_programados = response.count
            
            response = supabase.table("turnos")\
                .select("id_turno", count="exact")\
                .eq("id_organizacion", org_id_contexto)\
                .eq("id_profesional", profesional_id)\
                .eq("estado", "realizado")\
                .is_("fecha_caducacion", "null")\
                .execute()
            total_realizados = response.count
            
            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("📌 Disponibles", total_disponibles or 0)
            with col2:
                st.metric("📆 Programados", total_programados or 0)
            with col3:
                st.metric("✅ Realizados", total_realizados or 0)
            
            st.divider()
            st.subheader("📈 Ocupación")
            st.caption("Próximos 7 días")
            
            fechas = []
            disponibles = []
            ocupados = []
            
            for i in range(7):
                fecha = date.today() + timedelta(days=i)
                fechas.append(fecha.strftime("%d/%m"))
                
                response = supabase.table("turnos")\
                    .select("id_turno", count="exact")\
                    .eq("id_organizacion", org_id_contexto)\
                    .eq("id_profesional", profesional_id)\
                    .eq("fecha", fecha.isoformat())\
                    .eq("estado", "disponible")\
                    .is_("fecha_caducacion", "null")\
                    .execute()
                disponibles.append(response.count or 0)
                
                response = supabase.table("turnos")\
                    .select("id_turno", count="exact")\
                    .eq("id_organizacion", org_id_contexto)\
                    .eq("id_profesional", profesional_id)\
                    .eq("fecha", fecha.isoformat())\
                    .neq("estado", "disponible")\
                    .neq("estado", "cancelado")\
                    .is_("fecha_caducacion", "null")\
                    .execute()
                ocupados.append(response.count or 0)
            
            df_resumen = pd.DataFrame({
                "Fecha": fechas,
                "Disponibles": disponibles,
                "Ocupados": ocupados
            })
            st.dataframe(df_resumen, use_container_width=True, hide_index=True)
            
        except Exception as e:
            st.error(f"❌ Error obteniendo resumen: {str(e)}")


    # ============================================
    # TAB 4: Feriados nacionales y limpieza de horarios existentes
    # ============================================
    with tab4:
        st.subheader("📅 Calendario de feriados nacionales")
        anio_feriados = st.number_input(
            "Año a consultar", min_value=2026, max_value=2040, value=2027, step=1, key="anio_feriados"
        )
        feriados_anio = feriados_nacionales_argentina(int(anio_feriados))
        df_feriados = pd.DataFrame([
            {"Fecha": f.strftime("%d/%m/%Y"), "Día": f.strftime("%A"), "Motivo": motivo}
            for f, motivo in sorted(feriados_anio.items())
        ])
        st.dataframe(df_feriados, use_container_width=True, hide_index=True)
        st.caption(
            "Se consideran feriados nacionales y, para 2026, el día no laborable turístico del 7 de diciembre. "
            "Jueves Santo y otros días no laborables optativos no se bloquean automáticamente. "
            "Los traslados de feriados que caen sábado o domingo dependen de una decisión oficial."
        )

        st.divider()
        st.subheader("Bloquear horarios disponibles ya generados en feriados")
        c1, c2 = st.columns(2)
        with c1:
            limpiar_desde = st.date_input("Desde", value=date(int(anio_feriados), 1, 1), key="limpiar_feriados_desde")
        with c2:
            limpiar_hasta = st.date_input("Hasta", value=date(int(anio_feriados), 12, 31), key="limpiar_feriados_hasta")

        if limpiar_desde > limpiar_hasta:
            st.warning("La fecha inicial debe ser anterior o igual a la fecha final.")
        else:
            feriados_limpiar = {}
            for anio in range(limpiar_desde.year, limpiar_hasta.year + 1):
                feriados_limpiar.update(feriados_nacionales_argentina(anio))
            fechas_feriado_rango = [f.isoformat() for f in feriados_limpiar if limpiar_desde <= f <= limpiar_hasta]
            turnos_feriado = []
            if fechas_feriado_rango:
                consulta_feriados = (
                    supabase.table("turnos")
                    .select("id_turno, fecha, hora_inicio, hora_fin, estado")
                    .eq("id_organizacion", org_id_contexto)
                    .eq("id_profesional", profesional_id)
                    .eq("estado", "disponible")
                    .is_("fecha_caducacion", "null")
                    .in_("fecha", fechas_feriado_rango)
                    .execute()
                )
                turnos_feriado = consulta_feriados.data or []
            st.info(f"Se encontraron **{len(turnos_feriado)}** horarios disponibles que coinciden con feriados en el período.")
            st.caption("Solo se desactivarán horarios disponibles sin paciente. Los turnos programados o confirmados no se modifican.")
            with st.form("bloquear_turnos_feriados"):
                confirmar_bloqueo = st.checkbox("Confirmo que quiero desactivar estos horarios disponibles", key="confirmar_bloqueo_feriados")
                ejecutar_bloqueo = st.form_submit_button("Bloquear horarios de feriados", type="primary", use_container_width=True)
            if ejecutar_bloqueo:
                if not confirmar_bloqueo:
                    st.warning("Marcá la confirmación antes de continuar.")
                elif not turnos_feriado:
                    st.success("No hay horarios disponibles para bloquear en ese período.")
                else:
                    bloqueados = 0
                    errores_bloqueo = []
                    for turno_feriado in turnos_feriado:
                        try:
                            respuesta_bloqueo = (supabase.table("turnos")
                                .update({"fecha_caducacion": datetime.now().isoformat()})
                                .eq("id_turno", turno_feriado["id_turno"])
                                .eq("id_organizacion", org_id_contexto)
                                .eq("id_profesional", profesional_id)
                                .eq("estado", "disponible")
                                .is_("fecha_caducacion", "null")
                                .select("id_turno")
                                .execute())
                            if respuesta_bloqueo.data:
                                bloqueados += 1
                        except Exception as e:
                            errores_bloqueo.append(f"{turno_feriado['fecha']} {turno_feriado['hora_inicio']}: {e}")
                    if errores_bloqueo:
                        st.error(f"No se pudieron desactivar {len(errores_bloqueo)} horarios:")
                        for err in errores_bloqueo:
                            st.code(err)
                    if bloqueados > 0:
                        notificar_y_refrescar(
                            f"Se desactivaron {bloqueados} horarios disponibles de feriados."
                        )
                    else:
                        st.info("No se modificaron horarios.")


# ============================================
# ADMINISTRACIÓN DE CUENTAS
# ============================================
elif menu == "📊 Administración":
    if contexto["rol"] != "admin":
        st.error("No tenés permisos para acceder a este módulo.")
        st.stop()

    st.title("📊 Administración de PEP'S")
    st.caption("Gestión de cuentas de consultorios. Acceso limitado a datos administrativos.")

    st.subheader("Consultorios registrados")
    try:
        respuesta_admin = supabase.rpc(
            "peps_admin_listar_organizaciones", {}
        ).execute()
        organizaciones = respuesta_admin.data or []
        df_org = pd.DataFrame(organizaciones)

        if df_org.empty:
            st.info("No hay consultorios registrados.")
        else:
            # Filtros de presentación; la autorización real se aplica en la RPC.
            col_busqueda, col_estado = st.columns([2, 1])
            with col_busqueda:
                busqueda_org = st.text_input(
                    "Buscar por nombre, razón social o CUIT",
                    key="admin_busqueda_organizacion"
                ).strip().lower()
            with col_estado:
                filtro_estado_org = st.selectbox(
                    "Estado", ["Todos", "Activos", "Dados de baja"],
                    key="admin_filtro_estado_organizacion"
                )

            # Pandas convierte los NULL recibidos desde Supabase en NaN.
            # bool(NaN) es True; por eso no se debe evaluar la fecha directamente.
            fecha_baja_org = pd.to_datetime(
                df_org["fecha_caducacion"], errors="coerce", utc=True
            )
            org_activa_mask = fecha_baja_org.isna()
            df_org["estado"] = org_activa_mask.map(
                {True: "Activo", False: "Dado de baja"}
            )
            if filtro_estado_org == "Activos":
                df_org = df_org[org_activa_mask]
            elif filtro_estado_org == "Dados de baja":
                df_org = df_org[~org_activa_mask]

            if busqueda_org:
                columnas_busqueda = ["nombre", "razon_social", "cuit"]
                mascara = df_org[columnas_busqueda].fillna("").astype(str).apply(
                    lambda columna: columna.str.lower().str.contains(
                        busqueda_org, regex=False
                    )
                ).any(axis=1)
                df_org = df_org[mascara]

            total_org = len(organizaciones)
            activos_org = int(org_activa_mask.sum())
            dados_baja_org = total_org - activos_org
            m1, m2, m3 = st.columns(3)
            m1.metric("Consultorios", total_org)
            m2.metric("Activos", activos_org)
            m3.metric("Dados de baja", dados_baja_org)

            columnas = [
                "nombre", "razon_social", "cuit", "email", "telefono",
                "profesionales_activos", "usuarios_activos", "estado", "fecha_alta"
            ]
            df_mostrar = df_org[columnas].rename(columns={
                "nombre": "Consultorio",
                "razon_social": "Razón social",
                "cuit": "CUIT",
                "email": "Email",
                "telefono": "Teléfono",
                "profesionales_activos": "Profesionales activos",
                "usuarios_activos": "Usuarios activos",
                "estado": "Estado",
                "fecha_alta": "Fecha de alta"
            })
            st.dataframe(df_mostrar, use_container_width=True, hide_index=True)
            st.caption(f"Registros mostrados: {len(df_mostrar)}")

            # Baja lógica: mostrar todas las organizaciones activas.
            # La RPC valida en servidor si existen profesionales o usuarios activos
            # y rechaza la baja con un mensaje claro cuando corresponda.
            organizaciones_activas = [
                org for org in organizaciones
                if pd.isna(pd.to_datetime(
                    org.get("fecha_caducacion"), errors="coerce", utc=True
                ))
            ]
            st.divider()
            st.subheader("Dar de baja un consultorio")
            st.caption(
                "La baja es lógica: conserva el registro y su historial. "
                "Se muestran todos los consultorios activos. Antes de ejecutar, "
                "el sistema verifica que no tengan profesionales ni usuarios activos."
            )
            if organizaciones_activas:
                opciones_baja = {
                    org["id_organizacion"]: org for org in organizaciones_activas
                }
                with st.form("admin_baja_consultorio"):
                    id_org_baja = st.selectbox(
                        "Consultorio a dar de baja",
                        options=list(opciones_baja.keys()),
                        format_func=lambda org_id: (
                            f"{opciones_baja[org_id]['nombre']}"
                            + (f" — CUIT {opciones_baja[org_id]['cuit']}"
                               if opciones_baja[org_id].get("cuit") else "")
                        ),
                    )
                    ejecutar_baja_org = st.form_submit_button(
                        "Dar de baja consultorio", type="primary",
                        use_container_width=True
                    )
                if ejecutar_baja_org:
                    try:
                        supabase.rpc(
                            "peps_admin_dar_baja_organizacion",
                            {"p_id_organizacion": id_org_baja}
                        ).execute()
                        notificar_y_refrescar("Consultorio dado de baja correctamente.")
                    except Exception as e:
                        st.error(f"No se pudo dar de baja el consultorio: {e}")
            else:
                st.info("No hay consultorios activos para dar de baja.")

    except Exception as e:
        st.error("No se pudo cargar la administración de consultorios.")
        st.code(str(e))
        st.info(
            "Si la función aún no existe en Supabase, ejecutá una vez el script "
            "SQL de administración entregado junto con esta versión."
        )

    st.divider()
    st.subheader("➕ Registrar nuevo consultorio")
    with st.form("admin_nuevo_consultorio", clear_on_submit=True):
        nombre_nuevo = st.text_input("Nombre del consultorio *", max_chars=150)
        razon_social_nueva = st.text_input("Razón social", max_chars=200)
        cuit_nuevo = st.text_input("CUIT", max_chars=20, help="Opcional. Si se informa, debe ser único.")
        col_email_nuevo, col_telefono_nuevo = st.columns(2)
        with col_email_nuevo:
            email_nuevo = st.text_input("Email", max_chars=254)
        with col_telefono_nuevo:
            telefono_nuevo = st.text_input("Teléfono", max_chars=50)
        confirmar_alta_org = st.form_submit_button(
            "Guardar consultorio", type="primary", use_container_width=True
        )

    if confirmar_alta_org:
        if not nombre_nuevo.strip():
            st.error("El nombre del consultorio es obligatorio.")
        else:
            try:
                alta_org = supabase.rpc(
                    "peps_admin_crear_organizacion",
                    {
                        "p_nombre": nombre_nuevo.strip(),
                        "p_razon_social": razon_social_nueva.strip() or None,
                        "p_cuit": cuit_nuevo.strip() or None,
                        "p_email": email_nuevo.strip() or None,
                        "p_telefono": telefono_nuevo.strip() or None,
                    }
                ).execute()
                notificar_y_refrescar("Consultorio registrado correctamente.")
            except Exception as e:
                error_alta = str(e)
                if "duplicate key" in error_alta.lower() or "organizaciones_cuit_key" in error_alta.lower():
                    st.error("Ese CUIT ya está registrado en otro consultorio.")
                else:
                    st.error(f"No se pudo registrar el consultorio: {error_alta}")

    st.warning(
        "El administrador de plataforma no accede a pacientes, turnos, pagos "
        "ni otra información clínica u operativa de los consultorios."
    )

# ============================================
# FOOTER
# ============================================
st.divider()
st.caption("🧠 PEP'S - Sistema de Gestión para Consultorios v2.0")
