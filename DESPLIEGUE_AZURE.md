# Despliegue de InnovVentas + InnovBot en Microsoft Azure App Service (Linux / Python)

Esta guía resume los pasos exactos para publicar `innovbot_proyecto/` en una sola URL pública (`https://<tu-app>.azurewebsites.net`) usando **Azure App Service (Linux)**.

---

## 1. Preparar el repositorio en GitHub
1. Asegúrate de subir únicamente el contenido de la carpeta `innovbot_proyecto/`.
2. Verifica que el archivo `.gitignore` esté presente para **NO** subir `.env`, `.venv/`, `__pycache__/` ni `data/innovventas.db`.

---

## 2. Crear el recurso Web App en Azure Portal
- **Suscripción:** Azure for Students
- **Grupo de recursos:** `rg-innovventas-chatbot-prod` (o `rg-innovventas-bot-westus`)
- **Región:** `West US`
- **Publicar:** Código
- **Pila de tiempo de ejecución:** `Python 3.12` (o `Python 3.11`)
- **Sistema operativo:** `Linux`
- **Plan de precios:** `Free F1` (o `Basic B1`)

---

## 3. Variables de entorno en Azure App Service
En Azure Portal → tu Web App → **Configuración (Settings)** → **Variables de entorno (Environment variables)** → **Configuración de la aplicación**, agrega:

| Nombre | Valor |
| :--- | :--- |
| `USE_AZURE` | `true` |
| `AZURE_LANGUAGE_ENDPOINT` | `https://lang-innovventas-prod.cognitiveservices.azure.com/` |
| `AZURE_LANGUAGE_KEY` | *(Tu Clave 1 de `lang-innovventas-prod`)* |
| `AZURE_CQA_PROJECT` | `InnovVentas-FAQ-KB` |
| `AZURE_CQA_DEPLOYMENT_NAME` | `production` |
| `USE_AZURE_CQA` | `true` |
| `USE_AZURE_TEXT_ANALYTICS` | `true` |
| `USE_AZURE_CLU` | `false` |
| `SCM_DO_BUILD_DURING_DEPLOYMENT` | `true` |

Haz clic en **Aplicar** y **Guardar**.

---

## 4. Comando de inicio exacto (Startup Command)
En Azure Portal → tu Web App → **Configuración** → **Configuración general (Configuration → General settings)** → campo **Comando de inicio (Startup Command)**, pega exactamente:

```bash
gunicorn -w 2 -k uvicorn.workers.UvicornWorker backend.main:app --bind 0.0.0.0:$PORT
```

> **Nota:** FastAPI sirve automáticamente la tienda web en `/` y los archivos estáticos en `/static`, por lo que toda la aplicación (frontend + backend + InnovBot) funciona bajo la misma URL pública de Azure.

---

## 5. Verificación tras el despliegue
1. Abre `https://<tu-app>.azurewebsites.net/api/health` y verifica `"azure_mode": true`.
2. Abre `https://<tu-app>.azurewebsites.net/`, realiza una compra de prueba con Tarjeta o Yape/Plin para generar un código `IV-2026-XXXX` y rastréalo en **Mis Pedidos** y en **InnovBot**.
