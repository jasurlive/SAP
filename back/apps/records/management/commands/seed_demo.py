# python manage.py seed_demo   -> three linked demo pages (Customers, Products, Sales orders) with a few records.
# Sales orders show the configurable parts: the approval workflow, numbers like SO-2026-00001 that restart
# every year, a field shown only for delivery, a calculated total and a cross-field rule.
# safe to run twice: pages that already exist are left alone. Delete them in the builder when you're done.
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.builder.fieldtypes import check_definition
from apps.builder.models import Field, Page, Rule, StatusProfile
from apps.records import services

PAGES = [
    {
        "page": {"slug": "customers", "title": "Customers", "module": "Sales", "icon": "users", "number_pattern": "C-{seq:5}",
                 "description": "Companies we sell to.", "title_field": "name"},
        "fields": [
            {"key": "name", "label": "Company name", "type": "text", "required": True, "width": "half",
             "validators": {"min_length": 2, "max_length": 120, "unique": True}},
            {"key": "tax_id", "label": "Tax ID", "type": "text", "width": "half", "help_text": "9 digits",
             "validators": {"pattern": r"^\d{9}$", "pattern_message": "A tax ID has exactly 9 digits.", "unique": True}},
            {"key": "email", "label": "Billing email", "type": "email", "required": True, "width": "half"},
            {"key": "phone", "label": "Phone", "type": "phone", "width": "half"},
            {"key": "segment", "label": "Segment", "type": "select", "required": True, "width": "half",
             "options": [{"value": "smb", "label": "Small business"}, {"value": "mid", "label": "Mid-market"}, {"value": "ent", "label": "Enterprise"}]},
            {"key": "credit_limit", "label": "Credit limit", "type": "decimal", "width": "half",
             "validators": {"min_value": 0, "max_value": 1000000, "decimal_places": 2}},
            {"key": "website", "label": "Website", "type": "url", "show_in_list": False},
            {"key": "notes", "label": "Notes", "type": "textarea", "show_in_list": False, "validators": {"max_length": 2000}},
        ],
        "records": [
            {"name": "Northwind Traders", "tax_id": "123456789", "email": "billing@northwind.example", "segment": "mid", "credit_limit": "50000"},
            {"name": "Blue Harbor Logistics", "tax_id": "987654321", "email": "ap@blueharbor.example", "segment": "ent", "credit_limit": "250000"},
            {"name": "Corner Bakery Co", "email": "owner@cornerbakery.example", "segment": "smb", "phone": "+998 90 123 45 67"},
        ],
    },
    {
        "page": {"slug": "products", "title": "Products", "module": "Inventory", "icon": "package", "number_pattern": "P-{seq:5}",
                 "description": "What we sell and what it costs.", "title_field": "name"},
        "fields": [
            {"key": "sku", "label": "SKU", "type": "text", "required": True, "width": "third",
             "validators": {"pattern": r"^[A-Z]{3}-\d{4}$", "pattern_message": "Use the form ABC-1234.", "unique": True}},
            {"key": "name", "label": "Name", "type": "text", "required": True, "width": "third", "validators": {"max_length": 120}},
            {"key": "category", "label": "Category", "type": "select", "width": "third",
             "options": [{"value": "hw", "label": "Hardware"}, {"value": "sw", "label": "Software"}, {"value": "svc", "label": "Services"}]},
            {"key": "price", "label": "Unit price", "type": "decimal", "required": True, "width": "half",
             "validators": {"min_value": 0.01, "decimal_places": 2}},
            {"key": "stock", "label": "In stock", "type": "integer", "width": "half", "default": 0, "validators": {"min_value": 0}},
            {"key": "active", "label": "Sellable", "type": "boolean", "default": True},
        ],
        "records": [
            {"sku": "LAP-1001", "name": "Laptop 14\"", "category": "hw", "price": "1099.00", "stock": 25},
            {"sku": "MON-2040", "name": "Monitor 27\"", "category": "hw", "price": "329.90", "stock": 60},
            {"sku": "SUP-0001", "name": "Support plan (1 year)", "category": "svc", "price": "240", "stock": 0},
        ],
    },
    {
        "page": {"slug": "sales-orders", "title": "Sales orders", "module": "Sales", "icon": "cart", "number_pattern": "SO-{yyyy}-{seq:5}",
                 "number_reset": "yearly", "description": "Orders that go through approval.", "title_field": "reference",
                 "status_profile": "approval"},
        "fields": [
            {"key": "reference", "label": "Customer reference", "type": "text", "required": True, "width": "half",
             "section": "Order", "validators": {"max_length": 40}},
            {"key": "order_date", "label": "Order date", "type": "date", "required": True, "width": "half", "section": "Order"},
            {"key": "customer", "label": "Customer", "type": "reference", "reference_page": "customers", "required": True,
             "width": "half", "section": "Order"},
            {"key": "product", "label": "Product", "type": "reference", "reference_page": "products", "required": True,
             "width": "half", "section": "Lines"},
            {"key": "quantity", "label": "Quantity", "type": "integer", "required": True, "width": "third", "section": "Lines",
             "validators": {"min_value": 1, "max_value": 10000}},
            {"key": "discount", "label": "Discount %", "type": "decimal", "width": "third", "section": "Lines",
             "validators": {"min_value": 0, "max_value": 50, "decimal_places": 1}},
            {"key": "delivery", "label": "Delivery", "type": "select", "width": "third", "section": "Lines",
             "options": [{"value": "pickup", "label": "Pickup"}, {"value": "standard", "label": "Standard"}, {"value": "express", "label": "Express"}]},
            {"key": "address", "label": "Delivery address", "type": "textarea", "show_in_list": False, "section": "Lines",
             "visible_when": 'delivery != "pickup"', "required_when": 'delivery == "express"',
             "help_text": "Hidden for pickup; required for express delivery."},
            {"key": "total", "label": "Total", "type": "computed", "result_type": "decimal", "width": "half", "section": "Lines",
             "expression": "quantity * product.price * (1 - coalesce(discount, 0) / 100)", "validators": {"decimal_places": 2},
             "help_text": "Quantity × unit price, minus the discount."},
            {"key": "channels", "label": "Notify via", "type": "multiselect", "show_in_list": False, "section": "Follow-up",
             "options": [{"value": "email", "label": "Email"}, {"value": "sms", "label": "SMS"}, {"value": "phone", "label": "Phone call"}],
             "validators": {"max_choices": 2}},
            {"key": "terms", "label": "Customer accepted the terms", "type": "boolean", "show_in_list": False, "section": "Follow-up",
             "validators": {"must_be_true": True}},
        ],
        "records": [],
        "rules": [
            {"condition": 'coalesce(discount, 0) <= 20 or customer.segment == "ent"', "field_key": "discount",
             "message": "Discounts above 20% are for enterprise customers only."},
        ],
    },
]


