import telebot
import csv
import os
import re

# ============================================================
#  CONFIGURACIÓN — token y admin ID desde variables de entorno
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

# A=slot1, B=slot2 ... Y=slot25
LETRAS = "ABCDEFGHIJKLMNOPQRSTUVWXY"

# ─── ESTADO EN MEMORIA ──────────────────────────────────────
slots           = {}   # { "A": "CLAN ZENIN", ... }
sala_actual     = {}   # { "CLAN ZENIN": {pos, kills, total} }
historial_salas = []
tabla_jornada   = {}   # { "CLAN ZENIN": {"pts": total, "kills": total_kills} } — solo el día actual
tabla_torneo    = {}   # { "CLAN ZENIN": {"pts": total, "kills": total_kills} } — acumulado de todas las jornadas
mvp_candidatos  = []
numero_sala     = 0
numero_jornada  = 0
esperando_slots = False
# ────────────────────────────────────────────────────────────

SEP  = "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
SEP2 = "──────────────────────────────"

def autorizado(message):
    return message.from_user.id == MI_ID_TELEGRAM

def calcular_puntos(pos, kills):
    return PUNTOS_POSICION.get(pos, 0) + kills * PUNTOS_POR_KILL

# ──────────────────────────────────────────────────────────
#  PARSER DE SLOTS (MEJORADO)
# ──────────────────────────────────────────────────────────
def parsear_slots(texto):
    """
    Lee múltiples formatos:
    1. SLOT 01 │ Clan: NOMBRE
    2. ⚡1. NOMBRE o 1. NOMBRE o 1 NOMBRE
    3. Líneas sueltas (una por equipo en orden)
    """
    equipos = []

    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea:
            continue

        # Formato: SLOT 01 │ Clan: NOMBRE
        m = re.match(r'SLOT\s*(\d+)\s*[│|]\s*(?:Clan:\s*)?(.+)', linea, re.IGNORECASE)
        if m:
            numero = int(m.group(1))
            nombre = m.group(2).strip()
            if nombre:
                equipos.append((numero, nombre.upper()))
            continue

        # Formato: ⚡1. NOMBRE  o  1. NOMBRE  o  1 NOMBRE
        m = re.match(r'^[⚡\s]*(\d+)[\.\ ]+(.+)', linea)
        if m:
            numero = int(m.group(1))
            nombre = m.group(2).strip()
            if nombre:
                equipos.append((numero, nombre.upper()))
            continue

    if len(equipos) < 2:
        return None

    # Ordenar por número y asignar letras
    equipos.sort(key=lambda x: x[0])
    return {LETRAS[i]: nombre for i, (_, nombre) in enumerate(equipos[:25])}


# ──────────────────────────────────────────────────────────
#  TABLAS
# ──────────────────────────────────────────────────────────
def mostrar_slots():
    if not slots:
        return "⚠️ No hay equipos cargados. Envía /iniciojornada primero."
    lineas = [SEP]
    for i, letra in enumerate(LETRAS):
        num    = str(i + 1).zfill(2)
        nombre = slots.get(letra, "—")
        lineas.append(f"SLOT {num}  {letra}  {nombre}")
        if (i + 1) % 5 == 0:
            lineas.append(SEP)
    return "\n".join(lineas)


def _col(texto, ancho):
    """Rellena con espacios a la derecha para columna fija."""
    return str(texto).ljust(ancho)


def tabla_sala_texto(sala):
    equipos  = sorted(sala.values(), key=lambda x: x["pos"])
    ancho_n  = max((len(e["nombre"]) for e in equipos), default=10)
    ancho_n  = max(ancho_n, 14)

    AW = {"top": 5, "nombre": ancho_n, "kills": 6, "pts": 5}
    total_ancho = sum(AW.values()) + 3 * 2

    encabezado = (
        f"{_col('TOP',   AW['top'])}  "
        f"{_col('EQUIPO', AW['nombre'])}  "
        f"{_col('KILLS', AW['kills'])}  "
        f"PTS"
    )
    lineas = [
        SEP,
        "   RESULTADOS DE LA SALA",
        SEP,
        encabezado,
        SEP2[:total_ancho],
    ]
    for e in equipos:
        top_str = f"#{e['pos']}"
        lineas.append(
            f"{_col(top_str, AW['top'])}  "
            f"{_col(e['nombre'], AW['nombre'])}  "
            f"{_col(e['kills'], AW['kills'])}  "
            f"{e['total']}"
        )
    lineas.append(SEP)
    return "```\n" + "\n".join(lineas) + "\n```"


