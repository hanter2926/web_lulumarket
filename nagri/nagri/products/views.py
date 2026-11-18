import re
import unicodedata
from decimal import Decimal, InvalidOperation

from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .models import (
    PRICE_MAX,
    Category,
    Product,
    ProductAttributeDefinition,
    SubCategory,
)
from .serializers import CategorySerializer, ProductSerializer, SubCategorySerializer

MAX_SEARCH_QUERY_LENGTH = 200
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_VOICE_FILLER_WORDS = {
    "a", "an", "and", "for", "i", "me", "please", "show", "the", "want", "with",
    "looking", "find", "display", "need", "of", "rupee", "rupees", "rs", "in",
    "mujhe", "dikhao", "dikhaiye", "chahiye", "ke", "liye", "andar", "mein",
    "accha", "achha", "acchi", "acha", "achhi", "achhe", "good", "nice", "kam", "keemat",
    "sasta", "sasti", "saste", "कम", "कीमत",
    "college", "में", "के", "लिए", "अच्छा", "अच्छी", "अच्छे", "दिखाओ", "चाहिए", "मुझे",
    "रुपये", "रुपए",
    "कॉलेज",
}
_CATEGORY_SYNONYMS = {
    "mobile": ("phone", "phones", "mobile", "mobiles"),
    "shoe": ("shoe", "shoes", "footwear", "जूते"),
    "bag": ("bag", "bags", "बैग"),
    "laptop": ("laptop", "laptops"),
    "headphone": ("headphone", "headphones", "earphone", "earphones"),
}
_BUDGET_PATTERNS = (
    re.compile(
        r"\b(?:under|below|less\s+than|up\s+to|upto|within|max(?:imum)?|budget(?:\s+of)?)"
        r"\s*(?:₹|rs\.?|rupees?)?\s*([\d,]+)",
        re.IGNORECASE,
    ),
    re.compile(
        r"([\d,]+)\s*(?:₹|rs\.?|rupees?|रुपये|रुपए|रु\.?)?\s*"
        r"(?:(?:के|ke)\s*(?:अंदर|andar|भीतर|नीचे|तक)|से\s*कम)",
        re.IGNORECASE,
    ),
)
_ATTRIBUTE_PATTERN = re.compile(
    r"(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>gb|tb|mb)?\s*"
    r"(?P<label>ram|memory|storage|रैम|मेमोरी)",
    re.IGNORECASE,
)
_LOW_PRICE_PATTERN = re.compile(
    r"\b(?:cheap|affordable|low[\s-]+price|lowest[\s-]+price)\b|"
    r"(?:कम\s*(?:कीमत|दाम)|kam\s*(?:keemat|daam)|सस्ता|सस्ती|सस्ते|किफायती)",
    re.IGNORECASE,
)


def _get_cached_categories():
    cache_key = "nagri_categories"
    categories = cache.get(cache_key)
    if categories is None:
        categories = list(
            Category.objects.annotate(product_count=Count("products", distinct=True))
            .filter(products__is_active=True, products__review_status="approved")
            .order_by("name")
            .values("id", "name", "product_count")
        )
        cache.set(cache_key, categories, 600)
    return categories


def _query_phrase_match(text, phrase):
    phrase = re.escape(" ".join(phrase.split()))
    return re.search(rf"(?<!\w){phrase}(?!\w)", text, re.IGNORECASE)


def _match_voice_category(text):
    visible_products = Product.objects.filter(is_active=True, review_status="approved")
    subcategories = list(
        SubCategory.objects.filter(category__products__in=visible_products)
        .select_related("category")
        .distinct()
    )
    categories = list(Category.objects.filter(products__in=visible_products).distinct())
    matches = []

    for entity in [*subcategories, *categories]:
        names = [entity.name, entity.slug.replace("-", " ")]
        for canonical, aliases in _CATEGORY_SYNONYMS.items():
            if canonical in entity.name.lower():
                names.extend(aliases)
        for name in names:
            match = _query_phrase_match(text, name.lower())
            if match:
                matches.append((len(name), entity, match))

    if not matches:
        return None

    longest = max(match[0] for match in matches)
    best_matches = [match for match in matches if match[0] == longest]
    subcategory_matches = [
        match for match in best_matches if isinstance(match[1], SubCategory)
    ]
    if subcategory_matches:
        best_matches = subcategory_matches
    unique_entities = {(type(entity), entity.pk) for _, entity, _ in best_matches}
    if len(unique_entities) != 1:
        return None
    _, entity, phrase_match = best_matches[0]
    return entity, phrase_match


