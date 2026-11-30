from django.urls import path

from . import views

urlpatterns = [
    path("app/", views.customer_home, name="customer_home"),
    path("restaurants/", views.restaurant_list, name="restaurant_list"),
    path(
        "restaurants/<int:restaurant_id>/",
        views.restaurant_detail,
        name="restaurant_detail",
    ),
    path("offers/", views.offers_page, name="offers"),
    path("account/", views.account_page, name="account"),
    path("qr-ordering/", views.qr_ordering_guide, name="qr_ordering_guide"),
    path("owner-register/", views.owner_register, name="owner_register"),
    path("owner-login/", views.owner_login, name="owner_login"),
    path("owner-logout/", views.owner_logout, name="owner_logout"),
    path("owner-dashboard/", views.owner_dashboard, name="owner_dashboard"),
    path("restaurant-create/", views.restaurant_create, name="restaurant_create"),
    path("table-list/", views.table_list, name="table_list"),
    path(
        "restaurant/<int:restaurant_id>/tables/",
        views.table_list,
        name="restaurant_tables",
    ),
    path(
        "restaurant/<int:restaurant_id>/tables/<int:table_id>/update/",
        views.table_update,
        name="table_update",
    ),
    path(
        "restaurant/<int:restaurant_id>/tables/<int:table_id>/availability/",
        views.table_set_availability,
        name="table_set_availability",
    ),
    path(
        "restaurant/<int:restaurant_id>/tables/<int:table_id>/regenerate-qr/",
        views.table_regenerate_qr,
        name="table_regenerate_qr",
    ),
    path(
        "restaurant/<int:restaurant_id>/products/",
        views.product_list,
        name="product_list",
    ),
    path(
        "restaurant/<int:restaurant_id>/products/add/",
        views.product_create,
        name="product_create",
    ),
    path(
        "restaurant/<int:restaurant_id>/products/<int:product_id>/edit/",
        views.product_edit,
        name="product_edit",
    ),
    path(
        "restaurant/<int:restaurant_id>/products/<int:product_id>/delete/",
        views.product_delete,
        name="product_delete",
    ),
    path(
        "restaurant/<int:restaurant_id>/qr/",
        views.restaurant_qr,
        name="restaurant_qr",
    ),
    path(
        "restaurant/<int:restaurant_id>/tables/<int:table_id>/qr/",
        views.table_qr,
        name="table_qr",
    ),
    path(
        "restaurant/<int:restaurant_id>/tables/<int:table_id>/qr/print/",
        views.table_qr_print,
        name="table_qr_print",
    ),
    path(
        "food-menu/restaurant/<uuid:token>/",
        views.restaurant_menu,
        name="food_menu",
    ),
    path(
        "food-menu/table/<uuid:token>/",
        views.table_menu,
        name="table_menu",
    ),
    path(
        "food-detail/<int:food_id>/",
        views.food_detail,
        name="food_detail",
    ),
    path(
        "add-to-cart/<int:food_id>/",
        views.add_to_cart,
        name="add_to_cart",
    ),
    path("cart/", views.food_cart, name="food_cart"),
    path(
        "cart/update/<int:food_id>/",
        views.update_cart,
        name="cart_update",
    ),
    path("cart/clear/", views.clear_cart, name="cart_clear"),
    path("place-order/", views.place_order, name="place_order"),
    path(
        "restaurant/<int:restaurant_id>/orders/updates/",
        views.owner_order_updates,
        name="owner_order_updates",
    ),
    path(
        "restaurant/<int:restaurant_id>/orders/<int:order_id>/status/",
        views.update_order_status,
        name="update_order_status",
    ),
    path(
        "restaurant/<int:restaurant_id>/orders/",
        views.owner_orders,
        name="owner_orders",
    ),
]
