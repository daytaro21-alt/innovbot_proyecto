const SESSION_ID = "innovventas-" + Math.random().toString(36).slice(2, 9);
const PLACEHOLDER_IMG = "/static/assets/placeholder.svg";

const state = {
  q: "",
  category: "",
  brands: new Set(),
  minPrice: "",
  maxPrice: "",
  inStock: true,
  sort: "relevancia",
  page: 1,
  pageSize: 12,
};

let currentPageItems = [];
let cart = [];
let showDebugTelemetry = false;
let cartInactivityTimer = null;
let proactiveShown = false;

// Estado de modales
let activeProductDetail = null;
let activeProductQty = 1;
let checkoutPaymentMethod = "Tarjeta";
let lastConfirmedOrder = null;

const $ = (id) => document.getElementById(id);

function formatSoles(amount) {
  return "S/ " + Number(amount).toLocaleString("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatMarkdownLight(text) {
  return escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\*(.+?)\*/g, "<em>$1</em>");
}

async function initApp() {
  bindEvents();
  await Promise.all([checkHealth(), loadFacets(), fetchProducts()]);
  addWelcomeMessage();
}

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    const dot = $("footerStatusDot");
    if (dot) {
      dot.className = "inline-block w-2 h-2 rounded-full " + (data.azure_mode ? "bg-emerald-400" : "bg-amber-400");
    }
    if (data.services) {
      $("svcCqa").textContent = data.services.cqa;
      $("svcText").textContent = data.services.text_analytics;
      $("svcClu").textContent = data.services.clu;
    }
  } catch (e) {}
}

async function loadFacets() {
  try {
    const res = await fetch("/api/facets");
    const data = await res.json();

    const topNav = $("topCategoryNav");
    topNav.innerHTML = [
      `<button type="button" data-cat="" class="top-cat-btn text-primary-container font-semibold">Todos (${data.total_products})</button>`,
      ...data.categories.map(
        (c) => `<button type="button" data-cat="${escapeHtml(c.name)}" class="top-cat-btn hover:text-on-surface transition-colors">${escapeHtml(c.name)}</button>`
      ),
    ].join("");
    topNav.querySelectorAll(".top-cat-btn").forEach((btn) => {
      btn.onclick = () => selectCategory(btn.dataset.cat);
    });

    const sideCats = $("sidebarCategories");
    sideCats.innerHTML = [
      `<li>
        <button type="button" data-cat="" class="side-cat-btn w-full flex items-center justify-between px-2.5 py-1.5 rounded-md bg-secondary-container text-on-secondary-container font-semibold transition-colors">
          <span>Todas las categorías</span>
          <span class="tabular-nums text-[12px]">${data.total_products}</span>
        </button>
      </li>`,
      ...data.categories.map(
        (c) => `<li>
          <button type="button" data-cat="${escapeHtml(c.name)}" class="side-cat-btn w-full flex items-center justify-between px-2.5 py-1.5 rounded-md text-on-surface-variant hover:bg-surface-container-low hover:text-on-surface transition-colors">
            <span>${escapeHtml(c.name)}</span>
            <span class="tabular-nums text-[12px]">${c.count}</span>
          </button>
        </li>`
      ),
    ].join("");
    sideCats.querySelectorAll(".side-cat-btn").forEach((btn) => {
      btn.onclick = () => selectCategory(btn.dataset.cat);
    });

    const sideBrands = $("sidebarBrands");
    sideBrands.innerHTML = data.brands
      .map(
        (b) => `<label class="flex items-center justify-between gap-2 cursor-pointer py-1">
          <span class="flex items-center gap-2">
            <input type="checkbox" value="${escapeHtml(b.name)}" class="brand-checkbox w-4 h-4 accent-[#0052cc] rounded" />
            <span class="text-on-surface">${escapeHtml(b.name)}</span>
          </span>
          <span class="text-[11px] text-on-surface-variant tabular-nums">${b.count}</span>
        </label>`
      )
      .join("");
    sideBrands.querySelectorAll(".brand-checkbox").forEach((cb) => {
      cb.onchange = () => {
        if (cb.checked) state.brands.add(cb.value);
        else state.brands.delete(cb.value);
        state.page = 1;
        fetchProducts();
      };
    });
  } catch (e) {}
}

function selectCategory(cat) {
  state.category = cat;
  state.page = 1;

  document.querySelectorAll(".top-cat-btn").forEach((b) => {
    const active = b.dataset.cat === cat;
    b.classList.toggle("text-primary-container", active);
    b.classList.toggle("text-on-surface-variant", !active);
  });

  document.querySelectorAll(".side-cat-btn").forEach((b) => {
    const active = b.dataset.cat === cat;
    b.className = active
      ? "side-cat-btn w-full flex items-center justify-between px-2.5 py-1.5 rounded-md bg-secondary-container text-on-secondary-container font-semibold transition-colors"
      : "side-cat-btn w-full flex items-center justify-between px-2.5 py-1.5 rounded-md text-on-surface-variant hover:bg-surface-container-low hover:text-on-surface transition-colors";
  });

  fetchProducts();
}

async function fetchProducts() {
  const params = new URLSearchParams();
  if (state.q) params.set("q", state.q);
  if (state.category) params.set("category", state.category);
  if (state.brands.size > 0) params.set("brands", Array.from(state.brands).join(","));
  if (state.minPrice !== "") params.set("min_price", state.minPrice);
  if (state.maxPrice !== "") params.set("max_price", state.maxPrice);
  if (state.inStock) params.set("in_stock", "true");
  params.set("sort", state.sort);
  params.set("page", String(state.page));
  params.set("page_size", String(state.pageSize));

  try {
    const res = await fetch(`/api/products?${params.toString()}`);
    const data = await res.json();
    currentPageItems = data.items || [];
    renderCatalog(data);
  } catch (e) {
    $("productGrid").innerHTML = `<p class="text-on-surface-variant col-span-full py-10 text-center">No se pudo cargar el catálogo.</p>`;
  }
}

