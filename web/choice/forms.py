from django import forms


class QuizForm(forms.Form):
    use = forms.ChoiceField(label="Mostly for", choices=[
        ("commute", "Commuting and travel"), ("work", "Work and calls"),
        ("gym", "Gym and running"), ("music", "Listening to music")])
    budget = forms.ChoiceField(label="Budget", initial="premium", choices=[
        ("budget", "Keep it cheap"), ("mid", "Mid-range"), ("premium", "Whatever it takes")])
    form_factor = forms.ChoiceField(label="Style", choices=[
        ("any", "No preference"), ("over-ear", "Over-ear"), ("earbuds", "Earbuds")])
    phone = forms.ChoiceField(label="Phone", choices=[("apple", "iPhone"), ("android", "Android")])
