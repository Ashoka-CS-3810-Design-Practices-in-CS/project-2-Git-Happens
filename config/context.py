"""Values every page needs."""
from django.conf import settings


def site(request):
    return {"google_site_verification": settings.GOOGLE_SITE_VERIFICATION}