function renderCatalog(data) {
  const total = data.total;
  const start = total === 0 ? 0 : (data.page - 1) * data.page_size + 1;
  const end = Math.min(data.page * data.page_size, total);
  const catText = state.category ? ` en ${state.category}` : "";
  const queryText = state.q ? ` para "${escapeHtml(state.q)}"` : "";

  $("resultsSummary").innerHTML = `Mostrando <span class="font-semibold text-on-surface">${start}–${end}</span> de <span class="font-semibold text-on-surface">${total}</span> productos${catText}${queryText}`;

  const grid = $("productGrid");
  if (currentPageItems.length === 0) {
    grid.innerHTML = `
      <div class="col-span-full bg-white border border-outline-variant rounded-lg p-10 text-center">
        <p class="text-[15px] font-semibold text-on-surface mb-1">No se encontraron productos con estos filtros</p>
        <p class="text-[13px] text-on-surface-variant mb-4">Prueba limpiando los filtros o pregunta a InnovBot por una recomendación.</p>
        <button type="button" onclick="clearAllFilters()" class="px-4 h-9 bg-primary-container text-white text-[13px] font-semibold rounded-md">Ver todo el catálogo</button>
      </div>
    `;
    $("paginationNav").innerHTML = "";
    return;
  }

  grid.innerHTML = currentPageItems
    .map((p) => {
      const specsList = Object.entries(p.specs)
        .slice(0, 2)
        .map(([k, v]) => `<li class="truncate">• ${escapeHtml(k)}: ${escapeHtml(v)}</li>`)
        .join("");

      const stockHtml =
        p.stock <= 0
          ? `<span class="text-[12px] font-medium text-red-700">Sin stock disponible</span>`
          : p.stock <= 4
          ? `<span class="text-[12px] font-medium text-amber-700">Últimas ${p.stock} unidades en almacén</span>`
          : `<span class="text-[12px] font-medium text-emerald-700">En stock (${p.stock} uds.) · Envío inmediato</span>`;

      return `
        <article class="bg-surface-container-lowest border border-outline-variant hover:border-slate-300 rounded-lg p-4 flex flex-col justify-between gap-4 transition-all hover:shadow-md">
          <div>
            <div onclick="openProductModal('${escapeHtml(p.id)}')" class="cursor-pointer relative w-full h-44 product-img-stage rounded-md flex items-center justify-center p-3 mb-3.5 overflow-hidden">
              <span class="absolute top-2 left-2 px-2 py-0.5 rounded bg-white/90 border border-outline-variant text-[10px] font-semibold text-on-surface-variant uppercase tracking-wide">${escapeHtml(p.badge)}</span>
              <img
                src="${escapeHtml(p.image_url)}"
                alt="${escapeHtml(p.name)}"
                loading="lazy"
                onerror="this.onerror=null;this.src='${PLACEHOLDER_IMG}';"
                class="w-full h-full object-contain"
              />
            </div>
            <div class="flex items-center justify-between text-[11px] font-semibold text-on-surface-variant uppercase tracking-wider mb-1">
              <span>${escapeHtml(p.brand)}</span>
              <span class="tabular-nums font-normal">${escapeHtml(p.id)}</span>
            </div>
            <h3 onclick="openProductModal('${escapeHtml(p.id)}')" class="cursor-pointer hover:text-primary-container transition-colors text-[15px] font-semibold text-on-surface leading-snug line-clamp-2 min-h-[42px] mb-2">
              ${escapeHtml(p.name)}
            </h3>
            <ul class="flex flex-col gap-1 text-[12px] text-on-surface-variant">
              ${specsList}
            </ul>
          </div>

          <div class="flex flex-col gap-2.5 pt-2 border-t border-slate-100">
            <div>
              <p class="text-[19px] font-bold text-on-surface tabular-nums">${formatSoles(p.price)}</p>
              ${stockHtml}
            </div>
            <button
              type="button"
              ${p.stock <= 0 ? "disabled" : ""}
              onclick="addToCart('${escapeHtml(p.id)}', false)"
              class="w-full h-9 bg-primary-container hover:bg-primary disabled:opacity-40 text-white text-[13px] font-semibold rounded-md transition-colors"
            >
              ${p.stock <= 0 ? "Agotado" : "Agregar al carrito"}
            </button>
            <button
              type="button"
              onclick="openProductModal('${escapeHtml(p.id)}')"
              class="w-full text-[12px] font-medium text-primary-container hover:underline text-center"
            >
              Ver ficha técnica completa
            </button>
          </div>
        </article>
      `;
    })
    .join("");

  renderPagination(data.page, data.total_pages);
}

function renderPagination(current, totalPages) {
  const nav = $("paginationNav");
  if (totalPages <= 1) {
    nav.innerHTML = "";
    return;
  }
  const btns = [];
  btns.push(
    `<button type="button" ${current <= 1 ? "disabled" : ""} onclick="goToPage(${current - 1})" class="h-9 px-3 rounded-md bg-white border border-outline-variant text-[13px] font-medium text-on-surface disabled:opacity-40 hover:bg-surface-container-low">Anterior</button>`
  );
  for (let i = 1; i <= totalPages; i++) {
    const active = i === current;
    btns.push(
      `<button type="button" onclick="goToPage(${i})" class="h-9 w-9 rounded-md text-[13px] font-semibold tabular-nums transition-colors ${
        active
          ? "bg-primary-container text-white border border-primary-container"
          : "bg-white border border-outline-variant text-on-surface hover:bg-surface-container-low"
      }">${i}</button>`
    );
  }
  btns.push(
    `<button type="button" ${current >= totalPages ? "disabled" : ""} onclick="goToPage(${current + 1})" class="h-9 px-3 rounded-md bg-white border border-outline-variant text-[13px] font-medium text-on-surface disabled:opacity-40 hover:bg-surface-container-low">Siguiente</button>`
  );
  nav.innerHTML = btns.join("");
}