def tabla_jornada_texto():
    if not tabla_jornada:
        return "⚠️ Aún no hay datos de jornada."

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
    lineas = [
        SEP,
        "   TABLA ACUMULADA DE LA JORNADA",
        SEP,
        encabezado,
        SEP2[:total_ancho],
    ]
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
    """Acumulado de TODAS las jornadas."""
    if not tabla_torneo:
        return "⚠️ Aún no hay jornadas cerradas en el torneo."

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
    lineas = [
        SEP,
        f"   TABLA ACUMULADA DEL TORNEO",
        SEP,
        encabezado,
        SEP2[:total_ancho],
    ]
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
        tabla_jornada[nombre]["pts"] += datos["total"]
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

    if pos < 1 or pos > 25:
        bot.reply_to(message, "⚠️ La posición debe estar entre 1 y 25.")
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
            mvp_texto = (
                f"\n🔥 *MVP DE LA SALA*\n"
                f"👤 *{mejor['nombre']}*   {mejor['kills']} kills\n"
            )

        bot.reply_to(
            message,
            resumen
            + mvp_texto
            + f"\n✅ *Sala {numero_sala} cerrada.*  Lista para la siguiente.",
            parse_mode="Markdown"
        )
    else:
        bot.reply_to(
            message,
            f"✅ *{nombre_equipo}*\n"
            f"   Top {pos}   {kills} kills   *{total} pts*\n"
            f"   _{len(sala_actual)}/25 registrados_",
            parse_mode="Markdown"
        )


# ──────────────────────────────────────────────────────────
#  COMANDOS
# ──────────────────────────────────────────────────────────
@bot.message_handler(commands=["start", "ayuda"])
def cmd_ayuda(message):
    if not autorizado(message): return
    bot.send_message(message.chat.id, (
        "🎮  *BOT VYPER TORNEO — MENÚ PRINCIPAL*\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "*📋 GESTIÓN DE JORNADA*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "▸ `/iniciojornada` — Cargar 25 equipos\n"
        "   _Pega la tabla con los slots después_\n\n"
        "▸ `A 3 8` — Registrar equipo\n"
        "   _Letra, posición, kills_\n"
        "   _Top 1 cierra sala automáticamente_\n\n"
        "▸ `/mvp NombreJugador 15` — Registrar MVP\n\n"
        "▸ `(suma las tablas)` — Tabla del día actual\n"
        "   _Suma las salas jugadas hoy_\n\n"
        "▸ `(suma las jornadas)` — Acumula al torneo\n"
        "   _Cierra el día y lo suma al torneo_\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "*📊 CONSULTAS*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "▸ `/tabla` — Ver sala actual\n"
        "▸ `/jornada` — Ver tabla del día\n"
        "▸ `/torneo` — Ver tabla acumulada del torneo\n"
        "▸ `/slots` — Ver equipos asignados (A-Y)\n"
        "▸ `/estado` — Progreso de la sala\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "*⚙️ ADMINISTRACIÓN*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "▸ `/finsala` — Cerrar sala sin Top 1\n"
        "▸ `/nuevajornada` — Reiniciar día (torneo se conserva)\n"
        "▸ `/nuevotorneo` — ⚠️ Reiniciar TODO desde cero\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "*🏆 SISTEMA DE PUNTOS VYPER*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "`Top 1  = 25 pts    Top 5 = 15 pts`\n"
        "`Top 2  = 23 pts    Top 6 = 12 pts`\n"
        "`Top 3  = 21 pts    Top 7 = 9 pts`\n"
        "`Top 4  = 18 pts    Top 8 = 6 pts`\n"
        "`Top 9-25 = 0 pts (solo kills)`\n"
        "`Kills = 1 punto cada una`\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "Bot desarrollado para torneos FF\n"
        "25 equipos | Sistema alfabético A-Y"
    ), parse_mode="Markdown")


