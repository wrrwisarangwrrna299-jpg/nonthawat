
let products = [];
let cart = [];
let currentFilter = "all";

// ELEMENTS

const productGrid = document.getElementById("productGrid");
const cartCount = document.getElementById("cartCount");
const cartOverlay = document.getElementById("cartOverlay");
const cartItems = document.getElementById("cartItems");
const cartTotal = document.getElementById("cartTotal");

// LOAD PRODUCTS

async function loadProducts() {
    try {
        const response = await fetch("/api/products");
        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || "โหลดเมนูไม่สำเร็จ");
        }
        products = data;
        renderProducts();
    } catch (error) {
        console.error("Could not load products:", error);
        productGrid.innerHTML = `
            <p style="grid-column:1/-1;text-align:center;padding:50px;color:#8191a7">
                โหลดเมนูไม่สำเร็จ กรุณาลองใหม่อีกครั้ง
            </p>
        `;
    }
}

// RENDER PRODUCTS

function renderProducts() {

    const keyword = document
        .getElementById("searchInput")
        .value.toLowerCase();

    const filtered = products.filter(product => {

        const matchCategory =
            currentFilter === "all" ||
            product.category === currentFilter;

        const matchSearch =
            product.name.toLowerCase().includes(keyword);

        return matchCategory && matchSearch;
    });

    productGrid.innerHTML = "";

    if (filtered.length === 0) {
        productGrid.innerHTML = `
            <p style="grid-column:1/-1;text-align:center;padding:50px;color:#8191a7">
                ไม่พบเมนูที่ค้นหา 💙
            </p>
        `;
        return;
    }

    filtered.forEach((product, index) => {

        const card = document.createElement("div");
        card.className = "product-card reveal visible";

        const image = document.createElement("div");
        image.className = "product-image";

        const img = document.createElement("img");
        img.src = product.image;
        img.alt = product.name;
        img.loading = "lazy";

        const label = document.createElement("span");
        label.className = "product-label";
        label.textContent = product.label;

        image.append(img, label);

        const info = document.createElement("div");
        info.className = "product-info";

        const title = document.createElement("h3");
        title.textContent = product.name;

        const desc = document.createElement("p");
        desc.textContent = product.description;

        const bottom = document.createElement("div");
        bottom.className = "product-bottom";

        const price = document.createElement("span");
        price.className = "price";
        price.textContent = `฿${product.price}`;

        const button = document.createElement("button");
        button.className = "add-btn";
        button.innerHTML = '<i class="fa-solid fa-plus"></i>';
        button.setAttribute("aria-label", `เพิ่ม ${product.name} ลงตะกร้า`);
        button.addEventListener("click", () => addToCart(product.id));

        bottom.append(price, button);
        info.append(title, desc, bottom);
        card.append(image, info);

        productGrid.appendChild(card);
    });
}

// FILTER CATEGORY

document.querySelectorAll(".category").forEach(button => {

    button.addEventListener("click", () => {

        document.querySelectorAll(".category")
            .forEach(item => item.classList.remove("active"));

        button.classList.add("active");

        currentFilter = button.dataset.filter;

        renderProducts();
    });
});

// SEARCH

document.getElementById("searchInput")
    .addEventListener("input", renderProducts);

// ADD CART

function addToCart(id) {

    const product = products.find(item => item.id === id);
    if (!product) {
        alert("เมนูนี้ไม่พร้อมจำหน่ายแล้ว กรุณาโหลดหน้าเว็บใหม่");
        return;
    }

    const existing = cart.find(item => item.id === id);

    if (existing) {
        existing.quantity++;
    } else {
        cart.push({
            ...product,
            quantity: 1
        });
    }

    updateCart();

}

// CHANGE QUANTITY

function changeQuantity(id, amount) {

    const item = cart.find(product => product.id === id);

    if (!item) return;

    item.quantity += amount;

    if (item.quantity <= 0) {
        cart = cart.filter(product => product.id !== id);
    }

    updateCart();
}

// UPDATE CART