function goToPage(p) {
  state.page = p;
  fetchProducts();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function clearAllFilters() {
  state.q = "";
  state.category = "";
  state.brands.clear();
  state.minPrice = "";
  state.maxPrice = "";
  state.inStock = true;
  state.sort = "relevancia";
  state.page = 1;

  $("searchInput").value = "";
  $("mobileSearchInput").value = "";
  $("priceMin").value = "";
  $("priceMax").value = "";
  $("sortSelect").value = "relevancia";
  document.querySelectorAll(".brand-checkbox").forEach((cb) => (cb.checked = false));
  document.querySelectorAll(".price-pill").forEach((b) => b.classList.remove("price-pill-active"));
  selectCategory("");
}

// ==================== MODAL DETALLE DE PRODUCTO ====================

async function openProductModal(productId) {
  try {
    const res = await fetch(`/api/products/${encodeURIComponent(productId)}`);
    if (!res.ok) return;
    const data = await res.json();
    const p = data.product;
    const acc = data.recommended_accessory;

    activeProductDetail = p;
    activeProductQty = 1;

    $("pmBrandSku").textContent = `${p.brand} · ${p.category} · SKU ${p.id}`;
    $("pmTitle").textContent = p.name;
    $("pmImage").src = p.image_url;
    $("pmImage").onerror = function () { this.onerror = null; this.src = PLACEHOLDER_IMG; };
    $("pmPrice").textContent = formatSoles(p.price);
    $("pmBadge").textContent = p.badge;
    $("pmQtyVal").textContent = "1";

    const st = $("pmStock");
    if (p.stock <= 0) {
      st.textContent = "Sin stock disponible";
      st.className = "text-[13px] font-medium text-red-700 mb-4";
    } else if (p.stock <= 4) {
      st.textContent = `Últimas ${p.stock} unidades disponibles · Envío inmediato`;
      st.className = "text-[13px] font-medium text-amber-700 mb-4";
    } else {
      st.textContent = `En stock (${p.stock} unidades disponibles) · Envío gratis desde S/ 350`;
      st.className = "text-[13px] font-medium text-emerald-700 mb-4";
    }

    $("pmSpecsBody").innerHTML = Object.entries(p.specs)
      .map(
        ([k, v], i) => `
        <tr class="${i % 2 === 0 ? "bg-white" : "bg-surface"} border-b border-outline-variant last:border-b-0">
          <td class="px-3 py-2 font-semibold text-on-surface-variant w-2/5">${escapeHtml(k)}</td>
          <td class="px-3 py-2 text-on-surface">${escapeHtml(v)}</td>
        </tr>
      `
      )
      .join("");

    if (acc && acc.stock > 0) {
      $("pmAccessoryBox").classList.remove("hidden");
      $("pmAccImg").src = acc.image_url;
      $("pmAccImg").onerror = function () { this.onerror = null; this.src = PLACEHOLDER_IMG; };
      $("pmAccName").textContent = acc.name;
      $("pmAccPrice").textContent = formatSoles(acc.price);
      $("pmAccAddBtn").onclick = () => addToCart(acc.id, false, acc, 1);
    } else {
      $("pmAccessoryBox").classList.add("hidden");
    }

    $("pmAddCartBtn").disabled = p.stock <= 0;
    $("pmAddCartBtn").onclick = () => {
      addToCart(p.id, false, p, activeProductQty);
      $("productModal").classList.add("hidden");
      openCartDrawer();
    };
    $("pmAskBotBtn").onclick = () => {
      $("productModal").classList.add("hidden");
      openChatAndAsk(`¿Qué especificaciones tiene ${p.name}?`);
    };

    $("productModal").classList.remove("hidden");
  } catch (e) {}
}

// ==================== CARRITO & RESCATE PROACTIVO ====================

function addToCart(productId, viaBot = false, productObj = null, qty = 1) {
  const prod = productObj || currentPageItems.find((p) => p.id === productId);
  if (!prod || prod.stock <= 0) return;

  const existing = cart.find((i) => i.id === productId);
  if (existing) {
    existing.qty = Math.min(prod.stock, existing.qty + qty);
  } else {
    cart.push({ ...prod, qty: Math.min(prod.stock, qty) });
  }

  renderCart();
  startCartInactivityTimer();

  if (viaBot) {
    recordCartEvent("assisted_add");
    appendBotMessage(`Agregué **${prod.name}** a tu carrito. Cuando gustes puedes continuar al pago con tarjeta (hasta 6 cuotas sin intereses) o Yape/Plin.`);
  }
}

function updateCartQty(productId, delta) {
  const item = cart.find((i) => i.id === productId);
  if (!item) return;
  const next = item.qty + delta;
  if (next <= 0) {
    cart = cart.filter((i) => i.id !== productId);
  } else if (next <= item.stock) {
    item.qty = next;
  }
  renderCart();
}

function removeFromCart(productId) {
  cart = cart.filter((i) => i.id !== productId);
  renderCart();
}

function getCartTotals(city = "Piura", deliveryMethod = "Envío a domicilio") {
  const subtotal = cart.reduce((acc, i) => acc + i.price * i.qty, 0);
  const igv = subtotal - subtotal / 1.18;
  let shipping = 0;
  if (subtotal > 0 && deliveryMethod !== "Retiro en tienda") {
    if (["Lima", "Piura"].includes(city)) {
      shipping = subtotal >= 350 ? 0 : 15;
    } else {
      shipping = 22;
    }
  }
  return { subtotal, igv, shipping, total: subtotal + shipping };
}

function renderCart() {
  const count = cart.reduce((acc, i) => acc + i.qty, 0);
  const totals = getCartTotals();

  $("cartCount").textContent = count;
  $("cartSubtotal").textContent = formatSoles(totals.subtotal);
  $("cartIgv").textContent = formatSoles(totals.igv);
  $("cartShipping").textContent =
    totals.subtotal === 0 ? "S/ 0.00" : totals.shipping === 0 ? "Gratis" : formatSoles(totals.shipping);
  $("cartShipping").className =
    totals.subtotal > 0 && totals.shipping === 0
      ? "font-semibold text-emerald-700 tabular-nums"
      : "font-medium tabular-nums";
  $("cartTotal").textContent = formatSoles(totals.total);

  const container = $("cartItems");
  if (cart.length === 0) {
    container.innerHTML = `<p class="text-[13px] text-on-surface-variant text-center py-8">Tu carrito está vacío. Agrega un producto para comenzar.</p>`;
    return;
  }

  container.innerHTML = cart
    .map(
      (i) => `
      <div class="flex items-center gap-3 p-2.5 rounded-lg border border-outline-variant bg-white">
        <img src="${escapeHtml(i.image_url)}" alt="${escapeHtml(i.name)}" onerror="this.onerror=null;this.src='${PLACEHOLDER_IMG}';" class="w-14 h-14 object-contain bg-surface-container-low rounded p-1 shrink-0" />
        <div class="flex-1 min-w-0">
          <p class="text-[13px] font-semibold text-on-surface truncate">${escapeHtml(i.name)}</p>
          <p class="text-[12px] text-primary-container font-semibold tabular-nums">${formatSoles(i.price * i.qty)}</p>
          <div class="flex items-center gap-2 mt-1.5">
            <div class="inline-flex items-center border border-outline-variant rounded h-7">
              <button type="button" onclick="updateCartQty('${escapeHtml(i.id)}', -1)" class="w-7 h-full hover:bg-surface-container-low text-[13px] font-semibold">−</button>
              <span class="w-7 text-center text-[12px] font-semibold tabular-nums">${i.qty}</span>
              <button type="button" onclick="updateCartQty('${escapeHtml(i.id)}', 1)" ${i.qty >= i.stock ? "disabled" : ""} class="w-7 h-full hover:bg-surface-container-low disabled:opacity-30 text-[13px] font-semibold">+</button>
            </div>
            <span class="text-[11px] text-on-surface-variant">Máx: ${i.stock}</span>
          </div>
        </div>
        <button type="button" onclick="removeFromCart('${escapeHtml(i.id)}')" aria-label="Eliminar" class="p-1 text-on-surface-variant hover:text-red-600">
          <span class="material-symbols-outlined text-[18px]">delete</span>
        </button>
      </div>
    `
    )
    .join("");
}

function openCartDrawer() {
  renderCart();
  $("cartOverlay").classList.remove("hidden");
  $("cartDrawer").classList.remove("hidden");
}

function closeCartDrawer() {
  $("cartOverlay").classList.add("hidden");
  $("cartDrawer").classList.add("hidden");
}

function startCartInactivityTimer() {
  if (cartInactivityTimer) clearTimeout(cartInactivityTimer);
  if (cart.length === 0) return;
  cartInactivityTimer = setTimeout(() => {
    if (cart.length > 0 && !proactiveShown) {
      triggerProactiveRescue();
    }
  }, 45000);
}

function triggerProactiveRescue() {
  proactiveShown = true;
  $("proactiveBubble").classList.remove("hidden");
  recordCartEvent("proactive_trigger");
}

function hideProactiveBubble() {
  $("proactiveBubble").classList.add("hidden");
}

function acceptProactiveRescue() {
  hideProactiveBubble();
  openChat();
  appendBotMessage(
    "Noté que tienes productos en tu carrito de **InnovVentas**. ¿Tienes alguna duda sobre **cuotas sin intereses, disponibilidad o tiempos de envío** para ayudarte a completar tu compra?",
    ["¿Aceptan cuotas sin intereses?", "¿Cuánto demora el envío a Piura?", "¿Emiten factura electrónica con RUC?"]
  );
}

async function recordCartEvent(eventType) {
  try {
    const res = await fetch("/api/cart/event", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ event_type: eventType }),
    });
    const data = await res.json();
    if (data.kpis) updateKpiUI(data.kpis);
  } catch (e) {}
}