def _voice_attribute_filter(text):
    match = _ATTRIBUTE_PATTERN.search(text)
    if not match:
        return None

    label = match.group("label").lower()
    label_terms = ("ram", "memory") if label in {"ram", "memory", "रैम", "मेमोरी"} else (label,)
    definition_query = Q()
    for term in label_terms:
        definition_query |= Q(label__icontains=term) | Q(key__icontains=term)
    definitions = [
        definition
        for definition in ProductAttributeDefinition.objects.filter(
            is_active=True,
        ).filter(definition_query)
        if any(
            re.search(rf"(?<!\w){re.escape(term)}(?!\w)", f"{definition.label} {definition.key}", re.IGNORECASE)
            for term in label_terms
        )
    ]
    if not definitions:
        return None

    number_text = match.group("value")
    number = Decimal(number_text)
    number_values = [number_text, number_text.rstrip("0").rstrip(".")]
    if number == number.to_integral_value():
        number_values.extend([int(number), str(int(number))])
    unit = match.group("unit")
    groups = []
    if unit:
        unit_values = [
            f"{number_text}{separator}{unit}{suffix}"
            for separator in ("", " ")
            for suffix in ("", f" {label}")
        ]
        unit_values.extend([value.upper() for value in unit_values])
        numeric_definitions = [
            definition for definition in definitions
            if definition.unit.casefold() == unit.casefold()
        ]
        unitless_definitions = [definition for definition in definitions if not definition.unit]
        if numeric_definitions:
            groups.append((numeric_definitions, [*number_values, *unit_values]))
        if unitless_definitions:
            groups.append((unitless_definitions, unit_values))
    else:
        groups.append((definitions, number_values))
    return (groups, match) if groups else None


def _parse_voice_search(search):
    text = search.translate(_DEVANAGARI_DIGITS).lower()
    filters = {}
    low_price = bool(_LOW_PRICE_PATTERN.search(text))

    for pattern in _BUDGET_PATTERNS:
        budget_match = pattern.search(text)
        if not budget_match:
            continue
        try:
            budget = Decimal(budget_match.group(1).replace(",", ""))
        except InvalidOperation:
            continue
        if budget.is_finite() and Decimal("0") <= budget <= PRICE_MAX:
            filters["max_price"] = str(budget)
            text = text[:budget_match.start()] + " " + text[budget_match.end():]
            break

    category_match = _match_voice_category(text)
    if category_match:
        category, phrase_match = category_match
        if isinstance(category, SubCategory):
            filters["subcategory"] = category.pk
            filters["category"] = category.category_id
        else:
            filters["category"] = category.pk
        text = text[:phrase_match.start()] + " " + text[phrase_match.end():]

    brands = (
        Product.objects.filter(is_active=True, review_status="approved")
        .exclude(brand__isnull=True)
        .exclude(brand__exact="")
        .values_list("brand", flat=True)
        .distinct()
    )
    brand_matches = []
    for brand in brands:
        match = _query_phrase_match(text, brand.lower())
        if match:
            brand_matches.append((len(brand), brand, match))
    if brand_matches:
        longest = max(match[0] for match in brand_matches)
        best_matches = [match for match in brand_matches if match[0] == longest]
        if len({match[1].casefold() for match in best_matches}) == 1:
            _, brand, phrase_match = best_matches[0]
            filters["brand"] = brand
            text = text[:phrase_match.start()] + " " + text[phrase_match.end():]

    attribute_filter = _voice_attribute_filter(text)
    if attribute_filter:
        filters["attribute_matches"], phrase_match = attribute_filter
        text = text[:phrase_match.start()] + " " + text[phrase_match.end():]

    text = _LOW_PRICE_PATTERN.sub(" ", text)
    normalized_text = "".join(
        character
        if character.isalnum() or unicodedata.category(character).startswith("M") or character.isspace()
        else " "
        for character in text
    )
    keywords = [word for word in normalized_text.split() if word not in _VOICE_FILLER_WORDS]
    return " ".join(keywords), filters, low_price


