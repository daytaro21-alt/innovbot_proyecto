# InnovBot — Demo E-commerce InnovVentas (AI-900T00)

Asistente virtual de Inteligencia Artificial Conversacional construido con **Python + FastAPI** y **Microsoft Azure AI Language** (*CLU*, *Custom Question Answering* y *Text Analytics*).

## Cómo iniciar el servidor localmente

Desde la carpeta `innovbot_proyecto/`:

```powershell
python -m uvicorn backend.main:app --reload --port 8000
```

Luego abre en tu navegador: **http://127.0.0.1:8000**

## Conectar con tu suscripción de Azure for Students

1. Edita `.env` y coloca tus credenciales de `lang-innovventas-prod`:
   ```env
   USE_AZURE=true
   AZURE_LANGUAGE_ENDPOINT=https://TU-RECURSO.cognitiveservices.azure.com/
   AZURE_LANGUAGE_KEY=TU_CLAVE_1
   ```
2. Reinicia el servidor Uvicorn y verás el indicador verde **"Microsoft Azure AI Language (Conectado)"** en la parte superior de la tienda.
