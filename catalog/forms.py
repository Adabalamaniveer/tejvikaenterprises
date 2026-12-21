from django import forms

from .models import Enquiry, Order, Product


class EnquiryForm(forms.ModelForm):
    class Meta:
        model = Enquiry
        fields = ["name", "phone", "email", "product", "message"]
        widgets = {"message": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.filter(is_active=True)
        self.fields["product"].required = False
        self.fields["product"].empty_label = "General enquiry"


class CheckoutForm(forms.ModelForm):
    PAY_ONLINE, PAY_UPI, PAY_COD = "online", "upi", "cod"
    payment = forms.ChoiceField(label="Payment", widget=forms.RadioSelect, choices=[
        (PAY_ONLINE, "Pay online – UPI, cards, net banking (Razorpay)"),
        (PAY_UPI, "Pay by UPI – GPay, PhonePe, Paytm, CRED or any UPI app"),
        (PAY_COD, "Cash on delivery"),
    ])

    def __init__(self, *args, online_payments=True, upi=False, cod=False, **kwargs):
        super().__init__(*args, **kwargs)
        offered = {self.PAY_ONLINE: online_payments, self.PAY_UPI: upi, self.PAY_COD: cod}
        self.fields["payment"].choices = [c for c in self.fields["payment"].choices if offered[c[0]]]
        if self.fields["payment"].choices:  # the first one offered (Razorpay when it's on) is selected
            self.fields["payment"].initial = self.fields["payment"].choices[0][0]

    class Meta:
        model = Order
        fields = ["name", "phone", "email", "address", "city", "pincode", "notes"]
        labels = {"name": "Full name", "notes": "Order notes (optional)"}
        # autocomplete hints let Chrome / Google autofill fill the saved name, phone and address in one tap.
        widgets = {"name": forms.TextInput(attrs={"autocomplete": "name"}),
                   "phone": forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel"}),
                   "email": forms.EmailInput(attrs={"autocomplete": "email"}),
                   "address": forms.Textarea(attrs={"rows": 3, "autocomplete": "street-address"}),
                   "city": forms.TextInput(attrs={"autocomplete": "address-level2"}),
                   "pincode": forms.TextInput(attrs={"autocomplete": "postal-code", "inputmode": "numeric"}),
                   "notes": forms.Textarea(attrs={"rows": 2})}

    def clean_phone(self):
        digits = "".join(c for c in self.cleaned_data["phone"] if c.isdigit())
        if len(digits) < 10:
            raise forms.ValidationError("Please enter a valid 10-digit mobile number.")
        return self.cleaned_data["phone"]

    def clean_pincode(self):
        pincode = self.cleaned_data["pincode"].strip()
        if not (pincode.isdigit() and len(pincode) == 6):
            raise forms.ValidationError("Please enter a 6-digit pincode.")
        return pincode