def _validated_price_filter(value, field_name):
    try:
        price = Decimal(value)
    except (InvalidOperation, ValueError):
        return None, HttpResponseBadRequest(f"Invalid {field_name} price.")
    if not price.is_finite() or price < 0 or price > PRICE_MAX:
        return None, HttpResponseBadRequest(f"Invalid {field_name} price.")
    return price, None


def product_list_view(request):
    queryset = (
        Product.objects.select_related("category", "subcategory", "inventory")
        .prefetch_related(
            "images",
            "variants__inventory",
            "variants__measurement",
            "attribute_values__definition",
        )
        .filter(is_active=True, review_status="approved")
        .order_by("-is_featured", "-is_bestseller", "-rating", "-created_at", "id")
    )

    search = request.GET.get("search", "").strip()
    search_terms = search
    voice_search = request.GET.get("voice_search") == "1"
    has_voice_query = voice_search and bool(search)
    if len(search) > MAX_SEARCH_QUERY_LENGTH:
        return HttpResponseBadRequest(
            f"Search query must be {MAX_SEARCH_QUERY_LENGTH} characters or fewer."
        )
    category = request.GET.get("category", "").strip()
    subcategory = request.GET.get("subcategory", "").strip()
    min_price = request.GET.get("min_price", "").strip()
    max_price = request.GET.get("max_price", "").strip()
    freebies = request.GET.get("freebies", "").strip()

    low_price = False
    voice_filters = {}
    if has_voice_query:
        search_terms, voice_filters, low_price = _parse_voice_search(search)
        if not category:
            category = str(voice_filters.get("category", ""))
        if not subcategory:
            subcategory = str(voice_filters.get("subcategory", ""))
        if not max_price:
            max_price = voice_filters.get("max_price", "")

    min_price_value = None
    max_price_value = None
    if min_price:
        min_price_value, error_response = _validated_price_filter(min_price, "minimum")
        if error_response:
            return error_response
    if max_price:
        max_price_value, error_response = _validated_price_filter(max_price, "maximum")
        if error_response:
            return error_response

    if search_terms:
        queryset = queryset.filter(
            Q(name__icontains=search_terms)
            | Q(description__icontains=search_terms)
            | Q(short_description__icontains=search_terms)
            | Q(tags__icontains=search_terms)
            | Q(brand__icontains=search_terms)
        )

    if category:
        category_filter = Q(category__slug=category)
        if category.isdecimal():
            category_filter |= Q(category_id=category)
        queryset = queryset.filter(category_filter)

    if subcategory:
        subcategory_filter = Q(subcategory__slug=subcategory)
        if subcategory.isdecimal():
            subcategory_filter |= Q(subcategory_id=subcategory)
        queryset = queryset.filter(subcategory_filter)

    if has_voice_query:
        if brand := voice_filters.get("brand"):
            queryset = queryset.filter(brand__iexact=brand)
        if attribute_matches := voice_filters.get("attribute_matches"):
            attribute_filter = Q()
            for definitions, values in attribute_matches:
                attribute_filter |= Q(
                    attribute_values__definition__in=definitions,
                    attribute_values__value__in=values,
                )
            queryset = queryset.filter(
                attribute_filter,
            ).distinct()

    if min_price_value is not None:
        queryset = queryset.filter(price__gte=min_price_value)

    if max_price_value is not None:
        queryset = queryset.filter(price__lte=max_price_value)

    # Freebies filter: show products with price <= 0 or tagged as freebies via tags field
    if freebies:
        try:
            # If a numeric freebies parameter is passed (e.g. freebies=1), apply simple rule
            queryset = queryset.filter(Q(price__lte=0) | Q(tags__icontains='freebie') | Q(tags__icontains='freebies'))
        except Exception:
            pass

    if low_price and has_voice_query:
        queryset = queryset.order_by("price", "-rating", "id")

    paginator = Paginator(queryset, 12)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    context = {
        "products": page_obj.object_list,
        "page_obj": page_obj,
        "search": search,
        "voice_search": voice_search,
        "category": category,
        "category_filter": category,
        "subcategory": subcategory,
        "min_price": min_price,
        "max_price": max_price,
        "categories": _get_cached_categories(),
    }
    return render(request, "products/product_list.html", context)


