import telebot
import csv
import os
import re

# ============================================================
#  CONFIGURACIÓN
# ============================================================
TOKEN_TELEGRAM = os.environ.get("TELEGRAM_TOKEN", "")
MI_ID_TELEGRAM = int(os.environ.get("ADMIN_ID", "0"))

if not TOKEN_TELEGRAM:
    raise RuntimeError("❌ Falta la variable de entorno TELEGRAM_TOKEN")
if MI_ID_TELEGRAM == 0:
    raise RuntimeError("❌ Falta la variable de entorno ADMIN_ID")

RUTA_CSV = os.path.join(os.getcwd(), "torneo.csv")
# ============================================================

bot = telebot.TeleBot(TOKEN_TELEGRAM)

# Sistema de puntos VYPER
PUNTOS_POSICION = {1: 25, 2: 23, 3: 21, 4: 18, 5: 15, 6: 12, 7: 9, 8: 6}
PUNTOS_POR_KILL = 1

# Hasta 50 letras para slots
def generar_letras(n):
    base = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    letras = list(base)
    i = 0
    while len(letras) < n:
        for c in base:
            letras.append(base[i] + c)
            if len(letras) >= n:
                break
        i += 1
    return letras[:n]

LETRAS = generar_letras(50)

# ─── MODOS ──────────────────────────────────────────────────
MODO_NINGUNO = "ninguno"
MODO_TORNEO  = "torneo"
MODO_SCRIM   = "scrim"

# ─── ESTADO EN MEMORIA ──────────────────────────────────────
slots             = {}
sala_actual       = {}
historial_salas   = []
tabla_jornada     = {}   # acumulado del día actual
tabla_torneo      = {}   # acumulado de todas las jornadas
mvp_candidatos    = []
numero_sala       = 0    # salas cerradas en el día
numero_jornada    = 0    # jornadas cerradas en el torneo

modo_actual        = MODO_NINGUNO
salas_por_jornada  = 0   # salas por día (3-6)
jornadas_torneo    = 0   # total de jornadas del torneo (15-20)

esperando_slots    = False
esperando_salas    = False
esperando_jornadas = False
# ────────────────────────────────────────────────────────────

SEP  = "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
SEP2 = "──────────────────────────────"


def autorizado(message):
    return message.from_user.id == MI_ID_TELEGRAM


def calcular_puntos(pos, kills):
    return PUNTOS_POSICION.get(pos, 0) + kills * PUNTOS_POR_KILL


# ──────────────────────────────────────────────────────────
#  PARSER DE SLOTS
# ──────────────────────────────────────────────────────────
def parsear_slots(texto):
    equipos = []
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea:
            continue
        m = re.match(r'SLOT\s*(\d+)\s*[│|]\s*(?:Clan:\s*)?(.+)', linea, re.IGNORECASE)
        if m:
            numero = int(m.group(1))
            nombre = m.group(2).strip()
            if nombre:
                equipos.append((numero, nombre.upper()))
            continue
        m = re.match(r'^[⚡\s]*(\d+)[\.\ ]+(.+)', linea)
        if m:
            numero = int(m.group(1))
            nombre = m.group(2).strip()
            if nombre:
                equipos.append((numero, nombre.upper()))
            continue
    if len(equipos) < 2:
        return None
    equipos.sort(key=lambda x: x[0])
    return {LETRAS[i]: nombre for i, (_, nombre) in enumerate(equipos[:50])}


# ──────────────────────────────────────────────────────────
#  TABLAS
# ──────────────────────────────────────────────────────────
def mostrar_slots():
    if not slots:
        return "⚠️ No hay equipos cargados."
    lineas = [SEP]
    for i, letra in enumerate(LETRAS[:len(slots)]):
        num    = str(i + 1).zfill(2)
        nombre = slots.get(letra, "—")
        lineas.append(f"SLOT {num}  {letra}  {nombre}")
        if (i + 1) % 5 == 0:
            lineas.append(SEP)
    if len(slots) % 5 != 0:
        lineas.append(SEP)
    return "\n".join(lineas)