// ==================== CHECKOUT (PASARELA PERÚ 3 PASOS) ====================

function openCheckoutModal() {
  if (cart.length === 0) return;
  closeCartDrawer();
  showCheckoutStep(1);
  updateCheckoutTotalsUI();
  $("checkoutModal").classList.remove("hidden");
}

function closeCheckoutModal() {
  $("checkoutModal").classList.add("hidden");
}

function showCheckoutStep(step) {
  $("ckStep1").classList.toggle("hidden", step !== 1);
  $("ckStep2").classList.toggle("hidden", step !== 2);
  $("ckStep3").classList.toggle("hidden", step !== 3);

  [1, 2, 3].forEach((n) => {
    const pill = $(`ckStep${n}Pill`);
    pill.className = n === step ? "font-semibold text-primary-container" : "text-on-surface-variant";
  });
}

function updateCheckoutTotalsUI() {
  const city = $("ckCity").value;
  const delivery = $("ckDelivery").value;
  const t = getCartTotals(city, delivery);

  $("ckAddressWrap").classList.toggle("hidden", delivery === "Retiro en tienda");
  $("ckAddress").required = delivery !== "Retiro en tienda";

  const shipText = t.shipping === 0 ? "Envío: Gratis" : `Envío: ${formatSoles(t.shipping)}`;
  $("ckStep1Summary").textContent = `Subtotal: ${formatSoles(t.subtotal)} · ${shipText} (IGV incluido)`;
  $("ckStep1Total").textContent = `Total: ${formatSoles(t.total)}`;
  $("yapeAmount").textContent = formatSoles(t.total);

  // Actualizar selector de cuotas sin intereses
  const bank = $("cardBank").value;
  const eligible = ["BCP", "BBVA", "Interbank"].includes(bank) && t.subtotal >= 500;
  const instSel = $("cardInstallments");
  const prevVal = instSel.value || "1";
  const opts = [1];
  if (eligible) opts.push(3, 6);
  instSel.innerHTML = opts
    .map((n) => {
      const monthly = t.total / n;
      return `<option value="${n}">${n === 1 ? `1 cuota (${formatSoles(t.total)})` : `${n} cuotas sin intereses de ${formatSoles(monthly)}/mes`}</option>`;
    })
    .join("");
  if (opts.includes(Number(prevVal))) instSel.value = prevVal;

  $("installmentInfo").textContent = eligible
    ? `Beneficio activo con ${bank}: hasta 6 cuotas sin intereses en compras mayores a S/ 500.`
    : "Cuotas sin intereses disponibles pagando con BCP, BBVA o Interbank en compras mayores a S/ 500.";
}

