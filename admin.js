const loginScreen = document.getElementById("loginScreen");
const loginForm = document.getElementById("loginForm");
const loginError = document.getElementById("loginError");
const adminApp = document.getElementById("adminApp");
const appNotice = document.getElementById("appNotice");
const productModal = document.getElementById("productModal");
const productForm = document.getElementById("productForm");

let products = [];

const viewTitles = {
    dashboard: "ภาพรวมร้าน",
    products: "จัดการเมนู",
    orders: "คำสั่งซื้อ"
};

const categoryNames = {
    sandwich: "แซนด์วิช",
    snack: "ของกินเล่น",
    dessert: "เบเกอรี่"
};

const statusNames = {
    pending: "รอดำเนินการ",
    processing: "กำลังจัดเตรียม",
    completed: "เสร็จสิ้น",
    cancelled: "ยกเลิก"
};

function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[character]);
}

function formatCurrency(value) {
    return `฿${Number(value).toLocaleString("th-TH")}`;
}

function formatDate(value) {
    const date = new Date(value);
    return Number.isNaN(date.getTime())
        ? "-"
        : date.toLocaleString("th-TH", { dateStyle: "medium", timeStyle: "short" });
}

async function api(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (options.body !== undefined) {
        headers["Content-Type"] = "application/json";
    }

    const response = await fetch(path, {
        ...options,
        credentials: "same-origin",
        headers
    });
    let data;
    try {
        data = await response.json();
    } catch (error) {
        throw new Error("เซิร์ฟเวอร์ตอบกลับข้อมูลไม่ถูกต้อง");
    }
    if (!response.ok) {
        const requestError = new Error(data.error || "ทำรายการไม่สำเร็จ");
        requestError.status = response.status;
        throw requestError;
    }
    return data;
}

function showNotice(message, isError = false) {
    appNotice.textContent = message;
    appNotice.classList.toggle("error", isError);
    if (message) {
        window.setTimeout(() => {
            if (appNotice.textContent === message) {
                appNotice.textContent = "";
                appNotice.classList.remove("error");
            }
        }, 4500);
    }
}

function showLogin() {
    adminApp.hidden = true;
    loginScreen.hidden = false;
}

async function showAdmin() {
    loginScreen.hidden = true;
    adminApp.hidden = false;
    await loadDashboard();
}

function setView(view) {
    if (!viewTitles[view]) {
        return;
    }
    document.querySelectorAll(".admin-view").forEach(section => {
        section.hidden = section.id !== `${view}View`;
    });
    document.querySelectorAll(".side-link[data-view]").forEach(button => {
        button.classList.toggle("active", button.dataset.view === view);
    });
    document.getElementById("pageTitle").textContent = viewTitles[view];

    const loaders = {
        dashboard: loadDashboard,
        products: loadProducts,
        orders: loadOrders
    };
    loaders[view]().catch(error => showNotice(error.message, true));
}

function renderRecentOrders(orders) {
    const body = document.getElementById("recentOrdersBody");
    const empty = document.getElementById("recentOrdersEmpty");
    body.innerHTML = orders.map(order => `
        <tr>
            <td><strong class="text-nowrap">#${escapeHtml(order.id.slice(0, 8).toUpperCase())}</strong><span class="subtext">${escapeHtml(formatDate(order.created_at))}</span></td>
            <td>${escapeHtml(order.customer_name)}</td>
            <td><strong>${escapeHtml(formatCurrency(order.total))}</strong></td>
            <td><span class="status-pill status-${escapeHtml(order.status)}">${escapeHtml(statusNames[order.status] || order.status)}</span></td>
        </tr>
    `).join("");
    empty.hidden = orders.length !== 0;
}

async function loadDashboard() {
    const data = await api("/api/admin/dashboard");
    document.getElementById("revenueStat").textContent = formatCurrency(data.revenue);
    document.getElementById("ordersStat").textContent = Number(data.totalOrders).toLocaleString("th-TH");
    document.getElementById("pendingStat").textContent = Number(data.pendingOrders).toLocaleString("th-TH");
    document.getElementById("productsStat").textContent = Number(data.products).toLocaleString("th-TH");
    document.getElementById("pendingBadge").textContent = Number(data.pendingOrders).toLocaleString("th-TH");
    renderRecentOrders(data.recentOrders);
}