@bot.message_handler(commands=["iniciojornada"])
def cmd_inicio_jornada(message):
    if not autorizado(message): return
    global esperando_slots
    esperando_slots = True
    bot.reply_to(message, "📋 Listo. Pega ahora la tabla con los 25 equipos.\n\n*Formatos aceptados:*\n• `SLOT 01 │ Clan: NOMBRE`\n• `⚡1. NOMBRE`\n• `1. NOMBRE`", parse_mode="Markdown")


@bot.message_handler(commands=["slots"])
def cmd_slots(message):
    if not autorizado(message): return
    bot.reply_to(message, mostrar_slots())


@bot.message_handler(commands=["mvp"])
def cmd_mvp(message):
    if not autorizado(message): return
    partes = message.text.strip().split(maxsplit=2)
    if len(partes) < 3:
        bot.reply_to(message, "⚠️ Formato: `/mvp NombreJugador kills`\nEjemplo: `/mvp DragonX 15`", parse_mode="Markdown")
        return
    try:
        nombre_j = partes[1].upper()
        kills_j  = int(partes[2])
        mvp_candidatos.append({"nombre": nombre_j, "kills": kills_j})
        bot.reply_to(message, f"🎯 *{nombre_j}*  —  {kills_j} kills  ✅ candidato MVP registrado.", parse_mode="Markdown")
    except ValueError:
        bot.reply_to(message, "⚠️ Ejemplo correcto: `/mvp DragonX 15`", parse_mode="Markdown")


@bot.message_handler(commands=["tabla"])
def cmd_tabla(message):
    if not autorizado(message): return
    if not sala_actual:
        bot.reply_to(message, "📭 No hay equipos registrados en la sala actual.")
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
    bot.reply_to(message,
        f"📋 Sala *{numero_sala + 1}* en curso\n"
        f"   Equipos registrados:  *{n} / 25*\n"
        f"   Faltan:               *{25 - n}*\n"
        f"   Salas cerradas hoy:   *{numero_sala}*",
        parse_mode="Markdown"
    )


@bot.message_handler(commands=["finsala"])
def cmd_finsala(message):
    if not autorizado(message): return
    if not sala_actual:
        bot.reply_to(message, "⚠️ No hay sala activa para cerrar.")
        return
    resumen = tabla_sala_texto(sala_actual)
    cerrar_sala()
    bot.reply_to(message, resumen + f"\n\n✅ Sala {numero_sala} cerrada manualmente.", parse_mode="Markdown")


@bot.message_handler(commands=["torneo"])
def cmd_torneo(message):
    if not autorizado(message): return
    bot.reply_to(message, tabla_torneo_texto(), parse_mode="Markdown")


@bot.message_handler(commands=["nuevajornada"])
def cmd_nueva_jornada(message):
    if not autorizado(message): return
    global sala_actual, historial_salas, tabla_jornada, mvp_candidatos, numero_sala, slots, esperando_slots
    sala_actual = {}; historial_salas = []; tabla_jornada = {}
    mvp_candidatos = []; numero_sala = 0; slots = {}; esperando_slots = False
    bot.reply_to(message, "🔄 Jornada reiniciada. Usa `/iniciojornada` para cargar los nuevos equipos.\n\n_El acumulado del torneo se conserva. Usa /torneo para verlo._", parse_mode="Markdown")


@bot.message_handler(commands=["nuevotorneo"])
def cmd_nuevo_torneo(message):
    if not autorizado(message): return
    global sala_actual, historial_salas, tabla_jornada, tabla_torneo, mvp_candidatos, numero_sala, numero_jornada, slots, esperando_slots
    sala_actual = {}; historial_salas = []; tabla_jornada = {}; tabla_torneo = {}
    mvp_candidatos = []; numero_sala = 0; numero_jornada = 0; slots = {}; esperando_slots = False
    bot.reply_to(message, "🗑️ *Torneo reiniciado completamente.* Todo desde cero.\nUsa `/iniciojornada` para empezar.", parse_mode="Markdown")


