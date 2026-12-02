"""
Motor híbrido local de respaldo (NLP para 10 categorías y 104 productos,
FAQ desde faq_innovventas.tsv, análisis de sentimientos y redacción PII).
"""
import csv
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

FAQ_PATH = Path(__file__).resolve().parents[2] / "azure_assets" / "faq_innovventas.tsv"


def _load_faqs() -> List[Tuple[str, str]]:
    faqs: List[Tuple[str, str]] = []
    if FAQ_PATH.exists():
        with FAQ_PATH.open("r", encoding="utf-8") as f:
            reader = csv.DictReader(f, delimiter="\t")
            for row in reader:
                q = (row.get("Question") or "").strip()
                a = (row.get("Answer") or "").strip()
                if q and a:
                    faqs.append((q, a))
    return faqs


FAQS_CACHE = _load_faqs()


def redact_pii_local(text: str) -> Dict:
    redacted = text
    entities_found = []

    email_pat = r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
    if re.search(email_pat, redacted):
        entities_found.append("Email")
        redacted = re.sub(email_pat, "[CORREO_PROTEGIDO]", redacted)

    dni_pat = r"\b\d{8}\b"
    if re.search(dni_pat, redacted):
        entities_found.append("DNI")
        redacted = re.sub(dni_pat, "[DNI_PROTEGIDO]", redacted)

    phone_pat = r"\b9\d{8}\b"
    if re.search(phone_pat, redacted):
        entities_found.append("Teléfono")
        redacted = re.sub(phone_pat, "[TEL_PROTEGIDO]", redacted)

    return {
        "redacted_text": redacted,
        "pii_detected": len(entities_found) > 0,
        "pii_categories": entities_found,
        "source": "Híbrido Local (PII)",
    }


def analyze_sentiment_local(text: str) -> Dict:
    q = text.lower()
    neg_words = [
        "molesto", "enojado", "pésimo", "pesimo", "horrible", "malo", "estafa",
        "decepcionado", "no sirve", "no me ayuda", "harto", "terrible", "basura",
        "reclamo", "queja", "frustrado", "lento", "defecto", "roto",
    ]
    pos_words = [
        "gracias", "excelente", "genial", "bueno", "perfecto", "increíble",
        "increible", "rápido", "rapido", "ayudó", "ayudo", "encanta", "súper", "super",
    ]

    neg_hits = sum(1 for w in neg_words if w in q)
    pos_hits = sum(1 for w in pos_words if w in q)

    if neg_hits > pos_hits:
        return {
            "sentiment": "negative",
            "scores": {"positive": 0.05, "neutral": 0.15, "negative": 0.80},
            "source": "Híbrido Local (Sentimiento)",
        }
    if pos_hits > neg_hits:
        return {
            "sentiment": "positive",
            "scores": {"positive": 0.86, "neutral": 0.11, "negative": 0.03},
            "source": "Híbrido Local (Sentimiento)",
        }
    return {
        "sentiment": "neutral",
        "scores": {"positive": 0.15, "neutral": 0.78, "negative": 0.07},
        "source": "Híbrido Local (Sentimiento)",
    }


