from django.shortcuts import render
from decimal import Decimal

from django.shortcuts import (
    render, redirect, get_object_or_404
)
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from io import BytesIO
from decimal import Decimal

import qrcode

from django.shortcuts import (
    render, redirect, get_object_or_404
)
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.db import transaction
from django.http import HttpResponse

from .models import Restaurant, Food, Order, OrderItem

from .models import (
    Restaurant, RestaurantTable, Food,
    Order, OrderItem
)


def food_menu(request):
    return render(request, "food/food_menu.html")


# 1. OWNER REGISTER

def owner_register(request):

    if request.method == "POST":
        username = request.POST.get("username")
        email = request.POST.get("email")
        password = request.POST.get("password")

        from django.contrib.auth.models import User

        if User.objects.filter(username=username).exists():
            messages.error(request, "Username already exists")
            return redirect("owner_register")

        if User.objects.filter(email=email).exists():
            messages.error(request, "Email already exists")
            return redirect("owner_register")

        user = User.objects.create_user(
            username=username,
            email=email,
            password=password
        )

        login(request, user)

        return redirect("owner_dashboard")

    return render(request, "food/owner_register.html")


# 2. OWNER LOGIN

def owner_login(request):

    if request.method == "POST":

        username = request.POST.get("username")
        password = request.POST.get("password")

        user = authenticate(
            request,
            username=username,
            password=password
        )

        if user is not None:
            login(request, user)
            return redirect("owner_dashboard")
    else:
        messages.error(request, "Invalid username or password")

    return render(request, "food/owner_login.html")


# 3. OWNER LOGOUT

@login_required
def owner_logout(request):
    logout(request)
    return redirect("owner_login")


# 4. OWNER DASHBOARD

@login_required
def owner_dashboard(request):

    restaurants = Restaurant.objects.filter(
        owner=request.user
    )

    total_restaurants = restaurants.count()

    total_foods = Food.objects.filter(
        restaurant__owner=request.user
    ).count()

    total_tables = RestaurantTable.objects.filter(
        restaurant__owner=request.user
    ).count()

    total_orders = Order.objects.filter(
        restaurant__owner=request.user
    ).count()

    context = {
        "restaurants": restaurants,
        "total_restaurants": total_restaurants,
        "total_foods": total_foods,
        "total_tables": total_tables,
        "total_orders": total_orders,
    }

    return render(
        request, "food/owner_dashboard.html", context
    )


# 5. CREATE RESTAURANT

@login_required
def restaurant_create(request):

    if request.method == "POST":

        Restaurant.objects.create(
            owner=request.user,
            name=request.POST.get("name"),
            description=request.POST.get("description"),
            address=request.POST.get("address"),
            phone=request.POST.get("phone"),
        )

        messages.success(request, "Restaurant created successfully")
        return redirect("owner_dashboard")

    return render(request, "food/restaurant_create.html")


# 6. RESTAURANT TABLE LIST

@login_required
def table_list(request):

    restaurant = get_object_or_404(
        Restaurant,
        id=request.GET.get("restaurant_id"),
        owner=request.user
    )

    if request.method == "POST":

        RestaurantTable.objects.create(
            restaurant=restaurant,
            table_number=request.POST.get("table_number"),
            capacity=request.POST.get("capacity", 4)
        )

        return redirect(
            f"/table-list/?restaurant_id={restaurant.id}"
        )

    tables = RestaurantTable.objects.filter(
        restaurant=restaurant
    )

    return render(request, "food/table_list.html", {
        "restaurant": restaurant,
        "tables": tables
    })


# 7. FOOD MENU

def food_menu(request, restaurant_id):

    restaurant = get_object_or_404(
        Restaurant, id=restaurant_id
    )

    foods = Food.objects.filter(
        restaurant=restaurant,
        is_available=True
    )

    return render(request, "food/food_menu.html", {
        "restaurant": restaurant,
        "foods": foods
    })


# 8. FOOD DETAILS

def food_detail(request, food_id):

    food = get_object_or_404(
        Food, id=food_id, is_available=True
    )

    return render(request, "food/food_detail.html", {
        "food": food
    })


# 9. ADD TO CART

def add_to_cart(request, food_id):

    food = get_object_or_404(
        Food, id=food_id, is_available=True
    )

    cart = request.session.get("cart", {})

    food_id = str(food.id)

    cart[food_id] = cart.get(food_id, 0) + 1

    request.session["cart"] = cart
    request.session.modified = True

    return redirect("food_cart")


# CART PAGE

def food_cart(request):

    cart = request.session.get("cart", {})

    cart_items = []
    total = Decimal("0.00")
    restaurant_ids = set()

    for food_id, quantity in cart.items():

        food = Food.objects.filter(
            id=food_id,
            is_available=True
        ).first()

        if food is None:
            continue

        quantity = int(quantity)
        subtotal = food.price * quantity

        cart_items.append({
            "food": food,
            "quantity": quantity,
            "subtotal": subtotal
        })

        total += subtotal
        restaurant_ids.add(food.restaurant_id)

    return render(request, "food/food_cart.html", {
        "cart_items": cart_items,
        "total": total,
        "multiple_restaurants": len(restaurant_ids) > 1
    })