class IsStaffOrReadOnly(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.method in permissions.SAFE_METHODS or bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_staff
        )


class CategoryViewSet(viewsets.ModelViewSet):
    queryset = Category.objects.all().order_by("id")
    serializer_class = CategorySerializer
    permission_classes = [IsStaffOrReadOnly]

    @action(detail=True, methods=["get"])
    def subcategories(self, request, pk=None):
        category = self.get_object()
        subcategories = SubCategory.objects.filter(category=category)
        serializer = SubCategorySerializer(subcategories, many=True)
        return Response(serializer.data)

    def perform_destroy(self, instance):
        if instance.products.filter(order_items__isnull=False).exists():
            raise PermissionDenied(
                "Cannot delete a category containing products referenced by orders."
            )
        super().perform_destroy(instance)


class SubCategoryViewSet(viewsets.ModelViewSet):
    queryset = SubCategory.objects.select_related("category").all().order_by("id")
    serializer_class = SubCategorySerializer
    permission_classes = [IsStaffOrReadOnly]

    def get_queryset(self):
        queryset = super().get_queryset()
        category = self.request.query_params.get("category")
        if category:
            queryset = queryset.filter(category_id=category)
        return queryset


@require_GET
def product_attribute_definitions(request):
    category_id = request.GET.get("category")
    if not category_id or not category_id.isdecimal():
        return JsonResponse({"attributes": []})
    definitions = list(ProductAttributeDefinition.objects.filter(
        category_id=category_id,
        subcategory__isnull=True,
        is_active=True,
    ).order_by("sort_order", "id"))
    subcategory_id = request.GET.get("subcategory")
    if subcategory_id and subcategory_id.isdecimal():
        definitions.extend(ProductAttributeDefinition.objects.filter(
            category_id=category_id,
            subcategory_id=subcategory_id,
            is_active=True,
        ).order_by("sort_order", "id"))
    merged = {definition.key: definition for definition in definitions}
    return JsonResponse({
        "attributes": [
            {
                "key": item.key,
                "label": item.label,
                "data_type": item.data_type,
                "required": item.is_required,
                "options": item.options,
                "unit": item.unit,
            }
            for item in merged.values()
        ]
    })


