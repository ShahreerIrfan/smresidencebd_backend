from django.test import TestCase
from rest_framework.test import APIClient

from .models import CustomerProfile, User

URL = "/api/v1/auth/register/"


def payload(**over):
    data = {
        "full_name": "Rahim Uddin",
        "email": "rahim@example.com",
        "password": "Str0ng-pass-123",
        "mobile": "01712345678",
        "rental_preference": "SEAT",
        "document_type": "NID",
        "document_number": "1234567890",
        "permanent_address": "House 5, Road 3, Kalma",
        "permanent_upazila": "Sadar",
        "permanent_district": "Rangpur",
        "same_as_permanent": True,
        "occupation_type": "STUDENT",
        "institution": "Dhaka University",
        "emergency_contact_name": "Karim Uddin",
        "emergency_contact_relationship": "Father",
        "emergency_contact_mobile": "01812345678",
        "accept_terms": True,
        "accept_privacy": True,
    }
    data.update(over)
    return data


class RegisterTests(TestCase):
    def setUp(self):
        self.c = APIClient()

    def test_success_creates_customer_with_profile(self):
        r = self.c.post(URL, payload(), format="json")
        self.assertEqual(r.status_code, 201, r.content)
        user = User.objects.get(email="rahim@example.com")
        self.assertEqual(user.role, User.Role.CUSTOMER)
        self.assertEqual(user.mobile, "+8801712345678")
        p = user.customer_profile
        self.assertEqual(p.rental_preference, "SEAT")
        self.assertEqual(p.occupation_type, "STUDENT")
        # "same as permanent" copies the whole address.
        self.assertEqual(p.current_district, "Rangpur")
        self.assertEqual(p.current_upazila, "Sadar")

    def test_masked_document_number(self):
        r = self.c.post(URL, payload(), format="json")
        masked = r.json()["user"]["customer_profile"]["document_number_masked"]
        self.assertEqual(masked, "\u2022" * 6 + "7890")
        self.assertNotIn("document_number", r.json()["user"]["customer_profile"])

    def test_mobile_required(self):
        data = payload()
        del data["mobile"]
        r = self.c.post(URL, data, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("mobile", r.json())

    def test_document_number_checked_per_type(self):
        for dtype, bad in [("NID", "12345"), ("BIRTH_REG", "1234567890"), ("PASSPORT", "12345678")]:
            r = self.c.post(URL, payload(document_type=dtype, document_number=bad), format="json")
            self.assertEqual(r.status_code, 400, dtype)
            self.assertIn("document_number", r.json(), dtype)
        ok = self.c.post(
            URL,
            payload(document_type="PASSPORT", document_number="a 1234567"),
            format="json",
        )
        self.assertEqual(ok.status_code, 201, ok.content)
        self.assertEqual(CustomerProfile.objects.get().document_number, "A1234567")

    def test_current_address_needed_when_different(self):
        r = self.c.post(URL, payload(same_as_permanent=False), format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("current_address", r.json())
        ok = self.c.post(
            URL,
            payload(
                same_as_permanent=False,
                current_address="Flat 2, Mohakhali",
                current_upazila="Gulshan",
                current_district="Dhaka",
            ),
            format="json",
        )
        self.assertEqual(ok.status_code, 201, ok.content)

    def test_consent_required(self):
        r = self.c.post(URL, payload(accept_privacy=False), format="json")
        self.assertEqual(r.status_code, 400)