function selectPaymentTab(method) {
  checkoutPaymentMethod = method;
  const isCard = method === "Tarjeta";
  $("payCardForm").classList.toggle("hidden", !isCard);
  $("payYapeForm").classList.toggle("hidden", isCard);
  $("tabPayCard").className = isCard
    ? "h-11 rounded-md border-2 border-primary-container bg-blue-50 text-primary-container font-semibold text-[13px]"
    : "h-11 rounded-md border border-outline-variant bg-white text-on-surface font-semibold text-[13px]";
  $("tabPayYape").className = !isCard
    ? "h-11 rounded-md border-2 border-primary-container bg-blue-50 text-primary-container font-semibold text-[13px]"
    : "h-11 rounded-md border border-outline-variant bg-white text-on-surface font-semibold text-[13px]";
  $("ckPayError").classList.add("hidden");
}

async function submitCheckoutOrder() {
  const errEl = $("ckPayError");
  errEl.classList.add("hidden");

  let paymentMethodLabel = "";
  let paymentDetail = "";
  let installments = 1;

  if (checkoutPaymentMethod === "Tarjeta") {
    const num = $("cardNumber").value.replace(/\s+/g, "");
    const exp = $("cardExpiry").value.trim();
    const cvv = $("cardCvv").value.trim();
    if (num.length < 13 || exp.length < 4 || cvv.length < 3) {
      errEl.textContent = "Completa los datos de tu tarjeta (número, vencimiento MM/AA y CVV).";
      errEl.classList.remove("hidden");
      return;
    }
    const brand = num.startsWith("5") ? "Mastercard" : "Visa";
    const bank = $("cardBank").value;
    installments = Number($("cardInstallments").value || 1);
    paymentMethodLabel = `Tarjeta ${brand} (${bank})`;
    paymentDetail = `**** ${num.slice(-4)} · ${installments} cuota(s)`;
  } else {
    const op = $("yapeOpCode").value.trim();
    if (op.length < 4) {
      errEl.textContent = "Ingresa el número de operación de Yape o Plin para confirmar el pago.";
      errEl.classList.remove("hidden");
      return;
    }
    paymentMethodLabel = "Yape / Plin";
    paymentDetail = `Operación N.° ${op}`;
  }

  const btn = $("btnCkConfirm");
  btn.disabled = true;
  btn.textContent = "Procesando pago...";

  try {
    const res = await fetch("/api/orders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        customer_name: $("ckName").value.trim(),
        customer_doc: $("ckDocNum").value.trim(),
        customer_email: $("ckEmail").value.trim(),
        customer_phone: $("ckPhone").value.trim(),
        doc_type: $("ckDocType").value,
        delivery_method: $("ckDelivery").value,
        city: $("ckCity").value,
        address: $("ckAddress").value.trim(),
        payment_method: paymentMethodLabel,
        payment_detail: paymentDetail,
        installments,
        items: cart.map((i) => ({ id: i.id, qty: i.qty })),
      }),
    });

    const data = await res.json();
    if (!res.ok) {
      errEl.textContent = data.detail || "No se pudo procesar el pedido.";
      errEl.classList.remove("hidden");
      return;
    }

    lastConfirmedOrder = data.order;
    if (data.kpis) updateKpiUI(data.kpis);
    cart = [];
    renderCart();
    fetchProducts(); // Refrescar stock en vivo en el catálogo
    renderReceipt(lastConfirmedOrder);
    showCheckoutStep(3);
  } catch (e) {
    errEl.textContent = "Error de conexión con el servidor al procesar la orden.";
    errEl.classList.remove("hidden");
  } finally {
    btn.disabled = false;
    btn.textContent = "Confirmar pago";
  }
}

