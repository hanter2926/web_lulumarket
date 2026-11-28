from django.contrib import admin

# Register your models here.
from .models import (
    Restaurant,
    RestaurantTable,
    Food,
    Order,
    OrderItem
)

admin.site.register(Restaurant)
admin.site.register(RestaurantTable)
admin.site.register(Food)
admin.site.register(Order)
admin.site.register(OrderItem)