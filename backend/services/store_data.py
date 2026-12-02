"""
Gestión del catálogo de 104 productos, inventario en vivo con descuento de stock,
persistencia de órdenes en SQLite, búsqueda/filtrado, tickets y KPIs para InnovVentas.
"""
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import random
import re
import sqlite3
from typing import Dict, List, Optional

from .catalog_data import PRODUCTS

# Base de datos SQLite ligera (compatible con local y Azure App Service Linux)
_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
try:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    DB_PATH = _DATA_DIR / "innovventas.db"
except Exception:
    DB_PATH = Path("/tmp/innovventas.db")


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def _init_db() -> None:
    try:
        with closing(_get_conn()) as conn:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS orders (
                        order_id TEXT PRIMARY KEY,
                        created_at TEXT NOT NULL,
                        customer_name TEXT NOT NULL,
                        customer_doc TEXT NOT NULL,
                        customer_email TEXT NOT NULL,
                        customer_phone TEXT,
                        doc_type TEXT NOT NULL,
                        delivery_method TEXT NOT NULL,
                        city TEXT NOT NULL,
                        address TEXT,
                        payment_method TEXT NOT NULL,
                        payment_detail TEXT,
                        installments INTEGER DEFAULT 1,
                        subtotal REAL NOT NULL,
                        igv REAL NOT NULL,
                        shipping REAL NOT NULL,
                        total REAL NOT NULL,
                        status TEXT NOT NULL,
                        eta TEXT NOT NULL,
                        items_json TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS stock_overrides (
                        product_id TEXT PRIMARY KEY,
                        stock INTEGER NOT NULL
                    )
                    """
                )
                rows = conn.execute("SELECT product_id, stock FROM stock_overrides").fetchall()
                stock_map = {r["product_id"]: r["stock"] for r in rows}
                for p in PRODUCTS:
                    if p["id"] in stock_map:
                        p["stock"] = max(0, int(stock_map[p["id"]]))
    except Exception:
        pass


_init_db()

# Pedidos de demostración precargados
DEMO_ORDERS: Dict[str, Dict] = {
    "IV-4582": {
        "order_id": "IV-4582",
        "created_at": "2026-12-01 10:15:00",
        "customer_name": "Cliente Demo InnovVentas",
        "doc_type": "Boleta",
        "delivery_method": "Envío a domicilio",
        "city": "Piura",
        "payment_method": "Tarjeta (Visa)",
        "installments": 6,
        "subtotal": 4088.00,
        "igv": 623.59,
        "shipping": 0.00,
        "total": 4088.00,
        "status": "En camino a Piura (Agencia Olva Courier)",
        "eta": "Entrega estimada: mañana entre 9:00 a. m. y 6:00 p. m.",
        "items": [
            {"id": "IV-LAP-001", "name": "Laptop ASUS TUF Gaming F15 15.6\" FHD 144Hz", "qty": 1, "price": 3899.00},
            {"id": "IV-PER-001", "name": "Mouse Gamer Logitech G502 HERO 25K DPI", "qty": 1, "price": 189.00},
        ],
    },
    "IV-4610": {
        "order_id": "IV-4610",
        "created_at": "2026-12-01 16:40:00",
        "customer_name": "Cliente Demo InnovVentas",
        "doc_type": "Boleta",
        "delivery_method": "Retiro en tienda",
        "city": "Piura",
        "payment_method": "Yape",
        "installments": 1,
        "subtotal": 879.00,
        "igv": 134.08,
        "shipping": 0.00,
        "total": 879.00,
        "status": "Listo para recojo en tienda (Sede Piura Centro)",
        "eta": "Disponible hoy hasta las 7:00 p. m. presentando tu DNI.",
        "items": [
            {"id": "IV-MON-001", "name": "Monitor LG UltraGear 27\" QHD IPS 165Hz", "qty": 1, "price": 879.00},
        ],
    },
}

SUPPORT_TICKETS: List[Dict] = []

METRICS: Dict = {
    "total_messages": 0,
    "azure_calls": 0,
    "local_calls": 0,
    "resolved_automatically": 0,
    "fallbacks": 0,
    "human_escalations": 0,
    "proactive_cart_triggers": 0,
    "assisted_cart_adds": 0,
    "assisted_checkouts": 0,
    "pii_redactions": 0,
    "sentiments": {"positive": 0, "neutral": 0, "negative": 0},
    "csat_scores": [],
    "latencies_ms": [],
    "intents_count": {},
}

CATEGORY_ALIASES = {
    "laptop": "Laptops",
    "laptops": "Laptops",
    "notebook": "Laptops",
    "monitor": "Monitores",
    "monitores": "Monitores",
    "pantalla": "Monitores",
    "tarjeta gráfica": "Tarjetas Gráficas",
    "tarjeta grafica": "Tarjetas Gráficas",
    "tarjetas gráficas": "Tarjetas Gráficas",
    "tarjetas graficas": "Tarjetas Gráficas",
    "gpu": "Tarjetas Gráficas",
    "procesador": "Procesadores",
    "procesadores": "Procesadores",
    "cpu": "Procesadores",
    "placa madre": "Placas Madre",
    "placas madre": "Placas Madre",
    "motherboard": "Placas Madre",
    "ram": "RAM",
    "memoria ram": "RAM",
    "memoria": "RAM",
    "ssd": "SSD",
    "almacenamiento": "SSD",
    "nvme": "SSD",
    "disco": "SSD",
    "periféricos": "Periféricos",
    "perifericos": "Periféricos",
    "mouse": "Periféricos",
    "teclado": "Periféricos",
    "audio": "Audio",
    "audífonos": "Audio",
    "audifonos": "Audio",
    "headset": "Audio",
    "micrófono": "Audio",
    "microfono": "Audio",
    "redes": "Redes",
    "router": "Redes",
    "switch": "Redes",
    "wifi": "Redes",
}


def _normalize_category(cat: Optional[str]) -> Optional[str]:
    if not cat:
        return None
    low = cat.strip().lower()
    if low in ("all", "todos", "todas"):
        return None
    return CATEGORY_ALIASES.get(low, cat)


def get_catalog_facets() -> Dict:
    cat_counts: Dict[str, int] = {}
    brand_counts: Dict[str, int] = {}
    for p in PRODUCTS:
        cat_counts[p["category"]] = cat_counts.get(p["category"], 0) + 1
        brand_counts[p["brand"]] = brand_counts.get(p["brand"], 0) + 1
    top_brands = sorted(brand_counts.items(), key=lambda x: (-x[1], x[0]))
    return {
        "total_products": len(PRODUCTS),
        "categories": [{"name": k, "count": v} for k, v in cat_counts.items()],
        "brands": [{"name": k, "count": v} for k, v in top_brands],
    }


def search_products(
    q: str = "",
    category: Optional[str] = None,
    brands: Optional[List[str]] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    in_stock: bool = False,
    sort: str = "relevancia",
    page: int = 1,
    page_size: int = 12,
) -> Dict:
    norm_cat = _normalize_category(category)
    brand_set = {b.strip().lower() for b in (brands or []) if b.strip()}
    tokens = [t for t in re.findall(r"[a-záéíóúñ0-9]+", q.lower()) if len(t) >= 2]

    scored = []
    for p in PRODUCTS:
        if norm_cat and p["category"].lower() != norm_cat.lower():
            continue
        if brand_set and p["brand"].lower() not in brand_set:
            continue
        if min_price is not None and p["price"] < min_price:
            continue
        if max_price is not None and p["price"] > max_price:
            continue
        if in_stock and p["stock"] <= 0:
            continue

        score = 0
        if tokens:
            haystack = " ".join([
                p["id"],
                p["name"],
                p["brand"],
                p["category"],
                " ".join(p["specs"].values()),
                " ".join(p["use_cases"]),
            ]).lower()
            hits = sum(1 for t in tokens if t in haystack)
            if hits == 0:
                continue
            score = hits * 10
            if q.lower() in p["name"].lower():
                score += 25
        scored.append((score, p))

    if sort == "menor-precio":
        scored.sort(key=lambda x: x[1]["price"])
    elif sort == "mayor-precio":
        scored.sort(key=lambda x: -x[1]["price"])
    else:
        scored.sort(key=lambda x: (-x[0], -x[1]["stock"]))

    total = len(scored)
    page = max(1, page)
    page_size = max(1, min(48, page_size))
    total_pages = max(1, (total + page_size - 1) // page_size)
    if page > total_pages:
        page = total_pages

    start = (page - 1) * page_size
    items = [p for _, p in scored[start : start + page_size]]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


def find_product_by_query(
    text: str, brand: Optional[str] = None, category: Optional[str] = None
) -> Optional[Dict]:
    norm_cat = _normalize_category(category)
    tokens = [
        t for t in re.findall(r"[a-záéíóúñ0-9]+", text.lower())
        if len(t) >= 2 and t not in {
            "que", "qué", "tiene", "tienen", "stock", "precio", "cuesta",
            "especificaciones", "specs", "ficha", "tecnica", "técnica",
            "hay", "disponible", "disponibilidad", "del", "las", "los",
            "una", "para", "con", "sobre", "dame", "ver", "quedan", "unidades",
            "procesador", "memoria", "ram", "tarjeta", "placa", "madre",
        }
    ]

    best_prod = None
    best_score = 0
    for p in PRODUCTS:
        score = 0
        name_l = p["name"].lower()
        specs_l = " ".join(p["specs"].values()).lower()
        if p["id"].lower() in text.lower():
            score += 100
        if brand and p["brand"].lower() == brand.lower():
            score += 12
        if norm_cat and p["category"].lower() == norm_cat.lower():
            score += 8
        for t in tokens:
            if t in name_l:
                score += 10
            elif t in specs_l:
                score += 4
        if score > best_score:
            best_score = score
            best_prod = p

    return best_prod if best_score >= 10 else None


def get_product_by_id(product_id: str) -> Optional[Dict]:
    for p in PRODUCTS:
        if p["id"] == product_id:
            return p
    return None


def recommend_products(
    text: str,
    max_price: Optional[float] = None,
    category: Optional[str] = None,
    cheap_first: bool = False,
    limit: int = 5,
) -> List[Dict]:
    q = text.lower()
    norm_cat = _normalize_category(category)
    results = []
    for p in PRODUCTS:
        if p["stock"] <= 0:
            continue
        if max_price is not None and p["price"] > max_price:
            continue
        if norm_cat and p["category"].lower() != norm_cat.lower():
            continue
        score = 0
        for uc in p["use_cases"]:
            if uc in q:
                score += 3
        if p["brand"].lower() in q:
            score += 3
        if score > 0 or max_price is not None or norm_cat or cheap_first:
            results.append((score, p))

    if cheap_first:
        results.sort(key=lambda x: (x[1]["price"], -x[0]))
    elif max_price is not None:
        results.sort(key=lambda x: (-x[0], -x[1]["price"]))
    else:
        results.sort(key=lambda x: (-x[0], x[1]["price"]))

    if not results:
        return []
    return [p for _, p in results[:limit]]


# ==================== ÓRDENES Y DESCUENTO DE STOCK ====================

def _row_to_order(row: sqlite3.Row) -> Dict:
    return {
        "order_id": row["order_id"],
        "created_at": row["created_at"],
        "customer_name": row["customer_name"],
        "customer_doc": row["customer_doc"],
        "customer_email": row["customer_email"],
        "customer_phone": row["customer_phone"],
        "doc_type": row["doc_type"],
        "delivery_method": row["delivery_method"],
        "city": row["city"],
        "address": row["address"],
        "payment_method": row["payment_method"],
        "payment_detail": row["payment_detail"],
        "installments": row["installments"],
        "subtotal": row["subtotal"],
        "igv": row["igv"],
        "shipping": row["shipping"],
        "total": row["total"],
        "status": row["status"],
        "eta": row["eta"],
        "items": json.loads(row["items_json"]),
    }


def create_order(payload: Dict) -> Dict:
    raw_items = payload.get("items") or []
    if not raw_items:
        raise ValueError("El carrito está vacío.")

    validated_items = []
    subtotal = 0.0

    # Validar stock disponible para todos los ítems antes de descontar
    for entry in raw_items:
        pid = entry.get("id")
        qty = int(entry.get("qty", 1))
        prod = get_product_by_id(pid)
        if not prod:
            raise ValueError(f"Producto no encontrado: {pid}")
        if qty <= 0:
            raise ValueError(f"Cantidad inválida para {prod['name']}.")
        if prod["stock"] < qty:
            raise ValueError(f"Stock insuficiente para {prod['name']} (disponible: {prod['stock']} uds.).")
        subtotal += prod["price"] * qty
        validated_items.append({
            "id": prod["id"],
            "name": prod["name"],
            "brand": prod["brand"],
            "qty": qty,
            "price": prod["price"],
            "image_url": prod["image_url"],
        })

    # Descontar stock en memoria y persistir en SQLite
    for item in validated_items:
        prod = get_product_by_id(item["id"])
        prod["stock"] = max(0, prod["stock"] - item["qty"])

    delivery_method = payload.get("delivery_method", "Envío a domicilio")
    city = payload.get("city", "Piura")
    if delivery_method == "Retiro en tienda":
        shipping = 0.0
        status = f"Confirmado · En preparación para retiro en tienda ({city})"
        eta = "Listo para recojo en menos de 2 horas presentando tu DNI."
    else:
        if city.lower() in ("lima", "piura"):
            shipping = 0.0 if subtotal >= 350.0 else 15.0
            eta = f"Entrega estimada en {city}: 24 a 48 horas hábiles."
        else:
            shipping = 22.0
            eta = f"Entrega estimada en {city}: 3 a 5 días hábiles vía Olva Courier / Shalom."
        status = f"Pago confirmado · Preparando despacho a {city}"

    # En Perú los precios mostrados incluyen IGV (18%)
    total = round(subtotal + shipping, 2)
    igv = round(subtotal - (subtotal / 1.18), 2)

    order_id = f"IV-2026-{random.randint(1000, 9999)}"
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    installments = int(payload.get("installments", 1))

    order_obj = {
        "order_id": order_id,
        "created_at": created_at,
        "customer_name": payload.get("customer_name", "Cliente InnovVentas"),
        "customer_doc": payload.get("customer_doc", ""),
        "customer_email": payload.get("customer_email", ""),
        "customer_phone": payload.get("customer_phone", ""),
        "doc_type": payload.get("doc_type", "Boleta"),
        "delivery_method": delivery_method,
        "city": city,
        "address": payload.get("address", ""),
        "payment_method": payload.get("payment_method", "Tarjeta"),
        "payment_detail": payload.get("payment_detail", ""),
        "installments": installments,
        "subtotal": round(subtotal, 2),
        "igv": igv,
        "shipping": shipping,
        "total": total,
        "status": status,
        "eta": eta,
        "items": validated_items,
    }

    try:
        with closing(_get_conn()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        order_obj["order_id"],
                        order_obj["created_at"],
                        order_obj["customer_name"],
                        order_obj["customer_doc"],
                        order_obj["customer_email"],
                        order_obj["customer_phone"],
                        order_obj["doc_type"],
                        order_obj["delivery_method"],
                        order_obj["city"],
                        order_obj["address"],
                        order_obj["payment_method"],
                        order_obj["payment_detail"],
                        order_obj["installments"],
                        order_obj["subtotal"],
                        order_obj["igv"],
                        order_obj["shipping"],
                        order_obj["total"],
                        order_obj["status"],
                        order_obj["eta"],
                        json.dumps(order_obj["items"], ensure_ascii=False),
                    ),
                )
                for item in validated_items:
                    prod = get_product_by_id(item["id"])
                    conn.execute(
                        "INSERT OR REPLACE INTO stock_overrides (product_id, stock) VALUES (?, ?)",
                        (prod["id"], prod["stock"]),
                    )
    except Exception:
        # Si el disco fuera de solo lectura, respaldar en memoria
        DEMO_ORDERS[order_id] = order_obj

    METRICS["assisted_checkouts"] += 1
    return order_obj


def get_order_by_id(order_id: str) -> Optional[Dict]:
    code = order_id.strip().upper()
    try:
        with closing(_get_conn()) as conn:
            row = conn.execute("SELECT * FROM orders WHERE UPPER(order_id) = ?", (code,)).fetchone()
            if row:
                return _row_to_order(row)
    except Exception:
        pass
    return DEMO_ORDERS.get(code)


def list_all_orders() -> List[Dict]:
    orders: List[Dict] = []
    try:
        with closing(_get_conn()) as conn:
            rows = conn.execute("SELECT * FROM orders ORDER BY created_at DESC LIMIT 30").fetchall()
            orders.extend(_row_to_order(r) for r in rows)
    except Exception:
        pass
    existing_ids = {o["order_id"] for o in orders}
    for demo in DEMO_ORDERS.values():
        if demo["order_id"] not in existing_ids:
            orders.append(demo)
    return orders


def create_support_ticket(session_id: str, issue: str, customer_note: str = "") -> Dict:
    ticket_id = f"TCK-{1001 + len(SUPPORT_TICKETS)}"
    ticket = {
        "ticket_id": ticket_id,
        "session_id": session_id,
        "issue": issue,
        "note": customer_note,
        "status": "Abierto - Prioridad Alta",
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    SUPPORT_TICKETS.append(ticket)
    return ticket


def get_kpi_summary() -> Dict:
    total = METRICS["total_messages"]
    csat_list = METRICS["csat_scores"]
    avg_csat = round((sum(csat_list) / len(csat_list)) * 20, 1) if csat_list else 0.0
    lat_list = METRICS["latencies_ms"]
    avg_lat = round(sum(lat_list) / len(lat_list), 1) if lat_list else 0.0
    containment = (
        round((METRICS["resolved_automatically"] / total) * 100, 1) if total > 0 else 100.0
    )
    fallback_rate = round((METRICS["fallbacks"] / total) * 100, 1) if total > 0 else 0.0
    return {
        "total_messages": total,
        "azure_calls": METRICS["azure_calls"],
        "local_calls": METRICS["local_calls"],
        "containment_rate_pct": containment,
        "fallback_rate_pct": fallback_rate,
        "human_escalations": METRICS["human_escalations"],
        "proactive_cart_triggers": METRICS["proactive_cart_triggers"],
        "assisted_cart_adds": METRICS["assisted_cart_adds"],
        "assisted_checkouts": METRICS["assisted_checkouts"],
        "pii_redactions": METRICS["pii_redactions"],
        "csat_pct": avg_csat,
        "csat_responses": len(csat_list),
        "avg_latency_ms": avg_lat,
        "sentiments": METRICS["sentiments"],
        "intents_count": METRICS["intents_count"],
        "open_tickets": len(SUPPORT_TICKETS),
        "catalog_size": len(PRODUCTS),
        "total_orders": len(list_all_orders()),
    }
