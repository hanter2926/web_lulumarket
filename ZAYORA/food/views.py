import uuid
from decimal import Decimal, InvalidOperation
from io import BytesIO

import qrcode
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from .models import Food, Order, OrderItem, Restaurant, RestaurantTable


def _parse_coordinate(value, minimum, maximum):
    if not value:
        return None

    try:
        coordinate = Decimal(value)
    except InvalidOperation as error:
        raise ValueError from error

    if not coordinate.is_finite() or not minimum <= coordinate <= maximum:
        raise ValueError

    try:
        return coordinate.quantize(Decimal("0.000001"))
    except InvalidOperation as error:
        raise ValueError from error


def customer_home(request):
    restaurants = Restaurant.objects.only(
        "id",
        "name",
        "description",
        "address",
    ).order_by("-created_at", "id")[:4]
    featured_foods = Food.objects.filter(
        is_available=True,
    ).select_related("restaurant").only(
        "id",
        "name",
        "description",
        "price",
        "image",
        "restaurant__id",
        "restaurant__name",
    ).order_by("-created_at", "id")[:4]

    return render(request, "food/customer_home.html", {
        "restaurants": restaurants,
        "featured_foods": featured_foods,
        "active_nav": "home",
    })


def restaurant_list(request):
    query = request.GET.get("q", "").strip()[:100]
    restaurants = Restaurant.objects.order_by("name", "id").values(
        "id",
        "name",
        "description",
        "address",
    )
    if query:
        restaurants = restaurants.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(address__icontains=query)
        )

    return render(request, "food/restaurant_list.html", {
        "restaurants": restaurants,
        "query": query,
        "active_nav": "restaurants",
    })


def restaurant_detail(request, restaurant_id):
    restaurant = get_object_or_404(
        Restaurant.objects.only(
            "id",
            "name",
            "description",
            "address",
            "phone",
        ),
        id=restaurant_id,
    )
    foods = Food.objects.filter(
        restaurant=restaurant,
        is_available=True,
    ).order_by("name", "id")

    return render(request, "food/restaurant_detail.html", {
        "restaurant": restaurant,
        "foods": foods,
        "active_nav": "restaurants",
    })


def offers_page(request):
    return render(request, "food/offers.html", {
        "active_nav": "offers",
    })


def account_page(request):
    return render(request, "food/account.html", {
        "active_nav": "account",
    })


def qr_ordering_guide(request):
    return render(request, "food/qr_ordering_guide.html", {
        "active_nav": "restaurants",
    })


# RESTAURANT TABLE LIST

@login_required
def table_list(request, restaurant_id=None):
    restaurant_id = restaurant_id or request.GET.get("restaurant_id")
    restaurant = get_object_or_404(
        Restaurant,
        id=restaurant_id,
        owner=request.user
    )

    if request.method == "POST":
        try:
            table_number = int(request.POST.get("table_number", ""))
            capacity = int(request.POST.get("capacity", "4"))
        except (TypeError, ValueError):
            messages.error(request, "Enter a valid table number and capacity")
            return redirect("restaurant_tables", restaurant_id=restaurant.id)

        if table_number < 1 or capacity < 1:
            messages.error(request, "Table number and capacity must be positive")
        else:
            _, created = RestaurantTable.objects.get_or_create(
                restaurant=restaurant,
                table_number=table_number,
                defaults={"capacity": capacity},
            )
            if created:
                messages.success(request, "Table added")
            else:
                messages.error(request, "That table number already exists")

        return redirect("restaurant_tables", restaurant_id=restaurant.id)

    tables = RestaurantTable.objects.filter(
        restaurant=restaurant
    ).order_by("table_number", "id")

    return render(request, "food/table_list.html", {
        "restaurant": restaurant,
        "tables": tables
    })


def _get_owned_table(request, restaurant_id, table_id):
    return get_object_or_404(
        RestaurantTable.objects.select_related("restaurant"),
        id=table_id,
        restaurant_id=restaurant_id,
        restaurant__owner=request.user,
    )


