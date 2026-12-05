"""Answers the load balancer's health check (E3).

Elastic Beanstalk checks /health/ using the server's own private IP address
as the web address. Django would refuse that (it isn't in ALLOWED_HOSTS) and
the environment would show as unhealthy, so this answers first, without
looking at the address or the database. Every other request goes on as usual.
"""
from django.http import HttpResponse


class HealthCheckMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/health/":
            return HttpResponse("ok", content_type="text/plain")
        return self.get_response(request)
