from urllib.parse import urlsplit

from rest_framework.pagination import PageNumberPagination


class StandardResultsPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 100

    @staticmethod
    def _relative(link):
        # Caddy terminates HTTPS, so Django may see an internal HTTP URL.
        if link is None:
            return None
        return urlsplit(link)._replace(scheme="", netloc="").geturl()

    def get_next_link(self):
        return self._relative(super().get_next_link())

    def get_previous_link(self):
        return self._relative(super().get_previous_link())
