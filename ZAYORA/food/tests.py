from decimal import Decimal
import uuid
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .models import Food, Order, OrderItem, Restaurant, RestaurantTable
from .urls import urlpatterns


class ProjectStructureTests(SimpleTestCase):
    def test_food_routes_are_unique(self):
        routes = [str(pattern.pattern) for pattern in urlpatterns]
        names = [pattern.name for pattern in urlpatterns]

        self.assertEqual(len(routes), len(set(routes)))
        self.assertEqual(len(names), len(set(names)))

    def test_owner_login_template_has_one_credential_pair(self):
        content = render_to_string("food/owner_login.html")

        self.assertEqual(content.count('name="username"'), 1)
        self.assertEqual(content.count('name="password"'), 1)
        self.assertEqual(content.count("<form"), 1)

    def test_owner_registration_template_has_one_form(self):
        content = render_to_string("food/owner_register.html")

        self.assertEqual(content.count('name="username"'), 1)
        self.assertEqual(content.count('name="email"'), 1)
        self.assertEqual(content.count('name="password"'), 1)
        self.assertEqual(content.count("<form"), 1)


class OwnerRegistrationPasswordValidationTests(TestCase):
    def setUp(self):
        self.registration_url = reverse("owner_register")

    def register(self, username, email, password):
        return self.client.post(
            self.registration_url,
            {
                "username": username,
                "email": email,
                "password": password,
            },
            follow=True,
        )

    def assert_registration_rejected(self, username, password, message):
        response = self.register(
            username,
            f"{username}@example.com",
            password,
        )

        self.assertRedirects(response, self.registration_url)
        self.assertContains(response, message)
        self.assertNotContains(response, password)
        self.assertFalse(User.objects.filter(username=username).exists())

    def test_rejects_common_password(self):
        self.assert_registration_rejected(
            "common-owner",
            "password123",
            "This password is too common.",
        )

    def test_rejects_numeric_only_password(self):
        self.assert_registration_rejected(
            "numeric-owner",
            "12345678",
            "This password is entirely numeric.",
        )

    def test_rejects_password_similar_to_submitted_username(self):
        self.assert_registration_rejected(
            "similar-owner",
            "similar-owner",
            "The password is too similar to the username.",
        )

    def test_rejects_password_below_configured_minimum_length(self):
        self.assert_registration_rejected(
            "short-owner",
            "xyz",
            "This password is too short. It must contain at least 8 characters.",
        )

    def test_valid_password_creates_hashed_user_and_logs_them_in(self):
        password = "aB9!_Mango-Tiger-57"
        response = self.register(
            "valid-owner",
            "valid-owner@example.com",
            password,
        )
        user = User.objects.get(username="valid-owner")

        self.assertRedirects(
            response,
            reverse("owner_dashboard"),
            fetch_redirect_response=False,
        )
        self.assertTrue(user.check_password(password))
        self.assertNotEqual(user.password, password)
        self.assertEqual(
            self.client.session["_auth_user_id"],
            str(user.pk),
        )

    def test_duplicate_username_still_rejects_registration(self):
        User.objects.create_user(
            username="existing-owner",
            email="existing@example.com",
            password="existing-password",
        )

        response = self.register(
            "existing-owner",
            "new@example.com",
            "aB9!_Mango-Tiger-57",
        )

        self.assertRedirects(response, self.registration_url)
        self.assertContains(response, "Username already exists")
        self.assertEqual(User.objects.filter(username="existing-owner").count(), 1)


class PublicRestaurantDiscoveryTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="public-owner")
        self.restaurant = Restaurant.objects.create(
            owner=self.owner,
            name="Green Table",
            description="Seasonal neighborhood dining",
            address="1 Main Street",
            phone="1234567890",
        )
        self.other_restaurant = Restaurant.objects.create(
            owner=self.owner,
            name="Blue Kitchen",
            description="Fresh meals",
            address="2 Side Street",
            phone="0987654321",
        )
        self.food = Food.objects.create(
            restaurant=self.restaurant,
            name="Soup",
            price=Decimal("5.50"),
        )
        self.unavailable_food = Food.objects.create(
            restaurant=self.restaurant,
            name="Seasonal special",
            price=Decimal("8.00"),
            is_available=False,
        )

    def test_restaurant_list_displays_restaurants_and_profile_links(self):
        response = self.client.get(reverse("restaurant_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.restaurant.name)
        self.assertContains(response, self.other_restaurant.name)
        self.assertContains(
            response,
            reverse(
                "restaurant_detail",
                kwargs={"restaurant_id": self.restaurant.id},
            ),
        )

    def test_restaurant_search_filters_by_name_and_address(self):
        response = self.client.get(reverse("restaurant_list"), {"q": "Main"})

        self.assertContains(response, self.restaurant.name)
        self.assertNotContains(response, self.other_restaurant.name)

    def test_customer_home_shows_database_restaurants_and_available_dishes(self):
        response = self.client.get(reverse("customer_home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.restaurant.name)
        self.assertContains(response, self.food.name)
        self.assertNotContains(response, self.unavailable_food.name)
        self.assertContains(response, reverse("restaurant_list"))

    def test_restaurant_detail_shows_available_food(self):
        response = self.client.get(
            reverse(
                "restaurant_detail",
                kwargs={"restaurant_id": self.restaurant.id},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.food.name)
        self.assertNotContains(response, self.unavailable_food.name)

    def test_unknown_restaurant_profile_returns_404(self):
        response = self.client.get(
            reverse("restaurant_detail", kwargs={"restaurant_id": 9999})
        )

        self.assertEqual(response.status_code, 404)


class CustomerNavigationPageTests(TestCase):
    def test_offers_page_explains_that_offers_are_not_configured(self):
        response = self.client.get(reverse("offers"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No offers are set up yet")
        self.assertContains(response, reverse("restaurant_list"))

    def test_account_page_offers_owner_login_without_claiming_customer_features(self):
        response = self.client.get(reverse("account"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("owner_login"))
        self.assertContains(response, "Guest table ordering does not require an account")

    def test_signed_in_account_shows_owner_identity_and_dashboard(self):
        owner = User.objects.create_user(
            username="account-owner",
            password="test-password",
        )
        self.client.force_login(owner)

        response = self.client.get(reverse("account"))

        self.assertContains(response, owner.username)
        self.assertContains(response, reverse("owner_dashboard"))
        self.assertContains(response, "Customer profiles")

    def test_qr_guide_describes_camera_scan_flow(self):
        response = self.client.get(reverse("qr_ordering_guide"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Open your phone camera or Google Lens")
        self.assertContains(response, "No app download is required")


class OwnerUiPageTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="ui-owner",
            password="test-password",
        )
        self.restaurant = Restaurant.objects.create(
            owner=self.owner,
            name="UI Restaurant",
            address="10 Example Road",
            phone="1234567890",
        )
        self.client.force_login(self.owner)

    def test_owner_pages_render_with_shared_navigation(self):
        page_urls = [
            reverse("owner_dashboard"),
            reverse("restaurant_create"),
            reverse("table_list") + f"?restaurant_id={self.restaurant.id}",
            reverse("product_list", kwargs={"restaurant_id": self.restaurant.id}),
            reverse("product_create", kwargs={"restaurant_id": self.restaurant.id}),
            reverse("owner_orders", kwargs={"restaurant_id": self.restaurant.id}),
        ]

        for url in page_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Owner navigation")


class OwnerAuthenticationRedirectTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="redirect-owner",
            password="test-password",
        )

    def test_protected_owner_page_redirects_to_existing_owner_login(self):
        protected_url = reverse("owner_dashboard")
        response = self.client.get(protected_url)
        location = urlsplit(response["Location"])

        self.assertEqual(response.status_code, 302)
        self.assertEqual(location.path, reverse("owner_login"))
        self.assertEqual(parse_qs(location.query).get("next"), [protected_url])
        self.assertEqual(settings.LOGIN_URL, "owner_login")

    def test_successful_login_returns_to_safe_requested_page(self):
        protected_url = reverse("restaurant_create")
        response = self.client.post(
            reverse("owner_login"),
            {
                "username": "redirect-owner",
                "password": "test-password",
                "next": protected_url,
            },
        )

        self.assertRedirects(response, protected_url, fetch_redirect_response=False)

    def test_external_next_url_falls_back_to_owner_dashboard(self):
        response = self.client.post(
            reverse("owner_login"),
            {
                "username": "redirect-owner",
                "password": "test-password",
                "next": "https://example.invalid/attacker",
            },
        )

        self.assertRedirects(
            response,
            reverse("owner_dashboard"),
            fetch_redirect_response=False,
        )


class RestaurantLocationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="location-owner",
            password="test-password",
        )
        self.client.force_login(self.owner)
        self.create_url = reverse("restaurant_create")

    def restaurant_data(self, **extra):
        data = {
            "name": "Location Restaurant",
            "description": "A neighborhood shop",
            "address": "10 Example Road",
            "phone": "1234567890",
        }
        data.update(extra)
        return data

    def test_restaurant_can_be_created_with_manual_address_only(self):
        response = self.client.post(
            self.create_url,
            self.restaurant_data(),
        )

        self.assertRedirects(response, reverse("owner_dashboard"))
        restaurant = Restaurant.objects.get(owner=self.owner)
        self.assertEqual(restaurant.address, "10 Example Road")
        self.assertIsNone(restaurant.latitude)
        self.assertIsNone(restaurant.longitude)

    def test_restaurant_saves_valid_current_location_coordinates(self):
        response = self.client.post(
            self.create_url,
            self.restaurant_data(
                latitude="37.774900",
                longitude="-122.419400",
            ),
        )

        self.assertRedirects(response, reverse("owner_dashboard"))
        restaurant = Restaurant.objects.get(owner=self.owner)
        self.assertEqual(restaurant.latitude, Decimal("37.774900"))
        self.assertEqual(restaurant.longitude, Decimal("-122.419400"))

    def test_out_of_range_coordinates_are_rejected(self):
        response = self.client.post(
            self.create_url,
            self.restaurant_data(
                latitude="90.000001",
                longitude="-122.419400",
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter a valid shop location.")
        self.assertEqual(Restaurant.objects.filter(owner=self.owner).count(), 0)

    def test_incomplete_coordinate_pair_is_rejected(self):
        response = self.client.post(
            self.create_url,
            self.restaurant_data(latitude="37.774900"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Both location coordinates are required.")
        self.assertEqual(Restaurant.objects.filter(owner=self.owner).count(), 0)


class TableQrOrderingTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="restaurant-owner",
            password="test-password",
        )
        self.other_owner = User.objects.create_user(
            username="other-owner",
            password="test-password",
        )
        self.restaurant = Restaurant.objects.create(
            owner=self.owner,
            name="Green Table",
            address="1 Main Street",
            phone="1234567890",
        )
        self.other_restaurant = Restaurant.objects.create(
            owner=self.other_owner,
            name="Blue Table",
            address="2 Main Street",
            phone="0987654321",
        )
        self.table = RestaurantTable.objects.create(
            restaurant=self.restaurant,
            table_number=7,
        )
        self.food = Food.objects.create(
            restaurant=self.restaurant,
            name="Soup",
            price=Decimal("5.50"),
        )
        self.other_food = Food.objects.create(
            restaurant=self.other_restaurant,
            name="Other soup",
            price=Decimal("9.00"),
        )

    def test_table_qr_is_owner_only_and_downloadable(self):
        self.client.login(username="restaurant-owner", password="test-password")
        response = self.client.get(
            reverse(
                "table_qr",
                kwargs={
                    "restaurant_id": self.restaurant.id,
                    "table_id": self.table.id,
                },
            ) + "?download=1"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertIn("attachment;", response["Content-Disposition"])

        self.client.logout()
        self.client.login(username="other-owner", password="test-password")
        response = self.client.get(
            reverse(
                "table_qr",
                kwargs={
                    "restaurant_id": self.restaurant.id,
                    "table_id": self.table.id,
                },
            )
        )
        self.assertEqual(response.status_code, 404)

    def test_table_management_shows_qr_serial_and_adds_tables(self):
        self.client.force_login(self.owner)
        response = self.client.get(
            reverse("restaurant_tables", kwargs={
                "restaurant_id": self.restaurant.id,
            })
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.restaurant.name)
        self.assertContains(response, str(self.table.qr_token))
        self.assertContains(response, "Table 7")

        response = self.client.post(
            reverse("restaurant_tables", kwargs={
                "restaurant_id": self.restaurant.id,
            }),
            {"table_number": "8", "capacity": "6"},
        )

        self.assertRedirects(
            response,
            reverse("restaurant_tables", kwargs={
                "restaurant_id": self.restaurant.id,
            }),
        )
        added_table = RestaurantTable.objects.get(
            restaurant=self.restaurant,
            table_number=8,
        )
        self.assertEqual(added_table.capacity, 6)
        self.assertNotEqual(added_table.qr_token, self.table.qr_token)

    def test_table_number_and_capacity_can_be_edited(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("table_update", kwargs={
                "restaurant_id": self.restaurant.id,
                "table_id": self.table.id,
            }),
            {"table_number": "9", "capacity": "5"},
        )

        self.assertRedirects(
            response,
            reverse("restaurant_tables", kwargs={
                "restaurant_id": self.restaurant.id,
            }),
        )
        self.table.refresh_from_db()
        self.assertEqual(self.table.table_number, 9)
        self.assertEqual(self.table.capacity, 5)

    def test_edit_rejects_duplicate_table_number(self):
        RestaurantTable.objects.create(
            restaurant=self.restaurant,
            table_number=8,
        )
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("table_update", kwargs={
                "restaurant_id": self.restaurant.id,
                "table_id": self.table.id,
            }),
            {"table_number": "8", "capacity": "5"},
        )

        self.assertRedirects(
            response,
            reverse("restaurant_tables", kwargs={
                "restaurant_id": self.restaurant.id,
            }),
        )
        self.table.refresh_from_db()
        self.assertEqual(self.table.table_number, 7)

    def test_qr_tokens_are_unique(self):
        second_table = RestaurantTable.objects.create(
            restaurant=self.restaurant,
            table_number=8,
        )
        self.assertNotEqual(self.table.qr_token, second_table.qr_token)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RestaurantTable.objects.create(
                    restaurant=self.restaurant,
                    table_number=9,
                    qr_token=self.table.qr_token,
                )

    def test_inactive_table_can_be_reactivated_but_does_not_resolve_while_inactive(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("table_set_availability", kwargs={
                "restaurant_id": self.restaurant.id,
                "table_id": self.table.id,
            }),
            {"is_available": "0"},
        )
        self.assertRedirects(
            response,
            reverse("restaurant_tables", kwargs={
                "restaurant_id": self.restaurant.id,
            }),
        )
        self.table.refresh_from_db()
        self.assertFalse(self.table.is_available)
        self.assertEqual(
            self.client.get(
                reverse("table_menu", kwargs={"token": self.table.qr_token})
            ).status_code,
            404,
        )

        self.client.post(
            reverse("table_set_availability", kwargs={
                "restaurant_id": self.restaurant.id,
                "table_id": self.table.id,
            }),
            {"is_available": "1"},
        )
        self.table.refresh_from_db()
        self.assertTrue(self.table.is_available)

    def test_regenerated_qr_invalidates_previous_token(self):
        self.client.force_login(self.owner)
        old_token = self.table.qr_token
        response = self.client.post(
            reverse("table_regenerate_qr", kwargs={
                "restaurant_id": self.restaurant.id,
                "table_id": self.table.id,
            })
        )

        self.assertRedirects(
            response,
            reverse("restaurant_tables", kwargs={
                "restaurant_id": self.restaurant.id,
            }),
        )
        self.table.refresh_from_db()
        self.assertNotEqual(self.table.qr_token, old_token)
        self.assertEqual(
            self.client.get(
                reverse("table_menu", kwargs={"token": old_token})
            ).status_code,
            404,
        )
        response = self.client.get(
            reverse("table_menu", kwargs={"token": self.table.qr_token})
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["table"], self.table)

    def test_print_view_shows_restaurant_table_and_qr_serial(self):
        self.client.force_login(self.owner)
        response = self.client.get(
            reverse("table_qr_print", kwargs={
                "restaurant_id": self.restaurant.id,
                "table_id": self.table.id,
            })
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.restaurant.name)
        self.assertContains(response, "Table 7")
        self.assertContains(response, str(self.table.qr_token))
        self.assertContains(response, "data-print-qr")

    def test_other_owner_cannot_access_table_management_or_qr_actions(self):
        self.client.force_login(self.other_owner)
        urls = [
            (
                "get",
                reverse("restaurant_tables", kwargs={
                    "restaurant_id": self.restaurant.id,
                }),
            ),
            (
                "post",
                reverse("table_update", kwargs={
                    "restaurant_id": self.restaurant.id,
                    "table_id": self.table.id,
                }),
            ),
            (
                "post",
                reverse("table_set_availability", kwargs={
                    "restaurant_id": self.restaurant.id,
                    "table_id": self.table.id,
                }),
            ),
            (
                "post",
                reverse("table_regenerate_qr", kwargs={
                    "restaurant_id": self.restaurant.id,
                    "table_id": self.table.id,
                }),
            ),
            (
                "get",
                reverse("table_qr", kwargs={
                    "restaurant_id": self.restaurant.id,
                    "table_id": self.table.id,
                }),
            ),
            (
                "get",
                reverse("table_qr_print", kwargs={
                    "restaurant_id": self.restaurant.id,
                    "table_id": self.table.id,
                }),
            ),
        ]

        for method, url in urls:
            with self.subTest(method=method, url=url):
                response = getattr(self.client, method)(url)
                self.assertEqual(response.status_code, 404)

    def test_qr_tokens_resolve_only_their_table_and_legacy_id_route_is_gone(self):
        response = self.client.get(
            reverse("table_menu", kwargs={"token": self.table.qr_token})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ordering for Table 7")
        self.assertContains(response, "Soup")
        self.assertNotContains(response, "Other soup")
        self.assertEqual(
            self.client.get(
                reverse("food_detail", kwargs={"food_id": self.other_food.id})
            ).status_code,
            404,
        )

        response = self.client.get(
            reverse("table_menu", kwargs={"token": uuid.uuid4()})
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.get("/food-menu/1/").status_code, 404)

    def test_restaurant_qr_is_menu_only(self):
        self.client.get(
            reverse("food_menu", kwargs={"token": self.restaurant.qr_token})
        )
        response = self.client.post(
            reverse("add_to_cart", kwargs={"food_id": self.food.id}),
            {"quantity": 1},
        )

        self.assertRedirects(response, reverse("food_cart"))
        self.assertEqual(self.client.session.get("cart", {}), {})

    def test_guest_order_uses_current_database_price_and_duplicate_post_is_safe(self):
        self.client.get(
            reverse("table_menu", kwargs={"token": self.table.qr_token})
        )
        self.client.post(
            reverse("add_to_cart", kwargs={"food_id": self.food.id}),
            {"quantity": 2},
        )
        cart_response = self.client.get(reverse("food_cart"))
        idempotency_key = cart_response.context["idempotency_key"]

        self.food.price = Decimal("6.25")
        self.food.save(update_fields=["price"])
        order_data = {
            "customer_name": "Guest",
            "customer_phone": "1234567890",
            "idempotency_key": idempotency_key,
        }
        response = self.client.post(reverse("place_order"), order_data)

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            f"QR serial: {self.table.qr_token}",
        )
        order = Order.objects.get()
        self.assertEqual(order.table, self.table)
        self.assertEqual(order.restaurant, self.restaurant)
        self.assertEqual(order.total_amount, Decimal("12.50"))
        self.assertEqual(order.items.get().price, Decimal("6.25"))

        duplicate_response = self.client.post(
            reverse("place_order"),
            order_data,
        )
        self.assertEqual(duplicate_response.status_code, 200)
        self.assertEqual(Order.objects.count(), 1)

    def test_owner_order_list_displays_actual_table_qr_serial(self):
        Order.objects.create(
            restaurant=self.restaurant,
            table=self.table,
            customer_name="Guest",
            customer_phone="1234567890",
            total_amount=self.food.price,
            idempotency_key=uuid.uuid4(),
        )
        self.client.force_login(self.owner)

        response = self.client.get(
            reverse(
                "owner_orders",
                kwargs={"restaurant_id": self.restaurant.id},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f"QR {self.table.qr_token}")
        self.assertNotContains(response, f"QR-{self.table.id}")

    def test_invalid_quantity_does_not_create_order(self):
        self.client.get(
            reverse("table_menu", kwargs={"token": self.table.qr_token})
        )
        session = self.client.session
        session["cart"] = {str(self.food.id): 101}
        session["cart_restaurant_id"] = self.restaurant.id
        session["cart_table_id"] = self.table.id
        session["order_idempotency_key"] = str(uuid.uuid4())
        session.save()

        response = self.client.post(
            reverse("place_order"),
            {
                "customer_name": "Guest",
                "customer_phone": "1234567890",
                "idempotency_key": self.client.session[
                    "order_idempotency_key"
                ],
            },
        )

        self.assertRedirects(response, reverse("food_cart"))
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(OrderItem.objects.count(), 0)

    def test_cart_cannot_submit_another_restaurants_food(self):
        self.client.get(
            reverse("table_menu", kwargs={"token": self.table.qr_token})
        )
        session = self.client.session
        session["cart"] = {str(self.other_food.id): 1}
        session["cart_restaurant_id"] = self.restaurant.id
        session["cart_table_id"] = self.table.id
        session["order_idempotency_key"] = str(uuid.uuid4())
        session.save()

        response = self.client.post(
            reverse("place_order"),
            {
                "customer_name": "Guest",
                "customer_phone": "1234567890",
                "idempotency_key": self.client.session[
                    "order_idempotency_key"
                ],
            },
        )

        self.assertRedirects(response, reverse("food_cart"))
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(OrderItem.objects.count(), 0)

    def test_unavailable_table_rejects_order_submission(self):
        self.client.get(
            reverse("table_menu", kwargs={"token": self.table.qr_token})
        )
        session = self.client.session
        idempotency_key = str(uuid.uuid4())
        session["cart"] = {str(self.food.id): 1}
        session["cart_restaurant_id"] = self.restaurant.id
        session["cart_table_id"] = self.table.id
        session["order_idempotency_key"] = idempotency_key
        session.save()

        self.table.is_available = False
        self.table.save(update_fields=["is_available"])
        self.assertEqual(
            self.client.get(
                reverse("table_menu", kwargs={"token": self.table.qr_token})
            ).status_code,
            404,
        )
        response = self.client.post(
            reverse("place_order"),
            {
                "customer_name": "Guest",
                "customer_phone": "1234567890",
                "idempotency_key": idempotency_key,
            },
        )

        self.assertRedirects(response, reverse("food_cart"))
        self.assertEqual(Order.objects.count(), 0)

    def test_owner_status_updates_and_polling_are_scoped(self):
        own_order = Order.objects.create(
            restaurant=self.restaurant,
            table=self.table,
            customer_name="Guest",
            customer_phone="1234567890",
            total_amount=self.food.price,
            idempotency_key=uuid.uuid4(),
        )
        OrderItem.objects.create(
            order=own_order,
            food=self.food,
            quantity=1,
            price=self.food.price,
        )
        other_order = Order.objects.create(
            restaurant=self.other_restaurant,
            customer_name="Other guest",
            customer_phone="0987654321",
        )

        self.client.login(username="restaurant-owner", password="test-password")
        updates = self.client.get(
            reverse(
                "owner_order_updates",
                kwargs={"restaurant_id": self.restaurant.id},
            ),
            {"since": 0},
        )
        self.assertEqual(updates.status_code, 200)
        self.assertEqual(
            [order["id"] for order in updates.json()["orders"]],
            [own_order.id],
        )
        self.assertEqual(
            updates.json()["orders"][0]["table_number"],
            self.table.table_number,
        )
        self.assertEqual(
            updates.json()["orders"][0]["items"],
            [{"name": "Soup", "quantity": 1}],
        )
        self.assertEqual(
            updates.json()["orders"][0]["total_amount"],
            str(self.food.price),
        )

        status_response = self.client.post(
            reverse(
                "update_order_status",
                kwargs={
                    "restaurant_id": self.restaurant.id,
                    "order_id": own_order.id,
                },
            ),
            {"status": "CONFIRMED"},
        )
        self.assertRedirects(
            status_response,
            reverse("owner_orders", kwargs={"restaurant_id": self.restaurant.id}),
        )
        own_order.refresh_from_db()
        self.assertEqual(own_order.status, "CONFIRMED")

        forbidden_status_response = self.client.post(
            reverse(
                "update_order_status",
                kwargs={
                    "restaurant_id": self.restaurant.id,
                    "order_id": other_order.id,
                },
            ),
            {"status": "CONFIRMED"},
        )
        self.assertEqual(forbidden_status_response.status_code, 404)