class ProductViewSet(viewsets.ModelViewSet):
    queryset = Product.objects.select_related(
        "category", "subcategory", "inventory", "measurement"
    ).prefetch_related(
        "images", "variants__inventory", "variants__measurement", "attribute_values__definition"
    ).all().order_by("id")
    serializer_class = ProductSerializer
    permission_classes = [IsStaffOrReadOnly]

    def get_queryset(self):
        queryset = Product.objects.select_related(
            "category", "subcategory", "inventory", "measurement"
        ).prefetch_related(
            "images", "variants__inventory", "variants__measurement", "attribute_values__definition"
        ).all()
        if not (self.request.user.is_authenticated and self.request.user.is_staff):
            queryset = queryset.filter(is_active=True, review_status="approved")

        category = self.request.query_params.get("category")
        if category:
            queryset = queryset.filter(category_id=category)

        subcategory = self.request.query_params.get("subcategory")
        if subcategory:
            queryset = queryset.filter(subcategory_id=subcategory)

        brand = self.request.query_params.get("brand")
        if brand:
            queryset = queryset.filter(brand__icontains=brand)

        search = (self.request.query_params.get("search") or "").strip()
        if len(search) > MAX_SEARCH_QUERY_LENGTH:
            raise ValidationError(
                {"search": f"Search query must be {MAX_SEARCH_QUERY_LENGTH} characters or fewer."}
            )
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search)
                | Q(description__icontains=search)
                | Q(short_description__icontains=search)
                | Q(tags__icontains=search)
            )

        min_price = self.request.query_params.get("min_price")
        max_price = self.request.query_params.get("max_price")
        if min_price:
            queryset = queryset.filter(price__gte=min_price)
        if max_price:
            queryset = queryset.filter(price__lte=max_price)

        in_stock = self.request.query_params.get("in_stock")
        if in_stock is not None:
            available_variant = Q(
                variants__is_active=True,
                variants__inventory__stock_quantity__gt=0,
            )
            available_simple = Q(
                variants__isnull=True,
                inventory__stock_quantity__gt=0,
            )
            queryset = (
                queryset.filter(available_variant | available_simple)
                if in_stock.lower() == "true"
                else queryset.exclude(available_variant | available_simple)
            )

        rating = self.request.query_params.get("rating")
        if rating:
            queryset = queryset.filter(rating__gte=rating)

        featured = self.request.query_params.get("featured")
        if featured is not None:
            queryset = queryset.filter(is_featured=featured.lower() == "true")

        bestseller = self.request.query_params.get("bestseller")
        if bestseller is not None:
            queryset = queryset.filter(is_bestseller=bestseller.lower() == "true")

        return queryset.order_by("-is_featured", "-is_bestseller", "-rating", "id")

    def perform_destroy(self, instance):
        if instance.order_items.exists():
            raise PermissionDenied(
                "Cannot delete a product referenced by order history."
            )
        super().perform_destroy(instance)

    @action(detail=False, methods=["get"])
    def featured(self, request):
        products = self.get_queryset().filter(is_featured=True)
        serializer = self.get_serializer(products, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def bestsellers(self, request):
        products = self.get_queryset().filter(is_bestseller=True)
        serializer = self.get_serializer(products, many=True)
        return Response(serializer.data)


def product_detail_view(request, product_id):
    """Display detailed information about a specific product"""
    from django.shortcuts import get_object_or_404

    product= get_object_or_404(
        Product.objects.select_related("category", "subcategory", "inventory", "measurement")
        .prefetch_related("images", "variants__inventory", "variants__measurement"),
        id=product_id,
        is_active=True,
        review_status="approved",
    )
    recently_viewed = [
        viewed_id for viewed_id in request.session.get("recently_viewed_products", [])
        if viewed_id != product.id
    ]
    request.session["recently_viewed_products"] = ([product.id] + recently_viewed)[:12]
    related_products = (
        Product.objects.select_related("category", "subcategory", "inventory")
        .prefetch_related("variants__inventory")
        .filter(category=product.category, is_active=True, review_status="approved")
        .exclude(id=product_id)
        .order_by("-rating", "-created_at")[:6]
    )

    context = {
        'product': product,
        'related_products': related_products,
        'variants': product.variants.filter(is_active=True).select_related("inventory", "measurement"),
        'measurement': getattr(product, "measurement", None),
        'attributes': product.attribute_values.select_related("definition").filter(
            definition__is_active=True
        ).order_by("definition__sort_order"),
    }
    if context["measurement"]:
        measurement = context["measurement"]
        context["measurement_values"] = {
            "length": measurement.dimension_in_display_unit(measurement.length_mm),
            "width": measurement.dimension_in_display_unit(measurement.width_mm),
            "height": measurement.dimension_in_display_unit(measurement.height_mm),
            "product_weight": measurement.weight_in_display_unit(measurement.product_weight_g),
            "packaging_weight": measurement.weight_in_display_unit(measurement.packaging_weight_g),
            "shipping_weight": measurement.weight_in_display_unit(measurement.shipping_weight_g),
        }
    return render(request, 'products/product_detail.html', context)