@login_required
@require_POST
def table_update(request, restaurant_id, table_id):
    table = _get_owned_table(request, restaurant_id, table_id)
    try:
        table_number = int(request.POST.get("table_number", ""))
        capacity = int(request.POST.get("capacity", ""))
    except (TypeError, ValueError):
        messages.error(request, "Enter a valid table number and capacity")
        return redirect("restaurant_tables", restaurant_id=restaurant_id)

    if table_number < 1 or capacity < 1:
        messages.error(request, "Table number and capacity must be positive")
        return redirect("restaurant_tables", restaurant_id=restaurant_id)

    table.table_number = table_number
    table.capacity = capacity
    try:
        with transaction.atomic():
            table.save(update_fields=["table_number", "capacity"])
    except IntegrityError:
        messages.error(
            request,
            "That table number already exists for this restaurant",
        )
        return redirect("restaurant_tables", restaurant_id=restaurant_id)

    messages.success(request, "Table updated")
    return redirect("restaurant_tables", restaurant_id=restaurant_id)


@login_required
@require_POST
def table_set_availability(request, restaurant_id, table_id):
    table = _get_owned_table(request, restaurant_id, table_id)
    value = request.POST.get("is_available")
    if value not in ("0", "1"):
        messages.error(request, "Choose a valid table status")
        return redirect("restaurant_tables", restaurant_id=restaurant_id)

    table.is_available = value == "1"
    table.save(update_fields=["is_available"])
    messages.success(
        request,
        "Table activated" if table.is_available else "Table deactivated",
    )
    return redirect("restaurant_tables", restaurant_id=restaurant_id)


@login_required
@require_POST
def table_regenerate_qr(request, restaurant_id, table_id):
    table = _get_owned_table(request, restaurant_id, table_id)
    old_token = table.qr_token

    for attempt in range(3):
        table.qr_token = uuid.uuid4()
        try:
            with transaction.atomic():
                table.save(update_fields=["qr_token"])
            break
        except IntegrityError:
            if attempt == 2:
                table.qr_token = old_token
                messages.error(
                    request,
                    "Could not generate a unique QR serial. Please try again.",
                )
                return redirect(
                    "restaurant_tables",
                    restaurant_id=restaurant_id,
                )

    messages.success(
        request,
        "QR code regenerated. Previously printed QR codes no longer work.",
    )
    return redirect("restaurant_tables", restaurant_id=restaurant_id)


def owner_register(request):
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        email = request.POST.get("email", "").strip()
        password = request.POST.get("password", "")

        if not username or not email:
            messages.error(request, "Valid details required")
            return redirect("owner_register")

        if User.objects.filter(username=username).exists():
            messages.error(request, "Username already exists")
            return redirect("owner_register")

        if User.objects.filter(email__iexact=email).exists():
            messages.error(request, "Email already exists")
            return redirect("owner_register")

        unsaved_user = User(username=username, email=email)
        try:
            validate_password(password, user=unsaved_user)
        except ValidationError as error:
            messages.error(request, "; ".join(error.messages))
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
    next_url = request.POST.get("next") or request.GET.get("next", "")

    if request.method == "POST":
        user = authenticate(
            request,
            username=request.POST.get("username"),
            password=request.POST.get("password")
        )

        if user is not None:
            login(request, user)
            if next_url and url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect("owner_dashboard")

        messages.error(request, "Invalid username or password")

    return render(request, "food/owner_login.html", {"next": next_url})


# LOGOUT
@login_required
def owner_logout(request):
    logout(request)
    return redirect("owner_login")


