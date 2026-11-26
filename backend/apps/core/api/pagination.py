from rest_framework.pagination import CursorPagination


class CreatedCursorPagination(CursorPagination):
    """Stable cursor pagination, newest first. Clients follow `next` / `previous` links."""

    ordering = "-created_at"
    page_size_query_param = "page_size"
    max_page_size = 200
