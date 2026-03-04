# 🎮 BOT VYPER TORNEO

Bot de puntaje automático para torneos Free Fire con sistema de puntos VYPER.

---

## ▶️ CORRER LOCAL

### 1. Instalar dependencias
```bash
pip install -r requirements.txt
```

### 2. Crear tu archivo .env
```bash
cp .env.example .env
```
Luego edita `.env` y rellena:
```
TELEGRAM_TOKEN=tu_token_aqui
ADMIN_ID=tu_id_de_telegram_aqui
```

> 💡 Para saber tu ID de Telegram, escríbele a @userinfobot

### 3. Correr el bot
```bash
python bot.py
```

---

## 🚀 SUBIR A RAILWAY (24/7)

### 1. Sube el proyecto a GitHub
```bash
git init
git add .
git commit -m "bot vyper torneo"
git remote add origin https://github.com/TU_USUARIO/TU_REPO.git
git push -u origin main
```

### 2. Crear proyecto en Railway
1. Entra a [railway.app](https://railway.app) y crea cuenta
2. **New Project** → **Deploy from GitHub repo**
3. Selecciona tu repositorio

### 3. Configurar variables de entorno en Railway
En tu proyecto Railway → **Variables** → agregar:
```
TELEGRAM_TOKEN = tu_token_aqui
ADMIN_ID       = tu_id_de_telegram_aqui
```

### 4. Verificar que usa el Procfile
Railway detecta el `Procfile` automáticamente.  
El bot arranca como **worker** (no necesita puerto web).

---

## 📋 COMANDOS DEL BOT

| Comando | Descripción |
|---|---|
| `/start` o `/ayuda` | Menú principal |
| `/iniciojornada` | Cargar 25 equipos |
| `A 3 8` | Registrar equipo (letra, posición, kills) |
| `/mvp Nombre 15` | Registrar candidato MVP |
| `(suma las tablas)` | Tabla final de la jornada |
| `/tabla` | Ver sala actual |
| `/jornada` | Ver tabla acumulada |
| `/slots` | Ver equipos asignados A-Y |
| `/estado` | Progreso de la sala |
| `/finsala` | Cerrar sala manualmente |
| `/nuevajornada` | Reiniciar todo |

---

## 🏆 SISTEMA DE PUNTOS VYPER

| Posición | Puntos |
|---|---|
| Top 1 | 25 pts |
| Top 2 | 23 pts |
| Top 3 | 21 pts |
| Top 4 | 18 pts |
| Top 5 | 15 pts |
| Top 6 | 12 pts |
| Top 7 | 9 pts |
| Top 8 | 6 pts |
| Top 9-25 | 0 pts |
| Cada kill | +1 pt |
