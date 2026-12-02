"""
InnovBot Backend — FastAPI + Microsoft Azure AI Language (West US)
Listo para ejecución local y despliegue en Microsoft Azure App Service (Linux / Python).
"""
import asyncio
import os
import re
import time
from pathlib import Path
from typing import Dict, List, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

from .services.azure_language import (
    analyze_sentiment,
    get_service_status,
    is_azure_enabled,
    predict_clu,
    query_custom_qa,
    redact_pii,
)
from .services.store_data import (
    METRICS,
    PRODUCTS,
    create_order,
    create_support_ticket,
    find_product_by_query,
    get_catalog_facets,
    get_kpi_summary,
    get_order_by_id,
    get_product_by_id,
    list_all_orders,
    recommend_products,
    search_products,
)

app = FastAPI(
    title="InnovVentas E-commerce + InnovBot",
    description="Plataforma E-commerce tecnológica con pasarela de pagos, gestión de pedidos y asistente virtual InnovBot conectado a Microsoft Azure AI Language.",
    version="2.5.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

SESSIONS: Dict[str, Dict] = {}
FRONTEND_DIR = BASE_DIR / "frontend"


class ChatRequest(BaseModel):
    session_id: str = "session-web"
    message: str


class CsatRequest(BaseModel):
    session_id: str = "session-web"
    rating: int


class CartEventRequest(BaseModel):
    event_type: str


class TicketRequest(BaseModel):
    session_id: str = "session-web"
    issue: str
    note: str = ""


class OrderItemInput(BaseModel):
    id: str
    qty: int = 1


class OrderCreateRequest(BaseModel):
    customer_name: str
    customer_doc: str
    customer_email: str
    customer_phone: str = ""
    doc_type: str = "Boleta"
    delivery_method: str = "Envío a domicilio"
    city: str = "Piura"
    address: str = ""
    payment_method: str = "Tarjeta de Crédito / Débito"
    payment_detail: str = ""
    installments: int = 1
    items: List[OrderItemInput]


def _get_session(session_id: str) -> Dict:
    if session_id not in SESSIONS:
        SESSIONS[session_id] = {"fallback_streak": 0, "escalated": False, "history": []}
    return SESSIONS[session_id]


@app.get("/api/health")
async def health():
    status = get_service_status()
    return {
        "status": "ok",
        "azure_mode": status["azure_connected"],
        "services": status,
        "catalog_size": len(PRODUCTS),
    }


@app.get("/api/facets")
async def facets():
    return get_catalog_facets()


@app.get("/api/products")
async def list_products(
    q: str = Query(default=""),
    category: Optional[str] = Query(default=None),
    brands: Optional[str] = Query(default=None),
    min_price: Optional[float] = Query(default=None),
    max_price: Optional[float] = Query(default=None),
    in_stock: bool = Query(default=False),
    sort: str = Query(default="relevancia"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=12, ge=1, le=48),
):
    brand_list = [b.strip() for b in brands.split(",") if b.strip()] if brands else None
    return search_products(
        q=q,
        category=category,
        brands=brand_list,
        min_price=min_price,
        max_price=max_price,
        in_stock=in_stock,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@app.get("/api/products/{product_id}")
async def product_detail(product_id: str):
    prod = get_product_by_id(product_id)
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    acc = get_product_by_id(prod["recommended_accessory_id"]) if prod.get("recommended_accessory_id") else None
    return {"product": prod, "recommended_accessory": acc}


@app.post("/api/orders")
async def place_order(req: OrderCreateRequest):
    try:
        order = create_order(req.model_dump())
        return {"ok": True, "order": order, "kpis": get_kpi_summary()}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/orders")
async def get_orders():
    return {"orders": list_all_orders()}


@app.get("/api/orders/{order_id}")
async def get_order(order_id: str):
    order = get_order_by_id(order_id)
    if not order:
        raise HTTPException(status_code=404, detail=f"Pedido {order_id} no encontrado")
    return {"order": order}


@app.get("/api/metrics")
async def metrics():
    return {
        "azure_mode": is_azure_enabled(),
        "services": get_service_status(),
        "kpis": get_kpi_summary(),
    }


@app.post("/api/csat")
async def submit_csat(req: CsatRequest):
    rating = max(1, min(5, req.rating))
    METRICS["csat_scores"].append(rating)
    return {"ok": True, "rating": rating, "kpis": get_kpi_summary()}


@app.post("/api/cart/event")
async def cart_event(req: CartEventRequest):
    if req.event_type == "proactive_trigger":
        METRICS["proactive_cart_triggers"] += 1
    elif req.event_type == "assisted_add":
        METRICS["assisted_cart_adds"] += 1
    elif req.event_type == "checkout_completed":
        METRICS["assisted_checkouts"] += 1
    return {"ok": True, "kpis": get_kpi_summary()}


@app.post("/api/ticket")
async def create_ticket(req: TicketRequest):
    ticket = create_support_ticket(req.session_id, req.issue, req.note)
    return {"ok": True, "ticket": ticket, "kpis": get_kpi_summary()}


@app.post("/api/chat")
async def chat(req: ChatRequest):
    start_ts = time.perf_counter()
    session = _get_session(req.session_id)
    user_msg = req.message.strip()

    clu_threshold = float(os.getenv("CLU_CONFIDENCE_THRESHOLD", "0.70"))
    neg_threshold = float(os.getenv("SENTIMENT_ESCALATION_THRESHOLD", "0.25"))

    clu_res, sent_res, pii_res = await asyncio.gather(
        predict_clu(user_msg),
        analyze_sentiment(user_msg),
        redact_pii(user_msg),
    )

    METRICS["total_messages"] += 1
    used_azure_any = (
        "Azure AI Language" in sent_res["source"]
        or "Azure AI Language" in pii_res["source"]
        or "Azure AI Language" in clu_res["source"]
    )
    if pii_res["pii_detected"]:
        METRICS["pii_redactions"] += 1

    sentiment = sent_res["sentiment"]
    if sentiment in METRICS["sentiments"]:
        METRICS["sentiments"][sentiment] += 1

    top_intent = clu_res["top_intent"]
    confidence = clu_res["confidence"]
    entities = clu_res["entities"]

    # Detección directa de código de pedido (ej. IV-2026-4821 o IV-4582)
    order_code_match = re.search(r"iv-(?:\d{4}-)?\d{4}", user_msg.lower())
    if order_code_match:
        top_intent = "ConsultarEnvioPedido"
        confidence = max(confidence, 0.96)

    METRICS["intents_count"][top_intent] = METRICS["intents_count"].get(top_intent, 0) + 1

    reply_text = ""
    cards: List[Dict] = []
    quick_replies: List[str] = []
    escalated = False
    resolved_auto = True
    cqa_source = None

    neg_score = float(sent_res.get("scores", {}).get("negative", 0.0))

    # 1) Escalamiento a asesor humano
    if top_intent == "EscalarAgenteHumano" or (sentiment == "negative" and (1.0 - neg_score) <= neg_threshold):
        escalated = True
        resolved_auto = False
        session["escalated"] = True
        session["fallback_streak"] = 0
        METRICS["human_escalations"] += 1
        ticket = create_support_ticket(req.session_id, "Escalamiento a Asesor Humano", pii_res["redacted_text"])
        reply_text = (
            f"Comprendo tu consulta y quiero asegurar una atención inmediata. "
            f"He derivado tu historial completo a un **asesor humano de InnovVentas** "
            f"(Ticket **{ticket['ticket_id']}**) para que no tengas que repetir la información."
        )
        quick_replies = ["Consultar métodos de pago", "Ver laptops recomendadas", "Política de garantía"]

    # 2) Saludos iniciales
    elif re.match(r"^(hola|buenos d[ií]as|buenas tardes|buenas noches|hey|saludos)\b", user_msg.lower()):
        session["fallback_streak"] = 0
        reply_text = (
            "Hola, soy **InnovBot**, asistente virtual de Inteligencia Artificial de **InnovVentas**. "
            "Puedo consultar en tiempo real nuestro catálogo de 104 productos, filtrar por presupuesto, "
            "rastrear pedidos (ej. IV-2026-XXXX o IV-4582) y responder dudas sobre pagos, envíos o soporte."
        )
        quick_replies = [
            "¿Qué laptops tienes menores a S/ 3500?",
            "¿Tienen en stock la RTX 4060?",
            "¿Aceptan Yape o cuotas sin intereses?",
            "Rastrear pedido IV-4582",
        ]

    # 3) Intenciones reconocidas
    elif confidence >= clu_threshold:
        session["fallback_streak"] = 0

        if top_intent == "ConsultarEspecificaciones":
            prod = find_product_by_query(
                user_msg,
                brand=entities.get("Marca"),
                category=entities.get("CategoriaProducto"),
            )
            if prod:
                specs_lines = "\n".join(f"• **{k}:** {v}" for k, v in prod["specs"].items())
                reply_text = (
                    f"Especificaciones técnicas de **{prod['name']}** "
                    f"(SKU: {prod['id']} | Precio: **S/ {prod['price']:,.2f}** | Stock: **{prod['stock']} uds.**):\n\n"
                    f"{specs_lines}"
                )
                cards.append(prod)
                acc = get_product_by_id(prod["recommended_accessory_id"])
                if acc:
                    reply_text += f"\n\nComplemento recomendado: **{acc['name']}** (S/ {acc['price']:,.2f})."
                quick_replies = ["¿Aceptan cuotas sin intereses?", "¿Cuánto demora el envío a Piura?", "Ver más opciones"]
            else:
                reply_text = "Contamos con 104 productos en Laptops, Monitores, Tarjetas Gráficas, Procesadores, Placas Madre, RAM, SSD, Periféricos, Audio y Redes. Indícame el modelo o categoría que te interesa."
                quick_replies = ["¿Qué laptops tienes menores a S/ 3500?", "Specs Ryzen 7 7800X3D", "Specs Samsung 990 PRO"]

        elif top_intent == "VerificarStock":
            prod = find_product_by_query(
                user_msg,
                brand=entities.get("Marca"),
                category=entities.get("CategoriaProducto"),
            )
            if prod:
                reply_text = (
                    f"Confirmado en inventario: contamos con **{prod['stock']} unidades disponibles** de **{prod['name']}** "
                    f"para despacho inmediato o retiro en tienda (Precio: **S/ {prod['price']:,.2f}**)."
                )
                cards.append(prod)
                quick_replies = ["¿Cuánto demora el envío?", "¿Aceptan Yape o cuotas?", "Ver ficha técnica"]
            else:
                sample = recommend_products(user_msg, category=entities.get("CategoriaProducto"), limit=4)
                lines = "\n".join(f"• **{p['name']}**: {p['stock']} uds. (S/ {p['price']:,.2f})" for p in sample)
                reply_text = f"Disponibilidad inmediata en almacén:\n\n{lines}"
                cards.extend(sample[:2])
                quick_replies = ["¿Aceptan cuotas sin intereses?", "Envío a Piura y Lima"]

        elif top_intent == "ConsultarMetodosPago":
            faq = await query_custom_qa(user_msg)
            if faq:
                cqa_source = faq["source"]
                if "Azure AI Language" in cqa_source:
                    used_azure_any = True
                reply_text = faq["answer"]
            else:
                reply_text = (
                    "Aceptamos tarjetas Visa, Mastercard, American Express y Diners (hasta 6 cuotas sin intereses con BCP, BBVA e Interbank desde S/ 500), "
                    "Yape, Plin, transferencia bancaria y PagoEfectivo. Emitimos boleta y factura electrónica con RUC."
                )
            quick_replies = ["¿Emiten factura electrónica con RUC?", "¿Cuál es el costo de envío?", "¿Cuántos meses de garantía tienen?"]

        elif top_intent == "ConsultarEnvioPedido":
            if order_code_match:
                code = order_code_match.group(0).upper()
                order = get_order_by_id(code)
                if order:
                    items_desc = ", ".join(f"{it['name']} (x{it['qty']})" for it in order["items"])
                    reply_text = (
                        f"**Seguimiento del pedido {order['order_id']}**\n"
                        f"• **Cliente:** {order['customer_name']}\n"
                        f"• **Productos:** {items_desc}\n"
                        f"• **Total pagado:** S/ {order['total']:,.2f} ({order['payment_method']})\n"
                        f"• **Estado:** {order['status']}\n"
                        f"• **Estimación:** {order['eta']}"
                    )
                else:
                    reply_text = f"No se encontró el pedido **{code}**. Verifica el código (por ejemplo, IV-4582 o un código IV-2026-XXXX generado al comprar) o revisa la sección **Mis Pedidos**."
            else:
                faq = await query_custom_qa(user_msg)
                if faq:
                    cqa_source = faq["source"]
                    if "Azure AI Language" in cqa_source:
                        used_azure_any = True
                    reply_text = faq["answer"]
                else:
                    reply_text = (
                        "Envío a Lima Metropolitana y Piura ciudad en 24 a 48 horas hábiles (S/ 15, o gratis en compras desde S/ 350). "
                        "Otras provincias en 3 a 5 días hábiles vía Olva Courier o Shalom. También disponemos de retiro en tienda gratuito."
                    )
            quick_replies = ["Rastrear pedido IV-4582", "¿Cuentan con recojo en tienda?", "¿Aceptan cuotas sin intereses?"]

        elif top_intent == "AsistenciaCompraYRecomendacion":
            max_price = float(entities["Presupuesto"]) if "Presupuesto" in entities and entities["Presupuesto"].isdigit() else None
            cat = entities.get("CategoriaProducto")
            cheap_first = entities.get("Orden") == "menor-precio"
            recs = recommend_products(
                user_msg,
                max_price=max_price,
                category=cat,
                cheap_first=cheap_first,
                limit=5,
            )
            if recs:
                cat_label = cat if cat else "productos"
                if max_price is not None:
                    header = f"Encontré **{len(recs)} {cat_label.lower()}** disponibles hasta **S/ {max_price:,.2f}** en InnovVentas:\n\n"
                elif cheap_first:
                    header = f"Estas son las **{len(recs)} opciones más económicas** en **{cat_label}** con stock inmediato:\n\n"
                else:
                    header = f"Según tus requerimientos, estas son las **{len(recs)} mejores opciones** en **{cat_label}**:\n\n"
                lines = "\n".join(
                    f"• **{p['name']}** — **S/ {p['price']:,.2f}** (Stock: {p['stock']} uds.)"
                    for p in recs
                )
                reply_text = header + lines
                cards.extend(recs[:3])
            else:
                closest = recommend_products(user_msg, max_price=None, category=cat, cheap_first=True, limit=3)
                lines = "\n".join(
                    f"• **{p['name']}** — **S/ {p['price']:,.2f}** (Stock: {p['stock']} uds.)"
                    for p in closest
                )
                reply_text = (
                    f"Actualmente no tenemos {cat.lower() if cat else 'productos'} por debajo de **S/ {max_price:,.2f}**, "
                    f"pero estas son las opciones más accesibles disponibles ahora mismo:\n\n{lines}"
                )
                cards.extend(closest[:3])
            quick_replies = ["¿Aceptan cuotas sin intereses?", "¿Cuánto demora el envío?", "¿Qué garantía tienen?"]

        elif top_intent == "SoporteTecnicoBasico":
            faq = await query_custom_qa(user_msg)
            if faq:
                cqa_source = faq["source"]
                if "Azure AI Language" in cqa_source:
                    used_azure_any = True
                reply_text = faq["answer"]
            else:
                reply_text = (
                    "**Soporte Técnico Básico InnovVentas:**\n"
                    "1) Comprueba las conexiones de energía y realiza un reinicio eléctrico.\n"
                    "2) Verifica que los controladores oficiales estén actualizados.\n"
                    "3) Todos nuestros equipos incluyen de 12 a 36 meses de garantía oficial.\n\n"
                    "Si el problema continúa, puedo derivarte con un especialista técnico."
                )
            quick_replies = ["Mi laptop no enciende", "Mi equipo no conecta al Wi-Fi", "Hablar con un asesor humano"]

    # 4) Fallback -> Custom QA en Azure
    else:
        faq = await query_custom_qa(user_msg)
        if faq and faq["confidence"] >= 0.50:
            cqa_source = faq["source"]
            if "Azure AI Language" in cqa_source:
                used_azure_any = True
            session["fallback_streak"] = 0
            reply_text = faq["answer"]
            quick_replies = ["Consultar stock", "Ver recomendaciones", "Hablar con un asesor"]
        else:
            session["fallback_streak"] += 1
            METRICS["fallbacks"] += 1
            resolved_auto = False

            if session["fallback_streak"] >= 2:
                escalated = True
                session["escalated"] = True
                session["fallback_streak"] = 0
                METRICS["human_escalations"] += 1
                ticket = create_support_ticket(req.session_id, "Escalamiento automático (2 fallbacks)", pii_res["redacted_text"])
                reply_text = (
                    f"No logré identificar con precisión tu consulta tras dos intentos. "
                    f"Te he conectado con un **asesor humano** bajo el Ticket **{ticket['ticket_id']}**."
                )
                quick_replies = ["Ver métodos de pago", "Consultar envíos"]
            else:
                reply_text = (
                    "No estoy seguro de haber interpretado tu solicitud. "
                    "¿Podrías indicar el producto o elegir una de estas opciones?"
                )
                quick_replies = [
                    "¿Qué laptops tienes menores a S/ 3500?",
                    "¿Aceptan Yape o cuotas sin intereses?",
                    "¿Cuál es el costo de envío?",
                    "Hablar con un asesor humano",
                ]

    if used_azure_any:
        METRICS["azure_calls"] += 1
    else:
        METRICS["local_calls"] += 1

    if resolved_auto:
        METRICS["resolved_automatically"] += 1

    latency_ms = round((time.perf_counter() - start_ts) * 1000, 1)
    METRICS["latencies_ms"].append(latency_ms)
    session["history"].append({"user": pii_res["redacted_text"], "bot": reply_text})

    return {
        "reply": reply_text,
        "cards": cards,
        "quick_replies": quick_replies,
        "escalated": escalated,
        "ask_csat": True,
        "telemetry": {
            "intent": top_intent,
            "confidence": confidence,
            "entities": entities,
            "sentiment": sentiment,
            "sentiment_scores": sent_res.get("scores", {}),
            "pii_detected": pii_res["pii_detected"],
            "pii_categories": pii_res["pii_categories"],
            "redacted_input": pii_res["redacted_text"],
            "clu_source": clu_res["source"],
            "cqa_source": cqa_source,
            "sentiment_source": sent_res["source"],
            "latency_ms": latency_ms,
        },
        "kpis": get_kpi_summary(),
    }


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return FileResponse(FRONTEND_DIR / "favicon.svg", media_type="image/svg+xml")


@app.get("/")
async def root():
    return FileResponse(FRONTEND_DIR / "index.html")


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("backend.main:app", host="0.0.0.0", port=port)