function renderReceipt(order) {
  $("rcOrderId").textContent = order.order_id;
  $("rcDate").textContent = order.created_at;
  $("rcMeta").innerHTML = `
    <div><strong>Cliente:</strong> ${escapeHtml(order.customer_name)}</div>
    <div><strong>${escapeHtml(order.doc_type)}:</strong> ${escapeHtml(order.customer_doc)}</div>
    <div><strong>Entrega:</strong> ${escapeHtml(order.delivery_method)} (${escapeHtml(order.city)})</div>
    <div><strong>Pago:</strong> ${escapeHtml(order.payment_method)} (${escapeHtml(order.payment_detail)})</div>
    <div class="sm:col-span-2 text-emerald-700 font-medium">${escapeHtml(order.status)} · ${escapeHtml(order.eta)}</div>
  `;
  $("rcItems").innerHTML = order.items
    .map(
      (it) => `
      <div class="flex items-center justify-between gap-2">
        <span>${escapeHtml(it.name)} <strong>× ${it.qty}</strong></span>
        <span class="font-semibold tabular-nums">${formatSoles(it.price * it.qty)}</span>
      </div>
    `
    )
    .join("");
  const instLine =
    order.installments > 1
      ? `<span class="text-[12px] text-emerald-700 font-medium">${order.installments} cuotas sin intereses de ${formatSoles(order.total / order.installments)}/mes</span>`
      : "";
  $("rcTotals").innerHTML = `
    <span>Subtotal: ${formatSoles(order.subtotal)} (IGV incluido: ${formatSoles(order.igv)})</span>
    <span>Envío: ${order.shipping === 0 ? "Gratis" : formatSoles(order.shipping)}</span>
    <strong class="text-[16px] text-on-surface">Total pagado: ${formatSoles(order.total)}</strong>
    ${instLine}
  `;
}

// ==================== MODAL MIS PEDIDOS ====================

async function openOrdersModal(filterCode = "") {
  $("ordersModal").classList.remove("hidden");
  $("orderSearchInput").value = filterCode;
  await loadOrdersList(filterCode);
}

async function loadOrdersList(code = "") {
  const box = $("ordersList");
  box.innerHTML = `<p class="text-[13px] text-on-surface-variant text-center py-6">Consultando pedidos...</p>`;

  try {
    let orders = [];
    if (code.trim()) {
      const res = await fetch(`/api/orders/${encodeURIComponent(code.trim())}`);
      if (res.ok) {
        const data = await res.json();
        orders = [data.order];
      }
    } else {
      const res = await fetch("/api/orders");
      const data = await res.json();
      orders = data.orders || [];
    }

    if (orders.length === 0) {
      box.innerHTML = `<p class="text-[13px] text-on-surface-variant text-center py-6">No se encontró ningún pedido con ese código.</p>`;
      return;
    }

    box.innerHTML = orders
      .map((o) => {
        const itemsText = (o.items || []).map((it) => `${it.name} (×${it.qty})`).join(", ");
        return `
          <div class="p-4 rounded-lg border border-outline-variant bg-surface flex flex-col gap-2">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex items-center gap-2.5">
                <strong class="text-[15px] text-on-surface tabular-nums">${escapeHtml(o.order_id)}</strong>
                <span class="px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[11px] font-semibold">${escapeHtml(o.status)}</span>
              </div>
              <span class="text-[12px] text-on-surface-variant">${escapeHtml(o.created_at)}</span>
            </div>
            <p class="text-[13px] text-on-surface">${escapeHtml(itemsText)}</p>
            <div class="flex flex-wrap items-center justify-between gap-2 text-[12px] text-on-surface-variant pt-1 border-t border-outline-variant">
              <span>${escapeHtml(o.delivery_method)} (${escapeHtml(o.city)}) · ${escapeHtml(o.payment_method)} · <strong class="text-on-surface tabular-nums">${formatSoles(o.total)}</strong></span>
              <button type="button" onclick="trackOrderInBot('${escapeHtml(o.order_id)}')" class="text-primary-container font-semibold hover:underline">
                Rastrear en InnovBot
              </button>
            </div>
          </div>
        `;
      })
      .join("");
  } catch (e) {
    box.innerHTML = `<p class="text-[13px] text-red-600 text-center py-6">Error al cargar pedidos.</p>`;
  }
}

function trackOrderInBot(orderId) {
  $("ordersModal").classList.add("hidden");
  $("checkoutModal").classList.add("hidden");
  openChatAndAsk(`Rastrear pedido ${orderId}`);
}

// ==================== INNOVBOT CHAT ====================

function openChat() {
  $("chatWidget").classList.remove("hidden");
  $("chatFab").classList.add("hidden");
  $("chatInput").focus();
}

function closeChat() {
  $("chatWidget").classList.add("hidden");
  $("chatFab").classList.remove("hidden");
}

function openChatAndAsk(text) {
  openChat();
  sendMessage(text);
}

function addWelcomeMessage() {
  appendBotMessage(
    "Hola, soy **InnovBot**, asistente virtual de Inteligencia Artificial de **InnovVentas**. ¿Buscas especificaciones técnicas, filtros por presupuesto, stock en vivo o seguimiento de pedidos?",
    [
      "¿Qué laptops tienes menores a S/ 3500?",
      "¿Tienen en stock la RTX 4060?",
      "¿Aceptan Yape o cuotas sin intereses?",
      "Rastrear pedido IV-4582",
    ]
  );
}

function appendUserMessage(text) {
  const box = $("chatMessages");
  const el = document.createElement("div");
  el.className = "msg-bubble msg-user";
  el.textContent = text;
  box.appendChild(el);
  box.scrollTop = box.scrollHeight;
}