# ──────────────────────────────────────────────────────────
#  HANDLER PRINCIPAL — TEXTO LIBRE
# ──────────────────────────────────────────────────────────
@bot.message_handler(func=lambda m: True)
def handle_texto(message):
    if not autorizado(message): return
    global esperando_slots

    texto = message.text.strip()

    # ── 1. Recibir lista de slots ──────────────────────────
    if esperando_slots:
        resultado = parsear_slots(texto)
        if resultado and len(resultado) >= 2:
            slots.update(resultado)
            esperando_slots = False
            bot.reply_to(
                message,
                f"✅ *{len(slots)} equipos cargados correctamente.*\n\n"
                + mostrar_slots()
                + "\n\n🎮 ¡Listo! Registra resultados con la letra: `A 3 8`",
                parse_mode="Markdown"
            )
        else:
            bot.reply_to(message,
                "⚠️ No pude leer la lista.\n"
                "Asegúrate de usar uno de estos formatos:\n"
                "`SLOT 01 │ Clan: NOMBRE`\n"
                "`⚡1. NOMBRE`\n"
                "`1. NOMBRE`\n"
                "Intenta pegarlo de nuevo.",
                parse_mode="Markdown"
            )
        return

    # ── 2a. (suma las tablas) → tabla del día actual ──────────
    if re.search(r'\(?suma\s+las\s+tablas\)?', texto, re.IGNORECASE):
        if sala_actual:
            cerrar_sala()
        if not tabla_jornada:
            bot.reply_to(message, "⚠️ No hay datos de ninguna sala para sumar.")
            return

        respuesta = tabla_jornada_texto()

        if mvp_candidatos:
            mejor = max(mvp_candidatos, key=lambda x: x["kills"])
            respuesta += (
                f"\n🔥 *MVP DE LA JORNADA*\n"
                f"👤 *{mejor['nombre']}*   {mejor['kills']} kills\n"
            )

        respuesta += f"\n📌 *Salas jugadas esta jornada: {numero_sala}*"
        bot.reply_to(message, respuesta, parse_mode="Markdown")
        return

    # ── 2b. (suma las jornadas) → acumula al torneo y reinicia el día ──
    if re.search(r'\(?suma\s+las\s+jornadas\)?', texto, re.IGNORECASE):
        global tabla_torneo, numero_jornada, tabla_jornada, sala_actual, numero_sala, mvp_candidatos, slots, esperando_slots

        if sala_actual:
            cerrar_sala()

        if not tabla_jornada:
            bot.reply_to(message, "⚠️ No hay datos de jornada para acumular al torneo.")
            return

        # Acumular jornada al torneo
        numero_jornada += 1
        for nombre, datos in tabla_jornada.items():
            if nombre not in tabla_torneo:
                tabla_torneo[nombre] = {"pts": 0, "kills": 0}
            tabla_torneo[nombre]["pts"]   += datos["pts"]
            tabla_torneo[nombre]["kills"] += datos["kills"]

        respuesta = tabla_torneo_texto()
        respuesta += f"\n🏆 *Jornadas acumuladas en el torneo: {numero_jornada}*"
        bot.reply_to(message, respuesta, parse_mode="Markdown")

        # Reiniciar solo el día (torneo se mantiene)
        tabla_jornada   = {}
        sala_actual     = {}
        numero_sala     = 0
        mvp_candidatos  = []
        slots           = {}
        esperando_slots = False
        bot.send_message(message.chat.id,
            "🔄 *Jornada cerrada y acumulada al torneo.*\n"
            "Usa `/iniciojornada` para comenzar el día siguiente.",
            parse_mode="Markdown"
        )
        return

    # ── 3. Registro por letra: "A 3 8" ────────────────────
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

    # ── 4. Registro por nombre completo: "CLAN ZENIN 3 8" ─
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

    # ── 5. Aviso de formato incorrecto ─────────────────────
    if any(ch.isdigit() for ch in texto) and not texto.startswith("/"):
        bot.reply_to(message,
            "⚠️ No entendí ese formato.\n"
            "Usa la letra del slot:  `A 3 8`\n"
            "O el nombre completo:   `CLAN ZENIN 3 8`",
            parse_mode="Markdown"
        )


print("✅ Bot VYPER Torneo iniciado. Esperando mensajes...")
bot.infinity_polling()
