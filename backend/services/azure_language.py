"""
Cliente asíncrono para los servicios reales de Microsoft Azure AI Language
configurado para la región West US (Azure for Students):
- Custom Question Answering (InnovVentas-FAQ-KB en production) -> Azure real
- Text Analytics (Análisis de Sentimientos y filtro PII) -> Azure real
- CLU (intenciones/entidades) -> Híbrido local por defecto (USE_AZURE_CLU=false),
  ya que la región West US no soporta CLU.
"""
import os
from typing import Dict, Optional
import httpx

from .fallback_engine import (
    analyze_sentiment_local,
    predict_clu_local,
    query_faq_local,
    redact_pii_local,
)


def _bool_env(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None or val.strip() == "":
        return default
    return val.strip().lower() in ("true", "1", "yes", "on")


def _get_config() -> Dict:
    endpoint = (os.getenv("AZURE_LANGUAGE_ENDPOINT") or "").strip().rstrip("/")
    key = (os.getenv("AZURE_LANGUAGE_KEY") or "").strip()
    base_azure = _bool_env("USE_AZURE", False) and bool(endpoint) and bool(key)
    return {
        "use_azure": base_azure,
        "use_cqa": base_azure and _bool_env("USE_AZURE_CQA", True),
        "use_text_analytics": base_azure and _bool_env("USE_AZURE_TEXT_ANALYTICS", True),
        "use_clu": base_azure and _bool_env("USE_AZURE_CLU", False),
        "endpoint": endpoint,
        "key": key,
        "clu_project": os.getenv("AZURE_CLU_PROJECT") or os.getenv("AZURE_CLU_PROJECT_NAME") or "InnovVentas-CLU",
        "clu_deployment": os.getenv("AZURE_CLU_DEPLOYMENT_NAME", "production"),
        "cqa_project": os.getenv("AZURE_CQA_PROJECT") or os.getenv("AZURE_CQA_PROJECT_NAME") or "InnovVentas-FAQ-KB",
        "cqa_deployment": os.getenv("AZURE_CQA_DEPLOYMENT_NAME", "production"),
    }


def is_azure_enabled() -> bool:
    return bool(_get_config()["use_azure"])


def get_service_status() -> Dict:
    cfg = _get_config()
    return {
        "azure_connected": cfg["use_azure"],
        "region": "West US" if cfg["use_azure"] else "Local",
        "cqa": "Azure AI Language (CQA)" if cfg["use_cqa"] else "Híbrido Local",
        "text_analytics": "Azure AI Language (Text Analytics)" if cfg["use_text_analytics"] else "Híbrido Local",
        "clu": "Azure AI Language (CLU)" if cfg["use_clu"] else "Híbrido Local (West US sin CLU)",
    }


async def analyze_sentiment(text: str) -> Dict:
    cfg = _get_config()
    if not cfg["use_text_analytics"]:
        return analyze_sentiment_local(text)

    url = f"{cfg['endpoint']}/language/:analyze-text?api-version=2023-04-01"
    headers = {"Ocp-Apim-Subscription-Key": cfg["key"], "Content-Type": "application/json"}
    payload = {
        "kind": "SentimentAnalysis",
        "analysisInput": {
            "documents": [{"id": "1", "language": "es", "text": text}]
        },
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            r = await client.post(url, headers=headers, json=payload)
            r.raise_for_status()
            doc = r.json()["results"]["documents"][0]
            return {
                "sentiment": doc["sentiment"],
                "scores": doc["confidenceScores"],
                "source": "Azure AI Language (Text Analytics)",
            }
    except Exception:
        res = analyze_sentiment_local(text)
        res["source"] = "Híbrido Local (Respaldo Sentimiento)"
        return res


async def redact_pii(text: str) -> Dict:
    cfg = _get_config()
    if not cfg["use_text_analytics"]:
        return redact_pii_local(text)

    url = f"{cfg['endpoint']}/language/:analyze-text?api-version=2023-04-01"
    headers = {"Ocp-Apim-Subscription-Key": cfg["key"], "Content-Type": "application/json"}
    payload = {
        "kind": "PiiEntityRecognition",
        "analysisInput": {
            "documents": [{"id": "1", "language": "es", "text": text}]
        },
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            r = await client.post(url, headers=headers, json=payload)
            r.raise_for_status()
            doc = r.json()["results"]["documents"][0]
            cats = sorted({e["category"] for e in doc.get("entities", [])})
            return {
                "redacted_text": doc.get("redactedText", text),
                "pii_detected": len(cats) > 0,
                "pii_categories": cats,
                "source": "Azure AI Language (PII)",
            }
    except Exception:
        return redact_pii_local(text)


async def predict_clu(text: str) -> Dict:
    cfg = _get_config()
    if not cfg["use_clu"]:
        res = predict_clu_local(text)
        if cfg["use_azure"]:
            res["source"] = "CLU Híbrido Local (West US)"
        return res

    url = f"{cfg['endpoint']}/language/:analyze-conversations?api-version=2022-10-01-preview"
    headers = {"Ocp-Apim-Subscription-Key": cfg["key"], "Content-Type": "application/json"}
    payload = {
        "kind": "Conversation",
        "analysisInput": {
            "conversationItem": {
                "id": "1",
                "participantId": "user",
                "language": "es",
                "text": text,
            }
        },
        "parameters": {
            "projectName": cfg["clu_project"],
            "deploymentName": cfg["clu_deployment"],
            "verbose": True,
        },
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            r = await client.post(url, headers=headers, json=payload)
            r.raise_for_status()
            pred = r.json()["result"]["prediction"]
            top_intent = pred.get("topIntent", "None")
            intents = pred.get("intents", [])
            conf = intents[0]["confidenceScore"] if intents else 0.0
            entities = {e["category"]: e["text"] for e in pred.get("entities", [])}
            return {
                "top_intent": top_intent,
                "confidence": round(float(conf), 3),
                "entities": entities,
                "source": "Azure AI Language (CLU)",
            }
    except Exception:
        res = predict_clu_local(text)
        res["source"] = "CLU Híbrido Local (Respaldo)"
        return res


async def query_custom_qa(text: str) -> Optional[Dict]:
    cfg = _get_config()
    if not cfg["use_cqa"]:
        return query_faq_local(text)

    url = (
        f"{cfg['endpoint']}/language/:query-knowledgebases"
        f"?projectName={cfg['cqa_project']}&api-version=2021-10-01&deploymentName={cfg['cqa_deployment']}"
    )
    headers = {"Ocp-Apim-Subscription-Key": cfg["key"], "Content-Type": "application/json"}
    payload = {"question": text, "top": 1, "confidenceScoreThreshold": 0.45}
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            r = await client.post(url, headers=headers, json=payload)
            r.raise_for_status()
            answers = r.json().get("answers", [])
            if answers and answers[0].get("id", -1) != -1:
                ans = answers[0]
                return {
                    "question": (ans.get("questions") or [""])[0],
                    "answer": ans.get("answer", ""),
                    "confidence": round(float(ans.get("confidenceScore", 0.0)), 3),
                    "source": "Azure AI Language (Custom QA)",
                }
            return None
    except Exception:
        return query_faq_local(text)