function appendBotMessage(text, quickReplies = [], cards = [], telemetry = null, escalated = false) {
  const box = $("chatMessages");
  const wrapper = document.createElement("div");
  wrapper.className = "msg-bubble msg-bot" + (escalated ? " msg-bot-escalated" : "");
  wrapper.innerHTML = formatMarkdownLight(text);

  if (cards && cards.length > 0) {
    cards.forEach((c) => {
      const card = document.createElement("div");
      card.className = "mt-2.5 p-2.5 rounded-lg border border-outline-variant bg-surface flex items-center gap-2.5";
      card.innerHTML = `
        <img src="${escapeHtml(c.image_url)}" alt="${escapeHtml(c.name)}" onerror="this.onerror=null;this.src='${PLACEHOLDER_IMG}';" class="w-12 h-12 object-contain bg-white rounded p-1 border border-outline-variant shrink-0" />
        <div class="flex-1 min-w-0">
          <div class="text-[12px] font-semibold text-on-surface truncate">${escapeHtml(c.name)}</div>
          <div class="text-[11px] text-on-surface-variant tabular-nums">${formatSoles(c.price)} · Stock: ${c.stock} uds.</div>
          <button type="button" class="mt-1.5 px-2.5 py-1 bg-primary-container hover:bg-primary text-white text-[11px] font-semibold rounded">Agregar al carrito</button>
        </div>
      `;
      card.querySelector("button").onclick = () => addToCart(c.id, true, c);
      wrapper.appendChild(card);
    });
  }

  if (telemetry && showDebugTelemetry) {
    const tag = document.createElement("div");
    tag.className = "telemetry-box";
    const piiFlag = telemetry.pii_detected ? ` | PII filtrado: ${telemetry.pii_categories.join(",")}` : "";
    const cqaFlag = telemetry.cqa_source ? ` | FAQ: ${telemetry.cqa_source}` : "";
    tag.textContent = `Intención: ${telemetry.intent} (${Math.round(telemetry.confidence * 100)}%) | Sentimiento: ${telemetry.sentiment} (${telemetry.sentiment_source}) | ${telemetry.latency_ms} ms${cqaFlag}${piiFlag}`;
    wrapper.appendChild(tag);
  }

  box.appendChild(wrapper);

  if (quickReplies && quickReplies.length > 0) {
    const qrWrap = document.createElement("div");
    qrWrap.className = "flex flex-wrap gap-1.5";
    quickReplies.forEach((q) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "qr-chip";
      btn.textContent = q;
      btn.onclick = () => sendMessage(q);
      qrWrap.appendChild(btn);
    });
    box.appendChild(qrWrap);
  }

  box.scrollTop = box.scrollHeight;
}

async function sendMessage(text) {
  const clean = text.trim();
  if (!clean) return;
  appendUserMessage(clean);
  $("chatInput").value = "";

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: SESSION_ID, message: clean }),
    });
    const data = await res.json();
    appendBotMessage(data.reply, data.quick_replies, data.cards, data.telemetry, data.escalated);
    if (data.ask_csat) $("csatBar").classList.remove("hidden");
    if (data.kpis) updateKpiUI(data.kpis);
  } catch (e) {
    appendBotMessage("No fue posible conectar con el servicio de asistencia. Verifica que el servidor FastAPI esté activo.");
  }
}

async function sendCsat(rating) {
  $("csatBar").classList.add("hidden");
  try {
    const res = await fetch("/api/csat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: SESSION_ID, rating }),
    });
    const data = await res.json();
    if (data.kpis) updateKpiUI(data.kpis);
    appendBotMessage(`Gracias por tu calificación de **${rating}/5**. Tu retroalimentación nos permite mejorar continuamente.`);
  } catch (e) {}
}

// ==================== PANEL KPIs ====================

async function openKpiModal() {
  $("kpiModal").classList.remove("hidden");
  await checkHealth();
  try {
    const res = await fetch("/api/metrics");
    const data = await res.json();
    if (data.kpis) updateKpiUI(data.kpis);
  } catch (e) {}
}

function updateKpiUI(k) {
  $("kpiTotalMsg").textContent = k.total_messages;
  $("kpiEngineSplit").textContent = `Azure: ${k.azure_calls} | Local: ${k.local_calls}`;
  $("kpiContainment").textContent = `${k.containment_rate_pct}%`;
  $("kpiFallback").textContent = `Fallback: ${k.fallback_rate_pct}%`;
  $("kpiCsat").textContent = k.csat_responses > 0 ? `${k.csat_pct}%` : "--";
  $("kpiCsatCount").textContent = `${k.csat_responses} evaluaciones`;
  $("kpiLatency").textContent = `${k.avg_latency_ms} ms`;
  $("kpiCartRescue").textContent = `${k.proactive_cart_triggers} / ${k.assisted_checkouts}`;
  $("kpiCartAdds").textContent = `Agregados vía bot: ${k.assisted_cart_adds}`;
  $("kpiEscalations").textContent = `${k.human_escalations} / ${k.pii_redactions}`;
  $("kpiSentiments").textContent = `Pos: ${k.sentiments.positive} · Neu: ${k.sentiments.neutral} · Neg: ${k.sentiments.negative}`;
}

