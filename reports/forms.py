from django import forms

from maps.models import Landmark

from .models import Category, Report


class DateTimeInput(forms.DateTimeInput):
    input_type = "datetime-local"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%dT%H:%M", **kwargs)


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    """Several files in one box (Django's own pattern for multiple uploads)."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={
            "accept": "image/jpeg,image/png,image/webp", "multiple": True}))
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single = super().clean
        if isinstance(data, (list, tuple)):
            return [single(d, initial) for d in data if d]
        return [single(data, initial)] if data else []


class ReportForm(forms.ModelForm):
    """Create and edit form (R2), with the map picker (M3) and photos (F3).

    The location is a landmark, or a latitude and longitude. If only a landmark
    is chosen, its position is used as the pin.
    """
    photos = MultipleFileField(
        label="Photos (optional)",
        help_text="Up to 5 photos, JPEG, PNG or WebP, at most 10 MB each. "
                  "Hidden data such as the phone's GPS position is removed.")
    latitude = forms.DecimalField(max_digits=9, decimal_places=6, required=False,
                                  widget=forms.NumberInput(attrs={"step": "0.000001"}))
    longitude = forms.DecimalField(max_digits=9, decimal_places=6, required=False,
                                   widget=forms.NumberInput(attrs={"step": "0.000001"}))

    class Meta:
        model = Report
        fields = ["report_type", "title", "category", "description",
                  "event_start", "landmark", "latitude", "longitude",
                  "held_at", "location_visibility", "path_visibility"]
        labels = {
            "report_type": "Did you lose or find something?",
            "title": "What is it?",
            "event_start": "Date and time",
            "landmark": "Nearest place",
            "held_at": "Where is the item now?",
            "location_visibility": "Who sees the location",
            "path_visibility": "Who sees your visited places",
        }
        help_texts = {
            "title": "For example: Blue Milton water bottle",
            "event_start": "Roughly when you lost it, or when you found it.",
            "held_at": "For example: Security desk at the main gate. Leave empty for lost items.",
            "location_visibility": "Exact: others see your pin. Landmark only: they see the "
                                   "nearest place, not the spot. Hidden: only you see it, and "
                                   "the report is left off other people's map.",
            "path_visibility": "Lost items only. Private: only you see the places you went. "
                               "Public: people who open your report can see them too.",
        }
        widgets = {
            "report_type": forms.RadioSelect,
            "description": forms.Textarea(attrs={"rows": 4}),
            "event_start": DateTimeInput(),
        }

    def __init__(self, *args, editing=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.order_by("name")
        self.fields["landmark"].queryset = Landmark.objects.order_by("name")
        self.fields["landmark"].required = False
        if not self.fields["landmark"].queryset.exists():
            self.fields["landmark"].empty_label = "No places loaded yet: click the map instead"
            self.fields["landmark"].help_text = ("The list of campus places is empty. "
                                                 "Click the map above to mark the spot.")
        if "report_type" in self.fields:
            self.fields["report_type"].choices = Report.Type.choices  # no blank option
        if editing:
            # Lost or found is fixed once posted
            del self.fields["report_type"]

    def clean(self):
        data = super().clean()
        # One time is asked for; the report stores it as both ends of its
        # time window, so matching and filters work as before.
        if data.get("event_start"):
            data["event_end"] = data["event_start"]
        lat, lng, lm = data.get("latitude"), data.get("longitude"), data.get("landmark")
        if (lat is None or lng is None):
            if lm:
                data["latitude"], data["longitude"] = lm.latitude, lm.longitude
            else:
                raise forms.ValidationError(
                    "Choose the nearest place, or give a latitude and longitude.")
        return data