function renderProducts() {
    const body = document.getElementById("productsBody");
    const empty = document.getElementById("productsEmpty");
    body.innerHTML = products.map(product => `
        <tr>
            <td>
                <div class="product-cell">
                    <img class="product-thumb" src="${escapeHtml(product.image)}" alt="" loading="lazy">
                    <span><strong>${escapeHtml(product.name)}</strong><span class="subtext">${escapeHtml(product.description)}</span></span>
                </div>
            </td>
            <td>${escapeHtml(categoryNames[product.category] || product.category)}</td>
            <td><strong>${escapeHtml(formatCurrency(product.price))}</strong></td>
            <td>${escapeHtml(product.label || "-")}</td>
            <td>
                <div class="row-actions">
                    <button class="icon-button" type="button" data-edit-product="${product.id}" aria-label="แก้ไข ${escapeHtml(product.name)}"><i class="fa-solid fa-pen"></i></button>
                    <button class="icon-button danger" type="button" data-delete-product="${product.id}" aria-label="ลบ ${escapeHtml(product.name)}"><i class="fa-solid fa-trash"></i></button>
                </div>
            </td>
        </tr>
    `).join("");
    empty.hidden = products.length !== 0;
}

async function loadProducts() {
    products = await api("/api/admin/products");
    renderProducts();
}

function renderOrders(orders) {
    const body = document.getElementById("ordersBody");
    const empty = document.getElementById("ordersEmpty");
    body.innerHTML = orders.map(order => {
        const items = order.items.map(item =>
            `${escapeHtml(item.name)} × ${Number(item.quantity).toLocaleString("th-TH")}`
        ).join("<br>");
        return `
            <tr>
                <td><strong class="text-nowrap">#${escapeHtml(order.id.slice(0, 8).toUpperCase())}</strong><span class="subtext">${escapeHtml(formatDate(order.created_at))}</span></td>
                <td><strong>${escapeHtml(order.customer_name)}</strong><span class="subtext">${escapeHtml(order.customer_phone)}</span>${order.note ? `<span class="subtext">หมายเหตุ: ${escapeHtml(order.note)}</span>` : ""}</td>
                <td><div class="order-items">${items}</div></td>
                <td><strong>${escapeHtml(formatCurrency(order.total))}</strong></td>
                <td>
                    <select class="status-select" data-order-status="${escapeHtml(order.id)}" aria-label="อัปเดตสถานะคำสั่งซื้อ">
                        ${Object.entries(statusNames).map(([value, name]) =>
                            `<option value="${value}" ${order.status === value ? "selected" : ""}>${name}</option>`
                        ).join("")}
                    </select>
                </td>
            </tr>
        `;
    }).join("");
    empty.hidden = orders.length !== 0;
}

async function loadOrders() {
    const orders = await api("/api/admin/orders");
    renderOrders(orders);
}

function openProductModal(product = null) {
    productForm.reset();
    document.getElementById("productError").textContent = "";
    document.getElementById("productId").value = product ? product.id : "";
    document.getElementById("productModalTitle").textContent = product ? "แก้ไขเมนู" : "เพิ่มเมนู";
    document.getElementById("productName").value = product ? product.name : "";
    document.getElementById("productDescription").value = product ? product.description : "";
    document.getElementById("productPrice").value = product ? product.price : "";
    document.getElementById("productCategory").value = product ? product.category : "sandwich";
    document.getElementById("productLabel").value = product ? product.label : "";
    document.getElementById("productImage").value = product ? product.image : "";
    productModal.hidden = false;
    document.getElementById("productName").focus();
}

function closeProductModal() {
    productModal.hidden = true;
}

loginForm.addEventListener("submit", async event => {
    event.preventDefault();
    const submit = loginForm.querySelector('button[type="submit"]');
    submit.disabled = true;
    loginError.textContent = "";
    try {
        await api("/api/admin/login", {
            method: "POST",
            body: JSON.stringify({ password: document.getElementById("adminPassword").value })
        });
        loginForm.reset();
        await showAdmin();
    } catch (error) {
        loginError.textContent = error.message;
    } finally {
        submit.disabled = false;
    }
});

