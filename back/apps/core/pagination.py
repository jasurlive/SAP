# one pagination style for the whole API (set as the default in config/settings.py):
#   {"count": 120, "next": "...", "previous": null, "results": [...]}   ?page=2&page_size=50
from rest_framework.pagination import PageNumberPagination


class DefaultPagination(PageNumberPagination):
    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 200  # so nobody asks for a million rows