def predict_clu_local(text: str) -> Dict:
    q = text.lower()
    entities: Dict[str, str] = {}

    cat_map = [
        ("tarjetas gráficas", "Tarjetas Gráficas"), ("tarjetas graficas", "Tarjetas Gráficas"),
        ("tarjeta gráfica", "Tarjetas Gráficas"), ("tarjeta grafica", "Tarjetas Gráficas"),
        ("gpu", "Tarjetas Gráficas"), ("rtx", "Tarjetas Gráficas"), ("radeon", "Tarjetas Gráficas"),
        ("placas madre", "Placas Madre"), ("placa madre", "Placas Madre"), ("motherboard", "Placas Madre"), ("b650", "Placas Madre"), ("z790", "Placas Madre"), ("b550", "Placas Madre"),
        ("procesadores", "Procesadores"), ("procesador", "Procesadores"), ("ryzen", "Procesadores"), ("core i", "Procesadores"), ("cpu", "Procesadores"),
        ("laptops", "Laptops"), ("laptop", "Laptops"), ("notebooks", "Laptops"), ("notebook", "Laptops"), ("thinkpad", "Laptops"), ("zenbook", "Laptops"), ("victus", "Laptops"),
        ("monitores", "Monitores"), ("monitor", "Monitores"), ("ultragear", "Monitores"), ("ultrasharp", "Monitores"),
        ("memorias ram", "RAM"), ("memoria ram", "RAM"), ("ddr5", "RAM"), ("ddr4", "RAM"), ("ram", "RAM"),
        ("ssd", "SSD"), ("nvme", "SSD"), ("almacenamiento", "SSD"),
        ("teclados", "Periféricos"), ("teclado", "Periféricos"), ("mouse", "Periféricos"), ("periféricos", "Periféricos"), ("perifericos", "Periféricos"), ("periférico", "Periféricos"),
        ("audífonos", "Audio"), ("audifonos", "Audio"), ("audífono", "Audio"), ("audifono", "Audio"), ("headset", "Audio"), ("micrófono", "Audio"), ("microfono", "Audio"), ("audio", "Audio"),
        ("routers", "Redes"), ("router", "Redes"), ("switches", "Redes"), ("switch", "Redes"), ("mesh", "Redes"), ("access point", "Redes"), ("wi-fi", "Redes"), ("wifi", "Redes"),
    ]
    for kw, cat in cat_map:
        if kw in q:
            entities["CategoriaProducto"] = cat
            break

    brands = [
        "asus", "lenovo", "hp", "msi", "dell", "acer", "lg", "samsung", "gigabyte",
        "benq", "nvidia", "amd", "intel", "asrock", "corsair", "kingston", "g.skill",
        "adata", "crucial", "teamgroup", "western digital", "sandisk", "logitech",
        "keychron", "razer", "redragon", "sony", "hyperx", "bose", "audio-technica",
        "fifine", "tp-link", "ubiquiti",
    ]
    for b in brands:
        if b in q:
            entities["Marca"] = b.upper() if b in ("hp", "msi", "lg", "amd", "asus") else b.title()
            break

    for mp in ["yape", "plin", "visa", "mastercard", "cuotas", "tarjeta de crédito", "tarjeta de débito", "transferencia", "pagoefectivo", "factura", "ruc"]:
        if mp in q:
            entities["MetodoPago"] = mp
            break

    for city in ["piura", "lima", "arequipa", "trujillo", "chiclayo", "cusco"]:
        if city in q:
            entities["Ciudad"] = city.capitalize()
            break

    # Extracción robusta de presupuesto máximo (ej. "menores a S/ 3500", "hasta S/ 2,000", "menos de 1500 soles", "máximo 2000")
    budget_patterns = [
        r"(?:menor(?:es)?\s+a|menos\s+de|hasta|m[aá]ximo|por\s+debajo\s+de|tope\s+de|bajo)\s*(?:s/\s*)?(\d{1,2}[,.]?\d{3}|\d{2,5})",
        r"s/\s*(\d{1,2}[,.]?\d{3}|\d{2,5})",
        r"(\d{1,2}[,.]?\d{3}|\d{2,5})\s*(?:soles|pen|s/)",
    ]
    for pat in budget_patterns:
        m = re.search(pat, q)
        if m:
            raw_num = m.group(1).replace(",", "").replace(".", "")
            if raw_num.isdigit():
                entities["Presupuesto"] = raw_num
                break

    if any(w in q for w in ["barat", "económic", "economic", "más accesible", "mas accesible", "bajo precio"]):
        entities["Orden"] = "menor-precio"

    rules = [
        ("EscalarAgenteHumano", ["asesor", "humano", "persona real", "representante", "hablar con alguien", "pásame con", "pasame con", "operador"], 0.94),
        ("VerificarStock", ["stock", "disponible", "disponibilidad", "quedan", "unidades", "almacén", "almacen", "hay en tienda"], 0.91),
        ("ConsultarEspecificaciones", ["especificac", "procesador", "ficha", "características", "caracteristicas", "compatible", "specs", "cable", "cuánta memoria", "cuanta memoria", "cuánto cuesta", "cuanto cuesta"], 0.90),
        ("ConsultarMetodosPago", ["pago", "pagar", "yape", "plin", "cuotas", "tarjeta de crédito", "factura", "ruc", "transferencia", "boleta"], 0.92),
        ("ConsultarEnvioPedido", ["envío", "envio", "demora", "rastrear", "pedido", "iv-", "recojo", "courier", "shalom", "olva", "entrega"], 0.91),
        ("AsistenciaCompraYRecomendacion", [
            "recomienda", "busco", "quiero comprar", "necesito una", "necesito un", "mejor para",
            "diseño", "programación", "programacion", "estudiar", "accesorio",
            "barat", "económic", "economic", "menores a", "menor a", "menos de",
            "por debajo de", "hasta", "máximo", "maximo", "qué laptops", "que laptops",
            "qué monitores", "que monitores", "qué tarjetas", "que tarjetas",
            "qué procesadores", "que procesadores", "tienes menores", "tienes por",
        ], 0.91),
        ("SoporteTecnicoBasico", ["no enciende", "no conecta", "garantía", "garantia", "devoluci", "cambio", "soporte", "falla", "driver", "ticket", "no responde", "defectuoso"], 0.90),
    ]

    best_intent = "None"
    best_score = 0.35
    for intent, keywords, base_conf in rules:
        hits = sum(1 for kw in keywords if kw in q)
        if hits > 0:
            conf = min(0.98, base_conf + (hits - 1) * 0.03)
            if conf > best_score:
                best_score = conf
                best_intent = intent

    # Si mencionó categoría + presupuesto o "barato", priorizar AsistenciaCompraYRecomendacion
    if "CategoriaProducto" in entities and ("Presupuesto" in entities or "Orden" in entities):
        best_intent = "AsistenciaCompraYRecomendacion"
        best_score = max(best_score, 0.93)
    elif best_intent == "None" and ("CategoriaProducto" in entities or "Marca" in entities):
        best_intent = "ConsultarEspecificaciones"
        best_score = 0.78

    return {
        "top_intent": best_intent,
        "confidence": round(best_score, 3),
        "entities": entities,
        "source": "CLU Híbrido Local",
    }


def query_faq_local(text: str) -> Optional[Dict]:
    q_tokens = set(re.findall(r"[a-záéíóúñ0-9]{3,}", text.lower()))
    if not q_tokens:
        return None

    best_answer = None
    best_question = None
    best_score = 0.0
    for faq_q, faq_a in FAQS_CACHE:
        faq_tokens = set(re.findall(r"[a-záéíóúñ0-9]{3,}", (faq_q + " " + faq_a).lower()))
        overlap = len(q_tokens & faq_tokens)
        score = overlap / max(len(q_tokens), 1)
        if score > best_score:
            best_score = score
            best_question = faq_q
            best_answer = faq_a

    if best_answer and best_score >= 0.25:
        return {
            "question": best_question,
            "answer": best_answer,
            "confidence": round(min(0.95, 0.55 + best_score * 0.4), 3),
            "source": "Híbrido Local (QnA TSV)",
        }
    return None