# 10. PLACE ORDER

@login_required
def place_order(request):

    if request.method != "POST":
        return redirect("food_cart")

    cart = request.session.get("cart", {})

    if not cart:
        messages.error(request, "Your cart is empty")
        return redirect("food_cart")

    with transaction.atomic():

        food_ids = [int(key) for key in cart.keys()]

        foods = list(
            Food.objects.select_for_update().filter(
                id__in=food_ids,
                is_available=True
            ).select_related("restaurant")
        )

        if len(foods) != len(cart):
            messages.error(request, "Some food items are unavailable")
            return redirect("food_cart")

        restaurant_ids = {food.restaurant_id for food in foods}

        if len(restaurant_ids) != 1:
            messages.error(
                request,
                "Please order from one restaurant at a time"
            )
            return redirect("food_cart")

        restaurant = foods[0].restaurant

        order = Order.objects.create(
            customer=request.user,
            restaurant=restaurant
        )

        total = Decimal("0.00")

        for food in foods:

            quantity = int(cart[str(food.id)])

            if quantity < 1:
                messages.error(request, "Invalid quantity")
                return redirect("food_cart")

            subtotal = food.price * quantity

            OrderItem.objects.create(
                order=order,
                food=food,
                quantity=quantity,
                price=food.price
            )

            total += subtotal

        order.total_amount = total
        order.save(update_fields=["total_amount"])

    request.session["cart"] = {}
    request.session.modified = True

    messages.success(request, "Order placed successfully")

    return render(request, "food/order_success.html", {
        "order": order
    })

def owner_register(request):
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        email = request.POST.get("email", "").strip()
        password = request.POST.get("password", "")

        if not username or not email or len(password) < 8:
            messages.error(request, "Valid details required")
            return redirect("owner_register")

        if User.objects.filter(username=username).exists():
            messages.error(request, "Username already exists")
            return redirect("owner_register")

        if User.objects.filter(email__iexact=email).exists():
            messages.error(request, "Email already exists")
            return redirect("owner_register")

        user = User.objects.create_user(
            username=username,
            email=email,
            password=password
        )

        login(request, user)
        return redirect("owner_dashboard")

    return render(request, "food/owner_register.html")


# OWNER LOGIN
def owner_login(request):
    if request.method == "POST":
        user = authenticate(
            request,
            username=request.POST.get("username"),
            password=request.POST.get("password")
        )

        if user is not None:
            login(request, user)
            return redirect("owner_dashboard")

        messages.error(request, "Invalid username or password")

    return render(request, "food/owner_login.html")


# LOGOUT
@login_required
def owner_logout(request):
    logout(request)
    return redirect("owner_login")


# CREATE RESTAURANT
@login_required
def restaurant_create(request):
    if request.method == "POST":
        Restaurant.objects.create(
            owner=request.user,
            name=request.POST.get("name"),
            description=request.POST.get("description", ""),
            address=request.POST.get("address"),
            phone=request.POST.get("phone")
        )
        messages.success(request, "Restaurant created")
        return redirect("owner_dashboard")

    return render(request, "food/restaurant_create.html")


# OWNER DASHBOARD
@login_required
def owner_dashboard(request):
    restaurants = Restaurant.objects.filter(owner=request.user)

    context = {
        "restaurants": restaurants,
        "total_restaurants": restaurants.count(),
        "total_products": Food.objects.filter(
            restaurant__owner=request.user
        ).count(),
        "total_orders": Order.objects.filter(
            restaurant__owner=request.user
        ).count(),
    }

    return render(request, "food/owner_dashboard.html", context)


# PRODUCT MANAGEMENT
@login_required
def product_list(request, restaurant_id):
    restaurant = get_object_or_404(
        Restaurant, id=restaurant_id, owner=request.user
    )

    products = Food.objects.filter(restaurant=restaurant)

    return render(request, "food/product_list.html", {
        "restaurant": restaurant,
        "products": products
    })


@login_required
def product_create(request, restaurant_id):
    restaurant = get_object_or_404(
        Restaurant, id=restaurant_id, owner=request.user
    )

    if request.method == "POST":
        Food.objects.create(
            restaurant=restaurant,
            name=request.POST.get("name"),
            description=request.POST.get("description", ""),
            price=request.POST.get("price"),
            image=request.FILES.get("image"),
            is_available=request.POST.get("is_available") == "on"
        )

        messages.success(request, "Product added")
        return redirect("product_list", restaurant_id=restaurant.id)

    return render(request, "food/product_form.html", {
        "restaurant": restaurant
    })


@login_required
def product_edit(request, restaurant_id, product_id):
    restaurant = get_object_or_404(
        Restaurant, id=restaurant_id, owner=request.user
    )

    product = get_object_or_404(
        Food, id=product_id, restaurant=restaurant
    )

    if request.method == "POST":
        product.name = request.POST.get("name")
        product.description = request.POST.get("description", "")
        product.price = request.POST.get("price")
        product.is_available = (
            request.POST.get("is_available") == "on"
        )

        if request.FILES.get("image"):
            product.image = request.FILES["image"]

        product.save()

        messages.success(request, "Product updated")
        return redirect("product_list", restaurant_id=restaurant.id)

    return render(request, "food/product_form.html", {
        "restaurant": restaurant,
        "product": product
    })