class Command(BaseCommand):
    help = "Create demo pages (customers, products, sales orders) with a few records."

    @transaction.atomic
    def handle(self, *args, **opts):
        user = get_user_model().objects.filter(role="admin", is_active=True).order_by("pk").first()
        if user is None:
            raise CommandError("Create an administrator first: python manage.py create_admin")

        created = {}
        for spec in PAGES:
            if Page.objects.filter(slug=spec["page"]["slug"]).exists():
                self.stdout.write(f"Page {spec['page']['slug']!r} exists, skipped.")
                continue
            page_spec = dict(spec["page"])
            title_field = page_spec.pop("title_field")
            page_spec["status_profile"] = StatusProfile.objects.get(key=page_spec.pop("status_profile", "simple"))
            page = Page.objects.create(**page_spec, is_published=True, created_by=user)
            for position, f in enumerate(spec["fields"], start=1):
                f = dict(f)
                validators, options = check_definition(f["type"], f.pop("validators", {}), f.pop("options", []))
                if ref := f.pop("reference_page", None):
                    f["reference_page"] = Page.objects.get(slug=ref)
                Field.objects.create(page=page, position=position, validators=validators, options=options, **f)
            page.title_field = title_field
            page.save()
            for position, rule in enumerate(spec.get("rules", []), start=1):
                Rule.objects.create(page=page, position=position, **rule)
            for data in spec["records"]:
                services.create_record(page, user, data)
            created[page.slug] = page
            self.stdout.write(self.style.SUCCESS(f"Created page {page.title} with {len(spec['records'])} records."))

        if "sales-orders" in created:
            customers = list(Page.objects.get(slug="customers").records.order_by("number"))
            products = list(Page.objects.get(slug="products").records.order_by("number"))
            orders = created["sales-orders"]
            for i, (ref, qty, delivery) in enumerate([("PO-7781", 5, "standard"), ("PO-7790", 2, "express"), ("WEB-1203", 12, "pickup")]):
                record = services.create_record(orders, user, {
                    "reference": ref, "order_date": "2026-11-2" + str(i + 1), "customer": customers[i % len(customers)].pk,
                    "product": products[i % len(products)].pk, "quantity": qty, "delivery": delivery,
                    "channels": ["email"], "terms": True,
                    "address": None if delivery == "pickup" else "12 Amir Temur Street, Tashkent",
                })
                if i < 2:
                    record = services.transition_record(record, user, "submit")
                if i == 0:
                    services.transition_record(record, user, "approve", "Within credit limit.")
            self.stdout.write(self.style.SUCCESS("Created 3 sales orders (approved, submitted, draft)."))