def _col(texto, ancho):
    return str(texto).ljust(ancho)


def tabla_sala_texto(sala):
    equipos = sorted(sala.values(), key=lambda x: x["pos"])
    ancho_n = max((len(e["nombre"]) for e in equipos), default=10)
    ancho_n = max(ancho_n, 14)
    AW = {"top": 5, "nombre": ancho_n, "kills": 6, "pts": 5}
    total_ancho = sum(AW.values()) + 3 * 2
    encabezado = (
        f"{_col('TOP', AW['top'])}  "
        f"{_col('EQUIPO', AW['nombre'])}  "
        f"{_col('KILLS', AW['kills'])}  "
        f"PTS"
    )
    lineas = [SEP, "   RESULTADOS DE LA SALA", SEP, encabezado, SEP2[:total_ancho]]
    for e in equipos:
        lineas.append(
            f"{_col('#'+str(e['pos']), AW['top'])}  "
            f"{_col(e['nombre'], AW['nombre'])}  "
            f"{_col(e['kills'], AW['kills'])}  "
            f"{e['total']}"
        )
    lineas.append(SEP)
    return "```\n" + "\n".join(lineas) + "\n```"


def tabla_jornada_texto():
    if not tabla_jornada:
        return "⚠️ Aún no hay datos de la jornada actual."
    ordenada = sorted(tabla_jornada.items(), key=lambda x: x[1]["pts"], reverse=True)
    ancho_n  = max((len(n) for n, _ in ordenada), default=10)
    ancho_n  = max(ancho_n, 14)
    AW = {"pos": 4, "nombre": ancho_n, "kills": 6, "pts": 5}
    total_ancho = sum(AW.values()) + 3 * 2
    encabezado = (
        f"{_col('#', AW['pos'])}  "
        f"{_col('EQUIPO', AW['nombre'])}  "
        f"{_col('KILLS', AW['kills'])}  "
        f"PTS"
    )
    titulo = "TABLA SCRIM" if modo_actual == MODO_SCRIM else f"TABLA JORNADA {numero_jornada + 1}"
    lineas = [SEP, f"   {titulo}", SEP, encabezado, SEP2[:total_ancho]]
    for i, (nombre, datos) in enumerate(ordenada, 1):
        lineas.append(
            f"{_col(i, AW['pos'])}  "
            f"{_col(nombre, AW['nombre'])}  "
            f"{_col(datos['kills'], AW['kills'])}  "
            f"{datos['pts']}"
        )
    lineas.append(SEP)
    return "```\n" + "\n".join(lineas) + "\n```"


def tabla_torneo_texto():
    if not tabla_torneo:
        return "⚠️ Aún no hay jornadas acumuladas en el torneo."
    ordenada = sorted(tabla_torneo.items(), key=lambda x: x[1]["pts"], reverse=True)
    ancho_n  = max((len(n) for n, _ in ordenada), default=10)
    ancho_n  = max(ancho_n, 14)
    AW = {"pos": 4, "nombre": ancho_n, "kills": 6, "pts": 5}
    total_ancho = sum(AW.values()) + 3 * 2
    encabezado = (
        f"{_col('#', AW['pos'])}  "
        f"{_col('EQUIPO', AW['nombre'])}  "
        f"{_col('KILLS', AW['kills'])}  "
        f"PTS"
    )
    lineas = [SEP, f"   TORNEO — JORNADAS ACUMULADAS ({numero_jornada}/{jornadas_torneo})", SEP, encabezado, SEP2[:total_ancho]]
    for i, (nombre, datos) in enumerate(ordenada, 1):
        lineas.append(
            f"{_col(i, AW['pos'])}  "
            f"{_col(nombre, AW['nombre'])}  "
            f"{_col(datos['kills'], AW['kills'])}  "
            f"{datos['pts']}"
        )
    lineas.append(SEP)
    return "```\n" + "\n".join(lineas) + "\n```"