@login_required
@require_POST
def product_delete(request, restaurant_id, product_id):
    restaurant = get_object_or_404(
        Restaurant, id=restaurant_id, owner=request.user
    )

    product = get_object_or_404(
        Food, id=product_id, restaurant=restaurant
    )

    product.delete()
    messages.success(request, "Product deleted")

    return redirect("product_list", restaurant_id=restaurant.id)


# QR CODE GENERATION
@login_required
def restaurant_qr(request, restaurant_id):
    restaurant = get_object_or_404(
        Restaurant, id=restaurant_id, owner=request.user
    )

    menu_url = request.build_absolute_uri(
        f"/food-menu/{restaurant.id}/"
    )

    qr = qrcode.make(menu_url)

    buffer = BytesIO()
    qr.save(buffer, format="PNG")
    buffer.seek(0)

    return HttpResponse(
        buffer.getvalue(),
        content_type="image/png"
    )


# CUSTOMER MENU
def food_menu(request, restaurant_id):
    restaurant = get_object_or_404(
        Restaurant, id=restaurant_id
    )

    foods = Food.objects.filter(
        restaurant=restaurant,
        is_available=True
    )

    return render(request, "food/food_menu.html", {
        "restaurant": restaurant,
        "foods": foods
    })


# CUSTOMER FOOD DETAILS
def food_detail(request, food_id):
    food = get_object_or_404(
        Food, id=food_id,
        is_available=True
    )

    return render(request, "food/food_detail.html", {
        "food": food
    })


# ADD TO CART
def add_to_cart(request, food_id):
    food = get_object_or_404(
        Food, id=food_id, is_available=True
    )

    cart = request.session.get("cart", {})

    # One restaurant per cart
    if cart and str(food.restaurant_id) != str(
        request.session.get("cart_restaurant")
    ):
        messages.error(request, "Clear cart before ordering from another restaurant")
        return redirect("food_cart")

    key = str(food.id)
    cart[key] = int(cart.get(key, 0)) + 1

    request.session["cart"] = cart
    request.session["cart_restaurant"] = food.restaurant_id

    return redirect("food_cart")


# CART
def food_cart(request):
    cart = request.session.get("cart", {})
    cart_items = []
    total = Decimal("0.00")

    for food_id, quantity in cart.items():
        food = Food.objects.filter(
            id=food_id,
            is_available=True
        ).first()

        if not food:
            continue

        quantity = int(quantity)
        subtotal = food.price * quantity
        total += subtotal

        cart_items.append({
            "food": food,
            "quantity": quantity,
            "subtotal": subtotal
        })

    return render(request, "food/food_cart.html", {
        "cart_items": cart_items,
        "total": total
    })


# PLACE ORDER
@require_POST
def place_order(request):
    cart = request.session.get("cart", {})

    if not cart:
        messages.error(request, "Cart is empty")
        return redirect("food_cart")

    name = request.POST.get("customer_name", "").strip()
    phone = request.POST.get("customer_phone", "").strip()

    if not name or not phone:
        messages.error(request, "Name and phone required")
        return redirect("food_cart")

    with transaction.atomic():
        food_ids = [int(i) for i in cart]

        foods = list(
            Food.objects.select_for_update().filter(
                id__in=food_ids,
                is_available=True
            ).select_related("restaurant")
        )

        if len(foods) != len(cart):
            messages.error(request, "Some products are unavailable")
            return redirect("food_cart")

        restaurant_ids = {f.restaurant_id for f in foods}

        if len(restaurant_ids) != 1:
            messages.error(request, "Invalid cart")
            return redirect("food_cart")

        restaurant = foods[0].restaurant

        order = Order.objects.create(
            restaurant=restaurant,
            customer=request.user if request.user.is_authenticated else None,
            customer_name=name,
            customer_phone=phone
        )

        total = Decimal("0.00")

        for food in foods:
            quantity = int(cart[str(food.id)])

            if quantity < 1 or quantity > 100:
                messages.error(request, "Invalid quantity")
                return redirect("food_cart")

            subtotal = food.price * quantity
            total += subtotal

            OrderItem.objects.create(
                order=order,
                food=food,
                quantity=quantity,
                price=food.price
            )

        order.total_amount = total
        order.save(update_fields=["total_amount"])

    request.session["cart"] = {}
    request.session.pop("cart_restaurant", None)

    return render(request, "food/order_success.html", {
        "order": order
    })


# OWNER ORDER LIST
@login_required
def owner_orders(request, restaurant_id):
    restaurant = get_object_or_404(
        Restaurant, id=restaurant_id, owner=request.user
    )

    orders = Order.objects.filter(
        restaurant=restaurant
    ).order_by("-created_at")

    return render(request, "food/owner_orders.html", {
        "restaurant": restaurant,
        "orders": orders
    })
