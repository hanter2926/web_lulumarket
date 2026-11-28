from django.urls import path

from . import views

urlpatterns = [

    path(
        "owner-register/",
        views.owner_register,
        name="owner_register"
    ),

    path(
        "owner-login/",
        views.owner_login,
        name="owner_login"
    ),

    path(
        "owner-logout/",
        views.owner_logout,
        name="owner_logout"
    ),

    path(
        "owner-dashboard/",
        views.owner_dashboard,
        name="owner_dashboard"
    ),

    path(
        "restaurant-create/",
        views.restaurant_create,
        name="restaurant_create"
    ),

    path(
        "table-list/",
        views.table_list,
        name="table_list"
    ),

    path(
        "food-menu/<int:restaurant_id>/",
        views.food_menu,
        name="food_menu"
    ),

    path(
        "food-detail/<int:food_id>/",
        views.food_detail,
        name="food_detail"
    ),

    path(
        "add-to-cart/<int:food_id>/",
        views.add_to_cart,
        name="add_to_cart"
    ),

    path(
        "cart/",
        views.food_cart,
        name="food_cart"
    ),

    path(
        "place-order/",
        views.place_order,
        name="place_order"
    ),

    # Owner
    path("owner-register/", views.owner_register, name="owner_register"),
    path("owner-login/", views.owner_login, name="owner_login"),
    path("owner-logout/", views.owner_logout, name="owner_logout"),
    path("owner-dashboard/", views.owner_dashboard, name="owner_dashboard"),

    # Restaurant
    path("restaurant-create/", views.restaurant_create, name="restaurant_create"),

    # Products
    path("restaurant/<int:restaurant_id>/products/",
         views.product_list, name="product_list"),

    path("restaurant/<int:restaurant_id>/products/add/",
         views.product_create, name="product_create"),

    path("restaurant/<int:restaurant_id>/products/<int:product_id>/edit/",
         views.product_edit, name="product_edit"),

    path("restaurant/<int:restaurant_id>/products/<int:product_id>/delete/",
         views.product_delete, name="product_delete"),

    # QR Code
    path("restaurant/<int:restaurant_id>/qr/",
         views.restaurant_qr, name="restaurant_qr"),

    # Customer
    path("food-menu/<int:restaurant_id>/",
         views.food_menu, name="food_menu"),

    path("food-detail/<int:food_id>/",
         views.food_detail, name="food_detail"),

    path("add-to-cart/<int:food_id>/",
         views.add_to_cart, name="add_to_cart"),

    path("cart/", views.food_cart, name="food_cart"),
    path("place-order/", views.place_order, name="place_order"),

    # Owner Orders
    path("restaurant/<int:restaurant_id>/orders/",
         views.owner_orders, name="owner_orders"),
]
