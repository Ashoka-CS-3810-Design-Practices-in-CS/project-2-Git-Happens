from django import forms

from .models import Flag


class FlagForm(forms.Form):
    reason = forms.ChoiceField(choices=Flag.Reason.choices, label="What's wrong?",
                               widget=forms.RadioSelect)
    details = forms.CharField(required=False, max_length=1000, label="Anything else? (optional)",
                              widget=forms.Textarea(attrs={"rows": 3}))


class MessageFlagForm(FlagForm):
    message = forms.ModelChoiceField(queryset=None, label="Which message?",
                                     widget=forms.RadioSelect, empty_label=None)

    def __init__(self, *args, messages, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["message"].queryset = messages
        self.fields["message"].label_from_instance = lambda m: m.body[:120]
        self.order_fields(["message", "reason", "details"])


class DecisionForm(forms.Form):
    decision = forms.ChoiceField(choices=[(Flag.Status.KEPT, "Keep"), (Flag.Status.HIDDEN, "Hide"),
                                          (Flag.Status.REMOVED, "Remove")])
    reason = forms.CharField(required=False, max_length=500)