document.querySelectorAll(".side-link[data-view]").forEach(button => {
    button.addEventListener("click", () => setView(button.dataset.view));
});

document.querySelectorAll("[data-go]").forEach(button => {
    button.addEventListener("click", () => setView(button.dataset.go));
});

document.getElementById("addProductButton").addEventListener("click", () => openProductModal());
document.getElementById("closeProductModal").addEventListener("click", closeProductModal);
document.getElementById("cancelProductButton").addEventListener("click", closeProductModal);
productModal.addEventListener("click", event => {
    if (event.target === productModal) {
        closeProductModal();
    }
});

productForm.addEventListener("submit", async event => {
    event.preventDefault();
    const productId = document.getElementById("productId").value;
    const product = {
        name: document.getElementById("productName").value,
        description: document.getElementById("productDescription").value,
        price: Number(document.getElementById("productPrice").value),
        category: document.getElementById("productCategory").value,
        label: document.getElementById("productLabel").value,
        image: document.getElementById("productImage").value
    };
    const saveButton = productForm.querySelector('button[type="submit"]');
    saveButton.disabled = true;
    document.getElementById("productError").textContent = "";
    try {
        await api(productId ? `/api/admin/products/${encodeURIComponent(productId)}` : "/api/admin/products", {
            method: productId ? "PUT" : "POST",
            body: JSON.stringify(product)
        });
        closeProductModal();
        await loadProducts();
        await loadDashboard();
        showNotice(productId ? "บันทึกการแก้ไขเมนูแล้ว" : "เพิ่มเมนูแล้ว");
    } catch (error) {
        document.getElementById("productError").textContent = error.message;
    } finally {
        saveButton.disabled = false;
    }
});

document.getElementById("productsBody").addEventListener("click", async event => {
    const editButton = event.target.closest("[data-edit-product]");
    const deleteButton = event.target.closest("[data-delete-product]");
    if (editButton) {
        const product = products.find(item => item.id === Number(editButton.dataset.editProduct));
        if (product) {
            openProductModal(product);
        }
        return;
    }
    if (deleteButton) {
        const product = products.find(item => item.id === Number(deleteButton.dataset.deleteProduct));
        if (!product || !window.confirm(`ต้องการลบเมนู "${product.name}" หรือไม่?`)) {
            return;
        }
        try {
            await api(`/api/admin/products/${encodeURIComponent(product.id)}`, { method: "DELETE" });
            await loadProducts();
            await loadDashboard();
            showNotice("ลบเมนูแล้ว");
        } catch (error) {
            showNotice(error.message, true);
        }
    }
});

document.getElementById("ordersBody").addEventListener("change", async event => {
    const select = event.target.closest("[data-order-status]");
    if (!select) {
        return;
    }
    select.disabled = true;
    try {
        await api(`/api/admin/orders/${encodeURIComponent(select.dataset.orderStatus)}`, {
            method: "PATCH",
            body: JSON.stringify({ status: select.value })
        });
        await loadDashboard();
        showNotice("อัปเดตสถานะคำสั่งซื้อแล้ว");
    } catch (error) {
        showNotice(error.message, true);
        await loadOrders();
    } finally {
        select.disabled = false;
    }
});

document.getElementById("refreshOrdersButton").addEventListener("click", () => {
    loadOrders().then(() => showNotice("รีเฟรชรายการแล้ว")).catch(error => showNotice(error.message, true));
});

document.getElementById("logoutButton").addEventListener("click", async () => {
    try {
        await api("/api/admin/logout", { method: "POST", body: "{}" });
        showLogin();
    } catch (error) {
        showNotice(error.message, true);
    }
});

async function initializeAdmin() {
    try {
        const session = await api("/api/admin/session");
        if (!session.authenticated) {
            showLogin();
            return;
        }
        await showAdmin();
    } catch (error) {
        showLogin();
        loginError.textContent = error.message;
    }
}

initializeAdmin();
