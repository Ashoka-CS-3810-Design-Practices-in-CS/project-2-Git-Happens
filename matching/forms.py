from django import forms


class FlagMatchForm(forms.Form):
    found_report = forms.ModelChoiceField(queryset=None, label="Which of your found reports is it?",
                                          empty_label=None, widget=forms.RadioSelect)

    def __init__(self, *args, reports, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["found_report"].queryset = reports
        self.fields["found_report"].label_from_instance = (
            lambda r: f"{r.title} ({r.category}, {r.event_start:%d %b})")