# CREATE RESTAURANT
@login_required
def restaurant_create(request):
    if request.method == "POST":
        latitude_text = request.POST.get("latitude", "").strip()
        longitude_text = request.POST.get("longitude", "").strip()
        try:
            latitude = _parse_coordinate(
                latitude_text,
                Decimal("-90"),
                Decimal("90"),
            )
            longitude = _parse_coordinate(
                longitude_text,
                Decimal("-180"),
                Decimal("180"),
            )
        except ValueError:
            messages.error(request, "Enter a valid shop location.")
            return render(request, "food/restaurant_create.html", {
                "form_data": request.POST,
            })

        if (latitude is None) != (longitude is None):
            messages.error(
                request,
                "Both location coordinates are required. Try using the location button again.",
            )
            return render(request, "food/restaurant_create.html", {
                "form_data": request.POST,
            })

        Restaurant.objects.create(
            owner=request.user,
            name=request.POST.get("name"),
            description=request.POST.get("description", ""),
            address=request.POST.get("address"),
            phone=request.POST.get("phone"),
            latitude=latitude,
            longitude=longitude,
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
def _qr_image_response(url, filename=None):
    qr = qrcode.make(url)
    buffer = BytesIO()
    qr.save(buffer, format="PNG")
    response = HttpResponse(buffer.getvalue(), content_type="image/png")
    if filename:
        response["Content-Disposition"] = (
            f'attachment; filename="{filename}"'
        )
    return response


@login_required
def restaurant_qr(request, restaurant_id):
    restaurant = get_object_or_404(
        Restaurant, id=restaurant_id, owner=request.user
    )
    menu_url = request.build_absolute_uri(
        reverse("food_menu", kwargs={"token": restaurant.qr_token})
    )
    return _qr_image_response(
        menu_url,
        f"restaurant-{restaurant.id}-qr.png"
        if request.GET.get("download") == "1"
        else None,
    )


@login_required
def table_qr(request, restaurant_id, table_id):
    table = _get_owned_table(request, restaurant_id, table_id)
    menu_url = request.build_absolute_uri(
        reverse("table_menu", kwargs={"token": table.qr_token})
    )
    return _qr_image_response(
        menu_url,
        f"restaurant-{restaurant_id}-table-{table.table_number}-qr.png"
        if request.GET.get("download") == "1"
        else None,
    )


@login_required
def table_qr_print(request, restaurant_id, table_id):
    table = _get_owned_table(request, restaurant_id, table_id)
    return render(request, "food/table_qr_print.html", {
        "restaurant": table.restaurant,
        "table": table,
    })


def _set_qr_context(request, kind, token):
    request.session["qr_context"] = {
        "kind": kind,
        "token": str(token),
    }


def _get_qr_context(request):
    saved_context = request.session.get("qr_context")
    if not isinstance(saved_context, dict):
        return None

    try:
        token = uuid.UUID(str(saved_context["token"]))
    except (KeyError, TypeError, ValueError):
        return None

    if saved_context.get("kind") == "table":
        table = RestaurantTable.objects.select_related("restaurant").filter(
            qr_token=token,
            is_available=True,
        ).first()
        if table is None:
            return None
        return {
            "restaurant": table.restaurant,
            "table": table,
            "ordering_enabled": True,
        }

    if saved_context.get("kind") == "restaurant":
        restaurant = Restaurant.objects.filter(qr_token=token).first()
        if restaurant is None:
            return None
        return {
            "restaurant": restaurant,
            "table": None,
            "ordering_enabled": False,
        }

    return None


def _render_food_menu(request, restaurant, table=None):
    foods = Food.objects.filter(
        restaurant=restaurant,
        is_available=True,
    )
    return render(request, "food/food_menu.html", {
        "restaurant": restaurant,
        "table": table,
        "foods": foods,
        "ordering_enabled": table is not None,
        "active_nav": "restaurants",
    })


# CUSTOMER MENU
def restaurant_menu(request, token):
    restaurant = get_object_or_404(Restaurant, qr_token=token)
    _set_qr_context(request, "restaurant", token)
    return _render_food_menu(request, restaurant)


def table_menu(request, token):
    table = get_object_or_404(
        RestaurantTable.objects.select_related("restaurant"),
        qr_token=token,
        is_available=True,
    )
    _set_qr_context(request, "table", token)
    return _render_food_menu(request, table.restaurant, table)


# CUSTOMER FOOD DETAILS
def food_detail(request, food_id):
    qr_context = _get_qr_context(request)
    if qr_context is None:
        return HttpResponse(
            "Scan a restaurant QR code to view the menu.",
            status=404,
        )

    food = get_object_or_404(
        Food,
        id=food_id,
        restaurant=qr_context["restaurant"],
        is_available=True,
    )

    return render(request, "food/food_detail.html", {
        "food": food,
        "table": qr_context["table"],
        "ordering_enabled": qr_context["ordering_enabled"],
        "active_nav": "restaurants",
    })


# CART
@require_POST
def add_to_cart(request, food_id):
    qr_context = _get_qr_context(request)
    if qr_context is None or not qr_context["ordering_enabled"]:
        messages.error(request, "Scan a table QR code before adding items")
        return redirect("food_cart")

    food = get_object_or_404(
        Food,
        id=food_id,
        restaurant=qr_context["restaurant"],
        is_available=True,
    )
    try:
        quantity = int(request.POST.get("quantity", "1"))
    except (TypeError, ValueError):
        messages.error(request, "Enter a valid quantity")
        return redirect("food_cart")

    if quantity < 1 or quantity > 100:
        messages.error(request, "Quantity must be between 1 and 100")
        return redirect("food_cart")

    cart = request.session.get("cart", {})
    if not isinstance(cart, dict):
        messages.error(request, "Your cart is invalid. Clear it to continue.")
        return redirect("food_cart")

    if cart and (
        str(request.session.get("cart_restaurant_id")) !=
        str(qr_context["restaurant"].id)
        or str(request.session.get("cart_table_id")) !=
        str(qr_context["table"].id)
    ):
        messages.error(
            request,
            "Your cart belongs to another table. Clear it before ordering here.",
        )
        return redirect("food_cart")

    key = str(food.id)
    try:
        new_quantity = int(cart.get(key, 0)) + quantity
    except (TypeError, ValueError):
        messages.error(request, "Your cart quantity is invalid")
        return redirect("food_cart")

    if new_quantity > 100:
        messages.error(request, "A product quantity cannot exceed 100")
        return redirect("food_cart")

    cart[key] = new_quantity
    request.session["cart"] = cart
    request.session["cart_restaurant_id"] = qr_context["restaurant"].id
    request.session["cart_table_id"] = qr_context["table"].id
    request.session.pop("order_idempotency_key", None)
    return redirect("food_cart")


def food_cart(request):
    cart = request.session.get("cart", {})
    cart_items = []
    total = Decimal("0.00")
    unavailable_count = 0

    if not isinstance(cart, dict):
        messages.error(request, "Your cart is invalid. Clear it to continue.")
        cart = {}
    else:
        valid_ids = []
        quantities = {}
        for food_id, raw_quantity in cart.items():
            try:
                parsed_id = int(food_id)
                quantity = int(raw_quantity)
            except (TypeError, ValueError):
                unavailable_count += 1
                continue
            if parsed_id < 1 or quantity < 1 or quantity > 100:
                unavailable_count += 1
                continue
            valid_ids.append(parsed_id)
            quantities[str(parsed_id)] = quantity

        foods = Food.objects.filter(
            id__in=valid_ids,
            is_available=True,
        )
        foods_by_id = {str(food.id): food for food in foods}
        for food_id, quantity in quantities.items():
            food = foods_by_id.get(food_id)
            if food is None:
                unavailable_count += 1
                continue
            subtotal = food.price * quantity
            total += subtotal
            cart_items.append({
                "food": food,
                "quantity": quantity,
                "subtotal": subtotal,
            })

    qr_context = _get_qr_context(request)
    order_allowed = (
        qr_context is not None
        and qr_context["ordering_enabled"]
        and str(request.session.get("cart_restaurant_id")) ==
        str(qr_context["restaurant"].id)
        and str(request.session.get("cart_table_id")) ==
        str(qr_context["table"].id)
        and unavailable_count == 0
    )
    idempotency_key = ""
    if cart_items and order_allowed:
        idempotency_key = request.session.get("order_idempotency_key", "")
        try:
            uuid.UUID(str(idempotency_key))
        except (TypeError, ValueError):
            idempotency_key = str(uuid.uuid4())
            request.session["order_idempotency_key"] = idempotency_key

    return render(request, "food/food_cart.html", {
        "cart_items": cart_items,
        "total": total,
        "unavailable_count": unavailable_count,
        "order_allowed": order_allowed,
        "idempotency_key": idempotency_key,
        "table": qr_context["table"] if qr_context else None,
        "active_nav": "cart",
    })


@require_POST
def update_cart(request, food_id):
    cart = request.session.get("cart", {})
    if not isinstance(cart, dict) or str(food_id) not in cart:
        messages.error(request, "That item is not in your cart")
        return redirect("food_cart")

    action = request.POST.get("action")
    if action == "remove":
        cart.pop(str(food_id), None)
    elif action == "set":
        try:
            quantity = int(request.POST.get("quantity", ""))
        except (TypeError, ValueError):
            messages.error(request, "Enter a valid quantity")
            return redirect("food_cart")
        if quantity < 1 or quantity > 100:
            messages.error(request, "Quantity must be between 1 and 100")
            return redirect("food_cart")
        cart[str(food_id)] = quantity
    else:
        messages.error(request, "Invalid cart action")
        return redirect("food_cart")

    request.session["cart"] = cart
    request.session.pop("order_idempotency_key", None)
    return redirect("food_cart")


@require_POST
def clear_cart(request):
    request.session["cart"] = {}
    request.session.pop("cart_restaurant_id", None)
    request.session.pop("cart_table_id", None)
    request.session.pop("order_idempotency_key", None)
    messages.success(request, "Cart cleared")
    return redirect("food_cart")


# PLACE ORDER
@require_POST
def place_order(request):
    qr_context = _get_qr_context(request)
    if qr_context is None or not qr_context["ordering_enabled"]:
        messages.error(request, "Scan a valid table QR code to place an order")
        return redirect("food_cart")

    try:
        idempotency_key = uuid.UUID(request.POST.get("idempotency_key", ""))
    except (TypeError, ValueError):
        messages.error(request, "Order form expired. Review your cart and retry.")
        return redirect("food_cart")

    submitted_key = str(idempotency_key)
    active_key = request.session.get("order_idempotency_key")
    last_key = request.session.get("last_order_idempotency_key")
    existing_order = Order.objects.filter(
        idempotency_key=idempotency_key,
        table=qr_context["table"],
    ).first()

    if existing_order is not None and submitted_key in (active_key, last_key):
        return render(request, "food/order_success.html", {
            "order": existing_order,
        })

    if submitted_key != active_key:
        messages.error(request, "Order form expired. Review your cart and retry.")
        return redirect("food_cart")

    cart = request.session.get("cart", {})
    if not isinstance(cart, dict) or not cart:
        messages.error(request, "Cart is empty")
        return redirect("food_cart")

    if (
        str(request.session.get("cart_restaurant_id")) !=
        str(qr_context["restaurant"].id)
        or str(request.session.get("cart_table_id")) !=
        str(qr_context["table"].id)
    ):
        messages.error(request, "Cart does not match the scanned table")
        return redirect("food_cart")

    name = request.POST.get("customer_name", "").strip()
    phone = request.POST.get("customer_phone", "").strip()
    if not name or not phone:
        messages.error(request, "Name and phone required")
        return redirect("food_cart")

    quantities = {}
    for raw_food_id, raw_quantity in cart.items():
        try:
            food_id = int(raw_food_id)
            quantity = int(raw_quantity)
        except (TypeError, ValueError):
            messages.error(request, "Cart contains invalid item data")
            return redirect("food_cart")
        if food_id < 1 or quantity < 1 or quantity > 100:
            messages.error(request, "Cart contains an invalid quantity")
            return redirect("food_cart")
        if str(food_id) in quantities:
            messages.error(request, "Cart contains duplicate product entries")
            return redirect("food_cart")
        quantities[str(food_id)] = quantity

    food_ids = [int(food_id) for food_id in quantities]
    try:
        with transaction.atomic():
            table = get_object_or_404(
                RestaurantTable.objects.select_for_update().select_related(
                    "restaurant"
                ),
                id=qr_context["table"].id,
                qr_token=qr_context["table"].qr_token,
                is_available=True,
            )
            foods = list(
                Food.objects.select_for_update().filter(
                    id__in=food_ids,
                    restaurant=table.restaurant,
                    is_available=True,
                ).order_by("id")
            )
            if len(foods) != len(quantities):
                messages.error(
                    request,
                    "Some products are unavailable or belong to another restaurant",
                )
                return redirect("food_cart")

            total = sum(
                (food.price * quantities[str(food.id)] for food in foods),
                Decimal("0.00"),
            )
            order = Order.objects.create(
                restaurant=table.restaurant,
                table=table,
                customer=(
                    request.user
                    if request.user.is_authenticated
                    else None
                ),
                customer_name=name,
                customer_phone=phone,
                total_amount=total,
                idempotency_key=idempotency_key,
            )
            OrderItem.objects.bulk_create([
                OrderItem(
                    order=order,
                    food=food,
                    quantity=quantities[str(food.id)],
                    price=food.price,
                )
                for food in foods
            ])
    except IntegrityError:
        order = Order.objects.filter(
            idempotency_key=idempotency_key,
            table=qr_context["table"],
        ).first()
        if order is None:
            raise

    request.session["cart"] = {}
    request.session.pop("cart_restaurant_id", None)
    request.session.pop("cart_table_id", None)
    request.session.pop("order_idempotency_key", None)
    request.session["last_order_idempotency_key"] = submitted_key
    return render(request, "food/order_success.html", {
        "order": order,
    })


# OWNER ORDER LIST
@login_required
def owner_orders(request, restaurant_id):
    restaurant = get_object_or_404(
        Restaurant, id=restaurant_id, owner=request.user
    )
    orders = Order.objects.filter(
        restaurant=restaurant
    ).select_related("table").prefetch_related(
        "items__food"
    ).order_by("-created_at")
    latest_order_id = Order.objects.filter(
        restaurant=restaurant
    ).aggregate(latest_id=Max("id"))["latest_id"] or 0

    return render(request, "food/owner_orders.html", {
        "restaurant": restaurant,
        "orders": orders,
        "latest_order_id": latest_order_id,
    })


@login_required
@require_POST
def update_order_status(request, restaurant_id, order_id):
    restaurant = get_object_or_404(
        Restaurant, id=restaurant_id, owner=request.user
    )
    order = get_object_or_404(
        Order, id=order_id, restaurant=restaurant
    )
    valid_transitions = {
        "PENDING": {"CONFIRMED", "CANCELLED"},
        "CONFIRMED": {"PREPARING", "CANCELLED"},
        "PREPARING": {"COMPLETED", "CANCELLED"},
    }
    new_status = request.POST.get("status")
    if new_status not in valid_transitions.get(order.status, set()):
        messages.error(request, "That order status transition is not allowed")
    else:
        order.status = new_status
        order.save(update_fields=["status"])
        messages.success(request, "Order status updated")
    return redirect("owner_orders", restaurant_id=restaurant.id)


@login_required
@require_GET
def owner_order_updates(request, restaurant_id):
    restaurant = get_object_or_404(
        Restaurant, id=restaurant_id, owner=request.user
    )
    try:
        since_id = int(request.GET.get("since", "0"))
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid order cursor"}, status=400)
    if since_id < 0:
        return JsonResponse({"error": "Invalid order cursor"}, status=400)

    orders = Order.objects.filter(
        restaurant=restaurant,
        id__gt=since_id,
    ).select_related("table").prefetch_related(
        "items__food"
    ).order_by("id")[:50]

    new_orders = []
    latest_id = since_id
    for order in orders:
        latest_id = order.id
        new_orders.append({
            "id": order.id,
            "table_number": (
                order.table.table_number if order.table_id else None
            ),
            "qr_serial": (
                f"QR-{order.table_id}" if order.table_id else None
            ),
            "total_amount": str(order.total_amount),
            "items": [
                {
                    "name": item.food.name,
                    "quantity": item.quantity,
                }
                for item in order.items.all()
            ],
        })

    response = JsonResponse({
        "orders": new_orders,
        "latest_id": latest_id,
    })
    response["Cache-Control"] = "no-store"
    return response