function bindEvents() {
  $("brandHome").onclick = (e) => { e.preventDefault(); clearAllFilters(); };

  $("searchForm").onsubmit = (e) => {
    e.preventDefault();
    state.q = $("searchInput").value.trim();
    state.page = 1;
    fetchProducts();
  };

  $("mobileSearchForm").onsubmit = (e) => {
    e.preventDefault();
    state.q = $("mobileSearchInput").value.trim();
    state.page = 1;
    fetchProducts();
  };

  $("btnClearFilters").onclick = clearAllFilters;

  $("sortSelect").onchange = () => {
    state.sort = $("sortSelect").value;
    state.page = 1;
    fetchProducts();
  };

  const onPriceChange = () => {
    state.minPrice = $("priceMin").value.trim();
    state.maxPrice = $("priceMax").value.trim();
    state.page = 1;
    document.querySelectorAll(".price-pill").forEach((b) => b.classList.remove("price-pill-active"));
    fetchProducts();
  };
  $("priceMin").onchange = onPriceChange;
  $("priceMax").onchange = onPriceChange;

  document.querySelectorAll(".price-pill").forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll(".price-pill").forEach((b) => b.classList.remove("price-pill-active"));
      btn.classList.add("price-pill-active");
      state.minPrice = btn.dataset.min;
      state.maxPrice = btn.dataset.max;
      $("priceMin").value = state.minPrice;
      $("priceMax").value = state.maxPrice;
      state.page = 1;
      fetchProducts();
    };
  });

  $("stockToggle").onclick = () => {
    state.inStock = !state.inStock;
    const toggle = $("stockToggle");
    const knob = $("stockToggleKnob");
    toggle.setAttribute("aria-checked", String(state.inStock));
    toggle.classList.toggle("bg-primary-container", state.inStock);
    toggle.classList.toggle("bg-slate-300", !state.inStock);
    knob.classList.toggle("translate-x-5", state.inStock);
    knob.classList.toggle("translate-x-0.5", !state.inStock);
    state.page = 1;
    fetchProducts();
  };

  // Producto modal
  $("btnCloseProductModal").onclick = () => $("productModal").classList.add("hidden");
  $("productModal").onclick = (e) => { if (e.target === $("productModal")) $("productModal").classList.add("hidden"); };
  $("pmQtyMinus").onclick = () => {
    if (activeProductQty > 1) {
      activeProductQty -= 1;
      $("pmQtyVal").textContent = String(activeProductQty);
    }
  };
  $("pmQtyPlus").onclick = () => {
    if (activeProductDetail && activeProductQty < activeProductDetail.stock) {
      activeProductQty += 1;
      $("pmQtyVal").textContent = String(activeProductQty);
    }
  };

  // Carrito
  $("btnOpenCart").onclick = openCartDrawer;
  $("btnCloseCart").onclick = closeCartDrawer;
  $("cartOverlay").onclick = closeCartDrawer;
  $("btnCheckout").onclick = openCheckoutModal;

  $("btnSimRescue").onclick = () => {
    if (cart.length === 0 && currentPageItems.length > 0) {
      addToCart(currentPageItems[0].id, false);
    }
    closeCartDrawer();
    triggerProactiveRescue();
  };

  // Checkout
  $("btnCloseCheckout").onclick = closeCheckoutModal;
  $("ckDocType").onchange = () => {
    $("ckDocLabel").textContent = $("ckDocType").value === "Factura" ? "Número de RUC (11 dígitos) *" : "Número de DNI (8 dígitos) *";
  };
  $("ckDelivery").onchange = updateCheckoutTotalsUI;
  $("ckCity").onchange = updateCheckoutTotalsUI;
  $("cardBank").onchange = updateCheckoutTotalsUI;

  $("ckStep1").onsubmit = (e) => {
    e.preventDefault();
    updateCheckoutTotalsUI();
    showCheckoutStep(2);
  };

  $("tabPayCard").onclick = () => selectPaymentTab("Tarjeta");
  $("tabPayYape").onclick = () => selectPaymentTab("Yape");
  $("btnCkBack").onclick = () => showCheckoutStep(1);
  $("btnCkConfirm").onclick = submitCheckoutOrder;

  // Formato automático tarjeta y vencimiento
  $("cardNumber").oninput = (e) => {
    const digits = e.target.value.replace(/\D/g, "").slice(0, 16);
    e.target.value = digits.replace(/(.{4})/g, "$1 ").trim();
  };
  $("cardExpiry").oninput = (e) => {
    const digits = e.target.value.replace(/\D/g, "").slice(0, 4);
    e.target.value = digits.length > 2 ? digits.slice(0, 2) + "/" + digits.slice(2) : digits;
  };

  $("btnRcTrackBot").onclick = () => {
    if (lastConfirmedOrder) trackOrderInBot(lastConfirmedOrder.order_id);
  };
  $("btnRcViewOrders").onclick = () => {
    closeCheckoutModal();
    openOrdersModal("");
  };

  // Mis Pedidos
  $("btnOrders").onclick = () => openOrdersModal("");
  $("btnCloseOrders").onclick = () => $("ordersModal").classList.add("hidden");
  $("ordersModal").onclick = (e) => { if (e.target === $("ordersModal")) $("ordersModal").classList.add("hidden"); };
  $("orderSearchForm").onsubmit = (e) => {
    e.preventDefault();
    loadOrdersList($("orderSearchInput").value);
  };
  $("btnOrdersReset").onclick = () => {
    $("orderSearchInput").value = "";
    loadOrdersList("");
  };

  $("btnStorePickup").onclick = () => openChatAndAsk("¿Cuentan con recojo en tienda?");

  // Chat
  $("chatFab").onclick = openChat;
  $("btnCloseChat").onclick = closeChat;
  $("btnToggleDebug").onclick = () => {
    showDebugTelemetry = !showDebugTelemetry;
    appendBotMessage(showDebugTelemetry ? "Telemetría NLP activada para las próximas respuestas." : "Telemetría NLP oculta.");
  };

  $("chatForm").onsubmit = (e) => {
    e.preventDefault();
    sendMessage($("chatInput").value);
  };

  // KPIs
  $("btnOpenKpis").onclick = openKpiModal;
  $("btnCloseKpis").onclick = () => $("kpiModal").classList.add("hidden");
  $("kpiModal").onclick = (e) => { if (e.target === $("kpiModal")) $("kpiModal").classList.add("hidden"); };
}

document.addEventListener("DOMContentLoaded", initApp);