function updateCart() {

    cartCount.textContent = cart.reduce(
        (sum, item) => sum + item.quantity, 0
    );

    cartItems.innerHTML = "";

    if (cart.length === 0) {

        cartItems.innerHTML = `
            <p class="empty-cart">ยังไม่มีสินค้าในตะกร้า 💙</p>
        `;

    } else {

        cart.forEach(item => {

            const row = document.createElement("div");
            row.className = "cart-item";

            const img = document.createElement("img");
            img.src = item.image;
            img.alt = item.name;

            const info = document.createElement("div");
            info.className = "cart-item-info";

            const name = document.createElement("h4");
            name.textContent = item.name;

            const price = document.createElement("p");
            price.textContent = `฿${item.price * item.quantity}`;

            info.append(name, price);

            const quantity = document.createElement("div");
            quantity.className = "quantity";

            const minus = document.createElement("button");
            minus.textContent = "-";
            minus.addEventListener("click", () =>
                changeQuantity(item.id, -1)
            );

            const number = document.createElement("span");
            number.textContent = item.quantity;

            const plus = document.createElement("button");
            plus.textContent = "+";
            plus.addEventListener("click", () =>
                changeQuantity(item.id, 1)
            );

            quantity.append(minus, number, plus);

            row.append(img, info, quantity);

            cartItems.appendChild(row);
        });

    }

    const total = cart.reduce(
        (sum, item) => sum + item.price * item.quantity, 0
    );

    cartTotal.textContent = `฿${total.toLocaleString("th-TH")}`;

}

// CART OPEN / CLOSE

document.getElementById("cartButton")
    .addEventListener("click", () => {
        cartOverlay.classList.add("show");
    });

document.getElementById("closeCart")
    .addEventListener("click", () => {
        cartOverlay.classList.remove("show");
    });

cartOverlay.addEventListener("click", event => {
    if (event.target === cartOverlay) {
        cartOverlay.classList.remove("show");
    }
});

// CHECKOUT

document.getElementById("checkoutButton")
    .addEventListener("click", async event => {

        if (cart.length === 0) {
            alert("กรุณาเลือกสินค้าก่อนสั่งซื้อ 💙");
            return;
        }

        const customerName = document.getElementById("customerName").value.trim();
        const customerPhone = document.getElementById("customerPhone").value.trim();
        const note = document.getElementById("orderNote").value.trim();
        if (!customerName || !customerPhone) {
            alert("กรุณากรอกชื่อและเบอร์โทรศัพท์ก่อนสั่งซื้อ");
            return;
        }

        const button = event.currentTarget;
        button.disabled = true;
        try {
            const response = await fetch("/api/orders", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    customerName,
                    customerPhone,
                    note,
                    items: cart.map(item => ({ id: item.id, quantity: item.quantity }))
                })
            });
            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || "ส่งคำสั่งซื้อไม่สำเร็จ");
            }
            cart = [];
            updateCart();
            cartOverlay.classList.remove("show");
            document.getElementById("customerName").value = "";
            document.getElementById("customerPhone").value = "";
            document.getElementById("orderNote").value = "";
            alert(`รับคำสั่งซื้อแล้ว (#${data.orderNumber})\nยอดรวม ฿${data.total}\nขอบคุณที่เลือก BLUE BITE 💙`);
        } catch (error) {
            alert(error.message || "ส่งคำสั่งซื้อไม่สำเร็จ กรุณาลองอีกครั้ง");
        } finally {
            button.disabled = false;
        }

    });

// MOBILE MENU

document.getElementById("menuToggle")
    .addEventListener("click", () => {
        document.querySelector(".nav-links")
            .classList.toggle("open");
    });

document.querySelectorAll(".nav-links a")
    .forEach(link => {
        link.addEventListener("click", () => {
            document.querySelector(".nav-links")
                .classList.remove("open");
        });
    });

// SCROLL REVEAL

const observer = new IntersectionObserver(entries => {

    entries.forEach(entry => {

        if (entry.isIntersecting) {
            entry.target.classList.add("visible");
            observer.unobserve(entry.target);
        }

    });

}, {
    threshold: 0.12
});

function observeElements() {
    document.querySelectorAll(".reveal:not(.visible)")
        .forEach(element => observer.observe(element));
}

// INITIALIZE

loadProducts();
updateCart();
observeElements();