# ──────────────────────────────────────────────────────────
#  LÓGICA DE SALA
# ──────────────────────────────────────────────────────────
def cerrar_sala():
    global sala_actual, numero_sala
    if not sala_actual:
        return
    numero_sala += 1
    historial_salas.append(dict(sala_actual))
    for nombre, datos in sala_actual.items():
        if nombre not in tabla_jornada:
            tabla_jornada[nombre] = {"pts": 0, "kills": 0}
        tabla_jornada[nombre]["pts"]   += datos["total"]
        tabla_jornada[nombre]["kills"] += datos["kills"]
    escribir_csv(numero_sala, sala_actual)
    sala_actual = {}


def escribir_csv(num_sala, sala):
    escribir_cabecera = not os.path.exists(RUTA_CSV)
    with open(RUTA_CSV, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if escribir_cabecera:
            writer.writerow(["SALA", "TOP", "EQUIPO", "KILLS", "TOTAL"])
        for e in sorted(sala.values(), key=lambda x: x["pos"]):
            writer.writerow([num_sala, e["pos"], e["nombre"], e["kills"], e["total"]])


def registrar_equipo(nombre_equipo, pos, kills, message):
    global sala_actual
    if pos < 1 or pos > 50:
        bot.reply_to(message, "⚠️ La posición debe estar entre 1 y 50.")
        return
    if kills < 0:
        bot.reply_to(message, "⚠️ Las kills no pueden ser negativas.")
        return

    total = calcular_puntos(pos, kills)
    sala_actual[nombre_equipo] = {
        "nombre": nombre_equipo,
        "pos":    pos,
        "kills":  kills,
        "total":  total
    }

    if pos == 1:
        resumen = tabla_sala_texto(sala_actual)
        cerrar_sala()

        mvp_texto = ""
        if mvp_candidatos:
            mejor = max(mvp_candidatos, key=lambda x: x["kills"])
            mvp_texto = f"\n🔥 *MVP DE LA SALA*\n👤 *{mejor['nombre']}*   {mejor['kills']} kills\n"

        msg = resumen + mvp_texto + f"\n✅ *Sala {numero_sala} cerrada.*"

        if salas_por_jornada > 0 and numero_sala >= salas_por_jornada:
            bot.reply_to(message, msg, parse_mode="Markdown")
            cerrar_jornada_automatica(message)
        else:
            restantes = (salas_por_jornada - numero_sala) if salas_por_jornada > 0 else "?"
            bot.reply_to(message, msg + f"\n📋 Salas restantes hoy: *{restantes}*", parse_mode="Markdown")
    else:
        bot.reply_to(
            message,
            f"✅ *{nombre_equipo}*\n"
            f"   Top {pos}   {kills} kills   *{total} pts*\n"
            f"   _{len(sala_actual)} registrados en sala actual_",
            parse_mode="Markdown"
        )


def cerrar_jornada_automatica(message):
    global tabla_jornada, tabla_torneo, numero_jornada, numero_sala
    global slots, esperando_slots, mvp_candidatos, modo_actual, salas_por_jornada, jornadas_torneo

    respuesta = tabla_jornada_texto()

    if mvp_candidatos:
        mejor = max(mvp_candidatos, key=lambda x: x["kills"])
        respuesta += f"\n🔥 *MVP*\n👤 *{mejor['nombre']}*   {mejor['kills']} kills\n"

    if modo_actual == MODO_SCRIM:
        respuesta += f"\n\n🏁 *¡JORNADA DE SCRIM TERMINADA!*\n📋 Salas jugadas: *{numero_sala}*\n_Los datos del scrim no se acumulan._"
        bot.send_message(message.chat.id, respuesta, parse_mode="Markdown")
        # Descartar todo del scrim
        tabla_jornada     = {}
        sala_actual       = {}
        numero_sala       = 0
        mvp_candidatos    = []
        slots             = {}
        esperando_slots   = False
        modo_actual       = MODO_NINGUNO
        salas_por_jornada = 0

    elif modo_actual == MODO_TORNEO:
        numero_jornada += 1
        for nombre, datos in tabla_jornada.items():
            if nombre not in tabla_torneo:
                tabla_torneo[nombre] = {"pts": 0, "kills": 0}
            tabla_torneo[nombre]["pts"]   += datos["pts"]
            tabla_torneo[nombre]["kills"] += datos["kills"]

        respuesta += f"\n\n🏁 *¡JORNADA {numero_jornada} TERMINADA!*\n📋 Salas jugadas: *{numero_sala}*"

        if numero_jornada >= jornadas_torneo:
            respuesta += f"\n\n🏆 *¡TORNEO FINALIZADO! ({jornadas_torneo} jornadas)*"
            bot.send_message(message.chat.id, respuesta, parse_mode="Markdown")
            bot.send_message(
                message.chat.id,
                tabla_torneo_texto() + "\n\n🎉 *¡Resultados finales del torneo!*",
                parse_mode="Markdown"
            )
            reiniciar_todo()
        else:
            restantes = jornadas_torneo - numero_jornada
            respuesta += f"\n_Jornadas restantes del torneo: *{restantes}*_"
            bot.send_message(message.chat.id, respuesta, parse_mode="Markdown")
            # Reiniciar solo el día
            tabla_jornada   = {}
            sala_actual     = {}
            numero_sala     = 0
            mvp_candidatos  = []
            slots           = {}
            esperando_slots = False
            bot.send_message(
                message.chat.id,
                "🔄 *Jornada cerrada. Día reiniciado.*\nUsa `/iniciojornada` para la siguiente jornada.",
                parse_mode="Markdown"
            )


def reiniciar_todo():
    global slots, sala_actual, historial_salas, tabla_jornada, tabla_torneo
    global mvp_candidatos, numero_sala, numero_jornada, modo_actual
    global salas_por_jornada, jornadas_torneo, esperando_slots, esperando_salas, esperando_jornadas
    slots = {}; sala_actual = {}; historial_salas = []; tabla_jornada = {}; tabla_torneo = {}
    mvp_candidatos = []; numero_sala = 0; numero_jornada = 0
    modo_actual = MODO_NINGUNO; salas_por_jornada = 0; jornadas_torneo = 0
    esperando_slots = False; esperando_salas = False; esperando_jornadas = False


# ──────────────────────────────────────────────────────────
#  COMANDOS
# ──────────────────────────────────────────────────────────
@bot.message_handler(commands=["start", "ayuda"])
def cmd_ayuda(message):
    if not autorizado(message): return
    bot.send_message(message.chat.id, (
        "🎮  *BOT VYPER TORNEO — MENÚ PRINCIPAL*\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "*🚀 INICIO*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "▸ `/iniciartorneo` — Torneo oficial\n"
        "   _Elige jornadas (15-20) y salas por día (3-6)_\n\n"
        "▸ `/iniciarscrim` — Modo entrenamiento\n"
        "   _Elige salas (3-6), datos se descartan al terminar_\n\n"
        "▸ `/iniciojornada` — Cargar equipos (hasta 50)\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "*🎯 REGISTRAR*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "▸ `A 3 8` — Slot, posición, kills\n"
        "▸ `CLAN ZENIN 3 8` — Por nombre\n"
        "▸ `/mvp Nombre 15` — Registrar MVP\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "*📊 CONSULTAS*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "▸ `(suma las tablas)` — Tabla del día actual\n"
        "▸ `(ver jornadas acumuladas)` — Acumulado del torneo\n"
        "▸ `/tabla` — Ver sala en curso\n"
        "▸ `/jornada` — Ver tabla del día\n"
        "▸ `/slots` — Ver equipos cargados\n"
        "▸ `/estado` — Progreso actual\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "*⚙️ ADMINISTRACIÓN*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "▸ `/finsala` — Cerrar sala sin Top 1\n"
        "▸ `/nuevajornada` — Reiniciar día\n"
        "▸ `/nuevotorneo` — ⚠️ Borrar todo\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "*🏆 PUNTOS VYPER*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "`Top 1=25  Top 2=23  Top 3=21`\n"
        "`Top 4=18  Top 5=15  Top 6=12`\n"
        "`Top 7=9   Top 8=6   Top 9+=0`\n"
        "`Kills = 1 punto c/u`"
    ), parse_mode="Markdown")


@bot.message_handler(commands=["iniciartorneo"])
def cmd_iniciar_torneo(message):
    if not autorizado(message): return
    global modo_actual, esperando_jornadas
    if modo_actual != MODO_NINGUNO:
        bot.reply_to(message, f"⚠️ Ya hay un modo activo: *{modo_actual}*.\nUsa `/nuevotorneo` para reiniciar.", parse_mode="Markdown")
        return
    modo_actual = MODO_TORNEO
    esperando_jornadas = True
    bot.reply_to(message,
        "🏆 *Modo TORNEO activado.*\n\n"
        "¿Cuántas jornadas tendrá el torneo?\n"
        "Responde con un número del *15 al 20*.",
        parse_mode="Markdown"
    )


@bot.message_handler(commands=["iniciarscrim"])
def cmd_iniciar_scrim(message):
    if not autorizado(message): return
    global modo_actual, esperando_salas
    if modo_actual != MODO_NINGUNO:
        bot.reply_to(message, f"⚠️ Ya hay un modo activo: *{modo_actual}*.\nUsa `/nuevotorneo` para reiniciar.", parse_mode="Markdown")
        return
    modo_actual = MODO_SCRIM
    esperando_salas = True
    bot.reply_to(message,
        "🎯 *Modo SCRIM activado.*\n\n"
        "¿Cuántas salas se jugarán?\n"
        "Responde con un número del *3 al 6*.",
        parse_mode="Markdown"
    )


@bot.message_handler(commands=["iniciojornada"])
def cmd_inicio_jornada(message):
    if not autorizado(message): return
    global esperando_slots
    if modo_actual == MODO_NINGUNO:
        bot.reply_to(message,
            "⚠️ Primero activa un modo:\n"
            "▸ `/iniciartorneo` — Torneo oficial\n"
            "▸ `/iniciarscrim` — Entrenamiento",
            parse_mode="Markdown"
        )
        return
    esperando_slots = True
    bot.reply_to(message,
        "📋 Listo. Pega ahora la tabla con los equipos.\n\n"
        "*Formatos aceptados:*\n"
        "• `SLOT 01 │ Clan: NOMBRE`\n"
        "• `⚡1. NOMBRE`\n"
        "• `1. NOMBRE`\n\n"
        "_Soporta hasta 50 equipos._",
        parse_mode="Markdown"
    )


@bot.message_handler(commands=["slots"])
def cmd_slots(message):
    if not autorizado(message): return
    bot.reply_to(message, mostrar_slots())


@bot.message_handler(commands=["mvp"])
def cmd_mvp(message):
    if not autorizado(message): return
    partes = message.text.strip().split(maxsplit=2)
    if len(partes) < 3:
        bot.reply_to(message, "⚠️ Formato: `/mvp NombreJugador kills`", parse_mode="Markdown")
        return
    try:
        nombre_j = partes[1].upper()
        kills_j  = int(partes[2])
        mvp_candidatos.append({"nombre": nombre_j, "kills": kills_j})
        bot.reply_to(message, f"🎯 *{nombre_j}*  —  {kills_j} kills  ✅ MVP registrado.", parse_mode="Markdown")
    except ValueError:
        bot.reply_to(message, "⚠️ Ejemplo: `/mvp DragonX 15`", parse_mode="Markdown")


@bot.message_handler(commands=["tabla"])
def cmd_tabla(message):
    if not autorizado(message): return
    if not sala_actual:
        bot.reply_to(message, "📭 No hay equipos en la sala actual.")
        return
    bot.reply_to(message, tabla_sala_texto(sala_actual), parse_mode="Markdown")


@bot.message_handler(commands=["jornada"])
def cmd_jornada(message):
    if not autorizado(message): return
    bot.reply_to(message, tabla_jornada_texto(), parse_mode="Markdown")


@bot.message_handler(commands=["estado"])
def cmd_estado(message):
    if not autorizado(message): return
    n = len(sala_actual)
    modo_str = {MODO_TORNEO: "🏆 TORNEO", MODO_SCRIM: "🎯 SCRIM", MODO_NINGUNO: "⚪ Sin modo"}.get(modo_actual, "?")
    info = (
        f"📋 *ESTADO ACTUAL*\n\n"
        f"Modo:                *{modo_str}*\n"
        f"Salas cerradas hoy:  *{numero_sala}*\n"
        f"Salas por jornada:   *{salas_por_jornada if salas_por_jornada else '—'}*\n"
        f"Equipos en sala:     *{n}*\n"
    )
    if modo_actual == MODO_TORNEO:
        info += (
            f"Jornada actual:      *{numero_jornada + 1}/{jornadas_torneo}*\n"
            f"Jornadas restantes:  *{jornadas_torneo - numero_jornada}*\n"
        )
    bot.reply_to(message, info, parse_mode="Markdown")


@bot.message_handler(commands=["finsala"])
def cmd_finsala(message):
    if not autorizado(message): return
    if not sala_actual:
        bot.reply_to(message, "⚠️ No hay sala activa para cerrar.")
        return
    resumen = tabla_sala_texto(sala_actual)
    cerrar_sala()
    bot.reply_to(message, resumen + f"\n\n✅ Sala {numero_sala} cerrada manualmente.", parse_mode="Markdown")
    if salas_por_jornada > 0 and numero_sala >= salas_por_jornada:
        cerrar_jornada_automatica(message)


@bot.message_handler(commands=["nuevajornada"])
def cmd_nueva_jornada(message):
    if not autorizado(message): return
    global sala_actual, historial_salas, tabla_jornada, mvp_candidatos, numero_sala, slots, esperando_slots
    sala_actual = {}; historial_salas = []; tabla_jornada = {}
    mvp_candidatos = []; numero_sala = 0; slots = {}; esperando_slots = False
    bot.reply_to(message,
        "🔄 Día reiniciado.\n_El acumulado del torneo se conserva._\nUsa `/iniciojornada` para cargar equipos.",
        parse_mode="Markdown"
    )


@bot.message_handler(commands=["nuevotorneo"])
def cmd_nuevo_torneo(message):
    if not autorizado(message): return
    reiniciar_todo()
    bot.reply_to(message,
        "🗑️ *Todo reiniciado desde cero.*\n"
        "Usa `/iniciartorneo` o `/iniciarscrim` para empezar.",
        parse_mode="Markdown"
    )


# ──────────────────────────────────────────────────────────
#  HANDLER PRINCIPAL — TEXTO LIBRE
# ──────────────────────────────────────────────────────────
@bot.message_handler(func=lambda m: True)
def handle_texto(message):
    if not autorizado(message): return
    global esperando_slots, esperando_salas, esperando_jornadas
    global salas_por_jornada, jornadas_torneo, modo_actual

    texto = message.text.strip()

    # ── Esperando número de jornadas ──────────────────────
    if esperando_jornadas:
        try:
            n = int(texto)
            if 15 <= n <= 20:
                jornadas_torneo    = n
                esperando_jornadas = False
                esperando_salas    = True
                bot.reply_to(message,
                    f"✅ Torneo de *{n} jornadas* configurado.\n\n"
                    f"¿Cuántas salas se jugarán por jornada?\n"
                    f"Responde con un número del *3 al 6*.",
                    parse_mode="Markdown"
                )
            else:
                bot.reply_to(message, "⚠️ El número debe estar entre *15 y 20*.", parse_mode="Markdown")
        except ValueError:
            bot.reply_to(message, "⚠️ Escribe solo el número. Ejemplo: `18`", parse_mode="Markdown")
        return

    # ── Esperando número de salas ──────────────────────────
    if esperando_salas:
        try:
            n = int(texto)
            if 3 <= n <= 6:
                salas_por_jornada = n
                esperando_salas   = False
                modo_str = "TORNEO" if modo_actual == MODO_TORNEO else "SCRIM"
                extra = f" de *{jornadas_torneo} jornadas*" if modo_actual == MODO_TORNEO else ""
                bot.reply_to(message,
                    f"✅ *{modo_str}{extra}* — *{n} salas* por jornada.\n\n"
                    f"Usa `/iniciojornada` para cargar los equipos.",
                    parse_mode="Markdown"
                )
            else:
                bot.reply_to(message, "⚠️ El número debe estar entre *3 y 6*.", parse_mode="Markdown")
        except ValueError:
            bot.reply_to(message, "⚠️ Escribe solo el número. Ejemplo: `4`", parse_mode="Markdown")
        return

    # ── Recibir lista de slots ─────────────────────────────
    if esperando_slots:
        resultado = parsear_slots(texto)
        if resultado and len(resultado) >= 2:
            slots.update(resultado)
            esperando_slots = False
            bot.reply_to(
                message,
                f"✅ *{len(slots)} equipos cargados.*\n\n"
                + mostrar_slots()
                + "\n\n🎮 ¡Listo! Registra con la letra: `A 3 8`",
                parse_mode="Markdown"
            )
        else:
            bot.reply_to(message,
                "⚠️ No pude leer la lista.\n"
                "Formatos válidos:\n"
                "`SLOT 01 │ Clan: NOMBRE`\n"
                "`⚡1. NOMBRE` o `1. NOMBRE`\n"
                "Intenta de nuevo.",
                parse_mode="Markdown"
            )
        return

    # ── (suma las tablas) → tabla del día, NO acumula ─────
    if re.search(r'\(?suma\s+las\s+tablas\)?', texto, re.IGNORECASE):
        if sala_actual:
            cerrar_sala()
        if not tabla_jornada:
            bot.reply_to(message, "⚠️ No hay datos del día para mostrar.")
            return
        respuesta = tabla_jornada_texto()
        if mvp_candidatos:
            mejor = max(mvp_candidatos, key=lambda x: x["kills"])
            respuesta += f"\n🔥 *MVP*\n👤 *{mejor['nombre']}*   {mejor['kills']} kills\n"
        respuesta += f"\n📌 *Salas jugadas hoy: {numero_sala}*"
        bot.reply_to(message, respuesta, parse_mode="Markdown")
        return

    # ── (ver jornadas acumuladas) → acumulado del torneo ──
    if re.search(r'\(?ver\s+jornadas\s+acumuladas\)?', texto, re.IGNORECASE):
        if modo_actual != MODO_TORNEO:
            bot.reply_to(message, "⚠️ Solo disponible en modo torneo.")
            return
        bot.reply_to(message, tabla_torneo_texto(), parse_mode="Markdown")
        return

    # ── Registro por letra: "A 3 8" ───────────────────────
    partes = texto.split()
    if len(partes) == 3 and partes[0].upper() in LETRAS and slots:
        letra = partes[0].upper()
        try:
            pos   = int(partes[1])
            kills = int(partes[2])
            nombre_equipo = slots.get(letra)
            if not nombre_equipo:
                bot.reply_to(message, f"⚠️ El slot *{letra}* no tiene equipo asignado.", parse_mode="Markdown")
                return
            registrar_equipo(nombre_equipo, pos, kills, message)
            return
        except ValueError:
            pass

    # ── Registro por nombre completo: "CLAN ZENIN 3 8" ────
    if len(partes) >= 3:
        try:
            kills = int(partes[-1])
            pos   = int(partes[-2])
            nombre_equipo = " ".join(partes[:-2]).upper().strip()
            if nombre_equipo:
                registrar_equipo(nombre_equipo, pos, kills, message)
                return
        except ValueError:
            pass

    # ── Aviso de formato incorrecto ────────────────────────
    if any(ch.isdigit() for ch in texto) and not texto.startswith("/"):
        bot.reply_to(message,
            "⚠️ No entendí ese formato.\n"
            "Usa la letra:   `A 3 8`\n"
            "O el nombre:    `CLAN ZENIN 3 8`",
            parse_mode="Markdown"
        )


print("✅ Bot VYPER Torneo iniciado. Esperando mensajes...")
bot.infinity_polling()
